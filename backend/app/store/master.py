import psycopg

from app.ports import ExternalProject


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_employees(conn: psycopg.Connection, q: str | None) -> list[dict]:
    pattern = _like(q) if q else None
    return conn.execute(
        "SELECT id, name, department FROM employee WHERE active "
        "AND (%(p)s::text IS NULL OR name ILIKE %(p)s OR department ILIKE %(p)s) ORDER BY name, id",
        {"p": pattern},
    ).fetchall()


def recent_projects(conn: psycopg.Connection) -> list[dict]:
    return conn.execute(
        "SELECT p.id, p.code, p.name, (NOT p.active) AS completed "
        "FROM project p "
        "JOIN ("
        "  SELECT project_id, max(started_at) AS last_used "
        "  FROM trip WHERE project_id IS NOT NULL AND status <> 'CANCELLED' "
        "  GROUP BY project_id"
        ") recent ON recent.project_id = p.id "
        "ORDER BY recent.last_used DESC, p.code "
        "LIMIT 10"
    ).fetchall()


def upsert_projects(conn: psycopg.Connection, items: list[ExternalProject]) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()
    for p in items:
        if p.code in seen:
            continue
        seen.add(p.code)
        row = conn.execute(
            "INSERT INTO project (code, name, active) VALUES (%s, %s, %s) "
            "ON CONFLICT (code) DO UPDATE SET name = EXCLUDED.name, active = EXCLUDED.active "
            "RETURNING id, code, name, (NOT active) AS completed",
            (p.code, p.name, p.active),
        ).fetchone()
        rows.append(row)
    rows.sort(key=lambda r: r["completed"])
    return rows[:10]


def search_saved_projects(conn: psycopg.Connection, q: str) -> list[dict]:
    pattern = _like(q)
    return conn.execute(
        "SELECT id, code, name, (NOT active) AS completed FROM project "
        "WHERE code ILIKE %(p)s OR name ILIKE %(p)s "
        "ORDER BY active DESC, code LIMIT 10",
        {"p": pattern},
    ).fetchall()
