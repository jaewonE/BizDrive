from datetime import date
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg

from app.errors import ApiError, not_found
from app.store import audit

MaintenanceKind = Literal["ENGINE_OIL", "AIR_CLEANER", "CABIN_FILTER", "BRAKE_OIL", "TIRE"]
MaintenanceState = Literal["NOT_SET", "OK", "DUE_SOON", "OVERDUE"]

KINDS: tuple[MaintenanceKind, ...] = ("ENGINE_OIL", "AIR_CLEANER", "CABIN_FILTER", "BRAKE_OIL", "TIRE")
STATE_ORDER: dict[str, int] = {"OVERDUE": 0, "DUE_SOON": 1, "OK": 2, "NOT_SET": 3}


def _due_soon_ratio(conn: psycopg.Connection) -> float:
    row = conn.execute(
        "SELECT value FROM app_setting WHERE key = 'maintenance_due_soon_ratio'"
    ).fetchone()
    if row is None or row["value"] is None:
        return 0.9
    return float(row["value"])


def _calc_state(
    interval_km: int | None, elapsed_km: int | None, due_soon_ratio: float
) -> MaintenanceState:
    if interval_km is None:
        return "NOT_SET"
    if elapsed_km is None:
        return "OK"
    if elapsed_km >= interval_km:
        return "OVERDUE"
    if elapsed_km >= interval_km * due_soon_ratio:
        return "DUE_SOON"
    return "OK"


def _build_status(row: dict, due_soon_ratio: float) -> dict:
    interval_km = row["interval_km"]
    last_odometer_km = row["last_odometer_km"]
    current_odo_km = row["current_odo_km"]
    elapsed_km = (
        current_odo_km - last_odometer_km
        if current_odo_km is not None and last_odometer_km is not None
        else None
    )
    return {
        "vehicle": {
            "id": row["vehicle_id"],
            "kind": row["vehicle_kind"],
            "plate_no": row["plate_no"],
            "model": row["model"],
        },
        "kind": row["kind"],
        "interval_km": interval_km,
        "last_replaced_on": row["last_replaced_on"],
        "last_odometer_km": last_odometer_km,
        "current_odo_km": current_odo_km,
        "elapsed_km": elapsed_km,
        "state": _calc_state(interval_km, elapsed_km, due_soon_ratio),
    }


def _get_status(
    conn: psycopg.Connection, vehicle_id: UUID, kind: MaintenanceKind
) -> dict:
    ratio = _due_soon_ratio(conn)
    row = conn.execute(
        """
        SELECT
            v.id AS vehicle_id,
            v.kind AS vehicle_kind,
            v.plate_no,
            v.model,
            %s::text AS kind,
            COALESCE(mi.interval_km, mp.interval_km) AS interval_km,
            lr.replaced_on AS last_replaced_on,
            lr.odometer_km AS last_odometer_km,
            vco.odo_km AS current_odo_km
        FROM vehicle v
        LEFT JOIN maintenance_item mi
            ON mi.vehicle_id = v.id AND mi.kind = %s
        LEFT JOIN maintenance_policy mp
            ON mp.model = v.model AND mp.kind = %s
        LEFT JOIN LATERAL (
            SELECT mr.replaced_on, mr.odometer_km
            FROM maintenance_record mr
            WHERE mr.item_id = mi.id
            ORDER BY mr.replaced_on DESC, mr.odometer_km DESC, mr.created_at DESC
            LIMIT 1
        ) lr ON true
        LEFT JOIN vehicle_current_odometer vco
            ON vco.vehicle_id = v.id
        WHERE v.id = %s
        """,
        (kind, kind, kind, vehicle_id),
    ).fetchone()
    if row is None:
        raise not_found("차량을 찾을 수 없습니다")
    return _build_status(row, ratio)


def _require_corporate_vehicle(conn: psycopg.Connection, vehicle_id: UUID) -> None:
    row = conn.execute(
        "SELECT kind FROM vehicle WHERE id = %s", (vehicle_id,)
    ).fetchone()
    if row is None:
        raise not_found("차량을 찾을 수 없습니다")
    if row["kind"] != "CORPORATE":
        raise ApiError(422, "VALIDATION", "법인차량만 정비를 관리할 수 있습니다")


def list_maintenance(conn: psycopg.Connection) -> list[dict]:
    ratio = _due_soon_ratio(conn)
    rows = conn.execute(
        """
        SELECT
            v.id AS vehicle_id,
            v.kind AS vehicle_kind,
            v.plate_no,
            v.model,
            k.kind,
            COALESCE(mi.interval_km, mp.interval_km) AS interval_km,
            lr.replaced_on AS last_replaced_on,
            lr.odometer_km AS last_odometer_km,
            vco.odo_km AS current_odo_km
        FROM vehicle v
        CROSS JOIN (VALUES ('ENGINE_OIL'), ('AIR_CLEANER'), ('CABIN_FILTER'), ('BRAKE_OIL'), ('TIRE')) AS k(kind)
        LEFT JOIN maintenance_item mi
            ON mi.vehicle_id = v.id AND mi.kind = k.kind
        LEFT JOIN maintenance_policy mp
            ON mp.model = v.model AND mp.kind = k.kind
        LEFT JOIN LATERAL (
            SELECT mr.replaced_on, mr.odometer_km
            FROM maintenance_record mr
            WHERE mr.item_id = mi.id
            ORDER BY mr.replaced_on DESC, mr.odometer_km DESC, mr.created_at DESC
            LIMIT 1
        ) lr ON true
        LEFT JOIN vehicle_current_odometer vco
            ON vco.vehicle_id = v.id
        WHERE v.kind = 'CORPORATE' AND v.status = 'ACTIVE'
          AND (mi.id IS NOT NULL OR mp.kind IS NOT NULL)
        ORDER BY v.plate_no, k.kind
        """
    ).fetchall()
    items = [_build_status(row, ratio) for row in rows]
    items.sort(key=lambda item: (STATE_ORDER[item["state"]], item["vehicle"]["plate_no"], item["kind"]))
    return items


def set_interval(
    conn: psycopg.Connection,
    *,
    vehicle_id: UUID,
    kind: MaintenanceKind,
    interval_km: int,
    actor_type: str,
    actor_id: UUID,
) -> dict:
    _require_corporate_vehicle(conn, vehicle_id)
    prev = conn.execute(
        "SELECT id, interval_km FROM maintenance_item WHERE vehicle_id = %s AND kind = %s",
        (vehicle_id, kind),
    ).fetchone()
    if prev is None:
        row = conn.execute(
            """
            INSERT INTO maintenance_item (vehicle_id, kind, interval_km)
            VALUES (%s, %s, %s)
            RETURNING id
            """,
            (vehicle_id, kind, interval_km),
        ).fetchone()
        item_id = row["id"]
        before = None
    else:
        item_id = prev["id"]
        before = {"interval_km": prev["interval_km"]}
        conn.execute(
            "UPDATE maintenance_item SET interval_km = %s WHERE id = %s",
            (interval_km, item_id),
        )
    audit.record(
        conn,
        actor_type=actor_type,
        actor_id=actor_id,
        action="maintenance.interval",
        entity="maintenance_item",
        entity_id=item_id,
        before=before,
        after={"vehicle_id": str(vehicle_id), "kind": kind, "interval_km": interval_km},
    )
    return _get_status(conn, vehicle_id, kind)


def list_records(
    conn: psycopg.Connection, vehicle_id: UUID, kind: MaintenanceKind
) -> list[dict]:
    _require_corporate_vehicle(conn, vehicle_id)
    rows = conn.execute(
        """
        SELECT mr.id, mr.replaced_on, mr.odometer_km, mr.note
        FROM maintenance_record mr
        JOIN maintenance_item mi ON mi.id = mr.item_id
        WHERE mi.vehicle_id = %s AND mi.kind = %s
        ORDER BY mr.replaced_on DESC, mr.odometer_km DESC, mr.created_at DESC
        """,
        (vehicle_id, kind),
    ).fetchall()
    return list(rows)


def _last_odometer_on_or_before(
    conn: psycopg.Connection, vehicle_id: UUID, replaced_on: date
) -> int | None:
    row = conn.execute(
        """
        SELECT odo_km
        FROM (
            SELECT departure_odo_km AS odo_km, started_at AS observed_at, 0 AS ord, created_at
            FROM trip
            WHERE vehicle_id = %s
              AND status <> 'CANCELLED'
              AND departure_odo_km IS NOT NULL
              AND started_at < (((%s::date + 1)::timestamp) AT TIME ZONE 'Asia/Seoul')
            UNION ALL
            SELECT arrival_odo_km AS odo_km, ended_at AS observed_at, 1 AS ord, created_at
            FROM trip
            WHERE vehicle_id = %s
              AND status <> 'CANCELLED'
              AND arrival_odo_km IS NOT NULL
              AND ended_at IS NOT NULL
              AND ended_at < (((%s::date + 1)::timestamp) AT TIME ZONE 'Asia/Seoul')
        ) o
        ORDER BY observed_at DESC, ord DESC, created_at DESC
        LIMIT 1
        """,
        (vehicle_id, replaced_on, vehicle_id, replaced_on),
    ).fetchone()
    return None if row is None else row["odo_km"]


def add_record(
    conn: psycopg.Connection,
    *,
    vehicle_id: UUID,
    kind: MaintenanceKind,
    replaced_on: date,
    odometer_km: int | None,
    note: str | None,
    actor_type: str,
    actor_id: UUID,
) -> dict:
    _require_corporate_vehicle(conn, vehicle_id)
    resolved_odo = odometer_km
    if resolved_odo is None:
        resolved_odo = _last_odometer_on_or_before(conn, vehicle_id, replaced_on)
        if resolved_odo is None:
            raise ApiError(
                422,
                "ODOMETER_REQUIRED",
                "해당 날짜 이전의 주행거리가 없습니다. 계기판 수치를 입력해 주세요",
            )
    conn.execute(
        """
        INSERT INTO maintenance_item (vehicle_id, kind, interval_km)
        VALUES (%s, %s, NULL)
        ON CONFLICT (vehicle_id, kind) DO NOTHING
        """,
        (vehicle_id, kind),
    )
    item = conn.execute(
        "SELECT id FROM maintenance_item WHERE vehicle_id = %s AND kind = %s",
        (vehicle_id, kind),
    ).fetchone()
    rec = conn.execute(
        """
        INSERT INTO maintenance_record (item_id, replaced_on, odometer_km, note, created_by)
        VALUES (%s, %s, %s, %s, %s)
        RETURNING id
        """,
        (item["id"], replaced_on, resolved_odo, note, actor_id),
    ).fetchone()
    audit.record(
        conn,
        actor_type=actor_type,
        actor_id=actor_id,
        action="maintenance.record",
        entity="maintenance_record",
        entity_id=rec["id"],
        before=None,
        after={
            "vehicle_id": str(vehicle_id),
            "kind": kind,
            "replaced_on": replaced_on.isoformat(),
            "odometer_km": resolved_odo,
            "note": note,
        },
    )
    return _get_status(conn, vehicle_id, kind)


def list_policies(conn: psycopg.Connection) -> list[dict]:
    models = conn.execute(
        """
        SELECT model, count(*)::int AS vehicle_count
        FROM vehicle
        WHERE kind = 'CORPORATE' AND status = 'ACTIVE'
        GROUP BY model
        ORDER BY model
        """
    ).fetchall()
    policies: dict[str, list[dict]] = {}
    for row in conn.execute(
        "SELECT model, kind, interval_km FROM maintenance_policy ORDER BY model"
    ).fetchall():
        policies.setdefault(row["model"], []).append(
            {"kind": row["kind"], "interval_km": row["interval_km"]}
        )
    order = {kind: i for i, kind in enumerate(KINDS)}
    return [
        {
            "model": row["model"],
            "vehicle_count": row["vehicle_count"],
            "items": sorted(policies.get(row["model"], []), key=lambda item: order[item["kind"]]),
        }
        for row in models
    ]


def set_policy(
    conn: psycopg.Connection,
    *,
    model: str,
    items: list[dict],
    actor_type: str,
    actor_id: UUID,
) -> dict:
    known = conn.execute(
        "SELECT 1 FROM vehicle WHERE kind = 'CORPORATE' AND status = 'ACTIVE' AND model = %s LIMIT 1",
        (model,),
    ).fetchone()
    if known is None:
        raise not_found("해당 차종의 법인차량이 없습니다")
    before = {
        row["kind"]: row["interval_km"]
        for row in conn.execute(
            "SELECT kind, interval_km FROM maintenance_policy WHERE model = %s", (model,)
        ).fetchall()
    }
    after = {item["kind"]: item["interval_km"] for item in items}
    conn.execute(
        "DELETE FROM maintenance_policy WHERE model = %s AND NOT (kind = ANY(%s))",
        (model, list(after)),
    )
    for kind, interval_km in after.items():
        conn.execute(
            """
            INSERT INTO maintenance_policy (model, kind, interval_km)
            VALUES (%s, %s, %s)
            ON CONFLICT (model, kind) DO UPDATE SET interval_km = EXCLUDED.interval_km
            """,
            (model, kind, interval_km),
        )
    if before != after:
        audit.record(
            conn,
            actor_type=actor_type,
            actor_id=actor_id,
            action="maintenance.policy",
            entity="maintenance_policy",
            entity_id=uuid5(NAMESPACE_URL, f"maintenance_policy:{model}"),
            before=before,
            after=after,
        )
    return next(policy for policy in list_policies(conn) if policy["model"] == model)
