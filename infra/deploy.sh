#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# 비어 있으면 서버가 가상 데이터로 동작하므로 조용히 배포하지 않는다
ERP_API_URL=$(sed -n 's/^ERP_API_URL=//p' .env)
[ -n "$ERP_API_URL" ] || { echo ".env에 ERP_API_URL이 없습니다"; exit 1; }
export ERP_API_URL
export AWS_DEFAULT_REGION=ap-northeast-2 AWS_REGION=ap-northeast-2 AWS_PAGER=""
db=$(cd backend && uv run --with 'botocore[crt]' python ../infra/bootstrap.py)
read -r host cluster <<< "$db"
images=$(cd backend && uv run --with 'botocore[crt]' python ../infra/build.py)
read -r api analyzer <<< "$images"
template=$(mktemp infra/stack.XXXXXX)
trap 'rm -f "$template"' EXIT
python3 infra/stack.py "$host" "$cluster" "$api" "$analyzer" "${PAGES_ORIGIN:-https://jaewone.github.io}" > "$template"
aws cloudformation deploy --stack-name bizdrive-app --template-file "$template" --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset --disable-rollback
url=$(aws cloudformation describe-stacks --stack-name bizdrive-app --query "Stacks[0].Outputs[?OutputKey=='Endpoint'].OutputValue" --output text)
echo "$url"
curl -fsS --retry 3 "$url/v1/health"
