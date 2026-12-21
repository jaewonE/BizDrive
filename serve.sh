#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
BUILD=0
PUBLIC=0
for arg in "$@"; do
  case "$arg" in
    --build) BUILD=1 ;;
    --public) PUBLIC=1 ;;
    *) echo "사용법: ./serve.sh [--build] [--public]"; exit 1 ;;
  esac
done

PORT=${PORT:-8000}
if ! [[ "$PORT" =~ ^[0-9]{1,5}$ ]] || [ "$PORT" -lt 1 ] || [ "$PORT" -gt 65535 ]; then
  echo "PORT는 1~65535 사이의 숫자여야 합니다."
  exit 1
fi
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "포트 $PORT 사용 중입니다. 다른 포트를 지정해 주세요."
  exit 1
fi
if [ "$PUBLIC" = 1 ] && ! command -v cloudflared >/dev/null; then
  echo "cloudflared가 필요합니다. brew install cloudflared"
  exit 1
fi

cd backend
uv sync
scripts/dev_db.sh start
PG_BIN=${PG_BIN:-/opt/homebrew/opt/postgresql@17/bin}
sql() { "$PG_BIN/psql" -h localhost -p 55432 -U bizdrive -v ON_ERROR_STOP=1 -q "$@"; }
if [ "$(sql -d postgres -Atc "SELECT count(*) FROM pg_database WHERE datname='bizdrive_live'")" = 0 ]; then
  sql -d postgres -c 'CREATE DATABASE bizdrive_live'
fi
if [ "$(sql -d bizdrive_live -Atc "SELECT to_regclass('public.employee') IS NOT NULL")" = f ]; then
  sql -d bizdrive_live -1 -f db/schema.sql
else
  for migration in db/migrations/*.sql; do
    [ -f "$migration" ] || continue
    sql -d bizdrive_live -1 -f "$migration"
  done
fi
export DATABASE_URL=postgresql://bizdrive@localhost:55432/bizdrive_live
export LOCAL_DIR=.local
export WEB_DIST=../web/dist
mkdir -p .local/storage/templates
if [ ! -s .local/jwt_secret ]; then
  (umask 077; openssl rand -hex 32 > .local/jwt_secret)
fi
chmod 600 .local/jwt_secret
export JWT_SECRET="$(cat .local/jwt_secret)"
export PUBLIC_BASE_URL="http://localhost:$PORT"

if [ "$(sql -d bizdrive_live -Atc 'SELECT count(*) FROM employee')" = 0 ]; then
  if ! .venv/bin/python -m app.sync >/dev/null 2>&1; then
    echo "직원과 차량 정보를 가져오지 못했습니다. ERP 설정을 확인해 주세요."
  fi
fi
for template in corporate-log.xlsx personal-expense.xlsx; do
  if [ ! -f ".local/storage/templates/$template" ]; then
    if [ -f "../private/templates/$template" ]; then
      cp "../private/templates/$template" ".local/storage/templates/$template"
    else
      echo "엑셀 양식이 없습니다: $template"
    fi
  fi
done

if [ "$BUILD" = 1 ] || [ ! -f ../web/dist/index.html ]; then
  (
    cd ../web
    [ -d node_modules ] || npm ci
    VITE_API_URL='' VITE_BASE='/' npm run build
  )
fi

WIFI_DEVICE="$(networksetup -listallhardwareports | awk '/Hardware Port: Wi-Fi/{getline; print $2; exit}')"
WIFI_IP=""
if [ -n "$WIFI_DEVICE" ]; then
  WIFI_IP="$(ipconfig getifaddr "$WIFI_DEVICE" 2>/dev/null || true)"
fi
if [ -n "$WIFI_IP" ]; then
  echo "Wi-Fi 접속: http://$WIFI_IP:$PORT"
else
  echo "Wi-Fi 접속 주소를 확인할 수 없습니다."
fi
echo "이름 접속: http://$(scutil --get LocalHostName).local:$PORT"

server=("$ROOT/backend/.venv/bin/uvicorn" app.main:app --host 0.0.0.0 --port "$PORT"
        --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1)
if [ "$PUBLIC" = 0 ]; then
  exec caffeinate -is "${server[@]}"
fi

SERVER_PID=""
CAFFEINATE_PID=""
TUNNEL_PID=""
WATCH_PID=""
TUNNEL_LOG="$(mktemp "$ROOT/backend/.local/tunnel.XXXXXX")"
cleanup() {
  for pid in "$WATCH_PID" "$TUNNEL_PID" "$SERVER_PID" "$CAFFEINATE_PID"; do
    if [ -n "$pid" ]; then
      kill "$pid" 2>/dev/null || true
      wait "$pid" 2>/dev/null || true
    fi
  done
  rm "$TUNNEL_LOG"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

"${server[@]}" &
SERVER_PID=$!
caffeinate -is -w "$SERVER_PID" &
CAFFEINATE_PID=$!
cloudflared tunnel --url "http://localhost:$PORT" >"$TUNNEL_LOG" 2>&1 &
TUNNEL_PID=$!
(
  while kill -0 "$TUNNEL_PID" 2>/dev/null; do
    public_url="$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$TUNNEL_LOG" | head -n 1 || true)"
    if [ -n "$public_url" ]; then
      echo "===== 외부 접속: $public_url ====="
      exit 0
    fi
    sleep 1
  done
  echo "외부 터널 연결 실패"
) &
WATCH_PID=$!
wait "$SERVER_PID"
