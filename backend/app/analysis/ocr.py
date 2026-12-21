"""1차 OCR 경계. 파인튜닝 모델로 바꿀 때는 OcrEngine을 구현해 set_engine에 넣는다."""
import threading
from dataclasses import dataclass
from typing import Protocol

import numpy as np

MULTILINE_ASPECT_THRESH = 0.55


@dataclass(frozen=True)
class OcrItem:
    text: str
    box: tuple[tuple[float, float], ...]  # 네 꼭짓점 (x, y)
    score: float  # 0~1


class OcrEngine(Protocol):
    name: str

    def read(self, image: np.ndarray) -> list[OcrItem]:
        """image는 RGB uint8 (H, W, 3)."""
        ...

    def read_crop(self, image: np.ndarray) -> list[OcrItem]:
        """크롭된 RGB uint8 (H, W, 3)에서 글자와 점수를 읽는다."""
        ...


class RapidOcrEngine:
    name = "rapidocr-3.10"

    def __init__(self) -> None:
        from rapidocr import RapidOCR

        self._ocr = RapidOCR(params={
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "Global.max_side_len": 1600,
            "Global.log_level": "critical",
        })
        self._lock = threading.Lock()

    def read(self, image: np.ndarray) -> list[OcrItem]:
        # RapidOCR은 호출 시 넘긴 use_det/cls/rec 설정이 엔진에 남으므로 매번 명시한다.
        with self._lock:
            r = self._ocr(
                np.ascontiguousarray(image[:, :, ::-1]),  # RapidOCR은 BGR
                use_det=True,
                use_cls=True,
                use_rec=True,
            )
        if r.boxes is None or r.txts is None:
            return []
        return [
            OcrItem(str(t), tuple((float(x), float(y)) for x, y in b), float(s))
            for b, t, s in zip(r.boxes, r.txts, r.scores or [])
        ]

    def read_crop(self, image: np.ndarray) -> list[OcrItem]:
        h, w = image.shape[:2]
        if w == 0 or h == 0:
            return []
        use_det = (h / w) > MULTILINE_ASPECT_THRESH
        bgr = np.ascontiguousarray(image[:, :, ::-1])
        with self._lock:
            r = self._ocr(bgr, use_det=use_det, use_cls=False, use_rec=True)
        txts = getattr(r, "txts", None)
        scores = getattr(r, "scores", None)
        if not txts or not scores:
            return []
        return [OcrItem(str(t), (), float(s)) for t, s in zip(txts, scores)]


_engine: OcrEngine | None = None
_lock = threading.Lock()


def get_engine() -> OcrEngine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = RapidOcrEngine()
        return _engine


def set_engine(engine: OcrEngine | None) -> None:
    global _engine
    with _lock:
        _engine = engine
