from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app import route_check, sync
from app.adapters import get_queue
from app.api.deps import AdminUser, CurrentUser
from app.db import transaction
from app.store import jobs, reservations, routes, trips

router = APIRouter(prefix="/v1", tags=["trip"])
Money = Annotated[int, Field(ge=0, le=2147483647, strict=True)]
Odo = Annotated[int, Field(gt=0, le=2147483647, strict=True)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Upload(Input):
    id: UUID
    content_type: Literal["image/jpeg", "image/png", "image/heic", "image/heif", "image/webp"]
    size: int = Field(ge=1, le=15728640, strict=True)
    sha256: str = Field(pattern="^[0-9a-f]{64}$")


class Start(Input):
    id: UUID
    vehicle_id: UUID
    employee_id: UUID | None = None
    reservation_id: UUID | None = None
    started_at: AwareDatetime
    photo: Upload


class Version(Input):
    version: int = Field(strict=True)


class Replace(Version):
    photo: Upload


class Arrival(Replace):
    ended_at: AwareDatetime


class Review(Version):
    action: Literal["CONFIRM", "REOPEN"]


class Patch(Version):
    vehicle_id: UUID | None = None
    origin: str | None = None
    waypoints: list[str] | None = None
    destination: str | None = None
    project_id: UUID | None = None
    started_at: AwareDatetime | None = None
    ended_at: AwareDatetime | None = None
    document_no: str | None = None
    departure_odo_km: Odo | None = None
    arrival_odo_km: Odo | None = None


class Expense(Version):
    account: str | None = None
    sub_account: str | None = None
    account_title: Literal[
        "복리후생비", "여비교통비", "통신비", "소모품비", "지급수수료", "교육훈련비", "기타"
    ] = "여비교통비"
    work_type: Literal["외근", "국내출장", "해외출장", "본사"] | None = None
    client_name: str | None = None
    fuel_cost: Money | None = None
    toll: Money | None = None
    parking: Money | None = None
    per_diem: Money | None = None
    holiday_work: Money | None = None
    etc_amount: Money | None = None
    note: str | None = None


def send(ids):
    for jid in ids:
        get_queue().send(str(jid))


@router.post("/trips", operation_id="startTrip", status_code=201)
def start_trip(body: Start, user: CurrentUser, response: Response):
    def work():
        with transaction() as c:
            row, status = trips.start(c, user, body)
            return status, {"trip": trips.detail(c, body.id), "upload": trips.upload(row)}

    response.status_code, result = reservations.retry_on_conflict(work, reservations.busy_start)
    return result


@router.get("/trips", operation_id="listTrips")
def list_trips(
    user: CurrentUser,
    vehicle_kind: Literal["PERSONAL", "CORPORATE"] | None = None,
    vehicle_id: UUID | None = None,
    employee_id: UUID | None = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    status: Literal["IN_PROGRESS", "COMPLETED", "CANCELLED"] | None = None,
    review_status: Literal["UNCONFIRMED", "CONFIRMED"] | None = None,
    sort: Literal["needs_attention", "newest"] = "newest",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    with transaction() as c:
        result = trips.listing(
            c,
            user,
            vehicle_kind,
            vehicle_id,
            employee_id,
            start,
            to,
            status,
            review_status,
            sort,
            page,
            page_size,
        )
        ids = jobs.recover(c, [t["id"] for t in result["items"]])
    send(ids)
    return result


@router.get("/trips/{trip_id}", operation_id="getTrip")
def get_trip(trip_id: UUID, user: CurrentUser):
    with transaction() as c:
        trips.lock(c, trip_id, user)
        ids = jobs.recover_uploads(c, trip_id) + jobs.recover(c, [trip_id])
        need_route = routes.recover_pending(c, trip_id)
        result = trips.detail(c, trip_id)
    send(ids)
    if need_route:
        route_check.submit(trip_id)
    return result


@router.patch("/trips/{trip_id}", operation_id="updateTrip")
def update_trip(trip_id: UUID, user: CurrentUser, body: Patch):
    with transaction() as c:
        need_route = trips.patch(c, trip_id, user, body)
        result = trips.detail(c, trip_id)
    if need_route:
        route_check.submit(trip_id)
    return result


@router.delete("/trips/{trip_id}", operation_id="cancelTrip", status_code=204)
def cancel_trip(trip_id: UUID, user: CurrentUser, version: int):
    with transaction() as c:
        t = trips.lock(c, trip_id, user)
        trips.writable(t, user, version)
        routes.clear(c, trip_id)
        trips.change(c, t, user, "trip.cancel", {"status": "CANCELLED"})
    return Response(status_code=204)


@router.post("/trips/{trip_id}/arrival", operation_id="finishTrip")
def finish_trip(trip_id: UUID, user: CurrentUser, body: Arrival):
    with transaction() as c:
        row = trips.register(c, user, trip_id, "ARRIVAL", body, True)
        return {"trip": trips.detail(c, trip_id), "upload": trips.upload(row)}


@router.put("/trips/{trip_id}/photos/{phase}", operation_id="replacePhoto")
def replace_photo(trip_id: UUID, phase: Literal["DEPARTURE", "ARRIVAL"], user: CurrentUser, body: Replace):
    with transaction() as c:
        row = trips.register(c, user, trip_id, phase, body)
        return {"trip": trips.detail(c, trip_id), "upload": trips.upload(row)}


@router.post("/trips/{trip_id}/review", operation_id="reviewTrip")
def review_trip(trip_id: UUID, body: Review, user: AdminUser):
    with transaction() as c:
        ids = trips.review(c, trip_id, user, body)
        result = trips.detail(c, trip_id)
    send(ids)
    return result


@router.patch("/trips/{trip_id}/expense", operation_id="updateExpense")
def update_expense(trip_id: UUID, body: Expense, user: CurrentUser):
    categories = (
        sync.get_expense_categories()
        if (body.account is not None or body.sub_account is not None)
        else None
    )
    with transaction() as c:
        trips.expense(c, trip_id, user, body, categories=categories)
        return trips.detail(c, trip_id)


@router.post("/photos/{photo_id}/analyze", operation_id="reanalyzePhoto", status_code=202)
def reanalyze_photo(photo_id: UUID, user: AdminUser):
    with transaction() as c:
        jid = jobs.reanalyze(c, photo_id, user)
    send([jid])
    return Response(status_code=202)


@router.get("/photos/{photo_id}/attempts", operation_id="listAttempts")
def list_attempts(photo_id: UUID, user: AdminUser):
    with transaction() as c:
        return jobs.attempts(c, photo_id)
