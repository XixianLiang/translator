#!/usr/bin/env python3
"""Real local HTTP integration test: Vision OCR + Hy-MT2 + image render."""
import argparse
import base64
import json
import pathlib
import sys
import threading
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from image_translation_server import ImageServer
from stage3_mock_server import Handler
from stage4_local_engine import LocalInference

EXPECTED_PRICES = ["510", "680", "630", "700", "610", "650", "650", "580", "550", "250", "270", "270"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=pathlib.Path, default=ROOT / "test.png")
    parser.add_argument("--route", choices=("ru-zh", "ru-en"), default="ru-zh")
    parser.add_argument("--output-dir", type=pathlib.Path, default=ROOT / "models" / "image_translation" / "results")
    args = parser.parse_args()
    image_bytes = args.image.read_bytes()
    engine = LocalInference()
    engine.validate_ready(require_whisper=False)
    server = ImageServer(("127.0.0.1", 0), Handler, engine)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://{host}:{port}/health", timeout=10) as response:
            assert json.loads(response.read())["mode"] == "vision-hymt-image"
        request = urllib.request.Request(f"http://{host}:{port}/image", data=image_bytes, method="POST",
                                         headers={"Content-Type": "image/png", "X-Translation-Route": args.route})
        with opener.open(request, timeout=900) as response:
            payload = json.loads(response.read())
        rows = [r for r in payload["rows"] if r["kind"] == "menu_item"]
        if rows and args.image.resolve() == (ROOT / "test.png").resolve():
            assert [r["price"] for r in rows] == EXPECTED_PRICES, [r["price"] for r in rows]
            assert all(r["time"] == "9 мин" for r in rows)
            assert all(r["time_translation"] == ("9 min" if args.route == "ru-en" else "9分钟") for r in rows)
            pepperoni = next(r for r in rows if r["price"] == "630")
            assert pepperoni["source_ocr_parts"] == ["ПЕППЕРОНИ", "С КРАСНЫМ ЛУКОМ -"]
            assert pepperoni["translation_input"] == "ПЕППЕРОНИ С КРАСНЫМ ЛУКОМ"
        elif rows:
            assert all(r["price"] for r in rows), "structured rows need prices"
            assert all(r["time"] == "" for r in rows), "price-only menu should not invent cooking times"
        else:
            rows = [r for r in payload["rows"] if r["kind"] == "text"]
            assert rows, "generic Russian image returned no text regions"
        assert all(r["translation"] for r in rows)
        assert all(r["rendered"] or r["review_required"] for r in rows)

        args.output_dir.mkdir(parents=True, exist_ok=True)
        image_path = args.output_dir / f"{args.image.stem}_{args.route}_translated.png"
        image_path.write_bytes(base64.b64decode(payload["rendered_image_base64"]))
        metadata = {k: v for k, v in payload.items() if k != "rendered_image_base64"}
        json_path = args.output_dir / f"{args.image.stem}_{args.route}_result.json"
        json_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"HTTP: POST /image {len(image_bytes)} bytes image/png -> {args.route}")
        print(f"OCR: {len(payload['ocr_boxes'])} boxes, {payload['vision_ocr_seconds']:.3f}s; rows: {len(rows)}")
        print(f"Dimensions: source={payload['source_image_size']} processed={payload['image_size']} scale={payload['scale_factors']}")
        print(f"Inpaint: {payload['inpaint']['seconds']:.3f}s; mask={payload['inpaint']['mask_ratio']:.1%}; review={payload['needs_review_count']}")
        print(f"Total: {payload['total_seconds']:.3f}s; image sha256={payload['rendered_image_sha256']}")
        for row in [r for r in payload["rows"] if r["kind"] == "heading"] + rows:
            print(f"row={row['row']:02d} conf={row['confidence']:.2f} review={row['review_required']} "
                  f"source={row['source_text']} | translation={row['translation']} | "
                  f"price={row['price']} time={row['time']} localized_time={row.get('time_translation','')} rendered={row['rendered']} "
                  f"mode={row.get('translation_mode','')} warning={row['quality_warning']}")
        print(f"Image: {image_path}\nMetadata: {json_path}")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()
