import random
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import psycopg
from psycopg import errors

from app.api.deps import User
from app.errors import ApiError, forbidden, not_found, version_conflict
from app.store import audit

SEOUL = ZoneInfo("Asia/Seoul")
_SELECT = (
    "SELECT r.id, r.employee_id, r.starts_at, r.ends_at, r.purpose, r.status, r.cancel_reason, r.version, "
    "v.id AS v_id, v.kind AS v_kind, v.plate_no AS v_plate, v.model AS v_model, "
    "e.id AS e_id, e.name AS e_name, e.department AS e_dept, "
    # 시작한 예약에 예약자 본인이 그 차로 겹치게 운행한 기록이 없으면 출발 대기, 끝났으면 미이용.
    # 운행과의 연결은 저장하지 않고 시간 겹침으로 본다. 앱이 예약 id를 보내지 않아도 맞게 나온다.
    "CASE WHEN r.status = 'CONFIRMED' AND r.starts_at <= statement_timestamp() AND NOT EXISTS ("
    " SELECT 1 FROM trip t WHERE t.vehicle_id = r.vehicle_id AND t.employee_id = r.employee_id"
    " AND t.status <> 'CANCELLED' AND t.started_at < r.ends_at"
    " AND COALESCE(t.ended_at, statement_timestamp()) > r.starts_at)"
    " THEN CASE WHEN r.ends_at <= statement_timestamp() THEN 'UNUSED' ELSE 'WAITING' END END AS use_state "
    "FROM reservation r JOIN vehicle v ON v.id = r.vehicle_id JOIN employee e ON e.id = r.employee_id")
_OVERLAP = "r.status = 'CONFIRMED' AND tstzrange(r.starts_at, r.ends_at, '[)') && tstzrange(%(from)s, %(to)s, '[)')"


IN_USE = "EXISTS (SELECT 1 FROM trip t WHERE t.vehicle_id = v.id AND t.status = 'IN_PROGRESS')"
# 남의 예약이 이 시간 안에 시작하면 운행을 시작할 수 없다.
RESERVE_LEAD = timedelta(minutes=10)
_LEAD_SQL = f"interval '{int(RESERVE_LEAD.total_seconds())} seconds'"
_BLOCKING = f"""r.vehicle_id = v.id AND r.status = 'CONFIRMED' AND r.employee_id <> %(me)s
    AND r.starts_at < statement_timestamp() + {_LEAD_SQL} AND statement_timestamp() < r.ends_at"""
RESERVED_BY_OTHER = f"EXISTS (SELECT 1 FROM reservation r WHERE {_BLOCKING})"


def in_use_trip(conn: psycopg.Connection, vehicle_id: UUID) -> dict | None:
    """IN_PROGRESS 운행의 운전자와 시작 시각. 없으면 None."""
    row = conn.execute(
        "SELECT t.id AS trip_id, t.started_at, e.id AS e_id, e.name AS e_name, e.department AS e_dept "
        "FROM trip t JOIN employee e ON e.id = t.employee_id "
        "WHERE t.vehicle_id = %s AND t.status = 'IN_PROGRESS' ORDER BY t.started_at LIMIT 1", (vehicle_id,)).fetchone()
    if row is None:
        return None
    return {"employee": {"id": row["e_id"], "name": row["e_name"], "department": row["e_dept"]},
            "trip_id": row["trip_id"], "started_at": row["started_at"]}


def blocking_reservation(conn: psycopg.Connection, vehicle_id: UUID, me: UUID) -> dict | None:
    """남의 예약 중 지금 진행 중이거나 RESERVE_LEAD 안에 시작하는 것 중 가장 이른 것."""
    return conn.execute(
        "SELECT r.starts_at, r.ends_at, e.name AS employee_name FROM reservation r "
        "JOIN vehicle v ON v.id = r.vehicle_id JOIN employee e ON e.id = r.employee_id "
        f"WHERE v.id = %(vid)s AND {_BLOCKING} ORDER BY r.starts_at LIMIT 1", {"vid": vehicle_id, "me": me}).fetchone()


def _stamp(at: datetime) -> str:
    return f"{at.astimezone(SEOUL):%m/%d %H:%M}"


def in_use_error(trip: dict) -> ApiError:
    name = trip["employee"]["name"]
    return ApiError(409, "VEHICLE_IN_USE", f"{name} 님이 {_stamp(trip['started_at'])}에 운행을 시작한 차량입니다",
                    {"employee": trip["employee"], "trip_id": trip["trip_id"], "started_at": trip["started_at"]})


def reserved_error(row: dict) -> ApiError:
    return ApiError(409, "VEHICLE_RESERVED",
                    f"{row['employee_name']} 님이 {_window(row['starts_at'], row['ends_at'])}에 예약한 차량입니다",
                    {"employee_name": row["employee_name"], "starts_at": row["starts_at"],
                     "ends_at": row["ends_at"]})


def retry_on_conflict[T](work: Callable[[], T], final: Callable[[], ApiError], attempts: int = 3) -> T:
    """배제 제약·행 잠금이 교착(또는 직렬화 실패)하면 트랜잭션 전체를 짧게 다시 시도한다.
    work는 트랜잭션을 스스로 열어야 한다. 끝내 안 되면 500 대신 409로 바꾼다."""
    for attempt in range(attempts):
        try:
            return work()
        except (errors.DeadlockDetected, errors.SerializationFailure):
            time.sleep(random.uniform(0.01, 0.05) * (attempt + 1))
    raise final()


def busy_reservation() -> ApiError:
    return ApiError(409, "RESERVATION_OVERLAP", "이미 예약되었거나 사용 중인 차량입니다", conflicts=[], available_vehicles=[])


def busy_start() -> ApiError:
    return ApiError(409, "VEHICLE_IN_USE", "이미 사용 중이거나 예약된 차량입니다")


def shape(row: dict) -> dict:
    return {
        "id": row["id"], "starts_at": row["starts_at"], "ends_at": row["ends_at"], "purpose": row["purpose"],
        "status": row["status"], "cancel_reason": row["cancel_reason"], "version": row["version"],
        "use_state": row.get("use_state"),
        "vehicle": {"id": row["v_id"], "kind": row["v_kind"], "plate_no": row["v_plate"], "model": row["v_model"]},
        "employee": {"id": row["e_id"], "name": row["e_name"], "department": row["e_dept"]},
    }


def get(conn: psycopg.Connection, reservation_id: UUID) -> dict | None:
    row = conn.execute(_SELECT + " WHERE r.id = %s", (reservation_id,)).fetchone()
    return shape(row) if row else None


def list_reservations(conn: psycopg.Connection, user: User, start: datetime, end: datetime, vehicle_id: UUID | None,
                      mine: bool, include_cancelled: bool) -> list[dict]:
    rows = conn.execute(
        _SELECT + " WHERE tstzrange(r.starts_at, r.ends_at, '[)') && tstzrange(%(from)s, %(to)s, '[)')"
        " AND (%(vehicle)s::uuid IS NULL OR r.vehicle_id = %(vehicle)s)"
        " AND (NOT %(mine)s OR r.employee_id = %(me)s)"
        " AND (%(cancelled)s OR r.status = 'CONFIRMED') ORDER BY r.starts_at, r.id",
        {"from": start, "to": end, "vehicle": vehicle_id, "mine": mine, "me": user.id,
         "cancelled": include_cancelled}).fetchall()
    return [shape(r) for r in rows]


def availability(conn: psycopg.Connection, start: datetime, end: datetime) -> list[dict]:
    vehicles = conn.execute(
        "SELECT id, kind, plate_no, model FROM vehicle v "
        "WHERE kind = 'CORPORATE' AND status = 'ACTIVE' ORDER BY plate_no, id").fetchall()
    conflicts = conn.execute(_SELECT + " WHERE " + _OVERLAP + " ORDER BY r.starts_at, r.id",
                             {"from": start, "to": end}).fetchall()
    by_vehicle: dict[UUID, list[dict]] = {}
    for row in conflicts:
        by_vehicle.setdefault(row["v_id"], []).append(shape(row))
    result = []
    for v in vehicles:
        conflicts_for_vehicle = by_vehicle.get(v["id"], [])
        in_use = in_use_trip(conn, v["id"])
        result.append({"vehicle": v, "available": in_use is None and not conflicts_for_vehicle,
                       "conflicts": conflicts_for_vehicle, "in_use": in_use})
    return result


def vehicle_trips(conn: psycopg.Connection, start: datetime, end: datetime) -> list[dict]:
    """시간표에 그리는 법인차량 운행(취소 제외). 사원에게도 이름과 시각만 준다."""
    rows = conn.execute(
        "SELECT t.id, t.vehicle_id, t.status, t.started_at, t.ended_at, e.id AS e_id, e.name AS e_name, "
        "e.department AS e_dept FROM trip t JOIN vehicle v ON v.id = t.vehicle_id "
        "JOIN employee e ON e.id = t.employee_id "
        "WHERE v.kind = 'CORPORATE' AND t.status <> 'CANCELLED' AND t.started_at < %(to)s "
        "AND (t.ended_at IS NULL OR t.ended_at > %(from)s) ORDER BY t.started_at, t.id",
        {"from": start, "to": end}).fetchall()
    return [{"id": r["id"], "vehicle_id": r["vehicle_id"], "status": r["status"], "started_at": r["started_at"],
             "ended_at": r["ended_at"],
             "employee": {"id": r["e_id"], "name": r["e_name"], "department": r["e_dept"]}} for r in rows]


def _lock_reservable_vehicle(conn: psycopg.Connection, vehicle_id: UUID) -> None:
    """차량 보관·삭제(FOR UPDATE)와 겹치지 않도록 행을 잠근 뒤 상태를 본다.
    같은 차량의 예약을 줄 세우기도 한다. 배제 제약은 동시에 넣은 두 행이 서로를 기다려 교착하므로(20건 동시 시험)
    잠금 없이는 재시도가 바닥나 충돌 목록이 빈 409가 나온다."""
    row = conn.execute("SELECT kind, status FROM vehicle WHERE id = %s FOR UPDATE", (vehicle_id,)).fetchone()
    if row is None:
        raise ApiError(422, "VALIDATION", "차량을 찾을 수 없습니다")
    if row["kind"] != "CORPORATE":
        raise ApiError(422, "VALIDATION", "법인차량만 예약할 수 있습니다")
    if row["status"] != "ACTIVE":
        raise ApiError(409, "INVALID_STATE", "보관된 차량은 예약할 수 없습니다")
    if trip := in_use_trip(conn, vehicle_id):
        raise in_use_error(trip)


def _check_period(start: datetime, end: datetime) -> None:
    if start >= end:
        raise ApiError(422, "VALIDATION", "종료 시각은 시작 시각보다 늦어야 합니다")


def _window(start: datetime, end: datetime) -> str:
    s, e = start.astimezone(SEOUL), end.astimezone(SEOUL)
    return f"{s:%m/%d %H:%M}~{e:%H:%M}" if s.date() == e.date() else f"{s:%m/%d %H:%M}~{e:%m/%d %H:%M}"


def _overlap_error(conn: psycopg.Connection, vehicle_id: UUID, start: datetime, end: datetime,
                   exclude_id: UUID | None) -> ApiError:
    params = {"from": start, "to": end, "vehicle": vehicle_id, "exclude": exclude_id}
    skip = " AND r.id IS DISTINCT FROM %(exclude)s::uuid"
    conflicts = [shape(r) for r in conn.execute(
        _SELECT + " WHERE r.vehicle_id = %(vehicle)s AND " + _OVERLAP + skip + " ORDER BY r.starts_at, r.id",
        params).fetchall()]
    free = conn.execute(
        "SELECT v.id, v.kind, v.plate_no, v.model FROM vehicle v WHERE v.kind = 'CORPORATE' AND v.status = 'ACTIVE' "
        f"AND NOT {IN_USE} "
        "AND v.id <> %(vehicle)s AND NOT EXISTS (SELECT 1 FROM reservation r WHERE r.vehicle_id = v.id AND "
        + _OVERLAP + skip + ") ORDER BY v.plate_no, v.id", params).fetchall()
    if conflicts:
        first = conflicts[0]
        message = f"{first['employee']['name']} 님이 {_window(first['starts_at'], first['ends_at'])}에 예약했습니다"
    else:
        message = "이미 예약된 시간입니다"
    return ApiError(409, "RESERVATION_OVERLAP", message, conflicts=conflicts, available_vehicles=free)


def _pick_employee(conn: psycopg.Connection, user: User, employee_id: UUID | None) -> UUID:
    """예약자를 다른 직원으로 지정하는 것은 관리자만 할 수 있다."""
    if employee_id is None or employee_id == user.id:
        return user.id
    if not user.is_admin:
        raise forbidden("관리자만 예약자를 지정할 수 있습니다")
    row = conn.execute("SELECT active FROM employee WHERE id = %s", (employee_id,)).fetchone()
    if row is None or not row["active"]:
        raise ApiError(422, "VALIDATION", "예약자를 찾을 수 없습니다")
    return employee_id


def create(conn: psycopg.Connection, user: User, vehicle_id: UUID, start: datetime, end: datetime,
           purpose: str | None, employee_id: UUID | None = None) -> dict:
    owner = _pick_employee(conn, user, employee_id)
    _check_period(start, end)
    _lock_reservable_vehicle(conn, vehicle_id)
    try:
        with conn.transaction():  # 세이브포인트. 제약 위반이 나도 같은 트랜잭션으로 겹친 예약을 조회한다
            reservation_id = conn.execute(
                "INSERT INTO reservation (vehicle_id, employee_id, starts_at, ends_at, purpose) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id", (vehicle_id, owner, start, end, purpose)).fetchone()["id"]
    except errors.ExclusionViolation as exc:
        raise _overlap_error(conn, vehicle_id, start, end, None) from exc
    audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action="reservation.create",
                 entity="reservation", entity_id=reservation_id,
                 after={"vehicle_id": vehicle_id, "employee_id": owner, "starts_at": start, "ends_at": end,
                        "purpose": purpose})
    return get(conn, reservation_id)


def _lock_own(conn: psycopg.Connection, reservation_id: UUID) -> dict:
    row = conn.execute("SELECT * FROM reservation WHERE id = %s FOR UPDATE", (reservation_id,)).fetchone()
    if row is None:
        raise not_found("예약을 찾을 수 없습니다")
    return row


def update(conn: psycopg.Connection, user: User, reservation_id: UUID, version: int, changes: dict) -> dict:
    row = _lock_own(conn, reservation_id)
    if row["employee_id"] != user.id and not user.is_admin:
        raise forbidden("예약한 사람만 변경할 수 있습니다")
    if "employee_id" in changes:
        changes["employee_id"] = _pick_employee(conn, user, changes["employee_id"])
    if row["version"] != version:
        raise version_conflict()
    if row["status"] != "CONFIRMED":
        raise ApiError(409, "INVALID_STATE", "취소된 예약은 변경할 수 없습니다")
    new = {k: changes.get(k, row[k]) for k in ("vehicle_id", "employee_id", "starts_at", "ends_at", "purpose")}
    _check_period(new["starts_at"], new["ends_at"])
    _lock_reservable_vehicle(conn, new["vehicle_id"])
    try:
        with conn.transaction():
            conn.execute(
                "UPDATE reservation SET vehicle_id = %(vehicle_id)s, employee_id = %(employee_id)s, starts_at = %(starts_at)s, "
                "ends_at = %(ends_at)s, purpose = %(purpose)s, version = version + 1 WHERE id = %(id)s",
                {**new, "id": reservation_id})
    except errors.ExclusionViolation as exc:
        raise _overlap_error(conn, new["vehicle_id"], new["starts_at"], new["ends_at"], reservation_id) from exc
    changed = [k for k in new if new[k] != row[k]]
    audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action="reservation.update",
                 entity="reservation", entity_id=reservation_id,
                 before={k: row[k] for k in changed}, after={k: new[k] for k in changed})
    return get(conn, reservation_id)


def cancel(conn: psycopg.Connection, user: User, reservation_id: UUID, version: int, reason: str | None) -> dict:
    row = _lock_own(conn, reservation_id)
    if row["employee_id"] != user.id and not user.is_admin:
        raise forbidden("예약한 사람 또는 관리자만 취소할 수 있습니다")
    reason = (reason or "").strip() or None
    if user.is_admin and reason is None:
        raise ApiError(422, "VALIDATION", "취소 사유를 입력해 주세요")
    if row["version"] != version:
        raise version_conflict()
    if row["status"] != "CONFIRMED":
        raise ApiError(409, "INVALID_STATE", "이미 취소된 예약입니다")
    conn.execute("UPDATE reservation SET status = 'CANCELLED', cancelled_by = %s, cancel_reason = %s, "
                 "version = version + 1 WHERE id = %s", (user.id, reason, reservation_id))
    audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action="reservation.cancel",
                 entity="reservation", entity_id=reservation_id, before={"status": "CONFIRMED"},
                 after={"status": "CANCELLED", "cancel_reason": reason})
    return get(conn, reservation_id)
