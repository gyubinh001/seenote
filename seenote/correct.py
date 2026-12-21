"""Manual corrections and user confirmations — the "check against the photo" step.

Every change a person makes in SeeNote is recorded next to what VisionPsy2
originally returned, so RESULTS.md and the UI can label it as a manual
correction instead of silently overwriting the model's answer.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional

from .normalize import days_from_today, normalize_amount, normalize_date


class CorrectionError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _record(result: dict, field: str, old: Any, new: Any, note: str = "") -> None:
    result.setdefault("manual_corrections", []).append({
        "field": field, "from": old, "to": new, "note": note, "at": _now(),
    })


def apply_correction(result: dict, field: str, value: Any, note: str = "",
                     index: Optional[int] = None, today: Optional[date] = None) -> dict:
    """Apply one manual correction to a result dict (in place) and return it."""
    if field == "issuer":
        old = result["issuer"].get("value")
        result["issuer"].update({"value": str(value), "confidence": "manual", "needs_check": False,
                                 "note": "Manually corrected by the user."})
        _record(result, "issuer", old, str(value), note)

    elif field == "what.items":
        items = result["what"].get("items") or []
        if index is None or not (0 <= index < len(items)):
            raise CorrectionError("what.items needs a valid index")
        old = items[index]
        items[index] = str(value)
        result["what"]["items"] = items
        result["what"]["items_confidence"] = "manual"
        if result.get("doc_type") == "pharmacy_envelope":
            result["what"]["title_ko"] = " · ".join(items) if items else result["what"].get("title_ko")
        _record(result, f"what.items[{index}]", old, str(value), note)

    elif field == "what.directions":
        old = result["what"].get("directions")
        result["what"]["directions"] = str(value)
        result["what"]["directions_confidence"] = "manual"
        _record(result, "what.directions", old, str(value), note)

    elif field == "deadline.date":
        iso = normalize_date(value, pick="last")
        if not iso:
            raise CorrectionError("deadline.date must be a date (YYYY-MM-DD)")
        dl = result["deadline"]
        old = dl.get("date")
        dl.update({"date": iso, "confidence": "manual", "needs_check": False,
                   "note": "Manually corrected by the user.",
                   "days_left": days_from_today(iso, today)})
        _record(result, "deadline.date", old, iso, note)

    elif field == "amount.value_krw":
        v = normalize_amount(value)
        if v is None:
            raise CorrectionError("amount.value_krw must be a positive number")
        old = result["amount"].get("value_krw")
        result["amount"].update({"value_krw": v, "confidence": "manual", "needs_check": False,
                                 "note": "Manually corrected by the user."})
        _record(result, "amount.value_krw", old, v, note)

    else:
        raise CorrectionError(f"unknown field: {field}")
    return result


def confirm_field(result: dict, field: str) -> dict:
    """The user checked a field against the photo and accepted the current value."""
    confirmed = result.setdefault("user_confirmed", [])
    if field == "issuer":
        result["issuer"]["needs_check"] = False
    elif field in ("what.items", "what"):
        result["what"]["items_confidence"] = result["what"].get("items_confidence", "single")
        result["what"]["items_confirmed"] = True
    elif field == "what.directions":
        result["what"]["directions_confirmed"] = True
    elif field == "deadline":
        result["deadline"]["needs_check"] = False
        result["deadline"]["confirmed"] = True
    elif field == "amount":
        result["amount"]["needs_check"] = False
        result["amount"]["confirmed"] = True
    else:
        raise CorrectionError(f"unknown field to confirm: {field}")
    if field not in confirmed:
        confirmed.append(field)
    # recompute quick flags: drop *_needs_check if the underlying object no longer needs a check
    flags = list(result.get("flags") or [])
    if field == "deadline" and "deadline_needs_check" in flags:
        flags.remove("deadline_needs_check")
    if field == "amount" and "amount_needs_check" in flags:
        flags.remove("amount_needs_check")
    result["flags"] = flags
    return result
