from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import Field

from app.api.deps import CurrentUser
from app.api.trips import Money, Upload, Version
from app.db import transaction
from app.store import refuels, trips

router = APIRouter(prefix="/v1", tags=["refuel"])


class Values(Version):
    liters: Decimal | None = Field(None, gt=0, max_digits=7, decimal_places=3)
    amount: Money | None = None
    card_type: Literal["CORPORATE", "PERSONAL"] | None = None


class Create(Values):
    id: UUID
    receipt: Upload | None = None


@router.post("/trips/{trip_id}/refuels", operation_id="createRefuel", status_code=201)
def create_refuel(trip_id: UUID, body: Create, user: CurrentUser, response: Response):
    with transaction() as c:
        row, response.status_code = refuels.create(c, user, trip_id, body)
        return {"refuel": refuels.one(c, trip_id, body.id), "upload": trips.upload(row)}


@router.patch("/refuels/{refuel_id}", operation_id="updateRefuel")
def update_refuel(refuel_id: UUID, body: Values, user: CurrentUser):
    with transaction() as c:
        return refuels.edit(
            c, user, refuel_id, body.version, body.model_dump(exclude_unset=True, exclude={"version"})
        )


@router.delete("/refuels/{refuel_id}", operation_id="deleteRefuel")
def delete_refuel(refuel_id: UUID, version: int, user: CurrentUser):
    with transaction() as c:
        return refuels.edit(c, user, refuel_id, version)
