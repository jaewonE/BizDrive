import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.api.deps import issue_token
from app.db import transaction
from app.main import app

H = timedelta(hours=1)


def _employee() -> uuid.UUID:
    with transaction() as conn:
        return conn.execute("INSERT INTO employee (name, department) VALUES ('시험사원', '시험팀') RETURNING id").fetchone()["id"]


def _vehicle() -> uuid.UUID:
    with transaction() as conn:
        return conn.execute("INSERT INTO vehicle (kind, plate_no, model) VALUES ('CORPORATE', %s, '시험차') RETURNING id",
                            ("U" + uuid.uuid4().hex[:8],)).fetchone()["id"]


def _reservation(emp, car, start, end, status="CONFIRMED") -> uuid.UUID:
    with transaction() as conn:
        return conn.execute("INSERT INTO reservation (vehicle_id, employee_id, starts_at, ends_at, status) "
                            "VALUES (%s, %s, %s, %s, %s) RETURNING id", (car, emp, start, end, status)).fetchone()["id"]


def _trip(emp, car, start, end=None, status=None):
    status = status or ("COMPLETED" if end else "IN_PROGRESS")
    with transaction() as conn:
        conn.execute("INSERT INTO trip (id, vehicle_id, employee_id, department, status, started_at, ended_at) "
                     "VALUES (%s, %s, %s, '시험팀', %s, %s, %s)", (uuid.uuid4(), car, emp, status, start, end))


def _states(emp, start, end) -> dict:
    res = TestClient(app).get("/v1/reservations", headers={"Authorization": f"Bearer {issue_token(emp, 'ADMIN')[0]}"},
                              params={"from": start.isoformat(), "to": end.isoformat(), "include_cancelled": True})
    assert res.status_code == 200
    return {uuid.UUID(r["id"]): r["use_state"] for r in res.json()}


def test_use_state_by_own_trip_overlap():
    me, other, now = _employee(), _employee(), datetime.now(UTC).replace(microsecond=0)
    cars = [_vehicle() for _ in range(7)]
    used = _reservation(me, cars[0], now - 5 * H, now - 3 * H)
    _trip(me, cars[0], now - 4 * H, now - 3.5 * H)
    early = _reservation(me, cars[1], now - 5 * H, now - 3 * H)
    _trip(me, cars[1], now - 5.2 * H, now - 4.5 * H)  # 예약 직전에 출발해 예약 시간에 걸침
    unused = _reservation(me, cars[2], now - 5 * H, now - 3 * H)
    _trip(me, cars[2], now - 7 * H, now - 6 * H)  # 예약 전에 끝난 운행은 이용이 아니다
    by_other = _reservation(me, cars[3], now - 5 * H, now - 3 * H)
    _trip(other, cars[3], now - 4 * H, now - 3.5 * H)  # 다른 사람이 탄 것은 예약자 이용이 아니다
    cancelled_trip = _reservation(me, cars[4], now - 5 * H, now - 3 * H)
    _trip(me, cars[4], now - 4 * H, now - 3.5 * H, status="CANCELLED")
    waiting = _reservation(me, cars[5], now - H, now + H)
    future = _reservation(me, cars[6], now + H, now + 2 * H)
    driving = _reservation(me, cars[0], now - H, now + H)
    _trip(me, cars[0], now - 0.5 * H)  # 운행 중이면 이용
    cancelled = _reservation(me, cars[1], now - 2 * H, now - 1.5 * H, status="CANCELLED")

    states = _states(me, now - 6 * H, now + 3 * H)
    assert states[used] is None and states[early] is None and states[driving] is None
    assert states[unused] == "UNUSED" and states[by_other] == "UNUSED" and states[cancelled_trip] == "UNUSED"
    assert states[waiting] == "WAITING"
    assert states[future] is None and states[cancelled] is None
