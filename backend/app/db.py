"""DB 연결. 요청마다 새로 열고 닫는다. 열린 연결이 남으면 Aurora가 자동으로 멈추지 않는다."""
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
    if s.db_auth == "iam":
        import boto3
        token = boto3.client("rds", region_name=s.aws_region).generate_db_auth_token(
            DBHostname=s.db_host, Port=5432, DBUsername=s.db_user)
        return psycopg.connect(host=s.db_host, port=5432, user=s.db_user, password=token, dbname=s.db_name,
                               sslmode="verify-full", sslrootcert=s.db_ca_bundle,
                               connect_timeout=CONNECT_TIMEOUT_S, row_factory=dict_row)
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
