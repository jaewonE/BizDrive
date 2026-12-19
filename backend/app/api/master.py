from fastapi import APIRouter

from app import sync
from app.api.deps import CurrentUser
from app.api.models import EmployeeOut, ProjectOut
from app.db import transaction
from app.store import master

router = APIRouter(prefix="/v1", tags=["master"])


@router.get("/employees")
def list_employees(q: str | None = None) -> list[EmployeeOut]:
    sync.refresh_if_stale()
    with transaction() as conn:
        return [EmployeeOut(**r) for r in master.list_employees(conn, q)]


@router.get("/projects")
def list_projects(_: CurrentUser, q: str | None = None) -> list[ProjectOut]:
    sync.refresh_if_stale()
    with transaction() as conn:
        return [ProjectOut(**r) for r in master.list_projects(conn, q)]
