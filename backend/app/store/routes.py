"""운행 경로 예상 거리(route_estimate) 저장소."""
import json
from collections.abc import Sequence

from app.adapters.rest import kakao


def normalize_points(
    origin: str | None,
    waypoints: Sequence[str] | None,
    destination: str | None,
) -> list[str] | None:
    o = (origin or "").strip()
    d = (destination or "").strip()
    if not o or not d:
        return None
    wps = [w.strip() for w in (waypoints or []) if isinstance(w, str) and w.strip()]
    return [o, *wps, d]


def make_route_key(
    origin: str | None,
    waypoints: Sequence[str] | None,
    destination: str | None,
) -> str | None:
    pts = normalize_points(origin, waypoints, destination)
    return json.dumps(pts, ensure_ascii=False) if pts else None


def clear(c, trip_id) -> None:
    c.execute("DELETE FROM route_estimate WHERE trip_id=%s", (trip_id,))


def sync(
    c,
    trip_id,
    origin: str | None,
    waypoints: Sequence[str] | None,
    destination: str | None,
    status: str = "IN_PROGRESS",
) -> bool:
    """주소가 생기거나 바뀌면 PENDING으로 upsert하고 True를 돌려준다."""
    if kakao.get_client() is None:
        return False
    if status == "CANCELLED":
        clear(c, trip_id)
        return False
    rk = make_route_key(origin, waypoints, destination)
    if rk is None:
        clear(c, trip_id)
        return False
    row = c.execute("SELECT route_key FROM route_estimate WHERE trip_id=%s", (trip_id,)).fetchone()
    if row and row["route_key"] == rk:
        return False
    c.execute(
        """INSERT INTO route_estimate
           (trip_id, route_key, status, route_km, origin_label, destination_label, message, updated_at)
           VALUES (%s, %s, 'PENDING', NULL, NULL, NULL, NULL, now())
           ON CONFLICT (trip_id) DO UPDATE SET
             route_key = excluded.route_key,
             status = 'PENDING',
             route_km = NULL,
             origin_label = NULL,
             destination_label = NULL,
             message = NULL,
             updated_at = now()""",
        (trip_id, rk),
    )
    return True


def recover_pending(c, trip_id) -> bool:
    """60초 넘게 PENDING인 현재 경로가 있으면 updated_at을 갱신하고 True를 돌려준다."""
    if kakao.get_client() is None:
        return False
    t = c.execute(
        "SELECT status, origin, waypoints, destination FROM trip WHERE id=%s", (trip_id,)
    ).fetchone()
    if not t or t["status"] == "CANCELLED":
        return False
    rk = make_route_key(t["origin"], t["waypoints"], t["destination"])
    if rk is None:
        return False
    row = c.execute(
        """UPDATE route_estimate SET updated_at=now()
           WHERE trip_id=%s AND route_key=%s AND status='PENDING'
             AND updated_at < now() - interval '60 seconds'
           RETURNING trip_id""",
        (trip_id, rk),
    ).fetchone()
    return row is not None


def get_for_trip(c, trip: dict) -> dict | None:
    if kakao.get_client() is None or trip["status"] == "CANCELLED":
        return None
    rk = make_route_key(trip["origin"], trip["waypoints"], trip["destination"])
    if rk is None:
        return None
    row = c.execute(
        """SELECT route_key, status, route_km::float AS route_km,
                  origin_label, destination_label, message
           FROM route_estimate WHERE trip_id=%s""",
        (trip["id"],),
    ).fetchone()
    if not row or row["route_key"] != rk:
        return None
    return {
        "status": row["status"],
        "route_km": row["route_km"],
        "origin_label": row["origin_label"],
        "destination_label": row["destination_label"],
        "message": row["message"],
    }


def save_result(
    c,
    trip_id,
    expected_route_key: str,
    status: str,
    route_km: float | None = None,
    origin_label: str | None = None,
    destination_label: str | None = None,
    message: str | None = None,
) -> bool:
    """route_key가 그대로일 때만 결과를 저장하고 운행 경고를 갱신한다."""
    row = c.execute(
        """UPDATE route_estimate
           SET status=%s, route_km=%s, origin_label=%s, destination_label=%s, message=%s, updated_at=now()
           WHERE trip_id=%s AND route_key=%s
           RETURNING trip_id""",
        (status, route_km, origin_label, destination_label, message, trip_id, expected_route_key),
    ).fetchone()
    if not row:
        return False
    from app.store import trips

    trips.refresh(c, trip_id)
    return True
