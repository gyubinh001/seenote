"""Lenient parsing of small JSON answers from an 850M vision-language model.

The model is asked for one small JSON object, but a 850M model occasionally
emits a thousands separator inside a number (`20,000`), a markdown fence, or
the string "null". These helpers repair exactly those well-known slips and
never invent values: anything that cannot be parsed is returned as None and the
agent records the raw answer instead.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional


def _strip_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _repair_commas_in_numbers(text: str) -> str:
    """Turn `"total_krw": 20,000` into `"total_krw": 20000` (outside of strings)."""
    out = []
    in_str = False
    esc = False
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        m = re.match(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", text[i:])
        if m:
            out.append(m.group(0).replace(",", ""))
            i += len(m.group(0))
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _first_balanced_object(text: str) -> Optional[str]:
    """Return the first balanced {...} block (respecting JSON strings)."""
    start = text.find("{")
    while start != -1:
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
        start = text.find("{", start + 1)
    return None


def parse_json_object(text: str) -> Optional[dict]:
    """Parse the first JSON object in a model answer, repairing common slips."""
    if not text:
        return None
    body = _strip_fences(text)
    candidates = []
    block = _first_balanced_object(body)
    if block:
        candidates.append(block)
    candidates.append(body)
    for cand in candidates:
        for variant in (cand, _repair_commas_in_numbers(cand),
                        re.sub(r",\s*([}\]])", r"\1", _repair_commas_in_numbers(cand))):
            try:
                obj = json.loads(variant)
                if isinstance(obj, dict):
                    return obj
            except (ValueError, TypeError):
                continue
    return None


def parse_triage(text: str) -> tuple[Optional[str], Optional[str]]:
    """Parse the one-line triage answer: `<type> | <Korean name>`."""
    if not text:
        return None, None
    line = next((ln.strip() for ln in text.strip().splitlines() if ln.strip()), "")
    line = line.strip("`*_ ").strip()
    doc_type = None
    issuer = None
    if "|" in line:
        left, right = line.split("|", 1)
        doc_type = left.strip().lower().replace(" ", "_")
        issuer = right.strip() or None
    else:
        doc_type = line.strip().lower().replace(" ", "_")
    for t in ("pharmacy_envelope", "receipt", "utility_bill", "other"):
        if t in doc_type or t in line.lower().replace(" ", "_"):
            doc_type = t
            break
    else:
        # look for any listed keyword
        low = line.lower()
        if "pharmacy" in low or "약" in line:
            doc_type = "pharmacy_envelope"
        elif "receipt" in low or "영수증" in line:
            doc_type = "receipt"
        elif "bill" in low or "고지" in line:
            doc_type = "utility_bill"
        else:
            doc_type = "other"
    if issuer:
        issuer = issuer.strip("`*_ \"'").strip()
        issuer = re.sub(r"^(name|issuer|shop|company)\s*[:=]\s*", "", issuer, flags=re.I)
    return doc_type, issuer or None


def str_or_none(value: Any) -> Optional[str]:
    """'null' / 'None' / empty string -> None, otherwise a stripped string."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    s = str(value).strip()
    if s.lower() in {"", "null", "none", "n/a", "na", "unknown", "-"}:
        return None
    return s.strip("`").strip()


_TRUE = {"true", "yes", "y", "1", "확실", "confident"}
_FALSE = {"false", "no", "n", "0", "불확실"}


def bool_or_none(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    s = str(value).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return False
    return None
