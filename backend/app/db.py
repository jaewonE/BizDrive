"""DB 연결. 요청마다 새로 열고 닫는다."""
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings

CONNECT_TIMEOUT_S = 20


class DbWaking(Exception):
    """연결 시간 초과. API는 503 DB_WAKING으로 바꾼다."""


def _connect() -> psycopg.Connection:
    s = get_settings()
    return psycopg.connect(s.database_url, connect_timeout=CONNECT_TIMEOUT_S, row_factory=dict_row)


@contextmanager
def transaction() -> Iterator[psycopg.Connection]:
    """블록이 끝나면 커밋하고 예외가 나면 되돌린 뒤 연결을 닫는다."""
    try:
        conn = _connect()
    except psycopg.OperationalError as exc:
        raise DbWaking from exc
    with conn:
        yield conn
