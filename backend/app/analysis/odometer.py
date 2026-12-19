import time
from typing import Any

from app.analysis import gate, ocr, vlm
from app.analysis.imaging import open_photo
from app.contracts import AnalysisContext, Attempt, CheckReason, OdometerResult

_NUMBER = {"type": "number"}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["odometer_km", "trip_candidates", "other_numbers", "unit", "display_type",
                 "evidence_label", "readable", "reason"],
    "properties": {
        "odometer_km": {"type": ["integer", "null"]},
        "trip_candidates": {"type": "array", "items": _NUMBER},
        "other_numbers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["value", "label"],
            "properties": {"value": _NUMBER, "label": {"type": "string"}},
        }},
        "unit": {"type": "string", "enum": ["km", "mi", "unknown"]},
        "display_type": {"type": "string", "enum": ["digital", "analog", "unknown"]},
        "evidence_label": {"type": ["string", "null"]},
        "readable": {"type": "boolean"},
        "reason": {"type": ["string", "null"]},
    },
}
PROMPT = (
    "자동차 계기판 사진이다. 총 누적 주행거리(ODO, TOTAL, 총주행거리)만 odometer_km에 정수로 적는다. "
    "TRIP A/B 구간 거리(보통 소수점이 있다), 주행 가능 거리, 평균 연비, 속도, 시각, 온도는 odometer_km에 넣지 않고 "
    "각각 trip_candidates와 other_numbers에 적는다. 숫자가 잘렸거나 흐려서 확신할 수 없으면 "
    "추측하지 말고 odometer_km을 null, readable을 false로 한다. 0을 넣지 않는다."
)


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _check(reason: CheckReason, attempts: list[Attempt], value_km: int | None = None, captured_at=None):
    return OdometerResult("NEEDS_CHECK", value_km, None, reason, captured_at, attempts)


def analyze_odometer(image: bytes, ctx: AnalysisContext) -> OdometerResult:
    photo = open_photo(image)
    if photo is None:
        return OdometerResult("NEEDS_CHECK", None, None, "UNREADABLE", None,
                              [Attempt("CPU_OCR", "decode", "ERROR", 0, "UNDECODABLE")])
    cap = photo.captured_at
    attempts: list[Attempt] = []
    first: frozenset[int] = frozenset()

    started = time.monotonic()
    name = "ocr"
    try:
        engine = ocr.get_engine()
        name = engine.name
        arr = photo.array()
        res = gate.decide(arr, engine.read(arr), engine, ctx.previous_odo_km, ctx.max_distance_km)
    except Exception as e:  # noqa: BLE001 - OCR가 실패해도 terra로 넘긴다
        attempts.append(Attempt("CPU_OCR", name, "ERROR", _ms(started), type(e).__name__))
    else:
        first = res.candidates
        raw = {"candidates": sorted(res.candidates)}
        if res.value is not None:
            attempts.append(Attempt("CPU_OCR", name, "ACCEPTED", _ms(started), res.why, res.value, raw))
            return OdometerResult("RECOGNIZED", res.value, "CPU_OCR", None, cap, attempts)
        attempts.append(Attempt("CPU_OCR", name, "ESCALATED", _ms(started), res.why, None, raw))

    run, model = vlm.run_terra(photo.jpeg(), PROMPT, "odometer", SCHEMA, ctx.vlm_allowed)
    if run.status != "ok":
        reason: CheckReason = {"disabled": "VLM_DISABLED", "limit": "LIMIT_REACHED", "error": "SYSTEM_ERROR"}[run.status]
        return _check(reason, attempts + run.attempts(model), captured_at=cap)

    d = run.data or {}
    km = d.get("odometer_km")
    km = km if isinstance(km, int) and not isinstance(km, bool) and km > 0 else None
    if not d.get("readable") or km is None:
        return _check("UNREADABLE", attempts + run.attempts(model, "REJECTED", "UNREADABLE", raw=d), captured_at=cap)

    others = [x.get("value") for x in d.get("other_numbers") or [] if isinstance(x, dict)]
    shown = [*(d.get("trip_candidates") or []), *others]
    if d.get("unit") != "km" or any(isinstance(x, (int, float)) and x == km for x in shown):
        why: CheckReason = "WEAK_EVIDENCE"
    elif first and km not in first:
        why = "ENGINES_DISAGREE"
    else:
        return OdometerResult("RECOGNIZED", km, "VLM", None, cap,
                              attempts + run.attempts(model, "ACCEPTED", None, km, d))
    return _check(why, attempts + run.attempts(model, "REJECTED", why, km, d), km, cap)
