import json

import httpx
import pytest

from app.analysis import detector, ocr, vlm
from app.analysis.odometer import MODEL_NAME, analyze_odometer
from app.config import get_settings
from tests.test_b_support import (
    FakeDetector,
    FakeOcr,
    Limit,
    ctx,
    det_box,
    install_vlm,
    item,
    odo,
    photo,
    use_detector,
    use_ocr,
    vlm_body,
)


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(vlm, "_sleep", lambda _: None)
    yield
    detector.set_detector()
    ocr.set_engine(None)
    vlm.set_client()
    get_settings.cache_clear()


# 새 1차 판정: 탐지(>=0.6) + 크롭 OCR(>=0.95, 정수 4~6자리, 소수점/콜론 없음) + 단일 후보 + 재판독 일치.
FIRST_STAGE_CASES = [
    ("정상 4자리", [det_box(score=0.88)], [item("4640", score=0.98)], 4640),
    ("정상 5자리", [det_box(score=0.91)], [item("57472", score=0.97)], 57472),
    ("소수점 포함(TRIP)", [det_box(score=0.91)], [item("1234.5", score=0.99)], None),
    ("콜론 포함(시각)", [det_box(score=0.91)], [item("12:34", score=0.99)], None),
    ("3자리 이하", [det_box(score=0.91)], [item("320", score=0.99)], None),
    ("7자리 이상", [det_box(score=0.91)], [item("1234567", score=0.99)], None),
    ("0000", [det_box(score=0.91)], [item("0000", score=0.99)], None),
    ("후보 2개", [det_box(score=0.91)], [item("57472", score=0.98), item("12345", score=0.97)], None),
    ("낮은 탐지 점수", [det_box(score=0.54)], [item("57472", score=0.99)], None),
    ("낮은 OCR 점수", [det_box(score=0.91)], [item("130357", score=0.881)], None),
]


@pytest.mark.parametrize(("name", "dets", "items", "want"), FIRST_STAGE_CASES, ids=[c[0] for c in FIRST_STAGE_CASES])
def test_first_stage_cases(name, dets, items, want):
    use_detector(FakeDetector(dets))
    use_ocr(FakeOcr(items))
    seen = install_vlm(vlm_body(odo(None, readable=False)))
    r = analyze_odometer(photo(), ctx())
    if want is None:
        assert r.attempts[0].outcome == "ESCALATED"
        assert r.attempts[0].model == MODEL_NAME
        assert len(seen) == 1
        assert r.status == "NEEDS_CHECK"
    else:
        assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", want, "CPU_OCR")
        assert r.attempts[0].outcome == "ACCEPTED"
        assert r.attempts[0].model == MODEL_NAME
        assert not seen


def test_first_stage_previous_odo_range():
    use_detector(FakeDetector([det_box()]))
    use_ocr(FakeOcr([item("57472", score=0.98)]))
    install_vlm(vlm_body(odo(None, readable=False)))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57000, max_distance_km=100))
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "outside_previous"

    use_detector(FakeDetector([det_box()]))
    use_ocr(FakeOcr([item("57472", score=0.98)]))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57400, max_distance_km=100))
    assert r.status == "RECOGNIZED"


# 5장 판정표. 1차는 기본 미탐지로 두고 VLM 응답만 바꾼다.
def run_vlm_case(data, dets=None, first=None, allowed=None, **ctx_kw):
    use_detector(FakeDetector(dets or []))
    use_ocr(FakeOcr(first or []))
    seen = install_vlm(vlm_body(data))
    return analyze_odometer(photo(), ctx(allowed, **ctx_kw)), seen


def test_table_recognized_and_zero_cost(monkeypatch):
    monkeypatch.setenv("VLM_REASONING_EFFORT", "medium")
    get_settings.cache_clear()
    r, seen = run_vlm_case(odo(48120))
    assert (r.status, r.value_km, r.engine, r.check_reason) == ("RECOGNIZED", 48120, "VLM", None)
    a = r.attempts[-1]
    assert (a.engine, a.outcome, a.value_km) == ("VLM", "ACCEPTED", 48120)
    assert a.cost_usd == 0.0
    assert str(seen[0].url) == "http://llm.local/v1/chat/completions"
    body = json.loads(seen[0].read().decode())
    assert body["reasoning_effort"] == "medium"
    assert "temperature" not in body
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["messages"][0]["content"][1]["type"] == "image_url"
    assert seen[0].headers["authorization"] == "Bearer test-key"


def test_vlm_sends_temperature_only_when_reasoning_effort_is_none(monkeypatch):
    monkeypatch.setenv("VLM_REASONING_EFFORT", "none")
    get_settings.cache_clear()
    r, seen = run_vlm_case(odo(48120))
    assert r.status == "RECOGNIZED"
    body = json.loads(seen[0].read().decode())
    assert body["reasoning_effort"] == "none"
    assert body["temperature"] == 0


@pytest.mark.parametrize(
    "data",
    [odo(None, readable=False), odo(None), odo(0), odo(48120, readable=False)],
)
def test_table_unreadable(data):
    r, _ = run_vlm_case(data)
    assert (r.status, r.value_km, r.check_reason, r.engine) == ("NEEDS_CHECK", None, "UNREADABLE", None)


@pytest.mark.parametrize(
    "data",
    [
        odo(48120, unit="mi"),
        odo(48120, unit="unknown"),
        odo(48120, trip_candidates=[48120]),
        odo(48120, other_numbers=[{"value": 48120, "label": "주행 가능 거리"}]),
    ],
)
def test_table_weak_evidence(data):
    r, _ = run_vlm_case(data)
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", 48120, "WEAK_EVIDENCE")


def test_table_engines_disagree():
    r, _ = run_vlm_case(
        odo(48120),
        dets=[det_box()],
        first=[item("57472", score=0.98), item("12345", score=0.97)],
    )
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", 48120, "ENGINES_DISAGREE")


def test_table_agree_with_first_candidates():
    r, _ = run_vlm_case(
        odo(12345),
        dets=[det_box()],
        first=[item("57472", score=0.98), item("12345", score=0.97)],
    )
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 12345, "VLM")


def test_table_weak_evidence_comes_before_disagree():
    r, _ = run_vlm_case(
        odo(48120, unit="mi"),
        dets=[det_box()],
        first=[item("57472", score=0.98), item("12345", score=0.97)],
    )
    assert r.check_reason == "WEAK_EVIDENCE"


def test_vlm_disabled():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr())
    vlm.set_client(None)
    allowed = Limit()
    r = analyze_odometer(photo(), ctx(allowed))
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "VLM_DISABLED")
    assert allowed.calls == 0


def test_daily_limit_reached_makes_no_call():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr())
    seen = install_vlm(vlm_body(odo()))
    allowed = Limit(0)
    r = analyze_odometer(photo(), ctx(allowed))
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "LIMIT_REACHED")
    assert allowed.calls == 1 and not seen


def test_timeout_retries_once_and_asks_limit_each_time():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr())
    seen = install_vlm(httpx.ReadTimeout("t"), httpx.ReadTimeout("t"))
    allowed = Limit()
    r = analyze_odometer(photo(), ctx(allowed))
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "SYSTEM_ERROR")
    assert len(seen) == 2 and allowed.calls == 2
    assert [a.reason for a in r.attempts if a.engine == "VLM"] == ["timeout", "timeout"]


def test_retry_succeeds_after_server_error():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr())
    seen = install_vlm(503, vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km) == ("RECOGNIZED", 48120)
    assert len(seen) == 2
    assert [a.outcome for a in r.attempts if a.engine == "VLM"] == ["ERROR", "ACCEPTED"]


def test_limit_hit_on_retry():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr())
    seen = install_vlm(httpx.ReadTimeout("t"), vlm_body(odo()))
    r = analyze_odometer(photo(), ctx(Limit(1)))
    assert r.check_reason == "LIMIT_REACHED" and len(seen) == 1


def test_client_error_is_not_retried():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr())
    seen = install_vlm(401)
    r = analyze_odometer(photo(), ctx())
    assert r.check_reason == "SYSTEM_ERROR" and len(seen) == 1


def test_ocr_failure_falls_back_to_vlm():
    use_detector(FakeDetector([det_box()]))
    use_ocr(FakeOcr(error=RuntimeError("model missing")))
    install_vlm(vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km) == ("RECOGNIZED", 48120)
    assert r.attempts[0].outcome == "ERROR"


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIF", "MPO"])
def test_input_formats(fmt):
    use_detector(FakeDetector([det_box()]))
    use_ocr(FakeOcr([item("4640", score=0.98)]))
    r = analyze_odometer(photo(fmt), ctx())
    assert (r.status, r.value_km) == ("RECOGNIZED", 4640)


@pytest.mark.parametrize("data", [b"", b"not an image", photo()[:80]])
def test_broken_file_is_needs_check(data):
    use_detector(FakeDetector([det_box()]))
    use_ocr(FakeOcr([item("4640", score=0.98)]))
    seen = install_vlm(vlm_body(odo()))
    r = analyze_odometer(data, ctx())
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "UNREADABLE")
    assert not seen


def test_engine_is_created_once(monkeypatch):
    made = []

    class Counting(FakeOcr):
        def __init__(self):
            super().__init__([item("4640", score=0.98)])
            made.append(1)

    use_detector(FakeDetector([det_box()]))
    monkeypatch.setattr(ocr, "RapidOcrEngine", Counting)
    ocr.set_engine(None)
    for _ in range(3):
        analyze_odometer(photo(), ctx())
    assert len(made) == 1
