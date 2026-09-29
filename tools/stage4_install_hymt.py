#!/usr/bin/env python3
"""Fetch the pinned local MLX Hy-MT2 snapshot and verify the model weights."""
import hashlib
import pathlib

from huggingface_hub import snapshot_download

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "Hy-MT2-1.8B-4bit"
REPO = "mlx-community/Hy-MT2-1.8B-4bit"
REVISION = "e5c6fe56c7b3bc77fae5ae92db31f2178f1e6912"
WEIGHT_SHA256 = "a9cecbc77050b86b2fa3df3a8941d34ed3585cdbcce07bd64b3da289d50537c6"
FILES = ("config.json", "generation_config.json", "chat_template.jinja",
         "tokenizer.json", "tokenizer_config.json", "model.safetensors",
         "model.safetensors.index.json", "mlx_manifest.json", "LICENSE.txt")


def main():
    snapshot_download(repo_id=REPO, revision=REVISION, local_dir=str(MODEL),
                      allow_patterns=list(FILES))
    weight_path = MODEL / "model.safetensors"
    digest = hashlib.sha256(weight_path.read_bytes()).hexdigest()
    if digest != WEIGHT_SHA256:
        raise SystemExit(f"Hy-MT2 weights SHA-256 mismatch: {digest}")
    print(f"Verified {REPO}@{REVISION}: {digest}")


if __name__ == "__main__":
    main()
