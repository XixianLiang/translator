#!/usr/bin/env python3
"""Stage 4 AP bridge. All model inference runs locally; no model downloads here."""
import argparse
import ipaddress
import os
import pathlib
import sys
import threading

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from stage3_mock_server import Handler, MAX_BODY, REQUEST_TIMEOUT, Server
ROUTES = {"ru-zh", "zh-ru", "en-ru", "ru-en"}


class OfflineServer(Server):
    def __init__(self, address, handler, engine):
        super().__init__(address, handler)
        self.mode = "offline-asr-mt"
        self.engine = engine
        self.image_semaphore = threading.BoundedSemaphore(1)

    def process_audio(self, audio, route):
        return self.engine(audio, route)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="10.10.10.1", help="explicit Mac AP IPv4")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--whisper-url", default=os.environ.get("WHISPER_INFERENCE_URL", "http://[::1]:18765/inference"))
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.bind)
    except ValueError:
        parser.error("--bind must be a literal IP address")
    if not isinstance(address, ipaddress.IPv4Address) or address.is_unspecified or address.is_multicast:
        parser.error("--bind must be a specific, non-wildcard IPv4 address")
    parsed_url = __import__("urllib.parse", fromlist=["urlparse"]).urlparse(args.whisper_url)
    if parsed_url.scheme != "http" or parsed_url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("whisper endpoint must be plain HTTP on loopback only")
    try:
        from stage4_local_engine import LocalInference
    except ImportError as exc:
        parser.error(f"Stage 4 translation dependencies are unavailable: {exc}")
    engine = LocalInference(args.whisper_url)
    try:
        engine.validate_ready()
    except Exception as exc:
        parser.error(f"offline model readiness check failed: {exc}")
    try:
        server = OfflineServer((args.bind, args.port), Handler, engine)
    except OSError as exc:
        parser.error(f"cannot bind {args.bind}:{args.port}: {exc}")
    print(f"Offline ASR+MT listening on http://{args.bind}:{args.port}; routes={','.join(ROUTES)}; "
          f"Whisper={args.whisper_url}; max body={MAX_BODY} bytes; socket timeout={REQUEST_TIMEOUT}s", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("Stopping offline translator", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
