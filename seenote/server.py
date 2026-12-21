"""Manage a local llama-server (VisionPsy2) subprocess when you want one-command runs.

Most users can simply run `scripts/serve.sh` in one terminal and use SeeNote
from another. This supervisor is for the convenience entry points
(`python -m seenote --serve analyze ...`, `python -m seenote.web --serve`,
`scripts/reproduce_results.py --serve`): it starts the server, waits until it is
healthy, and can restart it between documents.

Why restart between documents? On the test box (Debian 13 container, 4 vCPU,
4 GB RAM, RLIMIT_DATA = 2 GB) llama-server b13565 handles 3-4 multimodal
requests reliably, then gets SIGKILLed by the kernel on the next long prompt
after ~7 requests. Restarting costs ~9 s and the model is deterministic under
temperature 0, so SeeNote simply starts a fresh server for every document.
On a normal workstation this is not needed (pass --no-restart).
"""
from __future__ import annotations

import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SERVE_SCRIPT = ROOT / "scripts" / "serve.sh"


class LocalServer:
    def __init__(self, port: int = 8080, serve_script: str | Path | None = None,
                 log_path: str | Path | None = None, extra_env: dict | None = None):
        self.port = port
        self.serve_script = Path(serve_script) if serve_script else DEFAULT_SERVE_SCRIPT
        self.log_path = Path(log_path) if log_path else ROOT / "data" / "server.log"
        self.extra_env = extra_env or {}
        self.proc: subprocess.Popen | None = None
        self._log = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def healthy(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2) as r:
                return b'"ok"' in r.read()
        except Exception:
            return False

    def start(self, timeout: int = 120) -> "LocalServer":
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ)
        env["PORT"] = str(self.port)
        env.update(self.extra_env)
        self._log = open(self.log_path, "w")
        self.proc = subprocess.Popen(
            ["bash", str(self.serve_script)], env=env, stdout=self._log,
            stderr=subprocess.STDOUT, start_new_session=True,
        )
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.healthy():
                return self
            if self.proc.poll() is not None:
                raise RuntimeError(f"llama-server exited early (code {self.proc.returncode}); see {self.log_path}")
            time.sleep(1)
        self.stop()
        raise RuntimeError(f"llama-server did not become healthy in {timeout}s")

    def stop(self) -> None:
        if self.proc is not None:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            except Exception:
                pass
            try:
                self.proc.wait(timeout=8)
            except Exception:
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except Exception:
                    pass
            self.proc = None
        if self._log is not None:
            try:
                self._log.close()
            except Exception:
                pass
            self._log = None

    def restart(self) -> "LocalServer":
        self.stop()
        time.sleep(0.5)
        return self.start()


class ServerHolder:
    """Holds a (possibly supervisor-managed) server and can restart it on demand."""

    def __init__(self, server: LocalServer | None = None):
        self.server = server

    @property
    def base_url(self) -> str:
        return self.server.base_url if self.server else "http://127.0.0.1:8080/v1"

    def restart_if_managed(self) -> bool:
        if self.server is None:
            return False
        self.server.restart()
        return True
