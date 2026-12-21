"""Build a local calendar reminder (.ics) for a deadline SeeNote found."""
from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from .normalize import won


def _fold(line: str) -> str:
    """RFC 5545 line folding at 75 octets (UTF-8 safe enough for short lines)."""
    raw = line.encode("utf-8")
    if len(raw) <= 73:
        return line
    parts = []
    while len(raw) > 73:
        cut = 73
        while cut > 0 and (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        parts.append(raw[:cut].decode("utf-8"))
        raw = raw[cut:]
    parts.append(raw.decode("utf-8"))
    return "\r\n ".join(parts)


def build_ics(result: dict, now: Optional[datetime] = None) -> Optional[str]:
    """Return an all-day VEVENT on the deadline date, or None if there is none."""
    deadline = result.get("deadline") or {}
    iso = deadline.get("date")
    if not iso:
        return None
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return None
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    what = (result.get("what") or {}).get("title_ko") or result.get("issuer") or "Document"
    amount = (result.get("amount") or {}).get("value_krw")
    label = deadline.get("label_en") or "Deadline"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//SeeNote//Everyday document agent//EN",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:seenote-{hashlib.sha1((iso + str(what)).encode('utf-8')).hexdigest()[:16]}@seenote.local",
        f"DTSTAMP:{stamp}",
        f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}",
        _fold(f"SUMMARY:SeeNote — {label}: {what}" + (f" ({won(amount)})" if amount else "")),
        _fold(f"DESCRIPTION:{(deadline.get('evidence') or '')} — read by VisionPsy2-850M (SeeNote)"),
        "BEGIN:VALARM",
        "TRIGGER:-P1D",
        "ACTION:DISPLAY",
        "DESCRIPTION:SeeNote deadline tomorrow",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines)
