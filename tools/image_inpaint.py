#!/usr/bin/env python3
"""Remove OCR text from an image with a glyph-shaped OpenCV inpaint mask.

Vision OCR boxes use normalized bottom-left coordinates. The tool thresholds
each requested box locally, so the mask follows dark glyph strokes instead of
painting over the full rectangular line box. It defaults to Cyrillic text
except cooking-time patterns such as ``9 мин``; plain numeric price boxes have
no Cyrillic and are skipped.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterable, Sequence

import cv2
import numpy as np


CYRILLIC = re.compile(r"[А-Яа-яЁё]")
TIME_VALUE = re.compile(r"^\s*\d+\s*(?:мин(?:ут(?:а|ы))?|min(?:ute)?s?)\b", re.IGNORECASE)


def _rect_from_box(box: Sequence[float], width: int, height: int, origin: str) -> tuple[int, int, int, int]:
    x, y, bw, bh = (float(value) for value in box)
    left = int(np.floor(x * width))
    right = int(np.ceil((x + bw) * width))
    if origin == "bottom-left":
        top = int(np.floor((1.0 - y - bh) * height))
        bottom = int(np.ceil((1.0 - y) * height))
    elif origin == "top-left":
        top = int(np.floor(y * height))
        bottom = int(np.ceil((y + bh) * height))
    else:
        raise ValueError("origin must be 'bottom-left' or 'top-left'")
    return max(0, left), max(0, top), min(width, right), min(height, bottom)


def build_glyph_mask(
    image: np.ndarray,
    boxes: Iterable[dict[str, Any]],
    *,
    include_texts: set[str] | None = None,
    include_times: bool = False,
    exclude_indices: set[int] | None = None,
    protect_boxes: Iterable[Sequence[float]] = (),
    origin: str = "bottom-left",
    padding: int = 1,
    dilation: int = 8,
    max_otsu_threshold: int = 230,
) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Create a uint8 0/255 mask from OCR box dicts with ``text``/``bbox``.

    ``include_texts`` opts into exact OCR strings. If omitted, Cyrillic boxes
    are selected except strings matching a cooking-time pattern. ``protect_boxes`` uses the same
    normalized coordinate convention and clears those pixels after dilation.
    Otsu thresholding is per box; the upper clamp avoids treating pale paper
    texture as foreground on low-contrast scans. A small elliptical dilation
    catches anti-aliased fringes while retaining significantly more backdrop
    than an OCR-box rectangle.
    """
    if image is None or image.ndim < 2:
        raise ValueError("image must be a decoded OpenCV image")
    height, width = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    mask = np.zeros((height, width), dtype=np.uint8)
    excluded = exclude_indices or set()
    selected: list[dict[str, Any]] = []

    for item in boxes:
        text = str(item.get("text", ""))
        index = int(item.get("index", -1))
        if index in excluded:
            continue
        if include_texts is None:
            if (not CYRILLIC.search(text) and not (include_times and TIME_VALUE.search(text))) or (TIME_VALUE.search(text) and not include_times):
                continue
        elif text not in include_texts:
            continue
        if "bbox" not in item:
            continue
        left, top, right, bottom = _rect_from_box(item["bbox"], width, height, origin)
        if right <= left or bottom <= top:
            continue
        x0, y0 = max(0, left - padding), max(0, top - padding)
        x1, y1 = min(width, right + padding), min(height, bottom + padding)
        crop = gray[y0:y1, x0:x1]
        threshold, binary = cv2.threshold(
            crop, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU
        )
        threshold = min(float(threshold), float(max_otsu_threshold))
        binary = cv2.inRange(crop, 0, int(threshold))

        # Discard isolated sensor/texture specks while preserving punctuation.
        count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
        clean = np.zeros_like(binary)
        for component in range(1, count):
            area = int(stats[component, cv2.CC_STAT_AREA])
            if area >= 2:
                clean[labels == component] = 255
        if dilation > 0:
            kernel_size = dilation * 2 + 1
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))
            clean = cv2.dilate(clean, kernel, iterations=1)
        mask[y0:y1, x0:x1] = cv2.max(mask[y0:y1, x0:x1], clean)
        selected.append({"index": index, "text": text, "otsu_threshold": threshold})

    for box in protect_boxes:
        left, top, right, bottom = _rect_from_box(box, width, height, origin)
        if right > left and bottom > top:
            mask[top:bottom, left:right] = 0
    return mask, selected


def inpaint_image(
    image_path: str | Path,
    boxes: Iterable[dict[str, Any]],
    output_path: str | Path,
    *,
    method: str = "telea",
    radius: float = 7.0,
    include_texts: set[str] | None = None,
    include_times: bool = False,
    exclude_indices: set[int] | None = None,
    protect_boxes: Iterable[Sequence[float]] = (),
    origin: str = "bottom-left",
    padding: int = 1,
    dilation: int = 8,
) -> dict[str, Any]:
    """Clean OCR text boxes and save a PNG. Returns selection/mask metadata."""
    source = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
    if source is None:
        raise ValueError(f"could not read image: {image_path}")
    mask, selected = build_glyph_mask(
        source,
        boxes,
        include_texts=include_texts,
        include_times=include_times,
        exclude_indices=exclude_indices,
        protect_boxes=protect_boxes,
        origin=origin,
        padding=padding,
        dilation=dilation,
    )
    flag = {"telea": cv2.INPAINT_TELEA, "ns": cv2.INPAINT_NS}.get(method.lower())
    if flag is None:
        raise ValueError("method must be 'telea' or 'ns'")
    result = cv2.inpaint(source, mask, float(radius), flag)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(destination), result):
        raise OSError(f"could not write image: {destination}")
    return {
        "output": str(destination),
        "image_size": [int(source.shape[1]), int(source.shape[0])],
        "mask_pixels": int(cv2.countNonZero(mask)),
        "mask_ratio": float(cv2.countNonZero(mask) / mask.size),
        "selected_boxes": selected,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="source image path")
    parser.add_argument("boxes_json", help="Vision JSON file or a JSON array of {text,bbox,index}")
    parser.add_argument("output", help="output PNG path")
    parser.add_argument("--method", choices=("telea", "ns"), default="telea")
    parser.add_argument("--radius", type=float, default=7.0)
    parser.add_argument("--padding", type=int, default=1)
    parser.add_argument("--dilation", type=int, default=8)
    parser.add_argument("--include-times", action="store_true", help="also erase localized cooking-time labels")
    parser.add_argument("--exclude-index", type=int, action="append", default=[])
    parser.add_argument("--protect-box", nargs=4, type=float, action="append", default=[],
                        metavar=("X", "Y", "W", "H"), help="normalized protected region")
    parser.add_argument("--origin", choices=("bottom-left", "top-left"), default="bottom-left")
    args = parser.parse_args()
    payload = json.loads(Path(args.boxes_json).read_text(encoding="utf-8"))
    boxes = payload.get("boxes", payload) if isinstance(payload, dict) else payload
    report = inpaint_image(
        args.image, boxes, args.output,
        method=args.method, radius=args.radius,
        include_times=args.include_times,
        exclude_indices=set(args.exclude_index), protect_boxes=args.protect_box,
        origin=args.origin, padding=args.padding, dilation=args.dilation,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
