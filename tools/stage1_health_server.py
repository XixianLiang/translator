#!/usr/bin/env python3
"""Tiny explicit-bind HTTP probe for the local Wi-Fi MVP."""

from __future__ import annotations

import argparse
import json
import logging
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class HealthHandler(BaseHTTPRequestHandler):
    server_version = "TranslatorMVPHealth/0.1"

    def do_GET(self) -> None:
        if self.path != "/health":
            self.send_error(404, "use GET /health")
            logging.info("404 peer=%s path=%r", self.client_address[0], self.path)
            return
        payload = json.dumps(
            {"status": "ok", "time": datetime.now(timezone.utc).isoformat()},
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)
        logging.info("200 peer=%s path=/health", self.client_address[0])

    def log_message(self, fmt: str, *args: object) -> None:
        logging.info("peer=%s %s", self.client_address[0], fmt % args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True, help="one local IPv4 address; never 0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.bind in {"0.0.0.0", "::", ""}:
        parser.error("bind to one explicit local interface address, not a wildcard")
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    server = ThreadingHTTPServer((args.bind, args.port), HealthHandler)
    server.daemon_threads = True
    logging.info("listening on http://%s:%d/health", args.bind, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logging.info("stopping")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
