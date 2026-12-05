"""Tiny HTTP server for tests: serves random bytes with optional Range support,
throttling and random connection drops."""

import os
import random
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FILES: dict[str, bytes] = {}
CTYPES: dict[str, str] = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    ranges = True
    throttle = 0.0  # seconds to sleep per 64 KiB
    drop_rate = 0.0  # chance to drop a connection mid-transfer

    def log_message(self, *a):
        pass

    def do_GET(self):
        from urllib.parse import unquote
        name = unquote(self.path.split("?")[0].lstrip("/"))
        if name.startswith("cd/"):
            name = name[3:]
            cd = True
        else:
            cd = False
        data = FILES.get(name)
        if data is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        start, end = 0, len(data) - 1
        rng = self.headers.get("Range")
        if rng and self.ranges:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            start = int(m.group(1))
            end = int(m.group(2)) if m.group(2) else end
            end = min(end, len(data) - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            self.send_header("Accept-Ranges", "bytes")
        else:
            self.send_response(200)
        if name in CTYPES:
            self.send_header("Content-Type", CTYPES[name])
        if cd:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''r%C3%A9sum%C3%A9%20file.bin")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        body = data[start : end + 1]
        try:
            for i in range(0, len(body), 65536):
                if self.drop_rate and len(body) > 65536 and random.random() < self.drop_rate:
                    self.close_connection = True
                    return
                self.wfile.write(body[i : i + 65536])
                if self.throttle:
                    time.sleep(self.throttle)
        except (BrokenPipeError, ConnectionResetError):
            pass


def serve(port=0, ranges=True, throttle=0.0, drop_rate=0.0):
    handler = type("H", (Handler,), {"ranges": ranges, "throttle": throttle, "drop_rate": drop_rate})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    srv.handle_error = lambda *a: None
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def add_file(name: str, size: int) -> bytes:
    FILES[name] = os.urandom(size)
    return FILES[name]
