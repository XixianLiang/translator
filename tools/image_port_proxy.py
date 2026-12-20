#!/usr/bin/env python3
"""Expose the existing Stage 4 image endpoint on Android's image port.

Both ports share one Hy-MT model instance, which matters on a 16 GB Mac.
"""
import argparse
import ipaddress
import json
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_IMAGE_BYTES = 12 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, status, body, content_type="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def error(self, status, message):
        self.reply(status, json.dumps({"error": message}).encode("utf-8"))

    def do_GET(self):
        if self.path == "/health":
            self.reply(200, b'{"ok":true,"mode":"image-port-proxy"}')
        else:
            self.error(404, "not_found")

    def do_POST(self):
        if self.path != "/image":
            self.error(404, "not_found")
            return
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal():
            self.error(411, "content_length_required")
            return
        size = int(length)
        if not 0 < size <= MAX_IMAGE_BYTES:
            self.error(413, "image_size_must_be_1_to_12582912_bytes")
            return
        if self.headers.get("Transfer-Encoding"):
            self.error(400, "chunked_encoding_not_supported")
            return
        self.connection.settimeout(20)
        try:
            body = self.rfile.read(size)
        except (OSError, TimeoutError):
            self.error(408, "request_timeout")
            return
        if len(body) != size:
            self.error(400, "incomplete_image")
            return
        headers = {"Content-Type": self.headers.get("Content-Type", "")}
        route = self.headers.get("X-Translation-Route")
        if route:
            headers["X-Translation-Route"] = route
        request = urllib.request.Request(
            f"http://{self.server.upstream_host}:{self.server.upstream_port}/image",
            data=body, headers=headers, method="POST")
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=900) as response:
                self.reply(response.status, response.read(), response.headers.get("Content-Type", "application/json"))
        except urllib.error.HTTPError as exc:
            self.reply(exc.code, exc.read(), exc.headers.get("Content-Type", "application/json"))
        except (OSError, urllib.error.URLError):
            self.error(502, "voice_service_unavailable")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, upstream_host, upstream_port):
        super().__init__(address, Handler)
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", required=True)
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--upstream-host", default="127.0.0.1")
    parser.add_argument("--upstream-port", type=int, default=8766)
    args = parser.parse_args()
    try:
        address = ipaddress.ip_address(args.bind)
    except ValueError:
        parser.error("--bind must be a literal IPv4 address")
    if not isinstance(address, ipaddress.IPv4Address) or address.is_unspecified or address.is_multicast:
        parser.error("--bind must be a specific, non-wildcard IPv4 address")
    if not 1 <= args.port <= 65535 or not 1 <= args.upstream_port <= 65535:
        parser.error("ports must be between 1 and 65535")
    try:
        upstream = ipaddress.ip_address(args.upstream_host)
    except ValueError:
        parser.error("--upstream-host must be a literal IPv4 address")
    if not isinstance(upstream, ipaddress.IPv4Address) or upstream.is_unspecified or upstream.is_multicast:
        parser.error("--upstream-host must be a specific, non-wildcard IPv4 address")
    server = Server((args.bind, args.port), args.upstream_host, args.upstream_port)
    print(f"Image port listening on http://{args.bind}:{args.port}; forwarding /image to Stage 4", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
