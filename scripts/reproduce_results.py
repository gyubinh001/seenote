#!/usr/bin/env python3
"""Run SeeNote on the three samples and write the files RESULTS.md links to.

    python scripts/reproduce_results.py --serve      # starts/stops llama-server itself
    python scripts/reproduce_results.py --reuse      # reuse results/*.json (no model)

With --serve the supervisor starts a fresh llama-server for every sample: on the
test box (RLIMIT_DATA = 2 GB) b13565 is SIGKILLed after ~7 multimodal requests,
and a fresh server per document costs only ~9 s.

Outputs
    results/01_pharmacy_envelope.json   full result (trace + raw VisionPsy2 answers)
    results/02_receipt.json
    results/03_gas_bill_blurry.json
    results/crops/*.jpg                 the actual zoomed crops the model re-read
    results/raw/*.txt                   prompts + verbatim model answers
    results/summary.json                one-line facts per sample
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import sys
import time
from datetime import date as _date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from seenote.agent import SeeNoteAgent  # noqa: E402
from seenote.client import VisionPsy2Client, VisionPsy2Error  # noqa: E402
from seenote.normalize import won  # noqa: E402
from seenote.server import LocalServer  # noqa: E402

SAMPLES = [
    ("01_pharmacy_envelope", "samples/01_pharmacy_envelope.jpg"),
    ("02_receipt", "samples/02_receipt.jpg"),
    ("03_gas_bill_blurry", "samples/03_gas_bill_blurry.jpg"),
]


def strip_data_urls(result: dict, name: str, crops_dir: Path) -> dict:
    """Save crop images as files and keep results/*.json small and readable."""
    out = copy.deepcopy(result)
    for step in out.get("trace", []):
        url = step.pop("crop_data_url", None)
        if url and url.startswith("data:image/jpeg;base64,"):
            fname = f"{name}-{step.get('crop_name', 'crop')}.jpg"
            (crops_dir / fname).write_bytes(base64.b64decode(url.split(",", 1)[1]))
            step["crop_file"] = f"results/crops/{fname}"
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--serve", action="store_true", help="start scripts/serve.sh for each sample")
    ap.add_argument("--no-restart", action="store_true", help="reuse one server for all samples (normal workstation)")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--reuse", action="store_true", help="do not call the model, just re-summarise existing results")
    ap.add_argument("--today", default="2026-12-21", help="fixed date for D-day counts in RESULTS.md")
    args = ap.parse_args()

    results_dir = ROOT / "results"
    crops_dir = results_dir / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    today = _date.fromisoformat(args.today) if args.today else None

    server = None
    if not args.reuse:
        if args.serve:
            server = LocalServer(port=args.port, log_path=results_dir / "server.log")
            server.start()
        client = VisionPsy2Client(base_url=f"http://127.0.0.1:{args.port}/v1")
        if not client.health():
            print("llama-server is not reachable. Use --serve or start scripts/serve.sh first.", file=sys.stderr)
            return 2
        agent = SeeNoteAgent(client, today=today)

    summary = []
    try:
        for idx, (name, rel) in enumerate(SAMPLES):
            out_path = results_dir / f"{name}.json"
            if args.reuse:
                result = json.loads(out_path.read_text(encoding="utf-8"))
            else:
                if server is not None and idx > 0 and not args.no_restart:
                    print("  (restarting llama-server for a fresh slot)", flush=True)
                    t0 = time.time()
                    server.restart()
                    print(f"  server ready in {time.time()-t0:.1f}s", flush=True)
                print(f"== {name} ==", flush=True)
                try:
                    result = agent.analyze(ROOT / rel, run_id=f"{name}--{args.today}")
                except VisionPsy2Error as exc:
                    if server is None:
                        raise
                    # the server died mid-document: restart once and retry the whole document
                    print(f"  server error ({exc}); restarting and retrying {name}", flush=True)
                    server.restart()
                    result = agent.analyze(ROOT / rel, run_id=f"{name}--{args.today}")
                slim = strip_data_urls(result, name, crops_dir)
                out_path.write_text(json.dumps(slim, ensure_ascii=False, indent=2), encoding="utf-8")
                raw_txt = []
                for rc in result.get("raw_cycle", []):
                    raw_txt.append(f"### stage: {rc['stage']}  ({rc.get('seconds')} s)\n--- prompt ---\n{rc.get('prompt')}\n--- raw ---\n{rc.get('raw')}\n")
                (results_dir / "raw" / f"{name}.txt").write_text("\n".join(raw_txt), encoding="utf-8")
                result = slim
            summary.append({
                "sample": name,
                "doc_type": result["doc_type"],
                "issuer": result["issuer"]["value"],
                "issuer_confidence": result["issuer"]["confidence"],
                "what": result["what"]["title_ko"],
                "deadline": result["deadline"].get("date"),
                "deadline_label": result["deadline"].get("label_en"),
                "deadline_confidence": result["deadline"].get("confidence"),
                "amount_krw": result["amount"].get("value_krw"),
                "amount_label": result["amount"].get("label_en"),
                "amount_confidence": result["amount"].get("confidence"),
                "flags": result["flags"],
                "auto_corrections": result.get("auto_corrections", []),
                "elapsed_seconds": result.get("elapsed_seconds"),
                "quality": result["source"]["quality"]["verdict"],
                "sharpness": result["source"]["quality"]["sharpness_laplacian_var"],
            })
            print(f"  WHAT={result['what']['title_ko']} | BY WHEN={result['deadline'].get('date')} "
                  f"| HOW MUCH={won(result['amount'].get('value_krw'))} | flags={result['flags']}")
    finally:
        if server is not None:
            server.stop()
    (results_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", results_dir / "summary.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
