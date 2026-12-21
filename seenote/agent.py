"""SeeNote agent: an everyday-document reader built on QVAC VisionPsy2-850M.

Pipeline (every vision read is done by VisionPsy2; everything else is plain
deterministic Python that the user can inspect):

  1. photo_check   OpenCV measures sharpness / brightness (never reads text)
  2. triage        VisionPsy2 says what kind of document this is
  3. read_fields   VisionPsy2 reads a small, type-specific JSON object
  4. validate      rules compare every value with its quoted evidence, sums,
                   date sanity, and image quality -> a list of checks
  5. zoom_reread   VisionPsy2 looks again at an enlarged, sharpened crop of the
                   key region (header / amount box / return-policy line) and the
                   two readings are compared field by field
  6. compose       a "What / By when / How much" note with evidence + status
"""
from __future__ import annotations

import base64
import re
import secrets
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from PIL import Image

from . import imageqa
from .client import VisionPsy2Client, VisionPsy2Error
from .ics import build_ics  # re-export convenience
from .normalize import (amounts_in_text, days_from_today, dates_in_text,
                        normalize_amount, normalize_date, normalize_days, won)
from .parse import (bool_or_none, parse_json_object, parse_triage, str_or_none)
from .prompts import (DOC_TYPE_LABELS, DOC_TYPES, EXTRACT_PROMPTS, TRIAGE_PROMPT,
                      ZOOM_PROMPTS, ZOOM_REGIONS)

AMOUNT_LABEL_EN = {
    "수납금액": "Amount paid",
    "결제금액": "Total paid",
    "합계금액": "Total",
    "청구금액": "Amount due",
    "납부할 금액": "Amount due",
    "납부금액": "Amount due",
    "본인부담금": "Amount paid",
}

DEFAULT_DEADLINE_LABELS = {
    "pharmacy_envelope": ("Take until", "복용기간"),
    "receipt": ("Return deadline", "교환·환불 기한"),
    "utility_bill": ("Payment due", "납부기한"),
    "other": ("Key date", "기준일"),
}


class _Recorder:
    """Collects trace steps and raw model exchanges (optionally reporting live)."""

    def __init__(self, on_add=None):
        self.trace: list[dict] = []
        self.raw_cycle: list[dict] = []
        self.on_add = on_add

    def add(self, step: dict, raw_stage: Optional[str] = None):
        self.trace.append(step)
        if raw_stage:
            self.raw_cycle.append({
                "stage": raw_stage,
                "prompt": step.get("prompt"),
                "raw": step.get("raw", step.get("detail", "")),
                "seconds": step.get("seconds"),
                "usage": step.get("usage"),
            })
        if self.on_add is not None:
            meta = {k: v for k, v in step.items() if k != "crop_data_url"}
            try:
                self.on_add(meta)
            except Exception:
                pass


def _norm_text(s: Any) -> str:
    s = str_or_none(s) or ""
    return re.sub(r"[\s·,.\-~()\[\]/]+", "", s).lower()


def _norm_list(items: Any) -> list[str]:
    if isinstance(items, str):
        items = [items]
    if not isinstance(items, list):
        return []
    return [str_or_none(x) for x in items if str_or_none(x)]


def _same(kind: str, a: Any, b: Any) -> bool:
    if kind == "date":
        return a == b
    if kind in ("amount", "days"):
        return a == b
    if kind == "list":
        la, lb = _norm_list(a), _norm_list(b)
        return len(la) == len(lb) and all(_norm_text(x) == _norm_text(y) for x, y in zip(la, lb))
    return _norm_text(a) == _norm_text(b)


def _merge(kind: str, photo: Any, zoom: Any, *, photo_source="photo", zoom_source="zoom",
           zoomed: bool = False) -> dict:
    """Compare the full-photo reading with the zoomed re-read for one field."""
    photo_present = photo not in (None, "", [])
    zoom_present = zoom not in (None, "", [])
    readings = []
    if photo_present:
        readings.append({"source": photo_source, "value": photo})
    if zoom_present:
        readings.append({"source": zoom_source, "value": zoom})

    if photo_present and zoom_present:
        if _same(kind, photo, zoom):
            return {"value": zoom if kind == "date" and zoom else photo, "confidence": "verified",
                    "needs_check": False, "readings": readings,
                    "note": "Photo read and zoomed re-read agree."}
        return {"value": zoom, "confidence": "corrected", "needs_check": True, "readings": readings,
                "note": f"VisionPsy2 gave two readings — photo: {photo!r}, zoomed crop: {zoom!r}. "
                        f"Showing the zoomed-crop reading; please check the photo."}
    if zoom_present:
        return {"value": zoom, "confidence": "verified", "needs_check": False, "readings": readings,
                "note": "Only the zoomed re-read returned a value."}
    if photo_present:
        note = ("Only the full-photo read returned a value (zoom had nothing to confirm it)."
                if zoomed else "Single read from the full photo.")
        return {"value": photo, "confidence": "single", "needs_check": False, "readings": readings,
                "note": note}
    return {"value": None, "confidence": "missing", "needs_check": True, "readings": readings,
            "note": "VisionPsy2 could not read this field."}


class SeeNoteAgent:
    """Runs the full SeeNote pipeline for one photo."""

    def __init__(self, client: VisionPsy2Client, today: Optional[date] = None,
                 max_zoom_crops: int = 3):
        self.client = client
        self.today = today or date.today()
        self.max_zoom_crops = max_zoom_crops

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    def _ask_json(self, image, prompt: str, max_tokens: int, stage: str, rec: _Recorder,
                  step_title: str, crop_name: Optional[str] = None,
                  crop_data_url: Optional[str] = None, roi: Optional[dict] = None) -> tuple[Optional[dict], str]:
        """Ask VisionPsy2 for JSON; on a parse failure try once more with a nudge."""
        reply = self.client.ask(image, prompt, max_tokens=max_tokens)
        parsed = parse_json_object(reply.text)
        raw = reply.text
        extra = None
        if parsed is None:
            nudge = "Return ONLY a valid JSON object, no markdown.\n" + prompt
            extra = self.client.ask(image, nudge, max_tokens=max_tokens)
            parsed2 = parse_json_object(extra.text)
            raw = reply.text + "\n--- retry ---\n" + extra.text
            if parsed2 is not None:
                parsed = parsed2
        step = {
            "step": stage,
            "title": step_title,
            "prompt": prompt,
            "raw": raw,
            "seconds": round(reply.seconds + (extra.seconds if extra else 0), 2),
            "usage": reply.usage,
            "parsed": parsed,
            "parse_ok": parsed is not None,
        }
        if crop_name:
            step["crop_name"] = crop_name
        if crop_data_url:
            step["crop_data_url"] = crop_data_url
        if roi:
            step["roi"] = roi
        rec.add(step, raw_stage=stage)
        return parsed, raw

    # ------------------------------------------------------------------ #
    # main entry point
    # ------------------------------------------------------------------ #
    def analyze(self, image_path: str | Path, run_id: Optional[str] = None,
                on_step=None) -> dict:
        t_start = time.time()
        image_path = Path(image_path)
        run_id = run_id or f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"
        img = Image.open(image_path).convert("RGB")
        rec = _Recorder(on_add=on_step)

        # ---------------- 1. photo check (OpenCV, no model) -----------------
        quality = imageqa.quality_report(img)
        rec.add({
            "step": "photo_check",
            "title": "Photo check (OpenCV — measures sharpness, reads no text)",
            "detail": f"sharpness {quality['sharpness_laplacian_var']} "
                      f"(soft below {quality['sharpness_threshold']:.0f}) · brightness {quality['brightness']} · "
                      f"{quality['width']}×{quality['height']} px → {quality['verdict']}",
            "quality": quality,
            "seconds": 0.02,
        })
        soft = "soft_photo" in quality["flags"]

        # ---------------- 2. triage ----------------------------------------
        triage_reply = self.client.ask(img, TRIAGE_PROMPT, max_tokens=24)
        doc_type, issuer_guess = parse_triage(triage_reply.text)
        triage_raw, triage_seconds = triage_reply.text, triage_reply.seconds
        if doc_type not in DOC_TYPES or doc_type == "other":
            # the 850M model occasionally answers off-format; ask once more before falling back
            retry = self.client.ask(img, TRIAGE_PROMPT, max_tokens=24)
            t2, g2 = parse_triage(retry.text)
            triage_raw += "\n--- retry ---\n" + retry.text
            triage_seconds += retry.seconds
            if t2 in DOC_TYPES and t2 != "other":
                doc_type, issuer_guess = t2, (g2 or issuer_guess)
        if doc_type not in DOC_TYPES:
            doc_type = "other"
        rec.add({
            "step": "triage",
            "title": "VisionPsy2: what kind of document is this?",
            "prompt": TRIAGE_PROMPT,
            "raw": triage_raw,
            "seconds": round(triage_seconds, 2),
            "usage": triage_reply.usage,
            "parsed": {"doc_type": doc_type, "issuer_guess": issuer_guess},
        }, raw_stage="triage")

        # ---------------- 3. type-specific field reading -------------------
        extract_prompt = EXTRACT_PROMPTS[doc_type]
        parsed, raw_extract = self._ask_json(
            img, extract_prompt, 280, "read_fields", rec,
            "VisionPsy2: read the fields (full photo)",
        )
        parsed = parsed or {}
        f = self._normalize_fields(doc_type, parsed, issuer_guess)

        # ---------------- 4. validation (deterministic rules) --------------
        checks = self._validate(doc_type, f, quality)
        rec.add({
            "step": "validate",
            "title": "Check the answer (rules, no model)",
            "checks": checks,
            "detail": " · ".join(f"{c['status'].upper()}: {c['message']}" for c in checks) or "no checks",
        })

        # ---------------- 5. zoomed re-reads -------------------------------
        zoom_results: dict[str, dict] = {}
        plan = self._zoom_plan(doc_type, checks, soft, f)
        for crop_name, prompt_key, fields_covered in plan[: self.max_zoom_crops]:
            region = ZOOM_REGIONS[doc_type][crop_name]
            crop_img, roi = imageqa.crop_zoom(img, region)
            crop_bytes = imageqa.image_to_jpeg_bytes(crop_img)
            data_url = "data:image/jpeg;base64," + base64.b64encode(crop_bytes).decode("ascii")
            zparsed, zraw = self._ask_json(
                crop_img, ZOOM_PROMPTS[prompt_key], 180, "zoom_reread", rec,
                f"VisionPsy2: zoomed re-read — {crop_name} crop (×{roi['scale']})",
                crop_name=crop_name, crop_data_url=data_url, roi=roi,
            )
            zoom_results[crop_name] = {"parsed": zparsed or {}, "raw": zraw, "roi": roi,
                                       "crop_data_url": data_url, "fields": fields_covered}
        zoomed = bool(zoom_results)

        # ---------------- 6. merge photo reading + zoom readings -----------
        result = self._compose(doc_type, f, zoom_results, quality, checks, rec,
                               run_id, image_path, issuer_guess, t_start, img)
        return result

    # ------------------------------------------------------------------ #
    def _normalize_fields(self, doc_type: str, p: dict, issuer_guess: Optional[str]) -> dict:
        f: dict[str, Any] = {"raw": p}
        f["amount_krw"] = normalize_amount(p.get("amount_krw", p.get("total_krw")))
        f["amount_evidence"] = str_or_none(p.get("amount_evidence", p.get("total_evidence")))
        f["amount_label_ko"] = str_or_none(p.get("amount_label_ko"))
        unclear = p.get("unclear")
        if isinstance(unclear, list):
            f["unclear"] = [str_or_none(x) for x in unclear if str_or_none(x)]
        else:
            u = str_or_none(unclear)
            f["unclear"] = [u] if u else []

        if doc_type == "pharmacy_envelope":
            f["issuer"] = str_or_none(p.get("pharmacy_ko")) or issuer_guess
            f["medications"] = _norm_list(p.get("medications"))
            f["directions"] = str_or_none(p.get("directions"))
            f["days_supply"] = normalize_days(p.get("days_supply"))
            f["take_until"] = normalize_date(p.get("take_until"), pick="last")
            f["take_until_evidence"] = str_or_none(p.get("take_until_evidence"))
        elif doc_type == "receipt":
            f["issuer"] = str_or_none(p.get("merchant_ko")) or issuer_guess
            f["purchase_date"] = normalize_date(p.get("purchase_date"), pick="first")
            f["purchase_date_evidence"] = str_or_none(p.get("purchase_date_evidence"))
            f["items"] = _norm_list(p.get("items"))
            f["total_krw"] = f["amount_krw"]
            f["total_evidence"] = f["amount_evidence"]
            f["return_rule_ko"] = str_or_none(p.get("return_rule_ko"))
            f["return_days"] = normalize_days(p.get("return_days"))
        elif doc_type == "utility_bill":
            f["issuer"] = str_or_none(p.get("issuer_ko")) or str_or_none(p.get("bill_title")) or issuer_guess
            f["bill_title"] = str_or_none(p.get("bill_title"))
            f["billing_month"] = str_or_none(p.get("billing_month"))
            f["usage"] = str_or_none(p.get("usage"))
            f["due_date"] = normalize_date(p.get("due_date"), pick="last")
            f["due_date_evidence"] = str_or_none(p.get("due_date_evidence"))
        else:
            f["issuer"] = str_or_none(p.get("issuer_ko")) or issuer_guess
            f["what_ko"] = str_or_none(p.get("what_ko"))
            f["key_date"] = normalize_date(p.get("key_date"), pick="last")
            f["key_date_evidence"] = str_or_none(p.get("key_date_evidence"))
        return f

    # ------------------------------------------------------------------ #
    def _validate(self, doc_type: str, f: dict, quality: dict) -> list[dict]:
        checks: list[dict] = []

        def add(cid: str, status: str, message: str):
            checks.append({"id": cid, "status": status, "message": message})

        if "soft_photo" in quality["flags"]:
            add("photo_quality", "warn",
                f"Photo looks soft (sharpness {quality['sharpness_laplacian_var']} < "
                f"{quality['sharpness_threshold']:.0f}); a zoomed re-read is used to confirm key fields.")
        else:
            add("photo_quality", "pass",
                f"Photo is sharp (sharpness {quality['sharpness_laplacian_var']}).")

        # amount vs its quoted evidence
        amt = f.get("amount_krw")
        amt_ev = f.get("amount_evidence")
        if amt is None:
            add("amount", "fail", "VisionPsy2 did not return an amount.")
        elif amt_ev:
            nums = amounts_in_text(amt_ev)
            if amt in nums:
                add("amount_evidence", "pass", f"Amount {won(amt)} appears in the quoted text «{amt_ev}».")
            else:
                add("amount_evidence", "warn",
                    f"Quoted text «{amt_ev}» does not show {won(amt)} — needs a second look.")
        else:
            add("amount_evidence", "warn", "No Korean quote was returned for the amount.")

        # deadline-style date vs its evidence
        if doc_type == "utility_bill":
            d, ev = f.get("due_date"), f.get("due_date_evidence")
            label = "due_date"
        elif doc_type == "pharmacy_envelope":
            d, ev = f.get("take_until"), f.get("take_until_evidence")
            label = "take_until"
        elif doc_type == "receipt":
            d, ev = f.get("purchase_date"), f.get("purchase_date_evidence")
            label = "purchase_date"
        else:
            d, ev = f.get("key_date"), f.get("key_date_evidence")
            label = "key_date"

        if d is None:
            add(label, "fail", f"VisionPsy2 did not return {label}.")
        elif ev:
            ds = dates_in_text(ev)
            if d in ds or d == normalize_date(ev):
                add(label + "_evidence", "pass", f"{d} matches the quoted text «{ev}».")
            else:
                add(label + "_evidence", "warn",
                    f"The quoted text «{ev}» shows {ds or 'no date'}, not {d} — needs a second look.")
        else:
            add(label + "_evidence", "warn", f"No Korean quote was returned for {label}.")

        if d:
            delta = days_from_today(d, self.today)
            if delta is not None and delta < 0:
                add("date_sanity", "warn", f"{label} {d} is already {-delta} day(s) in the past.")
            elif delta is not None and delta > 400:
                add("date_sanity", "warn", f"{label} {d} is more than a year away ({delta} days).")

        # receipt-specific checks
        if doc_type == "receipt":
            if not f.get("return_rule_ko") or f.get("return_days") is None:
                add("return_rule", "warn", "No exchange/refund window was read from the full photo.")
            else:
                add("return_rule", "pass",
                    f"Return rule «{f['return_rule_ko']}» ({f.get('return_days')} days).")
            # items sum vs total
            item_amounts = []
            for it in f.get("items") or []:
                nums = amounts_in_text(it)
                if nums:
                    item_amounts.append(nums[-1])
            total = f.get("total_krw")
            if item_amounts and total is not None:
                s = sum(item_amounts)
                if abs(s - total) <= 1:
                    add("items_sum", "pass", f"Line items add up to {won(s)} = total {won(total)}.")
                else:
                    add("items_sum", "warn",
                        f"Line items add up to {won(s)} but the total reads {won(total)}.")
        if f.get("unclear"):
            add("unclear", "warn", "VisionPsy2 marked as unclear: " + ", ".join(f["unclear"]))
        return checks

    # ------------------------------------------------------------------ #
    def _zoom_plan(self, doc_type: str, checks: list[dict], soft: bool, f: dict):
        """Which zoomed crops to re-read. Key regions always get a second look;
        the amount crop is added when the photo is soft or the amount check failed."""
        failed = {c["id"] for c in checks if c["status"] in ("warn", "fail")}
        if doc_type == "pharmacy_envelope":
            plan = [("header", "pharmacy_header", ["issuer"]),
                    ("body", "pharmacy_body", ["medications", "directions", "days_supply", "take_until"])]
            if soft or "amount" in failed or "amount_evidence" in failed:
                plan.append(("amount", "pharmacy_amount", ["amount_krw", "amount_evidence", "amount_label_ko"]))
            return plan
        if doc_type == "receipt":
            plan = [("bottom", "receipt_bottom", ["return_rule_ko", "return_days"])]
            if soft or "amount" in failed or "amount_evidence" in failed:
                plan.append(("totals", "receipt_totals", ["total_krw", "total_evidence"]))
            return plan
        if doc_type == "utility_bill":
            return [("box", "utility_bill_box", ["amount_krw", "amount_evidence", "amount_label_ko",
                                                  "due_date", "due_date_evidence"])]
        return []

    # ------------------------------------------------------------------ #
    def _compose(self, doc_type, f, zoom_results, quality, checks, rec: _Recorder,
                 run_id, image_path: Path, issuer_guess, t_start, img: Image.Image) -> dict:
        z = {k: v["parsed"] for k, v in zoom_results.items()}
        zooms = zoom_results

        def ztext(crop: str, key: str):
            return str_or_none(z.get(crop, {}).get(key))

        # ---- issuer
        if doc_type == "pharmacy_envelope":
            issuer_m = _merge("text", f.get("issuer"), ztext("header", "pharmacy_ko"),
                              zoomed="header" in zooms, zoom_source="zoom:header")
        else:
            issuer_m = _merge("text", f.get("issuer"), None, zoomed=False)

        # ---- amount
        if doc_type == "utility_bill":
            amt_zoom = normalize_amount(z.get("box", {}).get("amount_krw"))
            ev_zoom = ztext("box", "amount_evidence")
            lab_zoom = ztext("box", "amount_label_ko")
            amount_m = _merge("amount", f.get("amount_krw"), amt_zoom, zoomed="box" in zooms,
                              zoom_source="zoom:box")
            amount_evidence = ev_zoom if amount_m["confidence"] in ("verified", "corrected") and ev_zoom else f.get("amount_evidence")
            amount_label_ko = lab_zoom or f.get("amount_label_ko")
        elif doc_type == "pharmacy_envelope":
            amt_zoom = normalize_amount(z.get("amount", {}).get("amount_krw"))
            ev_zoom = ztext("amount", "amount_evidence")
            lab_zoom = ztext("amount", "amount_label_ko")
            amount_m = _merge("amount", f.get("amount_krw"), amt_zoom, zoomed="amount" in zooms,
                              zoom_source="zoom:amount")
            amount_evidence = ev_zoom if amount_m["confidence"] in ("verified", "corrected") and ev_zoom else f.get("amount_evidence")
            amount_label_ko = lab_zoom or f.get("amount_label_ko")
        elif doc_type == "receipt":
            tot_zoom = normalize_amount(z.get("totals", {}).get("total_krw"))
            ev_zoom = ztext("totals", "total_evidence")
            amount_m = _merge("amount", f.get("total_krw"), tot_zoom, zoomed="totals" in zooms,
                              zoom_source="zoom:totals")
            amount_evidence = ev_zoom if amount_m["confidence"] in ("verified", "corrected") and ev_zoom else f.get("total_evidence")
            amount_label_ko = "결제금액"
        else:
            amount_m = _merge("amount", f.get("amount_krw"), None, zoomed=False)
            amount_evidence = f.get("amount_evidence")
            amount_label_ko = f.get("amount_label_ko")

        amount_label_en = AMOUNT_LABEL_EN.get(amount_label_ko or "", "Amount")
        amount = {
            "value_krw": amount_m["value"],
            "label_ko": amount_label_ko,
            "label_en": amount_label_en,
            "evidence": amount_evidence,
            "confidence": amount_m["confidence"],
            "needs_check": amount_m["needs_check"],
            "readings": amount_m["readings"],
            "note": amount_m["note"],
        }

        # ---- deadline
        deadline: dict[str, Any]
        if doc_type == "utility_bill":
            d_zoom = normalize_date(z.get("box", {}).get("due_date"), pick="last")
            ev_zoom = ztext("box", "due_date_evidence")
            dm = _merge("date", f.get("due_date"), d_zoom, zoomed="box" in zooms, zoom_source="zoom:box")
            deadline = {
                "date": dm["value"], "label_en": "Payment due", "label_ko": "납부기한",
                "evidence": ev_zoom if dm["confidence"] in ("verified", "corrected") and ev_zoom else f.get("due_date_evidence"),
                "confidence": dm["confidence"], "needs_check": dm["needs_check"],
                "readings": dm["readings"], "note": dm["note"], "derived": None,
            }
        elif doc_type == "pharmacy_envelope":
            tu_zoom = normalize_date(z.get("body", {}).get("take_until"), pick="last")
            ev_zoom = ztext("body", "take_until_evidence")
            dm = _merge("date", f.get("take_until"), tu_zoom, zoomed="body" in zooms, zoom_source="zoom:body")
            days = f.get("days_supply")
            if days is None:
                days = normalize_days(z.get("body", {}).get("days_supply"))
            deadline = {
                "date": dm["value"], "label_en": "Take until", "label_ko": "복용기간",
                "evidence": ev_zoom if dm["confidence"] in ("verified", "corrected") and ev_zoom else f.get("take_until_evidence"),
                "confidence": dm["confidence"], "needs_check": dm["needs_check"],
                "readings": dm["readings"], "note": dm["note"],
                "derived": None, "days_supply": days,
            }
        elif doc_type == "receipt":
            rule_photo = f.get("return_rule_ko")
            days_photo = f.get("return_days")
            rule_zoom = ztext("bottom", "return_rule_ko")
            days_zoom = normalize_days(z.get("bottom", {}).get("return_days"))
            rule_m = _merge("text", rule_photo, rule_zoom, zoomed="bottom" in zooms, zoom_source="zoom:bottom")
            days_m = _merge("days", days_photo, days_zoom, zoomed="bottom" in zooms, zoom_source="zoom:bottom")
            purchase = f.get("purchase_date")
            derived = None
            d_iso = None
            conf = "missing"
            needs_check = True
            note = "No exchange/refund window was found on this receipt."
            readings = []
            if rule_m["value"] and days_m["value"] is not None and purchase:
                try:
                    base = date.fromisoformat(purchase)
                    d_iso = date.fromordinal(base.toordinal() + int(days_m["value"])).isoformat()
                    derived = (f"purchase date {purchase} + {days_m['value']} days "
                               f"(printed rule: {rule_m['value']})")
                    conf = "verified" if (rule_m["confidence"] == "verified" and days_m["confidence"] == "verified"
                                          and "purchase_date_evidence" not in {c["id"] for c in checks if c["status"] != "pass"}) else (
                        "corrected" if "corrected" in (rule_m["confidence"], days_m["confidence"]) else "single")
                    needs_check = conf == "corrected" or rule_m["needs_check"] or days_m["needs_check"]
                    note = ("Deadline computed by SeeNote from the printed rule and the purchase date."
                            if conf != "corrected" else rule_m["note"])
                    readings = [{"source": "derived", "value": d_iso}]
                except ValueError:
                    pass
            elif rule_m["value"] and not days_m["value"]:
                note = f"Printed rule «{rule_m['value']}» has no number of days SeeNote could read."
                conf = "missing"
            deadline = {
                "date": d_iso, "label_en": "Return deadline", "label_ko": "교환·환불 기한",
                "evidence": rule_m["value"], "purchase_date": purchase,
                "confidence": conf, "needs_check": needs_check,
                "readings": readings, "note": note, "derived": derived,
                "return_rule_ko": rule_m["value"], "return_days": days_m["value"],
                "rule_confidence": rule_m["confidence"], "rule_readings": rule_m["readings"],
            }
        else:
            deadline = {
                "date": f.get("key_date"), "label_en": DEFAULT_DEADLINE_LABELS["other"][0],
                "label_ko": DEFAULT_DEADLINE_LABELS["other"][1], "evidence": f.get("key_date_evidence"),
                "confidence": "single" if f.get("key_date") else "missing",
                "needs_check": not f.get("key_date"), "readings": [], "note": "", "derived": None,
            }
        delta = days_from_today(deadline.get("date"), self.today)
        deadline["days_left"] = delta

        # ---- what
        if doc_type == "pharmacy_envelope":
            meds_m = _merge("list", f.get("medications"),
                            z.get("body", {}).get("medications") if "body" in zooms else None,
                            zoomed="body" in zooms, zoom_source="zoom:body")
            dir_m = _merge("text", f.get("directions"), ztext("body", "directions"),
                           zoomed="body" in zooms, zoom_source="zoom:body")
            meds = meds_m["value"] or []
            what = {
                "title_ko": " · ".join(meds) if meds else (issuer_m["value"] or "약봉투"),
                "subtitle_en": f"Pharmacy envelope from {issuer_m['value'] or 'a pharmacy'}",
                "items": meds,
                "items_confidence": meds_m["confidence"],
                "items_readings": meds_m["readings"],
                "directions": dir_m["value"],
                "directions_confidence": dir_m["confidence"],
                "directions_readings": dir_m["readings"],
                "days_supply": deadline.get("days_supply"),
                "what_confidence": meds_m["confidence"],
            }
        elif doc_type == "receipt":
            items = f.get("items") or []
            what = {
                "title_ko": f"{issuer_m['value'] or '영수증'} · {len(items)}개 품목",
                "subtitle_en": f"Receipt from {issuer_m['value'] or 'a shop'}",
                "items": items,
                "items_confidence": "single",
                "items_readings": [{"source": "photo", "value": items}] if items else [],
                "directions": None,
                "what_confidence": "single" if items else "missing",
            }
        elif doc_type == "utility_bill":
            title = f.get("bill_title")
            if title and issuer_m["value"] and _norm_text(title) == _norm_text(issuer_m["value"]):
                title = None
            month = f.get("billing_month") or ""
            what = {
                "title_ko": (f"{title or '공과금 고지서'} {month}").strip(),
                "subtitle_en": f"{issuer_m['value'] or 'Utility'} bill" + (f" · usage {f['usage']}" if f.get("usage") else ""),
                "items": [x for x in [f.get("usage") and f"사용량 {f['usage']}"] if x],
                "items_confidence": "single",
                "items_readings": [],
                "directions": None,
                "billing_month": f.get("billing_month"),
                "usage": f.get("usage"),
                "what_confidence": "single",
            }
        else:
            what = {
                "title_ko": f.get("what_ko") or issuer_m["value"] or "문서",
                "subtitle_en": f"Document from {issuer_m['value'] or 'unknown'}",
                "items": [], "items_confidence": "single", "items_readings": [],
                "directions": None, "what_confidence": "single",
            }

        # ---- top-level flags the UI / RESULTS can read quickly
        flags = list(quality["flags"])
        for c in checks:
            if c["status"] in ("warn", "fail"):
                flags.append(c["id"])
        if deadline.get("needs_check") and "deadline_needs_check" not in flags:
            flags.append("deadline_needs_check")
        if amount.get("needs_check") and amount.get("value_krw") is not None and "amount_needs_check" not in flags:
            flags.append("amount_needs_check")

        # corrections made by the pipeline itself (not human)
        auto_corrections = []
        for fld, m in (("issuer", issuer_m), ("amount", amount_m if doc_type != "receipt" else None)):
            if m and m["confidence"] == "corrected":
                auto_corrections.append({"field": fld, "from": m["readings"][0]["value"],
                                         "to": m["value"], "by": "zoom re-read"})
        if doc_type == "pharmacy_envelope":
            if what.get("items_confidence") == "corrected":
                auto_corrections.append({"field": "medications",
                                         "from": what["items_readings"][0]["value"],
                                         "to": what["items"], "by": "zoom re-read"})
            if what.get("directions_confidence") == "corrected":
                auto_corrections.append({"field": "directions", "from": None, "to": what["directions"], "by": "zoom re-read"})
            if deadline.get("confidence") == "corrected":
                auto_corrections.append({"field": "take_until", "from": deadline["readings"][0]["value"],
                                         "to": deadline["date"], "by": "zoom re-read"})
        if doc_type == "utility_bill":
            if deadline.get("confidence") == "corrected":
                auto_corrections.append({"field": "due_date", "from": deadline["readings"][0]["value"],
                                         "to": deadline["date"], "by": "zoom re-read"})
        if doc_type == "receipt" and deadline.get("rule_confidence") == "corrected":
            auto_corrections.append({"field": "return_rule", "from": deadline["rule_readings"][0]["value"],
                                     "to": deadline["return_rule_ko"], "by": "zoom re-read"})

        rec.add({
            "step": "compose",
            "title": "Compose the note (template, no model)",
            "detail": f"WHAT: {what['title_ko']} · BY WHEN: {deadline.get('date') or '—'} "
                      f"({deadline.get('label_en')}) · HOW MUCH: {won(amount.get('value_krw'))}.",
        })

        result = {
            "id": run_id,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "agent": {"name": "SeeNote", "version": "1.0.0", "model": "VisionPsy2-850M (qvac/VisionPsy2-850M-GGUF q4_k_m-imat + mmproj q8, llama.cpp b13565, CPU)"},
            "source": {
                "file": image_path.name,
                "width": quality["width"], "height": quality["height"],
                "quality": quality,
            },
            "doc_type": doc_type,
            "doc_type_label": {"en": DOC_TYPE_LABELS[doc_type][0], "ko": DOC_TYPE_LABELS[doc_type][1]},
            "issuer": {"value": issuer_m["value"], "confidence": issuer_m["confidence"],
                       "needs_check": issuer_m["needs_check"], "readings": issuer_m["readings"],
                       "note": issuer_m["note"], "triage_guess": issuer_guess},
            "what": what,
            "deadline": deadline,
            "amount": amount,
            "checks": checks,
            "flags": flags,
            "auto_corrections": auto_corrections,
            "manual_corrections": [],
            "trace": rec.trace,
            "raw_cycle": rec.raw_cycle,
            "elapsed_seconds": round(time.time() - t_start, 1),
        }
        result["ics"] = build_ics(result) is not None
        return result
