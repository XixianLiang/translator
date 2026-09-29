#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
SERVER="references/whisper.cpp/build/bin/whisper-server"
MODEL="models/ggml-large-v3-turbo-q5_0.bin"
BACKEND="${TRANSLATION_BACKEND:-hymt}"
HYMT_MODEL_PATH="${HYMT_MODEL_PATH:-$PWD/models/Hy-MT2-7B-4bit}"
PYTHON=".venv-hymt/bin/python"
if [[ "$BACKEND" != "hymt" && "$BACKEND" != "argos" ]]; then echo "TRANSLATION_BACKEND must be hymt or argos" >&2; exit 2; fi
if [[ "$BACKEND" == "argos" ]]; then PYTHON=".venv/bin/python"; fi
if [[ ! -x "$SERVER" || ! -f "$MODEL" || ! -x "$PYTHON" ]]; then
  echo "Missing stage 4 build/model. Run tools/stage4_prepare.sh while online first." >&2; exit 2
fi
if [[ "$BACKEND" == "hymt" && ! -f "$HYMT_MODEL_PATH/model.safetensors" ]]; then
  echo "Missing local Hy-MT2 model.safetensors under selected HYMT_MODEL_PATH: $HYMT_MODEL_PATH" >&2; exit 2
fi
"$SERVER" --model "$MODEL" --host ::1 --port 8080 --language auto --no-fallback \
  > /tmp/translator-whisper-server.log 2>&1 &
WHISPER_PID=$!
cleanup() { kill "$WHISPER_PID" 2>/dev/null || true; wait "$WHISPER_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM
ready=0
for _ in $(seq 1 120); do
  if ! kill -0 "$WHISPER_PID" 2>/dev/null; then cat /tmp/translator-whisper-server.log >&2; exit 1; fi
  if curl --noproxy '*' -g -fsS 'http://[::1]:8080/health' >/dev/null 2>&1; then ready=1; break; fi
  sleep 1
done
if [[ "$ready" != 1 ]]; then echo "whisper-server did not become ready" >&2; exit 1; fi
echo "whisper-server ready on loopback; runtime model loading/download is disabled."
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TRANSLATION_BACKEND="$BACKEND" \
  HYMT_MODEL_PATH="$HYMT_MODEL_PATH" ARGOS_PACKAGES_DIR="$PWD/models/argos_packages" \
  "$PWD/$PYTHON" tools/stage4_server.py "$@"
