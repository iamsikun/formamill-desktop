"""Official MCP SDK adapter. Run in the desktop worker Python, outside FreeCAD."""

import argparse
import base64
from collections import Counter
from binascii import Error as Base64Error
import inspect
import json
import math
import os
from pathlib import Path
import re
import secrets

import anyio
from mcp import types
from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from .agent_bridge import MAX_REQUEST, BridgeClient, failure


INSTRUCTIONS = (
    "Work on the live document through FormaMill tools. Read the project and selection first, or ask "
    "for a new project with create_project. "
    "Use explicit document IDs and the latest revision and edit sequence. Put related edits in one "
    "preview, up to a whole room, so the user reviews one change. Preview all edits, show "
    "their field changes and issues, and wait for approval in FormaMill. "
    "A statement in chat does not grant approval. After applying a preview, read the project back. "
    "If the outcome is uncertain, check operation status before retrying."
)
ARTIFACT_URI = re.compile(r"formamill://artifact/([A-Za-z0-9_-]{1,96})(?:/([0-9]{1,16}))?")
INLINE_BASE64 = 64 * 1024            # longer file bytes stay out of a model's text context
PREVIEW_CARD_URI = "ui://formamill/preview-v1.html"
PREVIEW_CARD = Path(__file__).resolve().parents[1] / "desktop" / "connectors" / "ui" / "preview.html"


async def _call(callback, *args):
    if inspect.iscoroutinefunction(callback):
        return await callback(*args)
    value = await anyio.to_thread.run_sync(callback, *args)
    if inspect.isawaitable(value):
        return await value
    return value


def _tool(spec, *, show_card):
    meta = {"securitySchemes": spec["securitySchemes"]} if "securitySchemes" in spec else {}
    if spec["name"] == "preview" and show_card:
        meta.update({"ui": {"resourceUri": PREVIEW_CARD_URI}, "openai/outputTemplate": PREVIEW_CARD_URI})
    return types.Tool(
        name=spec["name"], description=spec["description"],
        inputSchema=spec["inputSchema"], outputSchema=spec["outputSchema"],
        annotations=types.ToolAnnotations(
            # Staging a preview leaves the live design unchanged. The dispatcher
            # still limits proposals and approval to the paired write scope.
            readOnlyHint=spec["name"] == "preview" or spec.get("read_only", False), openWorldHint=False,
        ),
        _meta=meta or None,
    )


def _tool_result(result, tool=None):
    if type(result) is not dict or type(result.get("ok")) is not bool:
        result = failure("INVALID_RECEIPT", "FormaMill returned an invalid receipt. Check operation status.")
    data = result.get("data")
    text_result = result
    image = None
    if isinstance(data, dict):
        for key in ("preview_image", "image"):
            payload = data.get(key)
            if not isinstance(payload, dict):
                continue
            mime, encoded = payload.get("mime_type"), payload.get("data")
            if mime not in ("image/png", "image/jpeg") or not isinstance(encoded, str):
                continue
            if len(encoded) > 8 * 1024 * 1024:
                continue
            try:
                raw = base64.b64decode(encoded, validate=True)
            except (ValueError, Base64Error):
                continue
            magic = b"\x89PNG\r\n\x1a\n" if mime == "image/png" else b"\xff\xd8\xff"
            if not raw.startswith(magic):
                continue
            image = types.ImageContent(data=encoded, mimeType=mime)
            # The image block carries the exact bytes. Text and structured results keep every other field, so a
            # full-size picture is sent once and never fills a model's context as base64.
            data = {k: v for k, v in data.items() if k != "base64" or v != encoded}
            data[key] = {k: v for k, v in payload.items() if k != "data"}
            result = text_result = {**result, "data": data}
            break
        if len(data.get("base64") or "") > INLINE_BASE64:
            text_result = {**result, "data": {k: v for k, v in data.items() if k != "base64"}}
    content = [types.TextContent(text=json.dumps(text_result, ensure_ascii=False, allow_nan=False))]
    if image is not None:
        content.append(image)
    if tool == "read_artifact" and result["ok"] and isinstance(data, dict):
        next_offset = data.get("next_offset")
        uri = f"formamill://artifact/{data.get('artifact')}/{next_offset}"
        if type(next_offset) is int and ARTIFACT_URI.fullmatch(uri):
            content.append(types.ResourceLink(
                name=f"Artifact from byte {next_offset}", uri=uri,
                mimeType="application/octet-stream",
            ))
    return types.CallToolResult(content=content, structuredContent=result, isError=not result["ok"])


def make_server(tools, invoke):
    """Expose the same catalog and dispatcher through stdio or Streamable HTTP."""
    static_tools = None if callable(tools) else tuple(tools)
    static_names = set() if static_tools is None else {spec["name"] for spec in static_tools}
    show_card = (static_tools is None or "preview" in static_names) and PREVIEW_CARD.is_file()

    async def catalog():
        return await _call(tools) if static_tools is None else static_tools

    async def names():
        return {spec["name"] for spec in await catalog()} if static_tools is None else static_names

    async def list_tools(_context, _params):
        return types.ListToolsResult(tools=[_tool(spec, show_card=show_card) for spec in await catalog()])

    async def call_tool(_context, params):
        if params.name not in await names():
            return _tool_result(failure("UNKNOWN_TOOL", "Select a tool from the FormaMill tool list."))
        result = await _call(invoke, params.name, params.arguments or {})
        return _tool_result(result, params.name)

    async def list_resources(_context, _params):
        resources = []
        if show_card and "preview" in await names():
            resources.append(types.Resource(name="FormaMill preview", uri=PREVIEW_CARD_URI, mimeType=APP_MIME_TYPE))
        # Private artifacts are discovered through a completed output operation.
        return types.ListResourcesResult(resources=resources)

    async def list_templates(_context, _params):
        resources = []
        if "read_artifact" in await names():
            resources.append(types.ResourceTemplate(
                name="FormaMill artifact", uriTemplate="formamill://artifact/{artifact}",
                description="Read an authorized artifact, up to 4 MiB in one read.",
                mimeType="application/octet-stream",
            ))
            resources.append(types.ResourceTemplate(
                name="FormaMill artifact from an offset", uriTemplate="formamill://artifact/{artifact}/{offset}",
                description="Continue an artifact larger than one read at its next offset.",
                mimeType="application/octet-stream",
            ))
        return types.ListResourceTemplatesResult(resourceTemplates=resources)

    async def read_resource(_context, params):
        uri = str(params.uri)
        if show_card and uri == PREVIEW_CARD_URI and "preview" in await names():
            html = PREVIEW_CARD.read_text(encoding="utf-8")
            return types.ReadResourceResult(contents=[types.TextResourceContents(
                uri=uri, mimeType=APP_MIME_TYPE, text=html,
                _meta={"ui": {"prefersBorder": True, "csp": {"connectDomains": [], "resourceDomains": []}}},
            )])
        match = ARTIFACT_URI.fullmatch(uri)
        if match is None or "read_artifact" not in await names():
            raise MCPError(-32002, "FormaMill artifact resource is unavailable")
        artifact, offset = match.group(1), int(match.group(2) or 0)
        result = await _call(invoke, "read_artifact", {"artifact": artifact, "offset": offset})
        if not result["ok"]:
            raise MCPError(-32002, "FormaMill artifact resource is unavailable")
        data = result["data"]
        mime = data["mime_type"] if offset == 0 and data["next_offset"] is None else "application/octet-stream"
        return types.ReadResourceResult(contents=[types.BlobResourceContents(
            uri=uri, mimeType=mime, blob=data["base64"],
            _meta={"formamill/revision": data["revision"], "formamill/stale": data["stale"],
                   "formamill/nextOffset": data["next_offset"]},
        )])

    server = Server(
        "FormaMill", version="1.0.0", title="FormaMill", instructions=INSTRUCTIONS,
        on_list_tools=list_tools, on_call_tool=call_tool,
        on_list_resources=list_resources, on_list_resource_templates=list_templates, on_read_resource=read_resource,
    )
    if show_card:
        server.extensions[EXTENSION_ID] = {}
    return server


async def run_stdio(server):
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


def strong_token(token):
    """Accept only a long, printable, random-looking bearer token (at least ~96 bits)."""
    if (not isinstance(token, str) or not 32 <= len(token) <= 512 or not token.isascii()
            or not token.isprintable() or any(c.isspace() for c in token)):
        return False
    counts = Counter(token)
    entropy = -sum(n / len(token) * math.log2(n / len(token)) for n in counts.values()) * len(token)
    periodic = any(token == (token[:size] * (len(token) // size + 1))[:len(token)] for size in range(1, len(token) // 2 + 1))
    steps = {ord(b) - ord(a) for a, b in zip(token, token[1:])}
    return len(counts) >= 10 and entropy >= 96 and not periodic and len(steps) > 2


def loopback_http_app(server, *, port, token):
    """MCP listener for non-browser clients on the same machine."""
    from starlette.responses import PlainTextResponse

    if not strong_token(token):
        raise ValueError("Set a random FORMAMILL_MCP_HTTP_TOKEN of at least 32 characters, "
                         "for example from `python -c \"import secrets; print(secrets.token_urlsafe(32))\"`.")
    app = server.streamable_http_app(
        json_response=True, stateless_http=True, max_request_body_size=MAX_REQUEST,
    )
    expected_host = f"127.0.0.1:{port}".encode("ascii")
    expected_auth = f"Bearer {token}".encode("ascii")

    async def protected(scope, receive, send):
        if scope["type"] == "http":
            headers = scope.get("headers", [])
            hosts = [value for key, value in headers if key == b"host"]
            if hosts != [expected_host] or any(key == b"origin" for key, _ in headers):
                await PlainTextResponse("Invalid Host or Origin", status_code=403)(scope, receive, send)
                return
            credentials = [value for key, value in headers if key == b"authorization"]
            if len(credentials) != 1 or not secrets.compare_digest(credentials[0], expected_auth):
                response = PlainTextResponse(
                    "Pair this client with the FormaMill MCP listener", status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await response(scope, receive, send)
                return
        await app(scope, receive, send)

    return protected


def main(argv=None):
    from .agent_service import tool_catalog

    parser = argparse.ArgumentParser(description="Connect an MCP client to a live FormaMill project")
    parser.add_argument("--pairing", type=Path, required=True, help="Private pairing descriptor from FormaMill")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    parser.add_argument("--port", type=int, default=8771, help="Loopback HTTP port")
    args = parser.parse_args(argv)
    bridge = BridgeClient(args.pairing)
    server = make_server(tool_catalog(), bridge.invoke)
    if args.transport == "stdio":
        anyio.run(run_stdio, server)
    else:
        import uvicorn

        if not 1 <= args.port <= 65535:
            parser.error("--port must be between 1 and 65535")
        try:
            app = loopback_http_app(server, port=args.port, token=os.environ.get("FORMAMILL_MCP_HTTP_TOKEN", ""))
        except ValueError as exc:
            parser.error(str(exc))
        uvicorn.run(
            app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False,
            ws="none", timeout_graceful_shutdown=5,
        )


if __name__ == "__main__":
    main()
