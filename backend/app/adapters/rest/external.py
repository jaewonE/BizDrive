"""ERP REST API 클라이언트.

주소 설정이 비어 있으면 같은 HTTP 요청을 프로세스 안의 임시 서버로 보낸다. 배포 환경에서
Lambda가 자기 자신을 네트워크로 부르지 않게 하기 위해서다.
"""
import asyncio
from typing import Any

import httpx

from app.config import Settings
from app.ports import ExternalEmployee, ExternalExpenseCategory, ExternalProject, ExternalVehicle

TIMEOUT_S = 5.0


def parse_org_chart(nodes: Any) -> list[ExternalEmployee]:
    if not isinstance(nodes, list):
        raise TypeError("ERP 조직도 응답 형식이 올바르지 않습니다")
    counts: dict[tuple[int, str], int] = {}
    out: list[ExternalEmployee] = []

    def walk(items: Any) -> None:
        if not isinstance(items, list):
            raise TypeError("ERP 조직도 하위 부서 형식이 올바르지 않습니다")
        for node in items:
            if not isinstance(node, dict):
                raise TypeError("ERP 조직도 노드 형식이 올바르지 않습니다")
            dept_seq = int(node["DeptSeq"])
            dept_name = str(node["DeptName"]).strip()
            employees = node.get("employees") or []
            if not isinstance(employees, list):
                raise TypeError("ERP 조직도 직원 목록 형식이 올바르지 않습니다")
            for emp in employees:
                if not isinstance(emp, dict):
                    raise TypeError("ERP 조직도 직원 형식이 올바르지 않습니다")
                emp_name = str(emp["EmpName"]).strip()
                key = (dept_seq, emp_name)
                counts[key] = counts.get(key, 0) + 1
                suffix = f"#{counts[key]}" if counts[key] >= 2 else ""
                out.append(ExternalEmployee(f"{dept_seq}:{emp_name}{suffix}", emp_name, dept_name, True))
            children = node.get("children") or []
            if children:
                walk(children)

    walk(nodes)
    return out


def parse_projects(body: Any) -> list[ExternalProject]:
    if not isinstance(body, dict) or not isinstance(body.get("items"), list):
        raise TypeError("ERP 프로젝트 응답 형식이 올바르지 않습니다")
    out: list[ExternalProject] = []
    for row in body["items"]:
        if not isinstance(row, dict):
            raise TypeError("ERP 프로젝트 항목 형식이 올바르지 않습니다")
        out.append(
            ExternalProject(
                code=str(row["PJTNo"]),
                name=str(row["PJTName"]),
                active=str(row.get("ISComplete", "0")) != "1",
            )
        )
    return out


def parse_vehicles(rows: Any) -> list[ExternalVehicle]:
    if not isinstance(rows, list):
        raise TypeError("ERP 차량 응답 형식이 올바르지 않습니다")
    active_rows = []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("ERP 차량 항목 형식이 올바르지 않습니다")
        if row.get("status") != "운행 중":
            continue
        active_rows.append(row)
    active_rows.sort(key=lambda r: int(r["no"]))
    out: list[ExternalVehicle] = []
    for row in active_rows:
        parts = [str(row[k]).strip() for k in ("manufacturer", "model") if row.get(k)]
        out.append(ExternalVehicle(plate_no=str(row["plate_number"]).strip(), model=" ".join(parts)))
    return out


def parse_expense_categories(rows: Any) -> list[ExternalExpenseCategory]:
    if not isinstance(rows, list):
        raise TypeError("ERP 비용 계정 응답 형식이 올바르지 않습니다")
    out: list[ExternalExpenseCategory] = []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("ERP 비용 계정 항목 형식이 올바르지 않습니다")
        subs = row.get("sub_accounts") or []
        if not isinstance(subs, list):
            raise TypeError("ERP 세부계정 형식이 올바르지 않습니다")
        out.append(ExternalExpenseCategory(account=str(row["account"]), sub_accounts=[str(s) for s in subs]))
    return out


class RestMasterData:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def employees(self) -> list[ExternalEmployee]:
        return parse_org_chart(self._get("org-chart"))

    def search_projects(self, q: str) -> list[ExternalProject]:
        return parse_projects(self._get("projects/search", {"q": q, "limit": 10}))

    def corporate_vehicles(self) -> list[ExternalVehicle]:
        return parse_vehicles(self._get("vehicles"))

    def expense_categories(self) -> list[ExternalExpenseCategory]:
        return parse_expense_categories(self._get("expense-categories"))

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return asyncio.run(self._get_async(path, params))

    async def _get_async(self, path: str, params: dict[str, Any] | None = None) -> Any:
        transport = None
        base_url = self._s.erp_api_url.strip()
        if not base_url:
            from app.external_mock.app import app as mock_app

            transport, base_url = httpx.ASGITransport(app=mock_app), "http://external.mock/"
        else:
            base_url = base_url.rstrip("/") + "/"
        headers = {"X-API-Key": self._s.erp_api_key} if self._s.erp_api_key else {}
        async with httpx.AsyncClient(
            base_url=base_url, transport=transport, headers=headers, timeout=TIMEOUT_S
        ) as client:
            response = await client.get(path, params=params)
            response.raise_for_status()
            return response.json()
