"""Model configuration and normalized completions for the design assistant."""

from __future__ import annotations

import base64
from dataclasses import asdict, dataclass, field, replace
from http import client
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import socket
import ssl
import sys
from tempfile import NamedTemporaryFile
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from .agent_credentials import CredentialError, credential
from .domain import DesignError


class ProviderError(DesignError):
    def __init__(self, code, message, *, retryable=False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


PROVIDER_DEFAULTS = {
    "compatible": "http://127.0.0.1:11539/v1/chat/completions",
    "ollama": "http://127.0.0.1:11434/v1/chat/completions",
    "lmstudio": "http://127.0.0.1:1234/v1/chat/completions",
    "llamacpp": "http://127.0.0.1:8080/v1/chat/completions",
    "openai": "https://api.openai.com/v1/responses",
    "anthropic": "https://api.anthropic.com/v1/messages",
    "google": "https://generativelanguage.googleapis.com/v1/interactions",
    "deepseek": "https://api.deepseek.com/chat/completions",
    "kimi": "https://api.moonshot.ai/v1/chat/completions",
}
_CLOUD_KEYS = {
    "openai": ("OPENAI_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "google": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "kimi": ("MOONSHOT_API_KEY", "KIMI_API_KEY"),
}
# Limit explicitly enabled LAN access to loopback and private address ranges.
_LAN_NETWORKS = tuple(ipaddress.ip_network(net) for net in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
))
_MODES = {"json", "tools", "text"}
_MAX_RESPONSE = 8 * 1024 * 1024
_MAX_REQUEST = 24 * 1024 * 1024
_ANTHROPIC_VERSION = "2026-10-21"


@dataclass(frozen=True)
class ProviderConfig:
    kind: str = "compatible"
    endpoint: str = ""
    model: str = "formamill-qwen3"
    mode: str = "json"
    stream: bool = False
    allow_lan: bool = False

    def __post_init__(self):
        if (self.kind not in PROVIDER_DEFAULTS or self.mode not in _MODES or
                type(self.stream) is not bool or type(self.allow_lan) is not bool):
            raise ProviderError("configuration", "Choose a supported provider and model mode.")
        if not isinstance(self.model, str) or len(self.model) > 256 or any(ord(c) < 32 for c in self.model):
            raise ProviderError("configuration", "Enter a valid model ID of up to 256 characters.")
        object.__setattr__(self, "model", self.model.strip())
        if not isinstance(self.endpoint, str):
            raise ProviderError("configuration", "Enter a valid HTTP model endpoint.")
        url = self.endpoint.strip() or PROVIDER_DEFAULTS[self.kind]
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
            port = parsed.port
            valid = (host and parsed.scheme in ("http", "https") and not parsed.username
                     and not parsed.password and "@" not in parsed.netloc and not parsed.query
                     and not parsed.fragment and "\\" not in url and not re.search(r"\s", url)
                     and not any(ord(c) < 32 for c in url) and port != 0)
        except ValueError:
            valid = False
        if not valid:
            raise ProviderError("configuration", "Enter a valid HTTP endpoint without embedded credentials.")
        if self.kind in _CLOUD_KEYS:
            official = PROVIDER_DEFAULTS[self.kind]
            allowed = (official, "https://api.moonshot.cn/v1/chat/completions") if self.kind == "kimi" else (official,)
            url = url.rstrip("/")
            if url not in allowed:
                raise ProviderError("configuration", "Use the provider's official HTTPS endpoint for cloud credentials.")
        else:
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                address = None
            if host != "localhost" and not (address and address.is_loopback):
                if not (self.allow_lan and address and any(address in net for net in _LAN_NETWORKS)):
                    raise ProviderError("configuration", "Use a loopback address or explicitly enable a private LAN IP.")
            if parsed.path.rstrip("/") in ("", "/v1"):
                path = "/v1/chat/completions"
            else:
                path = parsed.path.rstrip("/")
            url = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))
        object.__setattr__(self, "endpoint", url)

    @property
    def cloud(self):
        return self.kind in _CLOUD_KEYS


def _config_path():
    if override := os.environ.get("FORMAMILL_PREFERENCES_DIR"):
        return Path(override) / "model.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FormaMill" / "model.json"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "FormaMill" / "model.json"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "formamill" / "model.json"


def load_config(path=None, *, endpoint=None, model=None):
    """Resolve explicit overrides, legacy environment variables, and saved settings."""
    path = Path(path) if path is not None else _config_path()
    try:
        config = ProviderConfig(**json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        config = ProviderConfig()
    except (OSError, ValueError, TypeError) as exc:
        raise ProviderError("configuration", "The saved model configuration could not be loaded.") from exc
    endpoint = endpoint or os.environ.get("FORMAMILL_LLM_ENDPOINT")
    model = model or os.environ.get("FORMAMILL_LLM_MODEL")
    if endpoint:
        override = ProviderConfig("compatible", endpoint, model or config.model, config.mode,
                                  config.stream, config.allow_lan)
        if not config.cloud and override.endpoint == config.endpoint:
            return replace(config, model=override.model)
        return override
    return replace(config, model=model) if model else config


def save_config(config, path=None):
    path = Path(path) if path is not None else _config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(asdict(config), stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _credential_name(config):
    endpoint = urlsplit(config.endpoint)
    return f"FormaMill.Model:{config.kind}:{endpoint.netloc}"


def _validate_key(key):
    if not isinstance(key, str) or not key or len(key) > 2048 or any(not 33 <= ord(c) <= 126 for c in key):
        raise ProviderError("credential", "Enter a valid API key.")
    return key


def set_api_key(config, key):
    try:
        credential("set", _credential_name(config), _validate_key(key))
    except CredentialError as exc:
        raise ProviderError("credential", str(exc)) from None


def clear_api_key(config):
    try:
        credential("clear", _credential_name(config))
    except CredentialError as exc:
        raise ProviderError("credential", str(exc)) from None


def _get_api_key(config):
    env_keys = _CLOUD_KEYS.get(config.kind, ("FORMAMILL_LLM_API_KEY",))
    for name in env_keys:
        value = os.environ.get(name)
        if value:
            return _validate_key(value)
    try:
        value = credential("get", _credential_name(config))
    except CredentialError as exc:
        raise ProviderError("credential", str(exc)) from None
    return _validate_key(value) if value else None


@dataclass(frozen=True)
class ImageInput:
    mime_type: str
    data: bytes = field(repr=False)

    def __post_init__(self):
        if (self.mime_type not in ("image/jpeg", "image/png", "image/webp", "image/gif")
                or not isinstance(self.data, bytes) or not 0 < len(self.data) <= 5 * 1024 * 1024):
            raise ProviderError("image", "Attach a PNG, JPEG, WebP or GIF of up to 5 MiB.")

    @property
    def encoded(self):
        return base64.b64encode(self.data).decode("ascii")

    @property
    def data_url(self):
        return f"data:{self.mime_type};base64,{self.encoded}"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class Message:
    role: str
    text: str = ""
    call_id: str | None = None
    name: str | None = None
    calls: tuple[ToolCall, ...] = ()
    images: tuple[ImageInput, ...] = ()
    continuity: object = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict

    def definition(self):
        return {"name": self.name, "description": self.description, "parameters": self.schema}


@dataclass(frozen=True)
class Completion:
    text: str
    calls: tuple[ToolCall, ...]
    usage: dict
    model: str
    seconds: float
    assistant: Message


def _invalid():
    return ProviderError("invalid_response", "The model returned an invalid response. Check the model or try again.")


def _truncated():
    return ProviderError("truncated", "The model response ended early. Increase the output budget or shorten the request.")


def _refused():
    return ProviderError("refused", "The model declined this request. Check the request and model settings.")


def _argument_object(value):
    if isinstance(value, str):
        try:
            value = _json_load(value)
        except (ValueError, RecursionError):
            raise ProviderError("invalid_json", "The model did not return a valid JSON object.") from None
    if not isinstance(value, dict):
        raise ProviderError("invalid_json", "The model did not return a valid JSON object.")
    return value


def _reject_constant(value):
    raise ValueError(value)


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out


def _finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("nonfinite JSON number")
    return parsed


def _json_load(value):
    return json.loads(value, parse_float=_finite_float, parse_constant=_reject_constant,
                      object_pairs_hook=_no_duplicates)


def _write_json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _call(identifier, name, arguments):
    if not isinstance(identifier, str) or not identifier or not isinstance(name, str) or not name:
        raise _invalid()
    return ToolCall(identifier, name, _argument_object(arguments))


def _http_error(status):
    if status in (401, 403):
        return ProviderError("authentication", "The service rejected the API key or access to this resource.")
    if status == 429:
        return ProviderError("rate_limit", "The service is rate limited. Wait and try again.", retryable=True)
    if status in (408, 504):
        return ProviderError("timeout", "The model request timed out. Try again with a shorter request.", retryable=True)
    if status >= 500:
        return ProviderError("unavailable", f"The model service is unavailable (HTTP {status}).", retryable=True)
    if status == 404:
        return ProviderError("not_found", "The model or endpoint was not found. Check the model ID and server URL.")
    if status in (400, 413, 415, 422):
        return ProviderError("unsupported", f"The server rejected the request format (HTTP {status}). Check the model and mode.")
    return ProviderError("http_error", f"The model service returned HTTP {status}.")


def _cancelled():
    return ProviderError("cancelled", "The model request was cancelled.")


def _timeout():
    return ProviderError("timeout", "The model request timed out. Try again with a shorter request.", retryable=True)


def _check_request(cancel, deadline):
    if cancel is not None and cancel.is_set():
        raise _cancelled()
    if time.monotonic() >= deadline:
        raise _timeout()


def _watch_socket(sock, done, cancel, deadline):
    while not done.wait(min(0.05, max(0, deadline - time.monotonic()))):
        if (cancel is not None and cancel.is_set()) or time.monotonic() >= deadline:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            if sys.platform == "win32":
                # Windows does not wake a reader blocked on the socket after shutdown(); closing the handle does
                # (the read fails with WinError 10038). Detaching first leaves connection.close() a no-op.
                try:
                    socket.close(sock.detach())
                except OSError:
                    pass
            return


def _request(url, headers, payload, deadline, cancel, consume):
    """Use direct HTTP connections. The provider endpoint receives the only request."""
    parsed = urlsplit(url)
    data = None if payload is None else _write_json(payload).encode()
    if data is not None and len(data) > _MAX_REQUEST:
        raise ProviderError("request_size", "The model request is too large. Remove some attachments or context.")
    _check_request(cancel, deadline)
    connection_type = client.HTTPSConnection if parsed.scheme == "https" else client.HTTPConnection
    connection = connection_type(parsed.hostname, parsed.port, timeout=deadline - time.monotonic())
    done = threading.Event()
    try:
        connection.connect()
        _check_request(cancel, deadline)
        threading.Thread(target=_watch_socket, args=(connection.sock, done, cancel, deadline), daemon=True).start()
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        connection.request("GET" if data is None else "POST", path, body=data, headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                raise _http_error(response.status)
            result = consume(response)
            _check_request(cancel, deadline)
            return result
    except (TimeoutError, socket.timeout):
        _check_request(cancel, deadline)
        raise _timeout() from None
    except ssl.SSLCertVerificationError:
        raise ProviderError("tls", "The server's HTTPS certificate could not be verified.") from None
    except (OSError, client.HTTPException):
        _check_request(cancel, deadline)
        raise ProviderError("connection", "Could not contact the model service. Check its endpoint and status.",
                            retryable=True) from None
    except ProviderError:
        _check_request(cancel, deadline)
        raise
    except (ValueError, RecursionError, TypeError, IndexError, KeyError, AttributeError):
        _check_request(cancel, deadline)
        raise _invalid() from None
    finally:
        done.set()
        connection.close()


def _response_json(response):
    raw = response.read(_MAX_RESPONSE + 1)
    if len(raw) > _MAX_RESPONSE:
        raise ProviderError("response_size", "The model response exceeded the size limit.")
    return _json_load(raw)


def _events(response):
    if response.headers.get_content_type() != "text/event-stream":
        raise ProviderError("unsupported", "The server did not return a streaming response.")
    lines = []
    total = 0
    while raw := response.readline(_MAX_RESPONSE + 1):
        total += len(raw)
        if total > _MAX_RESPONSE:
            raise ProviderError("response_size", "The model stream exceeded the size limit.")
        line = raw.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))
        elif not line and lines:
            value = "\n".join(lines)
            lines.clear()
            if value == "[DONE]":
                return
            yield _json_load(value)
    if lines:
        raise _truncated()


def _text_parts(content):
    if isinstance(content, str):
        return content
    return "".join(part["text"] for part in content or () if part["type"] in ("text", "output_text"))


def _system(messages):
    return "\n\n".join(item.text for item in messages if item.role == "system")


def _chat_message(message, kind):
    if kind in ("deepseek", "kimi") and message.continuity:
        return message.continuity
    result = {"role": message.role, "content": message.text}
    if message.images:
        result["content"] = [
            {"type": "text", "text": message.text},
            *({"type": "image_url", "image_url": {"url": image.data_url}} for image in message.images),
        ]
    if message.role == "tool":
        result["tool_call_id"] = message.call_id
    if message.calls:
        result["content"] = message.text or None
        result["tool_calls"] = [
            {"type": "function", "id": call.id, "function": {
                "name": call.name, "arguments": _write_json(call.arguments),
            }}
            for call in message.calls
        ]
    return result


def _responses_items(message):
    if message.role == "tool":
        return [{"type": "function_call_output", "call_id": message.call_id, "output": message.text}]
    if message.role == "assistant":
        if message.continuity:
            return message.continuity
        return [{"role": "assistant", "content": message.text}] if message.text else []
    parts = [
        {"type": "input_text", "text": message.text},
        *({"type": "input_image", "image_url": image.data_url, "detail": "auto"} for image in message.images),
    ]
    return [{"role": message.role, "content": parts}]


def _anthropic_messages(messages):
    result = []
    for message in messages:
        role = message.role
        if role == "system":
            continue
        if role == "tool":
            role = "user"
            blocks = [{"type": "tool_result", "tool_use_id": message.call_id, "content": message.text}]
        elif message.continuity:
            blocks = message.continuity
        else:
            blocks = [{"type": "text", "text": message.text}] if message.text else []
            blocks.extend({"type": "image", "source": {
                "type": "base64", "media_type": image.mime_type, "data": image.encoded,
            }} for image in message.images)
            blocks.extend({"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
                          for call in message.calls)
        if result and result[-1]["role"] == role:
            result[-1]["content"].extend(blocks)
        else:
            result.append({"role": role, "content": list(blocks)})
    return result


def _gemini_steps(message):
    if message.role == "tool":
        return [{"type": "function_result", "name": message.name, "call_id": message.call_id,
                 "result": [{"type": "text", "text": message.text}]}]
    if message.role == "assistant" and message.continuity:
        return message.continuity
    content = [
        {"type": "text", "text": message.text},
        *({"type": "image", "mime_type": image.mime_type, "data": image.encoded} for image in message.images),
    ]
    kind = "user_input" if message.role == "user" else "model_output"
    return [{"type": kind, "content": content}]


def _schema_for_claude(schema):
    # Claude's JSON output grammar omits bounds while the caller validates the
    # original schema and all manufacturing constraints.
    if isinstance(schema, list):
        return [_schema_for_claude(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    skip = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
            "minLength", "maxLength", "maxItems"}
    if schema.get("minItems", 0) > 1:
        skip.add("minItems")
    return {
        key: ({name: _schema_for_claude(value) for name, value in item.items()}
              if key in ("properties", "$defs") else _schema_for_claude(item))
        for key, item in schema.items() if key not in skip
    }


def _schema_constraint(kind, schema):
    if kind == "deepseek":
        return "json_object"
    if kind not in ("openai", "anthropic"):
        return "api"

    def compatible(node):
        if not isinstance(node, dict):
            return True
        fields = node.get("properties", {})
        if node.get("type") == "object" and (node.get("additionalProperties") is not False
                or kind == "openai" and set(fields) != set(node.get("required", ()))):
            return False
        children = [*fields.values(), *node.get("$defs", {}).values(), node.get("items"),
                    *node.get("anyOf", ()), *node.get("allOf", ())]
        return all(compatible(item) for item in children)

    if compatible(schema):
        return "api"
    return "json_object" if kind == "openai" else "prompt"


def _body(config, messages, tools, schema, name, stream, max_tokens):
    kind = config.kind
    constraint = _schema_constraint(kind, schema) if schema is not None else None
    if constraint in ("json_object", "prompt"):
        messages = (Message("system", "Return a JSON object matching: " + _write_json(schema)), *messages)
    body = {"model": config.model, "stream": stream}
    if kind == "openai":
        body.update(input=[item for m in messages for item in _responses_items(m)], store=False,
                    include=["reasoning.encrypted_content"], max_output_tokens=max_tokens)
        if tools:
            body["tools"] = [dict(tool.definition(), type="function", strict=False) for tool in tools]
        if constraint == "api":
            body["text"] = {"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}}
        elif constraint == "json_object":
            body["text"] = {"format": {"type": "json_object"}}
    elif kind == "anthropic":
        body.update(messages=_anthropic_messages(messages), max_tokens=max_tokens)
        if system := _system(messages):
            body["system"] = system
        if tools:
            body["tools"] = [{"name": t.name, "description": t.description, "input_schema": t.schema} for t in tools]
        if constraint == "api":
            body["output_config"] = {"format": {"type": "json_schema", "schema": _schema_for_claude(schema)}}
    elif kind == "google":
        body.update(input=[step for m in messages if m.role != "system" for step in _gemini_steps(m)],
                    store=False, generation_config={"max_output_tokens": max_tokens})
        body["model"] = config.model.removeprefix("models/")
        if system := _system(messages):
            body["system_instruction"] = system
        if tools:
            body["tools"] = [dict(tool.definition(), type="function") for tool in tools]
        if schema is not None:
            body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    else:
        limit = "max_completion_tokens" if kind == "kimi" else "max_tokens"
        body.update(messages=[_chat_message(message, kind) for message in messages])
        body[limit] = max_tokens
        if kind == "kimi" and config.model.startswith("kimi-k3"):
            body["reasoning_effort"] = "low"
        if not config.cloud:
            body["temperature"] = 0
        if tools:
            body["tools"] = [{"type": "function", "function": tool.definition()} for tool in tools]
        if schema is not None:
            if kind == "deepseek":
                body["response_format"] = {"type": "json_object"}
            else:
                body["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": name, "strict": True, "schema": schema,
                }}
        if stream:
            body["stream_options"] = {"include_usage": True}
    return body


def _chat_result(data):
    choice = data["choices"][0]
    finish = choice.get("finish_reason")
    if finish == "length":
        raise _truncated()
    if finish in ("content_filter", "safety"):
        raise _refused()
    if finish not in ("stop", "tool_calls", "function_call"):
        raise _invalid()
    message = choice["message"]
    if message.get("refusal"):
        raise _refused()
    calls = tuple(_call(item["id"], item["function"]["name"], item["function"]["arguments"])
                  for item in message.get("tool_calls") or ())
    if finish in ("tool_calls", "function_call") and not calls:
        raise _invalid()
    continuity = {"role": "assistant", **{key: message[key] for key in ("content", "tool_calls", "reasoning_content")
                                         if key in message and message[key] is not None}}
    return _text_parts(message.get("content")), calls, continuity


def _responses_result(data):
    status = data.get("status")
    if status == "incomplete":
        if (data.get("incomplete_details") or {}).get("reason") == "content_filter":
            raise _refused()
        raise _truncated()
    if status == "failed":
        raise ProviderError("provider_failed", "The model service could not complete the request.", retryable=True)
    if status != "completed":
        raise _invalid()
    output = data["output"]
    calls = tuple(_call(item["call_id"], item["name"], item["arguments"])
                  for item in output if item["type"] == "function_call")
    messages = [item["content"] for item in output if item["type"] == "message"]
    if any(part["type"] == "refusal" for message in messages for part in message):
        raise _refused()
    return "".join(_text_parts(message) for message in messages), calls, output


def _anthropic_result(data):
    stop = data.get("stop_reason")
    if stop in ("max_tokens", "model_context_window_exceeded"):
        raise _truncated()
    if stop == "refusal":
        raise _refused()
    if stop not in ("end_turn", "stop_sequence", "tool_use"):
        raise _invalid()
    blocks = data["content"]
    calls = tuple(_call(item["id"], item["name"], item["input"])
                  for item in blocks if item["type"] == "tool_use")
    if stop == "tool_use" and not calls:
        raise _invalid()
    return _text_parts(blocks), calls, blocks


def _gemini_result(data):
    status = data.get("status")
    if status == "incomplete":
        if (data.get("errors") or [{}])[0].get("code") in ("SAFETY", "CONTENT_FILTER"):
            raise _refused()
        raise _truncated()
    if status == "failed":
        raise ProviderError("provider_failed", "The model service could not complete the request.", retryable=True)
    if status not in ("completed", "requires_action"):
        raise _invalid()
    steps = data["steps"]
    calls = tuple(_call(item["id"], item["name"], item["arguments"])
                  for item in steps if item["type"] == "function_call")
    if status == "requires_action" and not calls:
        raise _invalid()
    text = "".join(_text_parts(step["content"]) for step in steps if step["type"] == "model_output")
    return text, calls, steps


def _stream_error(event):
    error = event.get("error") or {}
    code = str(error.get("code") or error.get("type") or "").lower()
    if "rate" in code or code == "resource_exhausted":
        raise _http_error(429)
    if code in ("overloaded_error", "server_error", "api_error", "unavailable"):
        raise _http_error(503)
    if code in ("safety", "content_filter"):
        raise _refused()
    raise ProviderError("provider_failed", "The model returned a streaming error.")


def _stream_chat(events, emit):
    usage, model, finish = {}, None, None
    message = {"content": "", "tool_calls": []}
    calls = {}
    for event in events:
        if event.get("error"):
            _stream_error(event)
        model = event.get("model") or model
        usage = event.get("usage") or usage
        for choice in event.get("choices") or ():
            if choice.get("index", 0) != 0:
                continue
            finish = choice.get("finish_reason") or finish
            delta = choice["delta"]
            if delta.get("refusal"):
                raise _refused()
            text = delta.get("content")
            if text:
                message["content"] += text
                emit(text)
            if reasoning := delta.get("reasoning_content"):
                message["reasoning_content"] = message.get("reasoning_content", "") + reasoning
            for fragment in delta.get("tool_calls") or ():
                item = calls.setdefault(fragment["index"], {"type": "function", "id": "",
                                                              "function": {"name": "", "arguments": ""}})
                if identifier := fragment.get("id"):
                    item["id"] += identifier
                for key in ("name", "arguments"):
                    value = (fragment.get("function") or {}).get(key)
                    if isinstance(value, dict) and key == "arguments" and not item["function"][key]:
                        item["function"][key] = _write_json(value)
                    elif value:
                        item["function"][key] += value
    if not finish:
        raise _truncated()
    if calls:
        message["tool_calls"] = [calls[index] for index in sorted(calls)]
    else:
        message.pop("tool_calls")
    return {"choices": [{"message": message, "finish_reason": finish}], "model": model, "usage": usage}


def _stream_responses(events, emit):
    for event in events:
        kind = event["type"]
        if kind == "error":
            _stream_error(event)
        if kind == "response.output_text.delta":
            emit(event["delta"])
        if kind in ("response.completed", "response.incomplete", "response.failed"):
            return event["response"]
    raise _truncated()


def _stream_anthropic(events, emit):
    result, blocks, open_blocks, partial = {}, {}, set(), {}
    for event in events:
        kind = event["type"]
        if kind == "error":
            _stream_error(event)
        if kind == "message_start":
            result = event["message"]
        elif kind == "content_block_start":
            index = event["index"]
            block = event["content_block"]
            blocks[index] = block
            open_blocks.add(index)
            if block["type"] == "text" and block.get("text"):
                emit(block["text"])
        elif kind == "content_block_delta":
            index = event["index"]
            block, delta = blocks[index], event["delta"]
            field = {"text_delta": "text", "thinking_delta": "thinking", "signature_delta": "signature"}.get(delta["type"])
            if field:
                block[field] = block.get(field, "") + delta[field]
                if field == "text":
                    emit(delta[field])
            if delta["type"] == "input_json_delta":
                partial[index] = partial.get(index, "") + delta["partial_json"]
        elif kind == "content_block_stop":
            index = event["index"]
            open_blocks.remove(index)
            if partial.get(index):
                blocks[index]["input"] = _argument_object(partial[index])
        elif kind == "message_delta":
            result.update(event["delta"])
            result.setdefault("usage", {}).update(event.get("usage", {}))
        elif kind == "message_stop":
            if open_blocks:
                raise _truncated()
            result["content"] = [blocks[index] for index in sorted(blocks)]
            return result
    raise _truncated()


def _gemini_append_text(step, text):
    parts = step.setdefault("content", [])
    if parts and parts[-1].get("type") == "text":
        parts[-1]["text"] += text
    else:
        parts.append({"type": "text", "text": text})


def _stream_gemini(events, emit):
    result, steps, open_steps, partial = {}, {}, set(), {}
    for event in events:
        kind = event["event_type"]
        if kind in ("error", "interaction.error"):
            _stream_error(event)
        if kind == "interaction.created":
            result = event["interaction"]
        elif kind == "step.start":
            index = event["index"]
            step = event["step"]
            steps[index] = step
            open_steps.add(index)
            if step["type"] == "model_output" and (text := _text_parts(step.get("content"))):
                emit(text)
        elif kind == "step.delta":
            index = event["index"]
            step, delta = steps[index], event["delta"]
            delta_type = delta["type"]
            if delta_type == "text":
                _gemini_append_text(step, delta["text"])
                emit(delta["text"])
            elif delta_type == "arguments_delta":
                partial[index] = partial.get(index, "") + delta["arguments"]
            elif delta_type == "thought_signature":
                step["signature"] = delta["signature"]
            elif delta_type == "thought_summary":
                step.setdefault("summary", []).append(delta["content"])
            elif delta_type in ("image", "audio"):
                step.setdefault("content", []).append(delta)
        elif kind == "step.stop":
            index = event["index"]
            open_steps.remove(index)
            if partial.get(index):
                steps[index]["arguments"] = _argument_object(partial[index])
        elif kind in ("interaction.completed", "interaction.failed", "interaction.incomplete"):
            result.update(event["interaction"])
            if open_steps:
                raise _truncated()
            if not result.get("steps"):
                result["steps"] = [steps[index] for index in sorted(steps)]
            return result
    raise _truncated()


_ADAPTERS = {
    "openai": (_responses_result, _stream_responses),
    "anthropic": (_anthropic_result, _stream_anthropic),
    "google": (_gemini_result, _stream_gemini),
}


def _usage(data, kind):
    raw = data.get("usage") or {}
    names = {
        "google": ("total_input_tokens", "total_output_tokens", "total_tokens"),
        "openai": ("input_tokens", "output_tokens", "total_tokens"),
        "anthropic": ("input_tokens", "output_tokens", "total_tokens"),
    }
    values = [raw.get(key) for key in names.get(kind, ("prompt_tokens", "completion_tokens", "total_tokens"))]
    if kind == "anthropic" and type(values[0]) is int:
        values[0] += sum(raw.get(key) or 0 for key in ("cache_read_input_tokens", "cache_creation_input_tokens"))
    if kind == "google" and type(values[1]) is int:
        values[1] += raw.get("total_thought_tokens") or 0
    if values[2] is None and all(type(value) is int for value in values[:2]):
        values[2] = sum(values[:2])
    result = {key: value for key, value in zip(("input_tokens", "output_tokens", "total_tokens"), values)
              if type(value) is int and value >= 0}
    return result


ROOM_MODEL = "gpt-image-2.5-flare"
ROOM_SIZES = {"16:9": "1536x864", "4:3": "1344x1008", "1:1": "1152x1152",
              "4:5": "1024x1280", "9:16": "864x1536"}


def generate_room(prompt, aspect, *, cancel=None, api_key=None, timeout=180):
    """One explicitly requested, text-only background. No uploads, redirects or automatic retries."""
    if (not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2400
            or not isinstance(aspect, str) or aspect not in ROOM_SIZES):
        raise ProviderError("configuration", "Use a valid photo format and a prompt of 1–2400 characters.")
    size = ROOM_SIZES[aspect]
    provider = Provider(ProviderConfig("openai", model=ROOM_MODEL), api_key=api_key)
    body = {"prompt": prompt.strip(), "model": ROOM_MODEL, "size": size,
            "quality": "medium", "n": 1, "output_format": "png"}

    def image(response):
        try:
            items = _response_json(response)["data"]
            if not isinstance(items, list) or len(items) != 1:
                raise _invalid()
            raw = base64.b64decode(items[0]["b64_json"], validate=True)
        except ProviderError:
            raise
        except (TypeError, ValueError, KeyError):
            raise _invalid()
        # Check the PNG header and dimensions before handing anything to the desktop decoder.
        expected = b"".join(int(n).to_bytes(4, "big") for n in size.split("x"))
        if (not raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + expected)
                or not raw.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
            raise _invalid()
        return raw

    return _request("https://api.openai.com/v1/images/generations", provider._headers(), body,
                    time.monotonic() + timeout, cancel, image)


class Provider:
    """One configured provider. Construct and call it from a background worker."""

    def __init__(self, config, *, api_key=None):
        self.config = config
        self._key = _validate_key(api_key) if api_key is not None else _get_api_key(config)
        parsed = urlsplit(config.endpoint)
        if config.cloud and not self._key:
            raise ProviderError("credential", "Add a model API key in the connection settings.")
        if self._key and parsed.scheme == "http":
            address = ipaddress.ip_address(parsed.hostname) if parsed.hostname != "localhost" else None
            if address is not None and not address.is_loopback:
                raise ProviderError("credential", "A LAN server must use HTTPS to receive an API key.")

    @property
    def destination(self):
        return self.config.endpoint

    def _headers(self, *, stream=False):
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
            "User-Agent": "FormaMill/model-provider",
        }
        if self.config.kind == "anthropic":
            headers["anthropic-version"] = _ANTHROPIC_VERSION
        if self._key:
            if self.config.kind == "google":
                headers["x-goog-api-key"] = self._key
            else:
                headers["Authorization"] = f"Bearer {self._key}"
        return headers

    def list_models(self, *, timeout=10, cancel=None):
        deadline = time.monotonic() + timeout
        parsed = urlsplit(self.config.endpoint)
        if self.config.kind == "google":
            path = "/v1/models"
        else:
            prefix = parsed.path.removesuffix("/chat/completions")
            if prefix == parsed.path:
                prefix = parsed.path.rsplit("/", 1)[0]
            path = prefix + "/models"
        url = urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))

        def parse(response):
            data = _response_json(response)
            if self.config.kind == "google":
                return sorted({item["name"].removeprefix("models/") for item in data["models"]
                               if "generateContent" in item.get("supportedGenerationMethods", ())})
            return sorted({item["id"] for item in data["data"]})

        return _request(url, self._headers(), None, deadline, cancel, parse)

    def complete(self, messages, *, tools=(), schema=None, timeout=60, cancel=None, on_text=None,
                 max_tokens=1024, schema_name="formamill_response", stream=None):
        if not self.config.model:
            raise ProviderError("configuration", "Enter a model ID or select one from the server.")
        if not 0 < timeout <= 600 or type(max_tokens) is not int or not 0 < max_tokens <= 128000:
            raise ProviderError("configuration", "Choose a supported request timeout and token budget.")
        started = time.monotonic()
        messages, tools = tuple(messages), tuple(tools)
        tool_names = {tool.name for tool in tools}
        if len(tool_names) != len(tools):
            raise ProviderError("configuration", "Each exposed tool needs a unique name.")
        for message in messages:
            if (message.role not in ("system", "user", "assistant", "tool") or not isinstance(message.text, str)
                    or message.role == "tool" and (not message.call_id or not message.name)
                    or message.images and message.role != "user"):
                raise ProviderError("configuration", "The assistant supplied an invalid message.")
        kind = self.config.kind
        stream = self.config.stream if stream is None else stream
        adapter, stream_adapter = _ADAPTERS.get(kind, (_chat_result, _stream_chat))
        payload = _body(self.config, messages, tools, schema, schema_name, stream, max_tokens)
        emit = on_text if on_text is not None else lambda _text: None

        def parse(response):
            data = stream_adapter(_events(response), emit) if stream else _response_json(response)
            text, calls, continuity = adapter(data)
            if not calls and not text.strip():
                raise _invalid()
            if len({call.id for call in calls}) != len(calls):
                raise _invalid()
            if any(call.name not in tool_names for call in calls):
                raise ProviderError("unknown_tool", "The model requested a tool that is not available.")
            assistant = Message("assistant", text, calls=calls, continuity=continuity)
            return Completion(text, calls, _usage(data, kind), data.get("model") or self.config.model,
                              round(time.monotonic() - started, 3), assistant)

        result = _request(self.config.endpoint, self._headers(stream=stream), payload, started + timeout, cancel, parse)
        if not stream and on_text is not None and result.text:
            on_text(result.text)
        return result

    def structured(self, messages, *, schema, schema_name="formamill_response", include_raw=False, **options):
        if self.config.mode == "text":
            messages = (
                Message("system", "Return only a JSON object matching this schema: " + _write_json(schema)),
                *messages,
            )
            wire_schema = None
        else:
            wire_schema = schema
        result = self.complete(messages, schema=wire_schema, schema_name=schema_name, **options)
        value = _argument_object(result.text)
        evidence = {"provider": self.config.kind, "model": result.model, "usage": result.usage,
                    "seconds": result.seconds,
                    "constraint": "prompt" if wire_schema is None else _schema_constraint(self.config.kind, schema)}
        if include_raw:
            evidence["raw_content"] = result.text.replace(self._key, "[REDACTED]") if self._key else result.text
        return value, evidence

    def diagnose(self, *, timeout=60, cancel=None, probes=("json", "tools", "stream", "images", "context")):
        """Probe the selected model using synthetic data and return capability evidence."""
        ping_schema = {"type": "object", "properties": {"result": {"type": "string", "enum": ["ok"]}},
                       "required": ["result"], "additionalProperties": False}
        tools = [Tool("probe", "Reply with a test result.", ping_schema)]
        # This synthetic image contains a red left half and a green right half.
        png = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAEAAAAAgCAIAAAAt/+nTAAAAT0lEQVR4nNXOAQ0AIBCAQJ7+nTWE+zmuAMxh1ywHJE7i"
            "JE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7iJE7i/D3w6gLj8AI/cocyHwAAAABJRU5ErkJggg=="
        )
        out = {"provider": self.config.kind, "model": self.config.model, "destination": self.destination,
               "checks": {}, "models": []}
        started = time.monotonic()

        def options():
            return {"timeout": max(0.001, timeout - (time.monotonic() - started)), "cancel": cancel}

        def record(name, action):
            try:
                _check_request(cancel, started + timeout)
                evidence = action()
                out["checks"][name] = {"status": "pass", **(evidence or {})}
            except ProviderError as error:
                if error.code == "cancelled":
                    raise
                out["checks"][name] = {"status": "failed", "code": error.code, "message": str(error)}

        def model_list():
            out["models"] = self.list_models(**options())
            return {"listed": len(out["models"])}

        def structured():
            value, usage = self.structured([Message("user", 'Return {"result":"ok"} in JSON.')],
                                           schema=ping_schema, **options())
            if value != {"result": "ok"}:
                raise _invalid()
            return usage

        def call_tool():
            response = self.complete([Message("user", "Call the probe tool with result set to ok.")],
                                     tools=tools, **options())
            if not any(call.name == "probe" and call.arguments == {"result": "ok"} for call in response.calls):
                raise ProviderError("unsupported", "This model did not issue a native tool call.")
            return {"seconds": response.seconds, "usage": response.usage}

        def stream_text():
            chunks = []
            response = self.complete([Message("user", "Reply with the single word ok.")],
                                     stream=True, on_text=chunks.append, **options())
            if not chunks or "".join(chunks) != response.text:
                raise ProviderError("unsupported", "This model did not provide incremental text.")
            return {"seconds": response.seconds, "usage": response.usage}

        def image():
            response = self.complete([
                Message("user", "What color is the right half of the attached image? "
                                "Reply with only the English color name.", images=(ImageInput("image/png", png),)),
            ], **options())
            if not re.search(r"\bgreen\b", response.text, re.I):
                raise ProviderError("unsupported", "This model did not identify the image test color.")
            return {"seconds": response.seconds, "usage": response.usage}

        def context():
            sample = "ABC7824"
            padding = " Here is an unrelated sample of text about a table and two chairs. " * 90
            response = self.complete([
                Message("user", f"Remember the code {sample}. Here is unrelated text.{padding}"),
                Message("assistant", "I noted the code."),
                Message("user", "Return the code from my first message, with no other text."),
            ], **options())
            if sample not in response.text:
                raise ProviderError("unsupported", "The model did not recover a fact from the earlier test turn.")
            return {"seconds": response.seconds, "usage": response.usage, "tested_characters": len(padding)}

        record("list", model_list)
        actions = {"json": structured, "tools": call_tool, "stream": stream_text, "images": image, "context": context}
        for name in probes:
            if name not in actions:
                raise ProviderError("configuration", "Unknown model diagnostic.")
            record(name, actions[name])
        return out
