"""Opt-in HTTPS MCP relay for a paired, live desktop document.

An OAuth authorization server owns sign-in and consent. The relay keeps only
bounded, in-flight requests in memory. The desktop owns engineering receipts.
"""
from __future__ import annotations

import argparse
import asyncio
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time
from urllib.parse import urlsplit


MAX_REQUEST = 4 * 1024 * 1024
MAX_RESULT = 16 * 1024 * 1024
READ = "formamill:read"
WRITE = "formamill:write"
ARTIFACTS = "formamill:artifacts"
SCOPES = (READ, WRITE, ARTIFACTS)
SAFE_ROUTE = re.compile(r"[A-Za-z0-9_-]{24,96}\Z")
HEX_DIGEST = re.compile(r"[0-9a-f]{64}\Z")

# Only named, document-bound operations can be enabled on a remote pairing.
TOOL_SCOPES = {
    **dict.fromkeys(("capabilities", "documents", "summary", "selection",
                     "object_details", "review", "bill", "quote",
                     "operation_status"), READ),
    **dict.fromkeys(("preview", "commit", "discard", "undo", "redo",
                     "save", "retry_save", "cancel", "resolve"), WRITE),
    **dict.fromkeys(("render", "look", "export_job", "read_artifact"), ARTIFACTS),
}
SESSION_REFERENCES = {"commit", "discard", "operation_status", "cancel", "read_artifact"}
PATH_FIELDS = {"path", "output_path", "local_path", "native_path", "portable_path",
               "workspace_path", "filename_path", "directory", "output_dir", "file_path"}
CLIENT_ERRORS = {
    "APPROVAL_REQUIRED": "Review the exact action in FormaMill. Approve it there and retry.",
    "BRIDGE_RESULT_UNKNOWN": "The desktop result is unknown. Query operation status before retrying.",
    "NOT_CONNECTED": "Start the FormaMill workbench and check the desktop pairing.",
    "NOT_PAIRED": "Reconnect the dedicated desktop pairing.",
    "PROPOSAL_EXPIRED": "The preview expired. Read the current design and request a new preview.",
    "PROPOSAL_NOT_FOUND": "No current preview belongs to this connection. Request a new preview.",
    "REMOTE_BUSY": "The paired device is busy.",
    "REMOTE_DESKTOP_SCOPE": "Check the live document and edit permissions of the desktop pairing.",
    "REMOTE_DEVICE_OFFLINE": "The paired desktop did not receive the request.",
    "REMOTE_DOCUMENT_SCOPE": "Check that the paired project and live document are open.",
    "REMOTE_OUTCOME_UNKNOWN": "The desktop received the request. Query its operation status before retrying.",
    "REMOTE_RESULT_UNAVAILABLE": "The receipt could not be transferred. Query operation status.",
    "STALE_DOCUMENT": "Read the current project and request a new preview.",
}


def failure(code, message, retryable=False):
    return {"ok": False, "error": {"code": code, "message": message, "retryable": retryable}}


def _required_text(value, name, limit=1024):
    if not isinstance(value, str) or not value or len(value) > limit or value.strip() != value:
        raise ValueError(f"Invalid {name}")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"Invalid {name}")
    return value


def _https(value, name, *, origin=False):
    value = _required_text(value, name)
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or "?" in value or "#" in value
            or (origin and parsed.path not in ("", "/"))):
        raise ValueError(f"{name} must be an HTTPS {'origin' if origin else 'URL'}")
    return value.rstrip("/") if origin else value


def _tools(value):
    if not isinstance(value, list) or not value or any(not isinstance(name, str) for name in value):
        raise ValueError("tools must be a nonempty array of tool names")
    tools = frozenset(value)
    if tools - TOOL_SCOPES.keys():
        raise ValueError("Pairing names an unsupported remote tool")
    return tools


@dataclass(frozen=True)
class Route:
    id: str
    document: str
    project: str
    tools: frozenset[str]

    def __post_init__(self):
        if not isinstance(self.id, str) or not SAFE_ROUTE.fullmatch(self.id):
            raise ValueError("Invalid pairing ID")
        _required_text(self.document, "live document ID", 256)
        _required_text(self.project, "project ID", 256)
        if not self.tools or self.tools - TOOL_SCOPES.keys():
            raise ValueError("Pairing names an unsupported remote tool")

    @property
    def mcp_path(self):
        return f"/mcp/{self.id}"

    @property
    def metadata_path(self):
        return f"/.well-known/oauth-protected-resource{self.mcp_path}"

    @property
    def device_path(self):
        return f"/device/{self.id}"

    def scope_args(self, name, args):
        """Require the exact bound document and reject caller-supplied paths."""
        if name not in self.tools or not isinstance(args, dict) or _contains_path_field(args):
            return None
        if name in ("capabilities", "documents"):
            return {} if not args else None
        if name in SESSION_REFERENCES:
            # The desktop pairing restricts proposal and operation lookups to
            # the live document and the same business session.
            return args if "document" not in args and "project" not in args else None
        if args.get("document") != self.document:
            return None
        if "project" in args and args["project"] != self.project:
            return None
        return args


@dataclass(frozen=True)
class Pairing:
    route: Route
    subject: str
    client_id: str
    device_digest: str

    def __post_init__(self):
        _required_text(self.subject, "OAuth subject")
        _required_text(self.client_id, "OAuth client ID")
        if not isinstance(self.device_digest, str) or not HEX_DIGEST.fullmatch(self.device_digest):
            raise ValueError("Invalid device token digest")

    @classmethod
    def from_dict(cls, entry):
        return cls(Route(entry["id"], entry["document"], entry["project"], _tools(entry["tools"])),
                   entry["subject"], entry["client_id"], entry["device_digest"])

    def device_auth(self, token):
        if token is None or len(token) > 256:
            return False
        return hmac.compare_digest(self.device_digest, hashlib.sha256(token.encode("utf-8")).hexdigest())


def _contains_path_field(value):
    if isinstance(value, dict):
        return any(key in PATH_FIELDS or _contains_path_field(item) for key, item in value.items())
    return isinstance(value, list) and any(_contains_path_field(item) for item in value)


def _without_paths(value):
    if isinstance(value, dict):
        return {key: _without_paths(item) for key, item in value.items() if key not in PATH_FIELDS}
    if isinstance(value, list):
        return [_without_paths(item) for item in value]
    return value


def _scoped_result(route, name, result):
    if not isinstance(result, dict) or type(result.get("ok")) is not bool:
        return failure("REMOTE_BAD_RESULT", "The desktop bridge returned an invalid result.")
    if result.get("ok") is False:
        # Desktop exceptions may include a filesystem path or platform diagnostics.
        error = result.get("error", {})
        code = error.get("code", "REMOTE_DESKTOP_ERROR") if isinstance(error, dict) else "REMOTE_DESKTOP_ERROR"
        if not isinstance(code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,80}", code):
            code = "REMOTE_DESKTOP_ERROR"
        return failure(code, CLIENT_ERRORS.get(code, "FormaMill rejected the request. Check the desktop for details."),
                       isinstance(error, dict) and error.get("retryable") is True)
    data = result.get("data")
    if not isinstance(data, dict):
        return failure("REMOTE_BAD_RESULT", "The desktop bridge returned an invalid result.")
    if name == "documents":
        records = data.get("documents", [])
        if not isinstance(records, list):
            return failure("REMOTE_BAD_RESULT", "The desktop returned an invalid document list.")
        return {"ok": True, "data": {"documents": [
            _without_paths(row) for row in records if isinstance(row, dict)
            and row.get("document") == route.document and row.get("project") == route.project
        ]}}
    for bound in (data, data.get("binding")):
        if isinstance(bound, dict) and (
            bound.get("document", route.document) != route.document
            or bound.get("project", route.project) != route.project
        ):
            return failure("REMOTE_DOCUMENT_SCOPE", "The result did not match the paired live document.")
    return {"ok": True, "data": _without_paths(data)}


def _bearer(headers):
    values = headers.getlist("authorization")
    if len(values) != 1:
        return None
    scheme, separator, token = values[0].partition(" ")
    if separator and scheme.lower() == "bearer" and re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token) and len(token) <= 8192:
        return token
    return None


def _authorized_scopes(claims, *, issuer, audience, pairing, now=None):
    """Accept only active, user-bound tokens for the exact MCP resource."""
    if not isinstance(claims, Mapping):
        return frozenset()
    if claims.get("active") is not True or claims.get("iss") != issuer:
        return frozenset()
    if claims.get("sub") != pairing.subject or claims.get("client_id") != pairing.client_id:
        return frozenset()
    aud = claims.get("aud")
    if not (aud == audience or isinstance(aud, list) and audience in aud):
        return frozenset()
    exp = claims.get("exp")
    current = time.time() if now is None else now
    if type(exp) not in (int, float) or (isinstance(exp, float) and not math.isfinite(exp)) or exp <= current:
        return frozenset()
    nbf = claims.get("nbf", current)
    if type(nbf) not in (int, float) or (isinstance(nbf, float) and not math.isfinite(nbf)) or nbf > current:
        return frozenset()
    scope = claims.get("scope", "")
    return frozenset(scope.split()) & set(SCOPES) if isinstance(scope, str) else frozenset()


@dataclass(frozen=True)
class RelaySettings:
    public_origin: str
    issuer: str
    introspection_url: str
    introspection_client: str
    pairings: tuple[Pairing, ...]
    browser_origins: frozenset[str] = frozenset()

    @classmethod
    def load(cls, path):
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        pairings = tuple(Pairing.from_dict(entry) for entry in value["pairings"])
        if not pairings or len({pair.route.id for pair in pairings}) != len(pairings):
            raise ValueError("Relay must have unique pairing IDs")
        if len({pair.device_digest for pair in pairings}) != len(pairings):
            raise ValueError("Device credentials must be distinct for each pairing")
        return cls(_https(value["public_origin"], "relay origin", origin=True),
                   _https(value["issuer"], "OAuth issuer"),
                   _https(value["introspection_url"], "OAuth introspection endpoint"),
                   _required_text(value["introspection_client"], "OAuth introspection client"),
                   pairings,
                   frozenset(_https(item, "browser origin", origin=True)
                             for item in value.get("browser_origins", [])))


@dataclass
class _Request:
    id: str
    tool: str
    args: dict
    completion: asyncio.Future
    delivered: bool = False


class RelayQueue:
    """An asyncio-only handoff. Claimed requests are never delivered twice."""

    def __init__(self, *, capacity=8, timeout=55, poll_time=12):
        self.capacity = capacity
        self.timeout = timeout
        self.poll_time = poll_time
        self._queued = asyncio.Queue(maxsize=capacity)
        self._pending = {}

    async def submit(self, tool, args):
        if len(self._pending) >= self.capacity:
            return failure("REMOTE_BUSY", "The paired device is busy.", True)
        request = _Request(secrets.token_urlsafe(18), tool, args, asyncio.get_running_loop().create_future())
        self._pending[request.id] = request
        try:
            self._queued.put_nowait(request.id)
            return await asyncio.wait_for(request.completion, self.timeout)
        except asyncio.QueueFull:
            return failure("REMOTE_BUSY", "The paired device is busy.", True)
        except TimeoutError:
            if request.delivered:
                return failure("REMOTE_OUTCOME_UNKNOWN",
                               "The desktop received the request. Query its operation status before retrying.")
            return failure("REMOTE_DEVICE_OFFLINE", "The paired desktop did not receive the request.", True)
        finally:
            self._pending.pop(request.id, None)
            if not request.delivered:
                # Remove expired IDs even when no desktop has polled this queue.
                remaining = []
                while not self._queued.empty():
                    pending_id = self._queued.get_nowait()
                    if pending_id != request.id:
                        remaining.append(pending_id)
                for pending_id in remaining:
                    self._queued.put_nowait(pending_id)

    async def checkout(self):
        deadline = asyncio.get_running_loop().time() + self.poll_time
        while True:
            try:
                request_id = await asyncio.wait_for(self._queued.get(), max(0, deadline - asyncio.get_running_loop().time()))
            except TimeoutError:
                return None
            request = self._pending.get(request_id)
            if request is not None and not request.completion.done():
                request.delivered = True
                return {"id": request.id, "tool": request.tool, "args": request.args}

    def finish(self, request_id, result):
        request = self._pending.get(request_id)
        if request is None or not request.delivered or request.completion.done():
            return False
        request.completion.set_result(result)
        return True


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


async def _bounded_json(request, limit):
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise ValueError("Body too large")
    return json.loads(data)


def _no_store():
    return {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def create_app(settings, tools, *, introspection_secret=None, verify_token=None, queues=None):
    """Build the official SDK's HTTP app with strict per-request authorization."""
    import httpx2 as httpx
    from starlette.datastructures import Headers
    from starlette.responses import JSONResponse, Response
    from starlette.routing import Route as HttpRoute

    from .agent_mcp import make_server

    if verify_token is None:
        _required_text(introspection_secret, "OAuth introspection secret", 8192)

        async def verify_token(token):
            # There is no success cache. IdP revocation affects the next request.
            async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client:
                async with client.stream(
                    "POST", settings.introspection_url,
                    auth=(settings.introspection_client, introspection_secret),
                    data={"token": token, "token_type_hint": "access_token"},
                    headers={"Accept": "application/json"},
                ) as response:
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 64 * 1024:
                            raise ValueError("Introspection response too large")
                    return json.loads(body)

    tools_by_name = {tool["name"]: tool for tool in tools}
    pairings = {pair.route.id: pair for pair in settings.pairings}
    unknown = set().union(*(pair.route.tools for pair in settings.pairings)) - tools_by_name.keys()
    if unknown:
        raise ValueError("Remote tools absent from the local catalog: " + ", ".join(sorted(unknown)))
    queues = {pair_id: RelayQueue() for pair_id in pairings} if queues is None else queues
    caller = ContextVar("formamill_remote_caller")

    def allowed_tools():
        pair, scopes = caller.get()
        return [
            {**tools_by_name[name], "securitySchemes": [{
                "type": "oauth2", "scopes": list(dict.fromkeys((READ, TOOL_SCOPES[name]))),
            }]}
            for name in sorted(pair.route.tools) if TOOL_SCOPES[name] in scopes
        ]

    async def invoke(name, args):
        pair, scopes = caller.get()
        route = pair.route
        if name not in route.tools or TOOL_SCOPES[name] not in scopes:
            return failure("REMOTE_SCOPE", "This tool is outside the approved remote scopes.")
        try:
            scoped = route.scope_args(name, args)
        except RecursionError:
            scoped = None
        if scoped is None:
            return failure("REMOTE_DOCUMENT_SCOPE",
                           "Choose the paired live document and leave local file paths unset.")
        if name == "capabilities":
            return {"ok": True, "data": {"tools": allowed_tools(), "remote": True}}
        result = await queues[route.id].submit(name, scoped)
        return _scoped_result(route, name, result)

    def advertised_scopes(route):
        return [scope for scope in SCOPES if scope == READ or scope in {TOOL_SCOPES[name] for name in route.tools}]

    def unauthorized(route, status, error=None):
        scopes = " ".join(advertised_scopes(route))
        value = f'Bearer resource_metadata="{settings.public_origin}{route.metadata_path}", scope="{scopes}"'
        if error:
            value += f', error="{error}"'
        return JSONResponse({"error": error or "authorization_required"}, status_code=status,
                            headers={**_no_store(), "WWW-Authenticate": value})

    async def metadata(request):
        pair = pairings.get(request.path_params["pair_id"])
        if pair is None:
            return Response(status_code=404, headers=_no_store())
        return JSONResponse({"resource": settings.public_origin + pair.route.mcp_path,
                             "authorization_servers": [settings.issuer],
                             "scopes_supported": advertised_scopes(pair.route),
                             "bearer_methods_supported": ["header"]},
                            headers=_no_store())

    def device_pair(request):
        pair = pairings.get(request.path_params["pair_id"])
        return pair if pair and pair.device_auth(_bearer(request.headers)) else None

    async def poll(request):
        pair = device_pair(request)
        if pair is None:
            return Response(status_code=401, headers=_no_store())
        result = await queues[pair.route.id].checkout()
        if result is None:
            return Response(status_code=204, headers=_no_store())
        return JSONResponse(result, headers=_no_store())

    async def device_status(request):
        if device_pair(request) is None:
            return Response(status_code=401, headers=_no_store())
        return Response(status_code=204, headers=_no_store())

    async def complete(request):
        pair = device_pair(request)
        if pair is None:
            return Response(status_code=401, headers=_no_store())
        request_id = request.path_params["request_id"]
        if not SAFE_ROUTE.fullmatch(request_id):
            return Response(status_code=404, headers=_no_store())
        if request.headers.get("content-type") != "application/json":
            return Response(status_code=415, headers=_no_store())
        try:
            result = await _bounded_json(request, MAX_RESULT)
        except (ValueError, RecursionError):
            return Response(status_code=400, headers=_no_store())
        if not isinstance(result, dict) or type(result.get("ok")) is not bool:
            return Response(status_code=400, headers=_no_store())
        if not queues[pair.route.id].finish(request_id, result):
            return Response(status_code=404, headers=_no_store())
        return Response(status_code=204, headers=_no_store())

    server = make_server(allowed_tools, invoke)
    app = server.streamable_http_app(
        streamable_http_path="/mcp/{pair_id}", json_response=True, stateless_http=True,
        host=urlsplit(settings.public_origin).hostname, max_request_body_size=MAX_REQUEST,
        custom_starlette_routes=[
            HttpRoute("/.well-known/oauth-protected-resource/mcp/{pair_id}", metadata, methods=["GET"]),
            HttpRoute("/device/{pair_id}/status", device_status, methods=["GET"]),
            HttpRoute("/device/{pair_id}/poll", poll, methods=["POST"]),
            HttpRoute("/device/{pair_id}/result/{request_id}", complete, methods=["POST"]),
        ],
    )
    public_host = urlsplit(settings.public_origin).netloc

    async def authorized_app(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)

        async def send_private(message):
            if message["type"] == "http.response.start":
                headers = [(name, value) for name, value in message["headers"]
                           if name.lower() not in (b"cache-control", b"x-content-type-options")]
                message = {**message, "headers": headers + [
                    (name.lower().encode("ascii"), value.encode("ascii")) for name, value in _no_store().items()
                ]}
            await send(message)

        headers = Headers(scope=scope)
        path = scope["path"]
        origins = headers.getlist("origin")
        if headers.getlist("host") != [public_host] or (
            origins and (path.startswith("/device/") or len(origins) != 1
                         or origins[0] not in settings.browser_origins)
        ):
            return await Response(status_code=403)(scope, receive, send_private)
        if not path.startswith("/mcp"):
            return await app(scope, receive, send_private)
        pair = pairings.get(path.removeprefix("/mcp/"))
        if pair is None:
            return await Response(status_code=404)(scope, receive, send_private)
        route = pair.route
        token = _bearer(headers)
        if token is None:
            return await unauthorized(route, 401)(scope, receive, send_private)
        try:
            claims = await verify_token(token)
        except (OSError, httpx.HTTPError, ValueError, RecursionError):
            return await JSONResponse({"error": "authorization_unavailable"}, status_code=503)(
                scope, receive, send_private
            )
        scopes = _authorized_scopes(claims, issuer=settings.issuer,
                                    audience=settings.public_origin + route.mcp_path, pairing=pair)
        if not scopes:
            return await unauthorized(route, 401, "invalid_token")(scope, receive, send_private)
        if READ not in scopes:
            return await unauthorized(route, 403, "insufficient_scope")(scope, receive, send_private)
        context = caller.set((pair, scopes))
        try:
            return await app(scope, receive, send_private)
        finally:
            caller.reset(context)

    return authorized_app


class DeviceWorker:
    """Poll only an explicitly configured relay; forward bounded calls to the loopback client."""

    def __init__(self, route, origin, device_token, bridge, client):
        self.route = route
        self.origin = _https(origin, "relay origin", origin=True)
        self.device_path = self.origin + route.device_path
        if not isinstance(device_token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", device_token):
            raise ValueError("Invalid device credential")
        self.headers = {"Authorization": f"Bearer {device_token}"}
        self.bridge = bridge
        self.client = client

    def _desktop(self, *, write):
        capabilities = self.bridge.invoke("capabilities", {})
        if not capabilities.get("ok"):
            return _scoped_result(self.route, "capabilities", capabilities)
        scope = capabilities.get("data", {}).get("scope")
        if not isinstance(scope, dict) or scope.get("document") != self.route.document:
            return failure("REMOTE_DESKTOP_SCOPE", "Pair the desktop session to this live document.")
        if write and scope.get("write") is not True:
            return failure("REMOTE_DESKTOP_SCOPE", "The desktop session does not allow edits.")
        documents = _scoped_result(self.route, "documents", self.bridge.invoke("documents", {}))
        if not documents.get("ok"):
            return documents
        if not documents["data"]["documents"]:
            return failure("REMOTE_DOCUMENT_SCOPE", "The paired project is no longer open.")
        return documents

    @staticmethod
    def _requires_write(name):
        return TOOL_SCOPES[name] == WRITE or name in {"render", "look", "export_job"}

    def check(self):
        self.client.get(self.device_path + "/status", headers=self.headers).raise_for_status()
        return self._desktop(write=any(self._requires_write(name) for name in self.route.tools))

    def _dispatch(self, name, args):
        documents = self._desktop(write=self._requires_write(name))
        if not documents["ok"] or name == "documents":
            return documents
        return _scoped_result(self.route, name, self.bridge.invoke(name, args))

    def poll_once(self):
        with self.client.stream("POST", self.device_path + "/poll", headers=self.headers) as response:
            if response.status_code == 204:
                return False
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > MAX_REQUEST + 4096:
                    raise ValueError("Remote request is too large")
        request = json.loads(body)
        if not isinstance(request, dict) or not isinstance(request.get("id"), str) or not SAFE_ROUTE.fullmatch(request["id"]):
            raise ValueError("Invalid remote request")
        name = request.get("tool")
        try:
            args = self.route.scope_args(name, request.get("args")) if isinstance(name, str) else None
        except RecursionError:
            args = None
        if args is None or name == "capabilities":
            result = failure("REMOTE_DOCUMENT_SCOPE", "This request is outside the paired live document.")
        else:
            result = self._dispatch(name, args)
        try:
            body = _json_bytes(result)
        except (TypeError, ValueError, RecursionError):
            body = b""
        if not body or len(body) > MAX_RESULT:
            body = _json_bytes(failure("REMOTE_RESULT_UNAVAILABLE",
                                      "The desktop receipt could not be transferred. Query operation status."))
        response = self.client.post(f"{self.device_path}/result/{request['id']}", content=body,
                                    headers={**self.headers, "Content-Type": "application/json"})
        if response.status_code != 404:
            response.raise_for_status()
        return True


def _read_secret(path):
    if Path(path).is_symlink():
        raise ValueError("Use a private credential file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), encoding="utf-8") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or (
            os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077)
        ):
            raise ValueError("Use a credential file readable only by the service user")
        value = file.read(8194).rstrip("\r\n")
    return _required_text(value, "credential", 8192)


def _issue_device_secret(path):
    token = secrets.token_urlsafe(32)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o600), "w", encoding="utf-8") as file:
        file.write(token + "\n")
    print(json.dumps({"id": secrets.token_urlsafe(24), "device_digest": hashlib.sha256(token.encode()).hexdigest()}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    issue = sub.add_parser("issue", help="create a private device credential and print its public route metadata")
    issue.add_argument("--secret-file", required=True)
    serve = sub.add_parser("serve", help="run the relay on loopback behind an HTTPS reverse proxy")
    serve.add_argument("--config", required=True)
    serve.add_argument("--introspection-secret-file", required=True)
    serve.add_argument("--catalog")
    serve.add_argument("--port", default=8735, type=int)
    worker = sub.add_parser("worker", help="poll an approved relay and call the local FormaMill bridge")
    worker.add_argument("--config", required=True)
    worker.add_argument("--device-secret-file", required=True)
    worker.add_argument("--bridge-pairing", required=True)
    worker.add_argument("--check", action="store_true", help="check both pairings without receiving tool requests")
    args = parser.parse_args(argv)

    if args.command == "issue":
        _issue_device_secret(args.secret_file)
    elif args.command == "serve":
        import uvicorn

        if not 1 <= args.port <= 65535:
            parser.error("--port must be between 1 and 65535")
        settings = RelaySettings.load(args.config)
        if args.catalog:
            tools = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
        else:
            from .agent_service import tool_catalog

            tools = tool_catalog()
        secret = _read_secret(args.introspection_secret_file)
        uvicorn.run(create_app(settings, tools, introspection_secret=secret),
                    host="127.0.0.1", port=args.port, proxy_headers=False, access_log=False,
                    ws="none", timeout_graceful_shutdown=5)
    else:
        import httpx2 as httpx
        from .agent_bridge import BridgeClient

        value = json.loads(Path(args.config).read_text(encoding="utf-8"))
        route = Route(value["id"], value["document"], value["project"], _tools(value["tools"]))
        bridge = BridgeClient(args.bridge_pairing)
        secret = _read_secret(args.device_secret_file)
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
            worker = DeviceWorker(route, value["relay"], secret, bridge, client)
            if args.check:
                try:
                    result = worker.check()
                except httpx.HTTPStatusError as exc:
                    print(f"Relay rejected the pairing (HTTP {exc.response.status_code}).", file=sys.stderr)
                    return 1
                except httpx.HTTPError:
                    print("Could not connect to the HTTPS relay.", file=sys.stderr)
                    return 1
                if not result["ok"]:
                    print(result["error"]["message"], file=sys.stderr)
                    return 1
                print("The relay and the bound live desktop project are reachable.")
                return 0
            print("FormaMill remote worker started for one live document.", file=sys.stderr)
            try:
                while True:
                    try:
                        worker.poll_once()
                    except httpx.HTTPStatusError as exc:
                        if exc.response.status_code in (401, 403):
                            print("Remote pairing rejected. Check credentials or pair again.", file=sys.stderr)
                            return 1
                        time.sleep(3)
                    except (OSError, httpx.HTTPError, ValueError, RecursionError):
                        time.sleep(3)
            except KeyboardInterrupt:
                return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
