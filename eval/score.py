"""private/photos의 계기판 사진을 판독해 채점한다. 게이트나 프롬프트를 바꿀 때마다 다시 돌린다.

사용: cd backend && uv run python ../eval/score.py [--no-vlm] [--photos 폴더] [--truth CSV]
--no-vlm은 terra를 부르지 않고 1차만 본다. 사진 파일명은 '<번호>-...'이어야 한다.
"""
import argparse
import csv
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.analysis import vlm
from app.analysis.odometer import analyze_odometer
from app.contracts import AnalysisContext


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", type=Path, default=ROOT / "private" / "photos")
    ap.add_argument("--truth", type=Path, default=ROOT / "eval" / "ground_truth.csv")
    ap.add_argument("--no-vlm", action="store_true")
    args = ap.parse_args()

    truth = {int(r["photo"]): int(r["odo_km"]) for r in csv.DictReader(args.truth.open())}
    if args.no_vlm:
        vlm.set_client(None)
    ctx = AnalysisContext(vlm_allowed=lambda: True)

    rows, times, cost = [], [], 0.0
    for f in sorted(args.photos.iterdir()):
        m = re.match(r"(\d+)-", f.name)
        if not m or int(m.group(1)) not in truth:
            continue
        n = int(m.group(1))
        t0 = time.monotonic()
        r = analyze_odometer(f.read_bytes(), ctx)
        times.append(time.monotonic() - t0)
        spent = sum(a.cost_usd for a in r.attempts)
        cost += spent
        vlm_used = r.attempts[0].outcome != "ACCEPTED"
        confusion = [
            a for a in r.attempts if a.engine == "VLM" and r.value_km is not None and r.value_km != truth[n]
            and r.value_km in [*a.raw.get("trip_candidates", []), *(o["value"] for o in a.raw.get("other_numbers", []))]
        ]
        rows.append((n, truth[n], r, vlm_used, bool(confusion)))
        print(f"{n:>3} 정답 {truth[n]:>7} 결과 {r.value_km!s:>7} {r.status:<11} {r.engine or '-':<7} "
              f"{r.check_reason or '':<16} 2차={'Y' if vlm_used else 'N'} {times[-1]:.1f}초 ${spent:.4f}")

    total = len(rows)
    if not total:
        print("채점할 사진이 없다")
        return 1
    exact = sum(r.value_km == t for _, t, r, _, _ in rows)
    right = sum(r.status == "RECOGNIZED" and r.value_km == t for _, t, r, _, _ in rows)
    silent = sum(r.status == "RECOGNIZED" and r.value_km != t for _, t, r, _, _ in rows)
    print(f"\n사진 {total}장 | 완전 일치 {exact} | 정답으로 확정 {right} | 조용한 오류 {silent} | "
          f"TRIP 혼동 {sum(c for *_, c in rows)} | 2차 전환 {sum(v for *_, v, _ in rows)}장")
    print(f"시간 중앙값 {statistics.median(times):.1f}초, 최대 {max(times):.1f}초 | 비용 합계 ${cost:.4f}, 건당 ${cost / total:.4f}")
    return 1 if silent else 0


if __name__ == "__main__":
    sys.exit(main())
