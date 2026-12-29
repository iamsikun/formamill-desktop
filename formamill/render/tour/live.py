"""Show a finished tour to a phone on the same network, and receive what the customer says. Off until someone turns it on.

The address holds a long random word, only the files of this one tour are served, and nothing goes through the internet.
What arrives is data for the designer to read. It never runs a command. Standard library only, no renderer and no Qt.
"""
from __future__ import annotations

from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import socket
from threading import BoundedSemaphore, Lock, Thread

KINDS = {".html": "text/html; charset=utf-8", ".webp": "image/webp", ".bin": "application/octet-stream"}
LIMITS = {"send": 256 * 1024, "say": 2048}
MESSAGES = 200                                          # for one tour that is being shown
OFF, ON = b'"live":false', b'"live":true'


def address():
    """This computer's address on the local network. Nothing is sent to find it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, live, host):
        self.live, self.slots = live, BoundedSemaphore(24)
        super().__init__((host, 0), _Handler)

    def server_bind(self):                              # the usual one asks the network for this computer's name
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address[:2]

    def get_request(self):
        connection, where = super().get_request()
        connection.settimeout(20)
        return connection, where

    def process_request(self, request, client_address):
        if not self.slots.acquire(timeout=2):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass


class _Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "FormaMill", ""

    def log_message(self, *_args):
        pass

    def _reply(self, status, data=b"", kind="text/plain; charset=utf-8"):
        self.send_response(status)
        for name, value in (("Content-Type", kind), ("Content-Length", len(data)), ("Cache-Control", "no-store"),
                            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY")):
            self.send_header(name, str(value))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _name(self):
        """The part after the secret word, or nothing when anything about the request is unexpected."""
        live = self.server.live
        host = f"{self.server.server_address[0]}:{self.server.server_address[1]}"
        found = re.fullmatch(r"/([\w-]{20,80})/([\w./-]{0,80})", self.path.partition("?")[0], re.ASCII)
        if self.headers.get_all("Host", []) != [host] or not found or not compare_digest(found[1], live.word):
            return None
        return found[2] or "index.html"

    def do_GET(self):
        name = self._name()
        path = self.server.live.files.get(name)
        if path is None:
            return self._reply(404)
        data = path.read_bytes()
        if name == "index.html":
            data = data.replace(OFF, ON, 1)
        self._reply(200, data, KINDS[path.suffix])

    do_HEAD = do_GET

    def do_POST(self):
        live, kind = self.server.live, self._name()
        host, port = self.server.server_address[:2]
        length = self.headers.get("Content-Length", "")
        if kind not in LIMITS or self.headers.get("Origin") != f"http://{host}:{port}":
            return self._reply(404)
        if self.headers.get("Content-Type") != "application/json" or not re.fullmatch(r"\d{1,7}", length, re.ASCII):
            return self._reply(400)
        if int(length) > LIMITS[kind]:
            return self._reply(413)
        data = self.rfile.read(int(length))
        try:
            value = json.loads(data)
            if not isinstance(value, dict) or kind == "say" and not isinstance(value.get("text"), str):
                raise ValueError("shape")
        except (ValueError, RecursionError):
            return self._reply(400)
        if not live.count():
            return self._reply(429)
        live.received(kind, data if kind == "send" else value["text"])
        self._reply(204)


class Live:
    """``received(kind, data)`` is called on another thread: ("send", bytes of an answer) or ("say", words)."""

    def __init__(self, folder, received, host=None):
        folder = Path(folder)
        self.files = {p.relative_to(folder).as_posix(): p for p in sorted(folder.rglob("*"))
                      if p.is_file() and not p.is_symlink() and p.suffix in KINDS}
        if "index.html" not in self.files:
            raise FileNotFoundError(folder / "index.html")
        self.word, self.received, self._left, self._lock = secrets.token_urlsafe(24), received, MESSAGES, Lock()
        self._server = _Server(self, host or address())
        self.url = "http://{}:{}/{}/".format(*self._server.server_address[:2], self.word)
        self._thread = Thread(target=self._server.serve_forever, kwargs={"poll_interval": .2}, daemon=True)
        self._thread.start()

    def count(self):
        with self._lock:
            self._left -= 1
            return self._left >= 0

    def close(self):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(2)
