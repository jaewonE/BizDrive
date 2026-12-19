import logging

from fastapi import APIRouter, Query

from app import sync
from app.adapters.rest.external import RestMasterData
from app.api.deps import CurrentUser
from app.api.models import EmployeeOut, ExpenseCategoryOut, ProjectOut
from app.config import get_settings
from app.db import transaction
from app.store import master

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1", tags=["master"])


@router.get("/employees", operation_id="listEmployees")
def list_employees(q: str | None = None) -> list[EmployeeOut]:
    sync.refresh_if_stale()
    with transaction() as conn:
        return [EmployeeOut(**r) for r in master.list_employees(conn, q)]


@router.get("/projects", operation_id="listProjects")
def list_projects(_: CurrentUser, q: str | None = Query(default=None, max_length=50)) -> list[ProjectOut]:
    term = (q or "").strip()
    if len(term) < 2:
        with transaction() as conn:
            return [ProjectOut(**r) for r in master.recent_projects(conn)]
    try:
        erp_items = RestMasterData(get_settings()).search_projects(term)
    except Exception:
        log.exception("ERP 프로젝트 검색에 실패해 저장된 프로젝트에서 찾는다")
        with transaction() as conn:
            return [ProjectOut(**r) for r in master.search_saved_projects(conn, term)]
    with transaction() as conn:
        return [ProjectOut(**r) for r in master.upsert_projects(conn, erp_items)]


@router.get("/expense-categories", operation_id="listExpenseCategories")
def list_expense_categories(_: CurrentUser) -> list[ExpenseCategoryOut]:
    return [
        ExpenseCategoryOut(account=c.account, sub_accounts=c.sub_accounts)
        for c in sync.get_expense_categories()
    ]
