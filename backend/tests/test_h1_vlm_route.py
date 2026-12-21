"""작업 H1 시험: 사내 LLM 교체와 카카오 지도 거리 비교."""
import base64
import hashlib
import io
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import route_check
from app.adapters.rest import kakao
from app.analysis import ocr, vlm
from app.analysis.odometer import analyze_odometer
from app.analysis.receipt import analyze_receipt
from app.config import get_settings
from app.db import transaction
from app.domain.trips import format_issue, validate
from app.main import app
from app.store import jobs
from tests.test_b_support import FakeOcr, ctx, install_vlm, odo, photo, use_ocr, vlm_body


@pytest.fixture(autouse=True)
def _reset_clients(monkeypatch):
    monkeypatch.setattr(vlm, "_sleep", lambda _: None)
    yield
    ocr.set_engine(None)
    vlm.set_client()
    kakao.set_client()
    get_settings.cache_clear()


# ---------- 1. 사내 LLM (Chat Completions) ----------


def test_llm_disabled_when_base_url_or_key_empty(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_API_KEY", "k")
    get_settings.cache_clear()
    vlm.set_client()
    assert vlm.get_client() is None

    monkeypatch.setenv("LLM_BASE_URL", "http://llm.local/v1")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    vlm.set_client()
    assert vlm.get_client() is None


@pytest.mark.parametrize("err", [httpx.ConnectError("refused"), httpx.ConnectTimeout("timeout")])
def test_llm_connect_failure_does_not_retry(err):
    use_ocr(FakeOcr())
    seen = install_vlm(err, vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert r.status == "NEEDS_CHECK" and r.check_reason == "SYSTEM_ERROR"
    assert len(seen) == 1


def test_llm_retry_waits_3s(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(vlm, "_sleep", lambda s: waits.append(s))
    use_ocr(FakeOcr())
    seen = install_vlm(503, vlm_body(odo(48120)))
    r = analyze_odometer(photo(), ctx())
    assert r.status == "RECOGNIZED" and len(seen) == 2
    assert waits == [3.0]


def test_llm_parses_markdown_fenced_json():
    use_ocr(FakeOcr())
    fenced = "```json\n" + json.dumps(odo(51234)) + "\n```"
    install_vlm(vlm_body(fenced))
    r = analyze_odometer(photo(), ctx())
    assert (r.status, r.value_km, r.engine) == ("RECOGNIZED", 51234, "VLM")


@pytest.mark.parametrize(
    "bad",
    [
        {"odometer_km": "48120", "readable": True, "unit": "km"},
        {"odometer_km": 48120, "readable": "true", "unit": "km"},
        {"odometer_km": 48120, "readable": True, "unit": "km", "trip_candidates": 48120, "other_numbers": "bad"},
        {"odometer_km": True, "readable": True, "unit": "km"},
    ],
)
def test_llm_odometer_malformed_types_do_not_raise(bad):
    use_ocr(FakeOcr())
    install_vlm(vlm_body(bad))
    r = analyze_odometer(photo(), ctx())
    assert r.status in ("RECOGNIZED", "NEEDS_CHECK")
    if bad.get("odometer_km") != 48120 or bad.get("readable") is not True:
        assert r.status == "NEEDS_CHECK"


def test_llm_receipt_malformed_types_do_not_raise():
    use_ocr(FakeOcr())
    install_vlm(vlm_body({"liters": "35.1", "amount": True, "unit_price": "1650", "readable": "yes"}))
    r = analyze_receipt(photo(), ctx())
    assert r.status == "NEEDS_CHECK" and r.check_reason == "UNREADABLE"


def test_llm_image_resized_to_1600():
    use_ocr(FakeOcr())
    seen = install_vlm(vlm_body(odo(48120)))
    big = photo("JPEG", size=(3000, 2000))
    r = analyze_odometer(big, ctx())
    assert r.status == "RECOGNIZED"
    body = json.loads(seen[0].read().decode())
    url = body["messages"][0]["content"][1]["image_url"]["url"]
    raw = base64.b64decode(url.split(",", 1)[1])
    im = Image.open(io.BytesIO(raw))
    assert max(im.size) <= 1600


def test_llm_serializes_concurrent_calls_with_lock(monkeypatch):
    monkeypatch.setenv("VLM_CONCURRENCY", "1")
    get_settings.cache_clear()
    active = 0
    max_active = 0
    guard = threading.Lock()

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal active, max_active
        with guard:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.05)
        with guard:
            active -= 1
        return httpx.Response(200, json=vlm_body(odo(48120)))

    client = vlm.LlmClient("http://llm.local/v1", "k", "m", httpx.MockTransport(handler))
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(client.extract, b"jpg", "p", "s", {}, lambda: True) for _ in range(3)]
        results = [f.result() for f in futs]
    assert all(r.status == "ok" for r in results)
    assert max_active == 1


# ---------- 2. 카카오 지도 어댑터 ----------


def _kakao_transport(places: dict[str, tuple[str, str, str]], distance_m: int | None = 35400, nav_code: int = 0):
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        url = str(req.url)
        if "/v2/local/search/address.json" in url:
            q = req.url.params["query"]
            if q in places and places[q][0] == "addr":
                _, x, y = places[q]
                return httpx.Response(200, json={"documents": [{"address_name": f"{q} 주소", "x": x, "y": y}]})
            return httpx.Response(200, json={"documents": []})
        if "/v2/local/search/keyword.json" in url:
            q = req.url.params["query"]
            if q in places:
                _, x, y = places[q]
                return httpx.Response(
                    200,
                    json={"documents": [{"place_name": q, "road_address_name": f"{q} 도로명", "x": x, "y": y}]},
                )
            return httpx.Response(200, json={"documents": []})
        if "/v1/directions" in url:
            if distance_m is None:
                return httpx.Response(200, json={"routes": [{"result_code": nav_code, "result_msg": "경로 없음"}]})
            return httpx.Response(
                200,
                json={"routes": [{"result_code": nav_code, "summary": {"distance": distance_m}}]},
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler), seen


def test_kakao_geocode_fallback_and_waypoints():
    transport, seen = _kakao_transport(
        {
            "출발지A": ("addr", "126.97", "37.55"),
            "경유지B": ("kw", "127.02", "37.49"),
            "도착지C": ("kw", "127.00", "37.26"),
        },
        distance_m=42650,
    )
    client = kakao.KakaoClient("fake-key", transport=transport)
    res = client.estimate("출발지A", "도착지C", ["경유지B"])
    assert res.route_km == 42.6
    assert res.origin_label == "출발지A 주소"
    assert res.destination_label == "도착지C (도착지C 도로명)"
    nav_req = seen[-1]
    assert nav_req.headers["authorization"] == "KakaoAK fake-key"
    assert nav_req.url.params["waypoints"] == "127.02,37.49"


def test_kakao_over_5_waypoints_fails():
    transport, seen = _kakao_transport({})
    client = kakao.KakaoClient("fake-key", transport=transport)
    with pytest.raises(kakao.KakaoError, match="5개"):
        client.estimate("출발", "도착", ["w1", "w2", "w3", "w4", "w5", "w6"])
    assert not seen


def test_kakao_errors_are_short_korean():
    transport, _ = _kakao_transport({})
    client = kakao.KakaoClient("fake-key", transport=transport)
    with pytest.raises(kakao.KakaoError, match="찾지 못했습니다"):
        client.estimate("없는곳", "도착")

    err_client = kakao.KakaoClient(
        "fake-key",
        transport=httpx.MockTransport(lambda req: httpx.Response(401)),
    )
    with pytest.raises(kakao.KakaoError, match="권한"):
        err_client.estimate("A", "B")


# ---------- 3. 도메인 판정 (domain/trips.py) ----------


def _trip_dict(**kw):
    base = {
        "departure_odo_km": 10000,
        "arrival_odo_km": 10050,
        "previous_km": 10000,
        "duplicate": False,
        "started_at": datetime(2026, 12, 19, 9, 0, tzinfo=UTC),
        "ended_at": datetime(2026, 12, 19, 11, 0, tzinfo=UTC),
        "kind": "CORPORATE",
        "has_open": False,
        "photos": [],
        "origin": "서울역",
        "destination": "수원역",
        "route_km": 40.0,
    }
    return {**base, **kw}


def _route_issue(tolerance=50, **kw):
    return validate(_trip_dict(**kw), 1000, tolerance).get("ROUTE_DISTANCE_MISMATCH")


def test_route_distance_validation_one_way_vs_round_trip():
    # 편도 40km, 출도착 다름: 후보 {40, 80}, 허용 오차 50
    assert _route_issue(arrival_odo_km=10030) is None
    assert _route_issue(arrival_odo_km=10090) is None  # |90-40|=50, 경계
    sev, det = _route_issue(arrival_odo_km=10091)  # 편도와 50 초과, 왕복에는 맞음
    assert sev == "INFO"
    assert format_issue("ROUTE_DISTANCE_MISMATCH", sev, det) == (
        "계기판 거리 91km, 지도 편도 40km입니다. 왕복이면 정상입니다"
    )
    assert _route_issue(arrival_odo_km=10130)[0] == "INFO"  # |130-80|=50, 경계
    sev, det = _route_issue(arrival_odo_km=10131)
    assert sev == "WARNING"
    assert format_issue("ROUTE_DISTANCE_MISMATCH", sev, det) == (
        "계기판 거리 131km와 지도 거리 40km(왕복 80km)의 차이가 허용 범위 50km를 넘습니다"
    )

    # 출도착 같음: 후보 {80}
    same = {"origin": "본사", "destination": "본사", "route_km": 80.0}
    assert _route_issue(arrival_odo_km=10130, **same) is None
    sev, det = _route_issue(arrival_odo_km=10131, **same)
    assert sev == "WARNING"
    assert format_issue("ROUTE_DISTANCE_MISMATCH", sev, det) == (
        "계기판 거리 131km와 지도 거리 80km의 차이가 허용 범위 50km를 넘습니다"
    )
    assert _route_issue(arrival_odo_km=10030, **same) is None  # |30-80|=50


def test_route_tolerance_boundaries():
    # 허용 오차 0: 후보와 조금이라도 다르면 경고, 소수 거리도 실수로 비교한다
    assert _route_issue(0, arrival_odo_km=10040) is None
    assert _route_issue(0, arrival_odo_km=10041)[0] == "WARNING"
    assert _route_issue(0, arrival_odo_km=10080)[0] == "INFO"
    assert _route_issue(0, arrival_odo_km=10079)[0] == "WARNING"
    assert _route_issue(0, arrival_odo_km=10040, route_km=40.4)[0] == "WARNING"
    # 임의 값 10: 편도 40km는 30~50, 왕복은 70~90이 범위다
    assert _route_issue(10, arrival_odo_km=10050) is None
    assert _route_issue(10, arrival_odo_km=10051)[0] == "WARNING"
    assert _route_issue(10, arrival_odo_km=10070)[0] == "INFO"
    assert _route_issue(10, arrival_odo_km=10069)[0] == "WARNING"
    assert _route_issue(10, arrival_odo_km=10090)[0] == "INFO"
    assert _route_issue(10, arrival_odo_km=10091)[0] == "WARNING"
    _, det = _route_issue(10, arrival_odo_km=10091)
    assert det["tolerance_km"] == 10
    assert "허용 범위 10km" in format_issue("ROUTE_DISTANCE_MISMATCH", "WARNING", det)
    # 예전에 저장된 경고(허용 오차 없음)도 문구가 나온다
    assert "지나치게" in format_issue("ROUTE_DISTANCE_MISMATCH", "WARNING", {"distance_km": 9, "route_km": 4})


# ---------- 4. DB · API 통합 ----------


def _seed_entities():
    with transaction() as c:
        emp = c.execute(
            "INSERT INTO employee(name, department) VALUES('시험직원', '개발팀') RETURNING id"
        ).fetchone()["id"]
        veh = c.execute(
            "INSERT INTO vehicle(kind, plate_no, model) VALUES('CORPORATE', %s, '테스트차') RETURNING id",
            (f"99가{str(uuid4().int)[-4:]}",),
        ).fetchone()["id"]
    return emp, veh


def _session(client: TestClient, emp_id, role="ADMIN"):
    r = client.post("/v1/session", json={"role": role, "employee_id": str(emp_id)})
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _upload_req(data: bytes):
    return {
        "id": str(uuid4()),
        "content_type": "image/jpeg",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _start_and_finish_trip(client: TestClient, headers: dict, veh_id, dep_km=10000, arr_km=10150):
    img1 = photo()
    img2 = photo(size=(401, 300))
    tid = str(uuid4())
    t0 = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)
    r = client.post(
        "/v1/trips",
        headers=headers,
        json={"id": tid, "vehicle_id": str(veh_id), "started_at": t0.isoformat(), "photo": _upload_req(img1)},
    )
    assert r.status_code == 201
    ver = r.json()["trip"]["version"]
    # 원본 업로드 표시
    with transaction() as c:
        c.execute("UPDATE odometer_photo SET uploaded_at=now(), analysis_status='RECOGNIZED' WHERE trip_id=%s", (tid,))

    r = client.post(
        f"/v1/trips/{tid}/arrival",
        headers=headers,
        json={
            "version": ver,
            "ended_at": (t0 + timedelta(hours=2)).isoformat(),
            "photo": _upload_req(img2),
        },
    )
    assert r.status_code == 200
    ver = r.json()["trip"]["version"]
    with transaction() as c:
        c.execute(
            "UPDATE odometer_photo SET uploaded_at=now(), analysis_status='RECOGNIZED' WHERE trip_id=%s AND phase='ARRIVAL'",
            (tid,),
        )

    r = client.patch(
        f"/v1/trips/{tid}",
        headers=headers,
        json={"version": ver, "departure_odo_km": dep_km, "arrival_odo_km": arr_km},
    )
    assert r.status_code == 200
    return tid, r.json()["version"]


def test_route_check_disabled_returns_null(monkeypatch):
    kakao.set_client(None)
    submitted: list = []
    monkeypatch.setattr(route_check, "submit", lambda tid: submitted.append(tid))
    emp, veh = _seed_entities()
    tc = TestClient(app)
    hdr = _session(tc, emp)
    tid, ver = _start_and_finish_trip(tc, hdr, veh)

    r = tc.patch(
        f"/v1/trips/{tid}",
        headers=hdr,
        json={"version": ver, "origin": "출발지A", "destination": "도착지B"},
    )
    assert r.status_code == 200
    assert r.json()["route_check"] is None
    assert not submitted


def test_route_check_full_flow_and_warning_allows_confirm(monkeypatch):
    transport, _ = _kakao_transport(
        {"출발지A": ("addr", "126.97", "37.55"), "도착지B": ("addr", "127.00", "37.26")},
        distance_m=40000,
    )
    kakao.set_client(kakao.KakaoClient("fake-key", transport=transport))
    queued: list = []
    monkeypatch.setattr(route_check, "submit", lambda tid: queued.append(tid))

    emp, veh = _seed_entities()
    tc = TestClient(app)
    hdr = _session(tc, emp)
    # 거리 150km vs 편도 40km·왕복 80km -> 허용 오차 50 초과 WARNING
    tid, ver = _start_and_finish_trip(tc, hdr, veh, dep_km=10000, arr_km=10150)

    r = tc.patch(
        f"/v1/trips/{tid}",
        headers=hdr,
        json={"version": ver, "origin": "출발지A", "destination": "도착지B"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["route_check"]["status"] == "PENDING"
    assert len(queued) == 1
    ver = body["version"]

    # 백그라운드 작업 실행
    route_check.run(tid)

    r = tc.get(f"/v1/trips/{tid}", headers=hdr)
    assert r.status_code == 200
    body = r.json()
    assert body["route_check"] == {
        "status": "OK",
        "route_km": 40.0,
        "origin_label": "출발지A 주소",
        "destination_label": "도착지B 주소",
        "message": None,
    }
    route_issues = [i for i in body["issues"] if i["code"] == "ROUTE_DISTANCE_MISMATCH"]
    assert len(route_issues) == 1
    assert route_issues[0]["severity"] == "WARNING"
    assert "허용 범위 50km를 넘습니다" in route_issues[0]["message"]

    # 허용 오차를 바꾸면 운행을 다시 저장하지 않아도 경고가 새 기준으로 바뀐다
    settings = tc.get("/v1/admin/settings", headers=hdr).json()
    try:
        assert tc.put("/v1/admin/settings", headers=hdr, json={**settings, "route_tolerance_km": 500}).status_code == 200
        codes = [i["code"] for i in tc.get(f"/v1/trips/{tid}", headers=hdr).json()["issues"]]
        assert "ROUTE_DISTANCE_MISMATCH" not in codes
    finally:
        tc.put("/v1/admin/settings", headers=hdr, json=settings)
    codes = [i["code"] for i in tc.get(f"/v1/trips/{tid}", headers=hdr).json()["issues"]]
    assert "ROUTE_DISTANCE_MISMATCH" in codes

    # WARNING은 확인(CONFIRM)을 막지 않는다
    r = tc.post(f"/v1/trips/{tid}/review", headers=hdr, json={"action": "CONFIRM", "version": ver})
    assert r.status_code == 200
    assert r.json()["review_status"] == "CONFIRMED"


def test_route_check_failed_only_retries_on_address_change_and_pending_recovers(monkeypatch):
    transport, _ = _kakao_transport({})  # 주소 못 찾음 -> FAILED
    kakao.set_client(kakao.KakaoClient("fake-key", transport=transport))
    queued: list = []
    monkeypatch.setattr(route_check, "submit", lambda tid: queued.append(tid))

    emp, veh = _seed_entities()
    tc = TestClient(app)
    hdr = _session(tc, emp)
    tid, ver = _start_and_finish_trip(tc, hdr, veh)

    r = tc.patch(
        f"/v1/trips/{tid}",
        headers=hdr,
        json={"version": ver, "origin": "없는곳", "destination": "도착"},
    )
    ver = r.json()["version"]
    assert len(queued) == 1
    route_check.run(tid)

    r = tc.get(f"/v1/trips/{tid}", headers=hdr)
    assert r.json()["route_check"]["status"] == "FAILED"
    assert r.json()["route_check"]["message"]

    # 같은 주소로 다시 patch하거나 문서번호만 고쳐도 FAILED는 재시도하지 않는다
    r = tc.patch(f"/v1/trips/{tid}", headers=hdr, json={"version": ver, "origin": "없는곳", "document_no": "D1"})
    ver = r.json()["version"]
    assert len(queued) == 1

    # 주소를 바꾸면 PENDING으로 바뀌고 다시 큐에 들어간다
    r = tc.patch(f"/v1/trips/{tid}", headers=hdr, json={"version": ver, "destination": "새도착지"})
    assert r.json()["route_check"]["status"] == "PENDING"
    assert len(queued) == 2

    # 60초 넘게 PENDING이면 getTrip이 다시 큐에 넣는다
    with transaction() as c:
        c.execute("UPDATE route_estimate SET updated_at = now() - interval '90 seconds' WHERE trip_id=%s", (tid,))
    r = tc.get(f"/v1/trips/{tid}", headers=hdr)
    assert r.status_code == 200
    assert len(queued) == 3


def test_route_check_ignores_stale_result_and_cancel_clears(monkeypatch):
    emp, veh = _seed_entities()
    tc = TestClient(app)
    hdr = _session(tc, emp)
    tid, ver = _start_and_finish_trip(tc, hdr, veh)
    monkeypatch.setattr(route_check, "submit", lambda _tid: None)

    def race_handler(req: httpx.Request) -> httpx.Response:
        # 카카오 호출 도중에 사용자가 목적지를 바꾼 상황을 흉내 낸다.
        if "/v1/directions" in str(req.url):
            with transaction() as c:
                c.execute(
                    "UPDATE route_estimate SET route_key=%s, status='PENDING' WHERE trip_id=%s",
                    (json.dumps(["출발지A", "바뀐도착지"], ensure_ascii=False), tid),
                )
            return httpx.Response(200, json={"routes": [{"result_code": 0, "summary": {"distance": 30000}}]})
        return httpx.Response(200, json={"documents": [{"address_name": "주소", "x": "127.0", "y": "37.5"}]})

    kakao.set_client(kakao.KakaoClient("fake-key", transport=httpx.MockTransport(race_handler)))
    r = tc.patch(
        f"/v1/trips/{tid}",
        headers=hdr,
        json={"version": ver, "origin": "출발지A", "destination": "도착지B"},
    )
    ver = r.json()["version"]
    route_check.run(tid)

    # route_key가 달라졌으므로 이전 OK 결과가 덮어쓰지 않아야 한다
    with transaction() as c:
        est = c.execute("SELECT status, route_km FROM route_estimate WHERE trip_id=%s", (tid,)).fetchone()
    assert est["status"] == "PENDING" and est["route_km"] is None

    # 취소 시 route_estimate가 정리되고 route_check는 null
    r = tc.delete(f"/v1/trips/{tid}", headers=hdr, params={"version": ver})
    assert r.status_code == 204
    r = tc.get(f"/v1/trips/{tid}", headers=hdr)
    assert r.status_code == 200 and r.json()["route_check"] is None


def test_jobs_claim_lease_is_300_seconds():
    emp, veh = _seed_entities()
    tid = uuid4()
    pid = uuid4()
    img = photo()
    sha = hashlib.sha256(img).hexdigest()
    with transaction() as c:
        c.execute(
            "INSERT INTO trip(id, vehicle_id, employee_id, department, started_at) VALUES(%s,%s,%s,'개발팀',now())",
            (tid, veh, emp),
        )
        c.execute(
            """INSERT INTO odometer_photo(id, trip_id, phase, object_key, content_type, size_bytes, sha256, uploaded_at)
               VALUES(%s,%s,'DEPARTURE',%s,'image/jpeg',%s,%s,now())""",
            (pid, tid, f"originals/{pid}.jpeg", len(img), sha),
        )
        jid = c.execute(
            "INSERT INTO analysis_job(photo_id, kind) VALUES(%s, 'INITIAL') RETURNING id", (pid,)
        ).fetchone()["id"]
    claimed = jobs.claim(jid)
    assert claimed is not None
    with transaction() as c:
        sec = c.execute(
            "SELECT EXTRACT(EPOCH FROM (lease_until - now())) AS sec FROM analysis_job WHERE id=%s", (jid,)
        ).fetchone()["sec"]
    assert 280 <= sec <= 305
