from uuid import UUID

import psycopg
from psycopg import errors

from app.api.deps import User
from app.errors import ApiError, forbidden, not_found
from app.store import audit

_SELECT = (
    "SELECT v.id, v.kind, v.plate_no, v.model, v.status, v.owner_id, o.odo_km AS current_odo_km "
    "FROM vehicle v LEFT JOIN vehicle_current_odometer o ON o.vehicle_id = v.id")


def get(conn: psycopg.Connection, vehicle_id: UUID) -> dict | None:
    return conn.execute(_SELECT + " WHERE v.id = %s", (vehicle_id,)).fetchone()


def list_visible(conn: psycopg.Connection, user: User, kind: str | None, include_archived: bool) -> list[dict]:
    return conn.execute(
        _SELECT + " WHERE (%(admin)s OR v.kind = 'CORPORATE' OR v.owner_id = %(me)s)"
        " AND (%(kind)s::text IS NULL OR v.kind = %(kind)s)"
        " AND (%(archived)s OR v.status = 'ACTIVE') ORDER BY v.kind, v.plate_no, v.id",
        {"admin": user.is_admin, "me": user.id, "kind": kind, "archived": include_archived}).fetchall()


def _duplicate_plate() -> ApiError:
    return ApiError(409, "DUPLICATE_PLATE", "이미 등록된 차량 번호입니다")


def create(conn: psycopg.Connection, user: User, kind: str, plate_no: str, model: str) -> dict:
    if kind == "CORPORATE" and not user.is_admin:
        raise forbidden("법인차량은 관리자만 등록할 수 있습니다")
    owner = user.id if kind == "PERSONAL" else None
    try:
        with conn.transaction():
            vehicle_id = conn.execute(
                "INSERT INTO vehicle (kind, plate_no, model, owner_id) VALUES (%s, %s, %s, %s) RETURNING id",
                (kind, plate_no, model, owner)).fetchone()["id"]
    except errors.UniqueViolation as exc:
        raise _duplicate_plate() from exc
    audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action="vehicle.create", entity="vehicle",
                 entity_id=vehicle_id, after={"kind": kind, "plate_no": plate_no, "model": model})
    return get(conn, vehicle_id)


def _may_manage(user: User, vehicle: dict) -> bool:
    """법인차량은 관리자, 개인차량은 소유자만 바꾼다."""
    return user.is_admin if vehicle["kind"] == "CORPORATE" else vehicle["owner_id"] == user.id


def _visible_or_404(user: User, vehicle: dict | None) -> dict:
    if vehicle is None or (vehicle["kind"] == "PERSONAL" and vehicle["owner_id"] != user.id and not user.is_admin):
        raise not_found("차량을 찾을 수 없습니다")
    return vehicle


def update(conn: psycopg.Connection, user: User, vehicle_id: UUID, changes: dict[str, str]) -> dict:
    vehicle = _visible_or_404(user, get(conn, vehicle_id))
    if not _may_manage(user, vehicle):
        raise forbidden("이 차량을 수정할 수 없습니다")
    if vehicle["status"] != "ACTIVE":
        raise ApiError(409, "INVALID_STATE", "보관된 차량은 수정할 수 없습니다")
    try:
        with conn.transaction():
            conn.execute("UPDATE vehicle SET plate_no = %s, model = %s WHERE id = %s",
                         (changes.get("plate_no", vehicle["plate_no"]), changes.get("model", vehicle["model"]),
                          vehicle_id))
    except errors.UniqueViolation as exc:
        raise _duplicate_plate() from exc
    changed = {k: v for k, v in changes.items() if v != vehicle[k]}
    if changed:
        audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action="vehicle.update", entity="vehicle",
                     entity_id=vehicle_id, before={k: vehicle[k] for k in changed}, after=changed)
    return get(conn, vehicle_id)


def delete(conn: psycopg.Connection, user: User, vehicle_id: UUID) -> str:
    vehicle = _visible_or_404(user, get(conn, vehicle_id))
    if not _may_manage(user, vehicle):
        raise forbidden("이 차량을 삭제할 수 없습니다")
    # 예약 생성이 같은 행을 FOR SHARE로 잡으므로, 여기서 잠근 뒤 보면 동시에 들어온 예약도 놓치지 않는다.
    conn.execute("SELECT 1 FROM vehicle WHERE id = %s FOR UPDATE", (vehicle_id,))
    if conn.execute("SELECT 1 FROM reservation WHERE vehicle_id = %s AND status = 'CONFIRMED' AND ends_at > now() "
                    "LIMIT 1", (vehicle_id,)).fetchone():
        raise ApiError(409, "VEHICLE_HAS_RESERVATIONS", "앞으로의 예약이 있어 삭제할 수 없습니다. 예약을 먼저 취소하세요")
    has_history = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM trip WHERE vehicle_id = %(v)s) "
        "OR EXISTS (SELECT 1 FROM reservation WHERE vehicle_id = %(v)s) "
        "OR EXISTS (SELECT 1 FROM maintenance_item WHERE vehicle_id = %(v)s) AS h", {"v": vehicle_id}).fetchone()["h"]
    before = {"plate_no": vehicle["plate_no"], "model": vehicle["model"], "status": vehicle["status"]}
    if has_history:
        conn.execute("UPDATE vehicle SET status = 'ARCHIVED' WHERE id = %s", (vehicle_id,))
        result, after = "ARCHIVED", {"status": "ARCHIVED"}
    else:
        conn.execute("DELETE FROM vehicle WHERE id = %s", (vehicle_id,))
        result, after = "DELETED", None
    audit.record(conn, actor_type=user.actor_type, actor_id=user.id, action=f"vehicle.{result.lower()}",
                 entity="vehicle", entity_id=vehicle_id, before=before, after=after)
    return result
