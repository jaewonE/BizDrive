import io
import json
import sys
import time
import uuid
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

region = "ap-northeast-2"
session = boto3.Session(region_name=region)
account = session.client("sts").get_caller_identity()["Account"]
registry = f"{account}.dkr.ecr.{region}.amazonaws.com"
name = "bizdrive-build"
bucket = f"{name}-{account}-{region}"
s3 = session.client("s3")
iam = session.client("iam")
ecr = session.client("ecr")
cb = session.client("codebuild")
tag = uuid.uuid4().hex
source = f"source/{tag}.zip"
targets = ["bizdrive-api", "bizdrive-analyzer"]


def archive():
    data = io.BytesIO()
    paths = [Path(x) for x in ("Dockerfile", "pyproject.toml", "uv.lock")]
    for folder, pattern in [("app", "*.py"), ("db", "*.sql")]:
        paths.extend(Path(folder).rglob(pattern))
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for path in paths:
            if any(p.startswith(".") or p in {"private", "__pycache__"} for p in path.parts):
                continue
            if path.resolve() != Path.cwd() / path:
                raise ValueError("심볼릭 링크는 허용되지 않습니다")
            path.read_text()
            z.write(path)
        if "app/worker.py" not in z.namelist():
            raise SystemExit("worker.py가 없습니다")
    return data.getvalue()


def policy(*statements):
    return json.dumps({"Version": "2012-10-17", "Statement": statements})


def allow(actions, resources):
    return {"Effect": "Allow", "Action": actions, "Resource": resources}


payload = archive()
try:
    s3.head_bucket(Bucket=bucket, ExpectedBucketOwner=account)
except ClientError as exc:
    if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
        raise
    s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": region})
s3.put_public_access_block(
    Bucket=bucket,
    PublicAccessBlockConfiguration={
        "BlockPublicAcls": True,
        "IgnorePublicAcls": True,
        "BlockPublicPolicy": True,
        "RestrictPublicBuckets": True,
    },
)
s3.put_object(Bucket=bucket, Key=source, Body=payload, ServerSideEncryption="AES256")
for repo in targets:
    try:
        ecr.describe_repositories(repositoryNames=[repo])
    except ecr.exceptions.RepositoryNotFoundException:
        ecr.create_repository(repositoryName=repo)
try:
    role = iam.get_role(RoleName=name)["Role"]
except iam.exceptions.NoSuchEntityException:
    role = iam.create_role(
        RoleName=name,
        AssumeRolePolicyDocument=policy(
            {
                "Effect": "Allow",
                "Principal": {"Service": "codebuild.amazonaws.com"},
                "Action": "sts:AssumeRole",
                "Condition": {
                    "ArnEquals": {"aws:SourceArn": f"arn:aws:codebuild:{region}:{account}:project/{name}"}
                },
            }
        ),
    )["Role"]
iam.put_role_policy(
    RoleName=name,
    PolicyName=name,
    PolicyDocument=policy(
        allow(["s3:GetObject", "s3:GetObjectVersion"], f"arn:aws:s3:::{bucket}/source/*"),
        allow(["s3:GetBucketLocation", "s3:GetBucketAcl"], f"arn:aws:s3:::{bucket}"),
        allow("ecr:GetAuthorizationToken", "*"),
        allow(
            [
                "ecr:BatchCheckLayerAvailability",
                "ecr:InitiateLayerUpload",
                "ecr:UploadLayerPart",
                "ecr:CompleteLayerUpload",
                "ecr:PutImage",
            ],
            [f"arn:aws:ecr:{region}:{account}:repository/{x}" for x in targets],
        ),
        allow(
            ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
            f"arn:aws:logs:{region}:{account}:log-group:/aws/codebuild/{name}:*",
        ),
    ),
)
commands = [f"aws ecr get-login-password | docker login --username AWS --password-stdin {registry}"]
for repo in targets:
    uri = f"{registry}/{repo}:{tag}"
    commands.extend(
        [f"docker build --target {repo.removeprefix('bizdrive-')} -t {uri} .", f"docker push {uri}"]
    )
spec = json.dumps(
    {
        "version": "0.2",
        "env": {"variables": {"DOCKER_BUILDKIT": "1", "BUILDX_NO_DEFAULT_ATTESTATIONS": "1"}},
        "phases": {"build": {"commands": commands}},
    }
)
project = {
    "name": name,
    "serviceRole": role["Arn"],
    "timeoutInMinutes": 20,
    "source": {"type": "S3", "location": f"{bucket}/{source}", "buildspec": spec},
    "artifacts": {"type": "NO_ARTIFACTS"},
    "environment": {
        "type": "ARM_CONTAINER",
        "computeType": "BUILD_GENERAL1_SMALL",
        "image": "aws/codebuild/amazonlinux2-aarch64-standard:3.0",
        "privilegedMode": True,
    },
}
if cb.batch_get_projects(names=[name])["projects"]:
    cb.update_project(**project)
else:
    time.sleep(10)
    cb.create_project(**project)
build = cb.start_build(projectName=name, sourceLocationOverride=f"{bucket}/{source}", buildspecOverride=spec)[
    "build"
]
while build["buildStatus"] == "IN_PROGRESS":
    print(build["id"], build["currentPhase"], file=sys.stderr, flush=True)
    time.sleep(15)
    build = cb.batch_get_builds(ids=[build["id"]])["builds"][0]
if build["buildStatus"] != "SUCCEEDED":
    raise SystemExit(build["buildStatus"])
print(*(f"{registry}/{repo}:{tag}" for repo in targets))
