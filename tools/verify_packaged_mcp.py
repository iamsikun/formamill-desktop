"""Test a packaged Windows MCP launcher with the synthetic agent_gui.FCMacro fixture."""
from pathlib import Path
import argparse
import json
from uuid import uuid4

import anyio
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters


async def exercise(base, folder):
    spec = StdioServerParameters(command=str(base / "engine/bin/python.exe"),
                                 args=[str(base / "root/tools/start_agent_mcp.py"),
                                       "--pairing", str(folder / "pairing.json")], cwd=folder)
    async with Client(spec, mode="legacy", read_timeout_seconds=30) as client:
        async def call(tool, args, retry=False):
            for attempt in range(2):
                receipt = (await client.call_tool(tool, args)).structured_content
                if receipt and receipt["ok"]:
                    return receipt["data"]
                if not retry or not receipt or receipt.get("error", {}).get("code") != "APPROVAL_REQUIRED":
                    break
            raise ValueError(f"{tool} failed: {receipt!r}")

        tools = await client.list_tools()
        ready = json.loads((folder / "ready.json").read_text(encoding="utf-8"))
        doc = {"document": ready["document"]}
        before = await call("summary", doc)
        assert before["project"] == "SYN_BOX" and before["instances"][0]["size_um"]["width"] == 600000

        def binding(data):
            return {k: data[k] for k in ("document", "project", "sequence", "revision")}

        request = {"action": "AdjustDimension", "target": "box", "field": "width", "value": 5, "unit": "cm"}
        proposal = await call("preview", {**binding(before), "commands": [request]})
        assert binding(await call("summary", doc)) == binding(before)
        key = uuid4().hex
        commit = {"proposal": proposal["proposal"], "idempotency_key": key}
        await call("commit", commit, True)
        await call("commit", commit)
        after = await call("summary", doc)
        assert after["instances"][0]["size_um"]["width"] == 650000
        await call("undo", {**binding(after), "operation": key}, True)
        restored = await call("summary", doc)
        assert restored["revision"] == before["revision"] == (await call("review", doc))["revision"]
        print(json.dumps({"tools": len(tools.tools), "preview_unchanged": True, "committed_mm": 650,
                          "retry_applied_once": True, "undo_restored": True}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        anyio.run(exercise, args.base.resolve(), args.folder.resolve())
    finally:
        (args.folder / "finish").touch()
