import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.api.deps import issue_token
from app.db import transaction
from app.main import app

BASE = datetime(2031, 3, 3, 9, 0, tzinfo=UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _employee(name: str = "시험사원") -> uuid.UUID:
    with transaction() as conn:
        return conn.execute("INSERT INTO employee (name, department) VALUES (%s, '시험팀') RETURNING id",
                            (name,)).fetchone()["id"]


def _vehicle(kind: str = "CORPORATE", owner: uuid.UUID | None = None) -> uuid.UUID:
    plate = "T" + uuid.uuid4().hex[:8]
    with transaction() as conn:
        return conn.execute("INSERT INTO vehicle (kind, plate_no, model, owner_id) VALUES (%s, %s, '시험차', %s) "
                            "RETURNING id", (kind, plate, owner)).fetchone()["id"]


def _auth(emp: uuid.UUID, role: str = "EMPLOYEE") -> dict:
    return {"Authorization": f"Bearer {issue_token(emp, role)[0]}"}


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _book(client, emp, vehicle, start, end, **kw):
    return client.post("/v1/reservations", headers=_auth(emp), json={
        "vehicle_id": str(vehicle), "starts_at": _iso(start), "ends_at": _iso(end), **kw})


def test_twenty_concurrent_requests_one_wins(client):
    vehicle, spare = _vehicle(), _vehicle()
    emps = [_employee(f"동시{i}") for i in range(20)]
    results, barrier = [], threading.Barrier(20)

    def run(emp):
        c = TestClient(app)
        barrier.wait()
        results.append(_book(c, emp, vehicle, BASE, BASE + timedelta(hours=1)))

    threads = [threading.Thread(target=run, args=(e,)) for e in emps]
    [t.start() for t in threads]
    [t.join() for t in threads]
    codes = sorted(r.status_code for r in results)
    assert codes == [201] + [409] * 19
    loser = next(r for r in results if r.status_code == 409).json()
    assert loser["code"] == "RESERVATION_OVERLAP"
    assert len(loser["conflicts"]) == 1 and loser["conflicts"][0]["vehicle"]["id"] == str(vehicle)
    assert str(spare) in [v["id"] for v in loser["available_vehicles"]]
    assert str(vehicle) not in [v["id"] for v in loser["available_vehicles"]]


def test_touching_boundaries_are_allowed(client):
    vehicle, emp = _vehicle(), _employee()
    t = BASE + timedelta(days=1)
    assert _book(client, emp, vehicle, t, t + timedelta(hours=1)).status_code == 201
    assert _book(client, emp, vehicle, t + timedelta(hours=1), t + timedelta(hours=2)).status_code == 201
    assert _book(client, emp, vehicle, t - timedelta(hours=1), t).status_code == 201
    assert _book(client, emp, vehicle, t + timedelta(minutes=30), t + timedelta(hours=3)).status_code == 409


def test_overlap_body_lists_conflicts_and_empty_available(client):
    vehicle, emp = _vehicle(), _employee("김시험")
    t = BASE + timedelta(days=2)
    _book(client, emp, vehicle, t, t + timedelta(hours=1))
    r = _book(client, _employee(), vehicle, t, t + timedelta(hours=1))
    body = r.json()
    assert r.status_code == 409 and "김시험" in body["message"]
    assert isinstance(body["conflicts"], list) and isinstance(body["available_vehicles"], list)


def _race(emp, admin, vehicle) -> dict:
    out, barrier = {}, threading.Barrier(2)

    def reserve():
        barrier.wait()
        out["r"] = _book(TestClient(app), emp, vehicle, BASE + timedelta(days=5), BASE + timedelta(days=5, hours=1))

    def archive():
        barrier.wait()
        out["d"] = TestClient(app).delete(f"/v1/vehicles/{vehicle}", headers=_auth(admin, "ADMIN"))

    ts = [threading.Thread(target=reserve), threading.Thread(target=archive)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def test_archive_and_reserve_race_never_both_succeed():
    admin, emp = _employee("관리자"), _employee()
    for _ in range(5):
        vehicle = _vehicle()
        past = BASE - timedelta(days=400)
        with transaction() as conn:  # 이력이 있어야 삭제가 보관이 된다
            conn.execute("INSERT INTO reservation (vehicle_id, employee_id, starts_at, ends_at) VALUES (%s,%s,%s,%s)",
                         (vehicle, emp, past, past + timedelta(hours=1)))
        out = _race(emp, admin, vehicle)
        reserved, archived = out["r"].status_code == 201, out["d"].status_code == 200
        assert reserved != archived
        if reserved:
            assert out["d"].json()["code"] == "VEHICLE_HAS_RESERVATIONS"
        else:
            assert out["d"].json() == {"result": "ARCHIVED"}


def test_employee_token_is_forbidden_on_admin_actions(client):
    emp, other = _employee(), _employee()
    corp = _vehicle()
    h = _auth(emp)
    assert client.post("/v1/vehicles", headers=h, json={"kind": "CORPORATE", "plate_no": "X1", "model": "m"}
                       ).status_code == 403
    assert client.patch(f"/v1/vehicles/{corp}", headers=h, json={"model": "x"}).status_code == 403
    assert client.delete(f"/v1/vehicles/{corp}", headers=h).status_code == 403
    r = _book(client, other, corp, BASE + timedelta(days=9), BASE + timedelta(days=9, hours=1)).json()
    assert client.post(f"/v1/reservations/{r['id']}/cancel", headers=h, json={"version": 1}).status_code == 403
    assert client.get("/v1/vehicles").status_code == 401


def test_personal_vehicle_visibility_and_ownership(client):
    me, other, admin = _employee(), _employee(), _employee()
    r = client.post("/v1/vehicles", headers=_auth(me), json={"kind": "PERSONAL", "plate_no": "P" + uuid.uuid4().hex[:6],
                                                              "model": "내차"})
    assert r.status_code == 201 and r.json()["owner_id"] == str(me)
    vid = r.json()["id"]
    ids = lambda h: {v["id"] for v in client.get("/v1/vehicles", headers=h).json()}
    assert vid in ids(_auth(me)) and vid not in ids(_auth(other)) and vid in ids(_auth(admin, "ADMIN"))
    assert client.patch(f"/v1/vehicles/{vid}", headers=_auth(other), json={"model": "x"}).status_code == 404
    assert client.patch(f"/v1/vehicles/{vid}", headers=_auth(admin, "ADMIN"), json={"model": "x"}).status_code == 403
    assert client.patch(f"/v1/vehicles/{vid}", headers=_auth(me), json={"model": "새 모델"}).json()["model"] == "새 모델"
    dup = client.post("/v1/vehicles", headers=_auth(me), json={"kind": "PERSONAL", "plate_no": r.json()["plate_no"],
                                                                "model": "x"})
    assert dup.status_code == 409
    assert _book(client, me, vid, BASE, BASE + timedelta(hours=1)).status_code == 422
    assert client.delete(f"/v1/vehicles/{vid}", headers=_auth(me)).json() == {"result": "DELETED"}


def test_vehicle_delete_blocked_by_future_reservation_and_current_odo(client):
    admin, emp = _employee(), _employee()
    vehicle = _vehicle()
    h = _auth(admin, "ADMIN")
    assert next(v for v in client.get("/v1/vehicles", headers=h).json() if v["id"] == str(vehicle)
                )["current_odo_km"] is None
    with transaction() as conn:
        conn.execute("INSERT INTO trip (id, vehicle_id, employee_id, department, started_at, departure_odo_km, "
                     "departure_odo_source) VALUES (gen_random_uuid(), %s, %s, '시험팀', now(), 12345, 'AI')",
                     (vehicle, emp))
    assert next(v for v in client.get("/v1/vehicles", headers=h).json() if v["id"] == str(vehicle)
                )["current_odo_km"] == 12345
    soon = datetime.now(UTC) + timedelta(days=3)
    res = _book(client, emp, vehicle, soon, soon + timedelta(hours=1)).json()
    assert client.delete(f"/v1/vehicles/{vehicle}", headers=h).json()["code"] == "VEHICLE_HAS_RESERVATIONS"
    admin_cancel = client.post(f"/v1/reservations/{res['id']}/cancel", headers=h, json={"version": 1})
    assert admin_cancel.status_code == 422
    done = client.post(f"/v1/reservations/{res['id']}/cancel", headers=h, json={"version": 1, "reason": "정비"})
    assert done.status_code == 200 and done.json()["cancel_reason"] == "정비" and done.json()["version"] == 2
    assert client.delete(f"/v1/vehicles/{vehicle}", headers=h).json() == {"result": "ARCHIVED"}
    assert client.patch(f"/v1/vehicles/{vehicle}", headers=h, json={"model": "x"}).status_code == 409


def test_update_checks_version_owner_and_overlap_on_vehicle_change(client):
    a, b = _employee(), _employee()
    v1, v2 = _vehicle(), _vehicle()
    t = BASE + timedelta(days=20)
    mine = _book(client, a, v1, t, t + timedelta(hours=1)).json()
    _book(client, b, v2, t, t + timedelta(hours=1))
    path = f"/v1/reservations/{mine['id']}"
    assert client.patch(path, headers=_auth(b), json={"version": 1, "purpose": "x"}).status_code == 403
    assert client.patch(path, headers=_auth(a), json={"version": 7, "purpose": "x"}).json()["code"] == "VERSION_CONFLICT"
    clash = client.patch(path, headers=_auth(a), json={"version": 1, "vehicle_id": str(v2)})
    assert clash.status_code == 409 and clash.json()["code"] == "RESERVATION_OVERLAP"
    ok = client.patch(path, headers=_auth(a), json={"version": 1, "ends_at": _iso(t + timedelta(hours=2)),
                                                    "purpose": "방문"})
    assert ok.status_code == 200 and ok.json()["version"] == 2 and ok.json()["purpose"] == "방문"
    own = client.patch(path, headers=_auth(a), json={"version": 2, "starts_at": _iso(t + timedelta(minutes=30))})
    assert own.status_code == 200
    mine_cancel = client.post(f"{path}/cancel", headers=_auth(a), json={"version": 3})
    assert mine_cancel.status_code == 200 and mine_cancel.json()["status"] == "CANCELLED"
    assert client.post(f"{path}/cancel", headers=_auth(a), json={"version": 4}).status_code == 409
    with transaction() as conn:
        actions = [r["action"] for r in conn.execute(
            "SELECT action FROM audit_log WHERE entity = 'reservation' AND entity_id = %s ORDER BY id",
            (mine["id"],)).fetchall()]
    assert actions == ["reservation.create", "reservation.update", "reservation.update", "reservation.cancel"]


def test_availability_list_and_validation(client):
    emp, vehicle = _employee(), _vehicle()
    t = BASE + timedelta(days=30)
    _book(client, emp, vehicle, t, t + timedelta(hours=2))
    h = _auth(emp)
    av = client.get("/v1/vehicles/availability", headers=h, params={"from": _iso(t), "to": _iso(t + timedelta(hours=1))})
    row = next(a for a in av.json() if a["vehicle"]["id"] == str(vehicle))
    assert row["available"] is False and len(row["conflicts"]) == 1
    free = client.get("/v1/vehicles/availability", headers=h,
                      params={"from": _iso(t + timedelta(hours=2)), "to": _iso(t + timedelta(hours=3))})
    assert next(a for a in free.json() if a["vehicle"]["id"] == str(vehicle))["available"] is True
    assert client.get("/v1/vehicles/availability", headers=h, params={"from": _iso(t), "to": _iso(t)}).status_code == 422
    listed = client.get("/v1/reservations", headers=h, params={"from": _iso(t), "to": _iso(t + timedelta(days=1)),
                                                              "mine": True})
    assert [r["vehicle"]["id"] for r in listed.json()] == [str(vehicle)]
    assert _book(client, emp, vehicle, t, t).status_code == 422
    assert _book(client, emp, vehicle, t.replace(tzinfo=None), t + timedelta(hours=1)).status_code == 422


def test_employees_and_projects_need_no_auth(client):
    _employee("검색대상")
    r = client.get("/v1/employees", params={"q": "검색대"})
    assert r.status_code == 200 and any(e["name"] == "검색대상" for e in r.json())
    assert client.get("/v1/projects").status_code == 401
    assert client.get("/v1/projects", headers=_auth(_employee())).status_code == 200
