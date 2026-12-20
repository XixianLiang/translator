"""Vision-backed Russian menu OCR and local Hy-MT2 image translation."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VISION_SCRIPT = ROOT / "tools" / "ocr_vision_smoke.swift"
RENDER_SCRIPT = ROOT / "tools" / "render_translated_image.swift"
BIN_DIR = ROOT / "models" / "image_translation" / "bin"
VISION_BIN = BIN_DIR / "ocr_vision"
RENDER_BIN = BIN_DIR / "render_translated_image"
ROUTES = {"ru-zh": "zh", "ru-en": "en"}
PRICE_RE = re.compile(r"^\d{2,5}(?:[.,]\d{1,2})?$")
TIME_RE = re.compile(r"^\d{1,2}\s*(?:мин(?:\.|ут(?:а|ы)?)?|min(?:utes?)?)$", re.IGNORECASE)
LOW_CONFIDENCE = 0.75


class ImageInputError(ValueError):
    def __init__(self, code: str, message: str, http_status: int = 400):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _center_px(box, height):
    x, y, w, h = box["bbox"]
    return (1.0 - (y + h / 2)) * height


def _price_column(boxes, height):
    candidates = [box for box in boxes if PRICE_RE.fullmatch(box["text"].strip())]
    if len(candidates) < 2:
        return []
    widths = sorted(box["bbox"][2] for box in candidates)
    x_tolerance = max(0.006, widths[len(widths) // 2] * 1.5)
    sorted_x = sorted(candidates, key=lambda box: box["bbox"][0] + box["bbox"][2] / 2)
    clusters = []
    for box in sorted_x:
        center = box["bbox"][0] + box["bbox"][2] / 2
        if clusters and center - clusters[-1][-1]["bbox"][0] - clusters[-1][-1]["bbox"][2] / 2 <= x_tolerance:
            clusters[-1].append(box)
        else:
            clusters.append([box])
    cluster = max(clusters, key=len)
    if len(cluster) < 2:
        return []
    centers = sorted(_center_px(box, height) for box in cluster)
    gaps = sorted(centers[i + 1] - centers[i] for i in range(len(centers) - 1))
    row_gap = gaps[len(gaps) // 2] if gaps else height * 0.03
    text_boxes = [box for box in boxes if re.search(r"[А-Яа-яЁё]", box["text"])]
    median_text_height = sorted((box["bbox"][3] * height for box in text_boxes))[len(text_boxes) // 2] if text_boxes else 0
    alignment_tolerance = max(row_gap * 0.30, median_text_height * 1.5)
    col_x = sorted(box["bbox"][0] + box["bbox"][2] / 2 for box in cluster)[len(cluster) // 2]
    aligned_labels = sum(
        1 for box in text_boxes
        if box["bbox"][0] + box["bbox"][2] / 2 < col_x and
        min(abs(_center_px(box, height) - center) for center in centers) <= alignment_tolerance
    )
    return cluster if aligned_labels >= 2 else []


def _erase_box(box):
    x, y, w, h = box["bbox"]
    margin = 0.003
    return [max(0, x - margin), max(0, y - margin), min(0.995 - x, w + margin * 2),
            min(0.995 - y, h + margin * 2)]


def _paint_box(boxes):
    adjusted = []
    for box in boxes:
        x, y, w, h = box["bbox"]
        adjusted.append((x, y, w, h))
    left = min(a[0] for a in adjusted)
    bottom = min(a[1] for a in adjusted)
    right = max(a[0] + a[2] for a in adjusted)
    top = max(a[1] + a[3] for a in adjusted)
    pad = 0.003
    return [max(0, left - pad), max(0, bottom - pad), min(0.995 - left, right - left + pad * 2),
            min(0.995 - bottom, top - bottom + pad * 2)]


def _localized_time(value, route):
    match = re.search(r"\d+", value)
    if not match:
        return ""
    return f"{match.group()} min" if route == "ru-en" else f"{match.group()}分钟"


def ensure_compiled_tools():
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    for source, binary in ((VISION_SCRIPT, VISION_BIN), (RENDER_SCRIPT, RENDER_BIN)):
        if not binary.exists() or binary.stat().st_mtime < source.stat().st_mtime:
            subprocess.run(["swiftc", "-O", str(source), "-o", str(binary)], check=True,
                           capture_output=True, text=True, timeout=180)


def _ocr(image_path: Path):
    ensure_compiled_tools()
    try:
        completed = subprocess.run([str(VISION_BIN), str(image_path), "auto", "--json"],
                                   check=True, capture_output=True, text=True, timeout=90)
    except subprocess.CalledProcessError as exc:
        if "image_pixel_limit_exceeded" in exc.stderr:
            raise ImageInputError("image_pixel_limit_exceeded", exc.stderr.strip(), 422) from exc
        raise ImageInputError("invalid_image", "Image could not be decoded by Vision") from exc
    result = json.loads(completed.stdout)
    if not result.get("boxes"):
        raise RuntimeError("Vision did not find any text")
    return result


def group_menu_rows(ocr):
    """Pair each dish-name block with the nearest price/time row by vertical center."""
    width, height = ocr["image_size"]
    boxes = ocr["boxes"]
    structured = _group_vision_document_table(ocr, width, height)
    if structured is not None:
        return structured
    prices = _price_column(boxes, height)
    if len(prices) < 2:
        return _group_general_text(boxes, height)
    anchors = sorted(prices, key=lambda b: _center_px(b, height))
    rows = []
    for index, price in enumerate(anchors):
        center = _center_px(price, height)
        previous_center = _center_px(anchors[index - 1], height) if index else None
        next_center = _center_px(anchors[index + 1], height) if index + 1 < len(anchors) else None
        top = center - ((center - previous_center) / 2 if previous_center is not None else (next_center - center) / 2)
        bottom = center + ((next_center - center) / 2 if next_center is not None else (center - previous_center) / 2)
        rows.append({"price_box": price, "center": center, "top": max(0, top), "bottom": min(height, bottom), "parts": []})

    times = [b for b in boxes if TIME_RE.fullmatch(b["text"].strip())]
    for item in times:
        row = min(rows, key=lambda r: abs(r["center"] - _center_px(item, height)))
        row.setdefault("time_box", item)

    price_x = min(price["bbox"][0] + price["bbox"][2] / 2 for price in prices)
    # Pair nearby text on the label side of the inferred numeric column.
    for item in boxes:
        x, y, w, h = item["bbox"]
        if x + w / 2 >= price_x or item in prices or item in times:
            continue
        center = _center_px(item, height)
        row = min(rows, key=lambda r: abs(r["center"] - center))
        if row["top"] <= center <= row["bottom"]:
            row["parts"].append(item)

    result = []
    heading_boxes = [b for b in boxes if b["bbox"][0] + b["bbox"][2] / 2 < price_x and
                     _center_px(b, height) < rows[0]["top"] and
                     not PRICE_RE.fullmatch(b["text"].strip()) and
                     not TIME_RE.fullmatch(b["text"].strip())]
    for heading in heading_boxes:
        x, y, w, h = heading["bbox"]
        confidence = float(heading["confidence"])
        result.append({"row": 0, "kind": "heading", "source_text": heading["text"].strip(),
                       "source_ocr_parts": [heading["text"].strip()], "translation_input": heading["text"].strip(),
                       "confidence": confidence, "review_required": False,
                       "manual_review_recommended": confidence < LOW_CONFIDENCE,
                       "price": "", "time": "", "bbox": [heading["bbox"]],
                       "erase_bboxes": [_erase_box(heading)], "paint_bbox": _paint_box([heading]),
                       "translation": None, "rendered": False,
                       "quality_warning": "OCR confidence is low; translated text is shown with a review warning."
                       if confidence < LOW_CONFIDENCE else ""})
    for index, row in enumerate(rows, start=1):
        parts = sorted(row["parts"], key=lambda b: _center_px(b, height))
        if not parts:
            continue
        raw_parts = [p["text"].strip() for p in parts]
        translation_input = " ".join(raw_parts)
        confidences = [float(p["confidence"]) for p in parts]
        confidence = min(confidences)
        # Erase each detected source line independently. The joined translated
        # phrase is laid out in the union so a wrapped name stays in its row.
        result.append({
            "row": index,
            "kind": "menu_item",
            "source_text": " ".join(raw_parts),
            "source_ocr_parts": raw_parts,
            "translation_input": translation_input,
            "confidence": confidence,
            "review_required": False,
            "manual_review_recommended": confidence < LOW_CONFIDENCE,
            "price": row["price_box"]["text"].strip(),
            "time": row.get("time_box", {}).get("text", "").strip(),
            "bbox": [p["bbox"] for p in parts],
            "erase_bboxes": [_erase_box(p) for p in parts],
            "paint_bbox": _paint_box(parts),
            "translation": None,
            "rendered": False,
            "quality_warning": "" if confidence >= LOW_CONFIDENCE else "OCR confidence is low; translated text is shown with a review warning.",
        })
    return sorted(result, key=lambda r: r["row"])


def _group_vision_document_table(ocr, width, height):
    """Use Vision's table rows/cells for menu association; line OCR still supplies tight paint boxes."""
    def normalized_text(value):
        return re.sub(r"[^0-9a-zа-яё]+", "", value.lower())

    tables = ocr.get("document_tables", [])
    boxes = ocr.get("boxes", [])
    for table in tables:
        table_rows = table.get("rows", [])
        if len(table_rows) < 3 or any(len(row) < 3 for row in table_rows):
            continue
        product_rows = [row for row in table_rows if PRICE_RE.fullmatch(row[1]["text"].strip()) and
                        TIME_RE.fullmatch(row[2]["text"].strip())]
        if len(product_rows) < 2:
            continue
        result = []
        for index, cells in enumerate(table_rows):
            item_cell, price_cell, time_cell = cells[:3]
            cell_text = item_cell["text"].strip()
            if not cell_text:
                continue
            cell_x, cell_y, cell_w, cell_h = item_cell["bbox"]
            line_parts = []
            for box in boxes:
                x, y, w, h = box["bbox"]
                cx, cy = x + w / 2, y + h / 2
                if cell_x <= cx <= cell_x + cell_w and cell_y <= cy <= cell_y + cell_h:
                    if re.search(r"[А-Яа-яЁё]", box["text"]):
                        line_parts.append(box)
            line_parts.sort(key=lambda b: _center_px(b, height))
            raw_parts = [part["text"].strip() for part in line_parts] or [cell_text]
            is_heading = index == 0 and not PRICE_RE.fullmatch(price_cell["text"].strip())
            if is_heading:
                parts = line_parts
                if parts:
                    erase_boxes = [_erase_box(part) for part in parts]
                    paint_box = _paint_box(parts)
                    confidence = min(float(part["confidence"]) for part in parts)
                    bboxes = [part["bbox"] for part in parts]
                else:
                    x, y, w, h = item_cell["bbox"]
                    erase_boxes = [[x, y, w, h]]
                    paint_box = [x, y, w, h]
                    confidence = float(item_cell.get("confidence", 0))
                    bboxes = [item_cell["bbox"]]
                heading_confidence = float(confidence)
                result.append({"row": 0, "kind": "heading", "source_text": " ".join(raw_parts),
                               "source_table_text": cell_text, "source_ocr_parts": raw_parts,
                               "translation_input": " ".join(raw_parts), "confidence": confidence,
                               "review_required": False,
                               "manual_review_recommended": heading_confidence < LOW_CONFIDENCE,
                               "price": "", "time": "",
                               "bbox": bboxes, "erase_bboxes": erase_boxes, "paint_bbox": paint_box,
                               "translation": None, "rendered": False,
                               "quality_warning": "OCR confidence is low; translated text is shown with a review warning."
                               if heading_confidence < LOW_CONFIDENCE else ""})
                continue
            if not PRICE_RE.fullmatch(price_cell["text"].strip()) or not line_parts:
                continue
            price = price_cell["text"].strip()
            time_text = time_cell["text"].strip()
            time_x, time_y, time_w, time_h = time_cell["bbox"]
            time_parts = []
            for box in boxes:
                x, y, w, h = box["bbox"]
                cx, cy = x + w / 2, y + h / 2
                if time_x <= cx <= time_x + time_w and time_y <= cy <= time_y + time_h and TIME_RE.fullmatch(box["text"].strip()):
                    time_parts.append(box)
            time_parts.sort(key=lambda b: _center_px(b, height))
            raw_joined = " ".join(raw_parts)
            table_agrees = normalized_text(raw_joined) == normalized_text(cell_text)
            translation_input = " ".join(cell_text.split())
            confidence = min(float(part["confidence"]) for part in line_parts)
            cross_checked = confidence < LOW_CONFIDENCE and table_agrees
            line_tail = re.search(r"([^\w\s]+)\s*$", " ".join(raw_parts))
            table_tail = re.search(r"([^\w\s]+)\s*$", cell_text)
            symbol_mismatch = bool(line_tail and (not table_tail or line_tail.group(1) != table_tail.group(1)))
            review_required = False
            warning_parts = []
            if cross_checked:
                warning_parts.append("Line OCR confidence is low; Vision document-table text agrees, but review is recommended.")
            elif confidence < LOW_CONFIDENCE:
                warning_parts.append("OCR confidence is low; translated text is shown with a review warning.")
            if confidence < LOW_CONFIDENCE and not table_agrees:
                warning_parts.append("Vision document-table text differs; verify the recognized source and translation.")
            if symbol_mismatch:
                warning_parts.append("Line OCR contains a trailing symbol absent from the document-table text; nearby artwork may be changed.")
            warning = " ".join(warning_parts)
            result.append({"row": len([r for r in result if r["kind"] == "menu_item"]) + 1,
                           "kind": "menu_item", "source_text": " ".join(raw_parts),
                           "source_table_text": cell_text, "source_ocr_parts": raw_parts,
                           "translation_input": translation_input, "confidence": confidence,
                           "document_table_agrees": table_agrees,
                           "manual_review_recommended": confidence < LOW_CONFIDENCE or symbol_mismatch,
                           "review_required": review_required,
                           "price": price, "time": time_text,
                           "time_translation": "",
                           "time_erase_bboxes": [_erase_box(part) for part in time_parts],
                           "time_paint_bbox": _paint_box(time_parts) if time_parts else [],
                           "bbox": [part["bbox"] for part in line_parts],
                           "erase_bboxes": [_erase_box(part) for part in line_parts],
                           "paint_bbox": _paint_box(line_parts),
                           "translation": None, "rendered": False,
                           "quality_warning": warning})
        if result:
            return sorted(result, key=lambda r: r["row"])
    return None


def _group_general_text(boxes, height):
    """Fallback for ordinary Russian images with no price column: preserve line order."""
    lines = [b for b in boxes if re.search(r"[А-Яа-яЁё]", b["text"]) and
             not PRICE_RE.fullmatch(b["text"].strip()) and not TIME_RE.fullmatch(b["text"].strip())]
    lines.sort(key=lambda b: _center_px(b, height))
    groups = []
    for line in lines:
        x, y, w, h = line["bbox"]
        center = _center_px(line, height)
        if groups and center - groups[-1]["last_center"] <= max(0.025 * height, groups[-1]["max_height"] * 1.7):
            group = groups[-1]
            gx, gy, gw, gh = group["union"]
            overlap = min(gx + gw, x + w) - max(gx, x)
            if overlap > -0.015:
                group["parts"].append(line)
                group["last_center"] = center
                group["max_height"] = max(group["max_height"], h)
                group["union"] = [min(gx, x), min(gy, y), max(gx + gw, x + w) - min(gx, x),
                                  max(gy + gh, y + h) - min(gy, y)]
                continue
        groups.append({"parts": [line], "last_center": center, "max_height": h, "union": [x, y, w, h]})
    result = []
    for index, group in enumerate(groups, 1):
        parts = group["parts"]
        raw = [p["text"].strip() for p in parts]
        x, y, w, h = group["union"]
        conf = min(float(p["confidence"]) for p in parts)
        result.append({"row": index, "kind": "text", "source_text": " ".join(raw), "source_ocr_parts": raw,
                       "translation_input": " ".join(raw), "confidence": conf, "review_required": False,
                       "manual_review_recommended": conf < LOW_CONFIDENCE,
                       "price": "", "time": "", "bbox": [p["bbox"] for p in parts],
                       "erase_bboxes": [_erase_box(p) for p in parts],
                       "paint_bbox": _paint_box(parts),
                       "translation": None, "rendered": False,
                       "quality_warning": "" if conf >= LOW_CONFIDENCE else "OCR confidence is low; translated text is shown with a review warning."})
    return result


def _renderer(image_path: Path, spec_path: Path, output_path: Path):
    return subprocess.run([str(RENDER_BIN), str(image_path), str(spec_path), str(output_path)],
                          check=True, capture_output=True, text=True, timeout=90)


def _inpaint_source(image_path: Path, boxes, output_path: Path, metadata_path: Path):
    # The MLX venv intentionally remains lean; on this Mac OpenCV is installed
    # in the base Python. Allow an explicit interpreter override for deployments.
    import os
    python = os.environ.get("IMAGE_INPAINT_PYTHON", str(Path(sys.base_prefix) / "bin" / "python3"))
    command = [python, str(ROOT / "tools" / "image_inpaint.py"), str(image_path), str(metadata_path), str(output_path), "--include-times"]
    completed = subprocess.run(command, check=True, capture_output=True, text=True, timeout=90)
    return json.loads(completed.stdout)


def translate_and_render(image_bytes: bytes, route: str, engine):
    if route not in ROUTES:
        raise ValueError("Image translation supports Russian to Chinese or Russian to English only")
    if not image_bytes or len(image_bytes) > 12 * 1024 * 1024:
        raise ValueError("Image must be between 1 byte and 12 MiB")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="translator-image-") as temp_name:
        temp = Path(temp_name)
        uploaded_image = temp / "source-image"
        uploaded_image.write_bytes(image_bytes)
        # Create one upright/downscaled PNG and use the exact same pixels for
        # OCR, inpainting and final layout.
        empty_spec = temp / "empty.json"
        empty_spec.write_text("[]", encoding="utf-8")
        normalized = temp / "normalized.png"
        preprocess_started = time.monotonic()
        try:
            normalize_status = json.loads(_renderer(uploaded_image, empty_spec, normalized).stdout)
        except subprocess.CalledProcessError as exc:
            if "image_pixel_limit_exceeded" in exc.stderr:
                raise ImageInputError("image_pixel_limit_exceeded", exc.stderr.strip(), 422) from exc
            raise ImageInputError("invalid_image", "Image could not be decoded or normalized") from exc
        preprocess_seconds = round(time.monotonic() - preprocess_started, 3)
        ocr = _ocr(normalized)
        ocr["source_image_size"] = normalize_status.get("source_image_size", ocr["image_size"])
        ocr["scale_factors"] = normalize_status.get("scale_factors", [1.0, 1.0])
        rows = group_menu_rows(ocr)
        section = next((row["source_text"] for row in rows if row["kind"] == "heading"), "menu")
        menu_rows = [row for row in rows if row["kind"] == "menu_item"]
        for row in menu_rows:
            row["translation_id"] = f"row_{row['row']:02d}"
        context = " | ".join(row["translation_input"] for row in rows[:])
        if menu_rows:
            request_items = [{"id": row["translation_id"], "text": row["translation_input"]} for row in menu_rows]
            try:
                batch = engine.translate_menu_items(request_items, route, section=section + "; neighboring OCR: " + context)
                for row in menu_rows:
                    translated = batch[row["translation_id"]]
                    row["translation"] = translated["text"].strip()
                    row["translation_mode"] = translated["mode"]
            except Exception as exc:
                # Never turn a failed structured block into unrelated single-row
                # requests: preserve the source image and make the whole block
                # explicitly reviewable instead.
                message = f"Menu block translation failed validation; original kept ({type(exc).__name__})."
                for row in menu_rows:
                    row["translation"] = None
                    row["review_required"] = True
                    row["translation_mode"] = "batch-failed"
                    row["quality_warning"] = (row["quality_warning"] + " " if row["quality_warning"] else "") + message
        text_rows = [row for row in rows if row["kind"] == "text"]
        if text_rows:
            for index, row in enumerate(text_rows, 1):
                row["translation_id"] = f"block_{index:02d}"
            request_items = [{"id": row["translation_id"], "text": row["translation_input"]} for row in text_rows]
            try:
                batch = engine.translate_image_blocks(request_items, route, context=context)
                for row in text_rows:
                    translated = batch[row["translation_id"]]
                    row["translation"] = translated["text"].strip()
                    row["translation_mode"] = translated["mode"]
            except Exception as exc:
                message = f"Image text block translation failed validation; original kept ({type(exc).__name__})."
                for row in text_rows:
                    row["translation"] = None
                    row["review_required"] = True
                    row["translation_mode"] = "batch-failed"
                    row["quality_warning"] = (row["quality_warning"] + " " if row["quality_warning"] else "") + message
        for row in rows:
            if row["kind"] == "heading":
                try:
                    translated = engine.translate_text(row["translation_input"], route)
                    row["translation"] = translated["text"].strip()
                    row["translation_mode"] = "direct"
                    model_warning = translated.get("quality_warning", "")
                    if model_warning:
                        row["quality_warning"] = " ".join(part for part in (row["quality_warning"], model_warning) if part)
                except Exception as exc:
                    row["translation"] = None
                    row["review_required"] = True
                    row["translation_mode"] = "failed"
                    row["quality_warning"] = (row["quality_warning"] + " " if row["quality_warning"] else "") + f"Translation failed; original kept ({type(exc).__name__})."
            if row["translation"] and row["kind"] == "menu_item":
                row["translation"] = row["translation"].strip()
                row["time_translation"] = _localized_time(row.get("time", ""), route)
            if not row["translation"]:
                row["review_required"] = True
                if "failed" not in row["quality_warning"].lower():
                    row["quality_warning"] = (row["quality_warning"] + " " if row["quality_warning"] else "") + "Translation was empty; original text was kept."
            row["rendered"] = bool(row["translation"]) and not row["review_required"]

        paint = [{"row": row["row"], "erase_bboxes": row["erase_bboxes"],
                  "paint_bbox": row["paint_bbox"], "text": row["translation"]}
                 for row in rows if row["rendered"]]
        for row in rows:
            if row.get("rendered") and row.get("time_translation") and row.get("time_paint_bbox"):
                paint.append({"row": -row["row"], "erase_bboxes": row["time_erase_bboxes"],
                              "paint_bbox": row["time_paint_bbox"], "text": row["time_translation"]})
        # Normalize EXIF orientation before passing normalized Vision boxes to
        # OpenCV; otherwise portrait phone photos would be masked in the wrong
        # coordinate system.
        # Preflight text fit before erasing anything. Rows that do not fit remain
        # untouched in the source image and are marked for manual review.
        preflight_spec = temp / "preflight.json"
        preflight_spec.write_text(json.dumps(paint, ensure_ascii=False), encoding="utf-8")
        preflight_path = temp / "preflight.png"
        preflight_status = json.loads(_renderer(normalized, preflight_spec, preflight_path).stdout)
        unrendered = {abs(value) for value in preflight_status.get("unrendered_rows", [])}
        for row in rows:
            if row["row"] in unrendered:
                row["rendered"] = False
                row["review_required"] = True
                row["quality_warning"] = (row["quality_warning"] + " " if row["quality_warning"] else "") + "Translation does not fit the original text area; source image was kept."
        paint = [item for item in paint if abs(item["row"]) not in unrendered]

        selected_boxes = []
        for row in rows:
            if not row["rendered"]:
                continue
            for text, box in zip(row["source_ocr_parts"], row["erase_bboxes"]):
                selected_boxes.append({"index": len(selected_boxes), "text": text, "bbox": box})
            for index, box in enumerate(row.get("time_erase_bboxes", [])):
                selected_boxes.append({"index": len(selected_boxes), "text": row.get("time", ""), "bbox": box})
        box_spec = temp / "inpaint_boxes.json"
        box_spec.write_text(json.dumps(selected_boxes, ensure_ascii=False), encoding="utf-8")
        cleaned = temp / "cleaned.png"
        inpaint_started = time.monotonic()
        inpaint_result = _inpaint_source(normalized, selected_boxes, cleaned, box_spec)
        inpaint_seconds = round(time.monotonic() - inpaint_started, 3)

        # OpenCV removes the source glyphs; the Swift renderer now only lays out
        # the translation and never paints a second rectangular mask.
        final_paint = [{**item, "erase_bboxes": []} for item in paint]
        spec = temp / "paint.json"
        spec.write_text(json.dumps(final_paint, ensure_ascii=False), encoding="utf-8")
        output = temp / "translated.png"
        rendered = _renderer(cleaned, spec, output)
        render_status = json.loads(rendered.stdout)
        unrendered = set(render_status.get("unrendered_rows", []))
        for row in rows:
            if row["row"] in {abs(value) for value in unrendered}:
                row["rendered"] = False
                row["review_required"] = True
                row["quality_warning"] = (row["quality_warning"] + " " if row["quality_warning"] else "") + "Translation does not fit the original text area; source image was kept."
        rendered_bytes = output.read_bytes()

    return {
        "route": route,
        "source_language": "ru",
        "target_language": ROUTES[route],
        "image_size": ocr["image_size"],
        "source_image_size": ocr.get("source_image_size", ocr["image_size"]),
        "scale_factors": ocr.get("scale_factors", [1.0, 1.0]),
        "vision_revision": ocr["vision_revision"],
        "vision_ocr_seconds": round(ocr["wall_time_seconds"], 3),
        "preprocess_seconds": preprocess_seconds,
        "rendered_image_size": render_status["image_size"],
        "inpaint": {"method": "opencv-telea", "seconds": inpaint_seconds,
                    "mask_pixels": inpaint_result["mask_pixels"], "mask_ratio": inpaint_result["mask_ratio"],
                    "selected_boxes": inpaint_result["selected_boxes"]},
        "rows": rows,
        "partial": any(row["translation"] is None or row["review_required"] or
                        row.get("manual_review_recommended", False) for row in rows),
        "needs_review_count": sum(bool(row["review_required"] or row.get("manual_review_recommended", False))
                                  for row in rows),
        "ocr_boxes": ocr["boxes"],
        "rendered_image_mime": "image/png",
        "rendered_image_base64": base64.b64encode(rendered_bytes).decode("ascii"),
        "rendered_image_sha256": hashlib.sha256(rendered_bytes).hexdigest(),
        "total_seconds": round(time.monotonic() - started, 3),
    }
