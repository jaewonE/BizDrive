"""실제 사진으로 전체 흐름을 확인한다. 로컬 서버에서 쓴다.

uv run python scripts/e2e.py --api http://localhost:8000 --photos ../private/photos [--truth ../eval/ground_truth.csv]
도착 사진이 없으므로 출발 사진에 바이트를 덧붙인 사본을 도착으로 올리고, 도착값은 직원이 +128km로 고친다.
"""
import argparse
import csv
import hashlib
import io
import re
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
from openpyxl import load_workbook

TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


class Api:
    def __init__(self, base: str) -> None:
        self.http, self.headers = httpx.Client(base_url=base, timeout=60), {}

    def __call__(self, method: str, path: str, expect: int | tuple[int, ...] = (200, 201, 202), **kw):
        for _ in range(20):
            r = self.http.request(method, path, headers=self.headers, **kw)
            if r.status_code != 503:
                break
            time.sleep(3)
        assert r.status_code in ((expect,) if isinstance(expect, int) else expect), f"{method} {path} {r.status_code} {r.text[:300]}"
        return r

    def login(self, role: str, employee_id: str) -> None:
        self.headers = {"Authorization": "Bearer " + self("POST", "/v1/session", json={"role": role, "employee_id": employee_id}).json()["token"]}


def describe(body: bytes, suffix: str) -> dict:
    return {"id": str(uuid.uuid4()), "content_type": TYPES[suffix], "size": len(body), "sha256": hashlib.sha256(body).hexdigest()}


def upload(target: dict | None, body: bytes) -> None:
    if target:
        assert httpx.put(target["url"], headers=target["headers"], content=body, timeout=60).status_code in (200, 412)


def wait_reading(api: Api, trip_id: str, phase: str, limit: float = 150) -> dict:
    deadline = time.time() + limit
    while time.time() < deadline:
        trip = api("GET", f"/v1/trips/{trip_id}").json()
        photo = next(p for p in trip["photos"] if p["phase"] == phase and p["is_current"])
        if photo["analysis_status"] in ("RECOGNIZED", "NEEDS_CHECK"):
            return trip
        time.sleep(0.7)
    raise TimeoutError(f"{trip_id} {phase} {photo['analysis_status']}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--photos", type=Path, required=True)
    ap.add_argument("--truth", type=Path)
    ap.add_argument("--limit", type=int, default=99)
    ap.add_argument("--project", default="구축", help="프로젝트 검색어")
    args = ap.parse_args()
    number = lambda p: int(re.search(r"(\d+)-1", p.name).group(1))
    truth = {}
    if args.truth:
        for row in csv.reader(args.truth.open()):
            if len(row) >= 2 and row[-1].strip().isdigit():
                truth[int(re.search(r"\d+", row[0]).group())] = int(row[-1])
    api = Api(args.api)
    people = api("GET", "/v1/employees").json()
    api.login("EMPLOYEE", people[0]["id"])
    vehicles = api("GET", "/v1/vehicles", params={"kind": "CORPORATE"}).json()
    trips, correct, wrong, unread, times = [], 0, 0, 0, []
    for path in sorted((p for p in args.photos.iterdir() if p.suffix.lower() in TYPES), key=number)[:args.limit]:
        n, body, suffix = number(path), path.read_bytes(), path.suffix.lower()
        trip_id, started = str(uuid.uuid4()), time.time()
        made = api("POST", "/v1/trips", json={"id": trip_id, "vehicle_id": vehicles[n % len(vehicles)]["id"], "started_at": datetime.now(UTC).isoformat(),
                                              "photo": describe(body, suffix)}).json()
        saved = time.time() - started
        upload(made["upload"], body)
        trip = wait_reading(api, trip_id, "DEPARTURE")
        total = time.time() - started
        photo = trip["photos"][0]
        value, want = photo["ai_value_km"], truth.get(n)
        correct += value is not None and value == want
        wrong += photo["analysis_status"] == "RECOGNIZED" and want is not None and value != want
        unread += photo["analysis_status"] == "NEEDS_CHECK"
        times.append(total)
        print(f"#{n:2d} {photo['analysis_status']:11} {value} (정답 {want}) {photo['ai_engine']} 등록 {saved:.1f}s 판독까지 {total:.1f}s")
        trips.append((trip, body, suffix, want or 10000 * n))
    print(f"정답 {correct} 오답 {wrong} 확인필요 {unread} / {len(trips)}, 판독까지 중앙값 {sorted(times)[len(times) // 2]:.1f}s 최대 {max(times):.1f}s")

    trip, body, suffix, odo = trips[0]
    tid, project = trip["id"], next(iter(api("GET", "/v1/projects", params={"q": args.project}).json()), None)
    trip = api("PATCH", f"/v1/trips/{tid}", json={"version": trip["version"], "origin": "용인", "destination": "아산", "project_id": project and project["id"],
                                                  "departure_odo_km": odo}).json()
    end = describe(body + b"\0", suffix)
    done = api("POST", f"/v1/trips/{tid}/arrival", json={"version": trip["version"], "photo": end, "ended_at": datetime.now(UTC).isoformat()}).json()
    upload(done["upload"], body + b"\0")
    trip = wait_reading(api, tid, "ARRIVAL")
    trip = api("PATCH", f"/v1/trips/{tid}", json={"version": trip["version"], "arrival_odo_km": odo - 100}).json()
    assert trip["distance_km"] is None and "ODO_REGRESSION" in {i["code"] for i in trip["issues"]}
    admin = people[0]
    api.login("ADMIN", admin["id"])
    api("POST", f"/v1/trips/{tid}/review", expect=422, json={"action": "CONFIRM", "version": trip["version"]})
    trip = api("PATCH", f"/v1/trips/{tid}", json={"version": trip["version"], "arrival_odo_km": odo + 128}).json()
    trip = api("POST", f"/v1/trips/{tid}/review", json={"action": "CONFIRM", "version": trip["version"]}).json()
    assert trip["review_status"] == "CONFIRMED" and trip["distance_km"] == 128
    print("역전 차단 → 수정 → 확인 OK, 경고", [i["code"] for i in trip["issues"]])
    day = trip["started_at"][:10]
    book = api("GET", "/v1/exports/corporate-log", params={"vehicle_id": trip["vehicle"]["id"], "from": "2026-12-01", "to": "2026-12-31"})
    sheet = load_workbook(io.BytesIO(book.content)).worksheets[0]
    assert 128 in [sheet.cell(r, 9).value for r in range(5, 32)], day
    print("법인 엑셀 OK", len(book.content), "bytes")

    api.login("EMPLOYEE", people[1]["id"])
    car = api("POST", "/v1/vehicles", json={"kind": "PERSONAL", "plate_no": f"11나{int(time.time()) % 10000:04d}", "model": "K3"}).json()
    tid = str(uuid.uuid4())
    made = api("POST", "/v1/trips", json={"id": tid, "vehicle_id": car["id"], "started_at": datetime.now(UTC).isoformat(), "photo": describe(body, suffix)}).json()
    upload(made["upload"], body)
    wait_reading(api, tid, "DEPARTURE")
    version = api("GET", f"/v1/trips/{tid}").json()["version"]
    done = api("POST", f"/v1/trips/{tid}/arrival", json={"version": version, "photo": describe(body + b"\1", suffix), "ended_at": datetime.now(UTC).isoformat()}).json()
    upload(done["upload"], body + b"\1")
    trip = wait_reading(api, tid, "ARRIVAL")
    trip = api("PATCH", f"/v1/trips/{tid}", json={"version": trip["version"], "departure_odo_km": 25086, "arrival_odo_km": 25214, "origin": "용인", "destination": "오창"}).json()
    trip = api("PATCH", f"/v1/trips/{tid}/expense", json={"version": trip["version"], "fuel_cost": 24320, "toll": 5000, "work_type": "외근"}).json()
    book = api("GET", "/v1/exports/personal-expense", params={"month": day[:7]})
    sheet = load_workbook(io.BytesIO(book.content), data_only=True).worksheets[0]
    assert (128, 24320, 5000, 29320) in [tuple(sheet.cell(r, c).value for c in (9, 10, 11, 16)) for r in range(10, 81)]
    print("개인 엑셀 OK: 128km, 24,320 + 5,000 = 29,320")


if __name__ == "__main__":
    main()
