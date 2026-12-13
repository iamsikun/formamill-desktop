"""Run the live FormaMill fixture through a disposable Claude Code session."""

import json
import subprocess
from time import monotonic

from formamill.agent_connectors import launcher_spec, stdio_entry
from formamill.agent_service import tool_catalog
from tools.evaluate_codex_agent import compact, main, require


PREFIX = "mcp__formamill__"
TURN_TOOLS = {
    "preview": {"capabilities", "command_schema", "documents", "selection", "summary", "object_details", "preview"},
    "apply": {"commit", "summary", "operation_status"},
    "undo": {"undo", "summary"},
    "undo-confirmed": {"undo", "summary"},
}


def _payload(block):
    data = block.get("structuredContent") or block.get("structured_content")
    if isinstance(data, dict):
        return data
    content = block.get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    for item in content or []:
        if item.get("type") == "text":
            try:
                value = json.loads(item["text"])
            except (ValueError, KeyError):
                continue
            if isinstance(value, dict) and "ok" in value:
                return value
    return None


def _calls(events):
    calls = {}
    for event in events:
        if event.get("type") not in {"assistant", "user"}:
            continue
        for block in event.get("message", {}).get("content", []):
            if block.get("type") == "tool_use" and block.get("name", "").startswith(PREFIX):
                calls[block["id"]] = {"tool": block["name"][len(PREFIX):], "arguments": block.get("input", {})}
            elif block.get("type") == "tool_result" and (call := calls.get(block.get("tool_use_id"))) is not None:
                payload = _payload(block)
                call["status"] = "completed" if payload and payload.get("ok") else "failed"
                call["result"] = {"structured_content": payload, "content": []}
    return [call for call in calls.values() if "status" in call]


def run_claude_chat(args, name, prompt):
    entry = stdio_entry(launcher_spec(
        args.command, str(args.pairing.resolve()), args.script, freecad_app=args.freecad_app,
    ))
    config = compact({"mcpServers": {"formamill": {"type": "stdio", **entry}}})
    allowed = TURN_TOOLS[name]
    all_tools = {tool["name"] for tool in tool_catalog()}
    argv = [
        args.claude, "-p", "--restricted", "--strict-mcp-config", "--no-session-persistence",
        "--disable-slash-commands", "--no-chrome", "--effort", "low", "--permission-mode", "dontAsk",
        "--permission-prompts", "none", "--tools", "", "--allowedTools", *[PREFIX + tool for tool in sorted(allowed)],
        "--disallowedTools", *[PREFIX + tool for tool in sorted(all_tools - allowed)],
        "--output-format", "stream-json", "--verbose", "--mcp-config", config,
    ]
    if args.model:
        argv += ["--model", args.model]
    argv += ["--", prompt]
    start = monotonic()
    trace_path = args.evidence / f"{name}.jsonl"
    with trace_path.open("wb") as trace, (args.evidence / f"{name}.stderr.txt").open("wb") as errors:
        proc = subprocess.run(argv, cwd=args.evidence, stdin=subprocess.DEVNULL, stdout=trace, stderr=errors, timeout=args.timeout)
    elapsed = round(monotonic() - start, 3)
    events = [json.loads(line) for line in trace_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    final = next((e for e in reversed(events) if e.get("type") == "result"), {})
    model_error = next((e.get("error") for e in events if e.get("is_api_error_message")), None)
    calls = _calls(events)
    connected = any(row["name"] == "formamill" and row["status"] == "connected" for row in init.get("mcp_servers", []))
    evidence = {
        "elapsed_seconds": elapsed, "model": init.get("model"), "usage": final.get("usage"),
        "tools": [call["tool"] for call in calls], "mcp_connected": connected,
        "discovered_tools": [tool[len(PREFIX):] for tool in init.get("tools", []) if tool.startswith(PREFIX)],
        "client_version": init.get("claude_code_version"), "exit_code": proc.returncode, "api_error": model_error,
    }
    if proc.returncode or final.get("is_error") or not connected:
        reason = final.get("result") if final.get("is_error") else "MCP connection or client startup failed."
        evidence["error"] = str(reason)[:500]
        (args.evidence / f"{name}-connection.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        raise ValueError(f"{name}: {evidence['error']}")
    require(final and calls, f"{name}: Claude did not finish with a FormaMill tool result")
    return calls, evidence


if __name__ == "__main__":
    main("claude", chat_runner=run_claude_chat)
