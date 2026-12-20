#!/usr/bin/env python3
"""Run all four real-audio routes using macOS local say voices and loopback only."""
import os
import pathlib
import resource
import subprocess
import tempfile
import time
import wave

from stage4_local_engine import LocalInference

PHRASES = {
    "ru": ("Milena", "Здравствуйте. Как пройти к станции метро?"),
    "zh": ("Eddy (中文（中国大陆）)", "你好，请问最近的地铁站怎么走？"),
    "en": ("Daniel", "Hello, how do I get to the nearest subway station?"),
}
ROUTES = ("ru-zh", "zh-ru", "en-ru", "ru-en")


def make_sample(language, folder):
    voice, phrase = PHRASES[language]
    aiff = folder / f"sample-{language}.aiff"
    wav_path = folder / f"sample-{language}.wav"
    subprocess.run(["/usr/bin/say", "-v", voice, "-o", str(aiff), phrase], check=True)
    subprocess.run(["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1",
                    str(aiff), str(wav_path)], check=True)
    with wave.open(str(wav_path), "rb") as wav:
        assert wav.getnchannels() == 1 and wav.getsampwidth() == 2 and wav.getframerate() == 16000
        return wav.readframes(wav.getnframes())


def main():
    endpoint = os.environ.get("WHISPER_INFERENCE_URL", "http://[::1]:18765/inference")
    engine = LocalInference(endpoint)
    engine.validate_ready()
    with tempfile.TemporaryDirectory(prefix="translator-stage4-") as temp:
        folder = pathlib.Path(temp)
        samples = {code: make_sample(code, folder) for code in PHRASES}
        all_started = time.monotonic()
        for route in ROUTES:
            source = route.split("-")[0]
            result = engine(samples[source], route)
            print(f"[{route}] inference_ms={result['inference_ms']} audio_bytes={len(samples[source])}")
            print(f"  source: {result['source_text']}")
            print(f"  target: {result['text']}")
        print(f"total_seconds={time.monotonic() - all_started:.1f}")
        print(f"peak_rss_bytes={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}")


if __name__ == "__main__":
    main()
