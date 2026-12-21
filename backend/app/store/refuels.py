from app.adapters import get_storage
from app.errors import not_found
from app.store import trips


def list_for_trip(c, tid):
    rows = c.execute(
        """SELECT f.id,f.trip_id,t.version trip_version,f.liters::float,f.amount,f.card_type,f.analysis_status,
    f.check_reason,f.ai_liters::float,f.ai_amount,f.ai_card_last4,CASE WHEN cc.last4 IS NOT NULL THEN 'CORPORATE' END suggested_card_type,
    CASE WHEN f.uploaded_at IS NOT NULL THEN f.object_key END receipt_url
    FROM refuel f JOIN trip t ON t.id=f.trip_id LEFT JOIN corporate_card cc ON cc.last4=f.ai_card_last4
    WHERE f.trip_id=%s AND f.deleted_at IS NULL ORDER BY f.created_at,f.id""",
        (tid,),
    ).fetchall()
    for row in rows:
        if row["receipt_url"]:
            row["receipt_url"] = get_storage().presign_get(row["receipt_url"])
    return rows


def one(c, tid, rid):
    return next(r for r in list_for_trip(c, tid) if r["id"] == rid)


def create(c, user, tid, b):
    t = trips.lock(c, tid, user)
    p = b.receipt
    if p and p.id != b.id:
        raise trips.invalid()
    row = c.execute("SELECT * FROM refuel WHERE id=%s", (b.id,)).fetchone()
    if row:
        if (
            row["trip_id"] != tid
            or row["deleted_at"]
            or row["sha256"] != (p.sha256 if p else None)
            or row["size_bytes"] != (p.size if p else None)
        ):
            raise trips.reused()
        return row, 200
    trips.writable(t, user, b.version)
    row = c.execute(
        """INSERT INTO refuel(id,trip_id,liters,amount,card_type,object_key,content_type,size_bytes,sha256,analysis_status)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING *,true AS fresh""",
        (
            b.id,
            tid,
            b.liters,
            b.amount,
            b.card_type,
            trips.key_for(p, "receipts") if p else None,
            p.content_type if p else None,
            p.size if p else None,
            p.sha256 if p else None,
            "AWAITING_UPLOAD" if p else None,
        ),
    ).fetchone()
    if not row:
        raise trips.reused()
    trips.change(c, t, user, "refuel.create", after=b.model_dump(exclude={"version", "receipt"}))
    return row, 201


def edit(c, user, rid, version, values=None):
    row = c.execute("SELECT trip_id FROM refuel WHERE id=%s", (rid,)).fetchone()
    if not row:
        raise not_found()
    tid = row["trip_id"]
    t = trips.lock(c, tid, user)
    trips.writable(t, user, version)
    old = c.execute("SELECT * FROM refuel WHERE id=%s AND deleted_at IS NULL", (rid,)).fetchone()
    if not old:
        raise not_found()
    if values is None:
        c.execute("UPDATE refuel SET deleted_at=now() WHERE id=%s", (rid,))
        trips.change(
            c,
            t,
            user,
            "refuel.delete",
            before={k: old[k] for k in ("id", "liters", "amount", "card_type")},
            after={"id": rid, "deleted": True},
        )
        return trips.detail(c, tid)
    trips.update_fields(c, "refuel", "id", rid, values)
    trips.change(c, t, user, "refuel.update", before={k: old[k] for k in values}, after={"id": rid, **values})
    return one(c, tid, rid)
