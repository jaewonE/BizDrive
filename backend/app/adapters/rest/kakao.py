"""카카오 로컬·모빌리티 길찾기 API로 출발지·경유지·도착지 편도 거리를 구한다."""
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import get_settings

LOCAL_URL = "https://dapi.kakao.com/v2/local/search"
NAVI_URL = "https://apis-navi.kakaomobility.com/v1/directions"
TIMEOUT_S = 8.0
MAX_QUERY_LEN = 200
MAX_WAYPOINTS = 5


class KakaoError(Exception):
    """화면에 그대로 보여 줄 수 있는 짧은 한국어 오류."""


@dataclass(frozen=True)
class Point:
    label: str
    x: str
    y: str


@dataclass(frozen=True)
class RouteEstimate:
    route_km: float
    origin_label: str
    destination_label: str


class KakaoClient:
    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(
            transport=transport,
            timeout=httpx.Timeout(TIMEOUT_S),
            headers={"Authorization": f"KakaoAK {api_key}"},
        )

    def _get(self, url: str, params: dict[str, str | int]) -> dict[str, Any]:
        try:
            r = self._http.get(url, params=params)
        except httpx.TimeoutException:
            raise KakaoError("카카오 서버 응답이 늦습니다") from None
        except httpx.HTTPError:
            raise KakaoError("카카오 서버에 연결할 수 없습니다") from None
        if r.status_code in (401, 403):
            raise KakaoError("카카오 API 사용 권한이 없습니다")
        if r.status_code == 429:
            raise KakaoError("카카오 API 호출 한도를 넘었습니다")
        if r.status_code != 200:
            raise KakaoError(f"카카오 API 오류 (HTTP {r.status_code})")
        try:
            data = r.json()
        except ValueError:
            raise KakaoError("카카오 API 응답을 해석할 수 없습니다") from None
        if not isinstance(data, dict):
            raise KakaoError("카카오 API 응답 형식이 올바르지 않습니다")
        return data

    def geocode(self, text: str) -> Point:
        q = text.strip()
        if not q:
            raise KakaoError("주소가 비어 있습니다")
        if len(q) > MAX_QUERY_LEN:
            raise KakaoError(f"주소는 {MAX_QUERY_LEN}자 이하여야 합니다")
        for endpoint in ("address.json", "keyword.json"):
            data = self._get(f"{LOCAL_URL}/{endpoint}", {"query": q, "size": 1})
            docs = data.get("documents") or []
            if not docs:
                continue
            d = docs[0]
            try:
                x, y = str(d["x"]), str(d["y"])
                float(x)
                float(y)
            except (KeyError, ValueError, TypeError):
                raise KakaoError(f"좌표를 해석할 수 없습니다: {q}") from None
            if endpoint == "address.json":
                label = d.get("address_name") or q
            else:
                name = d.get("place_name") or q
                addr = d.get("road_address_name") or d.get("address_name") or ""
                label = f"{name} ({addr})" if addr else name
            return Point(label=label, x=x, y=y)
        raise KakaoError(f"주소를 찾지 못했습니다: {q}")

    def estimate(self, origin: str, destination: str, waypoints: Sequence[str] = ()) -> RouteEstimate:
        wps = [w.strip() for w in waypoints if isinstance(w, str) and w.strip()]
        if len(wps) > MAX_WAYPOINTS:
            raise KakaoError(f"경유지는 최대 {MAX_WAYPOINTS}개까지 지원합니다")
        o = self.geocode(origin)
        wp_points = [self.geocode(w) for w in wps]
        d = self.geocode(destination)
        params: dict[str, str | int] = {
            "origin": f"{o.x},{o.y}",
            "destination": f"{d.x},{d.y}",
            "priority": "RECOMMEND",
            "summary": "true",
        }
        if wp_points:
            params["waypoints"] = "|".join(f"{p.x},{p.y}" for p in wp_points)
        data = self._get(NAVI_URL, params)
        routes = data.get("routes") or []
        if not routes:
            raise KakaoError("경로 결과가 비어 있습니다")
        route = routes[0]
        if route.get("result_code") != 0:
            msg = route.get("result_msg") or "알 수 없는 사유"
            raise KakaoError(f"경로를 찾지 못했습니다: {msg}")
        summary = route.get("summary") or {}
        try:
            meters = int(summary["distance"])
        except (KeyError, ValueError, TypeError):
            raise KakaoError("경로 응답에 거리 정보가 없습니다") from None
        return RouteEstimate(
            route_km=round(meters / 1000.0, 1),
            origin_label=o.label,
            destination_label=d.label,
        )


_UNSET = object()
_override: Any = _UNSET
_cached_key: str | None = None
_cached_client: KakaoClient | None = None


def get_client() -> KakaoClient | None:
    """KAKAO_REST_API_KEY가 비면 None."""
    global _cached_key, _cached_client
    if _override is not _UNSET:
        return _override
    key = get_settings().kakao_rest_api_key.strip()
    if not key:
        return None
    if _cached_key != key or _cached_client is None:
        _cached_key = key
        _cached_client = KakaoClient(key)
    return _cached_client


def set_client(client: KakaoClient | None | object = _UNSET) -> None:
    """시험용. 인자 없이 부르면 설정에서 다시 만든다."""
    global _override
    _override = client
