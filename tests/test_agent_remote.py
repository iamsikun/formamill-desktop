import asyncio
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json

import pytest

from formamill.agent_remote import (
    READ, WRITE, DeviceWorker, Pairing, RelayQueue, RelaySettings, Route,
    _authorized_scopes, create_app,
)


ORIGIN = "https://formamill.example"
ISSUER = "https://identity.example"
TOKEN_A = "a" * 43
TOKEN_B = "b" * 43
TOOLS = [
    {"name": name, "description": name, "inputSchema": {"type": "object"},
     "outputSchema": {"type": "object"}}
    for name in ("documents", "summary", "preview", "commit", "operation_status")
]
ROUTE_A = Route("a" * 24, "live-1", "same-project", frozenset(tool["name"] for tool in TOOLS))
ROUTE_B = Route("b" * 24, "live-2", "same-project", ROUTE_A.tools)
PAIR_A = Pairing(ROUTE_A, "owner-one", "test-client", sha256(TOKEN_A.encode()).hexdigest())
PAIR_B = Pairing(ROUTE_B, "owner-two", "test-client", sha256(TOKEN_B.encode()).hexdigest())


def _claims(pair, *, scope=READ):
    return {"active": True, "iss": ISSUER, "sub": pair.subject, "client_id": pair.client_id,
            "aud": [ORIGIN + pair.route.mcp_path], "scope": scope, "exp": 4_000_000_000}


@pytest.mark.parametrize("key,value", [
    ("active", False), ("iss", "https://other.example"), ("aud", ORIGIN + ROUTE_B.mcp_path),
    ("sub", "owner-two"), ("client_id", "foreign-client"), ("exp", 1), ("exp", True),
    ("nbf", 4_000_000_000), ("scope", "mcp"), ("scope", [READ]),
])
def test_oauth_claims_bind_identity_and_resource(key, value):
    assert not _authorized_scopes(
        {**_claims(PAIR_A), key: value}, issuer=ISSUER, audience=ORIGIN + ROUTE_A.mcp_path,
        pairing=PAIR_A, now=2,
    )


def test_claimed_request_times_out_without_delivery_to_second_worker():
    async def exercise():
        queue = RelayQueue(timeout=0.08, poll_time=0.04, capacity=1)
        absent = await queue.submit("preview", {})
        assert absent["error"]["code"] == "REMOTE_DEVICE_OFFLINE"
        dispatched = asyncio.create_task(queue.submit("commit", {"proposal": "p1"}))
        checked_out = await queue.checkout()
        assert checked_out["tool"] == "commit"
        assert await queue.checkout() is None
        assert (await dispatched)["error"]["code"] == "REMOTE_OUTCOME_UNKNOWN"
        assert queue.finish(checked_out["id"], {"ok": True}) is False

    asyncio.run(exercise())


def _client():
    pytest.importorskip("mcp")
    from starlette.testclient import TestClient

    async def introspect(token):
        return {
            "alice": _claims(PAIR_A, scope=f"{READ} {WRITE}"),
            "alice-read": _claims(PAIR_A),
            "bob": _claims(PAIR_B, scope=f"{READ} {WRITE}"),
        }.get(token, {"active": False})

    settings = RelaySettings(ORIGIN, ISSUER, ISSUER + "/introspect", "introspection", (PAIR_A, PAIR_B))
    app = create_app(settings, TOOLS, verify_token=introspect, queues={
        pair.route.id: RelayQueue(timeout=1, poll_time=0.3) for pair in (PAIR_A, PAIR_B)
    })
    return TestClient(app, base_url=ORIGIN)


def _rpc(client, route, method, params=None, token="alice", **headers):
    return client.post(route.mcp_path, headers={
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-11-25",
        "Authorization": f"Bearer {token}", **headers,
    }, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def _call(client, route, tool, args, token="alice"):
    response = _rpc(client, route, "tools/call", {"name": tool, "arguments": args}, token)
    assert response.status_code == 200, response.text
    return response.json()["result"]["structuredContent"]


def _device_headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_oauth_discovery_and_per_request_tool_scopes():
    with _client() as client:
        denied = _rpc(client, ROUTE_A, "tools/list", token="unknown")
        assert denied.status_code == 401
        assert ORIGIN + ROUTE_A.metadata_path in denied.headers["WWW-Authenticate"]
        assert client.get(ROUTE_A.metadata_path).json()["resource"] == ORIGIN + ROUTE_A.mcp_path
        assert _rpc(client, ROUTE_B, "tools/list").status_code == 401
        assert _rpc(client, ROUTE_A, "tools/list", Origin="https://foreign.example").status_code == 403
        write = _rpc(client, ROUTE_A, "tools/list").json()["result"]["tools"]
        read = _rpc(client, ROUTE_A, "tools/list", token="alice-read").json()["result"]["tools"]
        assert "preview" in {spec["name"] for spec in write}
        assert "preview" not in {spec["name"] for spec in read}
        assert _call(client, ROUTE_A, "preview", {"document": ROUTE_A.document},
                     "alice-read")["error"]["code"] == "UNKNOWN_TOOL"


def test_relay_delivers_only_to_bound_device_and_filters_document_list():
    with _client() as client:
        assert client.post(ROUTE_B.device_path + "/poll", headers=_device_headers(TOKEN_A)).status_code == 401
        assert _call(client, ROUTE_A, "summary", {"document": ROUTE_B.document})["error"]["code"] == "REMOTE_DOCUMENT_SCOPE"
        with ThreadPoolExecutor(max_workers=1) as thread:
            response = thread.submit(_call, client, ROUTE_A, "documents", {})
            checked_out = client.post(ROUTE_A.device_path + "/poll", headers=_device_headers(TOKEN_A)).json()
            result = {"ok": True, "data": {"documents": [
                {"document": ROUTE_A.document, "project": ROUTE_A.project, "path": "/private/alpha"},
                {"document": ROUTE_B.document, "project": ROUTE_B.project, "path": "/private/beta"},
            ]}}
            result_path = "/result/" + checked_out["id"]
            assert client.post(ROUTE_B.device_path + result_path, json=result,
                               headers=_device_headers(TOKEN_B)).status_code == 404
            completed = client.post(ROUTE_A.device_path + result_path, json=result, headers=_device_headers(TOKEN_A))
            assert completed.status_code == 204
            assert response.result()["data"]["documents"] == [{"document": ROUTE_A.document, "project": ROUTE_A.project}]


def test_device_checks_project_binding_and_rejects_local_path():
    httpx = pytest.importorskip("httpx2")

    class Bridge:
        def invoke(self, *args):
            pytest.fail("Unpaired request reached the document bridge")

    queued = [
        {"document": ROUTE_B.document, "project": ROUTE_B.project},
        {"document": ROUTE_A.document, "project": ROUTE_A.project, "path": "/private/workpiece"},
    ]
    captured = []

    def handle(request):
        if request.url.path.endswith("/poll"):
            return httpx.Response(200, json={"id": "q" * 24, "tool": "summary", "args": queued.pop(0)})
        captured.append(json.loads(request.content))
        return httpx.Response(204)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        worker = DeviceWorker(ROUTE_A, ORIGIN, TOKEN_A, Bridge(), client)
        assert worker.poll_once()
        assert worker.poll_once()
    assert [row["error"]["code"] for row in captured] == ["REMOTE_DOCUMENT_SCOPE"] * 2


def test_paired_worker_delivers_sdk_call_to_authenticated_loopback_and_handles_revocation():
    from formamill.agent_bridge import Bridge, BridgeClient

    record = {"document": ROUTE_A.document, "project": ROUTE_A.project}
    pairing_scope = {"document": ROUTE_A.document, "write": True}
    proposals = []

    def invoke(name, args, session):
        assert session == "desktop-issued-session"
        if name == "capabilities":
            data = {"scope": pairing_scope}
        elif name == "documents":
            data = {"documents": [record]}
        elif name == "preview":
            proposals.append(args)
            data = {"proposal": "trusted-proposal", "binding": record}
        else:
            pytest.fail(f"Unexpected dispatch {name}")
        return {"ok": True, "data": data}

    bridge = Bridge(invoke).start()
    try:
        pairing = bridge.issue("desktop-issued-session")
        with _client() as client, ThreadPoolExecutor(max_workers=1) as thread:
            worker = DeviceWorker(ROUTE_A, ORIGIN, TOKEN_A, BridgeClient(pairing), client)
            assert worker.check()["data"]["documents"] == [record]

            def call():
                args = {**record, "revision": "r1", "sequence": 2}
                future = thread.submit(_call, client, ROUTE_A, "preview", args)
                assert worker.poll_once()
                return future.result()

            assert call()["data"]["proposal"] == "trusted-proposal"
            pairing_scope["document"] = ROUTE_B.document
            assert call()["error"]["code"] == "REMOTE_DESKTOP_SCOPE"
            bridge.revoke("desktop-issued-session")
            assert call()["error"]["code"] == "NOT_PAIRED"
            assert len(proposals) == 1
    finally:
        bridge.close()
