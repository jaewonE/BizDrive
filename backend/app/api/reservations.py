from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel

from app.api.deps import CurrentUser
from app.api.models import EmployeeOut, VehicleRef
from app.db import transaction
from app.errors import ApiError
from app.store import reservations

router = APIRouter(prefix="/v1", tags=["reservation"])


class ReservationOut(BaseModel):
    id: UUID
    vehicle: VehicleRef
    employee: EmployeeOut
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    purpose: str | None
    status: Literal["CONFIRMED", "CANCELLED"]
    cancel_reason: str | None
    version: int


class AvailabilityOut(BaseModel):
    vehicle: VehicleRef
    available: bool
    conflicts: list[ReservationOut]


class ReservationCreate(BaseModel):
    vehicle_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    purpose: str | None = None


class ReservationUpdate(BaseModel):
    version: int
    vehicle_id: UUID | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    purpose: str | None = None


class CancelBody(BaseModel):
    version: int
    reason: str | None = None


def _require_range(start: AwareDatetime, end: AwareDatetime) -> None:
    if start >= end:
        raise ApiError(422, "VALIDATION", "종료 시각은 시작 시각보다 늦어야 합니다")


Start = Annotated[AwareDatetime, Query(alias="from")]


@router.get("/vehicles/availability")
def get_availability(start: Start, to: AwareDatetime, user: CurrentUser) -> list[AvailabilityOut]:
    _require_range(start, to)
    with transaction() as conn:
        return [AvailabilityOut(**r) for r in reservations.availability(conn, start, to)]


@router.get("/reservations")
def list_reservations(start: Start, to: AwareDatetime, user: CurrentUser, vehicle_id: UUID | None = None,
                      mine: bool = False, include_cancelled: bool = False) -> list[ReservationOut]:
    _require_range(start, to)
    with transaction() as conn:
        rows = reservations.list_reservations(conn, user, start, to, vehicle_id, mine, include_cancelled)
    return [ReservationOut(**r) for r in rows]


@router.post("/reservations", status_code=201)
def create_reservation(body: ReservationCreate, user: CurrentUser) -> ReservationOut:
    with transaction() as conn:
        row = reservations.create(conn, user, body.vehicle_id, body.starts_at, body.ends_at, body.purpose)
    return ReservationOut(**row)


@router.patch("/reservations/{reservation_id}")
def update_reservation(reservation_id: UUID, body: ReservationUpdate, user: CurrentUser) -> ReservationOut:
    changes = body.model_dump(exclude={"version"}, exclude_unset=True)
    if any(changes.get(k, 0) is None for k in ("vehicle_id", "starts_at", "ends_at")):
        raise ApiError(422, "VALIDATION", "차량과 시간은 비울 수 없습니다")
    with transaction() as conn:
        row = reservations.update(conn, user, reservation_id, body.version, changes)
    return ReservationOut(**row)


@router.post("/reservations/{reservation_id}/cancel")
def cancel_reservation(reservation_id: UUID, body: CancelBody, user: CurrentUser) -> ReservationOut:
    with transaction() as conn:
        row = reservations.cancel(conn, user, reservation_id, body.version, body.reason)
    return ReservationOut(**row)
