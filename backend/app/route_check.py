"""카카오 지도 거리 비동기 조회. 판독 워커와 분리된 전용 스레드 1개로 실행한다."""
import json
import logging
from concurrent.futures import Future, ThreadPoolExecutor
from uuid import UUID

from app.adapters.rest import kakao
from app.db import transaction
from app.store import routes, trips

log = logging.getLogger(__name__)
_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="route-check")


def run(trip_id) -> None:
    trip_id = trip_id if isinstance(trip_id, UUID) else UUID(str(trip_id))
    client = kakao.get_client()
    if client is None:
        return

    with transaction() as c:
        t = c.execute(
            "SELECT status, origin, waypoints, destination FROM trip WHERE id=%s", (trip_id,)
        ).fetchone()
        if not t or t["status"] == "CANCELLED":
            return
        pts = routes.normalize_points(t["origin"], t["waypoints"], t["destination"])
        if pts is None:
            return
        rk = json.dumps(pts, ensure_ascii=False)
        est = c.execute(
            "SELECT route_key, status FROM route_estimate WHERE trip_id=%s", (trip_id,)
        ).fetchone()
        if not est or est["route_key"] != rk or est["status"] != "PENDING":
            return

    # 외부 HTTP 호출은 DB 트랜잭션 밖에서 실행한다.
    try:
        origin, *waypoints, destination = pts
        res = client.estimate(origin, destination, waypoints)
    except kakao.KakaoError as e:
        status, route_km, origin_label, destination_label, message = (
            "FAILED",
            None,
            None,
            None,
            str(e),
        )
    except Exception:  # 어떤 예외도 PENDING에 남기지 않는다
        log.exception("route_check failed for trip %s", trip_id)
        status, route_km, origin_label, destination_label, message = (
            "FAILED",
            None,
            None,
            None,
            "지도 거리를 조회하지 못했습니다",
        )
    else:
        status, route_km, origin_label, destination_label, message = (
            "OK",
            res.route_km,
            res.origin_label,
            res.destination_label,
            None,
        )

    with transaction() as c:
        t = trips.lock(c, trip_id, optional=True)
        if not t or t["status"] == "CANCELLED":
            return
        routes.save_result(c, trip_id, rk, status, route_km, origin_label, destination_label, message)


def _safe_run(trip_id) -> None:
    try:
        run(trip_id)
    except Exception:
        log.exception("route_check background error for trip %s", trip_id)


def submit(trip_id) -> Future[None]:
    return _EXECUTOR.submit(_safe_run, trip_id)
