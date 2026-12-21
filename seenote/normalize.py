"""Normalise Korean dates and won amounts written in many formats.

VisionPsy2 copies text as printed (2026년 12월 31일, 2026.12.18 ~ 2026.12.20,
8,400원, 42,380 원). These helpers turn them into ISO dates and integer won so
the app can compare two readings, check a deadline against today and build a
calendar file — without asking the model to do arithmetic.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Optional

_DATE_PATTERNS = [
    # 2026-12-31, 2026.12.31, 2026/12/31, 2026. 12. 31
    re.compile(r"(?P<y>(?:19|20)\d{2})\s*[-./]\s*(?P<m>\d{1,2})\s*[-./]\s*(?P<d>\d{1,2})"),
    # 2026년 12월 31일
    re.compile(r"(?P<y>(?:19|20)\d{2})\s*년\s*(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일?"),
    # 20261231 (8 digits; not the -0042 receipt number because that has dashes/extra digits)
    re.compile(r"(?<!\d)(?P<y>(?:19|20)\d{2})(?P<m>\d{2})(?P<d>\d{2})(?!\d)"),
    # 12월 31일 (no year -> caller may fill context)
    re.compile(r"(?<!\d)(?P<m>\d{1,2})\s*월\s*(?P<d>\d{1,2})\s*일"),
]


def _valid(y: int, m: int, d: int) -> Optional[str]:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def dates_in_text(text: Optional[str], default_year: Optional[int] = None) -> list[str]:
    """All dates found in a piece of text, in order of appearance."""
    if not text:
        return []
    found: list[tuple[int, str]] = []
    used: list[tuple[int, int]] = []
    for pat in _DATE_PATTERNS:
        for m in pat.finditer(text):
            span = m.span()
            if any(not (span[1] <= a or span[0] >= b) for a, b in used):
                continue
            gd = m.groupdict()
            y = int(gd["y"]) if gd.get("y") else default_year
            if y is None:
                continue
            iso = _valid(y, int(gd["m"]), int(gd["d"]))
            if iso:
                found.append((span[0], iso))
                used.append(span)
    found.sort()
    return [iso for _, iso in found]


def normalize_date(value, default_year: Optional[int] = None, pick: str = "last") -> Optional[str]:
    """Turn a printed date (or a date range) into YYYY-MM-DD.

    pick="last" picks the end of a range such as `2026.12.18 ~ 2026.12.20`
    (the day the medicine runs out); pick="first" picks the start.
    """
    if value is None:
        return None
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text or text.lower() in {"null", "none"}:
        return None
    # if it looks like an ISO date already, keep it
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if m:
        return _valid(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    ds = dates_in_text(text, default_year=default_year)
    if not ds:
        return None
    return ds[-1] if pick == "last" else ds[0]


def amounts_in_text(text: Optional[str]) -> list[int]:
    """Every won-like integer in a quote (8,400원 / 42,380 원 / 20,000)."""
    if not text:
        return []
    out = []
    for m in re.finditer(r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d{3,9})(?![\d,])", text):
        try:
            out.append(int(m.group(1).replace(",", "")))
        except ValueError:
            pass
    return out


def normalize_amount(value) -> Optional[int]:
    """Turn 8400 / '8,400원' / '₩42,380' into an integer, or None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = int(round(float(value)))
        return v if 0 < v < 100_000_000 else None
    s = str(value).strip()
    if not s or s.lower() in {"null", "none", "n/a", "-"}:
        return None
    s = s.replace("₩", "").replace("KRW", "").replace("원", "").strip()
    s2 = s.replace(",", "").replace(" ", "")
    if not re.fullmatch(r"\d+(?:\.0+)?", s2):
        # try the first number in the string
        nums = re.findall(r"\d[\d,]*", s)
        if not nums:
            return None
        s2 = nums[0].replace(",", "")
    try:
        v = int(float(s2))
    except ValueError:
        return None
    return v if 0 < v < 100_000_000 else None


def normalize_days(value) -> Optional[int]:
    """'14일' / 14 / '14' -> 14."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = int(value)
        return v if 0 <= v <= 365 else None
    s = str(value).strip()
    m = re.search(r"\d+", s)
    if not m:
        return None
    v = int(m.group(0))
    return v if 0 <= v <= 365 else None


def won(v: Optional[int]) -> str:
    """42380 -> '₩42,380' (for display)."""
    if v is None:
        return "—"
    return f"₩{v:,}"


def days_from_today(iso: Optional[str], today: Optional[date] = None) -> Optional[int]:
    if not iso:
        return None
    try:
        d = date.fromisoformat(iso)
    except ValueError:
        return None
    return (d - (today or date.today())).days
