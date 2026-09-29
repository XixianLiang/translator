#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
DEST="$ROOT/models/LMT-60-8B-MLX-4bit"
REVISION="d3b7a18dfcd1415dd9e2db68228634d0074ad360"
BASE="https://hf-mirror.net/wzqww23/LMT-60-8B-mlx-4bit/resolve/$REVISION"

mkdir -p "$DEST"

download_small() {
    local name="$1" target="$DEST/$1"
    if [[ -s "$target" ]]; then return; fi
    curl --noproxy '*' --fail --location --retry 10 --retry-delay 3 --retry-all-errors \
        --connect-timeout 20 --output "$target.part" "$BASE/$name"
    mv "$target.part" "$target"
}

download_shard() {
    local name="$1" size="$2" sha="$3"
    local target="$DEST/$name" part="$DEST/$name.part" actual attempt current

    if [[ -f "$target" ]]; then
        actual="$(shasum -a 256 "$target" | awk '{print $1}')"
        if [[ "$(stat -f %z "$target")" == "$size" && "$actual" == "$sha" ]]; then
            echo "Already verified: $name"
            return
        fi
        echo "Existing file failed verification: $target" >&2
        exit 1
    fi

    for attempt in $(seq 1 30); do
        current=0
        if [[ -f "$part" ]]; then current="$(stat -f %z "$part")"; fi
        if (( current > size )); then
            echo "Partial file is too large: $part" >&2
            exit 1
        fi
        if (( current == size )); then break; fi
        echo "$name: $current / $size bytes (attempt $attempt)"
        if curl --noproxy '*' --fail --location --proto '=https' --proto-redir '=https' \
            --continue-at - --output "$part" --connect-timeout 20 \
            --speed-limit 1024 --speed-time 60 --progress-bar "$BASE/$name"; then
            break
        fi
        sleep 3
    done

    if [[ ! -f "$part" || "$(stat -f %z "$part")" != "$size" ]]; then
        echo "Incomplete; rerun this script to resume: $part" >&2
        exit 1
    fi
    actual="$(shasum -a 256 "$part" | awk '{print $1}')"
    if [[ "$actual" != "$sha" ]]; then
        echo "SHA-256 mismatch: $part" >&2
        exit 1
    fi
    mv "$part" "$target"
    echo "Verified: $name"
}

for name in added_tokens.json chat_template.jinja config.json \
    generation_config.json merges.txt model.safetensors.index.json \
    special_tokens_map.json tokenizer.json tokenizer_config.json vocab.json; do
    download_small "$name"
done

# Sizes and SHA-256 values are pinned to the official Hugging Face revision.
download_shard model-00001-of-00002.safetensors 5152373129 \
    c9e6493e8cf64c2c11caa57ae480f761ef06437db1c302635b39d50550d94741
download_shard model-00002-of-00002.safetensors 350060846 \
    c83eaffca311212c517351da9c9f6cc1802ec2979678317805ac6678786264db

echo "LMT-60 files are ready in $DEST"
