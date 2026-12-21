"""주유 영수증. OCR 글자에서 주유량·단가·금액을 찾아 |주유량×단가-금액| <= 10원이면 채택한다."""
import re
import time
from typing import Any

from app.analysis import ocr, vlm
from app.analysis.imaging import open_photo
from app.contracts import AnalysisContext, Attempt, CheckReason, ReceiptResult

TOLERANCE_WON = 10
SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["liters", "unit_price", "amount", "card_last4", "readable", "reason"],
    "properties": {
        "liters": {"type": ["number", "null"]},
        "unit_price": {"type": ["integer", "null"]},
        "amount": {"type": ["integer", "null"]},
        "card_last4": {"type": ["string", "null"]},
        "readable": {"type": "boolean"},
        "reason": {"type": ["string", "null"]},
    },
}
PROMPT = (
    "주유소 영수증 사진이다. 주유량(리터), 단가(원/리터), 결제 금액(원)을 읽는다. "
    "카드번호는 끝 4자리만 card_last4에 적고 나머지는 적지 않는다. 읽을 수 없는 값은 null로 두고 추측하지 않는다."
)

_TOKEN = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,3})?(?![\d])")
_CARD_FULL = re.compile(r"(?<![\dXx*#●•])(?:[\dXx*#●•]{4}[-\s]?){3}(\d{4})(?!\d)")
_CARD_MASKED = re.compile(r"[Xx*#●•]{2,}[-\s]?(\d{4})(?!\d)")


def find_totals(texts: list[str]) -> tuple[float, int, int] | None:
    """검산이 맞는 (주유량, 단가, 금액)이 하나뿐일 때만 돌려준다."""
    liters: set[float] = set()
    ints: set[int] = set()
    for t in texts:
        for whole, frac in _TOKEN.findall(t):
            n = int(whole.replace(",", ""))
            if frac:
                v = float(f"{n}{frac}")
                if 1 <= v <= 400:
                    liters.add(v)
            else:
                ints.add(n)
    prices = [p for p in ints if 500 <= p <= 5000]
    amounts = [a for a in ints if 1000 <= a <= 3_000_000]
    hits = {(l, p, a) for l in liters for p in prices for a in amounts if abs(l * p - a) <= TOLERANCE_WON}
    pairs = {(l, a) for l, _, a in hits}
    return next(iter(hits)) if len(pairs) == 1 else None


def find_card_last4(texts: list[str]) -> str | None:
    last = None
    for t in texts:
        for rx in (_CARD_FULL, _CARD_MASKED):
            for m in rx.finditer(t):
                last = m.group(1)
    return last


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _last4(v: Any) -> str | None:
    digits = re.sub(r"\D", "", v) if isinstance(v, str) else ""
    return digits[-4:] if len(digits) >= 4 else None


def _check(reason: CheckReason, attempts: list[Attempt], liters=None, amount=None, card=None) -> ReceiptResult:
    return ReceiptResult("NEEDS_CHECK", liters, amount, card, reason, attempts)


def analyze_receipt(image: bytes, ctx: AnalysisContext) -> ReceiptResult:
    photo = open_photo(image)
    if photo is None:
        return _check("UNREADABLE", [Attempt("CPU_OCR", "decode", "ERROR", 0, "UNDECODABLE")])
    attempts: list[Attempt] = []
    card: str | None = None

    started = time.monotonic()
    name = "ocr"
    try:
        engine = ocr.get_engine()
        name = engine.name
        texts = [it.text for it in engine.read(photo.array()) if it.score >= 0.8]
        totals = find_totals(texts)
        card = find_card_last4(texts)
    except Exception as e:  # noqa: BLE001 - OCR가 실패해도 VLM으로 넘긴다
        attempts.append(Attempt("CPU_OCR", name, "ERROR", _ms(started), type(e).__name__))
    else:
        if totals:
            liters, price, amount = totals
            raw = {"liters": liters, "unit_price": price, "amount": amount, "card_last4": card}
            attempts.append(Attempt("CPU_OCR", name, "ACCEPTED", _ms(started), None, None, raw))
            return ReceiptResult("RECOGNIZED", liters, amount, card, None, attempts)
        attempts.append(Attempt("CPU_OCR", name, "ESCALATED", _ms(started), "checksum"))

    run, model = vlm.run_vlm(photo.jpeg(vlm.IMAGE_SIDE), PROMPT, "receipt", SCHEMA, ctx.vlm_allowed)
    if run.status != "ok":
        reason: CheckReason = {"disabled": "VLM_DISABLED", "limit": "LIMIT_REACHED", "error": "SYSTEM_ERROR"}[run.status]
        return _check(reason, attempts + run.attempts(model), card=card)

    d = run.data if isinstance(run.data, dict) else {}
    liters, amount, price = d.get("liters"), d.get("amount"), d.get("unit_price")
    liters = float(liters) if isinstance(liters, (int, float)) and not isinstance(liters, bool) and liters > 0 else None
    amount = amount if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0 else None
    price = price if isinstance(price, (int, float)) and not isinstance(price, bool) else None
    card = _last4(d.get("card_last4")) or card
    raw = {"liters": liters, "unit_price": price, "amount": amount, "card_last4": card}
    if d.get("readable") is not True or liters is None or amount is None:
        return _check("UNREADABLE", attempts + run.attempts(model, "REJECTED", "UNREADABLE", raw=raw),
                      liters, amount, card)
    if price is not None and abs(liters * price - amount) > TOLERANCE_WON:
        return _check("WEAK_EVIDENCE", attempts + run.attempts(model, "REJECTED", "WEAK_EVIDENCE", raw=raw),
                      liters, amount, card)
    return ReceiptResult("RECOGNIZED", liters, amount, card, None,
                         attempts + run.attempts(model, "ACCEPTED", None, None, raw))
