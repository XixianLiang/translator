# Local Russian image translation API

The image service is separate from the voice server so it does not require a
Whisper endpoint. It loads the existing local Hy-MT2 model once and uses Apple
Vision for Russian OCR.

```bash
.venv-hymt/bin/python tools/image_translation_server.py
```

By default the server listens on `127.0.0.1:8767`. To expose it on a specific
Mac AP address, pass that literal IPv4 address explicitly, for example:

```bash
.venv-hymt/bin/python tools/image_translation_server.py --bind 10.10.10.1 --port 8767
```

`/image` accepts a raw PNG/JPEG/HEIC/HEIF/WebP body up to 12 MiB and requires
`X-Translation-Route: ru-zh` or `ru-en`. Images are normalized to upright PNG
and downscaled before OCR/inpainting/rendering, with a maximum edge of 4096 px.
This same pixel grid is used by every stage. Pathological source metadata above
500 megapixels or 100,000 pixels on either edge is rejected before full
decoding. Image inference is serialized; a concurrent request gets HTTP 429.
`/health` reports readiness once the model has loaded.

Example request:

```bash
curl --fail-with-body -X POST http://127.0.0.1:8767/image \
  -H 'Content-Type: image/png' \
  -H 'X-Translation-Route: ru-zh' \
  --data-binary @test.png -o result.json
```

The JSON response contains `rendered_image_base64` (PNG), `rendered_image_sha256`,
`source_image_size`, downscaled `image_size`, `scale_factors`,
`vision_ocr_seconds`, `total_seconds`, `inpaint`, and `rows`. Each
row records the OCR source, document-table text, price/time association,
translation candidate and mode, confidence, rendered/review flags, and warning.
Numeric prices remain unchanged. Recognized cooking times retain their numeric
value while the Russian unit is localized (`9 мин` → `9 min` or `9分钟`).
If line OCR contains a trailing symbol absent from the document-table text, the
translation is still rendered but a warning calls out possible nearby artwork
changes. Low-confidence line OCR that matches Vision's document-table cell is
rendered but remains counted in `needs_review_count` and `partial`.
Hy-MT2 can still mistranslate unfamiliar food names despite contextual prompts;
review warnings are exposed, but translation quality for proper culinary names
is not guaranteed.

The service calls `tools/image_inpaint.py` through the base Python interpreter
(`$IMAGE_INPAINT_PYTHON` overrides it). That interpreter must have OpenCV
4.10.0.84 and NumPy installed. The translation virtualenv does not need OpenCV.

Errors include HTTP 400 for an invalid image or route, 413 for a compressed
body over the byte limit, 415 for an unsupported media type, 422 for a decoded
image over the pixel limit, 429 for concurrent image work, and 503 for local
inference or rendering failures. Request uploads are limited to 10 seconds;
image processing can take up to 900 seconds.
