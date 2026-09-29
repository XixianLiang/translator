#!/usr/bin/env python3
"""Record Android-to-Mac HTTP probes over the phone's Wi-Fi route via USB ADB."""

import argparse
import csv
import ipaddress
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path


def adb(command, timeout=10):
    return subprocess.run(
        ["adb", "shell", command],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, help="Mac IPv4 address reachable from Android")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--duration", type=int, default=60, help="seconds; use 28800 for 8 hours")
    parser.add_argument("--interval", type=int, default=10, help="seconds between probes")
    parser.add_argument("--output", type=Path, help="CSV log path")
    args = parser.parse_args()

    try:
        ipaddress.IPv4Address(args.host)
    except ipaddress.AddressValueError as exc:
        parser.error(str(exc))
    if not 1 <= args.port <= 65535 or args.duration < 1 or args.interval < 1:
        parser.error("port must be 1..65535; duration and interval must be positive")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or Path(".state/probes") / f"android-{timestamp}.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.duration
    total = 0
    success = 0

    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["utc", "wifi_route", "http_code", "seconds", "error"])
        try:
            while time.monotonic() < deadline:
                started = time.monotonic()
                utc = datetime.now(timezone.utc).isoformat()
                try:
                    route = adb(f"ip route get {args.host}")
                    wifi_route = route.returncode == 0 and "dev wlan0" in route.stdout
                    route_error = (route.stderr or route.stdout).strip()[:160]
                except (subprocess.TimeoutExpired, OSError) as exc:
                    wifi_route = False
                    route_error = str(exc)[:160]
                code = ""
                seconds = ""
                error = ""

                if not wifi_route:
                    error = f"route: {route_error}"
                else:
                    url = f"http://{args.host}:{args.port}/health"
                    command = (
                        "curl --noproxy '*' --max-time 5 -sS -o /dev/null "
                        "-w '%{http_code} %{time_total}' " + url
                    )
                    try:
                        result = adb(command)
                        fields = result.stdout.strip().split()
                        if len(fields) == 2:
                            code, seconds = fields
                        if result.returncode != 0:
                            error = result.stderr.strip()[:160] or f"curl exit {result.returncode}"
                        elif code != "200":
                            error = f"HTTP {code or 'unknown'}"
                    except (subprocess.TimeoutExpired, OSError) as exc:
                        error = f"ADB: {str(exc)[:160]}"

                total += 1
                if wifi_route and code == "200" and not error:
                    success += 1
                writer.writerow([utc, "yes" if wifi_route else "no", code, seconds, error])
                file.flush()
                print(f"{utc} wifi={'yes' if wifi_route else 'no'} http={code or '-'} {error}", flush=True)
                time.sleep(max(0, args.interval - (time.monotonic() - started)))
        except KeyboardInterrupt:
            print("Stopped by user.")

    print(f"Probes: {success}/{total} HTTP 200 over wlan0. CSV: {output}")


if __name__ == "__main__":
    main()
