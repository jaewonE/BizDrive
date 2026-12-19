"""1차 OCR 경계. 파인튜닝 모델로 바꿀 때는 OcrEngine을 구현해 set_engine에 넣는다."""
import threading
from dataclasses import dataclass
from typing import Protocol

import numpy as np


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


class RapidOcrEngine:
    name = "rapidocr-3.10"

    def __init__(self) -> None:
        import logging

        from rapidocr import RapidOCR

        logging.disable(logging.CRITICAL)
        self._ocr = RapidOCR(params={
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "Global.max_side_len": 1600,
            "Global.log_level": "critical",
        })
        self._lock = threading.Lock()

    def read(self, image: np.ndarray) -> list[OcrItem]:
        with self._lock:
            r = self._ocr(np.ascontiguousarray(image[:, :, ::-1]))  # RapidOCR은 BGR
        if r.boxes is None or r.txts is None:
            return []
        return [
            OcrItem(str(t), tuple((float(x), float(y)) for x, y in b), float(s))
            for b, t, s in zip(r.boxes, r.txts, r.scores or [])
        ]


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
