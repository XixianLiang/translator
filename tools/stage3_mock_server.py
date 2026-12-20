#!/usr/bin/env python3
"""Local-only mock transcription endpoint for Translator MVP stage 3."""
import argparse
import hashlib
import ipaddress
import json
import os
import re
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 2 * 1024 * 1024
MAX_IMAGE_BODY = 12 * 1024 * 1024
REQUEST_TIMEOUT = 10


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler):
        super().__init__(address, handler)
        self.cache = OrderedDict()
        self.cache_lock = threading.Lock()
        self.mode = "mock"

    def process_audio(self, audio, route):
        result = {"text": "[模拟转录] 收到一段 16 kHz 单声道录音。", "source_text": "",
                  "route": route, "mock": True, "bytes_received": len(audio)}
        if route in {"ru-zh", "zh-ru"}:
            result["intermediate_text"] = "[模拟中转英文]"
        return result


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(REQUEST_TIMEOUT)

    def log_message(self, fmt, *args):
        print(f"{self.log_date_time_string()} {self.client_address[0]} {fmt % args}", flush=True)

    def reply(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def do_GET(self):
        if self.path != "/health":
            self.reply(404, {"error": "not_found"})
            return
        self.reply(200, {"ok": True, "mode": self.server.mode, "sample_rate": 16000, "channels": 1, "bits": 16})

    def do_POST(self):
        if self.path not in {"/transcribe", "/recognize", "/translate", "/image"}:
            self.reply(404, {"error": "not_found"})
            return
        length = self.headers.get("Content-Length")
        if not length or not length.isdecimal():
            self.reply(411, {"error": "content_length_required"})
            return
        size = int(length)
        max_size = 16384 if self.path == "/translate" else (MAX_IMAGE_BODY if self.path == "/image" else MAX_BODY)
        if size <= 0 or size > max_size:
            message = "text_size_must_be_1_to_16384_bytes" if self.path == "/translate" else (
                "image_size_must_be_1_to_12582912_bytes" if self.path == "/image" else "audio_size_must_be_1_to_2097152_bytes")
            self.reply(413, {"error": message})
            return
        if self.path == "/image":
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() not in {
                    "image/jpeg", "image/png", "image/heic", "image/heif", "image/webp"}:
                self.reply(415, {"error": "expected_jpeg_png_heic_or_webp_image"})
                return
        elif self.path != "/translate" and size % 2:
            self.reply(400, {"error": "pcm16_body_length_must_be_even"})
            return
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            self.reply(400, {"error": "chunked_encoding_not_supported"})
            return
        request_id = self.headers.get("X-Request-ID", "")
        if request_id and not re.fullmatch(r"[A-Za-z0-9-]{1,64}", request_id):
            self.reply(400, {"error": "invalid_request_id"})
            return
        deadline = time.monotonic() + REQUEST_TIMEOUT
        chunks = bytearray()
        try:
            while len(chunks) < size:
                remaining_time = deadline - time.monotonic()
                if remaining_time <= 0:
                    self.reply(408, {"error": "request_timeout"})
                    return
                self.connection.settimeout(remaining_time)
                chunk = self.rfile.read1(min(64 * 1024, size - len(chunks)))
                if not chunk:
                    break
                chunks.extend(chunk)
        except (OSError, TimeoutError):
            self.reply(408, {"error": "request_timeout"})
            return
        audio = bytes(chunks)
        if len(audio) != size:
            self.reply(400, {"error": "incomplete_body"})
            return
        if self.path == "/translate":
            if not self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() == "application/json":
                self.reply(415, {"error": "expected_application_json"})
                return
            try:
                payload = json.loads(audio.decode("utf-8"))
                source_text = payload.get("source_text", "") if isinstance(payload, dict) else ""
                if not isinstance(source_text, str) or not source_text.strip() or len(source_text) > 4096:
                    raise ValueError
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                self.reply(400, {"error": "source_text_must_be_1_to_4096_characters"})
                return
        elif self.path != "/image":
            content_type = self.headers.get("Content-Type", "")
            media, *params = content_type.split(";")
            parsed_params = {}
            for param in params:
                if "=" in param:
                    key, value = param.split("=", 1)
                    parsed_params[key.strip().lower()] = value.strip().strip('"')
            if media.strip().lower() != "audio/l16" or parsed_params.get("rate") != "16000" or parsed_params.get("channels") != "1":
                self.reply(415, {"error": "expected_audio_l16"})
                return
            if parsed_params.get("bits", "16") != "16":
                self.reply(415, {"error": "expected_16_bit_pcm"})
                return
        route = self.headers.get("X-Translation-Route", "ru-zh").lower()
        if route not in {"ru-zh", "zh-ru", "en-ru", "ru-en"}:
            self.reply(400, {"error": "unsupported_translation_route"})
            return
        if self.path == "/image":
            if "X-Translation-Route" not in self.headers:
                self.reply(400, {"error": "translation_route_required"})
                return
            if route not in {"ru-zh", "ru-en"}:
                self.reply(400, {"error": "image_route_must_be_ru_zh_or_ru_en"})
                return
        # Include route so retries cannot replay a translation in the wrong direction.
        digest_input = self.path.encode("ascii") + b"\0" + route.encode("ascii") + b"\0" + audio
        audio_digest = hashlib.sha256(digest_input).hexdigest()
        # Image responses embed a PNG in base64 and can be multi-megabyte. Avoid
        # retaining them in the general 128-entry response cache.
        cacheable = bool(request_id) and self.path != "/image"
        if cacheable:
            with self.server.cache_lock:
                cached = self.server.cache.get(request_id)
                if cached is not None:
                    if cached["digest"] != audio_digest:
                        self.reply(409, {"error": "request_id_reused_with_different_audio"})
                        return
                    self.server.cache.move_to_end(request_id)
                    self.reply(200, cached["response"])
                    return
        image_slot = None
        try:
            if self.path == "/image" and hasattr(self.server, "engine") and hasattr(self.server.engine, "translate_image"):
                image_slot = getattr(self.server, "image_semaphore", None)
                if image_slot is not None and not image_slot.acquire(blocking=False):
                    image_slot = None
                    self.reply(429, {"error": "image_translation_busy"})
                    return
                # OCR/model inference can take minutes; the request body itself is
                # still bounded by the short upload deadline above.
                self.connection.settimeout(900)
                result = self.server.engine.translate_image(audio, route)
            elif self.path == "/image":
                self.reply(503, {"error": "image_translation_not_configured"})
                return
            elif self.path == "/recognize" and hasattr(self.server, "engine"):
                result = self.server.engine.recognize(audio, route)
            elif self.path == "/translate" and hasattr(self.server, "engine"):
                result = self.server.engine.translate_text(source_text, route)
            elif self.path != "/transcribe":
                self.reply(404, {"error": "endpoint_not_available"})
                return
            else:
                result = self.server.process_audio(audio, route)
            result["request_id"] = request_id
            result["bytes_received"] = len(audio)
        except Exception as exc:
            print(f"Inference failed ({type(exc).__name__}): {exc}", flush=True)
            if self.path == "/image" and getattr(exc, "http_status", None):
                self.reply(exc.http_status, {"error": exc.code})
                return
            self.reply(503, {"error": "local_inference_failed"})
            return
        finally:
            if image_slot is not None:
                image_slot.release()
        if cacheable:
            with self.server.cache_lock:
                self.server.cache[request_id] = {"digest": audio_digest, "response": result}
                while len(self.server.cache) > 128:
                    self.server.cache.popitem(last=False)
        self.reply(200, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="10.10.10.1", help="explicit Mac AP address (default: 10.10.10.1)")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    if not (1 <= args.port <= 65535):
        parser.error("port must be between 1 and 65535")
    try:
        bind_address = ipaddress.ip_address(args.bind)
    except ValueError:
        parser.error("--bind must be a literal IP address; DNS names are not accepted")
    if not isinstance(bind_address, ipaddress.IPv4Address) or bind_address.is_unspecified or bind_address.is_multicast:
        parser.error("--bind must be a specific, non-wildcard IPv4 address")
    try:
        server = Server((args.bind, args.port), Handler)
    except OSError as exc:
        parser.error(f"cannot bind {args.bind}:{args.port}: {exc}")
    print(f"Server listening on http://{args.bind}:{args.port} mode={server.mode}; max body={MAX_BODY} bytes; socket timeout={REQUEST_TIMEOUT}s; Ctrl-C to stop", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("Stopping mock server", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
