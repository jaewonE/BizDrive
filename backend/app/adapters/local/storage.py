"""개발용 파일 저장소. S3의 조건부 PUT(크기, 체크섬, 덮어쓰기 금지)을 같은 규칙으로 흉내 낸다."""
import base64
import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.config import Settings
from app.ports import AlreadyExists, PresignedPut


class LocalStorage:
    def __init__(self, settings: Settings) -> None:
        self._root = Path(settings.local_dir).resolve() / "storage"
        self._base = settings.public_base_url

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root):
            raise ValueError("잘못된 key")
        return path

    def presign_put(self, key: str, content_type: str, size: int, sha256: str) -> PresignedPut:
        checksum = base64.b64encode(bytes.fromhex(sha256)).decode()
        return PresignedPut(
            url=f"{self._base}/_local/storage/{key}?size={size}&sha256={sha256}",
            headers={"Content-Type": content_type, "If-None-Match": "*", "x-amz-checksum-sha256": checksum},
            expires_at=datetime.now(UTC) + timedelta(minutes=5))

    def presign_get(self, key: str) -> str:
        return f"{self._base}/_local/storage/{key}"

    def head(self, key: str) -> int | None:
        path = self._path(key)
        return path.stat().st_size if path.is_file() else None

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def put_checked(self, key: str, body: bytes, size: int, sha256: str) -> None:
        if len(body) != size or hashlib.sha256(body).hexdigest() != sha256:
            raise ValueError("크기 또는 체크섬이 다름")
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as f:
                f.write(body)
        except FileExistsError as exc:
            raise AlreadyExists from exc
