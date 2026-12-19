from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.api.deps import AdminUser
from app.api.models import EmployeeOut, VehicleRef
from app.db import transaction
from app.store import stats as store

router = APIRouter(prefix="/v1/admin", tags=["admin"])


class UserStatOut(BaseModel):
    employee: EmployeeOut
    trip_count: int
    distance_km: int
    first_started_at: datetime
    last_ended_at: datetime


class VehicleStatOut(BaseModel):
    vehicle: VehicleRef
    current_odo_km: int | None
    distance_km: int
    trip_count: int
    users: list[UserStatOut]
    refuel_liters: float
    refuel_amount: int
    corporate_card_amount: int
    personal_card_amount: int


class StatsOut(BaseModel):
    excluded_unconfirmed: int
    vehicles: list[VehicleStatOut]


class AnalysisMetricOut(BaseModel):
    engine: str
    model: str
    accepted: int
    escalated: int
    rejected: int
    error: int
    p50_ms: int
    max_ms: int
    cost_usd: float


@router.get("/stats", operation_id="getStats")
def get_stats(
    _: AdminUser,
    date_from: Annotated[date, Query(alias="from")],
    date_to: Annotated[date, Query(alias="to")],
    vehicle_id: UUID | None = None,
) -> StatsOut:
    with transaction() as conn:
        result = store.get_stats(
            conn, date_from=date_from, date_to=date_to, vehicle_id=vehicle_id
        )
    return StatsOut(**result)


@router.get("/analysis-metrics", operation_id="getAnalysisMetrics")
def get_analysis_metrics(
    _: AdminUser,
    date_from: Annotated[date, Query(alias="from")],
    date_to: Annotated[date, Query(alias="to")],
) -> list[AnalysisMetricOut]:
    with transaction() as conn:
        rows = store.get_analysis_metrics(conn, date_from=date_from, date_to=date_to)
    return [AnalysisMetricOut(**row) for row in rows]
