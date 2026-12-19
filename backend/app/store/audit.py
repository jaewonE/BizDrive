from uuid import UUID

import psycopg
from psycopg.types.json import Json


def _dumps(value: dict | None) -> Json | None:
    import json
    return None if value is None else Json(value, dumps=lambda v: json.dumps(v, ensure_ascii=False, default=str))


def record(conn: psycopg.Connection, *, actor_type: str, actor_id: UUID | None, action: str, entity: str,
           entity_id: UUID, before: dict | None = None, after: dict | None = None) -> None:
    """같은 트랜잭션에서 부른다. before/after에는 바뀐 항목만 넣는다. action 예: trip.update, trip.confirm."""
    conn.execute(
        "INSERT INTO audit_log (actor_type, actor_id, action, entity, entity_id, before, after) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (actor_type, actor_id, action, entity, entity_id, _dumps(before), _dumps(after)))
