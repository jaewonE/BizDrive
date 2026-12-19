from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from app.api.deps import issue_token
from app.db import transaction
from app.main import app


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _seed_base():
    with transaction() as conn:
        admin_id = conn.execute(
            "INSERT INTO employee (employee_no, name, department) VALUES (%s, %s, %s) RETURNING id",
            (f"A-{uuid4().hex[:6]}", "관리자A", "총무팀"),
        ).fetchone()["id"]
        emp_id = conn.execute(
            "INSERT INTO employee (employee_no, name, department) VALUES (%s, %s, %s) RETURNING id",
            (f"E-{uuid4().hex[:6]}", "직원B", "영업팀"),
        ).fetchone()["id"]
        corp_id = conn.execute(
            "INSERT INTO vehicle (kind, plate_no, model) VALUES ('CORPORATE', %s, '카니발') RETURNING id",
            (f"11가{uuid4().int % 9000 + 1000}",),
        ).fetchone()["id"]
        personal_id = conn.execute(
            "INSERT INTO vehicle (kind, plate_no, model, owner_id) "
            "VALUES ('PERSONAL', %s, '아반떼', %s) RETURNING id",
            (f"22나{uuid4().int % 9000 + 1000}", emp_id),
        ).fetchone()["id"]
    admin_token, _ = issue_token(admin_id, "ADMIN")
    emp_token, _ = issue_token(emp_id, "EMPLOYEE")
    return admin_id, emp_id, corp_id, personal_id, admin_token, emp_token


def _insert_trip(
    conn,
    *,
    vehicle_id,
    employee_id,
    started_at,
    ended_at,
    dep_odo,
    arr_odo,
    status="COMPLETED",
    review_status="CONFIRMED",
):
    trip_id = uuid4()
    conn.execute(
        """
        INSERT INTO trip (
            id, vehicle_id, employee_id, department, status,
            started_at, ended_at,
            departure_odo_km, departure_odo_source,
            arrival_odo_km, arrival_odo_source,
            review_status
        ) VALUES (%s, %s, %s, '영업팀', %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            trip_id,
            vehicle_id,
            employee_id,
            status,
            started_at,
            ended_at,
            dep_odo,
            "ADMIN" if dep_odo is not None else None,
            arr_odo,
            "ADMIN" if arr_odo is not None else None,
            review_status,
        ),
    )
    return trip_id


def test_employee_forbidden_on_all_a3_endpoints():
    _, _, corp_id, _, _, emp_token = _seed_base()
    client = TestClient(app)
    headers = _auth(emp_token)
    checks = [
        ("GET", "/v1/admin/maintenance", None),
        ("PUT", f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL", {"interval_km": 10000}),
        ("GET", f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL/records", None),
        ("POST", f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL/records", {"replaced_on": "2026-12-19", "odometer_km": 1000}),
        ("GET", "/v1/admin/stats?from=2026-12-01&to=2026-12-31", None),
        ("GET", "/v1/admin/analysis-metrics?from=2026-12-01&to=2026-12-31", None),
        ("GET", "/v1/admin/logs", None),
        ("GET", "/v1/admin/settings", None),
        (
            "PUT",
            "/v1/admin/settings",
            {
                "max_distance_km_per_day": 1000,
                "fuel_unit_price": 190,
                "maintenance_due_soon_ratio": 0.9,
                "daily_vlm_call_limit": 300,
            },
        ),
    ]
    for method, url, payload in checks:
        resp = client.request(method, url, json=payload, headers=headers)
        assert resp.status_code == 403, f"{method} {url} returned {resp.status_code}"
        assert resp.json()["code"] == "FORBIDDEN"


def test_maintenance_lifecycle_and_thresholds():
    _, emp_id, corp_id, _, admin_token, _ = _seed_base()
    client = TestClient(app)
    headers = _auth(admin_token)

    # No ODO history -> omitting odometer_km gives 422 ODOMETER_REQUIRED
    r = client.post(
        f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL/records",
        json={"replaced_on": "2026-12-10"},
        headers=headers,
    )
    assert r.status_code == 422
    assert r.json()["code"] == "ODOMETER_REQUIRED"

    # Record without interval -> NOT_SET, still saved
    r = client.post(
        f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL/records",
        json={"replaced_on": "2026-12-10", "odometer_km": 10000, "note": "최초 교체"},
        headers=headers,
    )
    assert r.status_code == 201
    assert r.json()["state"] == "NOT_SET"
    assert r.json()["last_odometer_km"] == 10000

    # Add trip bringing current ODO to 19000 on 2026-12-19
    with transaction() as conn:
        _insert_trip(
            conn,
            vehicle_id=corp_id,
            employee_id=emp_id,
            started_at=datetime(2026, 12, 19, 0, 0, tzinfo=UTC),
            ended_at=datetime(2026, 12, 19, 2, 0, tzinfo=UTC),
            dep_odo=10000,
            arr_odo=19000,
        )

    # Set interval to 10000 -> elapsed 9000 = 90% -> DUE_SOON
    r = client.put(
        f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL",
        json={"interval_km": 10000},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["elapsed_km"] == 9000
    assert r.json()["state"] == "DUE_SOON"

    # Register replacement with odometer_km omitted -> picks 19000 from 2026-12-19
    # elapsed resets to 0, vehicle current_odo_km stays 19000
    r = client.post(
        f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL/records",
        json={"replaced_on": "2026-12-19"},
        headers=headers,
    )
    assert r.status_code == 201
    body = r.json()
    assert body["last_odometer_km"] == 19000
    assert body["current_odo_km"] == 19000
    assert body["elapsed_km"] == 0
    assert body["state"] == "OK"

    # Check records list
    recs = client.get(f"/v1/admin/maintenance/{corp_id}/ENGINE_OIL/records", headers=headers)
    assert recs.status_code == 200
    assert len(recs.json()) == 2
    assert recs.json()[0]["odometer_km"] == 19000

    # Set interval to 5000 on TIRE with replacement at 14000 -> elapsed 5000 -> OVERDUE
    client.post(
        f"/v1/admin/maintenance/{corp_id}/TIRE/records",
        json={"replaced_on": "2026-12-15", "odometer_km": 14000},
        headers=headers,
    )
    r = client.put(
        f"/v1/admin/maintenance/{corp_id}/TIRE",
        json={"interval_km": 5000},
        headers=headers,
    )
    assert r.status_code == 200
    assert r.json()["state"] == "OVERDUE"

    # listMaintenance puts OVERDUE before OK
    items = client.get("/v1/admin/maintenance", headers=headers).json()
    states = [item["state"] for item in items if item["vehicle"]["id"] == str(corp_id)]
    assert states == ["OVERDUE", "OK"]

    # Audit logs recorded
    logs = client.get("/v1/admin/logs?entity=maintenance_record", headers=headers).json()
    assert len(logs) >= 3
    assert logs[0]["actor_name"] == "관리자A"


def test_stats_no_double_count_refuels_and_kst_boundary():
    _, emp_id, corp_id, personal_id, admin_token, _ = _seed_base()
    client = TestClient(app)
    headers = _auth(admin_token)

    with transaction() as conn:
        # Confirmed corporate trip on 2026-12-19 KST (15:00Z of 12/18 is 00:00 KST 12/19)
        t1 = _insert_trip(
            conn,
            vehicle_id=corp_id,
            employee_id=emp_id,
            started_at=datetime(2026, 12, 18, 15, 0, tzinfo=UTC),
            ended_at=datetime(2026, 12, 18, 17, 0, tzinfo=UTC),
            dep_odo=20000,
            arr_odo=20150,
            review_status="CONFIRMED",
        )
        # Two active refuels + one soft-deleted refuel on t1
        conn.execute(
            "INSERT INTO refuel (id, trip_id, liters, amount, card_type) VALUES (%s, %s, 20.5, 35000, 'CORPORATE')",
            (uuid4(), t1),
        )
        conn.execute(
            "INSERT INTO refuel (id, trip_id, liters, amount, card_type) VALUES (%s, %s, 10.0, 17000, 'PERSONAL')",
            (uuid4(), t1),
        )
        conn.execute(
            "INSERT INTO refuel (id, trip_id, liters, amount, card_type, deleted_at) "
            "VALUES (%s, %s, 99.0, 99999, 'CORPORATE', now())",
            (uuid4(), t1),
        )
        # Unconfirmed corporate trip on 2026-12-19 KST (23:59:59+09:00 = 14:59:59Z)
        _insert_trip(
            conn,
            vehicle_id=corp_id,
            employee_id=emp_id,
            started_at=datetime(2026, 12, 19, 14, 59, 59, tzinfo=UTC),
            ended_at=datetime(2026, 12, 19, 15, 30, 0, tzinfo=UTC),
            dep_odo=20150,
            arr_odo=20200,
            review_status="UNCONFIRMED",
        )
        # Confirmed corporate trip on 2026-12-20 00:00:00+09:00 (15:00:00Z) -> outside range
        _insert_trip(
            conn,
            vehicle_id=corp_id,
            employee_id=emp_id,
            started_at=datetime(2026, 12, 19, 15, 0, 0, tzinfo=UTC),
            ended_at=datetime(2026, 12, 19, 16, 0, 0, tzinfo=UTC),
            dep_odo=20200,
            arr_odo=20300,
            review_status="CONFIRMED",
        )
        # Personal vehicle trip -> excluded completely
        _insert_trip(
            conn,
            vehicle_id=personal_id,
            employee_id=emp_id,
            started_at=datetime(2026, 12, 19, 1, 0, tzinfo=UTC),
            ended_at=datetime(2026, 12, 19, 2, 0, tzinfo=UTC),
            dep_odo=5000,
            arr_odo=5100,
            review_status="CONFIRMED",
        )

    r = client.get(
        f"/v1/admin/stats?from=2026-12-19&to=2026-12-19&vehicle_id={corp_id}",
        headers=headers,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["excluded_unconfirmed"] == 1
    assert len(data["vehicles"]) == 1
    v = data["vehicles"][0]
    assert v["distance_km"] == 150
    assert v["trip_count"] == 1
    assert v["refuel_liters"] == 30.5
    assert v["refuel_amount"] == 52000
    assert v["corporate_card_amount"] == 35000
    assert v["personal_card_amount"] == 17000
    assert len(v["users"]) == 1
    assert v["users"][0]["distance_km"] == 150


def test_analysis_metrics_and_settings_and_logs():
    _, emp_id, corp_id, _, admin_token, _ = _seed_base()
    client = TestClient(app)
    headers = _auth(admin_token)

    with transaction() as conn:
        conn.execute("DELETE FROM analysis_attempt")
        conn.execute(
            """
            UPDATE app_setting SET value = CASE key
                WHEN 'max_distance_km_per_day' THEN '1000'::jsonb
                WHEN 'fuel_unit_price' THEN '190'::jsonb
                WHEN 'maintenance_due_soon_ratio' THEN '0.9'::jsonb
                WHEN 'daily_vlm_call_limit' THEN '300'::jsonb
            END
            """
        )
        t = _insert_trip(
            conn,
            vehicle_id=corp_id,
            employee_id=emp_id,
            started_at=datetime(2026, 12, 19, 1, 0, tzinfo=UTC),
            ended_at=datetime(2026, 12, 19, 2, 0, tzinfo=UTC),
            dep_odo=1000,
            arr_odo=1050,
        )
        p_id = uuid4()
        conn.execute(
            """
            INSERT INTO odometer_photo (id, trip_id, phase, object_key, content_type, size_bytes, sha256)
            VALUES (%s, %s, 'DEPARTURE', %s, 'image/jpeg', 100, %s)
            """,
            (p_id, t, f"originals/{p_id}.jpg", "a" * 64),
        )
        j_id = conn.execute(
            "INSERT INTO analysis_job (photo_id, kind, status) VALUES (%s, 'INITIAL', 'DONE') RETURNING id",
            (p_id,),
        ).fetchone()["id"]
        ts = datetime(2026, 12, 19, 1, 5, tzinfo=UTC)
        conn.execute(
            """
            INSERT INTO analysis_attempt (job_id, photo_id, engine, model, outcome, latency_ms, cost_usd, created_at)
            VALUES
              (%s, %s, 'CPU_OCR', 'rapidocr', 'ACCEPTED', 800, 0, %s),
              (%s, %s, 'CPU_OCR', 'rapidocr', 'ESCALATED', 1200, 0, %s),
              (%s, %s, 'VLM', 'gpt-6.1-terra', 'ACCEPTED', 2500, 0.003, %s)
            """,
            (j_id, p_id, ts, j_id, p_id, ts, j_id, p_id, ts),
        )

    m = client.get("/v1/admin/analysis-metrics?from=2026-12-19&to=2026-12-19", headers=headers)
    assert m.status_code == 200
    rows = {(row["engine"], row["model"]): row for row in m.json()}
    ocr = rows[("CPU_OCR", "rapidocr")]
    assert ocr["accepted"] == 1 and ocr["escalated"] == 1 and ocr["max_ms"] == 1200
    assert ocr["p50_ms"] == 1000
    vlm = rows[("VLM", "gpt-6.1-terra")]
    assert vlm["accepted"] == 1 and abs(vlm["cost_usd"] - 0.003) < 1e-6

    # Settings get/put + audit log
    s0 = client.get("/v1/admin/settings", headers=headers).json()
    assert s0["maintenance_due_soon_ratio"] == 0.9
    updated = {**s0, "maintenance_due_soon_ratio": 0.85, "daily_vlm_call_limit": 200}
    s1 = client.put("/v1/admin/settings", json=updated, headers=headers)
    assert s1.status_code == 200
    assert s1.json() == updated

    logs = client.get("/v1/admin/logs?entity=app_setting&limit=5", headers=headers).json()
    assert len(logs) >= 1
    assert logs[0]["action"] == "settings.update"
    assert logs[0]["after"] == {"maintenance_due_soon_ratio": 0.85, "daily_vlm_call_limit": 200}
