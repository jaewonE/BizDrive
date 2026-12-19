from datetime import date
from uuid import UUID

import psycopg

from app.errors import ApiError


def _validate_period(date_from: date, date_to: date) -> None:
    if date_from > date_to:
        raise ApiError(422, "VALIDATION", "시작일이 종료일보다 늦습니다")


def get_stats(
    conn: psycopg.Connection,
    *,
    date_from: date,
    date_to: date,
    vehicle_id: UUID | None = None,
) -> dict:
    _validate_period(date_from, date_to)

    params: list = [date_from, date_to]
    vehicle_filter = ""
    if vehicle_id is not None:
        vehicle_filter = "AND t.vehicle_id = %s"
        params.append(vehicle_id)

    excluded = conn.execute(
        f"""
        SELECT COUNT(*)::int AS cnt
        FROM trip t
        JOIN vehicle v ON v.id = t.vehicle_id
        WHERE v.kind = 'CORPORATE'
          AND t.status <> 'CANCELLED'
          AND t.review_status <> 'CONFIRMED'
          AND t.started_at >= ((%s::date)::timestamp AT TIME ZONE 'Asia/Seoul')
          AND t.started_at < (((%s::date + 1)::timestamp) AT TIME ZONE 'Asia/Seoul')
          {vehicle_filter}
        """,
        params,
    ).fetchone()["cnt"]

    vehicle_rows = conn.execute(
        f"""
        WITH refuel_by_trip AS (
            SELECT
                r.trip_id,
                COALESCE(SUM(r.liters), 0) AS refuel_liters,
                COALESCE(SUM(r.amount), 0) AS refuel_amount,
                COALESCE(SUM(CASE WHEN r.card_type = 'CORPORATE' THEN r.amount ELSE 0 END), 0) AS corporate_card_amount,
                COALESCE(SUM(CASE WHEN r.card_type = 'PERSONAL' THEN r.amount ELSE 0 END), 0) AS personal_card_amount
            FROM refuel r
            WHERE r.deleted_at IS NULL
            GROUP BY r.trip_id
        )
        SELECT
            v.id AS vehicle_id,
            v.kind AS vehicle_kind,
            v.plate_no,
            v.model,
            vco.odo_km AS current_odo_km,
            COALESCE(SUM(t.distance_km), 0)::int AS distance_km,
            COUNT(t.id)::int AS trip_count,
            COALESCE(SUM(rb.refuel_liters), 0)::float8 AS refuel_liters,
            COALESCE(SUM(rb.refuel_amount), 0)::int AS refuel_amount,
            COALESCE(SUM(rb.corporate_card_amount), 0)::int AS corporate_card_amount,
            COALESCE(SUM(rb.personal_card_amount), 0)::int AS personal_card_amount
        FROM trip t
        JOIN vehicle v ON v.id = t.vehicle_id
        LEFT JOIN refuel_by_trip rb ON rb.trip_id = t.id
        LEFT JOIN vehicle_current_odometer vco ON vco.vehicle_id = v.id
        WHERE v.kind = 'CORPORATE'
          AND t.status <> 'CANCELLED'
          AND t.review_status = 'CONFIRMED'
          AND t.started_at >= ((%s::date)::timestamp AT TIME ZONE 'Asia/Seoul')
          AND t.started_at < (((%s::date + 1)::timestamp) AT TIME ZONE 'Asia/Seoul')
          {vehicle_filter}
        GROUP BY v.id, v.kind, v.plate_no, v.model, vco.odo_km
        ORDER BY v.plate_no
        """,
        params,
    ).fetchall()

    user_rows = conn.execute(
        f"""
        SELECT
            t.vehicle_id,
            e.id AS employee_id,
            e.name,
            e.department,
            COUNT(t.id)::int AS trip_count,
            COALESCE(SUM(t.distance_km), 0)::int AS distance_km,
            MIN(t.started_at) AS first_started_at,
            MAX(COALESCE(t.ended_at, t.started_at)) AS last_ended_at
        FROM trip t
        JOIN vehicle v ON v.id = t.vehicle_id
        JOIN employee e ON e.id = t.employee_id
        WHERE v.kind = 'CORPORATE'
          AND t.status <> 'CANCELLED'
          AND t.review_status = 'CONFIRMED'
          AND t.started_at >= ((%s::date)::timestamp AT TIME ZONE 'Asia/Seoul')
          AND t.started_at < (((%s::date + 1)::timestamp) AT TIME ZONE 'Asia/Seoul')
          {vehicle_filter}
        GROUP BY t.vehicle_id, e.id, e.name, e.department
        ORDER BY t.vehicle_id, distance_km DESC, e.name
        """,
        params,
    ).fetchall()

    users_by_vehicle: dict[UUID, list[dict]] = {}
    for row in user_rows:
        users_by_vehicle.setdefault(row["vehicle_id"], []).append(
            {
                "employee": {
                    "id": row["employee_id"],
                    "name": row["name"],
                    "department": row["department"],
                },
                "trip_count": row["trip_count"],
                "distance_km": row["distance_km"],
                "first_started_at": row["first_started_at"],
                "last_ended_at": row["last_ended_at"],
            }
        )

    vehicles = [
        {
            "vehicle": {
                "id": row["vehicle_id"],
                "kind": row["vehicle_kind"],
                "plate_no": row["plate_no"],
                "model": row["model"],
            },
            "current_odo_km": row["current_odo_km"],
            "distance_km": row["distance_km"],
            "trip_count": row["trip_count"],
            "users": users_by_vehicle.get(row["vehicle_id"], []),
            "refuel_liters": row["refuel_liters"],
            "refuel_amount": row["refuel_amount"],
            "corporate_card_amount": row["corporate_card_amount"],
            "personal_card_amount": row["personal_card_amount"],
        }
        for row in vehicle_rows
    ]

    return {
        "excluded_unconfirmed": excluded,
        "vehicles": vehicles,
    }


def get_analysis_metrics(
    conn: psycopg.Connection,
    *,
    date_from: date,
    date_to: date,
) -> list[dict]:
    _validate_period(date_from, date_to)
    rows = conn.execute(
        """
        SELECT
            engine,
            model,
            COUNT(*) FILTER (WHERE outcome = 'ACCEPTED')::int AS accepted,
            COUNT(*) FILTER (WHERE outcome = 'ESCALATED')::int AS escalated,
            COUNT(*) FILTER (WHERE outcome = 'REJECTED')::int AS rejected,
            COUNT(*) FILTER (WHERE outcome = 'ERROR')::int AS error,
            COALESCE(ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY latency_ms)), 0)::int AS p50_ms,
            COALESCE(MAX(latency_ms), 0)::int AS max_ms,
            COALESCE(SUM(cost_usd), 0)::float8 AS cost_usd
        FROM analysis_attempt
        WHERE created_at >= ((%s::date)::timestamp AT TIME ZONE 'Asia/Seoul')
          AND created_at < (((%s::date + 1)::timestamp) AT TIME ZONE 'Asia/Seoul')
        GROUP BY engine, model
        ORDER BY engine, model
        """,
        (date_from, date_to),
    ).fetchall()
    return list(rows)
