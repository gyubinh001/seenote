from seenote.ics import build_ics


def _result(iso="2026-12-31"):
    return {
        "what": {"title_ko": "도시가스 요금 납부 고지서 2026년 11월분"},
        "issuer": {"value": "푸른도시가스"},
        "deadline": {"date": iso, "label_en": "Payment due", "evidence": "2026년 12월 31일"},
        "amount": {"value_krw": 42380},
    }


def test_build_ics_all_day_event():
    ics = build_ics(_result())
    assert ics.startswith("BEGIN:VCALENDAR")
    assert "DTSTART;VALUE=DATE:20261231" in ics
    assert "DTEND;VALUE=DATE:20270101" in ics
    assert "Payment due" in ics
    assert "42,380" in ics
    assert ics.rstrip().endswith("END:VCALENDAR")


def test_build_ics_no_deadline_returns_none():
    assert build_ics(_result(iso=None)) is None
    assert build_ics(_result(iso="not-a-date")) is None
