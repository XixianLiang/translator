"""In-memory bridge from validated PCM16 audio to local ASR and translation."""
import io
import json
import os
import time
import urllib.parse
import urllib.request
import wave

from travel_quality import translate_with_quality, detect_entities, build_translation_prompt

ROUTES = {
    "ru-zh": ("ru", "zh", (("ru", "en"), ("en", "zh"))),
    "zh-ru": ("zh", "ru", (("zh", "en"), ("en", "ru"))),
    "en-ru": ("en", "ru", (("en", "ru"),)),
    "ru-en": ("ru", "en", (("ru", "en"),)),
}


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
        self.whisper_url = whisper_url or os.environ.get("WHISPER_INFERENCE_URL", "http://[::1]:8080/inference")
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
        from mlx_lm import generate
        entities = detect_entities(text, source)
        prompt = build_translation_prompt(text, source, target, entities)
        messages = [{"role": "user", "content": prompt}]
        encoded = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        import mlx.core as mx
        with mx.stream(self._mlx_stream):
            result = generate(self.model, self.tokenizer, prompt=encoded, max_tokens=256,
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

    def __call__(self, pcm, route):
        started = time.monotonic()
        recognized = self.recognize(pcm, route)
        translated = self.translate_text(recognized["source_text"], route)
        translated["inference_ms"] = round((time.monotonic() - started) * 1000)
        return {**recognized, **translated}
