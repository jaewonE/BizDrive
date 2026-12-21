"""작업 B 시험 공용 부품: 가짜 OCR, 가짜 탐지기, 가짜 VLM, 합성 사진."""
import io
import json

import httpx
import numpy as np
from PIL import Image

from app.analysis import detector, ocr, vlm
from app.analysis.detector import Detection
from app.analysis.ocr import OcrItem
from app.contracts import AnalysisContext


def box(x: float, y: float, w: float = 200, h: float = 30):
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def item(text: str, x: float = 50, y: float = 50, score: float = 0.99) -> OcrItem:
    return OcrItem(text, box(x, y), score)


class FakeOcr:
    name = "fake-ocr"

    def __init__(
        self,
        items=None,
        error: Exception | None = None,
        crop_seq=None,
        read_error: Exception | None = None,
    ):
        self.items, self.error, self.calls = items or [], error, 0
        self.read_error = read_error
        self.crop_seq = list(crop_seq) if crop_seq is not None else None
        self.crop_calls = 0
        self.read_calls = 0

    def read(self, image: np.ndarray):
        self.calls += 1
        self.read_calls += 1
        if self.read_error:
            raise self.read_error
        if self.error:
            raise self.error
        return self.items

    def read_crop(self, image: np.ndarray):
        self.calls += 1
        self.crop_calls += 1
        if self.error:
            raise self.error
        if self.crop_seq is not None:
            return self.crop_seq.pop(0) if self.crop_seq else []
        return self.items


def det_box(
    bbox: tuple[int, int, int, int] = (80, 100, 260, 150),
    score: float = 0.92,
    crop_size: tuple[int, int] = (180, 50),
) -> Detection:
    return Detection(
        bbox_xyxy=bbox,
        padded_bbox_xyxy=bbox,
        det_score=score,
        crop_image=Image.new("RGB", crop_size, (120, 120, 120)),
    )


class FakeDetector:
    def __init__(self, detections=None, error: Exception | None = None):
        self.detections = list(detections) if detections is not None else []
        self.error = error
        self.calls = 0

    def detect(self, image: Image.Image):
        self.calls += 1
        if self.error:
            raise self.error
        return self.detections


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


def vlm_body(data: dict | str) -> dict:
    content = data if isinstance(data, str) else json.dumps(data)
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def install_vlm(*responses) -> list[httpx.Request]:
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

    vlm.set_client(
        vlm.LlmClient("http://llm.local/v1", "test-key", "test-model", httpx.MockTransport(handler))
    )
    return seen


def odo(km=48120, **kw) -> dict:
    base = {
        "odometer_km": km,
        "trip_candidates": [],
        "other_numbers": [],
        "unit": "km",
        "display_type": "digital",
        "evidence_label": "ODO",
        "readable": True,
        "reason": None,
        "box": None,
    }
    return {**base, **kw}


def use_ocr(engine: FakeOcr) -> FakeOcr:
    ocr.set_engine(engine)
    return engine


def use_detector(det: FakeDetector | None) -> FakeDetector | None:
    detector.set_detector(det)
    return det
