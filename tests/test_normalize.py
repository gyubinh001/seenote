from datetime import date

from seenote.normalize import (amounts_in_text, dates_in_text, days_from_today,
                               normalize_amount, normalize_date, normalize_days, won)


def test_normalize_date_formats():
    assert normalize_date("2026년 12월 31일") == "2026-12-31"
    assert normalize_date("2026.12.20") == "2026-12-20"
    assert normalize_date("2026-12-19 14:32") == "2026-12-19"
    assert normalize_date("20261231") == "2026-12-31"
    assert normalize_date("not a date") is None
    assert normalize_date(None) is None


def test_normalize_date_range_takes_end_by_default():
    assert normalize_date("2026.12.18 ~ 2026.12.20 (3일분)") == "2026-12-20"
    assert normalize_date("2026.12.18 ~ 2026.12.20 (3일분)", pick="first") == "2026-12-18"


def test_dates_in_text_order_and_dedupe():
    ds = dates_in_text("사용기간 2026.11.01 ~ 2026.11.30 이고 납부기한은 2026년 12월 31일")
    assert ds == ["2026-11-01", "2026-11-30", "2026-12-31"]


def test_normalize_amount():
    assert normalize_amount("8,400원") == 8400
    assert normalize_amount("42,380 원") == 42380
    assert normalize_amount("₩20,000") == 20000
    assert normalize_amount(20000) == 20000
    assert normalize_amount("null") is None
    assert normalize_amount(0) is None


def test_amounts_in_text():
    assert amounts_in_text("청구금액 42,380 원") == [42380]
    assert amounts_in_text("8,400원") == [8400]
    assert amounts_in_text("no numbers") == []


def test_normalize_days():
    assert normalize_days("14일") == 14
    assert normalize_days(3) == 3
    assert normalize_days("null") is None
    assert normalize_days(1000) is None


def test_days_from_today_and_won():
    assert days_from_today("2026-12-31", date(2026, 12, 21)) == 10
    assert days_from_today("2026-12-20", date(2026, 12, 21)) == -1
    assert days_from_today(None) is None
    assert won(42380) == "₩42,380"
    assert won(None) == "—"
