"""계기판 1차 게이트. 모두 만족해야 채택하고, 아니면 VLM으로 넘긴다.

 - 정수 4~6자리 + km 후보가 1개
 - 같은 글자나 가까운 곳에 TRIP·주행 가능 거리 표식이 없다 (자릿수보다 먼저 본다)
 - ODO 라벨이 있거나 10,000 이상
 - 후보 영역을 잘라 확대해 다시 읽은 값이 같다
 - 직전 ODO가 있으면 그 값 이상이고 차이가 상한 이하
"""
import re
from dataclasses import dataclass

import numpy as np
from PIL import Image

from app.analysis.ocr import OcrEngine, OcrItem

_PAT = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{4,6})(?![\d.,])\s*km(?![/a-z])", re.IGNORECASE)
_LABEL = re.compile(r"odo|total|총\s*주행|누적", re.IGNORECASE)
_NEG = re.compile(r"trip|range|dte|구간|주행\s*가능|잔여|평균|avg", re.IGNORECASE)


@dataclass(frozen=True)
class GateResult:
    value: int | None
    why: str
    candidates: frozenset[int]  # 1차가 본 후보 전부. VLM 판정의 ENGINES_DISAGREE가 쓴다
    box: tuple[float, float, float, float] | None = None


def _box(item: OcrItem) -> np.ndarray:
    return np.array(item.box, float)


def candidates(items: list[OcrItem], threshold: float = 0.9) -> list[tuple[int, OcrItem]]:
    return [
        (int(m.replace(",", "")), it) for it in items if it.score >= threshold for m in _PAT.findall(it.text)
    ]


def decide(
    image: np.ndarray,
    items: list[OcrItem],
    engine: OcrEngine,
    previous_odo_km: int | None = None,
    max_distance_km: int = 1000,
) -> GateResult:
    found = candidates(items)
    vals = frozenset(v for v, _ in found)
    if len(vals) != 1:
        return GateResult(None, f"candidates={sorted(vals)}", vals)
    v, item = found[0]
    if v <= 0:
        return GateResult(None, "zero", vals)
    b = _box(item)
    h = float(np.ptp(b[:, 1]))
    x0, y0 = b.min(0)
    x1, y1 = b.max(0)

    def near(rx: re.Pattern[str]) -> bool:
        if rx.search(item.text):
            return True
        for o in items:
            if not rx.search(o.text):
                continue
            ob = _box(o)
            if abs(ob[:, 1].mean() - b[:, 1].mean()) < 3 * h and abs(ob[:, 0].mean() - b[:, 0].mean()) < 6 * h:
                return True
        return False

    if near(_NEG):
        return GateResult(None, f"{v} near TRIP/range label", vals)
    labeled = near(_LABEL)
    if not labeled and v < 10000:
        return GateResult(None, f"{v} unlabeled <5 digits", vals)

    pad = int(h)
    crop = image[max(0, int(y0) - pad):int(y1) + pad, max(0, int(x0) - 3 * pad):int(x1) + 3 * pad]
    if crop.size == 0:
        return GateResult(None, f"{v} empty crop", vals)
    big = Image.fromarray(crop)
    big = big.resize((big.width * 2, big.height * 2), Image.LANCZOS)
    again = {x for x, _ in candidates(engine.read(np.asarray(big)), 0.8)}
    if again != {v}:
        return GateResult(None, f"{v} reread={sorted(again)}", vals)

    if previous_odo_km is not None and not (0 <= v - previous_odo_km <= max_distance_km):
        return GateResult(None, f"{v} outside previous {previous_odo_km}", vals)
    return GateResult(v, "labeled" if labeled else "unlabeled", vals, (float(x0), float(y0), float(x1), float(y1)))
