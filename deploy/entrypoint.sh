#!/bin/bash
set -euo pipefail
until pg_isready -q -d "$DATABASE_URL"; do sleep 1; done
sql() { psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -q "$@"; }
if [ "$(sql -Atc "SELECT to_regclass('public.employee') IS NOT NULL")" = f ]; then
  sql -1 -f db/schema.sql
else
  for migration in db/migrations/*.sql; do
    sql -1 -f "$migration"
  done
fi
if [ "$(sql -Atc 'SELECT count(*) FROM employee')" = 0 ]; then
  python -m app.sync || echo "직원과 차량 정보를 가져오지 못했습니다. ERP 설정을 확인해 주세요."
fi
python -m app.store.maintenance_defaults || echo "정비 정책 기본값을 채우지 못했습니다."
mkdir -p /data/storage/templates
for template in corporate-log.xlsx personal-expense.xlsx; do
  if [ ! -f "/data/storage/templates/$template" ] && [ -f "/templates/$template" ]; then
    cp "/templates/$template" "/data/storage/templates/$template"
  fi
done
# 앱 컨테이너는 Caddy만 접근하므로 전달 헤더를 모두 믿는다
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 \
  --proxy-headers --forwarded-allow-ips '*'
