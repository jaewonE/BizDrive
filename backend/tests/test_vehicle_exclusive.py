import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.deps import issue_token
from app.db import transaction
from app.main import app

MIN = timedelta(minutes=1)


def _employee(name: str = "시험사원") -> uuid.UUID:
    with transaction() as conn:
        return conn.execute("INSERT INTO employee (name, department) VALUES (%s, '시험팀') RETURNING id",
                            (name,)).fetchone()["id"]


def _vehicle(kind: str = "CORPORATE", owner: uuid.UUID | None = None) -> uuid.UUID:
    with transaction() as conn:
        return conn.execute("INSERT INTO vehicle (kind, plate_no, model, owner_id) VALUES (%s, %s, '시험차', %s) "
                            "RETURNING id", (kind, "X" + uuid.uuid4().hex[:8], owner)).fetchone()["id"]


def _auth(emp: uuid.UUID) -> dict:
    return {"Authorization": f"Bearer {issue_token(emp, 'EMPLOYEE')[0]}"}


def _drive(client: TestClient, emp, vehicle):
    return client.post("/v1/trips", headers=_auth(emp), json={
        "id": str(uuid.uuid4()), "vehicle_id": str(vehicle), "started_at": datetime.now(UTC).isoformat(),
        "photo": {"id": str(uuid.uuid4()), "content_type": "image/jpeg", "size": 1, "sha256": "a" * 64}})


def _book(client: TestClient, emp, vehicle, start: datetime, end: datetime):
    return client.post("/v1/reservations", headers=_auth(emp), json={
        "vehicle_id": str(vehicle), "starts_at": start.isoformat(), "ends_at": end.isoformat()})


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_reservation_within_ten_minutes_blocks_start(client):
    booker, other, car = _employee("예약자"), _employee(), _vehicle()
    now = datetime.now(UTC)
    assert _book(client, booker, car, now + 9 * MIN, now + 60 * MIN).status_code == 201
    res = _drive(client, other, car)
    assert res.status_code == 409 and res.json()["code"] == "VEHICLE_RESERVED"
    assert "예약자 님이" in res.json()["message"] and res.json()["details"]["employee_name"] == "예약자"
    assert _drive(client, booker, car).status_code == 201


def test_reservation_after_ten_minutes_allows_start(client):
    booker, other, car = _employee(), _employee(), _vehicle()
    now = datetime.now(UTC)
    assert _book(client, booker, car, now + 11 * MIN, now + 60 * MIN).status_code == 201
    assert _drive(client, other, car).status_code == 201


def test_second_start_and_booking_blocked_while_in_use(client):
    driver, other, car = _employee("운전자"), _employee(), _vehicle()
    assert _drive(client, driver, car).status_code == 201
    for emp in (driver, other):
        res = _drive(client, emp, car)
        assert res.status_code == 409 and res.json()["code"] == "VEHICLE_IN_USE"
    now = datetime.now(UTC)
    res = _book(client, other, car, now + 2 * 60 * MIN, now + 3 * 60 * MIN)
    body = res.json()
    assert res.status_code == 409 and body["code"] == "VEHICLE_IN_USE"
    assert body["message"].startswith("운전자 님이 ") and body["message"].endswith("에 운행을 시작한 차량입니다")
    assert body["details"]["employee"]["name"] == "운전자"
    rows = client.get("/v1/vehicles/availability", headers=_auth(other), params={
        "from": (now + 120 * MIN).isoformat(), "to": (now + 180 * MIN).isoformat()}).json()
    row = next(r for r in rows if r["vehicle"]["id"] == str(car))
    assert not row["available"] and row["in_use"]["employee"]["name"] == "운전자"


def test_personal_vehicle_second_start_blocked(client):
    owner = _employee()
    car = _vehicle("PERSONAL", owner)
    assert _drive(client, owner, car).status_code == 201
    assert _drive(client, owner, car).json()["code"] == "VEHICLE_IN_USE"


def test_same_trip_resend_stays_ok(client):
    emp, car = _employee(), _vehicle()
    body = {"id": str(uuid.uuid4()), "vehicle_id": str(car), "started_at": datetime.now(UTC).isoformat(),
            "photo": {"id": str(uuid.uuid4()), "content_type": "image/jpeg", "size": 1, "sha256": "b" * 64}}
    assert client.post("/v1/trips", headers=_auth(emp), json=body).status_code == 201
    assert client.post("/v1/trips", headers=_auth(emp), json=body).status_code == 200


def test_usage_in_vehicle_list(client):
    driver, other, car = _employee("운전자"), _employee(), _vehicle()

    def usage(emp):
        return next(v for v in client.get("/v1/vehicles", headers=_auth(emp)).json() if v["id"] == str(car))["usage"]

    assert usage(other) is None
    _drive(client, driver, car)
    assert usage(driver)["state"] == "IN_USE" and usage(other)["employee_name"] == "운전자"


def _race(first, second):
    out, barrier = [], threading.Barrier(2)

    def run(fn):
        barrier.wait()
        out.append(fn(TestClient(app)))

    threads = [threading.Thread(target=run, args=(fn,)) for fn in (first, second)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return out


@pytest.mark.parametrize("round_", range(20))
def test_booking_and_start_race_one_winner(round_):
    booker, driver, car = _employee(), _employee(), _vehicle()
    now = datetime.now(UTC)
    results = _race(lambda c: _book(c, booker, car, now - MIN, now + 60 * MIN), lambda c: _drive(c, driver, car))
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409], [r.text for r in results]
    loser = next(r for r in results if r.status_code == 409).json()["code"]
    assert loser in ("VEHICLE_IN_USE", "VEHICLE_RESERVED")


@pytest.mark.parametrize("round_", range(20))
def test_two_starts_race_one_winner(round_):
    a, b, car = _employee(), _employee(), _vehicle()
    results = _race(lambda c: _drive(c, a, car), lambda c: _drive(c, b, car))
    assert sorted(r.status_code for r in results) == [201, 409], [r.text for r in results]
    assert next(r for r in results if r.status_code == 409).json()["code"] == "VEHICLE_IN_USE"


@pytest.mark.parametrize("round_", range(20))
def test_many_bookings_race_never_500(round_):
    car = _vehicle()
    emps = [_employee() for _ in range(8)]
    now = datetime.now(UTC)
    results, barrier = [], threading.Barrier(len(emps))

    def run(emp):
        c = TestClient(app)
        barrier.wait()
        results.append(_book(c, emp, car, now + 60 * MIN, now + 120 * MIN))

    threads = [threading.Thread(target=run, args=(e,)) for e in emps]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(r.status_code for r in results) == [201] + [409] * (len(emps) - 1), [r.text for r in results]
    assert {r.json()["code"] for r in results if r.status_code == 409} == {"RESERVATION_OVERLAP"}
