import re

from psycopg import errors, sql
from psycopg.types.json import Jsonb

from app.adapters import get_storage
from app.domain.trips import DEFAULT_ROUTE_TOLERANCE_KM, MESSAGES, format_issue, missing, validate
from app.errors import ApiError, forbidden, not_found, version_conflict
from app.store import routes
from app.store.audit import record
from app.store.reservations import blocking_reservation, in_use_error, in_use_trip, reserved_error

EXCEL_ACCOUNT_TITLES = {"복리후생비", "여비교통비", "통신비", "소모품비", "지급수수료", "교육훈련비", "기타"}


def derive_account_title(account: str) -> str:
    stripped = re.sub(r"^\([^)]*\)\s*", "", account).strip()
    return stripped if stripped in EXCEL_ACCOUNT_TITLES else "기타"


def invalid():
    return ApiError(422, "INVALID_STATE", "운행 상태를 확인해 주세요")


def reused():
    return ApiError(409, "ID_REUSED", "이미 사용한 번호입니다")


def lock(c, tid, user=None, optional=False):
    # 경고를 갱신하는 다른 운행의 외래 키 검사와 충돌하지 않게 한다.
    t = c.execute("SELECT * FROM trip WHERE id=%s FOR NO KEY UPDATE", (tid,)).fetchone()
    if not t:
        if optional:
            return None
        raise not_found()
    if user and not user.is_admin and t["employee_id"] != user.id:
        raise forbidden()
    return t


def writable(t, user, version):
    if version != t["version"]:
        raise version_conflict()
    if t["review_status"] == "CONFIRMED" and not user.is_admin:
        raise forbidden("확인한 운행은 관리자만 수정할 수 있습니다")
    if t["status"] == "CANCELLED":
        raise ApiError(409, "INVALID_STATE", "취소된 운행입니다")


def vehicle(c, vid, employee, *, driving):
    # 예약의 FOR SHARE와 충돌하는 잠금을 먼저 얻고 다음 문장에서 확정된 예약을 읽는다.
    v = c.execute("SELECT * FROM vehicle WHERE id=%s AND status='ACTIVE' FOR NO KEY UPDATE", (vid,)).fetchone()
    if not v:
        raise invalid()
    if v["owner_id"] and v["owner_id"] != employee:
        raise forbidden()
    if driving:
        if trip := in_use_trip(c, vid):
            raise in_use_error(trip)
        if v["kind"] == "CORPORATE" and (booked := blocking_reservation(c, vid, employee)):
            raise reserved_error(booked)
    return v


def daily_limit(c):
    return c.execute("SELECT value FROM app_setting WHERE key='max_distance_km_per_day'").fetchone()["value"]


def route_tolerance(c):
    row = c.execute("SELECT value FROM app_setting WHERE key='route_tolerance_km'").fetchone()
    return row["value"] if row else DEFAULT_ROUTE_TOLERANCE_KM


def refresh(c, tid, old_vehicle=None):
    # 다른 차량과도 중복 사진이 생길 수 있어 경고 갱신 구간만 직렬화한다.
    c.execute("SELECT pg_advisory_xact_lock(7438201)")
    rows = c.execute(
        """
    WITH affected AS (
      SELECT vehicle_id FROM trip WHERE id=%s UNION SELECT %s::uuid
      UNION SELECT t.vehicle_id FROM odometer_photo a JOIN odometer_photo b USING(sha256)
        JOIN trip t ON t.id=b.trip_id WHERE a.trip_id=%s AND b.is_current
    ), photos AS (
      SELECT p.*, count(*) over(partition by sha256)>1 AS duplicate
      FROM odometer_photo p JOIN trip t ON t.id=p.trip_id WHERE p.is_current AND t.status!='CANCELLED'
    ), active AS (
      SELECT t.*,v.kind, lag(arrival_odo_km) over w AS previous_km,
        bool_or(t.status='IN_PROGRESS') over (w ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS has_open,
        count(*) over(partition by vehicle_id,departure_odo_km,arrival_odo_km)>1 AS duplicate
      FROM trip t JOIN vehicle v ON v.id=t.vehicle_id
      WHERE t.status!='CANCELLED' AND vehicle_id IN (SELECT vehicle_id FROM affected)
      WINDOW w AS (PARTITION BY vehicle_id ORDER BY started_at,t.created_at,t.id)
    ), grouped AS (
      SELECT trip_id,jsonb_agg(jsonb_build_object('phase',phase,'status',analysis_status,
      'ai',ai_value_km,'duplicate',duplicate) ORDER BY phase) photos FROM photos GROUP BY trip_id
    )
    SELECT active.*,photos,re.route_km::float AS route_km,re.status AS route_status,re.route_key AS route_key
    FROM active LEFT JOIN grouped ON trip_id=active.id LEFT JOIN route_estimate re ON re.trip_id=active.id
    """,
        (tid, old_vehicle, tid),
    ).fetchall()
    daily = daily_limit(c)
    tolerance = route_tolerance(c)
    ids = [tid] + [t["id"] for t in rows]
    current = {
        (r["trip_id"], r["code"]): (r["severity"], r["details"])
        for r in c.execute(
            "SELECT * FROM validation_issue WHERE trip_id=ANY(%s) AND code=ANY(%s)", (ids, list(MESSAGES))
        )
    }
    wanted = {}
    for t in rows:
        if t.get("route_status") != "OK" or t.get("route_key") != routes.make_route_key(
            t["origin"], t["waypoints"], t["destination"]
        ):
            t["route_km"] = None
        for code, value in validate(t, daily, tolerance).items():
            wanted[t["id"], code] = value
    with c.cursor() as cur:
        cur.executemany(
            "DELETE FROM validation_issue WHERE trip_id=%s AND code=%s", list(current.keys() - wanted.keys())
        )
        cur.executemany(
            """INSERT INTO validation_issue(trip_id,code,severity,details) VALUES(%s,%s,%s,%s)
        ON CONFLICT(trip_id,code) DO UPDATE SET severity=excluded.severity,details=excluded.details,updated_at=now()""",
            [(i, k, s, Jsonb(d)) for (i, k), (s, d) in wanted.items() if current.get((i, k)) != (s, d)],
        )


def update_fields(c, table, key, identity, changes):
    if not changes:
        return
    assignments = sql.SQL(",").join(sql.SQL("{}=%s").format(sql.Identifier(k)) for k in changes)
    c.execute(
        sql.SQL("UPDATE {} SET {} WHERE {}=%s").format(
            sql.Identifier(table), assignments, sql.Identifier(key)
        ),
        [*changes.values(), identity],
    )


def log(c, user, tid, action, before, after):
    record(
        c,
        actor_type=user.actor_type,
        actor_id=user.id,
        entity="trip",
        entity_id=tid,
        action=action,
        before=before,
        after=after,
    )


def change(c, t, user, action, changes=None, before=None, after=None):
    values = {"review_status": "UNCONFIRMED", "reviewed_by": None, "reviewed_at": None, **(changes or {})}
    tid = t["id"]
    update_fields(c, "trip", "id", tid, values)
    c.execute("UPDATE trip SET version=version+1,updated_at=now() WHERE id=%s", (tid,))
    old = {k: t[k] for k, v in values.items() if t[k] != v}
    log(c, user, tid, action, {**old, **(before or {})}, {**{k: values[k] for k in old}, **(after or {})})
    if (
        changes
        and changes.keys()
        & {
            "vehicle_id",
            "started_at",
            "ended_at",
            "departure_odo_km",
            "arrival_odo_km",
            "status",
            "origin",
            "waypoints",
            "destination",
        }
        or action == "photo.replace"
    ):
        refresh(c, tid, t["vehicle_id"])


def key_for(photo, prefix="originals"):
    ext = photo.content_type.split("/")[1]
    return f"{prefix}/{photo.id}.{ext}"


def upload(row):
    if (
        not row["object_key"]
        or row["uploaded_at"]
        or (not row.get("fresh") and get_storage().head(row["object_key"]) == row["size_bytes"])
    ):
        return None
    return get_storage().presign_put(row["object_key"], row["content_type"], row["size_bytes"], row["sha256"])


def existing(c, tid, phase, p):
    row = c.execute("SELECT * FROM odometer_photo WHERE id=%s", (p.id,)).fetchone()
    if row and (
        row["trip_id"] != tid
        or row["phase"] != phase
        or row["size_bytes"] != p.size
        or row["sha256"] != p.sha256
        or not row["is_current"]
    ):
        raise reused()
    return row


def insert_photo(c, tid, phase, p):
    row = c.execute(
        """INSERT INTO odometer_photo(id,trip_id,phase,object_key,content_type,size_bytes,sha256)
    VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *,true AS fresh""",
        (p.id, tid, phase, key_for(p), p.content_type, p.size, p.sha256),
    ).fetchone()
    if not row:
        raise reused()
    return row


def start(c, user, b):
    employee = b.employee_id or user.id
    if employee != user.id and not user.is_admin:
        raise forbidden()
    c.execute("SELECT pg_advisory_xact_lock(1,hashtext(%s))", (str(b.id),))
    t = lock(c, b.id, user, True)
    if t:
        row = existing(c, b.id, "DEPARTURE", b.photo)
        if not row or employee != t["employee_id"]:
            raise reused()
        return row, 200
    vehicle(c, b.vehicle_id, employee, driving=True)
    if (
        b.reservation_id
        and not c.execute(
            "SELECT 1 FROM reservation WHERE id=%s AND vehicle_id=%s AND employee_id=%s",
            (b.reservation_id, b.vehicle_id, employee),
        ).fetchone()
    ):
        raise invalid()
    try:
        with c.transaction():  # 유일 인덱스 위반 뒤에도 같은 트랜잭션으로 운전자를 조회한다
            inserted = c.execute(
                """INSERT INTO trip(id,employee_id,department,vehicle_id,started_at,reservation_id)
     SELECT %s,id,department,%s,%s,%s FROM employee WHERE id=%s AND active RETURNING id""",
                (b.id, b.vehicle_id, b.started_at, b.reservation_id, employee),
            ).fetchone()
    except errors.UniqueViolation as exc:
        if trip := in_use_trip(c, b.vehicle_id):
            raise in_use_error(trip) from exc
        raise
    if not inserted:
        raise invalid()
    row = insert_photo(c, b.id, "DEPARTURE", b.photo)
    log(
        c,
        user,
        b.id,
        "trip.start",
        None,
        {
            "vehicle_id": b.vehicle_id,
            "employee_id": employee,
            "photo_id": b.photo.id,
            "started_at": b.started_at,
        },
    )
    refresh(c, b.id)
    return row, 201


def register(c, user, tid, phase, b, arrival=False):
    t = lock(c, tid, user)
    row = existing(c, tid, phase, b.photo)
    if row:
        return row
    writable(t, user, b.version)
    changes = {}
    before = {}
    if arrival:
        if t["status"] != "IN_PROGRESS":
            raise ApiError(409, "INVALID_STATE", "이미 도착한 운행입니다")
        changes.update(status="COMPLETED", ended_at=b.ended_at)
    else:
        prev = c.execute(
            "UPDATE odometer_photo SET is_current=false WHERE trip_id=%s AND phase=%s AND is_current RETURNING id",
            (tid, phase),
        ).fetchone()
        if not prev:
            raise ApiError(409, "INVALID_STATE", "등록한 사진이 없습니다")
        before["photo_id"] = prev["id"]
        prefix = phase.lower() + "_odo_"
        if t[prefix + "source"] == "AI":
            changes.update({prefix + "km": None, prefix + "source": None})
    row = insert_photo(c, tid, phase, b.photo)
    change(
        c,
        t,
        user,
        "trip.finish" if arrival else "photo.replace",
        changes,
        before,
        {"photo_id": b.photo.id, "phase": phase},
    )
    return row


def patch(c, tid, user, b):
    t = lock(c, tid, user)
    writable(t, user, b.version)
    changes = b.model_dump(exclude_unset=True, exclude={"version"})
    if ({"arrival_odo_km", "ended_at"} & changes.keys() and t["status"] != "COMPLETED") or any(
        k in changes and changes[k] is None for k in ("ended_at", "vehicle_id", "started_at", "waypoints")
    ):
        raise invalid()
    if "vehicle_id" in changes and changes["vehicle_id"] != t["vehicle_id"]:
        vehicle(c, b.vehicle_id, t["employee_id"], driving=t["status"] == "IN_PROGRESS")
        changes["reservation_id"] = None
    if b.project_id and not c.execute("SELECT 1 FROM project WHERE id=%s", (b.project_id,)).fetchone():
        raise invalid()
    for field in ("departure_odo_km", "arrival_odo_km"):
        if field in changes:
            changes[field[:-2] + "source"] = user.role if changes[field] else None
    need_route = False
    if changes.keys() & {"origin", "waypoints", "destination"}:
        merged = {**t, **changes}
        need_route = routes.sync(
            c, tid, merged["origin"], merged["waypoints"], merged["destination"], merged["status"]
        )
    change(c, t, user, "trip.update", changes)
    return need_route


def expense(c, tid, user, b, categories=None):
    t = lock(c, tid, user)
    writable(t, user, b.version)
    if not c.execute("SELECT 1 FROM vehicle WHERE id=%s AND kind='PERSONAL'", (t["vehicle_id"],)).fetchone():
        raise ApiError(422, "NOT_PERSONAL_VEHICLE", "개인차량만 경비를 입력할 수 있습니다")
    c.execute("INSERT INTO expense(trip_id) VALUES(%s) ON CONFLICT DO NOTHING", (tid,))
    old = c.execute("SELECT * FROM expense WHERE trip_id=%s", (tid,)).fetchone()
    raw = b.model_dump(exclude_unset=True, exclude={"version"})
    account_sent = "account" in raw
    sub_sent = "sub_account" in raw
    values = {k: v for k, v in raw.items() if k not in ("account", "sub_account")}
    cat_map = {cat.account: set(cat.sub_accounts) for cat in (categories or [])}
    effective_account = raw["account"] if account_sent else old["erp_account"]
    account_changed = account_sent and raw["account"] != old["erp_account"]

    if account_sent:
        if raw["account"] is not None:
            if raw["account"] not in cat_map:
                raise ApiError(422, "VALIDATION", "유효하지 않은 비용 계정입니다")
            values["account_title"] = derive_account_title(raw["account"])
        values["erp_account"] = raw["account"]
        if account_changed and not sub_sent:
            values["erp_sub_account"] = None
    if sub_sent:
        values["erp_sub_account"] = raw["sub_account"]

    effective_sub = values["erp_sub_account"] if "erp_sub_account" in values else old["erp_sub_account"]
    if (
        effective_sub is not None
        and (account_sent or sub_sent)
        and (
            effective_account is None
            or effective_account not in cat_map
            or effective_sub not in cat_map[effective_account]
        )
    ):
        raise ApiError(422, "VALIDATION", "유효하지 않은 세부계정입니다")

    update_fields(c, "expense", "trip_id", tid, values)

    def audit_key(col: str) -> str:
        if col == "erp_account":
            return "account"
        if col == "erp_sub_account":
            return "sub_account"
        return col

    change(
        c,
        t,
        user,
        "expense.update",
        before={audit_key(k): old[k] for k in values},
        after={audit_key(k): v for k, v in values.items()},
    )


SUMMARY = """
SELECT t.id,t.department,t.reservation_id,t.status,t.origin,t.waypoints,t.destination,t.started_at,t.ended_at,
t.document_no,t.departure_odo_km,t.departure_odo_source,t.arrival_odo_km,t.arrival_odo_source,t.distance_km,
t.review_status,t.version,t.reviewed_at,
json_build_object('id',v.id,'kind',v.kind,'plate_no',v.plate_no,'model',v.model) vehicle,
json_build_object('id',e.id,'name',e.name,'department',e.department) employee,
CASE WHEN r.id IS NOT NULL THEN json_build_object('id',r.id,'name',r.name,'department',r.department) END reviewed_by,
CASE WHEN p.id IS NOT NULL THEN json_build_object('id',p.id,'name',p.name,'code',p.code,'completed',NOT p.active) END project,
CASE WHEN v.kind='PERSONAL' AND x.trip_id IS NOT NULL THEN (to_jsonb(x)-'trip_id'-'erp_account'-'erp_sub_account')||jsonb_build_object('account',x.erp_account,'sub_account',x.erp_sub_account) END expense,
ARRAY(SELECT phase FROM odometer_photo WHERE trip_id=t.id AND is_current AND uploaded_at IS NULL ORDER BY created_at) pending_upload_phases,
(SELECT json_agg(json_build_object('code',code,'severity',severity,'details',details) ORDER BY code)
 FROM validation_issue WHERE trip_id=t.id) issues
FROM trip t JOIN employee e ON t.employee_id=e.id JOIN vehicle v ON t.vehicle_id=v.id
LEFT JOIN employee r ON r.id=t.reviewed_by LEFT JOIN project p ON p.id=t.project_id LEFT JOIN expense x ON x.trip_id=t.id
"""


def decorate(t):
    t["missing_fields"] = missing(t)
    t["issues"] = t["issues"] or []
    for i in t["issues"]:
        i["message"] = format_issue(i["code"], i["severity"], i["details"])
    return t


def detail(c, tid):
    from app.store.refuels import list_for_trip

    t = decorate(c.execute(SUMMARY + " WHERE t.id=%s", (tid,)).fetchone())
    t["photos"] = c.execute(
        """SELECT id,phase,is_current,analysis_status,check_reason,ai_value_km,ai_engine,captured_at,uploaded_at,object_key,crop_key,
    (SELECT result_km FROM analysis_job WHERE photo_id=p.id AND finished_at IS NOT NULL ORDER BY finished_at DESC LIMIT 1) suggested_km
    FROM odometer_photo p WHERE trip_id=%s ORDER BY created_at,id""",
        (tid,),
    ).fetchall()
    for p in t["photos"]:
        key = p.pop("object_key")
        crop_key = p.pop("crop_key")
        p["url"] = get_storage().presign_get(key) if p["uploaded_at"] else None
        p["crop_url"] = get_storage().presign_get(crop_key) if crop_key else None
    t["refuels"] = list_for_trip(c, tid)
    t["route_check"] = routes.get_for_trip(c, t)
    return t


def listing(
    c, user, vehicle_kind, vehicle_id, employee_id, start, to, status, review_status, sort, page, page_size
):
    where = ["true"]
    args = []
    for condition, value in [
        ("v.kind=", vehicle_kind),
        ("t.vehicle_id=", vehicle_id),
        ("t.employee_id=", employee_id),
        ("t.employee_id=", None if user.is_admin else user.id),
        ("(t.started_at AT TIME ZONE 'Asia/Seoul')::date>=", start),
        ("(t.started_at AT TIME ZONE 'Asia/Seoul')::date<=", to),
        ("t.status=", status),
        ("t.review_status=", review_status),
    ]:
        if value is not None:
            where.append(condition + "%s")
            args.append(value)
    filters = " WHERE " + " AND ".join(where)
    total = c.execute(
        "SELECT count(*) n FROM trip t JOIN vehicle v ON v.id=t.vehicle_id" + filters, args
    ).fetchone()["n"]
    order = " ORDER BY "
    if sort == "needs_attention":
        order += """(t.review_status='UNCONFIRMED' AND EXISTS (SELECT 1 FROM validation_issue
         WHERE trip_id=t.id AND severity IN ('ERROR','WARNING'))) DESC, """
    rows = c.execute(
        SUMMARY + filters + order + "t.started_at DESC,t.created_at DESC,t.id LIMIT %s OFFSET %s",
        [*args, page_size, (page - 1) * page_size],
    ).fetchall()
    for t in rows:
        t.pop("reviewed_by")
        t.pop("reviewed_at")
        decorate(t)
    return {"items": rows, "total": total}


def review(c, tid, user, b):
    from datetime import UTC, datetime

    from app.store.jobs import uploaded

    t = lock(c, tid, user)
    writable(t, user, b.version)
    if b.action == "REOPEN":
        change(c, t, user, "trip.reopen")
        return []
    refresh(c, tid)
    reasons = []
    jobs = []
    if t["status"] != "COMPLETED":
        reasons.append("도착을 등록해 주세요")
    if not t["ended_at"]:
        reasons.append("도착 시간이 없습니다")
    photos = c.execute("SELECT * FROM odometer_photo WHERE trip_id=%s AND is_current", (tid,)).fetchall()
    for p in photos:
        if not p["uploaded_at"]:
            if get_storage().head(p["object_key"]) != p["size_bytes"]:
                reasons.append(
                    "출발 사진이 없습니다" if p["phase"] == "DEPARTURE" else "도착 사진이 없습니다"
                )
            else:
                jobs.append(uploaded(c, p["object_key"]))
    if len(photos) != 2:
        reasons.append("출발과 도착 사진이 필요합니다")
    if not t["departure_odo_km"] or not t["arrival_odo_km"]:
        reasons.append("출발과 도착 계기판 값을 입력해 주세요")
    warnings = []
    for i in c.execute("SELECT * FROM validation_issue WHERE trip_id=%s", (tid,)):
        if i["severity"] == "ERROR":
            reasons.append(format_issue(i["code"], i["severity"], i["details"]))
        elif i["severity"] == "WARNING":
            warnings.append(i["code"])
    if reasons:
        raise ApiError(422, "NOT_REVIEWABLE", "확인 조건을 충족하지 못했습니다", {"reasons": reasons})
    change(
        c,
        t,
        user,
        "trip.confirm",
        {"reviewed_by": user.id, "review_status": "CONFIRMED", "reviewed_at": datetime.now(UTC)},
        after={"warnings": warnings},
    )
    return jobs


def corporate_rows(c, vid, start, end, confirmed):
    from app.contracts import CorporateRow, ExcelRefuel, ExcelVehicle
    from app.domain.trips import SEOUL

    v = c.execute("SELECT plate_no,model FROM vehicle WHERE id=%s AND kind='CORPORATE'", (vid,)).fetchone()
    if not v or start > end:
        raise invalid()
    rows = c.execute(
        """SELECT t.started_at,t.ended_at,t.department,e.name,t.departure_odo_km,t.arrival_odo_km,t.distance_km,
    array_remove(array_append(t.waypoints,t.destination),NULL) destinations,
    (SELECT json_agg(json_build_object('liters',liters,'amount',amount,'card_type',card_type) ORDER BY created_at,id)
     FROM refuel WHERE trip_id=t.id AND deleted_at IS NULL AND (liters IS NOT NULL OR amount IS NOT NULL)) refuels
    FROM trip t JOIN employee e ON e.id=t.employee_id WHERE t.vehicle_id=%s AND t.status!='CANCELLED'
    AND (t.started_at AT TIME ZONE 'Asia/Seoul')::date BETWEEN %s AND %s AND (NOT %s OR review_status='CONFIRMED')
    ORDER BY t.started_at,t.created_at,t.id LIMIT 501""",
        (vid, start, end, confirmed),
    ).fetchall()
    for row in rows:
        row["refuels"] = [ExcelRefuel(**r) for r in row["refuels"] or []]
        for key in ("started_at", "ended_at"):
            if row[key]:
                row[key] = row[key].astimezone(SEOUL)
    return ExcelVehicle(**v), [CorporateRow(**row) for row in rows]


def personal_rows(c, eid, month, confirmed):
    from app.contracts import ExcelEmployee, PersonalRow

    employee = c.execute("SELECT name,department FROM employee WHERE id=%s", (eid,)).fetchone()
    if not employee:
        raise invalid()
    rows = c.execute(
        """SELECT (t.started_at AT TIME ZONE 'Asia/Seoul')::date AS day,
    coalesce(x.account_title,'여비교통비') account_title,x.work_type,x.client_name,t.origin,t.waypoints,t.destination,
    t.distance_km,x.fuel_cost,x.toll,x.parking,x.per_diem,x.holiday_work,x.etc_amount,p.name project_name,x.note
    FROM trip t JOIN vehicle v ON v.id=t.vehicle_id LEFT JOIN project p ON t.project_id=p.id
    LEFT JOIN expense x ON x.trip_id=t.id WHERE t.employee_id=%s AND v.kind='PERSONAL' AND t.status!='CANCELLED'
    AND to_char(t.started_at AT TIME ZONE 'Asia/Seoul','YYYY-MM')=%s AND (NOT %s OR t.review_status='CONFIRMED')
    ORDER BY t.started_at,t.created_at,t.id LIMIT 112""",
        (eid, month, confirmed),
    ).fetchall()
    return ExcelEmployee(**employee), [PersonalRow(**row) for row in rows]
