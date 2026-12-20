#!/usr/bin/env python3
"""Local Vision OCR + Hy-MT2 image translation API.

For local development this binds only to 127.0.0.1. To expose through the
existing Mac AP, pass its explicit IPv4 address (for example 10.10.10.1); wildcard
addresses and host names are rejected.
"""
import argparse
import ipaddress
import pathlib
import sys
import threading
from http.server import ThreadingHTTPServer

TOOLS = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from stage3_mock_server import Handler
from stage4_local_engine import LocalInference
from image_translation import ensure_compiled_tools


class ImageServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, engine):
        super().__init__(address, handler)
        self.mode = "vision-hymt-image"
        self.engine = engine
        self.image_semaphore = threading.BoundedSemaphore(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="specific Mac IPv4; default loopback only")
    parser.add_argument("--port", type=int, default=8767)
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.bind)
    except ValueError:
        parser.error("--bind must be a literal IP address")
    if not isinstance(address, ipaddress.IPv4Address) or address.is_unspecified or address.is_multicast:
        parser.error("--bind must be a specific, non-wildcard IPv4 address")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")

    try:
        ensure_compiled_tools()
    except Exception as exc:
        parser.error(f"cannot compile local Vision/render tools: {exc}")
    engine = LocalInference()
    try:
        engine.validate_ready(require_whisper=False)
    except Exception as exc:
        parser.error(f"local translation model readiness check failed: {exc}")
    try:
        server = ImageServer((str(address), args.port), Handler, engine)
    except OSError as exc:
        parser.error(f"cannot bind {address}:{args.port}: {exc}")
    print(f"Image translator listening on http://{address}:{args.port} (Vision ru-RU + local Hy-MT2; /health, /image)", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("Stopping image translator", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
