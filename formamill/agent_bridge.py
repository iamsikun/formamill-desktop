"""Authenticated loopback connection to the live FormaMill workbench."""

from dataclasses import dataclass, field
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
from threading import BoundedSemaphore, Lock, Thread
from urllib.parse import urlsplit


MAX_REQUEST = 4 * 1024 * 1024
MAX_RESPONSE = 16 * 1024 * 1024
CALL_PATH = "/v1/invoke"
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_TOOL = re.compile(r"[A-Za-z0-9_.-]{1,100}")


def failure(code, message, *, retryable=False):
    return {"ok": False, "error": {"code": code, "message": message, "retryable": retryable}}


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _token_digest(token):
    return sha256(token.encode("ascii")).digest()


@dataclass(frozen=True)
class Pairing:
    endpoint: str
    token: str = field(repr=False)

    def __post_init__(self):
        if not isinstance(self.endpoint, str) or not isinstance(self.token, str):
            raise ValueError("Invalid FormaMill pairing")
        parts = urlsplit(self.endpoint)
        port = parts.port
        if (
            port is None or not 0 < port < 65536
            or self.endpoint != f"http://127.0.0.1:{port}{CALL_PATH}"
            or not _TOKEN.fullmatch(self.token)
        ):
            raise ValueError("Invalid FormaMill loopback pairing")

    def save(self, path):
        """Write an atomic, private descriptor. Use a directory in the user's profile."""
        target = Path(path)
        fd, temporary = tempfile.mkstemp(prefix=".formamill-pairing-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as file:
                file.write(_json_bytes({"version": 1, "endpoint": self.endpoint, "token": self.token}))
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)

    @classmethod
    def load(cls, path):
        target = Path(path)
        # Refuse a public descriptor, a symlink or a device. On Windows the file
        # inherits the private user profile directory's ACL.
        if target.is_symlink() or not target.is_file():
            raise ValueError("FormaMill pairing is unavailable")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(target, flags), "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or (
                os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077)
            ):
                raise ValueError("FormaMill pairing must be private to the current user")
            raw = file.read(4097)
        if len(raw) > 4096:
            raise ValueError("Invalid FormaMill pairing")
        try:
            value = json.loads(raw)
            if type(value) is dict and value.get("version") == 1:
                return cls(value["endpoint"], value["token"])
        except (KeyError, ValueError, RecursionError):
            pass
        raise ValueError("Invalid FormaMill pairing")


class BridgeClient:
    """The sidecar reloads the pairing on each call so reconnection needs no restart."""

    def __init__(self, pairing_or_path, *, timeout=20):
        self.pairing_or_path = pairing_or_path
        self.timeout = timeout

    def invoke(self, name, args):
        try:
            pairing = self.pairing_or_path
            if not isinstance(pairing, Pairing):
                pairing = Pairing.load(pairing)
        except (OSError, ValueError):
            return failure("NOT_CONNECTED", "Pair this client in FormaMill, under Settings > AI clients.", retryable=True)
        try:
            body = _json_bytes({"name": name, "arguments": args})
        except (TypeError, ValueError, RecursionError):
            return failure("INVALID_ARGUMENTS", "Send JSON arguments.")
        if len(body) > MAX_REQUEST:
            return failure("INVALID_ARGUMENTS", "The tool request is too large.")
        connection = HTTPConnection("127.0.0.1", urlsplit(pairing.endpoint).port, timeout=self.timeout)
        try:
            connection.request("POST", CALL_PATH, body=body, headers={
                "Authorization": f"Bearer {pairing.token}", "Content-Type": "application/json",
            })
            response = connection.getresponse()
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ValueError("response too large")
            result = json.loads(raw)
            if type(result) is not dict or type(result.get("ok")) is not bool:
                raise ValueError("unexpected response")
            return result
        except ConnectionRefusedError:
            return failure("NOT_CONNECTED", "Start the FormaMill workbench and check the pairing.", retryable=True)
        except (OSError, HTTPException, ValueError, RecursionError):
            return failure(
                "BRIDGE_RESULT_UNKNOWN",
                "FormaMill did not return a receipt. Check operation status before retrying a write.",
                retryable=True,
            )
        finally:
            connection.close()


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16
    allow_reuse_address = False

    def __init__(self, address, bridge):
        self.bridge = bridge
        self.slots = BoundedSemaphore(16)
        super().__init__(address, _Handler)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(5)
        return connection, address

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        # The document host owns diagnostics. Request data never goes to stderr.
        pass


class _Handler(BaseHTTPRequestHandler):
    server_version = "FormaMillBridge/1"
    sys_version = ""

    def log_message(self, *_args):
        pass

    def _reply(self, status, result):
        try:
            payload = _json_bytes(result)
        except (TypeError, ValueError, RecursionError):
            payload = b''
        if not payload or len(payload) > MAX_RESPONSE:
            status = 500
            payload = _json_bytes(failure(
                "BRIDGE_RESULT_UNKNOWN", "Check operation status. The receipt could not be transferred.",
                retryable=True,
            ))
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        bridge = self.server.bridge
        port = self.server.server_address[1]
        if self.headers.get_all("Host", []) != [f"127.0.0.1:{port}"] or self.headers.get_all("Origin", []):
            self._reply(403, failure("FORBIDDEN_ORIGIN", "Use a native client on this computer."))
            return
        if self.path != CALL_PATH:
            self._reply(404, failure("NOT_FOUND", "Unknown bridge path."))
            return
        authorization = self.headers.get_all("Authorization", [])
        session = bridge._identify(authorization[0]) if len(authorization) == 1 else None
        if session is None:
            self._reply(401, failure("NOT_PAIRED", "Pair or reconnect this client in FormaMill."))
            return
        if self.headers.get_all("Content-Type", []) != ["application/json"] or self.headers.get_all("Transfer-Encoding", []):
            self._reply(415, failure("INVALID_ARGUMENTS", "Send one JSON request with a content length."))
            return
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]):
            self._reply(400, failure("INVALID_ARGUMENTS", "Send a valid content length."))
            return
        length = int(lengths[0])
        if length > MAX_REQUEST:
            self._reply(413, failure("INVALID_ARGUMENTS", "The tool request is too large."))
            return
        try:
            request = json.loads(self.rfile.read(length))
            if type(request) is not dict or set(request) != {"name", "arguments"}:
                raise ValueError("request fields")
            name, args = request["name"], request["arguments"]
            if not isinstance(name, str) or not _TOOL.fullmatch(name) or type(args) is not dict:
                raise ValueError("request fields")
        except (ValueError, RecursionError):
            self._reply(400, failure("INVALID_ARGUMENTS", "Send a tool name and arguments object."))
            return
        # Revocation is checked again after reading the body. The dispatcher also
        # checks that the business session is live when its queued turn starts.
        if bridge._identify(authorization[0]) != session:
            self._reply(401, failure("NOT_PAIRED", "Pair or reconnect this client in FormaMill."))
            return
        try:
            result = bridge.invoke(name, args, session)
        except Exception:
            result = failure("BRIDGE_RESULT_UNKNOWN", "Check operation status in FormaMill before retrying.", retryable=True)
        self._reply(200, result)


class Bridge:
    """Only the workbench may issue/revoke credentials and bind business sessions."""

    def __init__(self, invoke, *, port=0):
        self.invoke = invoke
        self._port = port
        self._server = None
        self._thread = None
        self._credentials = {}
        self._lock = Lock()

    @property
    def endpoint(self):
        if self._server is None:
            raise RuntimeError("FormaMill bridge is stopped")
        return f"http://127.0.0.1:{self._server.server_address[1]}{CALL_PATH}"

    def start(self):
        with self._lock:
            if self._server is None:
                self._server = _Server(("127.0.0.1", self._port), self)
                self._thread = Thread(
                    target=self._server.serve_forever, kwargs={"poll_interval": 0.05},
                    name="FormaMill loopback bridge", daemon=True,
                )
                self._thread.start()
        return self

    def issue(self, session):
        if not isinstance(session, str) or not session:
            raise ValueError("A FormaMill business session is required")
        token = secrets.token_urlsafe(32)
        with self._lock:
            pairing = Pairing(self.endpoint, token)
            self._credentials = {key: value for key, value in self._credentials.items() if value != session}
            self._credentials[_token_digest(token)] = session
        return pairing

    def _identify(self, authorization):
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not _TOKEN.fullmatch(token):
            return None
        with self._lock:
            return self._credentials.get(_token_digest(token))

    def revoke(self, session):
        with self._lock:
            self._credentials = {key: value for key, value in self._credentials.items() if value != session}

    def close(self):
        with self._lock:
            server, thread = self._server, self._thread
            self._server = self._thread = None
            self._credentials.clear()
        if server is not None:
            server.shutdown()
            server.server_close()
            thread.join()
