# Russian OCR local smoke test

This runs the official PP-OCRv5 mobile text detector with the East Slavic PP-OCRv5 mobile recognizer (Russian, English and digits). Both downloaded archives and extracted weights live under the gitignored `models/` directory.

## Install on Apple Silicon macOS

```sh
python3.11 -m venv .venv-ocr
.venv-ocr/bin/python -m pip install --upgrade pip
.venv-ocr/bin/python -m pip install paddlepaddle==3.3.0 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
.venv-ocr/bin/python -m pip install paddleocr==3.7.0
```

## Download and extract the official models

```sh
mkdir -p models/paddleocr_ru/downloads models/paddleocr_ru/PP-OCRv5_mobile_det_infer models/paddleocr_ru/eslav_PP-OCRv5_mobile_rec_infer
curl -fL 'https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-OCRv5_mobile_det_infer.tar' -o models/paddleocr_ru/downloads/PP-OCRv5_mobile_det_infer.tar
curl -fL 'https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/eslav_PP-OCRv5_mobile_rec_infer.tar' -o models/paddleocr_ru/downloads/eslav_PP-OCRv5_mobile_rec_infer.tar
tar -xf models/paddleocr_ru/downloads/PP-OCRv5_mobile_det_infer.tar -C models/paddleocr_ru/PP-OCRv5_mobile_det_infer --strip-components=1
tar -xf models/paddleocr_ru/downloads/eslav_PP-OCRv5_mobile_rec_infer.tar -C models/paddleocr_ru/eslav_PP-OCRv5_mobile_rec_infer --strip-components=1
```

Run the supplied menu image and an automatically generated clean known-text control:

```sh
.venv-ocr/bin/python tools/ocr_paddle_smoke.py --image test.png --menu-reference
```

The script preserves the full PaddleOCR result, line polygons, text, confidence scores, timing, peak RSS and annotated copies under `models/paddleocr_ru_smoke/results/`. It does not edit the input image.
