"""End-to-end pipeline tests with a scripted fake VisionPsy2 client (no model needed).

The answers below are the real shapes VisionPsy2-850M returned in the recorded run
(results/raw/*.txt), replayed so CI can verify the agent logic deterministically.
"""
import json
from datetime import date

import pytest
from PIL import Image, ImageDraw, ImageFilter

from seenote.agent import SeeNoteAgent
from seenote.client import ModelReply
from seenote.ics import build_ics
from seenote.prompts import (EXTRACT_PROMPTS, TRIAGE_PROMPT, ZOOM_PROMPTS)


class ScriptedClient:
    """Returns canned answers keyed by the prompt text (and a queue for triage retries)."""

    def __init__(self, answers: dict, triage_queue=None):
        self.answers = answers
        self.triage_queue = list(triage_queue or [])
        self.calls = []

    def ask(self, image, prompt, max_tokens=320, temperature=0.0):
        self.calls.append(prompt)
        if prompt == TRIAGE_PROMPT and self.triage_queue:
            return ModelReply(text=self.triage_queue.pop(0), seconds=0.1, usage={})
        if prompt not in self.answers:
            raise AssertionError(f"unexpected prompt: {prompt[:80]!r}")
        return ModelReply(text=self.answers[prompt], seconds=0.1, usage={})


def _sharp_image(tmp_path, name="doc.jpg"):
    img = Image.new("RGB", (800, 1000), (250, 248, 240))
    d = ImageDraw.Draw(img)
    for y in range(60, 940, 34):
        d.rectangle([40, y, 720, y + 12], fill=(25, 28, 38))
        d.rectangle([40, y + 16, 260 + (y * 7) % 240, y + 22], fill=(90, 95, 110))
    p = tmp_path / name
    img.save(p, quality=95)
    return p


def _blurry_image(tmp_path, name="blurry.jpg"):
    img = Image.open(_sharp_image(tmp_path, "clean.jpg")).filter(ImageFilter.GaussianBlur(radius=5))
    p = tmp_path / name
    img.save(p, quality=90)
    return p


PHARM_EXTRACT = json.dumps({
    "pharmacy_ko": "한살약국",
    "medications": ["아세티아미노펜정 500mg", "아목시실린캡솔 250mg"],
    "directions": "1일 3회 · 식후 30분",
    "days_supply": None,
    "take_until": "2026-12-20",
    "take_until_evidence": "2026.12.18 ~ 2026.12.20 (3일분)",
    "amount_krw": 8400,
    "amount_evidence": "8,400원",
    "amount_label_ko": "수납금액",
    "unclear": "",
}, ensure_ascii=False)

PHARM_HEADER = json.dumps({"pharmacy_ko": "햇살약국", "tel": "02-555-0142"}, ensure_ascii=False)
PHARM_BODY = json.dumps({
    "medications": ["아세트아미노펜정 500mg", "아목시실린캡솔 250mg"],
    "directions": "1일 3회 · 식후 30분", "days_supply": 3,
    "take_until": "2026-12-20", "take_until_evidence": "2026.12.20 (3일분)",
}, ensure_ascii=False)

RECEIPT_EXTRACT = json.dumps({
    "merchant_ko": "푸른문구사",
    "purchase_date": "2026-12-19",
    "purchase_date_evidence": "2026-12-19 14:32",
    "items": ["A4용지 1박스 12,900원", "불펜 세트 0.5mm 3,500원", "파일철 2개입 3,600원"],
    "total_krw": 20000,
    "total_evidence": "20,000원",
    "return_rule_ko": "이전 거래에서 환불이 불가능",
    "return_days": None,
    "unclear": "",
}, ensure_ascii=False)

RECEIPT_BOTTOM = json.dumps({"return_rule_ko": "교환·환불은 구입일로부터 14일 이내", "return_days": 14}, ensure_ascii=False)

BILL_EXTRACT = json.dumps({
    "issuer_ko": "푸른도시가스",
    "bill_title": "도시가스 요금 납부 고지서",
    "billing_month": "2026년 11월분",
    "usage": "32 m³",
    "amount_krw": 42380,
    "amount_evidence": "42,380 원",
    "amount_label_ko": "청구금액",
    "due_date": "2026-11-30",
    "due_date_evidence": "2026.11.01 ~ 2026.11.30",
    "unclear": "",
}, ensure_ascii=False)

BILL_BOX = json.dumps({
    "amount_krw": 42380, "amount_evidence": "42,380 원", "amount_label_ko": "청구금액",
    "due_date": "2026년 12월 31일", "due_date_evidence": "2026년 12월 31일", "confident": True,
}, ensure_ascii=False)


@pytest.fixture
def today():
    return date(2026, 12, 21)


def test_pharmacy_pipeline_zoom_corrects_issuer_and_meds(tmp_path, today):
    client = ScriptedClient({
        TRIAGE_PROMPT: "pharmacy_envelope | 해살약국",
        EXTRACT_PROMPTS["pharmacy_envelope"]: PHARM_EXTRACT,
        ZOOM_PROMPTS["pharmacy_header"]: PHARM_HEADER,
        ZOOM_PROMPTS["pharmacy_body"]: PHARM_BODY,
    })
    result = SeeNoteAgent(client, today=today).analyze(_sharp_image(tmp_path))

    assert result["doc_type"] == "pharmacy_envelope"
    # issuer: photo said 한살약국, zoomed header said 햇살약국 -> corrected + needs check
    assert result["issuer"]["value"] == "햇살약국"
    assert result["issuer"]["confidence"] == "corrected" and result["issuer"]["needs_check"] is True
    # meds: zoomed body fixed 아세티아미노펜정 -> 아세트아미노펜정 (캡솔 stays, a real model typo)
    assert result["what"]["items"] == ["아세트아미노펜정 500mg", "아목시실린캡솔 250mg"]
    assert result["what"]["items_confidence"] == "corrected"
    assert result["what"]["directions"] == "1일 3회 · 식후 30분"
    assert result["what"]["directions_confidence"] == "verified"
    # by when: both readings agree on 2026-12-20
    dl = result["deadline"]
    assert dl["date"] == "2026-12-20" and dl["confidence"] == "verified" and dl["needs_check"] is False
    assert dl["days_left"] == -1
    assert dl["label_en"] == "Take until"
    # how much: read once, quote matches
    amt = result["amount"]
    assert amt["value_krw"] == 8400 and amt["confidence"] == "single" and amt["label_en"] == "Amount paid"
    assert amt["evidence"] == "8,400원"
    # trace + corrections
    steps = [t["step"] for t in result["trace"]]
    assert steps == ["photo_check", "triage", "read_fields", "validate", "zoom_reread", "zoom_reread", "compose"]
    fields = {c["field"] for c in result["auto_corrections"]}
    assert {"issuer", "medications"} <= fields
    assert result["ics"] is True
    assert "DTSTART;VALUE=DATE:20261220" in build_ics(result)


def test_receipt_pipeline_derives_return_deadline_after_zoom(tmp_path, today):
    client = ScriptedClient({
        TRIAGE_PROMPT: "receipt",
        EXTRACT_PROMPTS["receipt"]: RECEIPT_EXTRACT,
        ZOOM_PROMPTS["receipt_bottom"]: RECEIPT_BOTTOM,
    })
    result = SeeNoteAgent(client, today=today).analyze(_sharp_image(tmp_path))

    dl = result["deadline"]
    assert dl["date"] == "2027-01-02"                      # 2026-12-19 + 14 days
    assert dl["label_en"] == "Return deadline"
    assert dl["return_rule_ko"] == "교환·환불은 구입일로부터 14일 이내"
    assert dl["return_days"] == 14
    assert dl["confidence"] == "corrected" and dl["needs_check"] is True
    assert "purchase date 2026-12-19 + 14 days" in dl["derived"]
    assert dl["days_left"] == 12
    # validate flagged the missing return rule on the full photo
    status = {c["id"]: c["status"] for c in result["checks"]}
    assert status["return_rule"] == "warn"
    assert status["items_sum"] == "pass"                    # 12,900 + 3,500 + 3,600 = 20,000
    assert status["amount_evidence"] == "pass"
    assert any(c["field"] == "return_rule" for c in result["auto_corrections"])
    assert result["amount"]["value_krw"] == 20000
    assert result["amount"]["label_en"] == "Total paid"


def test_blurry_bill_flags_soft_photo_and_zoom_fixes_wrong_due_date(tmp_path, today):
    client = ScriptedClient({
        TRIAGE_PROMPT: "utility_bill",
        EXTRACT_PROMPTS["utility_bill"]: BILL_EXTRACT,
        ZOOM_PROMPTS["utility_bill_box"]: BILL_BOX,
    })
    result = SeeNoteAgent(client, today=today).analyze(_blurry_image(tmp_path))

    assert "soft_photo" in result["flags"]
    q = result["source"]["quality"]
    assert q["verdict"] == "soft"
    # photo read 2026-11-30 (end of the usage period); zoomed box read 2026-12-31 (납부기한)
    dl = result["deadline"]
    assert dl["date"] == "2026-12-31" and dl["confidence"] == "corrected" and dl["needs_check"] is True
    assert [r["value"] for r in dl["readings"]] == ["2026-11-30", "2026-12-31"]
    assert dl["days_left"] == 10
    # amount agreed on both reads -> verified
    assert result["amount"]["value_krw"] == 42380 and result["amount"]["confidence"] == "verified"
    assert any(c["field"] == "due_date" for c in result["auto_corrections"])
    # exactly one zoom crop for the bill
    assert len([t for t in result["trace"] if t["step"] == "zoom_reread"]) == 1


def test_triage_off_format_answer_is_retried_once(tmp_path, today):
    client = ScriptedClient(
        answers={
            EXTRACT_PROMPTS["utility_bill"]: BILL_EXTRACT,
            ZOOM_PROMPTS["utility_bill_box"]: BILL_BOX,
        },
        triage_queue=["health & wellness | health & wellness", "utility_bill | 푸른도시가스"],
    )
    result = SeeNoteAgent(client, today=today).analyze(_blurry_image(tmp_path))
    assert result["doc_type"] == "utility_bill"
    triage = next(t for t in result["trace"] if t["step"] == "triage")
    assert "--- retry ---" in triage["raw"]
    assert client.calls.count(TRIAGE_PROMPT) == 2
