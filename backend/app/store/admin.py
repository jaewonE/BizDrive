from uuid import NAMESPACE_DNS, UUID, uuid5

import psycopg
from psycopg.types.json import Json

from app.store import audit

SETTINGS_ENTITY_ID = uuid5(NAMESPACE_DNS, "bizdrive.app_setting")

SETTING_DEFAULTS = {
    "max_distance_km_per_day": 1000,
    "fuel_unit_price": 190,
    "maintenance_due_soon_ratio": 0.9,
    "daily_vlm_call_limit": 300,
    "route_tolerance_km": 50,
}


def list_logs(
    conn: psycopg.Connection,
    *,
    entity: str | None = None,
    entity_id: UUID | None = None,
    before_id: int | None = None,
    limit: int = 50,
) -> list[dict]:
    clauses: list[str] = []
    params: list = []
    if entity is not None:
        clauses.append("a.entity = %s")
        params.append(entity)
    if entity_id is not None:
        clauses.append("a.entity_id = %s")
        params.append(entity_id)
    if before_id is not None:
        clauses.append("a.id < %s")
        params.append(before_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = conn.execute(
        f"""
        SELECT
            a.id,
            a.at,
            a.actor_type,
            e.name AS actor_name,
            a.action,
            a.entity,
            a.entity_id,
            a.before,
            a.after
        FROM audit_log a
        LEFT JOIN employee e ON e.id = a.actor_id
        {where}
        ORDER BY a.id DESC
        LIMIT %s
        """,
        params,
    ).fetchall()
    return list(rows)


def get_settings(conn: psycopg.Connection) -> dict:
    rows = conn.execute("SELECT key, value FROM app_setting").fetchall()
    stored = {row["key"]: row["value"] for row in rows}
    return {
        "max_distance_km_per_day": int(
            stored.get("max_distance_km_per_day", SETTING_DEFAULTS["max_distance_km_per_day"])
        ),
        "fuel_unit_price": int(
            stored.get("fuel_unit_price", SETTING_DEFAULTS["fuel_unit_price"])
        ),
        "maintenance_due_soon_ratio": float(
            stored.get("maintenance_due_soon_ratio", SETTING_DEFAULTS["maintenance_due_soon_ratio"])
        ),
        "daily_vlm_call_limit": int(
            stored.get("daily_vlm_call_limit", SETTING_DEFAULTS["daily_vlm_call_limit"])
        ),
        "route_tolerance_km": int(
            stored.get("route_tolerance_km", SETTING_DEFAULTS["route_tolerance_km"])
        ),
    }


def put_settings(
    conn: psycopg.Connection,
    *,
    values: dict,
    actor_type: str,
    actor_id: UUID,
) -> dict:
    current = get_settings(conn)
    before = {k: current[k] for k in SETTING_DEFAULTS if current[k] != values[k]}
    after = {k: values[k] for k in SETTING_DEFAULTS if current[k] != values[k]}
    for key in SETTING_DEFAULTS:
        conn.execute(
            """
            INSERT INTO app_setting (key, value, updated_at)
            VALUES (%s, %s, now())
            ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
            """,
            (key, Json(values[key])),
        )
    if after.keys() & {"route_tolerance_km", "max_distance_km_per_day"}:
        # 경고는 저장할 때 계산해 두므로 기준이 바뀌면 이미 있는 운행도 다시 계산한다.
        from app.store import trips

        for row in conn.execute(
            "SELECT DISTINCT ON (vehicle_id) id FROM trip WHERE status != 'CANCELLED' ORDER BY vehicle_id"
        ).fetchall():
            trips.refresh(conn, row["id"])
    if before or after:
        audit.record(
            conn,
            actor_type=actor_type,
            actor_id=actor_id,
            action="settings.update",
            entity="app_setting",
            entity_id=SETTINGS_ENTITY_ID,
            before=before,
            after=after,
        )
    return get_settings(conn)
