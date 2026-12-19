import hashlib
from urllib.parse import parse_qs, urlsplit

from app.adapters.aws.storage import S3Storage
from app.config import Settings


def test_signed_put(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    import boto3

    monkeypatch.setattr(boto3, "DEFAULT_SESSION", None)
    store = S3Storage(Settings(bucket="bizdrive-test"))
    put = store.presign_put("originals/test", "image/png", 3, hashlib.sha256(b"abc").hexdigest())
    params = parse_qs(urlsplit(put.url).query)
    assert urlsplit(put.url).hostname == "bizdrive-test.s3.ap-northeast-2.amazonaws.com"
    assert set(params["X-Amz-SignedHeaders"][0].split(";")) == {
        "content-length",
        "content-type",
        "host",
        "if-none-match",
        "x-amz-checksum-sha256",
    }
    assert put.headers["If-None-Match"] == "*"
    assert params["X-Amz-Expires"] == ["300"]
    assert parse_qs(urlsplit(store.presign_get("originals/test")).query)["X-Amz-Expires"] == ["600"]
