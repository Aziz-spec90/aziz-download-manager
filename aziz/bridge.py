"""Local HTTP bridge so the browser extension can hand downloads to the app.

Listens on 127.0.0.1 only. Requests must carry the ``X-Aziz-Client`` header and,
when the browser sends an Origin, it must be a browser-extension origin, so
ordinary web pages cannot push downloads into the app.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional

import requests

from . import APP_NAME, VERSION

ALLOWED_ORIGIN_PREFIXES = ("chrome-extension://", "moz-extension://", "extension://")


class Bridge:
    def __init__(self, port: int, on_add: Callable[[dict], None], on_show: Callable[[], None]):
        self.port = port
        self.on_add = on_add
        self.on_show = on_show
        self._server: Optional[ThreadingHTTPServer] = None

    def start(self) -> bool:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _reply(self, code: int, payload: dict) -> None:
                body = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _allowed(self) -> bool:
                if self.headers.get("X-Aziz-Client") is None:
                    return False
                origin = self.headers.get("Origin")
                return origin is None or origin.startswith(ALLOWED_ORIGIN_PREFIXES)

            def do_GET(self):
                if self.path == "/ping":
                    self._reply(200, {"app": APP_NAME, "version": VERSION})
                else:
                    self._reply(404, {"error": "not found"})

            def do_POST(self):
                if not self._allowed():
                    self._reply(403, {"error": "forbidden"})
                    return
                try:
                    length = min(int(self.headers.get("Content-Length", 0)), 1_000_000)
                    data = json.loads(self.rfile.read(length) or b"{}")
                except (ValueError, TypeError):
                    self._reply(400, {"error": "bad json"})
                    return
                if self.path == "/add":
                    url = str(data.get("url", ""))
                    tfile = str(data.get("torrent_file", ""))
                    if tfile:
                        # only the app itself (opening a .torrent from Explorer) may pass a local file
                        from_app = self.headers.get("Origin") is None and self.headers.get("X-Aziz-Client") == "app"
                        if not (from_app and tfile.lower().endswith(".torrent") and Path(tfile).is_file()):
                            self._reply(400, {"error": "bad torrent file"})
                            return
                        bridge.on_add({"torrent_file": tfile})
                    elif url.lower().startswith(("http://", "https://", "ftp://", "magnet:?")):
                        bridge.on_add(data)
                    else:
                        self._reply(400, {"error": "unsupported url"})
                        return
                    self._reply(200, {"ok": True})
                elif self.path == "/show":
                    bridge.on_show()
                    self._reply(200, {"ok": True})
                else:
                    self._reply(404, {"error": "not found"})

        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        except OSError:
            return False
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True, name="bridge").start()
        return True

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()


def other_instance_running(port: int, open_target: str = "") -> bool:
    """If Aziz is already running, hand it what we were asked to open (magnet / .torrent) and show it."""
    local = requests.Session()
    local.trust_env = False  # talk to 127.0.0.1 directly, never through a system proxy
    try:
        r = local.get(f"http://127.0.0.1:{port}/ping", timeout=1)
        if r.ok and r.json().get("app") == APP_NAME:
            hdr = {"X-Aziz-Client": "app"}
            if open_target:
                key = "torrent_file" if open_target.lower().endswith(".torrent") else "url"
                local.post(f"http://127.0.0.1:{port}/add", json={key: open_target}, headers=hdr, timeout=2)
            else:
                local.post(f"http://127.0.0.1:{port}/show", json={}, headers=hdr, timeout=1)
            return True
    except (requests.RequestException, ValueError):
        pass
    finally:
        local.close()
    return False


def headers_from_extension(data: dict) -> dict:
    """Turn what the extension sends into request headers for the download."""
    headers = {}
    if data.get("cookies"):
        headers["Cookie"] = str(data["cookies"])
    if data.get("referrer"):
        headers["Referer"] = str(data["referrer"])
    if data.get("userAgent"):
        headers["User-Agent"] = str(data["userAgent"])
    return headers
