"""backend에서 PYTHONPATH=. uv run --with 'botocore[crt]' python ../infra/smoke.py"""

import hashlib
from uuid import uuid4

import boto3
import httpx

from app.adapters.aws.storage import S3Storage
from app.config import Settings

session = boto3.Session(region_name="ap-northeast-2")
bucket = f"bizdrive-{session.client('sts').get_caller_identity()['Account']}-ap-northeast-2"
store = S3Storage(Settings(bucket=bucket))
body = b"bizdrive notification probe"
for prefix in ["originals", "receipts"]:
    key = f"{prefix}/bizdrive-probe-{uuid4()}"
    put = store.presign_put(key, "application/octet-stream", len(body), hashlib.sha256(body).hexdigest())
    preflight = httpx.options(
        put.url,
        headers={
            "Origin": "https://jaewone.github.io",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": ",".join(put.headers),
        },
    )
    print(prefix, "cors", preflight.status_code)
    assert preflight.status_code == 200
    for payload, expected in [(body[:-1], 403), (body.upper(), 400), (body, 200), (body, 412)]:
        status = httpx.put(put.url, headers=put.headers, content=payload).status_code
        print(prefix, "put", status)
        assert status == expected
    assert store.head(key) == len(body) and store.get(key) == body
