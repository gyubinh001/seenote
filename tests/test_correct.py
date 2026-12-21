import pytest

from seenote.correct import CorrectionError, apply_correction, confirm_field


def _sample():
    return {
        "doc_type": "receipt",
        "issuer": {"value": "푸른문구사", "confidence": "single", "needs_check": False},
        "what": {"title_ko": "푸른문구사 · 3개 품목",
                 "items": ["A4용지 1박스 12,900원", "불펜 세트 0.5mm 3,500원"], "items_confidence": "single"},
        "deadline": {"date": "2027-01-02", "confidence": "corrected", "needs_check": True, "days_left": 12},
        "amount": {"value_krw": 20000, "confidence": "single", "needs_check": False},
        "flags": ["deadline_needs_check"],
        "manual_corrections": [],
    }


def test_fix_item_records_original_model_value():
    r = _sample()
    apply_correction(r, "what.items", "볼펜 세트 0.5mm 3,500원", index=1, note="checked photo")
    assert r["what"]["items"][1] == "볼펜 세트 0.5mm 3,500원"
    assert r["what"]["items_confidence"] == "manual"
    mc = r["manual_corrections"][0]
    assert mc["field"] == "what.items[1]"
    assert mc["from"] == "불펜 세트 0.5mm 3,500원"
    assert mc["to"] == "볼펜 세트 0.5mm 3,500원"


def test_fix_pharmacy_item_updates_title():
    r = {"doc_type": "pharmacy_envelope",
         "what": {"title_ko": "아세트아미노펜정 500mg · 아목시실린캡솔 250mg",
                  "items": ["아세트아미노펜정 500mg", "아목시실린캡솔 250mg"]},
         "issuer": {"value": "햇살약국"}, "deadline": {}, "amount": {}, "manual_corrections": []}
    apply_correction(r, "what.items", "아목시실린캡슐 250mg", index=1)
    assert r["what"]["title_ko"] == "아세트아미노펜정 500mg · 아목시실린캡슐 250mg"


def test_fix_date_and_amount_are_normalized():
    r = _sample()
    apply_correction(r, "deadline.date", "2027.01.05")
    assert r["deadline"]["date"] == "2027-01-05"
    assert r["deadline"]["confidence"] == "manual"
    assert r["deadline"]["needs_check"] is False
    apply_correction(r, "amount.value_krw", "20,000원")
    assert r["amount"]["value_krw"] == 20000


def test_unknown_field_raises():
    with pytest.raises(CorrectionError):
        apply_correction(_sample(), "nope", "x")
    with pytest.raises(CorrectionError):
        apply_correction(_sample(), "what.items", "x", index=99)


def test_confirm_clears_needs_check_and_flag():
    r = _sample()
    confirm_field(r, "deadline")
    assert r["deadline"]["needs_check"] is False
    assert r["deadline"]["confirmed"] is True
    assert "deadline_needs_check" not in r["flags"]
    assert r["user_confirmed"] == ["deadline"]
