import io
import math
import re
import time
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image

from app.analysis import detector, gate, ocr, vlm
from app.analysis.imaging import Photo, open_photo
from app.contracts import AnalysisContext, Attempt, CheckReason, OdometerResult

MODEL_NAME = "yolo26n+rapidocr"
MIN_DET_SCORE = 0.6
MIN_OCR_SCORE = 0.95
MIN_DIGITS = 4
MAX_DIGITS = 6
REREAD_PAD_RATIO = 0.15

CROP_PAD_X = 0.10
CROP_PAD_Y = 0.35
CROP_FALLBACK_PAD = 1.0
CROP_MAX_SIDE = 900
CROP_MIN_HEIGHT = 120

_NUMBER = {
    "type": "number",
}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "odometer_km",
        "trip_candidates",
        "other_numbers",
        "unit",
        "display_type",
        "evidence_label",
        "readable",
        "reason",
        "box",
    ],
    "properties": {
        "odometer_km": {"type": ["integer", "null"]},
        "trip_candidates": {"type": "array", "items": _NUMBER},
        "other_numbers": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["value", "label"],
                "properties": {"value": _NUMBER, "label": {"type": "string"}},
            },
        },
        "unit": {"type": "string", "enum": ["km", "mi", "unknown"]},
        "display_type": {"type": "string", "enum": ["digital", "analog", "unknown"]},
        "evidence_label": {"type": ["string", "null"]},
        "readable": {"type": "boolean"},
        "reason": {"type": ["string", "null"]},
        "box": {"type": ["array", "null"], "items": {"type": "integer"}},
    },
}
PROMPT = (
    "자동차 계기판 사진이다. 총 누적 주행거리(ODO, TOTAL, 총주행거리)만 odometer_km에 정수로 적는다. "
    "TRIP A/B 구간 거리(보통 소수점이 있다), 주행 가능 거리, 평균 연비, 속도, 시각, 온도는 odometer_km에 넣지 않고 "
    "각각 trip_candidates와 other_numbers에 적는다. 숫자가 잘렸거나 흐려서 확신할 수 없으면 "
    "추측하지 말고 odometer_km을 null, readable을 false로 한다. 0을 넣지 않는다. "
    "box에는 odometer_km 숫자를 감싸는 [x1,y1,x2,y2] 정수 좌표(왼쪽 위 0,0, 오른쪽 아래 1000,1000)를 적고 위치를 모르면 null로 한다."
)


@dataclass(frozen=True)
class _FirstStage:
    value: int | None
    reason: str
    trusted: frozenset[int]
    outside_previous: bool = False
    accepted_bbox: tuple[int, int, int, int] | None = None
    detections: tuple[detector.Detection, ...] = ()


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _check(
    reason: CheckReason,
    attempts: list[Attempt],
    value_km: int | None = None,
    captured_at=None,
    crop: bytes | None = None,
) -> OdometerResult:
    return OdometerResult("NEEDS_CHECK", value_km, None, reason, captured_at, attempts, crop)


def _parse_odo_values(raw_text: str) -> list[int]:
    if "." in raw_text or ":" in raw_text:
        return []
    cleaned = raw_text.replace(",", "")
    min_val = 10 ** (MIN_DIGITS - 1)
    max_val = 10**MAX_DIGITS
    out: list[int] = []
    for token in re.findall(r"\d+", cleaned):
        if MIN_DIGITS <= len(token) <= MAX_DIGITS:
            v = int(token)
            if min_val <= v < max_val:
                out.append(v)
    return out


def _trusted_values_from_items(items: list[ocr.OcrItem]) -> tuple[list[int], bool]:
    any_high_ocr = False
    values: list[int] = []
    for it in items:
        if not math.isfinite(it.score) or it.score < MIN_OCR_SCORE:
            continue
        any_high_ocr = True
        values.extend(_parse_odo_values(it.text))
    return values, any_high_ocr


def _in_previous_range(value: int, ctx: AnalysisContext) -> bool:
    if ctx.previous_odo_km is None:
        return True
    return 0 <= value - ctx.previous_odo_km <= ctx.max_distance_km


def _text_contains_km(text: str, km: int) -> bool:
    compact = re.sub(r"[\s,]+", "", text)
    return str(km) in compact


def _parse_vlm_box(raw_box: Any, width: int, height: int) -> tuple[int, int, int, int] | None:
    if not isinstance(raw_box, (list, tuple)) or len(raw_box) != 4:
        return None
    coords: list[float] = []
    for v in raw_box:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None
        coords.append(float(v))
    x1, y1, x2, y2 = coords
    if not (0 <= x1 < x2 <= 1000 and 0 <= y1 < y2 <= 1000):
        return None
    px1 = round(x1 * width / 1000)
    py1 = round(y1 * height / 1000)
    px2 = round(x2 * width / 1000)
    py2 = round(y2 * height / 1000)
    if px1 >= px2 or py1 >= py2:
        return None
    return (px1, py1, px2, py2)


def _item_bbox(
    item: ocr.OcrItem,
    ox: float = 0.0,
    oy: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> tuple[int, int, int, int] | None:
    if not item.box:
        return None
    xs = [p[0] * scale_x + ox for p in item.box]
    ys = [p[1] * scale_y + oy for p in item.box]
    x1, y1, x2, y2 = round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))
    if x1 >= x2 or y1 >= y2:
        return None
    return (x1, y1, x2, y2)


def _render_crop(
    image: Image.Image,
    bbox: tuple[int, int, int, int],
    pad_x: float = CROP_PAD_X,
    pad_y: float = CROP_PAD_Y,
) -> bytes | None:
    w, h = image.size
    x1, y1, x2, y2 = bbox
    bw, bh = x2 - x1, y2 - y1
    if bw <= 0 or bh <= 0:
        return None
    dx, dy = bw * pad_x, bh * pad_y
    px1 = max(0, min(w, round(x1 - dx)))
    py1 = max(0, min(h, round(y1 - dy)))
    px2 = max(0, min(w, round(x2 + dx)))
    py2 = max(0, min(h, round(y2 + dy)))
    if px1 >= px2 or py1 >= py2:
        return None
    cropped = image.crop((px1, py1, px2, py2)).convert("RGB")
    cw, ch = cropped.size
    if ch < CROP_MIN_HEIGHT:
        scale = min(CROP_MIN_HEIGHT / ch, CROP_MAX_SIDE / max(cw, ch))
        if scale > 1.0:
            cropped = cropped.resize(
                (max(1, round(cw * scale)), max(1, round(ch * scale))),
                Image.Resampling.LANCZOS,
            )
    elif max(cw, ch) > CROP_MAX_SIDE:
        cropped.thumbnail((CROP_MAX_SIDE, CROP_MAX_SIDE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    cropped.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def _safe_render_crop(
    image: Image.Image,
    bbox: tuple[int, int, int, int],
    pad_x: float = CROP_PAD_X,
    pad_y: float = CROP_PAD_Y,
) -> bytes | None:
    try:
        return _render_crop(image, bbox, pad_x, pad_y)
    except Exception:  # noqa: BLE001 - 크롭 실패가 판독 결과를 바꾸면 안 된다
        return None


def _match_ocr_bbox(
    items: list[ocr.OcrItem],
    km: int,
    ox: float = 0.0,
    oy: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> tuple[int, int, int, int] | None:
    best: tuple[float, tuple[int, int, int, int]] | None = None
    for it in items:
        if not _text_contains_km(it.text, km):
            continue
        bbox = _item_bbox(it, ox, oy, scale_x, scale_y)
        if bbox is None:
            continue
        score = it.score if math.isfinite(it.score) else 0.0
        if best is None or score > best[0]:
            best = (score, bbox)
    return best[1] if best is not None else None


def _scale_bbox(
    box: tuple[float, float, float, float], scale_x: float, scale_y: float
) -> tuple[int, int, int, int] | None:
    x0, y0, x1, y1 = box
    px1 = round(x0 * scale_x)
    py1 = round(y0 * scale_y)
    px2 = round(x1 * scale_x)
    py2 = round(y1 * scale_y)
    if px1 >= px2 or py1 >= py2:
        return None
    return (px1, py1, px2, py2)


def _locate_vlm_crop(
    photo: Photo,
    km: int,
    raw_box: Any,
    detections: tuple[detector.Detection, ...],
    full_ocr: tuple[np.ndarray, list[ocr.OcrItem]] | None = None,
) -> bytes | None:
    image = photo.image
    w, h = image.size
    vlm_bbox = _parse_vlm_box(raw_box, w, h)
    engine = ocr.get_engine()

    if vlm_bbox is not None:
        x1, y1, x2, y2 = vlm_bbox
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        ew = max((x2 - x1) * 3, min(w, max(320, w // 4)))
        eh = max((y2 - y1) * 5, min(h, max(160, h // 5)))
        rx1 = max(0, round(cx - ew / 2))
        ry1 = max(0, round(cy - eh / 2))
        rx2 = min(w, round(cx + ew / 2))
        ry2 = min(h, round(cy + eh / 2))
        if rx1 < rx2 and ry1 < ry2:
            region = image.crop((rx1, ry1, rx2, ry2))
            matched = _match_ocr_bbox(engine.read(np.asarray(region)), km, ox=rx1, oy=ry1)
            if matched is not None:
                return _render_crop(image, matched)

    for d in detections:
        items = engine.read_crop(np.asarray(d.crop_image.convert("RGB")))
        if any(_text_contains_km(it.text, km) for it in items):
            return _render_crop(image, d.bbox_xyxy)

    if full_ocr is not None:
        arr, full_items = full_ocr
    else:
        arr = photo.array()
        full_items = engine.read(arr)
    scale_x = w / arr.shape[1]
    scale_y = h / arr.shape[0]
    matched = _match_ocr_bbox(full_items, km, scale_x=scale_x, scale_y=scale_y)
    if matched is not None:
        return _render_crop(image, matched)

    if vlm_bbox is not None:
        return _render_crop(image, vlm_bbox, pad_x=CROP_FALLBACK_PAD, pad_y=CROP_FALLBACK_PAD)
    return None


def _safe_locate_vlm_crop(
    photo: Photo,
    km: int,
    raw_box: Any,
    detections: tuple[detector.Detection, ...],
    full_ocr: tuple[np.ndarray, list[ocr.OcrItem]] | None = None,
) -> bytes | None:
    try:
        return _locate_vlm_crop(photo, km, raw_box, detections, full_ocr)
    except Exception:  # noqa: BLE001 - 크롭 실패가 판독 결과를 바꾸면 안 된다
        return None


def _run_first_stage(
    image: Image.Image,
    det: detector.OdometerDetector,
    engine: ocr.OcrEngine,
    ctx: AnalysisContext,
) -> _FirstStage:
    detections = tuple(det.detect(image))
    if not detections:
        return _FirstStage(None, "not_detected", frozenset())

    good_dets = [d for d in detections if math.isfinite(d.det_score) and d.det_score >= MIN_DET_SCORE]
    if not good_dets:
        return _FirstStage(None, "low_det_score", frozenset(), detections=detections)

    any_ocr_items = False
    any_high_ocr = False
    trusted_hits: list[tuple[int, detector.Detection]] = []
    for d in good_dets:
        items = engine.read_crop(np.asarray(d.crop_image.convert("RGB")))
        if items:
            any_ocr_items = True
        vals, high = _trusted_values_from_items(items)
        if high:
            any_high_ocr = True
        for v in vals:
            trusted_hits.append((v, d))

    trusted_vals = frozenset(v for v, _ in trusted_hits)
    if not trusted_vals:
        if not any_ocr_items:
            return _FirstStage(None, "no_ocr_text", frozenset(), detections=detections)
        if not any_high_ocr:
            return _FirstStage(None, "low_ocr_score", frozenset(), detections=detections)
        return _FirstStage(None, "invalid_number", frozenset(), detections=detections)

    if len(trusted_vals) != 1:
        return _FirstStage(None, "multiple_candidates", trusted_vals, detections=detections)

    value = next(iter(trusted_vals))
    best_det = max((d for _, d in trusted_hits), key=lambda d: d.det_score)
    reread_crop = detector.crop_with_padding(image, best_det.bbox_xyxy, REREAD_PAD_RATIO)
    reread_vals, _ = _trusted_values_from_items(engine.read_crop(np.asarray(reread_crop.convert("RGB"))))
    if set(reread_vals) != {value}:
        return _FirstStage(None, "reread", trusted_vals, detections=detections)

    if not _in_previous_range(value, ctx):
        return _FirstStage(
            None, "outside_previous", trusted_vals, outside_previous=True, detections=detections
        )

    return _FirstStage(
        value, "accepted", trusted_vals, accepted_bbox=best_det.bbox_xyxy, detections=detections
    )


def analyze_odometer(image: bytes, ctx: AnalysisContext) -> OdometerResult:
    photo = open_photo(image)
    if photo is None:
        return OdometerResult(
            "NEEDS_CHECK",
            None,
            None,
            "UNREADABLE",
            None,
            [Attempt("CPU_OCR", "decode", "ERROR", 0, "UNDECODABLE")],
        )
    cap = photo.captured_at
    attempts: list[Attempt] = []
    trusted: frozenset[int] = frozenset()
    outside_previous = False
    detections: tuple[detector.Detection, ...] = ()

    started = time.monotonic()
    try:
        det = detector.get_detector()
        if det is None:
            attempts.append(Attempt("CPU_OCR", MODEL_NAME, "ESCALATED", _ms(started), "no_model"))
        else:
            res = _run_first_stage(photo.image, det, ocr.get_engine(), ctx)
            trusted = res.trusted
            outside_previous = res.outside_previous
            detections = res.detections
            raw = {"candidates": sorted(res.trusted)}
            if res.value is not None:
                attempts.append(
                    Attempt("CPU_OCR", MODEL_NAME, "ACCEPTED", _ms(started), res.reason, res.value, raw)
                )
                crop = _safe_render_crop(photo.image, res.accepted_bbox) if res.accepted_bbox else None
                return OdometerResult("RECOGNIZED", res.value, "CPU_OCR", None, cap, attempts, crop)
            attempts.append(Attempt("CPU_OCR", MODEL_NAME, "ESCALATED", _ms(started), res.reason, None, raw))
    except Exception as e:  # noqa: BLE001 - 1차 판독이 실패해도 다음 단계로 넘긴다
        attempts.append(Attempt("CPU_OCR", MODEL_NAME, "ERROR", _ms(started), type(e).__name__))

    full_ocr: tuple[np.ndarray, list[ocr.OcrItem]] | None = None
    if not outside_previous:
        started = time.monotonic()
        engine_name = "cpu-ocr"
        try:
            engine = ocr.get_engine()
            engine_name = engine.name
            arr = photo.array()
            items = engine.read(arr)
            full_ocr = (arr, items)
            gres = gate.decide(arr, items, engine, ctx.previous_odo_km, ctx.max_distance_km)
            trusted = trusted | gres.candidates
            raw = {"candidates": sorted(gres.candidates)}
            if gres.value is not None:
                attempts.append(
                    Attempt("CPU_OCR", engine.name, "ACCEPTED", _ms(started), gres.why, gres.value, raw)
                )
                crop = None
                if gres.box is not None:
                    w, h = photo.image.size
                    bbox = _scale_bbox(gres.box, w / arr.shape[1], h / arr.shape[0])
                    if bbox is not None:
                        crop = _safe_render_crop(photo.image, bbox)
                return OdometerResult("RECOGNIZED", gres.value, "CPU_OCR", None, cap, attempts, crop)
            attempts.append(Attempt("CPU_OCR", engine.name, "ESCALATED", _ms(started), gres.why, None, raw))
        except Exception as e:  # noqa: BLE001 - 기존 OCR이 실패해도 VLM으로 넘긴다
            attempts.append(Attempt("CPU_OCR", engine_name, "ERROR", _ms(started), type(e).__name__))

    run, model = vlm.run_vlm(photo.jpeg(vlm.IMAGE_SIDE), PROMPT, "odometer", SCHEMA, ctx.vlm_allowed)
    if run.status != "ok":
        reason: CheckReason = {
            "disabled": "VLM_DISABLED",
            "limit": "LIMIT_REACHED",
            "error": "SYSTEM_ERROR",
        }[run.status]
        return _check(reason, attempts + run.attempts(model), captured_at=cap)

    d = run.data if isinstance(run.data, dict) else {}
    km = d.get("odometer_km")
    km = km if isinstance(km, int) and not isinstance(km, bool) and km > 0 else None
    if d.get("readable") is not True or km is None:
        return _check(
            "UNREADABLE",
            attempts + run.attempts(model, "REJECTED", "UNREADABLE", raw=d),
            captured_at=cap,
        )

    crop = _safe_locate_vlm_crop(photo, km, d.get("box"), detections, full_ocr)

    raw_others = d.get("other_numbers")
    others = [x.get("value") for x in raw_others if isinstance(x, dict)] if isinstance(raw_others, list) else []
    raw_trips = d.get("trip_candidates")
    shown = [*(raw_trips if isinstance(raw_trips, list) else []), *others]
    if d.get("unit") != "km" or any(
        isinstance(x, (int, float)) and not isinstance(x, bool) and x == km for x in shown
    ):
        why: CheckReason = "WEAK_EVIDENCE"
    elif trusted and km not in trusted and not (outside_previous and _in_previous_range(km, ctx)):
        why = "ENGINES_DISAGREE"
    else:
        return OdometerResult(
            "RECOGNIZED",
            km,
            "VLM",
            None,
            cap,
            attempts + run.attempts(model, "ACCEPTED", None, km, d),
            crop,
        )
    return _check(why, attempts + run.attempts(model, "REJECTED", why, km, d), km, cap, crop)
