#!/usr/bin/env python3
"""Download and install pinned offline assets; never called by the inference server."""
import hashlib
import json
import os
import pathlib
import subprocess
import urllib.parse
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODEL_DIR = pathlib.Path(os.environ.get("TRANSLATOR_MODEL_DIR", ROOT / "models"))
INDEX = ROOT / "references/argospm-index/index.json"
ROUTES = {("ru", "en"), ("en", "zh"), ("en", "ru"), ("zh", "en")}
MODEL_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin"
MODEL_SHA1 = "e050f7970618a659205450ad97eb95a18d69c9ee"


def download(url, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    temporary = destination.with_suffix(destination.suffix + ".part")
    print(f"Downloading {url} -> {destination}", flush=True)
    subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                    "--retry", "3", "--connect-timeout", "20", "--output", str(temporary), url], check=True)
    temporary.replace(destination)


def main():
    if not INDEX.exists():
        raise SystemExit(f"Pinned Argos index missing: {INDEX}")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    model = MODEL_DIR / "ggml-large-v3-turbo-q5_0.bin"
    download(MODEL_URL, model)
    digest = hashlib.sha1()
    with model.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    sha1 = digest.hexdigest()
    if sha1 != MODEL_SHA1:
        raise SystemExit(f"Whisper model SHA-1 mismatch: {sha1}")
    print(f"Whisper model OK: {model.stat().st_size} bytes SHA-1 {sha1}")

    import argostranslate.package
    entries = json.loads(INDEX.read_text())
    for source, target in sorted(ROUTES):
        package = next((item for item in entries if item["from_code"] == source and item["to_code"] == target
                        and item["package_version"] == "1.9"), None)
        if package is None or len(package.get("links", [])) != 1:
            raise SystemExit(f"Pinned Argos 1.9 package missing/ambiguous: {source}-{target}")
        filename = pathlib.Path(__import__("urllib.parse", fromlist=["urlparse"]).urlparse(package["links"][0]).path).name
        asset = MODEL_DIR / filename
        download(package["links"][0], asset)
        with zipfile.ZipFile(asset) as archive:
            if archive.testzip() is not None:
                raise SystemExit(f"Corrupt Argos model: {asset}")
            model_readme = next((n for n in archive.namelist() if pathlib.PurePosixPath(n).name.lower() == "readme.md"), None)
            if model_readme:
                notes = archive.read(model_readme).decode("utf-8", errors="replace")
                sidecar = asset.with_suffix(asset.suffix + ".README.md")
                sidecar.write_text(notes)
        argostranslate.package.install_from_path(str(asset))
        digest_obj = hashlib.sha256()
        with asset.open("rb") as asset_stream:
            for block in iter(lambda: asset_stream.read(1024 * 1024), b""):
                digest_obj.update(block)
        digest = digest_obj.hexdigest()
        print(f"Argos {source}->{target} OK: {asset.stat().st_size} bytes SHA-256 {digest}")


if __name__ == "__main__":
    main()
