"""입력 사진을 열고 방향을 바로잡는다. 깨진 파일은 None을 돌려준다."""
import io
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pillow_heif
from PIL import Image, ImageOps

pillow_heif.register_heif_opener()

SEOUL = ZoneInfo("Asia/Seoul")
OCR_SIDE = 1600
VLM_SIDE = 2048


@dataclass(frozen=True)
class Photo:
    image: Image.Image  # 방향을 바로잡은 RGB 원본 크기
    captured_at: datetime | None

    def array(self, side: int = OCR_SIDE) -> np.ndarray:
        return np.asarray(_fit(self.image, side))

    def jpeg(self, side: int = VLM_SIDE) -> bytes:
        buf = io.BytesIO()
        _fit(self.image, side).save(buf, "JPEG", quality=90)
        return buf.getvalue()


def _fit(im: Image.Image, side: int) -> Image.Image:
    if max(im.size) <= side:
        return im
    out = im.copy()
    out.thumbnail((side, side), Image.LANCZOS)
    return out


def open_photo(data: bytes) -> Photo | None:
    try:
        raw = Image.open(io.BytesIO(data))
        captured = _captured_at(raw)
        im = ImageOps.exif_transpose(raw).convert("RGB")
        if min(im.size) < 16:
            return None
        return Photo(im, captured)
    except Exception:  # noqa: BLE001 - 깨진 파일은 예외 대신 None
        return None


def _captured_at(im: Image.Image) -> datetime | None:
    try:
        exif = im.getexif()
        sub = exif.get_ifd(0x8769)
        stamp = sub.get(36867) or sub.get(36868) or exif.get(306)
        if not stamp:
            return None
        naive = datetime.strptime(str(stamp).strip()[:19], "%Y:%m:%d %H:%M:%S")
        offset = str(sub.get(36881) or "").strip()
        if len(offset) == 6 and offset[0] in "+-" and offset[3] == ":":
            delta = timedelta(hours=int(offset[1:3]), minutes=int(offset[4:6]))
            return naive.replace(tzinfo=timezone(-delta if offset[0] == "-" else delta))
        return naive.replace(tzinfo=SEOUL)
    except Exception:  # noqa: BLE001 - 깨진 파일은 예외 대신 None
        return None
