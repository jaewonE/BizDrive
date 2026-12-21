#!/bin/bash
# 개발용 PostgreSQL. 사용: dev_db.sh start | stop | reset | create <DB이름>
set -euo pipefail
cd "$(dirname "$0")/.."
BIN=${PG_BIN:-/opt/homebrew/opt/postgresql@17/bin}; DATA=$PWD/.local/pg; PORT=55432
run() { "$BIN/psql" -h localhost -p $PORT -U bizdrive -v ON_ERROR_STOP=1 -q "$@"; }
create() { run -d postgres -c "DROP DATABASE IF EXISTS \"$1\" WITH (FORCE)" -c "CREATE DATABASE \"$1\""; run -d "$1" -f db/schema.sql; }
start() {
  mkdir -p "$PWD/.local"
  [ -d "$DATA" ] || "$BIN/initdb" -D "$DATA" -U bizdrive --auth=trust --locale=C -E UTF8 >/dev/null
  "$BIN/pg_ctl" -D "$DATA" status >/dev/null 2>&1 || "$BIN/pg_ctl" -D "$DATA" -o "-p $PORT -c listen_addresses=localhost -k ''" -l .local/pg.log -w start >/dev/null
}
case "${1:-}" in
  start) start
    if [ "$(run -d postgres -Atc "SELECT count(*) FROM pg_database WHERE datname='bizdrive'")" = 0 ]; then
      run -d postgres -c 'CREATE DATABASE bizdrive'
      run -d bizdrive -1 -f db/schema.sql
    fi
    ;;
  reset) start; create bizdrive ;;
  create) start; create "$2" ;;   # 작업마다 자기 이름의 시험용 DB를 쓴다
  stop) "$BIN/pg_ctl" -D "$DATA" -m fast stop ;;
  *) echo "start | stop | reset | create <이름>"; exit 1 ;;
esac
