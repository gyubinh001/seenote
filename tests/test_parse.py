from seenote.parse import bool_or_none, parse_json_object, parse_triage, str_or_none


def test_parse_plain_json():
    assert parse_json_object('{"a": 1}') == {"a": 1}


def test_parse_fenced_json():
    txt = '```json\n{"pharmacy_ko": "햇살약국"}\n```'
    assert parse_json_object(txt) == {"pharmacy_ko": "햇살약국"}


def test_parse_repairs_thousands_comma_inside_number():
    # the 850M model sometimes writes 20,000 in a JSON number
    txt = '{\n "total_krw": 20,000,\n "items": ["A4용지 1박스"]\n}'
    assert parse_json_object(txt) == {"total_krw": 20000, "items": ["A4용지 1박스"]}


def test_parse_ignores_commas_inside_strings():
    txt = '{"evidence": "20,000원", "total": 20000}'
    assert parse_json_object(txt) == {"evidence": "20,000원", "total": 20000}


def test_parse_trailing_comma_and_prefix_text():
    txt = 'Here is the answer:\n{"a": 1, "b": "x",}\nThanks'
    assert parse_json_object(txt) == {"a": 1, "b": "x"}


def test_parse_returns_none_for_garbage():
    assert parse_json_object("no json here") is None
    assert parse_json_object("") is None


def test_parse_triage_variants():
    assert parse_triage("pharmacy_envelope | 햇살약국") == ("pharmacy_envelope", "햇살약국")
    assert parse_triage("receipt") == ("receipt", None)
    assert parse_triage("utility_bill | 푸른도시가스") == ("utility_bill", "푸른도시가스")
    assert parse_triage("pharmacy_envelope | 해살약국")[0] == "pharmacy_envelope"
    t, _ = parse_triage("health & wellness | health & wellness")
    assert t == "other"


def test_str_or_none():
    assert str_or_none("null") is None
    assert str_or_none("None") is None
    assert str_or_none("  ") is None
    assert str_or_none(" 값 ") == "값"


def test_bool_or_none():
    assert bool_or_none(True) is True
    assert bool_or_none("false") is False
    assert bool_or_none("maybe") is None
