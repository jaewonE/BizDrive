import httpx
import pytest

from app.analysis import ocr, vlm
from app.analysis.odometer import analyze_odometer
from tests.test_b_support import FakeOcr, Limit, ctx, install_terra, item, odo, photo, terra_body, use_ocr


@pytest.fixture(autouse=True)
def _reset():
    yield
    ocr.set_engine(None)
    vlm.set_client()


# ocr_gate.py의 반례 9개. want가 None이면 1차가 채택하지 않고 terra로 넘어가야 한다.
GATE_CASES = [
    ("TRIP A 12345 km", [item("TRIP A 12345 km")], None),
    ("TRIP 1234 km", [item("TRIP 1234 km")], None),
    ("TRIP 라벨이 위쪽에 따로", [item("TRIP B", 50, 10), item("12345km", 50, 50)], None),
    ("주행 가능 거리", [item("주행 가능 거리 10250 km")], None),
    ("ODO 4자리", [item("ODO 4640 km")], 4640),
    ("라벨 없는 5자리", [item("57472km")], 57472),
    ("후보 2개", [item("57472km"), item("12345 km", 50, 200)], None),
    ("ODO 0000", [item("ODO 0000 km")], None),
    ("속도", [item("12000 km/h")], None),
]


@pytest.mark.parametrize(("name", "items", "want"), GATE_CASES, ids=[c[0] for c in GATE_CASES])
def test_gate_counterexamples(name, items, want):
    use_ocr(FakeOcr(items))
    seen = install_terra(terra_body(odo(None, readable=False)))
    r = analyze_odometer(photo(), ctx())
    if want is None:
        assert r.attempts[0].outcome == "ESCALATED"
        assert len(seen) == 1
        assert r.status == "NEEDS_CHECK"
    else:
        assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", want, "CPU_OCR")
        assert r.attempts[0].outcome == "ACCEPTED"
        assert not seen


def test_gate_rejects_low_confidence_and_changed_reread():
    use_ocr(FakeOcr([item("ODO 4640 km", score=0.5)]))
    install_terra(terra_body(odo(None, readable=False)))
    assert analyze_odometer(photo(), ctx()).attempts[0].outcome == "ESCALATED"


def test_gate_previous_odo_range():
    use_ocr(FakeOcr([item("57472km")]))
    install_terra(terra_body(odo(None, readable=False)))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57000, max_distance_km=100))
    assert r.attempts[0].outcome == "ESCALATED"
    use_ocr(FakeOcr([item("57472km")]))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57400, max_distance_km=100))
    assert r.status == "RECOGNIZED"


# 5장 판정표. 1차는 항상 후보 없음(또는 지정)으로 두고 terra 응답만 바꾼다.
def run_terra(data, first=None, allowed=None):
    use_ocr(FakeOcr(first or []))
    seen = install_terra(terra_body(data))
    return analyze_odometer(photo(), ctx(allowed)), seen


def test_table_recognized_and_cost():
    r, seen = run_terra(odo(48120))
    assert (r.status, r.value_km, r.engine, r.check_reason) == ("RECOGNIZED", 48120, "VLM", None)
    a = r.attempts[-1]
    assert (a.engine, a.outcome, a.value_km) == ("VLM", "ACCEPTED", 48120)
    assert a.cost_usd == pytest.approx(3000 * 1e-6 + 40 * 5e-6)
    body = seen[0].read().decode()
    assert '"store":false' in body.replace(" ", "") and '"effort":"low"' in body.replace(" ", "")
    assert "json_schema" in body and "image_url" in body
    assert seen[0].headers["authorization"] == "Bearer test-key"


@pytest.mark.parametrize("data", [
    odo(None, readable=False), odo(None), odo(0), odo(48120, readable=False)])
def test_table_unreadable(data):
    r, _ = run_terra(data)
    assert (r.status, r.value_km, r.check_reason, r.engine) == ("NEEDS_CHECK", None, "UNREADABLE", None)


@pytest.mark.parametrize("data", [
    odo(48120, unit="mi"), odo(48120, unit="unknown"),
    odo(48120, trip_candidates=[48120]),
    odo(48120, other_numbers=[{"value": 48120, "label": "주행 가능 거리"}])])
def test_table_weak_evidence(data):
    r, _ = run_terra(data)
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", 48120, "WEAK_EVIDENCE")


def test_table_engines_disagree():
    r, _ = run_terra(odo(48120), first=[item("57472km"), item("12345 km", 50, 200)])
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", 48120, "ENGINES_DISAGREE")


def test_table_agree_with_first_candidates():
    r, _ = run_terra(odo(12345), first=[item("57472km"), item("12345 km", 50, 200)])
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 12345, "VLM")


def test_table_weak_evidence_comes_before_disagree():
    r, _ = run_terra(odo(48120, unit="mi"), first=[item("57472km"), item("12345 km", 50, 200)])
    assert r.check_reason == "WEAK_EVIDENCE"


def test_terra_disabled():
    use_ocr(FakeOcr())
    vlm.set_client(None)
    allowed = Limit()
    r = analyze_odometer(photo(), ctx(allowed))
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "VLM_DISABLED")
    assert allowed.calls == 0


def test_daily_limit_reached_makes_no_call():
    use_ocr(FakeOcr())
    seen = install_terra(terra_body(odo()))
    allowed = Limit(0)
    r = analyze_odometer(photo(), ctx(allowed))
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "LIMIT_REACHED")
    assert allowed.calls == 1 and not seen


def test_timeout_retries_once_and_asks_limit_each_time():
    use_ocr(FakeOcr())
    seen = install_terra(httpx.ReadTimeout("t"), httpx.ReadTimeout("t"))
    allowed = Limit()
    r = analyze_odometer(photo(), ctx(allowed))
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "SYSTEM_ERROR")
    assert len(seen) == 2 and allowed.calls == 2
    assert [a.reason for a in r.attempts if a.engine == "VLM"] == ["timeout", "timeout"]


def test_retry_succeeds_after_server_error():
    use_ocr(FakeOcr())
    seen = install_terra(503, terra_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km) == ("RECOGNIZED", 48120)
    assert len(seen) == 2
    assert [a.outcome for a in r.attempts if a.engine == "VLM"] == ["ERROR", "ACCEPTED"]


def test_limit_hit_on_retry():
    use_ocr(FakeOcr())
    seen = install_terra(httpx.ReadTimeout("t"), terra_body(odo()))
    r = analyze_odometer(photo(), ctx(Limit(1)))
    assert r.check_reason == "LIMIT_REACHED" and len(seen) == 1


def test_client_error_is_not_retried():
    use_ocr(FakeOcr())
    seen = install_terra(401)
    r = analyze_odometer(photo(), ctx())
    assert r.check_reason == "SYSTEM_ERROR" and len(seen) == 1


def test_ocr_failure_falls_back_to_terra():
    use_ocr(FakeOcr(error=RuntimeError("model missing")))
    install_terra(terra_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km) == ("RECOGNIZED", 48120)
    assert r.attempts[0].outcome == "ERROR"


@pytest.mark.parametrize("fmt", ["JPEG", "PNG", "WEBP", "HEIF", "MPO"])
def test_input_formats(fmt):
    use_ocr(FakeOcr([item("ODO 4640 km")]))
    r = analyze_odometer(photo(fmt), ctx())
    assert (r.status, r.value_km) == ("RECOGNIZED", 4640)


@pytest.mark.parametrize("data", [b"", b"not an image", photo()[:80]])
def test_broken_file_is_needs_check(data):
    use_ocr(FakeOcr([item("ODO 4640 km")]))
    seen = install_terra(terra_body(odo()))
    r = analyze_odometer(data, ctx())
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", None, "UNREADABLE")
    assert not seen


def test_engine_is_created_once(monkeypatch):
    made = []

    class Counting(FakeOcr):
        def __init__(self):
            super().__init__([item("ODO 4640 km")])
            made.append(1)

    monkeypatch.setattr(ocr, "RapidOcrEngine", Counting)
    ocr.set_engine(None)
    for _ in range(3):
        analyze_odometer(photo(), ctx())
    assert len(made) == 1
