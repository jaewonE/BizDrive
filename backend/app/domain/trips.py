from zoneinfo import ZoneInfo

SEOUL = ZoneInfo("Asia/Seoul")
DEFAULT_ROUTE_TOLERANCE_KM = 50

ROUTE_MESSAGES = {
    "WARNING": "계기판 거리 {distance_km:,}km와 지도 거리 {route_km:,}km(왕복 {round_km:,}km)의 차이가 허용 범위 {tolerance_km:,}km를 넘습니다",
    "WARNING_SAME": "계기판 거리 {distance_km:,}km와 지도 거리 {route_km:,}km의 차이가 허용 범위 {tolerance_km:,}km를 넘습니다",
    "LEGACY": "계기판 거리 {distance_km:,}km가 지도 거리 {route_km:,}km보다 지나치게 깁니다. 계기판 값을 확인하세요",
    "INFO": "계기판 거리 {distance_km:,}km, 지도 편도 {route_km:,}km입니다. 왕복이면 정상입니다",
}

MESSAGES = {
    "ODO_REGRESSION": "도착이 출발보다 {difference:,}km 작습니다. 사진 순서를 확인하세요",
    "TIME_REVERSED": "도착 시간이 출발보다 빠릅니다",
    "READING_FAILED": "계기판을 읽지 못했습니다. 직접 입력하거나 다시 찍으세요",
    "DISTANCE_EXCEEDED": "거리가 {distance_km:,}km입니다. 첫 자리를 확인하세요",
    "ODO_GAP": "직전 도착 {previous_km:,}km, 이번 출발 {departure_km:,}km",
    "ZERO_DISTANCE": "이동거리가 0km입니다",
    "PHOTO_DUPLICATE": "같은 사진이 이미 있습니다",
    "TRIP_DUPLICATE": "같은 운행이 이미 있습니다",
    "OPEN_TRIP_EXISTS": "이 차의 이전 운행이 끝나지 않았습니다",
    "AI_CORRECTED": "AI {ai_km:,}km → 최종 {final_km:,}km",
    "ROUTE_DISTANCE_MISMATCH": ROUTE_MESSAGES["WARNING"],
}


def format_issue(code: str, severity: str, details: dict) -> str:
    if code == "ROUTE_DISTANCE_MISMATCH":
        if severity == "INFO":
            template = ROUTE_MESSAGES["INFO"]
        elif "tolerance_km" not in details:
            template = ROUTE_MESSAGES["LEGACY"]
        else:
            template = ROUTE_MESSAGES["WARNING" if details.get("round_km") is not None else "WARNING_SAME"]
    else:
        template = MESSAGES[code]
    return template.format(**details)


def distance_limit(trip, daily):
    start = trip["started_at"].astimezone(SEOUL).date()
    end = (trip["ended_at"] or trip["started_at"]).astimezone(SEOUL).date()
    return daily * max(1, (end - start).days + 1)


def shown_km(x):
    return int(x) if float(x).is_integer() else round(x, 1)


def validate(t, daily, tolerance=DEFAULT_ROUTE_TOLERANCE_KM):
    issues = {}

    def add(code, severity="WARNING", **details):
        issues[code] = (severity, details)

    start, end, prev = t["departure_odo_km"], t["arrival_odo_km"], t["previous_km"]
    if start and end:
        if end < start:
            add("ODO_REGRESSION", "ERROR", difference=start - end)
        elif end == start:
            add("ZERO_DISTANCE")
        elif end - start > distance_limit(t, daily):
            add("DISTANCE_EXCEEDED", distance_km=end - start)
        if t["duplicate"]:
            add("TRIP_DUPLICATE")
    route_km = t.get("route_km")
    if start and end and end > start and route_km is not None:
        d = end - start
        r = float(route_km)
        origin = (t.get("origin") or "").strip()
        dest = (t.get("destination") or "").strip()
        round_trip = not (origin and origin == dest)
        off_one_way = abs(d - r)
        near = min(off_one_way, abs(d - 2 * r)) if round_trip else off_one_way
        if near > tolerance:
            add(
                "ROUTE_DISTANCE_MISMATCH",
                "WARNING",
                distance_km=d,
                route_km=shown_km(r),
                round_km=shown_km(2 * r) if round_trip else None,
                tolerance_km=tolerance,
            )
        elif round_trip and off_one_way > tolerance:
            add("ROUTE_DISTANCE_MISMATCH", "INFO", distance_km=d, route_km=shown_km(r))
    if t["ended_at"] and t["ended_at"] < t["started_at"]:
        add("TIME_REVERSED", "ERROR")
    if t["kind"] == "CORPORATE" and start and prev and start != prev:
        add("ODO_GAP", previous_km=prev, departure_km=start)
    if t["has_open"]:
        add("OPEN_TRIP_EXISTS")
    for p in t["photos"] or []:
        final = t[p["phase"].lower() + "_odo_km"]
        if p["duplicate"]:
            add("PHOTO_DUPLICATE")
        if p["status"] == "NEEDS_CHECK" and not final:
            add("READING_FAILED", "ERROR", phase=p["phase"])
        if final and p["ai"] and final != p["ai"]:
            add("AI_CORRECTED", "INFO", phase=p["phase"], ai_km=p["ai"], final_km=final)
    return issues


def missing(t):
    fields = ["origin", "destination", "project", "departure_odo_km"]
    if t["status"] == "COMPLETED":
        fields.append("arrival_odo_km")
    result = [k for k in fields if not t[k]]
    if t["vehicle"]["kind"] == "PERSONAL":
        result.extend(k for k in ("fuel_cost", "toll") if (t["expense"] or {}).get(k) is None)
    return result
