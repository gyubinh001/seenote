#!/usr/bin/env bash
# SeeNote — start the local VisionPsy2 server (upstream llama.cpp, OpenAI-compatible API).
#
#   scripts/serve.sh                       # 127.0.0.1:8080, 4 CPU threads
#   PORT=8090 THREADS=8 scripts/serve.sh
#
# Settings (tuned for a small CPU-only box: the test machine is 4 vCPU / 4 GB RAM
# with a 2 GB data-segment ulimit, so the server must stay comfortably under 2 GB):
#   --jinja --reasoning off          chat template from the GGUF, non-thinking mode
#                                    (= the official enable_thinking=false example)
#   -ngl 0 -t 4                      CPU only (no GPU needed)
#   -c 3072                          fits a 1024-token image + prompt + answer
#   --image-min-tokens 512 --image-max-tokens 1024
#                                    ~1024 visual tokens per photo (the token count the official
#                                    evaluation uses as its floor); at 512 the 850M model became
#                                    noticeably flaky on small Korean print
#   -np 1 --no-cache-prompt --cache-ram 0 -ctxcp 0
#                                    one slot, no prompt-cache reuse, no idle-slot snapshots;
#                                    without these the server ballooned past the container's
#                                    2 GB data-segment ulimit after ~5 requests (SIGKILL)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BIN_DIR="${SEENOTE_LLAMA_DIR:-$ROOT/.tools/llama-b13565}"
MODEL_DIR="${SEENOTE_MODELS_DIR:-$ROOT/models}"
MODEL_NAME="VisionPsy2-850M"
LM="$MODEL_DIR/${MODEL_NAME}-q4_k_m-imat.gguf"
MMPROJ="$MODEL_DIR/mmproj-${MODEL_NAME}-q8.gguf"
PORT="${PORT:-8080}"
CTX="${CTX:-3072}"
THREADS="${THREADS:-4}"

[ -x "$BIN_DIR/llama-server" ] || { echo "llama-server missing — run scripts/setup.sh first" >&2; exit 1; }
[ -f "$LM" ] && [ -f "$MMPROJ" ] || { echo "GGUF weights missing — run scripts/setup.sh first" >&2; exit 1; }

export LD_LIBRARY_PATH="$BIN_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
exec "$BIN_DIR/llama-server" \
  -m "$LM" \
  --mmproj "$MMPROJ" \
  --alias "$MODEL_NAME" \
  -c "$CTX" -ngl 0 -t "$THREADS" \
  -np 1 --no-cache-prompt --cache-ram 0 -ctxcp 0 \
  --image-min-tokens "${IMAGE_MIN_TOKENS:-512}" \
  --image-max-tokens "${IMAGE_MAX_TOKENS:-1024}" \
  --jinja --reasoning off \
  ${SEENOTE_SERVE_ARGS:-} \
  --host "${HOST:-127.0.0.1}" --port "$PORT"
