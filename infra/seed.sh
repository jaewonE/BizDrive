#!/usr/bin/env bash
# 운영 DB에 직원·프로젝트·법인차량을 넣고(이미 있으면 건너뜀) 공개용 엑셀 양식을 비공개 S3에 올린다.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=ap-northeast-2 AWS_PAGER=""
DB_HOST=$(aws rds describe-db-clusters --db-cluster-identifier bizdrive --query 'DBClusters[0].Endpoint' --output text)
BUCKET=$(aws cloudformation describe-stack-resources --stack-name bizdrive-app --query "StackResources[?ResourceType=='AWS::S3::Bucket'].PhysicalResourceId | [0]" --output text)
(cd backend && DB_AUTH=iam DB_HOST="$DB_HOST" DB_CA_BUNDLE="$(uv run python -c 'import certifi; print(certifi.where())')" uv run --with 'botocore[crt]' python -m app.sync)
for name in corporate-log personal-expense; do
  aws s3 cp "private/templates/$name.xlsx" "s3://$BUCKET/templates/$name.xlsx" --only-show-errors
done
aws s3 ls "s3://$BUCKET/templates/"
