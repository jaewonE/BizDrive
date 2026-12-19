"""외부 REST API 클라이언트. 실제 명세가 오면 경로, 인증 헤더, parse_* 함수만 고친다.

주소 설정이 비어 있으면 같은 HTTP 요청을 프로세스 안의 임시 서버로 보낸다. 배포 환경에서
Lambda가 자기 자신을 네트워크로 부르지 않게 하기 위해서다.
"""
import asyncio
from collections.abc import Callable
from typing import Any, TypeVar

import httpx

from app.config import Settings
from app.ports import ExternalEmployee, ExternalProject, ExternalVehicle

T = TypeVar("T")
PAGE_SIZE = 200


def parse_employee(row: dict[str, Any]) -> ExternalEmployee:
    return ExternalEmployee(row["employeeNo"], row["employeeName"], row["departmentName"], row.get("useYn", "Y") == "Y")


def parse_project(row: dict[str, Any]) -> ExternalProject:
    return ExternalProject(row["projectCode"], row["projectName"], row.get("useYn", "Y") == "Y")


def parse_vehicle(row: dict[str, Any]) -> ExternalVehicle:
    return ExternalVehicle(row["plateNumber"], row["modelName"])


class RestMasterData:
    def __init__(self, settings: Settings) -> None:
        self._s = settings

    def employees(self) -> list[ExternalEmployee]:
        return self._fetch(self._s.org_api_url, "/org/v1/employees", parse_employee)

    def projects(self) -> list[ExternalProject]:
        return self._fetch(self._s.project_api_url, "/project/v1/projects", parse_project)

    def corporate_vehicles(self) -> list[ExternalVehicle]:
        return self._fetch(self._s.fleet_api_url, "/fleet/v1/vehicles", parse_vehicle)

    def _fetch(self, base_url: str, path: str, parse: Callable[[dict[str, Any]], T]) -> list[T]:
        return asyncio.run(self._fetch_all(base_url, path, parse))

    async def _fetch_all(self, base_url: str, path: str, parse: Callable[[dict[str, Any]], T]) -> list[T]:
        transport = None
        if not base_url:
            from app.external_mock.app import app as mock_app
            transport, base_url = httpx.ASGITransport(app=mock_app), "http://external.mock"
        headers = {"Authorization": f"Bearer {self._s.external_api_key}"} if self._s.external_api_key else {}
        rows: list[T] = []
        async with httpx.AsyncClient(base_url=base_url, transport=transport, headers=headers, timeout=5) as client:
            page = 1
            while True:
                response = await client.get(path, params={"page": page, "size": PAGE_SIZE})
                response.raise_for_status()
                body = response.json()
                rows += [parse(row) for row in body["data"]]
                if not body["data"] or len(rows) >= body["total"]:
                    return rows
                page += 1
