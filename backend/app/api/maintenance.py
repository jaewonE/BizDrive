from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import AdminUser
from app.api.models import VehicleRef
from app.db import transaction
from app.store import maintenance as store

router = APIRouter(prefix="/v1/admin/maintenance", tags=["admin"])

MaintenanceKind = Literal["ENGINE_OIL", "TIRE"]
MaintenanceState = Literal["NOT_SET", "OK", "DUE_SOON", "OVERDUE"]


class MaintenanceStatusOut(BaseModel):
    vehicle: VehicleRef
    kind: MaintenanceKind
    interval_km: int | None
    last_replaced_on: date | None
    last_odometer_km: int | None
    current_odo_km: int | None
    elapsed_km: int | None
    state: MaintenanceState


class MaintenanceRecordOut(BaseModel):
    id: UUID
    replaced_on: date
    odometer_km: int
    note: str | None


class IntervalIn(BaseModel):
    interval_km: int = Field(ge=1)


class RecordIn(BaseModel):
    replaced_on: date
    odometer_km: int | None = Field(default=None, ge=0)
    note: str | None = None


@router.get("", operation_id="listMaintenance")
def list_maintenance(_: AdminUser) -> list[MaintenanceStatusOut]:
    with transaction() as conn:
        return [MaintenanceStatusOut(**row) for row in store.list_maintenance(conn)]


@router.put("/{vehicle_id}/{kind}", operation_id="setMaintenanceInterval")
def set_maintenance_interval(
    vehicle_id: UUID, kind: MaintenanceKind, body: IntervalIn, user: AdminUser
) -> MaintenanceStatusOut:
    with transaction() as conn:
        result = store.set_interval(
            conn,
            vehicle_id=vehicle_id,
            kind=kind,
            interval_km=body.interval_km,
            actor_type=user.actor_type,
            actor_id=user.id,
        )
    return MaintenanceStatusOut(**result)


@router.get("/{vehicle_id}/{kind}/records", operation_id="listMaintenanceRecords")
def list_maintenance_records(
    vehicle_id: UUID, kind: MaintenanceKind, _: AdminUser
) -> list[MaintenanceRecordOut]:
    with transaction() as conn:
        return [MaintenanceRecordOut(**row) for row in store.list_records(conn, vehicle_id, kind)]


@router.post("/{vehicle_id}/{kind}/records", status_code=201, operation_id="addMaintenanceRecord")
def add_maintenance_record(
    vehicle_id: UUID, kind: MaintenanceKind, body: RecordIn, user: AdminUser
) -> MaintenanceStatusOut:
    with transaction() as conn:
        result = store.add_record(
            conn,
            vehicle_id=vehicle_id,
            kind=kind,
            replaced_on=body.replaced_on,
            odometer_km=body.odometer_km,
            note=body.note,
            actor_type=user.actor_type,
            actor_id=user.id,
        )
    return MaintenanceStatusOut(**result)
