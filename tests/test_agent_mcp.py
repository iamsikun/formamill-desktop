import json
from http.client import HTTPConnection
import os
from pathlib import Path
import secrets
from threading import Thread
import socket
import sys
from urllib.parse import urlsplit

import pytest

from formamill.agent_bridge import Bridge, BridgeClient, CALL_PATH, Pairing


ECHO = {
    "name": "echo", "description": "Return text and the authenticated business session.",
    "inputSchema": {
        "type": "object", "properties": {"text": {"type": "string"}},
        "required": ["text"], "additionalProperties": False,
    },
    "outputSchema": {
        "type": "object", "properties": {"ok": {"type": "boolean"}, "data": {"type": "object"}},
        "required": ["ok"],
    },
    "read_only": True,
}


@pytest.fixture
def bridge():
    def invoke(name, args, session):
        return {"ok": True, "data": {"name": name, "text": args.get("text"), "session": session}}

    instance = Bridge(invoke).start()
    try:
        yield instance
    finally:
        instance.close()


def test_pairing_revocation_replacement_and_client_reconnect(bridge, tmp_path):
    descriptor = tmp_path / "木工 项目.json"
    initial = bridge.issue("first")
    initial.save(descriptor)
    assert initial.token not in repr(initial)
    assert Pairing.load(descriptor) == initial
    client = BridgeClient(descriptor)
    assert client.invoke("echo", {"text": "木工"})["data"] == {
        "name": "echo", "text": "木工", "session": "first",
    }
    other = bridge.issue("second")
    assert BridgeClient(other).invoke("echo", {})["data"]["session"] == "second"
    bridge.issue("first").save(descriptor)
    assert BridgeClient(initial).invoke("echo", {})["error"]["code"] == "NOT_PAIRED"
    assert client.invoke("echo", {})["data"]["session"] == "first"
    bridge.revoke("first")
    assert client.invoke("echo", {})["error"]["code"] == "NOT_PAIRED"
    assert BridgeClient(other).invoke("echo", {})["ok"]
    bridge.close()
    assert client.invoke("echo", {})["error"]["code"] == "NOT_CONNECTED"


def test_bridge_rejects_browser_origins_rebound_host_and_claimed_session(bridge):
    pairing = bridge.issue("assigned-by-host")
    headers = {"Authorization": f"Bearer {pairing.token}", "Content-Type": "application/json"}

    def send(extra, body=None):
        connection = HTTPConnection("127.0.0.1", urlsplit(bridge.endpoint).port, timeout=5)
        payload = body or {"name": "echo", "arguments": {}}
        try:
            connection.request("POST", CALL_PATH, json.dumps(payload), {**headers, **extra})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    for extra in ({"Origin": "https://example.test"}, {"Host": "example.test"}):
        assert send(extra)[0] == 403
    assert send({"Authorization": "Bearer wrong"})[0] == 401
    assert send({}, {"name": "echo", "arguments": {}, "session": "claimed"})[0] == 400
    assert send({}, {"name": "echo", "arguments": {"session": "claimed"}})[1]["data"]["session"] == "assigned-by-host"


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode/owner validation")
def test_client_will_not_read_world_readable_pairing(bridge, tmp_path):
    descriptor = tmp_path / "pairing.json"
    bridge.issue("first").save(descriptor)
    assert descriptor.stat().st_mode & 0o777 == 0o600
    descriptor.chmod(0o644)
    assert BridgeClient(descriptor).invoke("echo", {})["error"]["code"] == "NOT_CONNECTED"
    with pytest.raises(ValueError):
        Pairing("https://example.test/v1/invoke", "x" * 43)


def test_stdio_sdk_subprocess_reaches_paired_session(bridge, tmp_path):
    anyio = pytest.importorskip("anyio")
    pytest.importorskip("mcp")
    from mcp.client import Client
    from mcp.client.stdio import StdioServerParameters

    descriptor = tmp_path / "木工 MCP.json"
    bridge.issue("stdio-client").save(descriptor)
    server_script = """
import json, sys
import anyio
from formamill.agent_bridge import BridgeClient
from formamill.agent_mcp import make_server, run_stdio
anyio.run(run_stdio, make_server([json.loads(sys.argv[1])], BridgeClient(sys.argv[2]).invoke))
"""
    parameters = StdioServerParameters(
        command=sys.executable, args=["-c", server_script, json.dumps(ECHO), str(descriptor)],
        cwd=Path(__file__).resolve().parents[1],
    )

    async def exercise():
        async with Client(parameters, mode="legacy", read_timeout_seconds=10) as client:
            tools = (await client.list_tools()).tools
            assert [tool.name for tool in tools] == ["echo"]
            assert tools[0].input_schema == ECHO["inputSchema"]
            assert tools[0].annotations.read_only_hint is True
            result = await client.call_tool("echo", {"text": "柜子"})
            assert not result.is_error
            assert result.structured_content["data"] == {"name": "echo", "session": "stdio-client", "text": "柜子"}
            assert json.loads(result.content[0].text) == result.structured_content
            assert (await client.call_tool("not_listed", {})).is_error

    anyio.run(exercise)


def test_streamable_http_sdk_auth_origin_and_tool_result(bridge):
    anyio = pytest.importorskip("anyio")
    pytest.importorskip("mcp")
    import httpx2
    import uvicorn
    from mcp.client import Client
    from mcp.client.streamable_http import streamable_http_client
    from formamill.agent_mcp import loopback_http_app, make_server

    token = secrets.token_urlsafe(32)
    pairing = bridge.issue("http-client")
    server = make_server([ECHO], BridgeClient(pairing).invoke)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        url = f"http://127.0.0.1:{port}/mcp"
        app = loopback_http_app(server, port=port, token=token)
        http_server = uvicorn.Server(uvicorn.Config(app, log_level="critical", ws="none"))
        thread = Thread(target=http_server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()

        async def exercise():
            with anyio.fail_after(5):
                while not http_server.started:
                    await anyio.sleep(0.01)
            async with httpx2.AsyncClient(trust_env=False) as unauthorized:
                assert (await unauthorized.post(url)).status_code == 401
                assert (await unauthorized.post(url, headers={"Origin": "https://example.test"})).status_code == 403
            async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, trust_env=False) as http:
                transport = streamable_http_client(url, http_client=http)
                async with Client(transport, mode="legacy", read_timeout_seconds=5) as client:
                    assert [tool.name for tool in (await client.list_tools()).tools] == ["echo"]
                    result = await client.call_tool("echo", {"text": "scope"})
                    assert result.structured_content["data"]["session"] == "http-client"
                    bridge.revoke("http-client")
                    result = await client.call_tool("echo", {"text": "scope"})
                    assert result.is_error and result.structured_content["error"]["code"] == "NOT_PAIRED"

        try:
            anyio.run(exercise)
        finally:
            http_server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()


def test_mcp_resource_uses_authenticated_dispatcher_and_never_opens_paths():
    anyio = pytest.importorskip("anyio")
    pytest.importorskip("mcp")
    from mcp.client import Client
    from mcp.shared.exceptions import MCPError
    from formamill.agent_mcp import make_server

    requests = []

    async def invoke(name, args):
        requests.append((name, args))
        if args["artifact"] != "owned-artifact":
            return {"ok": False, "error": {"code": "NOT_FOUND", "message": "Unavailable", "retryable": False}}
        return {"ok": True, "data": {
            "artifact": args["artifact"], "offset": args["offset"], "mime_type": "text/plain",
            "base64": "aGVsbG8=", "revision": "rev", "stale": False, "next_offset": None,
        }}

    async def exercise():
        spec = {**ECHO, "name": "read_artifact"}
        async with Client(make_server([spec], invoke)) as client:
            templates = await client.list_resource_templates()
            assert [template.uri_template for template in templates.resource_templates] == [
                "formamill://artifact/{artifact}", "formamill://artifact/{artifact}/{offset}",
            ]
            whole = await client.read_resource("formamill://artifact/owned-artifact")
            assert whole.contents[0].blob == "aGVsbG8=" and requests.pop() == (
                "read_artifact", {"artifact": "owned-artifact", "offset": 0})
            read = await client.read_resource("formamill://artifact/owned-artifact/0")
            assert read.contents[0].blob == "aGVsbG8="
            assert read.contents[0].mime_type == "text/plain"
            with pytest.raises(MCPError, match="artifact resource is unavailable"):
                await client.read_resource("formamill://artifact/someone-elses-artifact/0")
            with pytest.raises(MCPError, match="artifact resource is unavailable"):
                await client.read_resource("file:///etc/passwd")
            assert requests == [
                ("read_artifact", {"artifact": "owned-artifact", "offset": 0}),
                ("read_artifact", {"artifact": "someone-elses-artifact", "offset": 0}),
            ]

    anyio.run(exercise)


def test_connector_bundle_preserves_argument_boundaries_and_never_embeds_credentials(tmp_path):
    import tomllib
    from zipfile import ZipFile
    from formamill.agent_connectors import launcher_spec, stdio_entry, write_client_bundle

    spec = launcher_spec(tmp_path / "安装目录/worker.exe", tmp_path / "配对 数据.json", tmp_path / "脚本.py")
    entry = stdio_entry(spec)
    destination = write_client_bundle(tmp_path / "安装文件", spec)
    with (destination / "codex-mcp.toml").open("rb") as config:
        assert tomllib.load(config)["mcp_servers"]["formamill"] == entry
    assert json.loads((destination / "claude-launch.json").read_text(encoding="utf-8")) == spec
    assert json.loads((destination / "gemini/formamill/gemini-extension.json").read_text(encoding="utf-8"))["mcpServers"]["formamill"] == entry
    with ZipFile(destination / "formamill.mcpb") as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["server"]["entry_point"] in archive.namelist()
        assert manifest["user_config"]["launch_file"]["type"] == "file"
    with pytest.raises(FileExistsError):
        write_client_bundle(destination, spec)


def test_preview_card_is_optional_and_declares_a_packaged_ui_resource():
    anyio = pytest.importorskip("anyio")
    pytest.importorskip("mcp")
    from mcp.client import Client, advertise
    from mcp.server.apps import APP_MIME_TYPE, EXTENSION_ID
    from formamill.agent_mcp import PREVIEW_CARD_URI, make_server

    async def exercise():
        spec = {**ECHO, "name": "preview"}
        async def invoke(_name, _args):
            return {"ok": True, "data": {"proposal": "proposal-id"}}
        async with Client(make_server([spec], invoke), extensions=[advertise(EXTENSION_ID, {"mimeTypes": [APP_MIME_TYPE]})]) as client:
            tool = (await client.list_tools()).tools[0]
            assert tool.meta["ui"]["resourceUri"] == PREVIEW_CARD_URI
            resource = (await client.read_resource(PREVIEW_CARD_URI)).contents[0]
            assert resource.mime_type == APP_MIME_TYPE
            assert "ui/notifications/tool-result" in resource.text
            result = await client.call_tool("preview", {"text": "test"})
            assert json.loads(result.content[0].text)["data"]["proposal"] == "proposal-id"

    anyio.run(exercise)


def test_a_picture_is_sent_once_and_file_bytes_stay_out_of_the_text():
    from base64 import b64encode
    from formamill.agent_mcp import _tool_result

    photo = b64encode(b"\xff\xd8\xff" + b"p" * 300_000).decode()
    reply = _tool_result({"ok": True, "data": {"artifact": "a", "next_offset": None, "base64": photo,
                                               "image": {"mime_type": "image/jpeg", "data": photo}}}, "read_artifact")
    assert reply.content[1].data == photo and len(reply.content[0].text) < 400
    assert "base64" not in reply.structured_content["data"]
    archive = b64encode(b"PK" + b"z" * 300_000).decode()
    reply = _tool_result({"ok": True, "data": {"artifact": "a", "next_offset": None, "base64": archive}}, "read_artifact")
    assert len(reply.content[0].text) < 200 and reply.structured_content["data"]["base64"] == archive
