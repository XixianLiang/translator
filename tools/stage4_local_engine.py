"""In-memory bridge from validated PCM16 audio to local ASR and translation."""
import io
import json
import os
import time
import urllib.parse
import urllib.request
import wave
import re

from travel_quality import translate_with_quality, detect_entities, build_translation_prompt

ROUTES = {
    "ru-zh": ("ru", "zh", (("ru", "en"), ("en", "zh"))),
    "zh-ru": ("zh", "ru", (("zh", "en"), ("en", "ru"))),
    "en-ru": ("en", "ru", (("en", "ru"),)),
    "ru-en": ("ru", "en", (("ru", "en"),)),
}

def _freedict_terms(text, source, target, max_terms=6):
    """Return bounded FreeDict matches as prompt hints; absent data is a no-op."""
    direction = {("zh", "ru"): "zho-rus", ("ru", "en"): "rus-eng",
                 ("en", "ru"): "eng-rus"}.get((source, target))
    if not direction:
        return []
    try:
        from freedict_dictionary import lookup_terms
    except Exception:
        return []
    try:
        # Only complete multiword terms are considered for alphabetic scripts.
        # Chinese has no spaces, so query longer character phrases first.
        spans = {}
        if source == "zh":
            candidates = []
            for run in re.finditer(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+", text):
                value = run.group()
                for size in range(min(8, len(value)), 2, -1):
                    for offset in range(len(value) - size + 1):
                        candidate = value[offset:offset + size]
                        candidates.append(candidate)
                        spans.setdefault(candidate, []).append(
                            (run.start() + offset, run.start() + offset + size))
        else:
            words = list(re.finditer(r"[\w'-]+", text, flags=re.UNICODE))
            candidates = []
            for size in range(min(5, len(words)), 1, -1):
                for index in range(len(words) - size + 1):
                    phrase_words = words[index:index + size]
                    if any(not text[left.end():right.start()].isspace()
                           for left, right in zip(phrase_words, phrase_words[1:])):
                        continue
                    first, last = phrase_words[0], phrase_words[-1]
                    candidate = " ".join(word.group() for word in phrase_words)
                    candidates.append(candidate)
                    spans.setdefault(candidate, []).append((first.start(), last.end()))
        bounded_candidates = list(dict.fromkeys(candidates[:160]))
        if not bounded_candidates:
            return []
        result_limit = min(max_terms, 2) if source == "zh" else max_terms
        # Ask for extra Chinese hits so overlapping candidates can be discarded
        # while still returning up to two useful, non-overlapping hints.
        lookup_limit = result_limit * 4 if source == "zh" else result_limit
        matches = lookup_terms(direction, bounded_candidates, max_terms=lookup_limit)
        output = []
        selected_spans = []
        for match in matches:
            # Keep the exact source-side phrase in the prompt. For simplified
            # Chinese, the StarDict headword may be traditional Chinese.
            headword = str(match.get("source_term", match.get("term", ""))).strip()
            definition = re.sub(r"\s+", " ", str(match.get("definition", ""))).strip()
            headword = headword.replace("\u0301", "")
            definition = definition.replace("\u0301", "")
            if not headword or not definition:
                continue
            definition = "; ".join(part.strip() for part in definition.split(";") if part.strip())
            definition = "; ".join(definition.split("; ")[:3])
            if len(definition) > 180:
                definition = definition[:177].rstrip() + "..."
            if source == "zh":
                possible_spans = spans.get(headword, [])
                span = next((candidate_span for candidate_span in possible_spans
                             if all(candidate_span[1] <= used[0] or candidate_span[0] >= used[1]
                                    for used in selected_spans)), None)
                if span is None:
                    continue
                selected_spans.append(span)
            output.append((headword, definition))
            if len(output) >= result_limit:
                break
        return output
    except Exception:
        # A missing, unreadable, or incompatible optional dictionary must not
        # break the existing translation request path.
        return []


def _wav_bytes(pcm):
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(pcm)
    return output.getvalue()


def _transcribe(pcm, source, endpoint):
    boundary = "----translator" + str(time.time_ns())
    fields = {
        "language": source,
        "translate": "false",
        "temperature": "0.0",
        "temperature_inc": "0.2",
        "response_format": "json",
    }
    parts = []
    for name, value in fields.items():
        parts.extend([f"--{boundary}\r\n".encode(),
                      f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                      value.encode(), b"\r\n"])
    parts.extend([f"--{boundary}\r\n".encode(),
                  b'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n',
                  b"Content-Type: audio/wav\r\n\r\n", _wav_bytes(pcm), b"\r\n",
                  f"--{boundary}--\r\n".encode()])
    request = urllib.request.Request(endpoint, data=b"".join(parts), headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(sum(map(len, parts))),
    })
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=90) as response:
        payload = json.loads(response.read())
    text = payload.get("text", "").strip()
    if not text:
        raise RuntimeError("ASR returned empty text")
    return text


class LocalInference:
    def __init__(self, whisper_url=None):
        self.whisper_url = whisper_url or os.environ.get("WHISPER_INFERENCE_URL", "http://[::1]:18765/inference")
        self.backend = os.environ.get("TRANSLATION_BACKEND", "hymt").strip().lower()
        if self.backend not in {"hymt", "argos"}:
            raise RuntimeError("TRANSLATION_BACKEND must be hymt or argos")
        default_model_path = os.path.join(os.path.dirname(__file__), "..", "models", "Hy-MT2-7B-4bit")
        self.model_path = os.path.abspath(os.path.expanduser(os.environ.get("HYMT_MODEL_PATH", default_model_path)))
        self.model = self.tokenizer = self._mlx_stream = None
        self._lock = __import__("threading").Lock()

    def validate_ready(self):
        endpoint = urllib.parse.urlparse(self.whisper_url)
        if endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise RuntimeError("Whisper must use a loopback HTTP endpoint")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{endpoint.scheme}://{endpoint.netloc}/", timeout=3) as response:
            if response.status != 200:
                raise RuntimeError("whisper-server is not ready")
        if self.backend == "hymt":
            if not os.path.isfile(os.path.join(self.model_path, "model.safetensors")):
                raise RuntimeError(f"Hy-MT2 local weights missing: {self.model_path}")
            import mlx.core as mx
            from mlx_lm import load
            self._mlx_stream = mx.new_thread_unsafe_stream(mx.gpu)
            with mx.stream(self._mlx_stream):
                self.model, self.tokenizer = load(self.model_path, tokenizer_config={"local_files_only": True})
        else:
            import argostranslate.translate as argos
            for _, _, hops in ROUTES.values():
                for source, target in hops:
                    if source == target: continue
                    if argos.get_translation_from_codes(source, target) is None:
                        raise RuntimeError(f"Required Argos model is missing: {source}-{target}")

    def _hymt_translate(self, text, source, target):
        entities = detect_entities(text, source)
        prompt = build_translation_prompt(text, source, target, entities)
        # FreeDict entries are lightweight terminology hints for ordinary text
        # translation. Image translation uses its own whole-block batch prompt.
        dictionary_terms = _freedict_terms(text, source, target)
        if dictionary_terms:
            reference = "\n".join(f"{headword} translates to {definition}"
                                   for headword, definition in dictionary_terms)
            hint = (
                "Reference the following translations only as context-sensitive term hints. "
                "Use a meaning only when it fits; choose one equivalent and never list alternatives. "
                "Do not replace the sentence with a dictionary entry:\n"
                + reference + "\n\n"
            )
            marker = "Translate the following text into "
            if marker in prompt:
                prompt = prompt.replace(marker, hint + marker, 1)
            else:
                prompt = hint + prompt
        translated = self._hymt_generate_prompt(prompt)
        # FreeDict marks Russian stress with a combining acute accent. It is
        # useful in dictionary references but should not be rendered to users.
        return translated.replace("\u0301", "")

    def _hymt_generate_prompt(self, prompt, max_tokens=256):
        from mlx_lm import generate
        messages = [{"role": "user", "content": prompt}]
        encoded = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        import mlx.core as mx
        with mx.stream(self._mlx_stream):
            result = generate(self.model, self.tokenizer, prompt=encoded, max_tokens=max_tokens,
                              sampler=lambda logits: mx.argmax(logits, axis=-1))
        return result.strip()

    def recognize(self, pcm, route):
        if route not in ROUTES:
            raise ValueError("unsupported route")
        source = ROUTES[route][0]
        with self._lock:
            source_text = _transcribe(pcm, source, self.whisper_url)
        return {"source_text": source_text, "route": route, "mock": False}

    def translate_text(self, source_text, route):
        if route not in ROUTES:
            raise ValueError("unsupported route")
        source_text = source_text.strip()
        if not source_text:
            raise ValueError("source text is empty")
        started = time.monotonic()
        # One request at a time keeps resident models and Argos state predictable.
        with self._lock:
            if self.backend == "hymt":
                translate = self._hymt_translate
            else:
                import argostranslate.translate
                translate = argostranslate.translate.translate
            quality = translate_with_quality(source_text, route, translate, backend=self.backend)
        response = {"text": quality["text"], "source_text": source_text, "route": route,
                "inference_ms": round((time.monotonic() - started) * 1000), "mock": False}
        response.update({k: v for k, v in quality.items() if k != "intermediate_text" or v})
        return response

    def translate_menu_items(self, items, route, section="menu"):
        """Translate a stable-ID group of menu rows and validate the response structure."""
        import json
        import re
        targets = {"ru-zh": "Simplified Chinese", "ru-en": "English"}
        if route not in targets or self.backend != "hymt":
            raise ValueError("menu image translation requires Hy-MT2 and ru-zh or ru-en")
        ids = [item["id"] for item in items]
        if not items or len(set(ids)) != len(ids):
            raise ValueError("menu batch requires unique stable row IDs")
        payload = json.dumps(items, ensure_ascii=False)
        prompt = (
            "Translate this Russian food-menu block into " + targets[route] + ". Section: " + section + ".\n"
            "Translate each row using the surrounding rows as context, but preserve the exact row ID and one-to-one alignment. "
            "Do not merge, omit, reorder, or invent rows. Do not translate prices or cooking times; they are not included. "
            "Write concise, natural, display-ready menu labels. Use the section and neighboring items to clarify elliptical names, "
            "but do not add ingredients or dish types that context does not support. "
            "Translate food and ingredient names literally; never substitute one named food for a different food or invent ingredients. "
            "For a named regional dish, branded item, or unfamiliar culinary term, preserve its original name or transliterate it; "
            "translate only the descriptive ingredients that are explicitly present. Do not infer a dish category from menu context. "
            "If uncertain whether a word names a specific food, transliterate it instead of guessing. "
            "Return only valid JSON in this exact schema: {\"translations\":[{\"id\":\"row_01\",\"text\":\"...\"}]}.\n"
            "Preserve all ingredients and qualifiers. Rows JSON:\n" + payload
        )
        with self._lock:
            raw = self._hymt_generate_prompt(prompt, max_tokens=768).strip()
            try:
                result = self._parse_menu_json(raw, ids)
                return {key: {"text": value, "mode": "batch-id-json"} for key, value in result.items()}
            except (ValueError, json.JSONDecodeError) as first_error:
                # A single controlled retry changes only the response format;
                # the item set and immutable IDs remain the same.
                retry_prompt = (
                    "Translate each Russian menu row into " + targets[route] + ". Section: " + section + ".\n"
                    "Keep every row ID exactly and do not merge or omit rows. Output exactly one line per row using "
                    "ROW_ID<TAB>translation. No header, numbering, bullets, JSON, prices, or extra comments.\n"
                    "Write concise, natural menu labels using section context; do not add unsupported details.\n"
                    "Never substitute a named food for another food or invent ingredients. Preserve or transliterate unfamiliar "
                    "regional dish names; translate only explicit descriptions.\n"
                    "Rows:\n" + "\n".join(f"{x['id']}\t{x['text']}" for x in items)
                )
                raw_retry = self._hymt_generate_prompt(retry_prompt, max_tokens=768).strip()
        result = self._parse_menu_lines(raw_retry, ids)
        return {key: {"text": value, "mode": "batch-id-lines-retry"} for key, value in result.items()}

    def translate_image_blocks(self, items, route, context=""):
        """Translate related OCR paragraphs together with stable IDs."""
        import json
        targets = {"ru-zh": "Simplified Chinese", "ru-en": "English"}
        if route not in targets or self.backend != "hymt":
            raise ValueError("image block translation requires Hy-MT2 and ru-zh or ru-en")
        ids = [item["id"] for item in items]
        if not items or len(set(ids)) != len(ids):
            raise ValueError("image block requires unique stable IDs")
        rows = json.dumps(items, ensure_ascii=False)
        prompt = (
            "Translate all Russian text blocks from one image into " + targets[route] + ".\n"
            "Use the page context and neighboring blocks to resolve references. Preserve every block ID and its meaning. "
            "Do not merge, omit, reorder, or invent blocks. Keep numbers, times, dates, addresses, and names accurate. "
            "Return only JSON in this schema: {\"translations\":[{\"id\":\"block_01\",\"text\":\"...\"}]}\n"
            "Page context: " + (context or "none") + "\nBlocks JSON:\n" + rows
        )
        with self._lock:
            raw = self._hymt_generate_prompt(prompt, max_tokens=768).strip()
            try:
                result = self._parse_menu_json(raw, ids)
                return {key: {"text": value, "mode": "batch-id-json"} for key, value in result.items()}
            except ValueError:
                retry_prompt = (
                    "Translate each Russian text block into " + targets[route] + ". Use the context below.\n"
                    "Keep all IDs exactly. Output exactly one line per block as ID<TAB>translation, no other text.\n"
                    "Context: " + (context or "none") + "\nBlocks:\n" +
                    "\n".join(f"{item['id']}\t{item['text']}" for item in items)
                )
                raw_retry = self._hymt_generate_prompt(retry_prompt, max_tokens=768).strip()
        result = self._parse_menu_lines(raw_retry, ids)
        return {key: {"text": value, "mode": "batch-id-lines-retry"} for key, value in result.items()}

    @staticmethod
    def _parse_menu_json(raw, expected_ids):
        import json
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("batch output was not JSON")
        response = json.loads(raw[start:end + 1])
        translations = response.get("translations") if isinstance(response, dict) else None
        if not isinstance(translations, list):
            raise ValueError("batch JSON had no translations list")
        got_ids = [item.get("id") for item in translations if isinstance(item, dict)]
        if len(got_ids) != len(expected_ids) or set(got_ids) != set(expected_ids) or len(set(got_ids)) != len(got_ids):
            raise ValueError(f"batch JSON IDs mismatch: expected {expected_ids}, got {got_ids}")
        result = {}
        for item in translations:
            value = item.get("text")
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"empty batch translation for {item.get('id')}")
            result[item["id"]] = value.strip()
        return result

    @staticmethod
    def _parse_menu_lines(raw, expected_ids):
        import re
        result = {}
        matched = []
        for line in raw.splitlines():
            match = re.match(r"^\s*((?:row|block)_\d{2})\t(.+?)\s*$", line, re.IGNORECASE)
            if match:
                row_id = match.group(1).lower()
                matched.append(row_id)
                result[row_id] = match.group(2)
        if matched != [row_id.lower() for row_id in expected_ids]:
            raise ValueError(f"controlled retry IDs mismatch: expected {expected_ids}, got {matched}")
        return result

    def translate_image(self, image_bytes, route):
        from image_translation import translate_and_render
        return translate_and_render(image_bytes, route, self)

    def __call__(self, pcm, route):
        started = time.monotonic()
        recognized = self.recognize(pcm, route)
        translated = self.translate_text(recognized["source_text"], route)
        translated["inference_ms"] = round((time.monotonic() - started) * 1000)
        return {**recognized, **translated}
