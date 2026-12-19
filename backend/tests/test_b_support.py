"""작업 B 시험 공용 부품: 가짜 OCR, 가짜 terra, 합성 사진."""
import io
import json

import httpx
import numpy as np
from PIL import Image

from app.analysis import ocr, vlm
from app.analysis.ocr import OcrItem
from app.contracts import AnalysisContext


def box(x: float, y: float, w: float = 200, h: float = 30):
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def item(text: str, x: float = 50, y: float = 50, score: float = 0.99) -> OcrItem:
    return OcrItem(text, box(x, y), score)


class FakeOcr:
    name = "fake-ocr"

    def __init__(self, items=None, error: Exception | None = None):
        self.items, self.error, self.calls = items or [], error, 0

    def read(self, image: np.ndarray):
        self.calls += 1
        if self.error:
            raise self.error
        return self.items


def photo(fmt: str = "JPEG", size=(400, 300)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (90, 90, 90)).save(buf, fmt)
    return buf.getvalue()


class Limit:
    """vlm_allowed 대용. 호출 횟수를 세고 limit회까지만 허용한다."""

    def __init__(self, limit: int = 99):
        self.limit, self.calls = limit, 0

    def __call__(self) -> bool:
        self.calls += 1
        return self.calls <= self.limit


def ctx(allowed=None, **kw) -> AnalysisContext:
    return AnalysisContext(vlm_allowed=allowed or Limit(), **kw)


def terra_body(data: dict, tokens_in: int = 3000, tokens_out: int = 40) -> dict:
    return {
        "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(data)}]}],
        "usage": {"input_tokens": tokens_in, "output_tokens": tokens_out},
    }


def install_terra(*responses) -> list[httpx.Request]:
    """응답을 차례로 돌려준다. dict는 200 본문, Exception은 던지고, int는 그 상태 코드."""
    seen: list[httpx.Request] = []
    queue = list(responses)

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        r = queue.pop(0)
        if isinstance(r, Exception):
            raise r
        if isinstance(r, int):
            return httpx.Response(r, json={"error": "x"})
        return httpx.Response(200, json=r)

    vlm.set_client(vlm.TerraClient("test-key", "test-model", httpx.MockTransport(handler)))
    return seen


def odo(km=48120, **kw) -> dict:
    base = {"odometer_km": km, "trip_candidates": [], "other_numbers": [], "unit": "km",
            "display_type": "digital", "evidence_label": "ODO", "readable": True, "reason": None}
    return {**base, **kw}


def use_ocr(engine: FakeOcr) -> FakeOcr:
    ocr.set_engine(engine)
    return engine
