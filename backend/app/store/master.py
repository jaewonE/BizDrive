import psycopg


def _like(q: str) -> str:
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_employees(conn: psycopg.Connection, q: str | None) -> list[dict]:
    pattern = _like(q) if q else None
    return conn.execute(
        "SELECT id, name, department FROM employee WHERE active "
        "AND (%(p)s::text IS NULL OR name ILIKE %(p)s OR department ILIKE %(p)s) ORDER BY name, id",
        {"p": pattern}).fetchall()


def list_projects(conn: psycopg.Connection, q: str | None) -> list[dict]:
    pattern = _like(q) if q else None
    return conn.execute(
        "SELECT id, code, name FROM project WHERE active "
        "AND (%(p)s::text IS NULL OR code ILIKE %(p)s OR name ILIKE %(p)s) ORDER BY code",
        {"p": pattern}).fetchall()
