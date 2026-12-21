#!/usr/bin/env bash
# SeeNote — one-time setup (all free, no account, no card, no GPU).
#
#   1. llama.cpp b13565 CPU prebuilt binaries  -> .tools/llama-b13565/
#   2. VisionPsy2-850M q4_k_m-imat GGUF + mmproj Q8 -> models/
#
# Total download ~600 MB. Tested on Debian 13 / 4 vCPU / 4 GB RAM.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN_DIR="$ROOT/.tools/llama-b13565"
MODEL_DIR="$ROOT/models"
LLAMA_TAG="${LLAMA_TAG:-b13565}"
HF_BASE="https://huggingface.co/qvac/VisionPsy2-850M-GGUF/resolve/main"

mkdir -p "$ROOT/.tools" "$MODEL_DIR"

# 1) llama.cpp prebuilt (CPU, ubuntu-x64)
if [ ! -x "$BIN_DIR/llama-server" ]; then
  echo "== downloading llama.cpp $LLAMA_TAG =="
  tmp="$(mktemp -d)"
  curl -fsSL -o "$tmp/llama.tar.gz" \
    "https://github.com/ggml-org/llama.cpp/releases/download/${LLAMA_TAG}/llama-${LLAMA_TAG}-bin-ubuntu-x64.tar.gz"
  tar -xzf "$tmp/llama.tar.gz" -C "$tmp"
  rm -rf "$BIN_DIR"
  mv "$tmp/llama-${LLAMA_TAG}" "$BIN_DIR"
  rm -rf "$tmp"
fi

# libgomp.so.1 is the only shared library usually missing on a bare container.
export LD_LIBRARY_PATH="$BIN_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
if ldd "$BIN_DIR/llama-server" 2>/dev/null | grep -q "libgomp.so.1 => not found"; then
  echo "== fetching libgomp.so.1 (Debian gcc-14 libgomp1) =="
  tmp="$(mktemp -d)"
  curl -fsSL -o "$tmp/libgomp1.deb" \
    "https://deb.debian.org/debian/pool/main/g/gcc-14/libgomp1_14.2.0-19_amd64.deb"
  if command -v dpkg-deb >/dev/null; then
    dpkg-deb -x "$tmp/libgomp1.deb" "$tmp/ext"
  else
    python3 - "$tmp/libgomp1.deb" "$tmp/ext" <<'PY'
import sys, tarfile, io
deb, out = sys.argv[1], sys.argv[2]
data = open(deb, "rb").read()
assert data[:8] == b"!<arch>\n"
pos = 8
while pos < len(data):
    hdr = data[pos:pos+60]
    name = hdr[:16].decode().strip().rstrip("/")
    size = int(hdr[48:58].decode().strip())
    body = data[pos+60:pos+60+size]
    pos += 60 + size + (size % 2)
    if name.startswith("data.tar"):
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:*") as tf:
            tf.extractall(out)
PY
  fi
  find "$tmp/ext" -name "libgomp.so.1*" -exec cp -P {} "$BIN_DIR/" \;
  rm -rf "$tmp"
fi

# 2) VisionPsy2-850M weights (Apache-2.0, public download)
for f in "VisionPsy2-850M-q4_k_m-imat.gguf" "mmproj-VisionPsy2-850M-q8.gguf"; do
  if [ ! -f "$MODEL_DIR/$f" ]; then
    echo "== downloading $f =="
    curl -fSL -C - -o "$MODEL_DIR/$f" "$HF_BASE/$f"
  fi
done

echo "== setup done =="
ls -lh "$MODEL_DIR"/*.gguf
"$BIN_DIR/llama-server" --version | head -1
