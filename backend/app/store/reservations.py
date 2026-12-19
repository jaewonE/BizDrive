from datetime import datetime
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
    "e.id AS e_id, e.name AS e_name, e.department AS e_dept "
    "FROM reservation r JOIN vehicle v ON v.id = r.vehicle_id JOIN employee e ON e.id = r.employee_id")
_OVERLAP = "r.status = 'CONFIRMED' AND tstzrange(r.starts_at, r.ends_at, '[)') && tstzrange(%(from)s, %(to)s, '[)')"


def shape(row: dict) -> dict:
    return {
        "id": row["id"], "starts_at": row["starts_at"], "ends_at": row["ends_at"], "purpose": row["purpose"],
        "status": row["status"], "cancel_reason": row["cancel_reason"], "version": row["version"],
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
    vehicles = conn.execute("SELECT id, kind, plate_no, model FROM vehicle WHERE kind = 'CORPORATE' "
                            "AND status = 'ACTIVE' ORDER BY plate_no, id").fetchall()
    conflicts = conn.execute(_SELECT + " WHERE " + _OVERLAP + " ORDER BY r.starts_at, r.id",
                             {"from": start, "to": end}).fetchall()
    by_vehicle: dict[UUID, list[dict]] = {}
    for row in conflicts:
        by_vehicle.setdefault(row["v_id"], []).append(shape(row))
    return [{"vehicle": v, "available": v["id"] not in by_vehicle, "conflicts": by_vehicle.get(v["id"], [])}
            for v in vehicles]


def _lock_reservable_vehicle(conn: psycopg.Connection, vehicle_id: UUID) -> None:
    """차량 보관·삭제(FOR UPDATE)와 겹치지 않도록 행을 잠근 뒤 상태를 본다."""
    row = conn.execute("SELECT kind, status FROM vehicle WHERE id = %s FOR SHARE", (vehicle_id,)).fetchone()
    if row is None:
        raise ApiError(422, "VALIDATION", "차량을 찾을 수 없습니다")
    if row["kind"] != "CORPORATE":
        raise ApiError(422, "VALIDATION", "법인차량만 예약할 수 있습니다")
    if row["status"] != "ACTIVE":
        raise ApiError(409, "INVALID_STATE", "보관된 차량은 예약할 수 없습니다")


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
        "AND v.id <> %(vehicle)s AND NOT EXISTS (SELECT 1 FROM reservation r WHERE r.vehicle_id = v.id AND "
        + _OVERLAP + skip + ") ORDER BY v.plate_no, v.id", params).fetchall()
    if conflicts:
        first = conflicts[0]
        message = f"{first['employee']['name']} 님이 {_window(first['starts_at'], first['ends_at'])}에 예약했습니다"
    else:
        message = "이미 예약된 시간입니다"
    return ApiError(409, "RESERVATION_OVERLAP", message, conflicts=conflicts, available_vehicles=free)


def create(conn: psycopg.Connection, user: User, vehicle_id: UUID, start: datetime, end: datetime,
           purpose: str | None) -> dict:
    _check_period(start, end)
    _lock_reservable_vehicle(conn, vehicle_id)
    try:
        with conn.transaction():  # 세이브포인트. 제약 위반이 나도 같은 트랜잭션으로 겹친 예약을 조회한다
            reservation_id = conn.execute(
                "INSERT INTO reservation (vehicle_id, employee_id, starts_at, ends_at, purpose) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id", (vehicle_id, user.id, start, end, purpose)).fetchone()["id"]
    except errors.ExclusionViolation as exc:
        raise _overlap_error(conn, vehicle_id, start, end, None) from exc
    audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action="reservation.create",
                 entity="reservation", entity_id=reservation_id,
                 after={"vehicle_id": vehicle_id, "starts_at": start, "ends_at": end, "purpose": purpose})
    return get(conn, reservation_id)


def _lock_own(conn: psycopg.Connection, reservation_id: UUID) -> dict:
    row = conn.execute("SELECT * FROM reservation WHERE id = %s FOR UPDATE", (reservation_id,)).fetchone()
    if row is None:
        raise not_found("예약을 찾을 수 없습니다")
    return row


def update(conn: psycopg.Connection, user: User, reservation_id: UUID, version: int, changes: dict) -> dict:
    row = _lock_own(conn, reservation_id)
    if row["employee_id"] != user.id:
        raise forbidden("예약한 사람만 변경할 수 있습니다")
    if row["version"] != version:
        raise version_conflict()
    if row["status"] != "CONFIRMED":
        raise ApiError(409, "INVALID_STATE", "취소된 예약은 변경할 수 없습니다")
    new = {k: changes.get(k, row[k]) for k in ("vehicle_id", "starts_at", "ends_at", "purpose")}
    _check_period(new["starts_at"], new["ends_at"])
    _lock_reservable_vehicle(conn, new["vehicle_id"])
    try:
        with conn.transaction():
            conn.execute(
                "UPDATE reservation SET vehicle_id = %(vehicle_id)s, starts_at = %(starts_at)s, "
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
