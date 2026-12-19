"""로컬 LLM이 BizDrive를 쓰게 하는 MCP 서버(stdio). REST API만 호출하며, 이 서버가 없어도 서비스는 그대로 동작한다.

환경변수
  BIZDRIVE_API_URL   기본 http://localhost:8000
  BIZDRIVE_EMPLOYEE  사용할 직원 이름 (필수)
  BIZDRIVE_ROLE      EMPLOYEE(기본) 또는 ADMIN

관리자 확인, 삭제, 설정 변경은 일부러 제공하지 않는다.
"""
import os
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("bizdrive", instructions="시각은 2026-12-20T09:00:00+09:00처럼 오프셋을 붙인다. 예약을 만들거나 "
                                         "취소하기 전에 차량, 시간, 목적을 사용자에게 확인한다. 거리 null은 0이 아니라 아직 모른다는 뜻이다.")
_client = httpx.Client(base_url=os.environ.get("BIZDRIVE_API_URL", "http://localhost:8000"),
                       timeout=35, transport=httpx.HTTPTransport(retries=2))


def _login() -> None:
    name = os.environ["BIZDRIVE_EMPLOYEE"]
    people = _client.get("/v1/employees", params={"q": name}).raise_for_status().json()
    match = [p for p in people if p["name"] == name]
    if len(match) != 1:
        raise RuntimeError(f"직원 '{name}'을(를) 한 명으로 정할 수 없습니다")
    body = {"role": os.environ.get("BIZDRIVE_ROLE", "EMPLOYEE"), "employee_id": match[0]["id"], "client": "mcp"}
    token = _client.post("/v1/session", json=body).raise_for_status().json()["token"]
    _client.headers["Authorization"] = f"Bearer {token}"


def _call(method: str, path: str, **kwargs: Any) -> Any:
    if "Authorization" not in _client.headers:
        _login()
    response = _client.request(method, path, **kwargs)
    if response.status_code == 401:
        _login()
        response = _client.request(method, path, **kwargs)
    if response.status_code >= 400:  # 오류도 LLM이 읽고 다음 행동을 정할 수 있게 그대로 돌려준다
        return {"error": response.json()}
    return response.json()


def _params(**values: Any) -> dict[str, Any]:
    return {key.rstrip("_"): value for key, value in values.items() if value is not None}


def _trip_summary(t: dict[str, Any]) -> dict[str, Any]:
    return {"id": t["id"], "vehicle": f'{t["vehicle"]["plate_no"]} {t["vehicle"]["model"]}', "employee": t["employee"]["name"],
            "started_at": t["started_at"], "ended_at": t["ended_at"], "origin": t["origin"], "destination": t["destination"],
            "distance_km": t["distance_km"], "status": t["status"], "review_status": t["review_status"],
            "issues": [i["message"] for i in t["issues"]]}


@mcp.tool()
def check_availability(from_: str, to: str) -> Any:
    """주어진 시간에 쓸 수 있는 법인차량과, 이미 예약된 차량의 예약자를 본다."""
    return _call("GET", "/v1/vehicles/availability", params={"from": from_, "to": to})


@mcp.tool()
def list_reservations(from_: str, to: str, mine: bool = False) -> Any:
    """기간 안의 차량 예약 목록."""
    return _call("GET", "/v1/reservations", params={"from": from_, "to": to, "mine": mine})


@mcp.tool()
def create_reservation(vehicle_id: str, starts_at: str, ends_at: str, purpose: str | None = None) -> Any:
    """법인차량을 예약한다. 겹치면 error에 기존 예약자와 그 시간에 빈 차량이 들어 있다."""
    return _call("POST", "/v1/reservations",
                 json={"vehicle_id": vehicle_id, "starts_at": starts_at, "ends_at": ends_at, "purpose": purpose})


@mcp.tool()
def cancel_reservation(reservation_id: str, version: int, reason: str | None = None) -> Any:
    """예약을 취소한다. version은 list_reservations에서 본 값이다. 관리자는 reason이 필요하다."""
    return _call("POST", f"/v1/reservations/{reservation_id}/cancel", json={"version": version, "reason": reason})


@mcp.tool()
def list_trips(from_: str | None = None, to: str | None = None, vehicle_kind: str | None = None,
               review_status: str | None = None, page: int = 1) -> Any:
    """운행 기록. 날짜는 YYYY-MM-DD, vehicle_kind는 CORPORATE/PERSONAL, review_status는 UNCONFIRMED/CONFIRMED."""
    body = _call("GET", "/v1/trips", params=_params(from_=from_, to=to, vehicle_kind=vehicle_kind,
                                                    review_status=review_status, page=page))
    return body if "error" in body else {"total": body["total"], "trips": [_trip_summary(t) for t in body["items"]]}


@mcp.tool()
def list_trips_needing_attention() -> Any:
    """경고가 남아 있는 미확인 운행."""
    body = _call("GET", "/v1/trips", params={"review_status": "UNCONFIRMED", "sort": "needs_attention", "page_size": 50})
    return body if "error" in body else [_trip_summary(t) for t in body["items"] if t["issues"]]


@mcp.tool()
def vehicle_stats(from_: str, to: str) -> Any:
    """법인차량 운영 현황(확인된 기록만). 관리자 역할에서만 된다. 날짜는 YYYY-MM-DD."""
    return _call("GET", "/v1/admin/stats", params={"from": from_, "to": to})


@mcp.tool()
def maintenance_status() -> Any:
    """엔진오일·타이어 교체 시기. 관리자 역할에서만 된다."""
    return _call("GET", "/v1/admin/maintenance")


if __name__ == "__main__":
    mcp.run()
