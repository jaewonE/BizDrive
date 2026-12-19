import base64
from datetime import UTC, datetime, timedelta

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.config import Settings
from app.ports import PresignedPut


class S3Storage:
    def __init__(self, settings: Settings):
        self.bucket = settings.bucket
        self.client = boto3.client(
            "s3",
            region_name=settings.aws_region,
            endpoint_url=f"https://s3.{settings.aws_region}.amazonaws.com",
            config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
        )

    def presign_put(self, key: str, content_type: str, size: int, sha256: str) -> PresignedPut:
        digest = base64.b64encode(bytes.fromhex(sha256)).decode()
        url = self.client.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": size,
                "ChecksumSHA256": digest,
                "IfNoneMatch": "*",
            },
            ExpiresIn=300,
        )
        # 브라우저가 본문 길이로 Content-Length를 직접 설정한다.
        return PresignedPut(
            url,
            {"Content-Type": content_type, "If-None-Match": "*", "x-amz-checksum-sha256": digest},
            datetime.now(UTC) + timedelta(minutes=5),
        )

    def presign_get(self, key: str) -> str:
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=600
        )

    def head(self, key: str) -> int | None:
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"]
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "404":
                return None
            raise

    def get(self, key: str) -> bytes:
        with self.client.get_object(Bucket=self.bucket, Key=key)["Body"] as body:
            return body.read()
