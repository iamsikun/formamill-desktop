"""MCP client for tools.render_smoke. Only runs against the synthetic short-lived pairing."""
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
import sys

import anyio
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters


def main():
    pairing, request_file, interpreter, launcher = map(Path, sys.argv[1:])
    request = json.loads(request_file.read_bytes())
    # The MCP client sanitizes environment variables. Explicitly keep bytecode out of the pinned engine.
    spec = StdioServerParameters(command=str(interpreter), args=["-B", str(launcher), "--pairing", str(pairing)],
                                 cwd=pairing.parent)

    async def exercise():
        async with Client(spec, mode="legacy", read_timeout_seconds=30) as client:
            tool = next(item for item in (await client.list_tools()).tools if item.name == "render")
            assert "settings" in tool.input_schema["properties"]
            first = (await client.call_tool("render", request)).structured_content
            assert first["error"]["code"] == "APPROVAL_REQUIRED"
            start = (await client.call_tool("render", request)).structured_content["data"]
            assert "destination" not in start
            while True:
                reply = await client.call_tool("operation_status", {"operation": start["operation"]})
                state = reply.structured_content["data"]
                if state["state"] != "running":
                    break
                await anyio.sleep(.12)
            assert state["state"] == "ready" and not state["stale"]
            files = {item["name"] for item in state["artifacts"]}
            expected = {"overview.png", "overview-mask.png", "overview-preview.jpg"}
            assert expected <= files <= expected | {"overview-foreground.png"}
            for item in state["artifacts"]:
                offset = 0
                chunks = []
                while offset is not None:
                    result = await client.call_tool("read_artifact", {"artifact": item["artifact"], "offset": offset})
                    data = result.structured_content["data"]
                    chunks.append(b64decode(data["base64"], validate=True))
                    offset = data["next_offset"]
                    if item["mime_type"] == "image/jpeg":
                        assert offset is None and any(part.type == "image" for part in result.content)
                        assert "base64" not in result.content[0].text
                assert sha256(b"".join(chunks)).hexdigest() == item["sha256"]
            return state["operation"]

    print(anyio.run(exercise))


if __name__ == "__main__":
    main()
