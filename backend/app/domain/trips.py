from zoneinfo import ZoneInfo

SEOUL = ZoneInfo("Asia/Seoul")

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
}


def distance_limit(trip, daily):
    start = trip["started_at"].astimezone(SEOUL).date()
    end = (trip["ended_at"] or trip["started_at"]).astimezone(SEOUL).date()
    return daily * max(1, (end - start).days + 1)


def validate(t, daily):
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
