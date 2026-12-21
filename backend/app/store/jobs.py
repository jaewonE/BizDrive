from psycopg.types.json import Jsonb

from app.db import transaction
from app.domain.trips import SEOUL, distance_limit
from app.errors import ApiError, not_found
from app.store import trips
from app.store.audit import record


def vlm_allowed():
    with transaction() as c:
        limit = c.execute("SELECT value FROM app_setting WHERE key='daily_vlm_call_limit'").fetchone()[
            "value"
        ]
        return (
            c.execute(
                """INSERT INTO daily_usage(day,engine,calls)
        SELECT (now() AT TIME ZONE 'Asia/Seoul')::date,'VLM',1 WHERE %s>0
        ON CONFLICT(day,engine) DO UPDATE SET calls=daily_usage.calls+1 WHERE daily_usage.calls<%s
        RETURNING calls""",
                (limit, limit),
            ).fetchone()
            is not None
        )


def uploaded(c, key, size=None):
    if key.startswith("originals/"):
        table, target = "odometer_photo", "photo_id"
    elif key.startswith("receipts/"):
        table, target = "refuel", "refuel_id"
    else:
        return None
    row = c.execute(f"SELECT id,size_bytes FROM {table} WHERE object_key=%s", (key,)).fetchone()
    if not row or size is not None and row["size_bytes"] != size:
        return None
    c.execute(
        f"""UPDATE {table} SET uploaded_at=now(),analysis_status='QUEUED'
     WHERE id=%s AND uploaded_at IS NULL""",
        (row["id"],),
    )
    c.execute(
        f"INSERT INTO analysis_job({target},kind) VALUES(%s,'INITIAL') ON CONFLICT DO NOTHING", (row["id"],)
    )
    return c.execute(
        f"SELECT id FROM analysis_job WHERE {target}=%s AND kind='INITIAL'", (row["id"],)
    ).fetchone()["id"]


def reanalyze(c, pid, user):
    p = c.execute("SELECT * FROM odometer_photo WHERE id=%s FOR UPDATE", (pid,)).fetchone()
    if not p:
        raise not_found()
    if (
        not p["ai_decided_at"]
        or c.execute(
            "SELECT 1 FROM analysis_job WHERE photo_id=%s AND status IN ('QUEUED','RUNNING')", (pid,)
        ).fetchone()
    ):
        raise ApiError(409, "ANALYSIS_BUSY", "사진을 판독 중입니다")
    job = c.execute(
        "INSERT INTO analysis_job(photo_id,kind) VALUES(%s,'REANALYZE') RETURNING id", (pid,)
    ).fetchone()
    trips.log(c, user, p["trip_id"], "photo.reanalyze", None, {"photo_id": pid, "job_id": job["id"]})
    return job["id"]


def attempts(c, pid):
    return c.execute(
        """SELECT a.id,a.created_at,j.kind,a.engine,a.model,a.outcome,a.reason,a.value_km,a.latency_ms,a.cost_usd::float
    FROM analysis_attempt a JOIN analysis_job j ON j.id=a.job_id WHERE a.photo_id=%s ORDER BY a.id""",
        (pid,),
    ).fetchall()


TARGET = """SELECT j.*,coalesce(p.trip_id,f.trip_id) trip_id,coalesce(p.object_key,f.object_key) object_key,
coalesce(p.sha256,f.sha256) sha256,p.phase,p.is_current FROM analysis_job j
LEFT JOIN odometer_photo p ON p.id=j.photo_id LEFT JOIN refuel f ON f.id=j.refuel_id WHERE j.id=%s"""


def claim(job_id, dlq=False):
    with transaction() as c:
        job = c.execute(TARGET, (job_id,)).fetchone()
        if not job:
            return None
        if dlq:
            trips.lock(c, job["trip_id"])
        token = c.execute(
            """UPDATE analysis_job SET status='RUNNING',run_token=gen_random_uuid(),
        lease_until=now()+interval '300 seconds' WHERE id=%s AND (status='QUEUED' OR
        (status='RUNNING' AND lease_until<=now())) RETURNING run_token""",
            (job_id,),
        ).fetchone()
        if not token:
            return None
        job.update(token)
        if dlq:
            finish(c, job_id, job["run_token"], None)
            return None
        if job["kind"] == "INITIAL":
            table = "odometer_photo" if job["photo_id"] else "refuel"
            c.execute(
                f"UPDATE {table} SET analysis_status='ANALYZING' WHERE id=%s",
                (job["photo_id"] or job["refuel_id"],),
            )
        t = c.execute("SELECT * FROM trip WHERE id=%s", (job["trip_id"],)).fetchone()
        job["previous"] = t["departure_odo_km"] if job["phase"] == "ARRIVAL" else None
        if not job["previous"]:
            prev = c.execute(
                """SELECT coalesce(arrival_odo_km,departure_odo_km) km FROM trip
            WHERE vehicle_id=%s AND status!='CANCELLED' AND (started_at,created_at,id)<(%s,%s,%s)
            AND coalesce(arrival_odo_km,departure_odo_km) IS NOT NULL ORDER BY started_at DESC,created_at DESC,id DESC LIMIT 1""",
                (t["vehicle_id"], t["started_at"], t["created_at"], t["id"]),
            ).fetchone()
            job["previous"] = prev["km"] if prev else None
        job["limit"] = distance_limit(t, trips.daily_limit(c))
        return job


def complete_job(job_id, run_token, result, crop_key=None):
    with transaction() as c:
        return finish(c, job_id, run_token, result, crop_key=crop_key)


def finish(c, jid, token, result, crop_key=None):
    target = c.execute(TARGET, (jid,)).fetchone()
    if not target:
        return False
    t = trips.lock(c, target["trip_id"])
    j = c.execute(TARGET, (jid,)).fetchone()
    km = getattr(result, "value_km", None) or None
    if not c.execute(
        """UPDATE analysis_job SET status=%s,result_km=%s,finished_at=clock_timestamp(),lease_until=NULL
    WHERE id=%s AND status='RUNNING' AND run_token=%s RETURNING id""",
        ("DONE" if result else "FAILED", km, jid, token),
    ).fetchone():
        return False
    for a in result.attempts if result else []:
        c.execute(
            """INSERT INTO analysis_attempt(job_id,photo_id,refuel_id,engine,model,outcome,reason,value_km,raw,latency_ms,cost_usd)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                jid,
                j["photo_id"],
                j["refuel_id"],
                a.engine,
                a.model,
                a.outcome,
                a.reason,
                a.value_km or None,
                Jsonb(a.raw),
                a.latency_ms,
                a.cost_usd,
            ),
        )
    if j["photo_id"] and crop_key:
        c.execute("UPDATE odometer_photo SET crop_key=%s WHERE id=%s", (crop_key, j["photo_id"]))
    if j["kind"] != "INITIAL":
        return True
    status = result.status if result else "NEEDS_CHECK"
    reason = result.check_reason if result else "SYSTEM_ERROR"
    after = {"analysis_status": status, "check_reason": reason}
    if j["photo_id"]:
        if not km and status == "RECOGNIZED":
            status, reason = "NEEDS_CHECK", "UNREADABLE"
            after.update(analysis_status=status, check_reason=reason)
        captured = result.captured_at if result else None
        if captured and not captured.tzinfo:
            captured = captured.replace(tzinfo=SEOUL)
        c.execute(
            """UPDATE odometer_photo SET analysis_status=%s,check_reason=%s,ai_value_km=%s,
        ai_engine=%s,captured_at=%s,ai_decided_at=now() WHERE id=%s AND ai_decided_at IS NULL""",
            (status, reason, km, result.engine if result else None, captured, j["photo_id"]),
        )
        after.update(photo_id=j["photo_id"], ai_value_km=km)
        prefix = j["phase"].lower() + "_odo_"
        if j["is_current"] and t["status"] != "CANCELLED":
            if status == "RECOGNIZED" and t[prefix + "km"] is None:
                fields = {prefix + "km": km, prefix + "source": "AI"}
                trips.update_fields(c, "trip", "id", t["id"], fields)
                after.update(fields)
            trips.refresh(c, t["id"])
    else:
        liters = result.liters if result else None
        amount = result.amount if result else None
        saved = c.execute(
            """UPDATE refuel SET analysis_status=%s,check_reason=%s,ai_liters=%s,ai_amount=%s,
        ai_card_last4=%s,ai_decided_at=now() WHERE id=%s AND ai_decided_at IS NULL RETURNING id""",
            (status, reason, liters, amount, result.card_last4 if result else None, j["refuel_id"]),
        ).fetchone()
        if saved and status == "RECOGNIZED" and t["status"] != "CANCELLED":
            c.execute(
                """UPDATE refuel SET liters=coalesce(liters,%s),amount=coalesce(amount,%s) WHERE id=%s""",
                (liters, amount, j["refuel_id"]),
            )
        after.update(refuel_id=j["refuel_id"], ai_liters=liters, ai_amount=amount)
    record(
        c,
        actor_type="AI",
        actor_id=None,
        action="analysis.complete",
        entity="trip",
        entity_id=t["id"],
        after=after,
    )
    return True


def recover(c, ids):
    if not ids:
        return []
    rows = c.execute(
        """SELECT j.id FROM analysis_job j LEFT JOIN odometer_photo p ON p.id=j.photo_id
    LEFT JOIN refuel f ON f.id=j.refuel_id WHERE coalesce(p.trip_id,f.trip_id)=ANY(%s)
    AND ((j.status='RUNNING' AND j.lease_until<=now()) OR (j.status='QUEUED' AND j.created_at<now()-interval '60 seconds'))
    AND (j.lease_until IS NULL OR j.lease_until<=now()) FOR UPDATE OF j SKIP LOCKED""",
        (ids,),
    ).fetchall()
    jobs = [r["id"] for r in rows]
    if jobs:
        c.execute(
            """UPDATE analysis_job SET status='QUEUED',run_token=NULL,lease_until=now()+interval '60 seconds' WHERE id=ANY(%s)""",
            (jobs,),
        )
    return jobs


def recover_uploads(c, tid):
    from app.adapters import get_storage

    pending = c.execute(
        """
    SELECT object_key,size_bytes FROM odometer_photo WHERE trip_id=%s AND is_current
      AND uploaded_at IS NULL AND created_at<now()-interval '60 seconds'
    UNION ALL
    SELECT object_key,size_bytes FROM refuel WHERE trip_id=%s AND deleted_at IS NULL
      AND object_key IS NOT NULL AND uploaded_at IS NULL AND created_at<now()-interval '60 seconds'
    """,
        (tid, tid),
    ).fetchall()
    return [
        uploaded(c, p["object_key"])
        for p in pending
        if get_storage().head(p["object_key"]) == p["size_bytes"]
    ]
