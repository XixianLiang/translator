#!/usr/bin/env python3
"""Serve the locally built Android APK over the Mac hotspot."""

import argparse
import ipaddress
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_body(self, status, data, content_type, head_only=False, disposition=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if disposition:
            self.send_header("Content-Disposition", disposition)
        self.send_header("Connection", "close")
        self.end_headers()
        if not head_only:
            self.wfile.write(data)
        self.close_connection = True

    def serve(self, head_only=False):
        path = urlsplit(self.path).path
        if path == "/":
            page = ("<!doctype html><html lang='zh'><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                    "<title>Translator</title><body style='font:18px system-ui;max-width:32rem;margin:3rem auto;padding:0 1rem'>"
                    "<h1>Translator</h1><p>在 Android 手机上下载并打开安装包。</p>"
                    "<p><a href='/translator.apk'>下载 Translator APK</a></p></body></html>")
            self.send_body(200, page.encode("utf-8"), "text/html; charset=utf-8", head_only)
            return
        if path == "/health":
            try:
                size = self.server.apk_path.stat().st_size
                status, payload = 200, {"ok": True, "apk_bytes": size}
            except OSError:
                status, payload = 503, {"ok": False, "error": "apk_missing"}
            self.send_body(status, json.dumps(payload).encode("utf-8"), "application/json", head_only)
            return
        if path != "/translator.apk":
            self.send_body(404, b'{"error":"not_found"}', "application/json", head_only)
            return
        try:
            apk = self.server.apk_path.open("rb")
        except OSError:
            self.send_body(503, b'{"error":"apk_unavailable"}', "application/json", head_only)
            return
        with apk:
            size = os.fstat(apk.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", 'attachment; filename="translator.apk"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            if not head_only:
                try:
                    while chunk := apk.read(64 * 1024):
                        self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
            self.close_connection = True

    def do_GET(self):
        self.serve()

    def do_HEAD(self):
        self.serve(head_only=True)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, apk_path):
        super().__init__(address, Handler)
        self.apk_path = apk_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--apk", type=Path, required=True)
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.bind)
    except ValueError:
        parser.error("--bind must be a literal IPv4 address")
    if not isinstance(address, ipaddress.IPv4Address) or address.is_unspecified or address.is_multicast:
        parser.error("--bind must be a specific, non-wildcard IPv4 address")
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    apk_path = args.apk.resolve()
    if not apk_path.is_file() or apk_path.stat().st_size == 0:
        parser.error(f"APK is missing or empty: {apk_path}")
    server = Server((args.bind, args.port), apk_path)
    print(f"APK download listening on http://{args.bind}:{args.port}/translator.apk; file={apk_path}", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
