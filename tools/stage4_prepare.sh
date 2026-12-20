#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "$(uname -s)" != "Darwin" || "$(uname -m)" != "arm64" ]]; then
  echo "Stage 4 target is Apple Silicon macOS" >&2; exit 2
fi
python3 -m venv .venv
NO_PROXY='*' no_proxy='*' .venv/bin/python -m pip --isolated install 'argostranslate==1.9.0' -r tools/freedict_requirements.txt
python3 -m venv .venv-hymt
NO_PROXY='*' no_proxy='*' .venv-hymt/bin/python -m pip --isolated install 'mlx-lm==0.31.3' 'transformers==5.6.0' 'huggingface_hub==1.6.0' -r tools/freedict_requirements.txt

if [[ ! -x references/whisper.cpp/build/bin/whisper-server ]]; then
  cmake -S references/whisper.cpp -B references/whisper.cpp/build \
    -DCMAKE_BUILD_TYPE=Release -DGGML_METAL=ON -DWHISPER_BUILD_SERVER=ON \
    -DWHISPER_FFMPEG=OFF -DCMAKE_OSX_ARCHITECTURES=arm64
  cmake --build references/whisper.cpp/build --config Release --target whisper-server -j 4
fi

ARGOS_PACKAGES_DIR="$PWD/models/argos_packages" TRANSLATOR_MODEL_DIR="$PWD/models" \
  NO_PROXY='*' no_proxy='*' .venv/bin/python tools/stage4_install_models.py
HF_HUB_DISABLE_TELEMETRY=1 NO_PROXY='*' no_proxy='*' \
  .venv-hymt/bin/python tools/stage4_install_hymt.py
echo "Preparation complete. Model assets are local under $PWD/models."
