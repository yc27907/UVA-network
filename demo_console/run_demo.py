#!/usr/bin/env python3
"""Standalone HTTP server for the real-UDP live interactive Demo Console.

Pure Python standard library (zero pip dependencies).
Usage:
  python3 demo_console/run_demo.py
  python3 demo_console/run_demo.py --http-port 8088 --udp-port 14555 --no-browser
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from live_runtime import LiveSecurityRuntime

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
INDEX_HTML = os.path.join(STATIC_DIR, "index.html")


def make_handler(runtime: LiveSecurityRuntime):
    class DemoHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # Keep terminal output quiet and readable

        def _send_json(self, payload: dict[str, Any], status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                with open(INDEX_HTML, "rb") as f:
                    data = f.read()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif path == "/api/state":
                self._send_json(runtime.get_state())
            elif path == "/api/omnet_results":
                self._send_json(runtime.get_omnet_status())
            elif path == "/api/export_csv":
                csv_bytes = runtime.export_session_csv().encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="udp_security_flight_log.csv"')
                self.send_header("Content-Length", str(len(csv_bytes)))
                self.end_headers()
                self.wfile.write(csv_bytes)
            else:
                self._send_json({"ok": False, "message": "Not Found"}, status=404)

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path != "/api/action":
                self._send_json({"ok": False, "message": "Not Found"}, status=404)
                return

            length = int(self.headers.get("Content-Length", "0"))
            body_raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(body_raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json({"ok": False, "message": "Invalid JSON"}, status=400)
                return

            action = str(body.get("action", ""))
            if action == "send_valid_waypoint":
                res = runtime.send_valid_waypoint(
                    float(body.get("x", 25.0)),
                    float(body.get("y", 0.0)),
                    float(body.get("z", -2.5)),
                )
            elif action == "inject_unsigned":
                res = runtime.inject_unsigned(
                    float(body.get("x", 99.0)),
                    float(body.get("y", 99.0)),
                    float(body.get("z", -2.5)),
                )
            elif action == "inject_bad_signature":
                res = runtime.inject_bad_signature(
                    float(body.get("x", 88.0)),
                    float(body.get("y", -88.0)),
                    float(body.get("z", -2.5)),
                )
            elif action == "inject_exact_replay":
                res = runtime.inject_exact_replay()
            elif action == "inject_route_switch":
                res = runtime.inject_route_switch()
            elif action == "cut_heartbeat":
                res = runtime.set_heartbeat_enabled(False)
            elif action == "resume_heartbeat":
                res = runtime.set_heartbeat_enabled(True)
            elif action == "local_reset":
                res = runtime.local_reset_after_disarm()
            elif action == "restart_flight":
                res = runtime.restart_fresh_flight()
            elif action == "demo_case_3":
                res = runtime.run_demo_case_3()
            elif action == "demo_case_4":
                res = runtime.run_demo_case_4()
            elif action == "demo_case_5":
                res = runtime.run_demo_case_5()
            else:
                res = {"ok": False, "message": f"Unknown action: {action}"}

            self._send_json(res, status=200 if res.get("ok") else 400)

    return DemoHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Real-UDP Interactive Security Demo Console")
    parser.add_argument("--http-host", default="127.0.0.1")
    parser.add_argument("--http-port", type=int, default=8088)
    parser.add_argument("--udp-host", default="127.0.0.1")
    parser.add_argument("--udp-port", type=int, default=14555)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    runtime = LiveSecurityRuntime(udp_host=args.udp_host, udp_port=args.udp_port)
    server = ThreadingHTTPServer((args.http_host, args.http_port), make_handler(runtime))
    bound_port = int(server.server_address[1])
    url = f"http://{args.http_host}:{bound_port}/"

    print(f"[DEMO CONSOLE] HTTP UI:    {url}")
    print(f"[DEMO CONSOLE] UDP Bridge: udp://{args.udp_host}:{runtime.udp_port}")
    print("[DEMO CONSOLE] Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[DEMO CONSOLE] Shutting down...")
    finally:
        server.server_close()
        runtime.close()


if __name__ == "__main__":
    main()
