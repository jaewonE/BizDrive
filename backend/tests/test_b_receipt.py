import httpx
import pytest

from app.analysis import ocr, vlm
from app.analysis.receipt import analyze_receipt, find_card_last4, find_totals
from tests.test_b_support import FakeOcr, Limit, ctx, install_vlm, item, photo, use_ocr, vlm_body


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    monkeypatch.setattr(vlm, "_sleep", lambda _: None)
    yield
    ocr.set_engine(None)
    vlm.set_client()


def rec(liters=35.12, unit_price=1650, amount=57948, card="1234", readable=True):
    return {
        "liters": liters,
        "unit_price": unit_price,
        "amount": amount,
        "card_last4": card,
        "readable": readable,
        "reason": None,
    }


GOOD = [
    item("주유량 35.12 L", y=10),
    item("단가 1,650 원", y=50),
    item("금액 57,948 원", y=90),
    item("카드번호 1234-56**-****-9876", y=130),
]


def test_find_totals_within_ten_won():
    assert find_totals(["35.12 L", "1650", "57,950"]) == (35.12, 1650, 57950)
    assert find_totals(["35.12 L", "1650", "57,960"]) is None


def test_find_totals_ambiguous_is_none():
    assert find_totals(["35.12", "20.00", "1650", "57,948", "33,000"]) is None


def test_ocr_accepts_when_checksum_matches():
    use_ocr(FakeOcr(GOOD))
    seen = install_vlm(vlm_body(rec()))
    r = analyze_receipt(photo(), ctx())
    assert (r.status, r.liters, r.amount, r.card_last4) == ("RECOGNIZED", 35.12, 57948, "9876")
    assert r.attempts[0].engine == "CPU_OCR" and not seen


def test_ocr_mismatch_goes_to_vlm():
    use_ocr(FakeOcr([item("주유량 35.12 L"), item("단가 1,650 원", y=50), item("금액 58,500 원", y=90)]))
    seen = install_vlm(vlm_body(rec()))
    r = analyze_receipt(photo(), ctx())
    assert (r.status, r.liters, r.amount) == ("RECOGNIZED", 35.12, 57948)
    assert len(seen) == 1 and r.attempts[0].outcome == "ESCALATED" and r.attempts[-1].engine == "VLM"


def test_vlm_inconsistent_is_weak_evidence():
    use_ocr(FakeOcr())
    install_vlm(vlm_body(rec(amount=60000)))
    r = analyze_receipt(photo(), ctx())
    assert (r.status, r.check_reason, r.amount) == ("NEEDS_CHECK", "WEAK_EVIDENCE", 60000)


def test_vlm_unreadable():
    use_ocr(FakeOcr())
    install_vlm(vlm_body(rec(liters=None, amount=None, readable=False)))
    r = analyze_receipt(photo(), ctx())
    assert (r.status, r.check_reason, r.liters, r.amount) == ("NEEDS_CHECK", "UNREADABLE", None, None)


def test_limit_disabled_and_timeout():
    use_ocr(FakeOcr())
    install_vlm(vlm_body(rec()))
    assert analyze_receipt(photo(), ctx(Limit(0))).check_reason == "LIMIT_REACHED"
    vlm.set_client(None)
    assert analyze_receipt(photo(), ctx()).check_reason == "VLM_DISABLED"
    install_vlm(httpx.ReadTimeout("t"), httpx.ReadTimeout("t"))
    assert analyze_receipt(photo(), ctx()).check_reason == "SYSTEM_ERROR"


def test_card_keeps_only_last4_everywhere():
    full = "1234567812345678"
    assert find_card_last4([f"카드 {full}"]) == "5678"
    use_ocr(FakeOcr([*GOOD, item(f"승인 {full}", y=170)]))
    r = analyze_receipt(photo(), ctx())
    assert full not in repr(r) and r.card_last4 == "5678"
    use_ocr(FakeOcr())
    install_vlm(vlm_body(rec(card=full)))
    r = analyze_receipt(photo(), ctx())
    assert r.card_last4 == "5678" and full not in repr(r)


def test_broken_file():
    r = analyze_receipt(b"junk", ctx())
    assert (r.status, r.check_reason) == ("NEEDS_CHECK", "UNREADABLE")
