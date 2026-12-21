from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import AwareDatetime, BaseModel, Field

from app.api.deps import CurrentUser
from app.api.models import VehicleRef
from app.db import transaction
from app.errors import ApiError
from app.store import vehicles

router = APIRouter(prefix="/v1/vehicles", tags=["master"])
Kind = Literal["CORPORATE", "PERSONAL"]


class VehicleUsage(BaseModel):
    state: Literal["IN_USE", "RESERVED"]
    employee_name: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None


class LastTrip(BaseModel):
    id: UUID
    review_status: Literal["UNCONFIRMED", "CONFIRMED"]


class VehicleOut(VehicleRef):
    status: Literal["ACTIVE", "ARCHIVED"]
    owner_id: UUID | None
    current_odo_km: int | None
    usage: VehicleUsage | None = None
    last_trip: LastTrip | None = None
    live_state: Literal["IN_USE", "RESERVED", "AVAILABLE", "ARCHIVED"] | None = None


class VehicleCreate(BaseModel):
    kind: Kind
    plate_no: Annotated[str, Field(min_length=1, max_length=20)]
    model: Annotated[str, Field(min_length=1, max_length=60)]


class VehicleUpdate(BaseModel):
    plate_no: Annotated[str, Field(min_length=1, max_length=20)] | None = None
    model: Annotated[str, Field(min_length=1, max_length=60)] | None = None


class DeleteResult(BaseModel):
    result: Literal["DELETED", "ARCHIVED"]


@router.get("")
def list_vehicles(user: CurrentUser, kind: Kind | None = None, include_archived: bool = False) -> list[VehicleOut]:
    with transaction() as conn:
        return [VehicleOut(**r) for r in vehicles.list_visible(conn, user, kind, include_archived)]


@router.post("", status_code=201)
def create_vehicle(body: VehicleCreate, user: CurrentUser) -> VehicleOut:
    with transaction() as conn:
        return VehicleOut(**vehicles.create(conn, user, body.kind, body.plate_no.strip(), body.model.strip()))


@router.patch("/{vehicle_id}")
def update_vehicle(vehicle_id: UUID, body: VehicleUpdate, user: CurrentUser) -> VehicleOut:
    changes = {k: v.strip() for k, v in body.model_dump(exclude_none=True).items()}
    if not changes or not all(changes.values()):
        raise ApiError(422, "VALIDATION", "수정할 값을 입력해 주세요")
    with transaction() as conn:
        return VehicleOut(**vehicles.update(conn, user, vehicle_id, changes))


@router.delete("/{vehicle_id}")
def delete_vehicle(vehicle_id: UUID, user: CurrentUser) -> DeleteResult:
    with transaction() as conn:
        return DeleteResult(result=vehicles.delete(conn, user, vehicle_id))
