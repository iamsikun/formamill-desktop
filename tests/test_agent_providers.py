"""Wire contracts for model services. Cloud fixtures use synthetic API keys and responses."""

import base64
import io
import json
from contextlib import contextmanager
from email.message import Message as Headers
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time

import pytest

from formamill import agent_providers as models

SCHEMA = {
    "type": "object", "properties": {"answer": {"type": "string"}},
    "required": ["answer"], "additionalProperties": False,
}
TOOL = models.Tool("inspect", "Read the specified cabinet", SCHEMA)
USER = models.Message("user", "Check this cabinet.")


class Wire(io.BytesIO):
    def __init__(self, data, *, stream=False):
        self.headers = Headers()
        self.headers["Content-Type"] = "text/event-stream" if stream else "application/json"
        super().__init__(data)


def json_wire(data):
    return Wire(json.dumps(data).encode())


def test_backdrop_sends_one_text_request_without_uploads(monkeypatch):
    from PIL import Image
    from formamill.render import ASPECTS
    requests = []
    token = threading.Event()
    def wire(url, headers, payload, deadline, cancel, consume):
        assert url == "https://api.openai.com/v1/images/generations"
        assert cancel is token and deadline > time.monotonic()
        assert headers["Authorization"] == "Bearer EXAMPLE_KEY"
        assert payload == {"prompt": "空房间", "model": models.ROOM_MODEL, "size": models.ROOM_SIZES[aspect],
                           "n": 1, "quality": "medium", "output_format": "png"}
        requests.append(payload["size"])
        return consume(json_wire({"data": [{"b64_json": base64.b64encode(png).decode("ascii")}]}))

    monkeypatch.setattr(models, "_request", wire)
    for aspect, (w, h) in ASPECTS.items():
        width, height = map(int, models.ROOM_SIZES[aspect].split("x"))
        assert width * h == w * height and width % 16 == height % 16 == 0
        output = io.BytesIO()
        Image.new("RGB", (width, height), "white").save(output, format="PNG")
        png = output.getvalue()
        assert models.generate_room(" 空房间 ", aspect, api_key="EXAMPLE_KEY", cancel=token) == png
    assert len(requests) == len(ASPECTS)


def test_backdrop_cancelled_before_connect(monkeypatch):
    monkeypatch.setattr(models.client, "HTTPSConnection", lambda *a, **k: pytest.fail("Unexpected connection"))
    token = threading.Event()
    token.set()
    with pytest.raises(models.ProviderError) as error:
        models.generate_room("空房间", "1:1", api_key="EXAMPLE_KEY", cancel=token)
    assert error.value.code == "cancelled"


def test_backdrop_rejects_malformed_data_and_missing_credentials(monkeypatch):
    bodies = []
    def wire(url, headers, payload, deadline, cancel, consume):
        return consume(json_wire(bodies.pop()))

    monkeypatch.setattr(models, "_request", wire)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(models, "credential", lambda *a: None)
    for text, aspect in (("", "1:1"), ("x" * 2401, "1:1"), ("x", "wrong")):
        with pytest.raises(models.ProviderError) as error:
            models.generate_room(text, aspect)
        assert error.value.code == "configuration"
    with pytest.raises(models.ProviderError) as error:
        models.generate_room("empty studio", "1:1")
    assert error.value.code == "credential"
    for data in ([], [{"url": "https://example.org/image.png"}], [{"b64_json": "%%%"}],
                 [{"b64_json": "YWJj"}], [{}, {}], None):
        bodies.append({"data": data})
        with pytest.raises(models.ProviderError) as error:
            models.generate_room("empty studio", "1:1", api_key="EXAMPLE_KEY")
        assert error.value.code == "invalid_response" and "EXAMPLE_KEY" not in str(error.value)
        assert not bodies


def sse_wire(events):
    return Wire("".join("data: " + json.dumps(event) + "\r\n\r\n" for event in events).encode(), stream=True)


def chat(finish="stop", **message):
    return {"choices": [{"finish_reason": finish, "message": message}],
            "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7}}


@pytest.mark.parametrize("kind,answer,output", [
    ("compatible", chat(content='{"answer":"ok"}'), ("response_format", "json_schema", "schema")),
    ("ollama", chat(content='{"answer":"ok"}'), ("response_format", "json_schema", "schema")),
    ("lmstudio", chat(content='{"answer":"ok"}'), ("response_format", "json_schema", "schema")),
    ("llamacpp", chat(content='{"answer":"ok"}'), ("response_format", "json_schema", "schema")),
    ("openai", {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": '{"answer":"ok"}'},
    ]}], "usage": {"input_tokens": 4, "output_tokens": 3, "total_tokens": 7}}, ("text", "format", "schema")),
    ("anthropic", {"stop_reason": "end_turn", "content": [
        {"type": "text", "text": '{"answer":"ok"}'},
    ], "usage": {"input_tokens": 4, "output_tokens": 3}}, ("output_config", "format", "schema")),
    ("google", {"status": "completed", "steps": [{"type": "model_output", "content": [
        {"type": "text", "text": '{"answer":"ok"}'},
    ]}], "usage": {"total_input_tokens": 4, "total_output_tokens": 2,
                   "total_thought_tokens": 1, "total_tokens": 7}}, ("response_format", "schema")),
    ("deepseek", chat(content='{"answer":"ok"}'), ("response_format", "type")),
    ("kimi", chat(content='{"answer":"ok"}'), ("response_format", "json_schema", "schema")),
])
def test_native_structured_contracts(monkeypatch, kind, answer, output):
    config = models.ProviderConfig(kind=kind, model="sample")

    def request(url, headers, payload, deadline, cancel, consume):
        assert url == config.endpoint
        assert payload["model"] == "sample"
        if config.cloud:
            assert url.startswith("https://")
        if kind == "google":
            assert headers["x-goog-api-key"] == "test"
            assert "Authorization" not in headers
            assert payload["input"][0]["type"] == "user_input"
            assert payload["store"] is False
        elif config.cloud:
            assert headers["Authorization"] == "Bearer test"
        if kind == "anthropic":
            assert headers["anthropic-version"] == "2026-10-21"
            assert "temperature" not in payload
        if kind == "openai":
            assert payload["store"] is False
            assert payload["include"] == ["reasoning.encrypted_content"]
        value = payload
        for field in output:
            value = value[field]
        if kind == "deepseek":
            assert value == "json_object"
            assert '"answer"' in payload["messages"][0]["content"]
        else:
            assert value == SCHEMA
        return consume(json_wire(answer))

    monkeypatch.setattr(models, "_request", request)
    response, evidence = models.Provider(config, api_key="test").structured([USER], schema=SCHEMA)
    assert response == {"answer": "ok"}
    assert evidence["usage"] == {"input_tokens": 4, "output_tokens": 3, "total_tokens": 7}
    assert "test" not in json.dumps(evidence)


@pytest.mark.parametrize("kind,first,second,history_key", [
    ("openai", {"status": "completed", "output": [
        {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "secret"},
        {"type": "function_call", "call_id": "one", "name": "inspect", "arguments": '{"answer":"box"}'},
    ]}, {"status": "completed", "output": [
        {"type": "message", "content": [{"type": "output_text", "text": "Read."}]},
    ]}, "input"),
    ("anthropic", {"stop_reason": "tool_use", "content": [
        {"type": "thinking", "thinking": "private", "signature": "secret"},
        {"type": "tool_use", "id": "one", "name": "inspect", "input": {"answer": "box"}},
    ]}, {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Read."}]}, "messages"),
    ("google", {"status": "requires_action", "steps": [
        {"type": "thought", "signature": "secret"},
        {"type": "function_call", "id": "one", "name": "inspect", "arguments": {"answer": "box"}},
    ]}, {"status": "completed", "steps": [
        {"type": "model_output", "content": [{"type": "text", "text": "Read."}]},
    ]}, "input"),
    ("deepseek", chat("tool_calls", content=None, reasoning_content="secret", tool_calls=[
        {"id": "one", "function": {"name": "inspect", "arguments": '{"answer":"box"}'}},
    ]), chat(content="Read."), "messages"),
    ("kimi", chat("tool_calls", content=None, reasoning_content="secret", tool_calls=[
        {"id": "one", "function": {"name": "inspect", "arguments": '{"answer":"box"}'}},
    ]), chat(content="Read."), "messages"),
])
def test_native_tool_result_preserves_continuity(monkeypatch, kind, first, second, history_key):
    bodies = []
    replies = iter([first, second])

    def request(url, headers, payload, deadline, cancel, consume):
        bodies.append(payload)
        return consume(json_wire(next(replies)))

    monkeypatch.setattr(models, "_request", request)
    provider = models.Provider(models.ProviderConfig(kind=kind, model="sample"), api_key="test")
    response = provider.complete([USER], tools=[TOOL])
    assert response.calls == (models.ToolCall("one", "inspect", {"answer": "box"}),)
    assert "secret" not in repr(response)
    followup = models.Message("tool", '{"width_um":600000}', call_id="one", name="inspect")
    assert provider.complete([USER, response.assistant, followup], tools=[TOOL]).text == "Read."
    history = bodies[-1][history_key]
    assert "secret" in json.dumps(history)
    if kind == "openai":
        assert history[-1] == {"type": "function_call_output", "call_id": "one", "output": followup.text}
    elif kind == "anthropic":
        assert history[-1]["content"] == [{"type": "tool_result", "tool_use_id": "one", "content": followup.text}]
    elif kind == "google":
        assert history[-1]["call_id"] == "one"
        assert history[-1]["result"] == [{"type": "text", "text": followup.text}]
    else:
        assert history[-1] == {"role": "tool", "tool_call_id": "one", "content": followup.text}


@pytest.mark.parametrize("kind,events", [
    ("ollama", [{"choices": [{"delta": {"content": "o"}, "finish_reason": None}]},
                {"choices": [{"delta": {"content": "k"}, "finish_reason": "stop"}]}]),
    ("openai", [{"type": "response.output_text.delta", "delta": "o"},
                {"type": "response.output_text.delta", "delta": "k"},
                {"type": "response.completed", "response": {"status": "completed", "output": [
                    {"type": "message", "content": [{"type": "output_text", "text": "ok"}]},
                ]}}]),
    ("anthropic", [{"type": "message_start", "message": {"content": []}},
                   {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
                   {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "o"}},
                   {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "k"}},
                   {"type": "content_block_stop", "index": 0},
                   {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
                   {"type": "message_stop"}]),
    ("google", [{"event_type": "interaction.created", "interaction": {"status": "in_progress"}},
                {"event_type": "step.start", "index": 0, "step": {"type": "model_output"}},
                {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": "o"}},
                {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": "k"}},
                {"event_type": "step.stop", "index": 0},
                {"event_type": "interaction.completed", "interaction": {"status": "completed"}}]),
])
def test_stream_text_and_missing_terminal(monkeypatch, kind, events):
    def request(url, headers, payload, deadline, cancel, consume):
        assert headers["Accept"] == "text/event-stream"
        assert payload["stream"]
        return consume(sse_wire(events))

    monkeypatch.setattr(models, "_request", request)
    provider = models.Provider(models.ProviderConfig(kind=kind, model="sample"), api_key="test")
    chunks = []
    assert provider.complete([USER], stream=True, on_text=chunks.append).text == "ok"
    assert chunks == ["o", "k"]
    events = events[:-1]
    with pytest.raises(models.ProviderError) as exc:
        provider.complete([USER], stream=True)
    assert exc.value.code == "truncated"


@pytest.mark.parametrize("kind,events", [
    ("ollama", [
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "id": "one", "function": {"name": "inspect", "arguments": '{"ans'}},
        ]}, "finish_reason": None}]},
        {"choices": [{"delta": {"tool_calls": [
            {"index": 0, "function": {"arguments": 'wer":"box"}'}},
        ]}, "finish_reason": "tool_calls"}]},
    ]),
    ("anthropic", [
        {"type": "message_start", "message": {"content": []}},
        {"type": "content_block_start", "index": 0, "content_block": {
            "type": "tool_use", "id": "one", "name": "inspect", "input": {},
        }},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"ans'}},
        {"type": "content_block_delta", "index": 0, "delta": {
            "type": "input_json_delta", "partial_json": 'wer":"box"}',
        }},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
        {"type": "message_stop"},
    ]),
    ("google", [
        {"event_type": "interaction.created", "interaction": {"status": "in_progress"}},
        {"event_type": "step.start", "index": 0, "step": {
            "type": "function_call", "id": "one", "name": "inspect", "arguments": {},
        }},
        {"event_type": "step.delta", "index": 0, "delta": {"type": "arguments_delta", "arguments": '{"ans'}},
        {"event_type": "step.delta", "index": 0, "delta": {"type": "arguments_delta", "arguments": 'wer":"box"}'}},
        {"event_type": "step.stop", "index": 0},
        {"event_type": "interaction.completed", "interaction": {"status": "requires_action"}},
    ]),
])
def test_stream_accumulates_complete_tool_before_returning(monkeypatch, kind, events):
    monkeypatch.setattr(models, "_request", lambda *args: args[-1](sse_wire(events)))
    provider = models.Provider(models.ProviderConfig(kind=kind, model="sample"), api_key="test")
    chunks = []
    response = provider.complete([USER], tools=[TOOL], stream=True, on_text=chunks.append)
    assert response.calls == (models.ToolCall("one", "inspect", {"answer": "box"}),)
    assert chunks == []


def test_openai_non_strict_shape_uses_json_object(monkeypatch):
    schema = {**SCHEMA, "required": []}
    answer = {"status": "completed", "output": [
        {"type": "message", "content": [{"type": "output_text", "text": '{"answer":"ok"}'}]},
    ]}

    def request(url, headers, payload, deadline, cancel, consume):
        assert payload["text"] == {"format": {"type": "json_object"}}
        assert "Return a JSON object matching:" in payload["input"][0]["content"][0]["text"]
        return consume(json_wire(answer))

    monkeypatch.setattr(models, "_request", request)
    provider = models.Provider(models.ProviderConfig(kind="openai", model="sample"), api_key="test")
    parsed, evidence = provider.structured([USER], schema=schema)
    assert parsed == {"answer": "ok"}
    assert evidence["constraint"] == "json_object"


@pytest.mark.parametrize("finish,message,expected", [
    ("length", {"content": '{"answer":"ok"}'}, "truncated"),
    ("content_filter", {"content": ""}, "refused"),
    ("stop", {"content": "wrong JSON"}, "invalid_json"),
    ("stop", {"content": '{"answer":1,"answer":2}'}, "invalid_json"),
    ("stop", {"content": '{"answer":NaN}'}, "invalid_json"),
    ("stop", {"content": '{"answer":1e999}'}, "invalid_json"),
    ("tool_calls", {"tool_calls": [
        {"id": "one", "function": {"name": "unavailable", "arguments": "{}"}},
    ]}, "unknown_tool"),
])
def test_invalid_completion_never_returns_arguments(monkeypatch, finish, message, expected):
    monkeypatch.setattr(models, "_request", lambda *args: args[-1](json_wire(chat(finish, **message))))
    config = models.ProviderConfig(mode="text")
    with pytest.raises(models.ProviderError) as exc:
        models.Provider(config, api_key="test").structured([USER], schema=SCHEMA)
    assert exc.value.code == expected


@contextmanager
def local_server(run):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            run(self)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(1)


def test_http_error_and_redirect_redact_request():
    count = 0

    def reply(req):
        nonlocal count
        count += 1
        req.rfile.read(int(req.headers["Content-Length"]))
        if count == 1:
            req.send_response(429)
        else:
            req.send_response(302)
            req.send_header("Location", "/should-not-be-called")
        req.end_headers()
        req.wfile.write(b"vendor-secret-message")

    with local_server(reply) as url:
        provider = models.Provider(models.ProviderConfig(endpoint=url), api_key="my-secret")
        for code, retry in (("rate_limit", True), ("http_error", False)):
            with pytest.raises(models.ProviderError) as exc:
                provider.complete([USER])
            assert exc.value.code == code
            assert exc.value.retryable == retry
            assert "secret" not in str(exc.value)
    assert count == 2


@pytest.mark.parametrize("cancelled", [True, False])
def test_blocking_response_interrupts(cancelled):
    release = threading.Event()
    cancel = threading.Event()

    def reply(req):
        req.rfile.read(int(req.headers["Content-Length"]))
        req.send_response(200)
        req.send_header("Content-Type", "application/json")
        req.end_headers()
        if cancelled:
            cancel.set()
        release.wait(2)

    try:
        with local_server(reply) as url:
            provider = models.Provider(models.ProviderConfig(endpoint=url), api_key="test")
            started = time.monotonic()
            with pytest.raises(models.ProviderError) as exc:
                provider.complete([USER], timeout=2 if cancelled else 0.1, cancel=cancel)
            assert time.monotonic() - started < 1
            assert exc.value.code == ("cancelled" if cancelled else "timeout")
    finally:
        release.set()


def test_config_private_lan_and_legacy_precedence(tmp_path, monkeypatch):
    path = tmp_path / "Model Settings" / "模型.json"
    config = models.ProviderConfig("google", model="default")
    models.save_config(config, path)
    assert models.load_config(path) == config
    assert "api_key" not in path.read_text()
    monkeypatch.setenv("FORMAMILL_LLM_ENDPOINT", "http://127.0.0.1:8080/v1")
    monkeypatch.setenv("FORMAMILL_LLM_MODEL", "legacy")
    overridden = models.load_config(path)
    assert overridden.model == "legacy"
    assert overridden.endpoint == "http://127.0.0.1:8080/v1/chat/completions"
    assert not overridden.cloud
    with pytest.raises(models.ProviderError):
        models.ProviderConfig(endpoint="http://192.168.1.10")
    with pytest.raises(models.ProviderError):
        models.ProviderConfig(endpoint="https://example.com", allow_lan=True)
    with pytest.raises(models.ProviderError):
        models.ProviderConfig("openai", "https://example.com/v1/responses")
    lan = models.ProviderConfig(endpoint="http://192.168.1.10", allow_lan=True)
    with pytest.raises(models.ProviderError):
        models.Provider(lan, api_key="do-not-send")
