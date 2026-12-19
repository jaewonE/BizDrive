import logging
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.adapters import get_storage
from app.api.deps import AdminUser, CurrentUser
from app.config import get_settings
from app.contracts import TooManyRows
from app.db import transaction
from app.errors import ApiError, forbidden
from app.store import trips

router = APIRouter(prefix="/v1/exports", tags=["export"])


def workbook(name, key, limit, writer, rows, *args):
    try:
        if len(rows) > limit:
            raise TooManyRows()
        content = writer(get_storage().get(key), *args, rows)
        if len(content) > 4 * 1024 * 1024:
            raise TooManyRows()
    except TooManyRows as exc:
        raise ApiError(422, "TOO_MANY_ROWS", "출력할 기록이 많습니다. 기간을 나눠 주세요") from exc
    except Exception as exc:
        logging.getLogger(__name__).error("엑셀 생성 실패 %s", type(exc).__name__)
        raise ApiError(500, "EXPORT_FAILED", "엑셀을 만들 수 없습니다") from exc
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{name}.xlsx"',
            "X-Blank-Distance-Count": str(sum(r.distance_km is None for r in rows)),
        },
    )


@router.get("/corporate-log", operation_id="exportCorporateLog")
def corporate(
    user: AdminUser,
    vehicle_id: UUID,
    start: Annotated[date, Query(alias="from")],
    to: date,
    confirmed_only: bool = False,
):
    from app.excel.corporate import corporate_log

    with transaction() as c:
        vehicle, rows = trips.corporate_rows(c, vehicle_id, start, to, confirmed_only)
    return workbook("corporate-log", get_settings().template_corporate_key, 500, corporate_log, rows, vehicle)


@router.get("/personal-expense", operation_id="exportPersonalExpense")
def personal(
    user: CurrentUser,
    month: Annotated[str, Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")],
    employee_id: UUID | None = None,
    confirmed_only: bool = False,
):
    from app.excel.personal import personal_expense

    if user.is_admin and not employee_id:
        raise ApiError(422, "VALIDATION", "직원을 선택해 주세요")
    if not user.is_admin and employee_id and employee_id != user.id:
        raise forbidden()
    with transaction() as c:
        employee, rows = trips.personal_rows(c, employee_id or user.id, month, confirmed_only)
    return workbook(
        "personal-expense-" + month,
        get_settings().template_personal_key,
        111,
        personal_expense,
        rows,
        employee,
        month,
    )
