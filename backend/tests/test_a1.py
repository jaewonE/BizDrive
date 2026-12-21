import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.adapters import get_storage
from app.adapters.local.queue import dispatch_upload
from app.api.deps import issue_token
from app.config import get_settings
from app.contracts import Attempt, OdometerResult, ReceiptResult
from app.db import transaction
from app.main import app
from app.store import jobs
from app.worker import recover_pending, run, uploaded

START = "2026-12-19T00:01:00+09:00"
END = "2026-12-19T00:02:00+09:00"


def photo(data=b"start"):
    return {
        "id": str(uuid4()),
        "content_type": "image/jpeg",
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def result(km):
    return OdometerResult(
        "RECOGNIZED" if km else "NEEDS_CHECK",
        km,
        "CPU_OCR",
        None if km else "UNREADABLE",
        None,
        [Attempt("CPU_OCR", "mock", "ACCEPTED" if km else "REJECTED", 1, value_km=km, raw={"test": True})],
    )


@pytest.fixture
def env(monkeypatch, tmp_path):
    if not get_settings().database_url.endswith(("/bizdrive_a1", "/bizdrive_h2")):
        pytest.skip("bizdrive_a1 또는 bizdrive_h2 로컬 시험 전용")
    with transaction() as c:
        assert c.info.dbname in ("bizdrive_a1", "bizdrive_h2")
        c.execute("TRUNCATE employee,vehicle,daily_usage,audit_log,corporate_card CASCADE")
        c.execute("UPDATE app_setting SET value='300' WHERE key='daily_vlm_call_limit'")
        a, b = [
            r["id"]
            for r in c.execute(
                "INSERT INTO employee(name,department) VALUES('직원1','팀'),('직원2','팀') RETURNING id"
            )
        ]
        v, w, p = [
            str(r["id"])
            for r in c.execute(
                """INSERT INTO vehicle(kind,plate_no,model,owner_id) VALUES
        ('CORPORATE','A','차',NULL),('CORPORATE','B','차',NULL),('PERSONAL','C','차',%s) RETURNING id""",
                (a,),
            )
        ]
    monkeypatch.setattr(get_storage(), "_root", tmp_path)
    reads = {b"start": 30357, b"end": 30500}
    monkeypatch.setitem(
        sys.modules,
        "app.analysis.odometer",
        SimpleNamespace(analyze_odometer=lambda image, ctx: result(reads.get(image))),
    )
    monkeypatch.setitem(
        sys.modules,
        "app.analysis.receipt",
        SimpleNamespace(
            analyze_receipt=lambda image, ctx: ReceiptResult(
                "RECOGNIZED", 12.5, 20000, "1234", None, [Attempt("CPU_OCR", "mock", "ACCEPTED", 1)]
            )
        ),
    )
    events = []
    monkeypatch.setattr("app.api.local_storage.dispatch_upload", lambda key, size: events.append((uploaded, key, size)))
    monkeypatch.setattr("app.adapters.local.queue.dispatch", lambda jid: events.append((run, jid)))
    client = TestClient(app)

    def call(method, path, code=200, role="EMPLOYEE", **kw):
        token = issue_token(
            b if role in ("OTHER", "ADMIN") else a, "ADMIN" if role == "ADMIN" else "EMPLOYEE"
        )[0]
        r = client.request(
            method, "/v1" + path, headers={"Authorization": f"Bearer {token}"}, json=kw or None
        )
        assert r.status_code == code, (r.status_code, r.text)
        if r.content:
            return r.json() if "json" in r.headers["content-type"] else r

    def put(resp, data=b"start", run=True):
        u = resp["upload"]
        assert client.put(u["url"], headers=u["headers"], content=data).status_code == 200
        event = events.pop()
        if run:
            execute(event)
        return event

    tid = str(uuid4())
    body = {"id": tid, "vehicle_id": v, "started_at": START, "photo": photo()}
    return SimpleNamespace(
        call=call,
        put=put,
        events=events,
        body=body,
        path="/trips/" + tid,
        v=v,
        w=w,
        p=p,
        reads=reads,
        a=str(a),
    )


def execute(event):
    fn, *args = event
    fn(*args)


def test_flow(env):
    f, u, path = env.call, env.put, env.path
    s = f("POST", "/trips", 201, **env.body)
    assert s["trip"]["pending_upload_phases"] == ["DEPARTURE"]
    event = u(s)
    execute(event)
    t = f("GET", path)
    assert t["departure_odo_km"] == 30357 and "origin" in t["missing_fields"] and t["version"] == 1
    assert f("POST", "/trips", **env.body)["upload"] is None
    f("GET", path, 403, "OTHER")
    assert f("GET", "/trips", role="OTHER")["total"] == 0
    f("PATCH", path, 422, version=1, arrival_odo_km=1)
    u(f("POST", path + "/arrival", version=1, ended_at=END, photo=photo(b"end")), b"end")
    f("PATCH", path, 422, version=2, ended_at=None)
    f("POST", path + "/review", 403, version=2, action="CONFIRM")
    t = f("POST", path + "/review", 200, "ADMIN", version=2, action="CONFIRM")
    assert t["distance_km"] == 143 and t["version"] == 3
    f("PATCH", path, 403, version=3, destination="현장")
    assert f("PATCH", path, 200, "ADMIN", version=3, destination="현장")["review_status"] == "UNCONFIRMED"
    pid = env.body["photo"]["id"]
    logs = f("GET", f"/photos/{pid}/attempts", role="ADMIN")
    assert len(logs) == 1 and "raw" not in logs[0]


def codes(t):
    return {i["code"] for i in t["issues"]}


def test_regression_pending_and_expense(env, monkeypatch):
    f, u, path = env.call, env.put, env.path
    env.body["vehicle_id"] = env.p
    s = f("POST", "/trips", 201, **env.body)
    a = f("POST", path + "/arrival", version=1, photo=photo(b"end"), ended_at=END)
    t = f("PATCH", path, version=2, departure_odo_km=25214, arrival_odo_km=25086, destination="목적지")
    assert t["distance_km"] is None and "ODO_REGRESSION" in codes(t)
    assert len(t["pending_upload_phases"]) == 2
    f("POST", path + "/review", 422, "ADMIN", version=3, action="CONFIRM")
    u(s)
    u(a, b"end")
    f("POST", path + "/review", 422, "ADMIN", version=3, action="CONFIRM")
    t = f("PATCH", path, version=3, departure_odo_km=25086, arrival_odo_km=25214)
    assert t["distance_km"] == 128 and "ODO_REGRESSION" not in codes(t)
    f("PATCH", path + "/expense", version=4, fuel_cost=24320, toll=5000)
    f("POST", path + "/review", 200, "ADMIN", version=5, action="CONFIRM")
    assert f("PATCH", path + "/expense", 409, version=5, fuel_cost=1)["code"] == "VERSION_CONFLICT"
    assert f("GET", path)["expense"]["fuel_cost"] == 24320
    rows = []
    monkeypatch.setattr(get_storage(), "get", lambda k: b"template")
    monkeypatch.setitem(
        sys.modules,
        "app.excel.personal",
        SimpleNamespace(personal_expense=lambda template, e, m, r: rows.extend(r) or template),
    )
    url = "/exports/personal-expense?month=2026-12&confirmed_only=true"
    f("GET", url + "&employee_id=" + env.a, 403, "OTHER")
    assert f("GET", url).content == b"template"
    assert rows[0].fuel_cost + rows[0].toll == 29320 and rows[0].day.day == 19


def claim_photo(pid):
    with transaction() as c:
        key = c.execute("SELECT object_key FROM odometer_photo WHERE id=%s", (pid,)).fetchone()["object_key"]
        jid = jobs.uploaded(c, key)
    return jobs.claim(jid)


@pytest.mark.parametrize("replace", [True, False])
def test_late(env, replace):
    f, u, path = env.call, env.put, env.path
    u(f("POST", "/trips", 201, **env.body), run=False)
    j = claim_photo(env.body["photo"]["id"])
    if replace:
        url = path + "/photos/DEPARTURE"
        body = {"version": 1, "photo": photo(b"end")}
        first = f("PUT", url, **body)
        retry = f("PUT", url, **body)
        assert retry["upload"]["expires_at"] > first["upload"]["expires_at"] and retry["trip"]["version"] == 2
        f("PUT", url, 409, version=1, photo=env.body["photo"])
        u(retry, b"end")
    else:
        f("PATCH", path, version=1, departure_odo_km=123)
    assert jobs.complete_job(j["id"], j["run_token"], result(30357))
    t = f("GET", path)
    assert t["version"] == 2 and t["photos"][0]["ai_value_km"] == 30357
    assert t["departure_odo_km"] == (30500 if replace else 123)


def test_offline(env):
    f, path = env.call, env.path
    f("POST", "/trips", 201, **env.body)
    f("PATCH", path, version=1, vehicle_id=env.w)
    payload = {"ended_at": END, "photo": photo(b"end")}
    assert f("POST", path + "/arrival", 409, version=1, **payload)["code"] == "VERSION_CONFLICT"
    f("PATCH", path, version=2, origin="출발")
    f("POST", path + "/arrival", version=3, **payload)
    f("PATCH", path, version=4, destination="새 목적지")
    r = f("POST", path + "/arrival", version=3, **payload)
    assert r["trip"]["version"] == 5 and r["upload"]
    f("PATCH", path, 409, version=4, destination="이전 목적지")
    f("POST", path + "/arrival", 403, "OTHER", version=3, **payload)
    assert f("GET", path)["destination"] == "새 목적지"
    f("DELETE", path + "?version=5", 204)


def test_suggestion(env):
    f, u, path = env.call, env.put, env.path
    env.reads.clear()
    s = f("POST", "/trips", 201, **env.body)
    url = "/photos/" + env.body["photo"]["id"]
    f("POST", url + "/analyze", 409, "ADMIN")
    u(s)
    assert "READING_FAILED" in codes(f("GET", path))
    env.reads[b"start"] = 25000
    f("POST", url + "/analyze", 202, "ADMIN")
    f("POST", url + "/analyze", 409, "ADMIN")
    execute(env.events.pop())
    t = f("GET", path)
    assert t["photos"][0]["ai_value_km"] is None and t["photos"][0]["suggested_km"] == 25000
    assert t["departure_odo_km"] is None and t["version"] == 1
    assert "READING_FAILED" not in codes(f("PATCH", path, 200, "ADMIN", version=1, departure_odo_km=25000))


def test_refuel(env, monkeypatch):
    f, u, path = env.call, env.put, env.path
    with transaction() as c:
        c.execute("INSERT INTO corporate_card VALUES('1234','시험')")
    u(f("POST", "/trips", 201, **env.body))
    u(f("POST", path + "/arrival", version=1, photo=photo(b"end"), ended_at=END), b"end")
    p = photo(b"receipt")
    payload = {"version": 2, "id": p["id"], "receipt": p}
    s = f("POST", path + "/refuels", 201, **payload)
    u(s, b"receipt")
    retry = f("POST", path + "/refuels", **payload)
    r = retry["refuel"]
    assert not retry["upload"] and r["trip_version"] == 3
    assert r["suggested_card_type"] == "CORPORATE" and r["ai_amount"] == 20000 and r["ai_card_last4"] == "1234"
    assert r["amount"] == 20000 and r["card_type"] is None  # AI 값은 비어 있는 최종값만 채운다
    url = "/refuels/" + p["id"]
    assert f("PATCH", url, version=3, amount=20000, liters=12.5)["trip_version"] == 4
    f("POST", path + "/review", 200, "ADMIN", version=4, action="CONFIRM")
    rows = []
    monkeypatch.setattr(get_storage(), "get", lambda k: b"template")
    monkeypatch.setitem(
        sys.modules, "app.excel.corporate", SimpleNamespace(corporate_log=lambda t, v, r: rows.extend(r) or t)
    )
    export = "/exports/corporate-log?vehicle_id=" + env.v + "&from=2026-12-19&to=2026-12-19"
    f("GET", export, 403)
    f("GET", export, 200, "ADMIN")
    assert rows[-1].refuels[0].liters == 12.5
    assert f("DELETE", url + "?version=5", 200, "ADMIN")["refuels"] == []
    f("GET", export, 200, "ADMIN")
    assert not rows[-1].refuels
    f("POST", path + "/review", 200, "ADMIN", version=6, action="CONFIRM")
    stats = f("GET", "/admin/stats?from=2026-12-19&to=2026-12-19&vehicle_id=" + env.v, 200, "ADMIN")
    assert stats["vehicles"][0]["refuel_amount"] == 0
    with transaction() as c:
        assert c.execute("SELECT 1 FROM analysis_attempt WHERE refuel_id=%s", (p["id"],)).fetchone()


def test_maintenance(env):
    f = env.call
    base = "/admin/maintenance/"
    assert (
        f("POST", base + env.v + "/TIRE/records", 201, "ADMIN", odometer_km=1, replaced_on="2026-12-19")[
            "state"
        ]
        == "NOT_SET"
    )
    f("PUT", base + env.w + "/TIRE", 200, "ADMIN", interval_km=100)
    assert f("DELETE", "/vehicles/" + env.w, 200, "ADMIN")["result"] == "ARCHIVED"


def test_quota(env):
    with transaction() as c:
        c.execute("UPDATE app_setting SET value='7' WHERE key='daily_vlm_call_limit'")
    with ThreadPoolExecutor(20) as pool:
        assert sum(pool.map(lambda _: jobs.vlm_allowed(), range(20))) == 7
    assert not jobs.vlm_allowed()


def test_concurrent_and_recovery(env):
    f = env.call
    with ThreadPoolExecutor(8) as pool:

        def post(_):
            token = issue_token(env.a, "EMPLOYEE")[0]
            return TestClient(app).post(
                "/v1/trips", headers={"Authorization": f"Bearer {token}"}, json=env.body
            )

        responses = list(pool.map(post, range(8)))
        assert sorted(r.status_code for r in responses) == [200] * 7 + [201]
        event = env.put(responses[0].json(), run=False)
        with transaction() as c:
            _, key, size = event
            jid = jobs.uploaded(c, key, size)
        claims = list(filter(None, pool.map(jobs.claim, [jid] * 8)))
        assert len(claims) == 1
        with transaction() as c:
            c.execute("UPDATE analysis_job SET lease_until=now()-interval '1 second'")
        f("GET", "/trips")
        execute(env.events.pop())
        assert not jobs.complete_job(jid, claims[0]["run_token"], result(42))
        assert f("GET", env.path)["departure_odo_km"] == 30357


def test_head_and_pending(env):
    f, u, path = env.call, env.put, env.path
    s = f("POST", "/trips", 201, **env.body)
    a = f("POST", path + "/arrival", version=1, photo=photo(b"end"), ended_at=END)
    f("PATCH", path, version=2, departure_odo_km=100, arrival_odo_km=101)
    assert f("POST", path + "/review", 422, "ADMIN", version=3, action="CONFIRM")["details"]["reasons"]
    u(s, run=False)
    u(a, b"end", run=False)
    t = f("POST", path + "/review", 200, "ADMIN", version=3, action="CONFIRM")
    assert t["pending_upload_phases"] == [] and not t["issues"]
    for event in env.events:
        execute(event)
    t = f("GET", path)
    assert t["distance_km"] == 1 and t["review_status"] == "CONFIRMED" and t["version"] == 4
    assert codes(t) == {"AI_CORRECTED"}
    assert (
        f("POST", path + "/review", 200, "ADMIN", version=4, action="REOPEN")["review_status"]
        == "UNCONFIRMED"
    )


def test_related_warnings(env):
    f, path = env.call, env.path
    f("POST", "/trips", 201, **env.body)
    f("POST", path + "/arrival", version=1, photo=photo(b"end"), ended_at=END)
    second = f("POST", "/trips", 201, id=str(uuid4()), vehicle_id=env.v, started_at=END, photo=photo())[
        "trip"
    ]
    url = "/trips/" + second["id"]
    assert codes(second) == {"PHOTO_DUPLICATE"}
    f("PATCH", url, version=1, departure_odo_km=100)
    f("PATCH", path, version=2, departure_odo_km=99, arrival_odo_km=101)
    assert codes(f("GET", url)) == {"ODO_GAP", "PHOTO_DUPLICATE"}
    f("PATCH", path, version=3, arrival_odo_km=100)
    assert codes(f("GET", url)) == {"PHOTO_DUPLICATE"}
    f("POST", url + "/arrival", version=2, photo=photo(b"end"), ended_at=START)
    t = f("PATCH", url, version=3, departure_odo_km=99, arrival_odo_km=100)
    assert {"TRIP_DUPLICATE", "TIME_REVERSED"} <= codes(t)
    assert "DISTANCE_EXCEEDED" in codes(f("PATCH", url, version=4, arrival_odo_km=1200))
    assert "ZERO_DISTANCE" in codes(f("PATCH", url, version=5, arrival_odo_km=99))
    f("DELETE", url + "?version=6", 204)
    assert not codes(f("GET", path))


def test_restart_recovers_running_job(env):
    f = env.call
    env.put(f("POST", "/trips", 201, **env.body), run=False)
    j = claim_photo(env.body["photo"]["id"])
    recover_pending()
    execute(env.events.pop())
    assert not jobs.complete_job(j["id"], j["run_token"], result(20000))
    t = f("GET", env.path)
    assert t["departure_odo_km"] == 30357


def test_concurrent_edit(env):
    env.call("POST", "/trips", 201, **env.body)
    token = issue_token(env.a, "EMPLOYEE")[0]

    def update(km):
        return (
            TestClient(app)
            .patch(
                "/v1" + env.path,
                headers={"Authorization": f"Bearer {token}"},
                json={"version": 1, "departure_odo_km": km},
            )
            .status_code
        )

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(update, range(1, 9))) == [200] + [409] * 7
    assert env.call("GET", env.path)["version"] == 2


def test_local_thread(env, monkeypatch):
    import time

    monkeypatch.setattr("app.api.local_storage.dispatch_upload", dispatch_upload)
    s = env.call("POST", "/trips", 201, **env.body)
    u = s["upload"]
    assert TestClient(app).put(u["url"], headers=u["headers"], content=b"start").status_code == 200
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        t = env.call("GET", env.path)
        if t["departure_odo_km"] == 30357:
            return
        time.sleep(0.05)
    pytest.fail("로컬 판독 시간 초과")


def test_lost_event(env):
    f = env.call
    env.put(f("POST", "/trips", 201, **env.body), run=False)
    with transaction() as c:
        c.execute("UPDATE odometer_photo SET created_at=now()-interval '2 minutes'")
    assert not f("GET", env.path)["pending_upload_phases"]
    execute(env.events.pop())
    assert f("GET", env.path)["departure_odo_km"] == 30357


@pytest.mark.parametrize(("peer", "scheme"), [("127.0.0.1", "https"), ("192.0.2.1", "http")])
def test_proxy_upload_and_photo_urls(env, peer, scheme):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    client = TestClient(
        ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1"),
        base_url="http://example.test",
        client=(peer, 12345),
        headers={"X-Forwarded-Proto": "https", "Authorization": f"Bearer {issue_token(env.a, 'EMPLOYEE')[0]}"},
    )
    made = client.post("/v1/trips", json=env.body)
    assert made.status_code == 201
    upload = made.json()["upload"]
    assert upload["url"].startswith(f"{scheme}://example.test/_local/storage/")
    env.put(made.json())
    photo_url = client.get("/v1" + env.path).json()["photos"][0]["url"]
    assert photo_url.startswith(f"{scheme}://example.test/_local/storage/")
