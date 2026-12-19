from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Role, issue_token
from app.api.models import EmployeeOut
from app.db import transaction
from app.errors import ApiError

router = APIRouter(prefix="/v1", tags=["session"])


class SessionCreate(BaseModel):
    role: Role
    employee_id: UUID
    client: Literal["app", "mcp"] = "app"


class SessionOut(BaseModel):
    token: str
    expires_at: datetime
    role: Role
    employee: EmployeeOut


@router.post("/session", status_code=201)
def create_session(body: SessionCreate) -> SessionOut:
    with transaction() as conn:
        row = conn.execute("SELECT id, name, department FROM employee WHERE id = %s AND active",
                           (body.employee_id,)).fetchone()
    if row is None:
        raise ApiError(422, "VALIDATION", "사용자를 찾을 수 없습니다")
    token, expires = issue_token(body.employee_id, body.role, via_mcp=body.client == "mcp")
    return SessionOut(token=token, expires_at=expires, role=body.role, employee=EmployeeOut(**row))
