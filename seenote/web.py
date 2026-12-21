"""SeeNote web app — a local Flask UI for the everyday-document agent.

    python -m seenote.web --serve            # starts llama-server too (recommended)
    python -m seenote.web                    # uses an already running scripts/serve.sh

Pages / API
    GET  /                          the single page app
    GET  /api/samples               the three fictional sample documents
    POST /api/analyze               {sample: id} or multipart file -> {run_id}
    GET  /api/run/<id>/status       live trace steps while VisionPsy2 works
    GET  /api/run/<id>              the finished result JSON
    POST /api/run/<id>/fix          manual correction {field, index, value, note}
    POST /api/run/<id>/confirm      "looks right" {field}
    GET  /api/run/<id>/ics          deadline as a calendar file
    GET  /api/run/<id>/crop/<name>  zoomed crop the model re-read
"""
from __future__ import annotations

import argparse
import base64
import json
import secrets
import shutil
import threading
import time
import urllib.parse
from datetime import date, datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_file, render_template, abort

from .agent import SeeNoteAgent
from .client import VisionPsy2Client, VisionPsy2Error
from .correct import CorrectionError, apply_correction, confirm_field
from .ics import build_ics
from .normalize import days_from_today
from .server import LocalServer

ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = ROOT / "samples"
SAMPLES = [
    {"id": "01_pharmacy_envelope", "file": "01_pharmacy_envelope.jpg", "ko": "약봉투",
     "en": "Pharmacy envelope", "note": "Prescription envelope · clear photo", "tricky": False,
     "sub": "Today: 1일 3회 식후 30분 · 3일분 · 8,400원"},
    {"id": "02_receipt", "file": "02_receipt.jpg", "ko": "영수증",
     "en": "Receipt", "note": "Stationery shop receipt · clear photo", "tricky": False,
     "sub": "3 items · 20,000원 · return window printed at the bottom"},
    {"id": "03_gas_bill_blurry", "file": "03_gas_bill_blurry.jpg", "ko": "공과금 고지서",
     "en": "Gas bill", "note": "Out-of-focus photo · tricky case", "tricky": True,
     "sub": "Blur + glare + fold shadow over the amount box"},
]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def create_app(client: VisionPsy2Client, server: LocalServer | None = None,
               runs_dir: str | Path | None = None, today: date | None = None,
               auto_restart: bool = True) -> Flask:
    app = Flask(__name__, static_folder=str(ROOT / "static"), template_folder=str(ROOT / "templates"))
    app.config["JSON_AS_ASCII"] = False
    runs_dir = Path(runs_dir) if runs_dir else ROOT / "data" / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    runs: dict[str, dict] = {}
    lock = threading.Lock()
    state = {"needs_restart": False}

    def run_dir(rid: str) -> Path:
        return runs_dir / rid

    def persist(rid: str) -> None:
        st = runs.get(rid)
        if not st or not st.get("result"):
            return
        (run_dir(rid) / "result.json").write_text(
            json.dumps(st["result"], ensure_ascii=False, indent=2), encoding="utf-8")

    def to_wire(rid: str, result: dict) -> dict:
        """Replace inline data URLs with /api/run/<id>/crop/<name> URLs and save crop files."""
        out = json.loads(json.dumps(result, ensure_ascii=False))
        crops = run_dir(rid) / "crops"
        crops.mkdir(parents=True, exist_ok=True)
        for step in out.get("trace", []):
            url = step.pop("crop_data_url", None)
            name = step.get("crop_name")
            if url and url.startswith("data:image/jpeg;base64,") and name:
                (crops / f"{name}.jpg").write_bytes(base64.b64decode(url.split(",", 1)[1]))
                step["crop_url"] = f"/api/run/{rid}/crop/{name}.jpg"
        return out

    # ------------------------------------------------------------------ #
    def analyze_job(rid: str, source_path: Path, sample_id: str | None):
        st = runs[rid]
        try:
            if server is not None and auto_restart and state["needs_restart"]:
                st["steps"].append({"step": "reader", "title": "Fresh reader slot — restarting local VisionPsy2 (≈10 s)",
                                    "detail": "A clean server per document keeps memory flat on this machine."})
                server.restart()
                state["needs_restart"] = False
            agent = SeeNoteAgent(client, today=today)
            try:
                result = agent.analyze(source_path, run_id=rid,
                                       on_step=lambda meta: st["steps"].append(meta))
            except VisionPsy2Error as exc:
                if server is None:
                    raise
                st["steps"].append({"step": "reader", "title": "VisionPsy2 server stopped — restarting and retrying",
                                    "detail": str(exc)})
                server.restart()
                state["needs_restart"] = False
                result = agent.analyze(source_path, run_id=rid,
                                       on_step=lambda meta: st["steps"].append(meta))
            result["sample_id"] = sample_id
            result["source"]["url"] = f"/api/run/{rid}/source.jpg"
            wire = to_wire(rid, result)
            with lock:
                st["result"] = wire
                st["status"] = "done"
                st["finished_at"] = _now_iso()
                persist(rid)
            state["needs_restart"] = server is not None and auto_restart
        except Exception as exc:  # noqa: BLE001
            with lock:
                st["status"] = "error"
                st["error"] = f"{type(exc).__name__}: {exc}"

    # ------------------------------------------------------------------ #
    @app.get("/")
    def index():
        return render_template("index.html", samples=SAMPLES, model=client.model)

    @app.get("/api/samples")
    def api_samples():
        return jsonify({"samples": [{**s, "url": f"/api/sample/{s['id']}.jpg"} for s in SAMPLES]})

    @app.get("/api/sample/<sid>.jpg")
    def api_sample(sid: str):
        s = next((x for x in SAMPLES if x["id"] == sid), None)
        if not s:
            abort(404)
        return send_file(SAMPLES_DIR / s["file"], mimetype="image/jpeg")

    @app.get("/api/status")
    def api_status():
        return jsonify({"model": client.model, "server_ok": client.health(),
                        "managed_server": server is not None, "auto_restart": auto_restart})

    @app.post("/api/analyze")
    def api_analyze():
        rid = datetime.now().strftime("%y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
        rd = run_dir(rid)
        rd.mkdir(parents=True, exist_ok=True)
        sample_id = None
        if request.files.get("file"):
            up = request.files["file"]
            fname = Path(up.filename or "upload.jpg").name
            src = rd / "source.jpg"
            up.save(src)
            # keep the uploaded file type readable by PIL; normalise name
            source_path = src
            orig_name = fname
        else:
            data = request.get_json(silent=True) or request.form or {}
            sample_id = data.get("sample")
            s = next((x for x in SAMPLES if x["id"] == sample_id), None)
            if not s:
                return jsonify({"error": "unknown sample"}), 400
            source_path = SAMPLES_DIR / s["file"]
            orig_name = s["file"]
            shutil.copyfile(source_path, rd / "source.jpg")
        with lock:
            runs[rid] = {"id": rid, "status": "running", "steps": [], "result": None, "error": None,
                         "sample_id": sample_id, "source_name": orig_name, "started_at": _now_iso(),
                         "started": time.time()}
        t = threading.Thread(target=analyze_job, args=(rid, source_path, sample_id), daemon=True)
        t.start()
        return jsonify({"run_id": rid})

    @app.get("/api/run/<rid>/status")
    def api_status_run(rid: str):
        st = runs.get(rid)
        if not st:
            abort(404)
        return jsonify({"id": rid, "status": st["status"], "steps": st["steps"], "error": st["error"],
                        "elapsed": round(time.time() - st["started"], 1)})

    @app.get("/api/run/<rid>")
    def api_run(rid: str):
        st = runs.get(rid)
        if not st or not st.get("result"):
            abort(404)
        return jsonify(st["result"])

    @app.get("/api/run/<rid>/source.jpg")
    def api_source(rid: str):
        p = run_dir(rid) / "source.jpg"
        if not p.exists():
            abort(404)
        return send_file(p, mimetype="image/jpeg")

    @app.get("/api/run/<rid>/crop/<name>.jpg")
    def api_crop(rid: str, name: str):
        safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_")
        p = run_dir(rid) / "crops" / f"{safe}.jpg"
        if not p.exists():
            abort(404)
        return send_file(p, mimetype="image/jpeg")

    @app.post("/api/run/<rid>/fix")
    def api_fix(rid: str):
        st = runs.get(rid)
        if not st or not st.get("result"):
            abort(404)
        body = request.get_json(silent=True) or {}
        try:
            with lock:
                apply_correction(st["result"], body.get("field"), body.get("value"),
                                 note=body.get("note", ""), index=body.get("index"), today=today)
                if st["result"].get("deadline", {}).get("date"):
                    st["result"]["deadline"]["days_left"] = days_from_today(st["result"]["deadline"]["date"], today)
                persist(rid)
                return jsonify(st["result"])
        except CorrectionError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/run/<rid>/confirm")
    def api_confirm(rid: str):
        st = runs.get(rid)
        if not st or not st.get("result"):
            abort(404)
        body = request.get_json(silent=True) or {}
        try:
            with lock:
                confirm_field(st["result"], body.get("field"))
                persist(rid)
                return jsonify(st["result"])
        except CorrectionError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.get("/api/run/<rid>/ics")
    def api_ics(rid: str):
        st = runs.get(rid)
        if not st or not st.get("result"):
            abort(404)
        ics = build_ics(st["result"])
        if not ics:
            return jsonify({"error": "no deadline to add"}), 400
        fname = urllib.parse.quote(f"seenote-{rid}.ics")
        return app.response_class(ics, mimetype="text/calendar",
                                  headers={"Content-Disposition": f"attachment; filename={fname}"})

    return app


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m seenote.web", description="SeeNote local web app")
    ap.add_argument("--serve", action="store_true", help="start llama-server (scripts/serve.sh) automatically")
    ap.add_argument("--no-restart", action="store_true", help="do not restart the server between documents")
    ap.add_argument("--port", type=int, default=8000, help="web app port")
    ap.add_argument("--llama-port", type=int, default=8080, help="llama-server port")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--base-url", default=None)
    ap.add_argument("--today", default=None, help="override today's date (YYYY-MM-DD)")
    args = ap.parse_args(argv)

    server = None
    if args.serve:
        server = LocalServer(port=args.llama_port, log_path=ROOT / "data" / "server.log")
        print(f"starting VisionPsy2 server on port {args.llama_port} …", flush=True)
        server.start()
    base_url = args.base_url or (server.base_url if server else f"http://127.0.0.1:{args.llama_port}/v1")
    client = VisionPsy2Client(base_url=base_url)
    today = date.fromisoformat(args.today) if args.today else None
    app = create_app(client, server=server, today=today, auto_restart=not args.no_restart)
    try:
        print(f"SeeNote web app → http://{args.host}:{args.port}", flush=True)
        app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)
    finally:
        if server is not None:
            server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
