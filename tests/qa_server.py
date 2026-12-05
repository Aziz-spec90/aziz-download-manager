"""A test web server that behaves like the awkward real-world sites a download
manager meets: expiring signed links, connection caps, rate limits, sign-in walls,
pages with embedded video, HLS streams, files that change, and broken servers."""

from __future__ import annotations

import gzip
import mimetypes
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

MEDIA = Path(os.environ.get("QA_MEDIA", "/home/claude/qa_media"))
FILES: dict[str, bytes] = {}
STATE = {"version": 1, "expire": 3.0, "limited_active": 0, "rate_hits": {}, "requests": []}
LOCK = threading.Lock()
TOKENS: dict[str, float] = {}

PAGE_VIDEO = """<!DOCTYPE html><html><head><title>Holiday Clip</title>
<meta property="og:title" content="Holiday Clip"></head>
<body><h1>Holiday Clip</h1><video controls src="/media/clip.mp4"></video></body></html>"""
PAGE_HLS = """<!DOCTYPE html><html><head><title>Live Lecture</title></head>
<body><video controls><source src="/media/hls/index.m3u8" type="application/x-mpegURL"></video></body></html>"""
PAGE_HLS_ENC = """<!DOCTYPE html><html><head><title>Protected Lecture</title></head>
<body><video controls><source src="/media/hlsenc/index.m3u8" type="application/x-mpegURL"></video></body></html>"""
PAGE_MULTI = """<!DOCTYPE html><html><head><title>Two Clips</title></head>
<body><video controls src="/media/clip.mp4"></video><video controls src="/media/clip2.mp4"></video></body></html>"""
PAGE_NOTHING = """<!DOCTYPE html><html><head><title>Just a blog post</title></head><body><p>No media here.</p></body></html>"""
LOGIN = """<!DOCTYPE html><html><head><title>Sign in</title></head><body><form>Sign in to continue</form></body></html>"""


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    # -------------------------------------------------- helpers
    def _send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _html(self, text, code=200):
        self._send(code, text.encode(), {"Content-Type": "text/html; charset=utf-8"})

    def _serve_bytes(self, data: bytes, ctype="application/octet-stream", extra=None, ranges=True,
                     throttle=0.0, gz=False):
        start, end = 0, len(data) - 1
        rng = self.headers.get("Range")
        headers = {"Content-Type": ctype, "Accept-Ranges": "bytes" if ranges else "none"}
        headers.update(extra or {})
        code = 200
        if rng and ranges and data:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            start = int(m.group(1))
            if start >= len(data):
                self._send(416, b"", {"Content-Range": f"bytes */{len(data)}"})
                return
            end = min(int(m.group(2)) if m.group(2) else end, len(data) - 1)
            code = 206
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
        body = data[start:end + 1]
        if gz:
            body = gzip.compress(body)
            headers["Content-Encoding"] = "gzip"
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            for i in range(0, len(body), 65536):
                self.wfile.write(body[i:i + 65536])
                if throttle:
                    time.sleep(throttle)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # -------------------------------------------------- routes
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        q = parse_qs(u.query)
        with LOCK:
            STATE["requests"].append((path, self.headers.get("Range"), self.headers.get("Accept-Encoding")))
        parts = path.strip("/").split("/", 1)
        route, rest = parts[0], (parts[1] if len(parts) > 1 else "")
        handler = getattr(self, f"r_{route}", None)
        if handler is None:
            self._send(404, b"not found")
            return
        handler(rest, q)

    def r_file(self, name, q):
        data = FILES.get(name)
        if data is None:
            return self._send(404)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        self._serve_bytes(data, ctype, throttle=float(q.get("throttle", ["0"])[0]))

    def r_media(self, name, q):
        p = MEDIA / name
        if not p.is_file():
            return self._send(404)
        ctype = {".m3u8": "application/vnd.apple.mpegurl", ".ts": "video/mp2t"}.get(p.suffix) or \
            mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        self._serve_bytes(p.read_bytes(), ctype, throttle=STATE.get("media_throttle", 0.0))

    def r_page(self, name, q):
        self._html({"video": PAGE_VIDEO, "hls": PAGE_HLS, "hlsenc": PAGE_HLS_ENC, "nothing": PAGE_NOTHING,
                    "multi": PAGE_MULTI}.get(name, PAGE_NOTHING))

    # a download link that redirects to a short-lived signed URL (GitHub, S3, CDNs)
    def r_signed(self, rest, q):
        token, _, name = rest.partition("/")
        if token == "start":
            tok = os.urandom(6).hex()
            with LOCK:
                TOKENS[tok] = time.time() + STATE["expire"]
            qstr = urlparse(self.path).query
            return self._send(302, b"", {"Location": f"/signed/{tok}/{quote(name)}" + (f"?{qstr}" if qstr else "")})
        if TOKENS.get(token, 0) < time.time():
            return self._send(403, b"<Error>Request has expired</Error>", {"Content-Type": "application/xml"})
        self._serve_bytes(FILES[name], throttle=float(q.get("throttle", ["0.02"])[0]))

    # a server that allows only 2 connections per client
    def r_limited(self, name, q):
        with LOCK:
            if STATE["limited_active"] >= 2:
                busy = True
            else:
                STATE["limited_active"] += 1
                busy = False
        if busy:
            return self._send(503, b"Too many connections", {"Retry-After": "1"})
        try:
            self._serve_bytes(FILES[name], throttle=0.005)
        finally:
            with LOCK:
                STATE["limited_active"] -= 1

    # a server that rate-limits the first few requests
    def r_ratelimit(self, name, q):
        with LOCK:
            n = STATE["rate_hits"].get(name, 0)
            STATE["rate_hits"][name] = n + 1
        if n < 3:
            return self._send(429, b"slow down", {"Retry-After": "1"})
        self._serve_bytes(FILES[name])

    # a misconfigured server that gzips everything, even partial responses
    def r_gzip(self, name, q):
        enc = self.headers.get("Accept-Encoding", "")
        self._serve_bytes(FILES[name], gz="gzip" in enc)

    # the file changes on the server (new version uploaded)
    def r_changing(self, name, q):
        data = FILES[name] if STATE["version"] == 1 else FILES[name][::-1] + b"extra"
        self._serve_bytes(data, throttle=0.1)

    # needs a session cookie, otherwise redirects to a sign-in page
    def r_cookie(self, name, q):
        if "session=ok" not in (self.headers.get("Cookie") or ""):
            return self._send(302, b"", {"Location": "/login"})
        self._serve_bytes(FILES[name])

    def r_login(self, rest, q):
        self._html(LOGIN)

    # rejects every Range request with 416
    def r_range416(self, name, q):
        if self.headers.get("Range"):
            return self._send(416, b"", {"Content-Range": f"bytes */{len(FILES[name])}"})
        self._serve_bytes(FILES[name], ranges=False)

    # supports Range for the first bytes only, then ignores it
    def r_inconsistent(self, name, q):
        rng = self.headers.get("Range") or ""
        if rng.startswith("bytes=0-"):
            return self._serve_bytes(FILES[name])
        self._serve_bytes(FILES[name], ranges=False)

    def r_slow(self, name, q):
        time.sleep(3)
        self._serve_bytes(FILES[name])

    def r_cd(self, name, q):
        disp = q.get("name", [name])[0]
        self._serve_bytes(FILES[name], "application/octet-stream",
                          {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(disp)}"})

    def r_drop(self, name, q):
        """Sends half the body then hangs up, every time."""
        data = FILES[name]
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data[: len(data) // 2])
        except OSError:
            pass
        self.close_connection = True


def serve(port=0) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True
    srv.handle_error = lambda *a: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
