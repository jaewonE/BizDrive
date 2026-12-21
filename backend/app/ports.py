from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class AlreadyExists(Exception):
    pass


@dataclass(frozen=True)
class PresignedPut:
    url: str
    headers: dict[str, str]  # 그대로 붙여 PUT한다
    expires_at: datetime


class Storage(Protocol):
    def presign_put(self, key: str, content_type: str, size: int, sha256: str) -> PresignedPut: ...
    def presign_get(self, key: str) -> str: ...
    def head(self, key: str) -> int | None: ...  # 크기. 없으면 None
    def get(self, key: str) -> bytes: ...
    def put(self, key: str, body: bytes, content_type: str = "application/octet-stream") -> None: ...


class Queue(Protocol):
    def send(self, job_id: str) -> None: ...


@dataclass(frozen=True)
class ExternalEmployee:
    employee_no: str
    name: str
    department: str
    active: bool = True


@dataclass(frozen=True)
class ExternalProject:
    code: str
    name: str
    active: bool = True


@dataclass(frozen=True)
class ExternalVehicle:
    plate_no: str
    model: str


@dataclass(frozen=True)
class ExternalExpenseCategory:
    account: str
    sub_accounts: list[str]


class MasterData(Protocol):
    """ERP의 조직도, 프로젝트, 법인차량, 비용 계정."""

    def employees(self) -> list[ExternalEmployee]: ...
    def search_projects(self, q: str) -> list[ExternalProject]: ...  # q 2~50자, 최대 10건. active=False는 완료된 프로젝트
    def corporate_vehicles(self) -> list[ExternalVehicle]: ...
    def expense_categories(self) -> list[ExternalExpenseCategory]: ...
