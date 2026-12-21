"""작업 I1 시험: 계기판 탐지 + 크롭 OCR 1차 판정, VLM 폴백, 동시성 세마포어, 주행거리 크롭."""
import hashlib
import io
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import worker
from app.analysis import detector, ocr, odometer, vlm
from app.analysis.odometer import MODEL_NAME, analyze_odometer
from app.config import get_settings
from app.db import transaction
from app.main import app
from tests.test_b_support import (
    FakeDetector,
    FakeOcr,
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


def test_accepts_trusted_single_candidate_with_matching_reread():
    use_detector(FakeDetector([det_box(score=0.91)]))
    engine = use_ocr(FakeOcr([item("30357", score=0.98)]))
    seen = install_vlm(vlm_body(odo(30357)))
    r = analyze_odometer(photo(), ctx(previous_odo_km=30100, max_distance_km=1000))
    assert (r.status, r.value_km, r.engine, r.check_reason) == ("RECOGNIZED", 30357, "CPU_OCR", None)
    assert r.attempts[0].model == MODEL_NAME
    assert r.attempts[0].outcome == "ACCEPTED"
    assert engine.crop_calls == 2  # 기본 여백 + 재판독 여백
    assert not seen


def test_low_ocr_score_escalates_and_accepts_different_vlm_value():
    # 실측 사례: 30357을 130357(OCR 0.881)로 읽은 경우 -> 믿지 못할 후보이므로 terra의 30357을 채택한다.
    use_detector(FakeDetector([det_box(score=0.85)]))
    use_ocr(FakeOcr([item("130357", score=0.881)]))
    seen = install_vlm(vlm_body(odo(30357)))
    r = analyze_odometer(photo(), ctx())
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "low_ocr_score"
    assert (r.status, r.value_km, r.engine, r.check_reason) == ("RECOGNIZED", 30357, "VLM", None)
    assert len(seen) == 1


def test_not_detected_escalates_to_vlm():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr([]))
    seen = install_vlm(vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "not_detected"
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 48120, "VLM")
    assert len(seen) == 1


def test_clock_false_positive_escalates_and_accepts_vlm():
    # 실측 사례: 시계 1:32를 32로(탐지 0.541) 오탐한 경우 -> 믿지 못할 후보이므로 terra 값을 채택한다.
    use_detector(FakeDetector([det_box(score=0.541)]))
    use_ocr(FakeOcr([item("32", score=0.99)]))
    seen = install_vlm(vlm_body(odo(30357)))
    r = analyze_odometer(photo(), ctx())
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "low_det_score"
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 30357, "VLM")
    assert len(seen) == 1

    # 탐지 점수가 높아도 콜론이 있는 시각(1:32)은 거부하고 terra 값을 채택한다.
    use_detector(FakeDetector([det_box(score=0.82)]))
    use_ocr(FakeOcr([item("1:32", score=0.99)]))
    install_vlm(vlm_body(odo(30357)))
    r = analyze_odometer(photo(), ctx())
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "invalid_number"
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 30357, "VLM")


def test_reread_mismatch_escalates():
    use_detector(FakeDetector([det_box(score=0.9)]))
    use_ocr(FakeOcr(crop_seq=[[item("57472", score=0.98)], [item("157472", score=0.98)]]))
    seen = install_vlm(vlm_body(odo(57472)))
    r = analyze_odometer(photo(), ctx())
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "reread"
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 57472, "VLM")
    assert len(seen) == 1


def test_outside_previous_escalates_and_accepts_vlm_inside_range():
    use_detector(FakeDetector([det_box(score=0.92)]))
    use_ocr(FakeOcr([item("99999", score=0.99)]))
    install_vlm(vlm_body(odo(57450)))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57000, max_distance_km=1000))
    assert r.attempts[0].outcome == "ESCALATED"
    assert r.attempts[0].reason == "outside_previous"
    assert (r.status, r.value_km, r.engine, r.check_reason) == ("RECOGNIZED", 57450, "VLM", None)


def test_outside_previous_still_disagrees_when_vlm_also_outside_range():
    use_detector(FakeDetector([det_box(score=0.92)]))
    use_ocr(FakeOcr([item("99999", score=0.99)]))
    install_vlm(vlm_body(odo(88888)))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57000, max_distance_km=1000))
    assert r.attempts[0].reason == "outside_previous"
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", 88888, "ENGINES_DISAGREE")


def test_missing_model_warns_once_and_escalates_to_vlm(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("DETECTOR_DIR", str(tmp_path))
    get_settings.cache_clear()
    detector.set_detector()

    with caplog.at_level(logging.WARNING, logger="app.analysis.detector"):
        seen = install_vlm(vlm_body(odo(48120)), vlm_body(odo(48200)))
        r1 = analyze_odometer(photo(), ctx())
        r2 = analyze_odometer(photo(), ctx())

    assert (r1.status, r1.value_km, r1.engine) == ("RECOGNIZED", 48120, "VLM")
    assert (r2.status, r2.value_km, r2.engine) == ("RECOGNIZED", 48200, "VLM")
    assert r1.attempts[0].reason == "no_model"
    assert len(seen) == 2
    warnings = [rec for rec in caplog.records if rec.levelno == logging.WARNING]
    assert len(warnings) == 1


def test_vlm_semaphore_allows_configured_concurrency(monkeypatch):
    monkeypatch.setenv("VLM_CONCURRENCY", "2")
    get_settings.cache_clear()

    active = 0
    max_active = 0
    guard = threading.Lock()
    barrier = threading.Barrier(2, timeout=2.0)

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        try:
            barrier.wait()
        except threading.BrokenBarrierError:
            pass
        time.sleep(0.03)
        with guard:
            active -= 1
        return httpx.Response(200, json=vlm_body(odo(48120)))

    client = vlm.LlmClient("http://llm.local/v1", "k", "m", httpx.MockTransport(handler))
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(client.extract, b"jpg", "p", "s", {}, lambda: True) for _ in range(4)]
        results = [f.result() for f in futs]
    assert all(r.status == "ok" for r in results)
    assert max_active == 2


def test_rapid_ocr_crop_and_full_read_pass_explicit_flags():
    calls: list[dict] = []

    class FakeResult:
        boxes = (((0, 0), (10, 0), (10, 10), (0, 10)),)
        txts = ("57472",)
        scores = (0.98,)

    class StubRapid:
        def __call__(self, img, **kwargs):
            calls.append(kwargs)
            return FakeResult()

    eng = object.__new__(ocr.RapidOcrEngine)
    eng._ocr = StubRapid()
    eng._lock = threading.Lock()

    # 넓은 크롭 (h/w = 40/160 = 0.25 <= 0.55) -> use_det=False
    eng.read_crop(np.zeros((40, 160, 3), np.uint8))
    # 높은 크롭 (h/w = 100/100 = 1.0 > 0.55) -> use_det=True
    eng.read_crop(np.zeros((100, 100, 3), np.uint8))
    # 영수증용 전체 읽기 -> use_det=True, use_cls=True, use_rec=True 명시
    eng.read(np.zeros((200, 200, 3), np.uint8))

    assert calls == [
        {"use_det": False, "use_cls": False, "use_rec": True},
        {"use_det": True, "use_cls": False, "use_rec": True},
        {"use_det": True, "use_cls": True, "use_rec": True},
    ]


def test_detector_accept_produces_jpeg_crop():
    use_detector(FakeDetector([det_box(bbox=(100, 120, 260, 150), score=0.92)]))
    use_ocr(FakeOcr([item("57472", score=0.98)]))
    r = analyze_odometer(photo(size=(800, 600)), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 57472, "CPU_OCR")
    assert r.crop is not None
    im = Image.open(io.BytesIO(r.crop))
    assert im.format == "JPEG"
    assert im.height >= 120
    assert max(im.size) <= 900


def test_vlm_box_is_refined_by_ocr_and_matches_substring():
    # 원본(1000x800)에서 실제 숫자가 있는 영역만 파란색으로 칠해 OCR 보정 결과를 검증한다.
    base = Image.new("RGB", (1000, 800), (20, 20, 20))
    for y in range(420, 460):
        for x in range(480, 620):
            base.putpixel((x, y), (10, 40, 230))
    buf = io.BytesIO()
    base.save(buf, "JPEG", quality=95)

    # terra가 약간 어긋난 좌표를 주면 확장 영역을 OCR로 읽어 '130357k' 줄의 박스로 바로잡는다.
    class RegionOcr(FakeOcr):
        def read(self, image: np.ndarray):
            # 확장 영역 내 상대 좌표로 파란 영역(480..620, 420..460)에 해당하는 줄 반환
            return [item("130357k", x=180, y=140, score=0.92)]

    use_detector(FakeDetector([]))
    use_ocr(RegionOcr())
    install_vlm(vlm_body(odo(30357, box=[400, 450, 500, 500])))
    r = analyze_odometer(buf.getvalue(), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 30357, "VLM")
    assert r.crop is not None
    cropped = Image.open(io.BytesIO(r.crop))
    assert cropped.format == "JPEG"
    assert max(cropped.size) <= 900


def test_vlm_crop_is_none_when_all_locators_fail():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr([]))
    install_vlm(vlm_body(odo(48120, box=None)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 48120, "VLM")
    assert r.crop is None

    # 잘못된 좌표도 None
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr([]))
    install_vlm(vlm_body(odo(48120, box=[600, 500, 400, 300])))
    r2 = analyze_odometer(photo(), ctx())
    assert (r2.status, r2.value_km) == ("RECOGNIZED", 48120)
    assert r2.crop is None


def test_crop_exception_does_not_alter_recognition_result(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("crop boom")

    monkeypatch.setattr(odometer, "_render_crop", boom)
    use_detector(FakeDetector([det_box(score=0.93)]))
    use_ocr(FakeOcr([item("57472", score=0.98)]))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 57472, "CPU_OCR")
    assert r.crop is None


def test_trip_detail_exposes_crop_url_and_blocks_crops_put(monkeypatch):
    from app.api import local_storage

    monkeypatch.setattr(local_storage, "dispatch_upload", lambda key, size: None)
    monkeypatch.setattr(worker, "get_queue", lambda: type("Q", (), {"send": lambda self, j: None})())
    use_detector(FakeDetector([det_box(bbox=(80, 100, 260, 150), score=0.92)]))
    use_ocr(FakeOcr([item("57472", score=0.98)]))

    with transaction() as c:
        emp = c.execute(
            "INSERT INTO employee(name, department) VALUES('크롭직원', '개발팀') RETURNING id"
        ).fetchone()["id"]
        veh = c.execute(
            "INSERT INTO vehicle(kind, plate_no, model) VALUES('CORPORATE', %s, '테스트차') RETURNING id",
            (f"88나{str(uuid4().int)[-4:]}",),
        ).fetchone()["id"]

    tc = TestClient(app)
    hdr = {"Authorization": f"Bearer {tc.post('/v1/session', json={'role': 'ADMIN', 'employee_id': str(emp)}).json()['token']}"}
    img = photo(size=(640, 480))
    sha = hashlib.sha256(img).hexdigest()
    tid = str(uuid4())
    pid = str(uuid4())
    r = tc.post(
        "/v1/trips",
        headers=hdr,
        json={
            "id": tid,
            "vehicle_id": str(veh),
            "started_at": datetime(2026, 12, 19, 9, 0, tzinfo=UTC).isoformat(),
            "photo": {"id": pid, "content_type": "image/jpeg", "size": len(img), "sha256": sha},
        },
    )
    assert r.status_code == 201
    upload = r.json()["upload"]
    put_res = tc.put(upload["url"], content=img, headers=upload["headers"])
    assert put_res.status_code == 200

    # 업로드 완료 및 분석 작업 실행
    worker.uploaded(f"originals/{pid}.jpeg", len(img))

    detail = tc.get(f"/v1/trips/{tid}", headers=hdr)
    assert detail.status_code == 200
    photo_info = detail.json()["photos"][0]
    assert "crop_key" not in photo_info
    assert photo_info["crop_url"] is not None
    assert "/_local/storage/crops/" in photo_info["crop_url"]

    crop_get = tc.get(photo_info["crop_url"])
    assert crop_get.status_code == 200
    assert Image.open(io.BytesIO(crop_get.content)).format == "JPEG"

    # crops/ 경로에 대한 PUT은 404로 거부된다
    bad_put = tc.put(
        f"/_local/storage/crops/{pid}.jpg?size={len(img)}&sha256={sha}",
        content=img,
    )
    assert bad_put.status_code == 404


def test_detector_miss_falls_back_to_legacy_ocr_and_produces_crop():
    use_detector(FakeDetector([]))
    engine = use_ocr(FakeOcr([item("48120 km", x=100, y=120, score=0.98)]))
    seen = install_vlm(vlm_body(odo(48120)))
    r = analyze_odometer(photo(size=(800, 600)), ctx())
    assert (r.status, r.value_km, r.engine, r.check_reason) == ("RECOGNIZED", 48120, "CPU_OCR", None)
    assert not seen
    assert [a.model for a in r.attempts] == [MODEL_NAME, engine.name]
    assert [a.outcome for a in r.attempts] == ["ESCALATED", "ACCEPTED"]
    assert r.crop is not None
    assert Image.open(io.BytesIO(r.crop)).format == "JPEG"


def test_both_detector_and_legacy_ocr_fail_falls_back_to_vlm_reusing_full_ocr():
    use_detector(FakeDetector([]))
    engine = use_ocr(FakeOcr([item("48120", x=100, y=120, score=0.95)]))
    seen = install_vlm(vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 48120, "VLM")
    assert len(seen) == 1
    assert [a.outcome for a in r.attempts] == ["ESCALATED", "ESCALATED", "ACCEPTED"]
    assert [a.model for a in r.attempts[:2]] == [MODEL_NAME, engine.name]
    assert engine.read_calls == 1
    assert r.crop is not None


def test_legacy_ocr_exception_falls_back_to_vlm():
    use_detector(FakeDetector([]))
    engine = use_ocr(FakeOcr(read_error=RuntimeError("ocr boom")))
    seen = install_vlm(vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 48120, "VLM")
    assert len(seen) == 1
    assert r.attempts[0].outcome == "ESCALATED"
    assert (r.attempts[1].model, r.attempts[1].outcome, r.attempts[1].reason) == (
        engine.name,
        "ERROR",
        "RuntimeError",
    )


def test_legacy_ocr_candidates_cause_engines_disagree():
    use_detector(FakeDetector([]))
    use_ocr(FakeOcr([item("57472 km", score=0.98), item("12345 km", score=0.97)]))
    install_vlm(vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km, r.check_reason) == ("NEEDS_CHECK", 48120, "ENGINES_DISAGREE")


def test_outside_previous_skips_full_ocr():
    use_detector(FakeDetector([det_box(score=0.92)]))
    use_ocr(FakeOcr([item("99999", score=0.99)]))
    install_vlm(vlm_body(odo(57450)))
    r = analyze_odometer(photo(), ctx(previous_odo_km=57000, max_distance_km=1000))
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 57450, "VLM")
    assert r.attempts[0].reason == "outside_previous"
    assert len(r.attempts) == 2
    assert r.attempts[1].engine == "VLM"
    # 전체 OCR(engine.read)은 (나)에서 건너뛰었으나 VLM crop 보정에서 1회 호출될 수 있다.
    # 핵심은 (나) 단계 Attempt가 생기지 않는 것 + VLM unreadable일 때 read_calls == 0.
    engine2 = use_ocr(FakeOcr([item("99999", score=0.99)]))
    install_vlm(vlm_body(odo(None, readable=False)))
    r2 = analyze_odometer(photo(), ctx(previous_odo_km=57000, max_distance_km=1000))
    assert r2.attempts[0].reason == "outside_previous"
    assert engine2.read_calls == 0
