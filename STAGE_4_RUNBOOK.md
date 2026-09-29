# Stage 4 local ASR + translation runbook

**Network incident (2026-09-29):** The persistent `Translator MVP Anchor` service on `lo0` has been linked to loss of `127.0.0.1` after reboot. Disable that service using [LOOPBACK_INCIDENT_20260929.md](LOOPBACK_INCIDENT_20260929.md); macOS refused to remove the sole service on Loopback. The `10.10.10.1` AP launch instructions below are historical and paused until a safe replacement is tested. Local text translation evaluation does not require the AP.

Stage 4 uses `whisper.cpp` Metal with `ggml-large-v3-turbo-q5_0` for speech recognition and local Hy-MT2 7B 4-bit for direct translation by default. The Whisper service accepts only a loopback URL. The HTTP bridge uses `/transcribe`, request IDs, PCM16 and an explicit AP bind address; pairing keys have been removed. The Android app uses `/recognize` to display the ASR source as soon as recognition finishes, then `/translate` to translate that text. The source remains editable; “重新翻译” posts the edited text without uploading audio. `/translate` accepts JSON `{ "source_text": "..." }`, caps the body at 16 KiB and the text at 4,096 characters, and uses the same route/request-ID validation and AP-bound listener as audio requests. Existing `/transcribe` behavior remains available. Hy-MT2 and phrasebook responses omit `intermediate_text`; the explicitly selected Argos fallback exposes the actual English sent into its second hop.

## One-time online preparation

On Apple Silicon macOS, run:

```sh
NO_PROXY='*' no_proxy='*' bash tools/stage4_prepare.sh
```

This installs pinned Argos in `.venv` and MLX translation dependencies in `.venv-hymt`, builds the already checked out `references/whisper.cpp` with Metal, downloads/checks the pinned Whisper and Argos packages, and downloads Hy-MT2 1.8B at revision `e5c6fe56c7b3bc77fae5ae92db31f2178f1e6912`. The 1.8B installer verifies weight SHA-256 `a9cecbc77050b86b2fa3df3a8941d34ed3585cdbcce07bd64b3da289d50537c6`. The 7B default weights are the MLX conversion [`mlx-community/Hy-MT2-7B-4bit`](https://huggingface.co/mlx-community/Hy-MT2-7B-4bit), based on [`tencent/Hy-MT2-7B`](https://huggingface.co/tencent/Hy-MT2-7B); the local `model.safetensors` SHA-256 is `3f4ae381527394ed768ca8eed3cf69940d9d54415bf555c26072d6c0d5f94a42` (3.9 GiB). The runtime loads the local selected path with Hugging Face offline mode enabled. Model archives, extracted packages and weights stay under `models/`, which is ignored by Git.

`stage4_prepare.sh` still installs the smaller fallback. On a new machine, download the pinned 7B MLX snapshot once while online and verify its weight before the default launch:

```sh
.venv-hymt/bin/python -c 'from huggingface_hub import snapshot_download; snapshot_download(repo_id="mlx-community/Hy-MT2-7B-4bit", revision="9b7204bdb161490a8ce49ce607c1310cc3fd03ad", local_dir="models/Hy-MT2-7B-4bit")'
shasum -a 256 models/Hy-MT2-7B-4bit/model.safetensors
```

## Start the offline translator

During stage 4 validation on 2026-09-29, `lo0` had `::1` and `10.10.10.1`, but no `127.0.0.1`; Python and `whisper-server` failed to bind `127.0.0.1` with `EADDRNOTAVAIL`. The user later restored `127.0.0.1` manually and confirmed AnyConnect and Clash Verge recovered. The persistent anchor service is still enabled at the time of this update, so the source configuration must be disabled before relying on reboot safety.

```sh
bash tools/stage4_run.sh --bind 10.10.10.1 --port 8766
```

The default `TRANSLATION_BACKEND=hymt` runs direct offline translation from `.venv-hymt` using `models/Hy-MT2-7B-4bit`. The launcher verifies `model.safetensors` exists at the selected `HYMT_MODEL_PATH` before starting. To use the 1.8B model instead, run `HYMT_MODEL_PATH="$PWD/models/Hy-MT2-1.8B-4bit" bash tools/stage4_run.sh --bind 10.10.10.1 --port 8766`. To explicitly use legacy Argos instead, launch with `TRANSLATION_BACKEND=argos bash tools/stage4_run.sh ...`; it uses `.venv` and fails if one of the required Argos packages is missing, never silently changing backend. Phrasebook templates cover narrow, single-destination direction questions, exact standalone Chinese requests to go to one of SVO/MMK/CAN airports, and two exact common hotel/road sentences. Other sentences use Hy-MT2 with only the matched whitelist terms. Entity, airport-code, number, negation, Chinese→Russian day/flight status and a narrow added-train check can set `quality_status=review`; airport full names are checked when the source used them. Android shows warnings next to the preserved ASR source. See [STAGE_4_MODEL_COMPARISON.md](STAGE_4_MODEL_COMPARISON.md) for the 7B decision and its quality limits.

The script starts Whisper on `[::1]:8080`, checks its health without using the system proxy, and launches the stage 4 server on the explicit AP address. Android continues using the stage 3 AP endpoint. In an isolated shell, health can be checked with:

```sh
curl --noproxy '*' -g -fsS 'http://[::1]:8080/health'
```

Stop the bridge with Ctrl-C; the launcher stops its Whisper child too.

## Verification on 2026-09-29

Preparation completed. Whisper model SHA-1 was `e050f7970618a659205450ad97eb95a18d69c9ee` (574,041,195 bytes). Argos archive SHA-256 values:

| Package | Bytes | SHA-256 |
| --- | ---: | --- |
| `en→ru` | 195,746,693 | `591d743ae103752b88ffc38785c50421320f4eff93c8967e0d3d2e14d4e27811` |
| `en→zh` | 70,743,021 | `433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab` |
| `ru→en` | 156,239,112 | `e9ba8bf722d10a4a4c39f74289d5938fd47eac08dbe4ed0afd22d89445a5c3ac` |
| `zh→en` | 74,481,402 | `62e7af5a3a48b530e47b7b3e5c78c2de79073ecd815750d2bf3ab35b4a67da2d` |

The three supplied 16 kHz mono PCM16 samples were 2.50 s Russian (80,130 bytes), 1.80 s English (57,752 bytes) and 2.64 s Chinese (84,502 bytes). Each was sent through all four routes; direct engine inference and the full stage 3 HTTP bridge both succeeded. HTTP responses were `200`, `mock=false`, with request IDs and the expected byte counts.

| Route | ASR source text | Argos output | Bridge latency |
| --- | --- | --- | ---: |
| `ru-zh` | где находится ближайшая станция метро. | 最近的地铁站在哪里? | 2,134 ms |
| `zh-ru` | 请问,最近的地铁站在哪里? | Простите, где ближайшая станция метро? | 1,272 ms |
| `en-ru` | How much does this ticket cost? | Сколько стоит этот билет? | 726 ms |
| `ru-en` | где находится ближайшая станция метро. | where is the nearest metro station. | 643 ms |

Whisper used the Apple M5 Metal backend. Its resident process RSS after inference was about 623 MB; the Python direct-engine peak RSS was about 969 MB. Timing is one run on short samples and should not be treated as a throughput benchmark. The Russian and Chinese sample content was recognized as asking for the nearest metro station; the English sample was recognized as asking for ticket price. This verifies the pipeline, while conversational quality still needs user review and AP/Android acceptance.

No AP or Internet Sharing state was changed for these tests. This was an online setup followed by local-only inference checks, not a test performed with the machine disconnected from the Internet. The server's default endpoint and request code use loopback, and the translation assets were already installed locally before inference.

Historical checks from before the interaction revision used pairing-key validation. The current protocol no longer has a pairing-key request or server check.

## Android AP real-device check (2026-09-29)

The new debug APK was installed on the Honor AGT-AN00. The user manually enabled the Mac Wi-Fi AP, joined it from Android, recorded speech in the app, and reported that the phone displayed a translation. A read-only capture of the original app task then showed route `zh-ru`, status `Done — zh-ru · 1727 ms`, recognized text `你好你可以告诉我红场怎么走吗`, and translation `Привет. Не подскажете, где находится Красное поле?`. The Mac Whisper log records processing a 3.8-second Chinese clip on Apple M5 Metal during this run. The screenshot is at `/tmp/translator-result.png` (temporary, not a durable project artifact). This passes the actual Android → Mac AP → local ASR/MT → Android display functional check.

## Conversation UI revision (2026-09-29)

The Android home screen now has “我说” and “对方说” hold-to-talk buttons with visible source and target languages, while Mac address and language group live in the sidebar. Chinese↔Russian and English↔Russian are selectable. Releasing a recording displays the recognized source immediately and starts translation; the source field can be edited and “重新翻译” sends the edited text alone. Results also show the actual `intermediate_text` returned by the first Argos hop when present. The key field/header and server-side pairing check have been removed. Wi-Fi Network binding, AP endpoint restriction, PCM limits, route/request ID validation, and request replay checks remain.

Local checks: Python syntax compilation passed; the actual first-hop string was checked with a deterministic Argos stub for `zh-ru`, while direct `ru-en` had no intermediate value. HTTP mock smoke passed for all four routes, keyless upload, pivot-field presence only on two-hop routes, malformed route/request ID/PCM, and request replay. `./gradlew --offline assembleDebug` passed and produced `android/app/build/outputs/apk/debug/app-debug.apk`. No phone was attached for this revision; physical UI/AP acceptance remains with the primary agent.

## Travel quality implementation

Use `.venv-hymt/bin/python` for Hy-MT2 or `.venv/bin/python` for Argos. The focused regressions are `PYTHONPATH=tools .venv-hymt/bin/python -m unittest tools/test_travel_quality.py`. On-device integration retains the existing Wi-Fi-bound Android client contract; the service's translation metadata is optional JSON. Bind the bridge to an already assigned local IPv4 address for HTTP checks; do not alter AP or Internet Sharing state.

Historical Hy-MT2 1.8B travel-quality acceptance (2026-09-29): six focused regression tests passed at that point; Python syntax compilation and launcher `bash -n` passed. These recorded real-model outputs predate the 7B default and do not certify 7B quality:

| Input | Method | Output | QA |
| --- | --- | --- | --- |
| `你好你可以告诉我红场怎么走吗` | Hy-MT2 | `Здравствуйте, могли бы вы сказать мне, как пройти на Красную площадь?` | ok |
| `你能带我去特里别尔卡吗？` | Hy-MT2 | `Вы можете отвезти меня в Териберку?` | ok |
| `Мне нужен билет до Териберки.` | Hy-MT2 | `我需要去捷里别尔卡的票。` | ok |
| `我不想去红场。` | Hy-MT2 | `Я не хочу идти на Красную площадь.` | ok |
| `去红场的车票是150卢布，不是15卢布。` | Hy-MT2 | `Билет на Красную площадь стоит 150 рублей, а не 15 рублей.` | ok |
| `我要去SVO机场` | phrasebook | `Я хочу поехать в аэропорт Шереметьево (SVO).` | ok |
| `我要去MMK机场` | phrasebook | `Я хочу поехать в аэропорт Мурманска (MMK).` | ok |
| `我要去CAN机场` | phrasebook | `Я хочу поехать в аэропорт Гуанчжоу Байюнь (CAN).` | ok |
| `明天从CAN飞往SVO。` | Hy-MT2 | `Завтра лететь из CAN в SVO.` | historical review: multiple airports and names missing; current rule accepts preserved codes |

A real PCM16 request through the current HTTP bridge returned HTTP 200, `mock=false`, `translation_method=hymt`, and no intermediate-English field. Whisper recognized the spoken `红场怎么走` sample as `好 下 怎么走`; the output was `Хорошо, как идти дальше?` and the response correctly set `quality_status=review` with an unknown-place warning. This remains an observed ASR failure rather than a translation pass. Android `./gradlew --offline assembleDebug` succeeds; no handset UI run was performed in this turn.

Primary-agent acceptance also restarted the default launcher and sent an independently generated Russian PCM16 clip through `/transcribe`: HTTP 200, `mock=false`, `translation_method=hymt`, `source_text=Здравствуйте! Как пройти к станции метро?`, `text=您好！如何到达地铁站？`, `quality_status=review` because the destination is outside the small whitelist, no `intermediate_text`, and 862 ms server inference. The launcher and Whisper child were stopped afterward. A separate four-route direct audio smoke completed locally; its Chinese synthetic speech was misrecognized as `你好,请问最近在地铁上怎么走?`, and its English→Russian metro sentence had a case error (`до ближайшего станция метро`). These are remaining ASR and translation-quality limits; a successful HTTP response alone does not certify every utterance. No AP or Internet Sharing setting was changed.

Primary-agent acceptance on 2026-09-29 started the real Whisper + Argos HTTP bridge on `10.10.10.1:8766`, without enabling Internet Sharing or supplying a key, then posted two generated 16 kHz mono PCM clips. `zh-ru` returned HTTP 200, source `你好,请问最近在地铁上怎么走?`, actual intermediate English `How have you been on the subway lately?`, final Russian `Как вы в последнее время оказались в метро?`, 1622 ms. The English field exactly matched a separate Argos `zh→en` call on the returned source. `ru-en` returned HTTP 200, source `Здравствуйте! Как пройти к станции метро?`, final `Hello there! How do I get to the subway station?`, 853 ms, with no intermediate field. The launcher was stopped afterward. This verifies the new response contract, but also exposes another ASR/MT quality failure in the Chinese route; travel quality remains open.

### Historical Argos quality failure (superseded by the Hy-MT2 revision)

The older Argos two-hop output for `红场` was `Красное поле` (“red field”). Direct inspection isolated the error to `zh→en`: `Hello. Can you tell me where the Red Field is?`; the `en→ru` hop translated that text consistently. Hy-MT2's direct output for the same polite request is recorded in the current acceptance table above. The new HTTP check used local model assets, but did not physically disconnect the Mac from the Internet or verify the 8-hour and closed-lid goals.
