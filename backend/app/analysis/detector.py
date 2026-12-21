"""1차 계기판 탐지: YOLO26n ONNX(CPU)로 odometer 영역을 찾아 여백을 두고 자른다."""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from PIL import Image

from app.config import get_settings

log = logging.getLogger(__name__)

_BACKEND_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_IMGSZ = 640
DEFAULT_CONF_THRESH = 0.35
DEFAULT_PAD_RATIO = 0.08
LETTERBOX_FILL = 114


@dataclass(frozen=True)
class Detection:
    """원본(방향 보정 완료) 이미지 좌표 기준 탐지 결과와 8% 여백 크롭."""

    bbox_xyxy: tuple[int, int, int, int]
    padded_bbox_xyxy: tuple[int, int, int, int]
    det_score: float
    crop_image: Image.Image


class OdometerDetector(Protocol):
    def detect(self, image: Image.Image) -> list[Detection]:
        """방향이 바로잡힌 RGB PIL 이미지에서 odometer 후보를 찾는다."""
        ...


def crop_with_padding(
    image: Image.Image,
    bbox_xyxy: tuple[int, int, int, int],
    pad_ratio: float,
) -> Image.Image:
    w, h = image.size
    x0, y0, x1, y1 = bbox_xyxy
    dx = (x1 - x0) * pad_ratio
    dy = (y1 - y0) * pad_ratio
    px0 = max(0, min(w, round(x0 - dx)))
    py0 = max(0, min(h, round(y0 - dy)))
    px1 = max(0, min(w, round(x1 + dx)))
    py1 = max(0, min(h, round(y1 + dy)))
    return image.crop((px0, py0, px1, py1))


def _normalize_names(raw: Any) -> dict[int, str]:
    if isinstance(raw, list):
        return {i: str(name) for i, name in enumerate(raw)}
    if isinstance(raw, dict):
        return {int(k): str(v) for k, v in raw.items()}
    raise ValueError(f"Invalid class names metadata: {raw!r}")


def _find_odometer_id(names: dict[int, str]) -> int:
    for cid, name in names.items():
        if name.strip().lower() == "odometer":
            return cid
    raise ValueError(f"odometer class not found in metadata: {names!r}")


class OnnxOdometerDetector:
    """프로세스당 하나만 올리는 CPU ONNX Runtime 계기판 탐지기."""

    def __init__(
        self,
        model_path: Path,
        metadata_path: Path,
        conf_thresh: float = DEFAULT_CONF_THRESH,
        pad_ratio: float = DEFAULT_PAD_RATIO,
    ) -> None:
        import onnxruntime

        self._conf_thresh = conf_thresh
        self._pad_ratio = pad_ratio
        self._metadata: dict[str, Any] = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not self._metadata.get("nms_free", True):
            raise ValueError("Expected NMS-free model metadata")
        imgsz = self._metadata.get("imgsz", DEFAULT_IMGSZ)
        if type(imgsz) is not int or imgsz <= 0:
            raise ValueError(f"Invalid model image size: {imgsz!r}")
        self._imgsz = imgsz
        self._input_name: str = self._metadata["input_name"]
        self._output_name: str | None = self._metadata.get("output_name")
        names = _normalize_names(self._metadata["names"])
        self._odometer_id = _find_odometer_id(names)
        self._session = onnxruntime.InferenceSession(
            str(model_path), providers=["CPUExecutionProvider"]
        )
        self._lock = threading.Lock()

    def detect(self, image: Image.Image) -> list[Detection]:
        rgb = image if image.mode == "RGB" else image.convert("RGB")
        width, height = rgb.size
        imgsz = self._imgsz
        scale = imgsz / max(width, height)
        resized_w = max(1, round(width * scale))
        resized_h = max(1, round(height * scale))
        left = (imgsz - resized_w) // 2
        top = (imgsz - resized_h) // 2

        canvas = Image.new("RGB", (imgsz, imgsz), (LETTERBOX_FILL,) * 3)
        resized = rgb.resize((resized_w, resized_h), Image.Resampling.BILINEAR)
        canvas.paste(resized, (left, top))
        pixels = np.asarray(canvas, dtype=np.float32) / 255.0
        tensor = np.ascontiguousarray(pixels.transpose(2, 0, 1)[None])

        with self._lock:
            output, *_ = self._session.run(
                [self._output_name] if self._output_name else None,
                {self._input_name: tensor},
            )
        if output.ndim != 3 or output.shape[0] != 1 or output.shape[2] != 6:
            raise ValueError(f"Expected ONNX output shaped (1, N, 6), got {output.shape}")

        rows = output[0]
        rows = rows[np.isfinite(rows).all(axis=1) & (rows[:, 4] >= self._conf_thresh)]
        limits = np.array([width, height, width, height])
        offset = np.array([left, top, left, top])
        detections: list[Detection] = []
        for row in rows:
            class_id = int(row[5])
            if row[5] != class_id or class_id != self._odometer_id:
                continue
            box = (row[:4] - offset) / scale
            b = np.rint(np.clip(box, 0, limits)).astype(int).tolist()
            if b[0] >= b[2] or b[1] >= b[3]:
                continue
            dx, dy = (box[2:] - box[:2]) * self._pad_ratio
            pb = np.rint(np.clip(box + [-dx, -dy, dx, dy], 0, limits)).astype(int).tolist()
            if pb[0] >= pb[2] or pb[1] >= pb[3]:
                continue
            bbox = (b[0], b[1], b[2], b[3])
            padded = (pb[0], pb[1], pb[2], pb[3])
            detections.append(
                Detection(
                    bbox_xyxy=bbox,
                    padded_bbox_xyxy=padded,
                    det_score=float(row[4]),
                    crop_image=rgb.crop(padded),
                )
            )
        return detections


_UNSET = object()
_detector: Any = _UNSET
_lock = threading.Lock()
_warned_missing = False


def _resolve_dir(raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else _BACKEND_ROOT / p


def get_detector() -> OdometerDetector | None:
    """모델 파일이 없으면 한 번만 경고를 남기고 None을 돌려준다."""
    global _detector, _warned_missing
    with _lock:
        if _detector is _UNSET:
            model_dir = _resolve_dir(get_settings().detector_dir)
            model_path = model_dir / "best.onnx"
            meta_path = model_dir / "model_metadata.json"
            if not model_path.is_file() or not meta_path.is_file():
                if not _warned_missing:
                    log.warning("계기판 탐지 모델이 없어 VLM으로 바로 넘깁니다: %s", model_dir)
                    _warned_missing = True
                _detector = None
            else:
                _detector = OnnxOdometerDetector(model_path, meta_path)
        return _detector


def set_detector(detector: OdometerDetector | None | object = _UNSET) -> None:
    """시험용. 인자 없이 부르면 설정에서 다시 만든다."""
    global _detector, _warned_missing
    with _lock:
        _detector = detector
        if detector is _UNSET:
            _warned_missing = False
