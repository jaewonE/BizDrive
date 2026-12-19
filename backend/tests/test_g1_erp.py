import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import sync
from app.adapters.rest.external import (
    RestMasterData,
    parse_org_chart,
    parse_projects,
    parse_vehicles,
)
from app.api.deps import issue_token
from app.config import Settings, get_settings
from app.db import transaction
from app.main import app
from app.ports import ExternalEmployee, ExternalExpenseCategory, ExternalProject


def test_parse_org_chart_dedupes_same_dept_names():
    tree = [
        {
            "DeptSeq": 100,
            "UppDeptSeq": 0,
            "DeptName": "가상본부",
            "employees": [{"EmpName": "홍길동"}, {"EmpName": "홍길동"}, {"EmpName": "홍길동"}],
            "children": [
                {
                    "DeptSeq": 101,
                    "UppDeptSeq": 100,
                    "DeptName": "가상팀",
                    "employees": [{"EmpName": "홍길동"}],
                    "children": [],
                }
            ],
        }
    ]
    rows = parse_org_chart(tree)
    assert [(r.employee_no, r.name, r.department) for r in rows] == [
        ("100:홍길동", "홍길동", "가상본부"),
        ("100:홍길동#2", "홍길동", "가상본부"),
        ("100:홍길동#3", "홍길동", "가상본부"),
        ("101:홍길동", "홍길동", "가상팀"),
    ]


def test_parse_vehicles_filters_active_and_sorts_by_no():
    rows = parse_vehicles(
        [
            {"no": 5, "plate_number": "99가0005", "manufacturer": "현대", "model": "쏘나타", "status": "운행 중"},
            {"no": 2, "plate_number": "99가0002", "manufacturer": "기아", "model": "K5", "status": "반납"},
            {"no": 1, "plate_number": "99가0001", "manufacturer": "기아", "model": "카니발", "status": "운행 중"},
        ]
    )
    assert [(v.plate_no, v.model) for v in rows] == [
        ("99가0001", "기아 카니발"),
        ("99가0005", "현대 쏘나타"),
    ]


def test_parse_projects_marks_completed():
    rows = parse_projects(
        {
            "items": [
                {"PJTNo": "A-1", "PJTName": "진행 프로젝트", "ISComplete": "0"},
                {"PJTNo": "A-2", "PJTName": "완료 프로젝트", "ISComplete": "1"},
            ]
        }
    )
    assert [(p.code, p.active) for p in rows] == [("A-1", True), ("A-2", False)]


def test_empty_or_broken_org_chart_does_not_deactivate_employees():
    source = RestMasterData(get_settings())
    sync.sync_employees(source)
    with transaction() as conn:
        before = conn.execute("SELECT count(*) n FROM employee WHERE active").fetchone()["n"]
    assert before >= 10

    class EmptySource:
        def employees(self) -> list[ExternalEmployee]:
            return []

    class BrokenSource:
        def employees(self) -> list[ExternalEmployee]:
            return parse_org_chart({"unexpected": True})

    with pytest.raises(ValueError):
        sync.sync_employees(EmptySource())  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        sync.sync_employees(BrokenSource())  # type: ignore[arg-type]

    with transaction() as conn:
        after = conn.execute("SELECT count(*) n FROM employee WHERE active").fetchone()["n"]
    assert after == before


def _auth_header(role: str = "EMPLOYEE") -> tuple[str, dict[str, str]]:
    sync.sync_employees(RestMasterData(get_settings()))
    with transaction() as conn:
        emp = conn.execute("SELECT id FROM employee WHERE active ORDER BY id LIMIT 1").fetchone()["id"]
    token, _ = issue_token(emp, role)
    return str(emp), {"Authorization": f"Bearer {token}"}


def test_projects_search_order_recent_and_fallback(monkeypatch: pytest.MonkeyPatch):
    _, headers = _auth_header("ADMIN")
    client = TestClient(app)

    # ERP 순서 유지 + 완료(ISComplete="1")는 뒤로 이동
    erp_order = [
        ExternalProject("G1-DONE", "테스트 완료 프로젝트", active=False),
        ExternalProject("G1-B", "테스트 두번째 프로젝트", active=True),
        ExternalProject("G1-A", "테스트 첫번째 프로젝트", active=True),
    ]
    monkeypatch.setattr(RestMasterData, "search_projects", lambda self, q: erp_order)

    r = client.get("/v1/projects", params={"q": "테스트"}, headers=headers)
    assert r.status_code == 200
    items = r.json()
    assert [(p["code"], p["completed"]) for p in items] == [
        ("G1-B", False),
        ("G1-A", False),
        ("G1-DONE", True),
    ]
    done_project_id = items[2]["id"]

    # 개인차량 운행을 만들고 완료된 프로젝트를 선택할 수 있는지 + 최근 프로젝트 조회 확인
    v_resp = client.post(
        "/v1/vehicles",
        json={"kind": "PERSONAL", "plate_no": f"98가{str(uuid4().int)[-4:]}", "model": "가상차"},
        headers=headers,
    )
    assert v_resp.status_code == 201
    vid = v_resp.json()["id"]
    trip_id = str(uuid4())
    photo_id = str(uuid4())
    sha = hashlib.sha256(b"g1-photo").hexdigest()
    start_resp = client.post(
        "/v1/trips",
        json={
            "id": trip_id,
            "vehicle_id": vid,
            "started_at": "2026-12-19T09:00:00+09:00",
            "photo": {"id": photo_id, "content_type": "image/jpeg", "size": 8, "sha256": sha},
        },
        headers=headers,
    )
    assert start_resp.status_code == 201

    patch_resp = client.patch(
        f"/v1/trips/{trip_id}",
        json={"version": 1, "project_id": done_project_id},
        headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["project"]["code"] == "G1-DONE"
    assert patch_resp.json()["project"]["completed"] is True

    # q가 없거나 1자이면 ERP를 부르지 않고 최근 운행 프로젝트를 반환한다
    def fail_erp(self, q):
        raise AssertionError("ERP should not be called for short/empty q")

    monkeypatch.setattr(RestMasterData, "search_projects", fail_erp)
    recent_resp = client.get("/v1/projects", headers=headers)
    assert recent_resp.status_code == 200
    assert any(p["code"] == "G1-DONE" for p in recent_resp.json())
    short_resp = client.get("/v1/projects", params={"q": "가"}, headers=headers)
    assert short_resp.status_code == 200

    # ERP 실패 시 저장된 프로젝트에서 검색 fallback
    def boom_erp(self, q):
        raise httpx.ConnectError("ERP down")

    monkeypatch.setattr(RestMasterData, "search_projects", boom_erp)
    fb_resp = client.get("/v1/projects", params={"q": "G1-"}, headers=headers)
    assert fb_resp.status_code == 200
    codes = [p["code"] for p in fb_resp.json()]
    assert "G1-A" in codes and "G1-B" in codes and "G1-DONE" in codes


def test_expense_categories_cache_stale_and_503(monkeypatch: pytest.MonkeyPatch):
    _, headers = _auth_header("EMPLOYEE")
    client = TestClient(app)
    sync.clear_expense_categories_cache()

    # 캐시 없고 ERP 실패 -> 503
    monkeypatch.setattr(
        RestMasterData,
        "expense_categories",
        lambda self: (_ for _ in ()).throw(httpx.ConnectError("down")),
    )
    r503 = client.get("/v1/expense-categories", headers=headers)
    assert r503.status_code == 503
    assert r503.json()["code"] == "ERP_UNAVAILABLE"

    # 정상 조회 후 캐시 적중 확인
    calls = {"n": 0}
    sample = [ExternalExpenseCategory("(판)여비교통비", ["국내숙박비", "유류비"])]

    def fetch_ok(self):
        calls["n"] += 1
        return sample

    monkeypatch.setattr(RestMasterData, "expense_categories", fetch_ok)
    r1 = client.get("/v1/expense-categories", headers=headers)
    r2 = client.get("/v1/expense-categories", headers=headers)
    assert r1.status_code == 200 and r2.status_code == 200
    assert calls["n"] == 1
    assert r1.json() == [{"account": "(판)여비교통비", "sub_accounts": ["국내숙박비", "유류비"]}]

    # 캐시 만료 후 ERP 실패 -> 마지막 캐시값 반환
    sync._cat_fetched_at = 0.0
    monkeypatch.setattr(
        RestMasterData,
        "expense_categories",
        lambda self: (_ for _ in ()).throw(httpx.ConnectError("down again")),
    )
    r_stale = client.get("/v1/expense-categories", headers=headers)
    assert r_stale.status_code == 200
    assert r_stale.json() == r1.json()
    sync.clear_expense_categories_cache()


def test_expense_account_validation_title_mapping_and_audit():
    _, headers = _auth_header("ADMIN")
    client = TestClient(app)
    sync.clear_expense_categories_cache()

    v_resp = client.post(
        "/v1/vehicles",
        json={"kind": "PERSONAL", "plate_no": f"97가{str(uuid4().int)[-4:]}", "model": "가상세단"},
        headers=headers,
    )
    assert v_resp.status_code == 201
    vid = v_resp.json()["id"]
    trip_id = str(uuid4())
    start_resp = client.post(
        "/v1/trips",
        json={
            "id": trip_id,
            "vehicle_id": vid,
            "started_at": "2026-12-19T10:00:00+09:00",
            "photo": {
                "id": str(uuid4()),
                "content_type": "image/jpeg",
                "size": 9,
                "sha256": hashlib.sha256(b"g1-exp-ph").hexdigest(),
            },
        },
        headers=headers,
    )
    assert start_resp.status_code == 201

    # 잘못된 account -> 422
    bad_acc = client.patch(
        f"/v1/trips/{trip_id}/expense",
        json={"version": 1, "account": "(판)없는계정"},
        headers=headers,
    )
    assert bad_acc.status_code == 422

    # 잘못된 sub_account -> 422
    bad_sub = client.patch(
        f"/v1/trips/{trip_id}/expense",
        json={"version": 1, "account": "(판)여비교통비", "sub_account": "식대"},
        headers=headers,
    )
    assert bad_sub.status_code == 422

    # 정상 설정: (판)복리후생비 + 식대 -> account_title='복리후생비'
    ok1 = client.patch(
        f"/v1/trips/{trip_id}/expense",
        json={"version": 1, "account": "(판)복리후생비", "sub_account": "식대"},
        headers=headers,
    )
    assert ok1.status_code == 200
    exp1 = ok1.json()["expense"]
    assert exp1["account"] == "(판)복리후생비"
    assert exp1["sub_account"] == "식대"
    assert exp1["account_title"] == "복리후생비"
    assert "erp_account" not in exp1 and "erp_sub_account" not in exp1

    # account 변경(sub_account 미전송) -> sub_account는 null, 양식 7종 밖이면 account_title='기타'
    ok2 = client.patch(
        f"/v1/trips/{trip_id}/expense",
        json={"version": 2, "account": "(판)차량유지비"},
        headers=headers,
    )
    assert ok2.status_code == 200
    exp2 = ok2.json()["expense"]
    assert exp2["account"] == "(판)차량유지비"
    assert exp2["sub_account"] is None
    assert exp2["account_title"] == "기타"

    # 변경 로그에도 account/sub_account/account_title 기록 확인
    logs = client.get(
        "/v1/admin/logs",
        params={"entity": "trip", "entity_id": trip_id},
        headers=headers,
    )
    assert logs.status_code == 200
    exp_logs = [entry for entry in logs.json() if entry["action"] == "expense.update"]
    assert len(exp_logs) >= 2
    assert exp_logs[0]["after"]["account"] == "(판)차량유지비"
    assert exp_logs[0]["after"]["sub_account"] is None
    assert exp_logs[0]["before"]["sub_account"] == "식대"


def test_infra_stack_json_sets_erp_env_and_ssm_only_on_api():
    stack_py = Path(__file__).resolve().parents[2] / "infra" / "stack.py"
    proc = subprocess.run(
        [
            sys.executable,
            str(stack_py),
            "db.example.local",
            "cluster-123",
            "123.dkr.ecr.ap-northeast-2.amazonaws.com/api:1",
            "123.dkr.ecr.ap-northeast-2.amazonaws.com/analyzer:1",
            "https://example.github.io",
        ],
        env={**os.environ, "ERP_API_URL": "https://erp.example.local"},
        check=True,
        capture_output=True,
        text=True,
    )
    tpl = json.loads(proc.stdout)
    api_vars = tpl["Resources"]["Api"]["Properties"]["Environment"]["Variables"]
    analyzer_vars = tpl["Resources"]["Analyzer"]["Properties"]["Environment"]["Variables"]
    assert api_vars["ERP_API_URL"] == "https://erp.example.local"
    assert "ERP_API_URL" not in analyzer_vars

    api_stmts = tpl["Resources"]["ApiRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    analyzer_stmts = tpl["Resources"]["AnalyzerRole"]["Properties"]["Policies"][0]["PolicyDocument"]["Statement"]
    api_ssm = next(s for s in api_stmts if s["Action"] == "ssm:GetParameter")["Resource"]
    analyzer_ssm = next(s for s in analyzer_stmts if s["Action"] == "ssm:GetParameter")["Resource"]
    assert any("bizdrive-erp" in r["Fn::Sub"] for r in api_ssm)
    assert any("bizdrive-jwt" in r["Fn::Sub"] for r in api_ssm)
    assert "bizdrive-erp" not in json.dumps(analyzer_ssm)
    assert "bizdrive-openai" in json.dumps(analyzer_ssm)


def test_conftest_overrides_erp_env():
    s = get_settings()
    assert s.erp_api_url == ""
    assert s.erp_api_key == ""
    assert Settings().erp_api_url == ""
