# Russian OCR smoke test results

## Setup

- Host: Apple Silicon, macOS 26.6.2, Python 3.11.9; Paddle device explicitly set to `cpu`.
- Package versions: `paddlepaddle 3.3.0`, `paddleocr 3.7.0`, `paddlex 3.7.2`, `Pillow 12.1.0`, `numpy 2.3.5`.
- Detector: `models/paddleocr_ru/PP-OCRv5_mobile_det_infer` (official PP-OCRv5 mobile text detector; extracted 4.7 MB; tar 4.7 MB).
- Recognizer: `models/paddleocr_ru/eslav_PP-OCRv5_mobile_rec_infer` (official East Slavic + English recognizer; extracted 7.7 MB; tar 8.1 MB).
- Model source URLs and clean-environment reproduction steps: [ocr_ru_smoke.md](ocr_ru_smoke.md).
- SHA-256 (archives): detector `50446e5d01ac2a73d5319c89513281f6578414c888c602f9af13f93feefffc58`; recognizer `b9f70da0ca2bbc4d4cb7ba406a2d023061178437d6a930f07c8ca18c6c591839`.
- SHA-256 (weights): detector `inference.pdiparams` `afa1820cb16c1fd0dad589d0f8b389139061c1ef6d68019685fd07be997dda5b`; recognizer `inference.pdiparams` `f11057b05d8517868bca505271278973d706600d9dcc184cbcf5c4512091c32b`.
- Input was the user-provided `test.png` (1909×2046 grayscale photographed pizza menu; SHA-256 `91ab4228dda35d21f17a8b2cf8027e962507b5170558cd258fa1edf37a877a39`). Script reads but does not modify it.

## Command and measurements

```sh
.venv-ocr/bin/python -u tools/ocr_paddle_smoke.py --image test.png --menu-reference
```

- Model initialization: 0.094 s.
- Menu: 40 text regions, 4.373 s.
- Generated clean Russian control: 3 regions, 0.661 s.
- Peak RSS after both inferences: 2418.9 MB (reported delta 2391.5 MB from the script's pre-Paddle measurement). This is process peak resident memory, not just model weights.
- Complete JSON with every recognized text, confidence, and quadrilateral: `models/paddleocr_ru_smoke/results/raw_results.json` (gitignored alongside models).
- Annotated previews: `models/paddleocr_ru_smoke/results/user_menu_annotated.png` and `known_clear_annotated.png`; original untouched. Generated known test image: `known_ru_text.png`.

## Results

All 12 menu prices were recognized correctly: `510, 680, 630, 700, 610, 650, 650, 580, 550, 250, 270, 270` (each confidence ≥0.9990). All 12 durations were detected as `9МИН`/`9МИн`, but without the space and at only 0.6203–0.6943 confidence. The one duration column is therefore detectable but not reliably normalized as `9 мин` yet.

Menu name regions, in visual reading order (confidence in parentheses):

| Expected | OCR | Confidence | Note |
|---|---|---:|---|
| ПИЦЦА | ННЦЦА | 0.7647 | Header misread; decorative logo letters were also detected separately. |
| МАРГАРИТА | МАРГАРИТА | 0.7941 | Correct, moderate confidence. |
| С МОРЕПРОДУКТАМИ | С МОРЕПРОДУКТАМИ | 0.9975 | Correct. |
| ПЕППЕРОНИ / С КРАСНЫМ ЛУКОМ | ПЕППЕРОНИ / СРАСНЫМ ЛУКОМ | 0.9870 / 0.6203 | Correctly split into two boxes and same dish row; second line loses/merges `К` and its spacing. |
| С ШЕЙКОЙ КОППА | С ШЕЙКОЙ КОППА | 0.9904 | Correct. |
| 4 СЫРА | 4CbIPA | 0.8224 | Mixed Latin/Cyrillic glyph output. |
| С ВЕТЧИНОЙ И ГРИБАМИ | С ВЕТЧИНОЙ И ГРИБАМИ | 0.9673 | Correct. |
| С ВЕТЧИНОЙ И СЛИВКАМИ | С ВЕТЧИНОЙ И СЛИВКАМИ | 0.9812 | Correct. |
| КАРБОНАРА | КAРБОНAРA | 0.5525 | Mixed Latin/Cyrillic glyphs; low confidence. |
| ОВОЩНАЯ | ОВОЩНАЯ | 0.9799 | Correct. |
| ФОКАЧЧА С РОЗМАРИНОМ | ФОКАЧЧАС РОЗМАРИНОМ | 0.9824 | Missing separator/space. |
| ФОКАЧЧА С ПАРМЕЗАНОМ | ФОКАЧЧА С ПАРМЕЗАНОМ | 0.9871 | Correct. |
| ФОКАЧЧА С СОУСОМ ПЕСТО | ФОКАЧЧА С СОУСОМ ПЕСТО | 0.9617 | Correct. |

The generated known-text control was recognized exactly:

- `ПРОВЕРКА РУССКОГО ТЕКСТА` — 0.9728
- `Санкт-Петербург 18:45` — 0.9834
- `Цена: 510 руб.` — 0.9592

This confirms the Russian recognizer works on clean print and on most menu lines, while photographed/decorative/Latin-lookalike text remains the main source of errors. The quadrilaterals in the JSON correctly isolate the three columns and dish rows; post-processing should group neighboring dish-name lines by vertical overlap/proximity and normalize mixed Latin/Cyrillic confusables with human review rather than silently altering low-confidence text.
