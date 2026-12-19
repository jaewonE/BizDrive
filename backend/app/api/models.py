"""여러 라우터가 함께 쓰는 응답 모델. 이름과 필드는 contracts/openapi.yaml과 같다."""
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class EmployeeOut(BaseModel):
    id: UUID
    name: str
    department: str


class ProjectOut(BaseModel):
    id: UUID
    code: str
    name: str
    completed: bool = False


class ExpenseCategoryOut(BaseModel):
    account: str
    sub_accounts: list[str]


class VehicleRef(BaseModel):
    id: UUID
    kind: Literal["CORPORATE", "PERSONAL"]
    plate_no: str
    model: str
