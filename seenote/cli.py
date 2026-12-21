"""Command-line interface for SeeNote.

Usage:
    python -m seenote analyze samples/01_pharmacy_envelope.jpg --out results/01_pharmacy_envelope.json
    python -m seenote analyze samples/03_gas_bill_blurry.jpg --json
    python -m seenote check
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .agent import SeeNoteAgent
from .client import DEFAULT_BASE_URL, DEFAULT_MODEL, VisionPsy2Client, VisionPsy2Error
from .normalize import won


def _summary(result: dict) -> str:
    what = result["what"]
    dl = result["deadline"]
    amt = result["amount"]
    lines = []
    lines.append(f"SeeNote note · {result['doc_type_label']['en']} ({result['doc_type_label']['ko']})")
    lines.append(f"  file      : {result['source']['file']}  [{result['source']['width']}×{result['source']['height']}]"
                 f"  sharpness {result['source']['quality']['sharpness_laplacian_var']}"
                 f" ({result['source']['quality']['verdict']})")
    lines.append(f"  issuer    : {result['issuer']['value']}  [{result['issuer']['confidence']}]")
    lines.append(f"  WHAT      : {what['title_ko']}")
    if what.get("directions"):
        lines.append(f"  directions: {what['directions']}  [{what.get('directions_confidence')}]")
    if dl.get("date"):
        lines.append(f"  BY WHEN   : {dl['date']}  ({dl['label_en']} / {dl['label_ko']}, {dl['confidence']}"
                     + (f", D{dl['days_left']:+d}" if dl.get('days_left') is not None else "") + ")")
        if dl.get("derived"):
            lines.append(f"              derived: {dl['derived']}")
        lines.append(f"              evidence: {dl.get('evidence')}")
    else:
        lines.append(f"  BY WHEN   : —  ({dl['label_en']}: {dl.get('note')})")
    lines.append(f"  HOW MUCH  : {won(amt.get('value_krw'))}  ({amt.get('label_en')} / {amt.get('label_ko')}, {amt['confidence']})")
    lines.append(f"              evidence: {amt.get('evidence')}")
    for c in result.get("checks", []):
        if c["status"] != "pass":
            lines.append(f"  ! {c['status'].upper():4s} {c['id']}: {c['message']}")
    for ac in result.get("auto_corrections", []):
        lines.append(f"  * auto-corrected {ac['field']}: {ac.get('from')!r} → {ac.get('to')!r} ({ac['by']})")
    lines.append(f"  elapsed   : {result.get('elapsed_seconds')}s")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seenote", description="SeeNote — read a Korean household document with VisionPsy2.")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="Read one document photo")
    a.add_argument("image")
    a.add_argument("--out", help="write the full result JSON here")
    a.add_argument("--today", help="override today's date (YYYY-MM-DD) for the D-day count")
    a.add_argument("--json", action="store_true", help="print the full JSON instead of a summary")

    sub.add_parser("check", help="check that the local VisionPsy2 server answers")

    fx = sub.add_parser("fix", help="apply a labelled manual correction to a saved result JSON")
    fx.add_argument("result_json")
    fx.add_argument("--field", required=True, help="issuer | what.items | what.directions | deadline.date | amount.value_krw")
    fx.add_argument("--value", required=True)
    fx.add_argument("--index", type=int, default=None, help="item index for what.items")
    fx.add_argument("--note", default="")
    fx.add_argument("--out", help="write here instead of editing in place")
    fx.add_argument("--today", default=None)

    cf = sub.add_parser("confirm", help="mark a field as checked by the user")
    cf.add_argument("result_json")
    cf.add_argument("--field", required=True, help="issuer | what | deadline | amount")
    cf.add_argument("--out", help="write here instead of editing in place")
    cf.add_argument("--today", default=None)

    args = ap.parse_args(argv)
    client = VisionPsy2Client(base_url=args.base_url, model=args.model)

    if args.cmd in ("fix", "confirm"):
        from datetime import date as _date
        from .correct import apply_correction, confirm_field
        from .normalize import days_from_today
        today = _date.fromisoformat(args.today) if getattr(args, "today", None) else None
        obj = json.loads(Path(args.result_json).read_text(encoding="utf-8"))
        if args.cmd == "fix":
            apply_correction(obj, args.field, args.value, note=args.note, index=args.index, today=today)
        else:
            confirm_field(obj, args.field)
        if obj.get("deadline", {}).get("date"):
            obj["deadline"]["days_left"] = days_from_today(obj["deadline"]["date"], today)
        out = Path(args.out) if args.out else Path(args.result_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{args.cmd}d {args.field} → {out}")
        return 0

    if args.cmd == "check":
        ok = client.health()
        print("VisionPsy2 server:", "OK" if ok else "not reachable at " + args.base_url)
        return 0 if ok else 1

    if not client.health():
        print(f"VisionPsy2 server is not reachable at {args.base_url}.\n"
              f"Start it with:  scripts/serve.sh   (see README.md → Quick start)", file=sys.stderr)
        return 2
    today = date.fromisoformat(args.today) if args.today else None
    agent = SeeNoteAgent(client, today=today)
    try:
        result = agent.analyze(args.image)
    except VisionPsy2Error as exc:
        print(f"VisionPsy2 error: {exc}", file=sys.stderr)
        return 3
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(_summary(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
