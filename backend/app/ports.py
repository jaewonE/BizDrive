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


class MasterData(Protocol):
    """조직도, 프로젝트, 법인차량 목록. 명세가 오면 adapters/rest/external.py만 고친다."""

    def employees(self) -> list[ExternalEmployee]: ...
    def projects(self) -> list[ExternalProject]: ...
    def corporate_vehicles(self) -> list[ExternalVehicle]: ...
