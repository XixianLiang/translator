#!/usr/bin/env python3
"""Local Russian OCR smoke test for the official PP-OCRv5 mobile models.

Runs the supplied image (default: repository test.png) and a generated, known-text
Russian image. Writes full line polygons, recognition scores, raw PaddleOCR JSON,
annotated previews, timing, and peak RSS under models/paddleocr_ru_smoke/results/.
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import sys
import time
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
MODEL_ROOT = ROOT / "models" / "paddleocr_ru"
DET_NAME = "PP-OCRv5_mobile_det"
REC_NAME = "eslav_PP-OCRv5_mobile_rec"
DET_DIR = MODEL_ROOT / f"{DET_NAME}_infer"
REC_DIR = MODEL_ROOT / f"{REC_NAME}_infer"
MODEL_URLS = {
    DET_NAME: "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-OCRv5_mobile_det_infer.tar",
    REC_NAME: "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/eslav_PP-OCRv5_mobile_rec_infer.tar",
}
KNOWN_LINES = ["ПРОВЕРКА РУССКОГО ТЕКСТА", "Санкт-Петербург 18:45", "Цена: 510 руб."]
MENU_REFERENCE = [
    ("МАРГАРИТА", "510"),
    ("С МОРЕПРОДУКТАМИ", "680"),
    ("ПЕППЕРОНИ С КРАСНЫМ ЛУКОМ", "630"),
    ("С ШЕЙКОЙ КОППА", "700"),
    ("4 СЫРА", "610"),
    ("С ВЕТЧИНОЙ И ГРИБАМИ", "650"),
    ("С ВЕТЧИНОЙ И СЛИВКАМИ", "650"),
    ("КАРБОНАРА", "580"),
    ("ОВОЩНАЯ", "550"),
    ("ФОКАЧЧА С РОЗМАРИНОМ", "250"),
    ("ФОКАЧЧА С ПАРМЕЗАНОМ", "270"),
    ("ФОКАЧЧА С СОУСОМ ПЕСТО", "270"),
]


def peak_rss_mb() -> float:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux and the usual BSDs report KiB.
    if sys.platform == "darwin":
        return value / (1024 * 1024)
    return value / 1024


def generate_known_image(path: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1600, 560), "white")
    draw = ImageDraw.Draw(image)
    font_paths = [
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    font = None
    for candidate in font_paths:
        if Path(candidate).exists():
            font = ImageFont.truetype(candidate, 72)
            break
    if font is None:
        font = ImageFont.truetype("DejaVuSans.ttf", 72)
    y = 30
    for line in KNOWN_LINES:
        draw.text((40, y), line, fill="#101010", font=font)
        y += 145
    image.save(path)


def jsonable(value: Any) -> Any:
    if hasattr(value, "tolist"):
        return value.tolist()
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            pass
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def unpack_result(result: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = getattr(result, "json", {})
    if callable(raw):
        raw = raw()
    raw = jsonable(raw)
    if not isinstance(raw, dict):
        raw = {}
    data = raw.get("res", raw)
    if not isinstance(data, dict):
        data = {}
    polygons = data.get("rec_polys") or data.get("dt_polys") or []
    texts = data.get("rec_texts") or []
    scores = data.get("rec_scores") or []
    boxes = []
    for i, text in enumerate(texts):
        poly = polygons[i] if i < len(polygons) else None
        score = scores[i] if i < len(scores) else None
        boxes.append({"index": i, "text": str(text), "score": score, "polygon": poly})
    return raw, {"boxes": boxes, "input_path": data.get("input_path")}


def annotate(source: Path, destination: Path, boxes: list[dict[str, Any]]) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(source).convert("RGB")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", max(14, image.width // 80))
    except OSError:
        font = ImageFont.load_default()
    for box in boxes:
        poly = box.get("polygon")
        if not poly:
            continue
        points = [(int(p[0]), int(p[1])) for p in poly]
        draw.line(points + [points[0]], fill="#ed2939", width=max(2, image.width // 700))
        x, y = min(p[0] for p in points), min(p[1] for p in points)
        score = box.get("score")
        label = f"{box['text']}  {score:.2f}" if isinstance(score, (int, float)) else box["text"]
        draw.text((x, max(0, y - image.width // 40)), label, fill="#a40000", font=font, stroke_width=1, stroke_fill="white")
    image.save(destination)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, default=ROOT / "test.png", help="real Russian image; defaults to test.png")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "models" / "paddleocr_ru_smoke" / "results")
    parser.add_argument("--menu-reference", action="store_true", help="include user-provided menu reference in the report")
    args = parser.parse_args()
    if not args.image.is_file():
        parser.error(f"image does not exist: {args.image}")
    for folder in (DET_DIR, REC_DIR):
        if not folder.is_dir():
            parser.error(f"model folder missing: {folder}; download/extract the official tar listed in MODEL_URLS")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    known_image = args.output_dir / "known_ru_text.png"
    generate_known_image(known_image)

    rss_before = peak_rss_mb()
    import paddle
    from paddleocr import PaddleOCR

    paddle.set_device("cpu")
    init_start = time.perf_counter()
    ocr = PaddleOCR(
        text_detection_model_name=DET_NAME,
        text_detection_model_dir=str(DET_DIR),
        text_recognition_model_name=REC_NAME,
        text_recognition_model_dir=str(REC_DIR),
        device="cpu",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    init_seconds = time.perf_counter() - init_start
    rss_after_init = peak_rss_mb()

    inputs = [("user_menu", args.image), ("known_clear", known_image)]
    report: dict[str, Any] = {
        "runtime": {"python": sys.version.split()[0], "platform": platform.platform(), "paddle": paddle.__version__},
        "models": {
            "detection": {"name": DET_NAME, "path": str(DET_DIR), "url": MODEL_URLS[DET_NAME]},
            "recognition": {"name": REC_NAME, "path": str(REC_DIR), "url": MODEL_URLS[REC_NAME]},
        },
        "initialization_seconds": init_seconds,
        "peak_rss_after_init_mb": rss_after_init,
        "peak_rss_delta_after_init_mb": max(0.0, rss_after_init - rss_before),
        "images": {},
    }
    for name, path in inputs:
        start = time.perf_counter()
        results = list(ocr.predict(str(path)))
        elapsed = time.perf_counter() - start
        raw, parsed = unpack_result(results[0]) if results else ({}, {"boxes": []})
        parsed["image_path"] = str(path.resolve())
        parsed["inference_seconds"] = elapsed
        parsed["raw_paddle_result"] = raw
        report["images"][name] = parsed
        annotate(path, args.output_dir / f"{name}_annotated.png", parsed["boxes"])
        print(f"\n[{name}] {path} — {elapsed:.3f}s, {len(parsed['boxes'])} recognized regions")
        for box in parsed["boxes"]:
            score = box["score"]
            score_text = f"{score:.4f}" if isinstance(score, (int, float)) else "n/a"
            print(f"  #{box['index']:02d} score={score_text} box={box['polygon']} text={box['text']}")

    report["peak_rss_after_all_images_mb"] = peak_rss_mb()
    report["peak_rss_delta_after_all_images_mb"] = max(0.0, report["peak_rss_after_all_images_mb"] - rss_before)
    if args.menu_reference:
        report["menu_reference"] = [{"dish": dish, "price": price, "time": "9 мин"} for dish, price in MENU_REFERENCE]
    out_json = args.output_dir / "raw_results.json"
    out_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nReport: {out_json}\nPeak RSS: {report['peak_rss_after_all_images_mb']:.1f} MB (delta {report['peak_rss_delta_after_all_images_mb']:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
