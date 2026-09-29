#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
MODEL_DIR="$ROOT/models/TranslateGemma-12B-4bit"
REPO_CACHE="$HOME/.cache/huggingface/hub/models--mlx-community--translategemma-12b-it-4bit"
REVISION="f3dcfd54df14672fbcf0731086fb47a797a943ae"
SNAPSHOT="$REPO_CACHE/snapshots/$REVISION"
# ModelScope mirrors these exact two MLX shards (matching SHA-256 and size).
# Its CDN supports HTTP Range, so curl can resume the existing HF cache prefix
# without the Xet client creating a fresh .incomplete file on each restart.
MODELSCOPE_REVISION="de71062fdc2bbcbf8f223a156c124456a3a5fc2e"
BASE="https://modelscope.cn/api/v1/models/mlx-community/translategemma-12b-it-4bit/repo?Revision=$MODELSCOPE_REVISION&FilePath="

mkdir -p "$MODEL_DIR"

# Copy the already cached small files. The cache snapshot contains symlinks,
# so -L makes this directory independently loadable by MLX.
for name in added_tokens.json chat_template.jinja config.json generation_config.json \
    model.safetensors.index.json special_tokens_map.json tokenizer.json \
    tokenizer.model tokenizer_config.json; do
    if [[ ! -f "$SNAPSHOT/$name" ]]; then
        echo "Missing cached metadata: $SNAPSHOT/$name" >&2
        exit 1
    fi
    cp -L "$SNAPSHOT/$name" "$MODEL_DIR/$name"
done

resume_shard() {
    local name="$1" cached_prefix="$2" expected_bytes="$3" expected_sha="$4"
    local final="$MODEL_DIR/$name" part="$MODEL_DIR/$name.part" source size actual attempt

    if [[ -f "$final" ]]; then
        size="$(stat -f %z "$final")"
        actual="$(shasum -a 256 "$final" | awk '{print $1}')"
        if [[ "$size" == "$expected_bytes" && "$actual" == "$expected_sha" ]]; then
            echo "Already verified: $name"
            return
        fi
        echo "Existing final file failed size/SHA-256 check: $final" >&2
        exit 1
    fi

    if [[ ! -f "$part" ]]; then
        source="$(find "$REPO_CACHE/blobs" -maxdepth 1 -type f \
            -name "$cached_prefix.*.incomplete" -print | while IFS= read -r file; do
                stat -f '%z %N' "$file"
            done | sort -nr | head -n 1 | cut -d ' ' -f 2-)"
        if [[ -z "$source" ]]; then
            echo "No cached prefix for $name" >&2
            exit 1
        fi
        echo "Preserving cached prefix: $source"
        cp -c "$source" "$part" || cp "$source" "$part"
    fi

    for attempt in $(seq 1 30); do
        size="$(stat -f %z "$part")"
        if (( size > expected_bytes )); then
            echo "Partial file is larger than expected: $part" >&2
            exit 1
        fi
        if (( size == expected_bytes )); then
            break
        fi
        echo "$name: resuming at $size / $expected_bytes bytes (attempt $attempt)"
        if curl --fail --location --proto '=https' --proto-redir '=https' \
            --continue-at - --output "$part" \
            --connect-timeout 20 --speed-limit 1024 --speed-time 60 \
            --progress-bar "$BASE$name"; then
            break
        fi
        echo "Connection interrupted; saved $part. Retrying in 3 seconds..." >&2
        sleep 3
    done

    size="$(stat -f %z "$part")"
    if [[ "$size" != "$expected_bytes" ]]; then
        echo "Incomplete: $part ($size / $expected_bytes bytes). Rerun this script later." >&2
        exit 1
    fi
    actual="$(shasum -a 256 "$part" | awk '{print $1}')"
    if [[ "$actual" != "$expected_sha" ]]; then
        echo "SHA-256 mismatch for $part; keeping it for inspection." >&2
        exit 1
    fi
    mv "$part" "$final"
    echo "Verified: $final"
}

resume_shard model-00001-of-00002.safetensors \
    bd64914bb159830648d444dec435236c2690214124761e78ece98d1ef1ee75af \
    5367402100 bd64914bb159830648d444dec435236c2690214124761e78ece98d1ef1ee75af
resume_shard model-00002-of-00002.safetensors \
    c3b207c1a3ebafc136664dba65b3f474f73191634428b8380204e647fc844b89 \
    1252261023 c3b207c1a3ebafc136664dba65b3f474f73191634428b8380204e647fc844b89

echo "TranslateGemma files are ready in $MODEL_DIR"
