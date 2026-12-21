#!/bin/bash
# EC2에 올리고 다시 띄운다.
# 사용: SSH_KEY=<키 파일> deploy/deploy.sh <ubuntu@서버IP> <사이트 주소(예: 1-2-3-4.sslip.io)>
set -euo pipefail
cd "$(dirname "$0")/.."
TARGET=$1
SITE_HOST=$2
SSH=(ssh -o StrictHostKeyChecking=accept-new ${SSH_KEY:+-i "$SSH_KEY"})
RSH="${SSH[*]}"

rsync -az --delete -e "$RSH" \
  --exclude .git --exclude .env --exclude '.env.*' --exclude private --exclude mobile \
  --exclude .venv --exclude .local --exclude node_modules --exclude dist --exclude __pycache__ \
  --exclude deploy/.env --exclude deploy/templates \
  ./ "$TARGET:bizdrive/"
"${SSH[@]}" "$TARGET" 'mkdir -p bizdrive/deploy/templates'
rsync -az -e "$RSH" private/templates/corporate-log.xlsx private/templates/personal-expense.xlsx \
  "$TARGET:bizdrive/deploy/templates/"

# 서버 설정은 처음 한 번만 만든다. DB 비밀번호가 바뀌면 기존 DB에 접속할 수 없다.
if ! "${SSH[@]}" "$TARGET" 'test -f bizdrive/deploy/.env'; then
  ENV_FILE=$(mktemp)
  trap 'rm -f "$ENV_FILE"' EXIT
  SITE_HOST=$SITE_HOST backend/.venv/bin/python - "$ENV_FILE" <<'PY'
import os, secrets, sys
from pathlib import Path

local = {}
for line in Path(".env").read_text().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        local[k.strip()] = v.strip()
out = {
    "SITE_HOST": os.environ["SITE_HOST"],
    "POSTGRES_PASSWORD": secrets.token_hex(24),
    "JWT_SECRET": secrets.token_hex(32),
    "LLM_BASE_URL": "https://api.openai.com/v1",
    "LLM_API_KEY": local.get("OPENAI_API_KEY", ""),
    "VLM_MODEL": "gpt-6.1-terra",
    "VLM_REASONING_EFFORT": "medium",
    "KAKAO_REST_API_KEY": local.get("KAKAO_REST_API_KEY", ""),
    "ERP_API_URL": local.get("ERP_API_URL", ""),
    "ERP_API_KEY": local.get("ERP_API_KEY", ""),
}
Path(sys.argv[1]).write_text("".join(f"{k}={v}\n" for k, v in out.items()))
PY
  "${SSH[@]}" "$TARGET" 'umask 077 && cat > bizdrive/deploy/.env' < "$ENV_FILE"
fi

"${SSH[@]}" "$TARGET" 'cd bizdrive/deploy && sudo docker compose up -d --build --remove-orphans && sudo docker image prune -f >/dev/null'
echo "배포 완료: https://$SITE_HOST"
