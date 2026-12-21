from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import AdminUser
from app.db import transaction
from app.store import admin as store

router = APIRouter(prefix="/v1/admin", tags=["admin"])

ActorType = Literal["EMPLOYEE", "ADMIN", "AI", "SYSTEM", "MCP"]


class AuditLogOut(BaseModel):
    id: int
    at: datetime
    actor_type: ActorType
    actor_name: str | None
    action: str
    entity: str
    entity_id: UUID
    before: dict | None
    after: dict | None


class SettingsModel(BaseModel):
    max_distance_km_per_day: int = Field(ge=1)
    fuel_unit_price: int = Field(ge=1)
    maintenance_due_soon_ratio: float = Field(gt=0, le=1)
    daily_vlm_call_limit: int = Field(ge=0)
    route_tolerance_km: int = Field(ge=0)


@router.get("/logs", operation_id="listLogs")
def list_logs(
    _: AdminUser,
    entity: str | None = None,
    entity_id: UUID | None = None,
    before_id: int | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AuditLogOut]:
    with transaction() as conn:
        rows = store.list_logs(
            conn,
            entity=entity,
            entity_id=entity_id,
            before_id=before_id,
            limit=limit,
        )
    return [AuditLogOut(**row) for row in rows]


@router.get("/settings", operation_id="getSettings")
def get_settings(_: AdminUser) -> SettingsModel:
    with transaction() as conn:
        return SettingsModel(**store.get_settings(conn))


@router.put("/settings", operation_id="putSettings")
def put_settings(body: SettingsModel, user: AdminUser) -> SettingsModel:
    with transaction() as conn:
        result = store.put_settings(
            conn,
            values=body.model_dump(),
            actor_type=user.actor_type,
            actor_id=user.id,
        )
    return SettingsModel(**result)
