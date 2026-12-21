"""Tiny client for the local llama-server (OpenAI-compatible) serving VisionPsy2.

VisionPsy2-850M is run locally through upstream llama.cpp (`llama-server`), the
officially recommended on-device runtime (see the hackathon's "Get started" and
tether-ai-research/qvac-visionpsy2/llama-cpp-inference). Nothing else is needed:
no cloud API, no keys, no GPU.

Message layout follows the model card: the image comes BEFORE the question and
the server runs in non-thinking mode (`enable_thinking=false`).
"""
from __future__ import annotations

import base64
import io
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Union

import requests
from PIL import Image

DEFAULT_BASE_URL = "http://127.0.0.1:8080/v1"
DEFAULT_MODEL = "VisionPsy2-850M"
DEFAULT_TIMEOUT = 280


class VisionPsy2Error(RuntimeError):
    """The local VisionPsy2 server could not answer."""


@dataclass
class ModelReply:
    """One verbatim answer from VisionPsy2 plus how long it took."""

    text: str
    seconds: float
    usage: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"text": self.text, "seconds": round(self.seconds, 2), "usage": self.usage}


def image_to_jpeg_bytes(image: Union[str, Path, Image.Image, bytes]) -> bytes:
    """Return JPEG bytes for a path, PIL image or raw bytes."""
    if isinstance(image, (str, Path)):
        data = Path(image).read_bytes()
        # Re-encode only when the file is not already a JPEG; llama-server accepts PNG too,
        # but we keep a single data-URI mime type to keep the code simple.
        if data[:2] == b"\xff\xd8":
            return data
        image = Image.open(io.BytesIO(data))
    if isinstance(image, bytes):
        if image[:2] == b"\xff\xd8":
            return image
        image = Image.open(io.BytesIO(image))
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=92)
    return buf.getvalue()


class VisionPsy2Client:
    """HTTP client for one local llama-server instance."""

    def __init__(self, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL,
                 timeout: int = DEFAULT_TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    # ------------------------------------------------------------------ #
    def health(self) -> bool:
        try:
            r = requests.get(self.base_url.replace("/v1", "") + "/health", timeout=3)
            return r.status_code == 200 and '"ok"' in r.text
        except requests.RequestException:
            return False

    def ask(self, image: Union[str, Path, Image.Image, bytes], prompt: str,
            max_tokens: int = 320, temperature: float = 0.0) -> ModelReply:
        """Send one image + question to VisionPsy2 and return its verbatim answer."""
        jpeg = image_to_jpeg_bytes(image)
        b64 = base64.b64encode(jpeg).decode("ascii")
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                    {"type": "text", "text": prompt},
                ],
            }],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        t0 = time.time()
        try:
            r = requests.post(self.base_url + "/chat/completions", json=body, timeout=self.timeout)
        except requests.RequestException as exc:  # pragma: no cover - network path
            raise VisionPsy2Error(f"VisionPsy2 server unreachable at {self.base_url}: {exc}") from exc
        seconds = time.time() - t0
        if r.status_code != 200:
            raise VisionPsy2Error(f"VisionPsy2 server returned HTTP {r.status_code}: {r.text[:300]}")
        try:
            data = r.json()
            content = data["choices"][0]["message"].get("content") or ""
        except (ValueError, KeyError, IndexError) as exc:
            raise VisionPsy2Error(f"Unexpected response from llama-server: {r.text[:300]}") from exc
        return ModelReply(text=content.strip(), seconds=seconds, usage=data.get("usage", {}))
