"""Exercise a synthetic, paired FreeCAD document from the installed Codex CLI.

The fixture host must trust only the expected preview and history request. This
script observes design state before and after each chat using the live bridge.
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from time import monotonic
from uuid import uuid4

from formamill.agent_bridge import BridgeClient
from formamill.agent_connectors import launcher_spec, stdio_entry
from formamill.domain import um


BINDING_KEYS = ("document", "project", "revision", "sequence")
RULES = (
    "Use only the FormaMill MCP tools. Do not run commands or read files. "
    "The user is testing a synthetic open FreeCAD cabinet in an isolated test harness. "
    "The harness approves only the exact requested preview and Undo on this fixture. "
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(client, name, args):
    result = client.invoke(name, args)
    require(result["ok"], f"{name} failed: {result.get('error')}")
    return result["data"]


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def widths(project):
    return {row["id"]: row["size_um"]["width"] for row in project["instances"]}


def binding(summary):
    return {name: summary[name] for name in BINDING_KEYS}


def run_chat(args, name, prompt):
    if args.chat_runner is not None:
        return args.chat_runner(args, name, RULES + prompt)
    entry = stdio_entry(launcher_spec(args.command, str(args.pairing.resolve()), args.script))
    config = (
        f"mcp_servers.formamill={{command={compact(entry['command'])},args={compact(entry['args'])},"
        "required=true,startup_timeout_sec=20,tool_timeout_sec=30,"
        'enabled_tools=["capabilities","command_schema","documents","selection","summary","object_details",'
        '"preview","commit","undo","operation_status"]'
    )
    if args.freecad_app:
        config += f",env={{FORMAMILL_FREECAD_APP={compact(str(args.freecad_app.resolve()))}}}"
    config += "}"
    argv = [
        args.codex, "exec", "--ignore-user-config", "--ephemeral", "--sandbox", "read-only",
        "--json", "--skip-git-repo-check", "-C", str(args.evidence), "-c", config,
        "-c", 'model_reasoning_effort="low"',
    ]
    # These are per-process approvals for the isolated synthetic fixture. The
    # production desktop service still checks proposal and native Undo grants.
    for tool in ("preview", "commit", "undo"):
        argv += ["-c", f'mcp_servers.formamill.tools.{tool}.approval_mode="approve"']
    if args.model:
        argv += ["--model", args.model]
    argv.append(RULES + prompt)
    start = monotonic()
    with (args.evidence / f"{name}.jsonl").open("wb") as events, (args.evidence / f"{name}.stderr.txt").open("wb") as errors:
        proc = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=events, stderr=errors, timeout=args.timeout)
    elapsed = round(monotonic() - start, 3)
    require(proc.returncode == 0, f"{name}: Codex exited {proc.returncode}; see {name}.stderr.txt and {name}.jsonl")
    events = [json.loads(line) for line in (args.evidence / f"{name}.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    calls = [event["item"] for event in events if event["type"] == "item.completed"
             and event["item"].get("type") == "mcp_tool_call" and event["item"].get("server") == "formamill"]
    require(calls, f"{name}: Codex recorded no FormaMill MCP tool calls")
    usage = next((event["usage"] for event in reversed(events) if event["type"] == "turn.completed"), None)
    require(usage is not None, f"{name}: Codex did not finish the turn")
    return calls, {"elapsed_seconds": elapsed, "usage": usage, "tools": [call["tool"] for call in calls]}


def results(calls, tool):
    for call in calls:
        if call["tool"] != tool or call.get("status") != "completed":
            continue
        result = call.get("result") or {}
        data = result.get("structured_content") or result.get("structuredContent")
        if not data:
            for block in result.get("content", []):
                if block.get("type") == "text":
                    try:
                        data = json.loads(block["text"])
                    except ValueError:
                        continue
                    break
        if isinstance(data, dict) and data.get("ok"):
            yield data["data"]


def save_report(args, report):
    (args.evidence / "result.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def undo_acceptance(args, report, client, doc, before_widths, *, resume=False):
    current = read(client, "summary", doc)
    operation = report["applied"]["operation"]
    require(binding(current) == binding(report["applied"]), "Document changed after the recorded commit")
    undo = {**binding(current), "operation": operation}
    if not resume:
        calls, report["undo_turn"] = run_chat(args, "undo", (
            "撤销刚刚那次加宽，然后读回工程和柜子尺寸。 "
            f"Use undo with exactly {compact(undo)}. If the tool requests confirmation, stop. "
            f"After successful Undo call summary with {compact(doc)}."
        ))
        if not any(results(calls, "undo")):
            requested = [call for call in calls if call["tool"] == "undo" and call.get("arguments") == undo
                         and ((call.get("result") or {}).get("structured_content") or {}).get("error", {}).get("code") == "APPROVAL_REQUIRED"]
            require(requested, "Codex did not receive a successful Undo or request the expected approval")
            save_report(args, report)
            resume = True
    if resume:
        calls, report["confirmed_undo_turn"] = run_chat(args, "undo-confirmed", (
            "我已在 FormaMill 设计助手确认撤销，请执行已批准的撤销，再读回工程和柜子尺寸。 "
            f"Call undo with exactly {compact(undo)} and read the result with summary {compact(doc)}."
        ))
    require(any(results(calls, "undo")), "The chat client did not receive a successful Undo")
    restored = read(client, "summary", doc)
    require(restored["revision"] == report["before"]["revision"] and widths(restored) == before_widths,
            "Native Undo did not restore the starting design")
    require(restored["sequence"] > current["sequence"], "Undo did not advance the edit sequence")
    require(any(binding(value) == binding(restored) and widths(value) == before_widths for value in results(calls, "summary")),
            "The chat client did not read the restored revision and width")
    require(read(client, "review", doc)["revision"] == restored["revision"], "Native geometry review did not match the restored revision")
    report["restored"] = {**binding(restored), "width_um": widths(restored)[args.instance]}
    report.pop("failure", None)
    report["status"] = "pass"


def acceptance(args):
    client = BridgeClient(args.pairing)
    docs = read(client, "documents", {})["documents"]
    require(len(docs) == 1 and docs[0]["project"] == args.project, "Pair only the expected synthetic FreeCAD fixture")
    doc = {"document": docs[0]["document"]}
    before = read(client, "summary", doc)
    if args.resume_undo:
        report = json.loads((args.evidence / "result.json").read_text(encoding="utf-8"))
        require(report["fixture"] == args.project and report["expected_instance"] == args.instance
                and report["initial_width_um"] == args.width_um, "Evidence does not match the requested fixture")
        initial = report.get("before_widths")
        if initial is None:
            require(len(widths(before)) == 1, "Cannot recover the starting widths from this evidence")
            initial = {args.instance: args.width_um}
        try:
            undo_acceptance(args, report, client, doc, initial, resume=True)
        finally:
            save_report(args, report)
        return
    selection = read(client, "selection", doc)["instances"]
    if not args.named_target:
        require(selection == [args.instance], "Select the expected synthetic cabinet in FreeCAD")
    expected = widths(before)
    require(expected[args.instance] == args.width_um, "Unexpected starting width for the test fixture")
    read(client, "review", doc)

    executable = args.claude if args.backend == "claude" else args.codex
    version = subprocess.run([executable, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    report = {
        "schema": 1, "status": "in_progress", "recorded_at": datetime.now(timezone.utc).isoformat(),
        "client": version, "model": args.model or f"{args.backend} default", "transport": "stdio",
        "auth": f"{args.backend} login and separate FormaMill local pairing", "fixture": args.project,
        "expected_instance": args.instance, "before": binding(before), "initial_width_um": args.width_um,
        "targeting": "named" if args.named_target else "selected", "initial_selection": selection,
        "before_widths": widths(before),
    }

    try:
        target = f"名叫 {args.instance} 的柜子" if args.named_target else "我选中的这个柜子"
        calls, report["preview_turn"] = run_chat(args, "preview", (
            f"在 FormaMill 里，把{target}加宽 5 厘米。只改这一个柜子。"
            "请读取当前文档、选择和尺寸，展示修改预览，等我确认。 "
            "Use the AdjustDimension action with target, field, value, unit and scope. "
            "If the nested schema is unclear, call command_schema for this action when available. Stop after the preview."
        ))
        for tool in ("documents", "selection", "summary"):
            require(any(results(calls, tool)), f"Preview chat did not successfully call {tool}")
        previews = list(results(calls, "preview"))
        require(len(previews) == 1, "Expected one successfully previewed proposal")
        preview = previews[0]
        command = preview["commands"][0]
        require(
            len(preview["commands"]) == 1 and command["action"] == "AdjustDimension"
            and command["target"] == args.instance and command["field"] == "width"
            and command.get("scope") == "instance" and um(command["value"], command["unit"]) == 50000,
            "The chat client did not produce the expected relative command",
        )
        require(preview["can_apply"] and preview["binding"] == binding(before), "Unexpected preview binding or blocked proposal")
        require(binding(read(client, "summary", doc)) == binding(before), "Preview changed the live document")
        report["proposal"] = {key: preview[key] for key in ("proposal", "digest", "commands", "after_revision")}
        save_report(args, report)

        operation = f"{args.backend}-test-{uuid4().hex}"
        request = {"proposal": preview["proposal"], "idempotency_key": operation}
        calls, report["apply_turn"] = run_chat(args, "apply", (
            "我已在 FormaMill 确认这个预览，请应用，然后读回当前工程和柜子尺寸。 "
            f"Call commit with exactly {compact(request)}. Once applied, call summary with {compact(doc)}."
        ))
        commits = list(results(calls, "commit"))
        require(len(commits) == 1, "Expected one successful commit receipt")
        applied = commits[0]
        require(applied["operation"] == operation and applied["application"] == "applied", "Commit did not apply")
        current = read(client, "summary", doc)
        expected[args.instance] += 50000
        require(current["revision"] == preview["after_revision"] and widths(current) == expected, "Unexpected live design after commit")
        require(any(binding(value) == binding(current) and widths(value) == expected for value in results(calls, "summary")),
                "The chat client did not read the applied revision and width")
        require(read(client, "review", doc)["revision"] == current["revision"], "Native geometry review did not match the applied revision")
        report["applied"] = {"operation": operation, **binding(current), "width_um": widths(current)[args.instance]}
        save_report(args, report)
        undo_acceptance(args, report, client, doc, widths(before))
    except (ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        report["status"] = "fail"
        report["failure"] = str(exc)
        raise
    finally:
        save_report(args, report)


def main(backend="codex", *, chat_runner=None):
    parser = argparse.ArgumentParser(description=f"Exercise a synthetic, paired FreeCAD document through {backend}.")
    parser.add_argument("--pairing", type=Path, required=True)
    parser.add_argument("--project", required=True, help="Expected synthetic project ID")
    parser.add_argument("--instance", required=True, help="Expected selected cabinet ID")
    parser.add_argument("--named-target", action="store_true", help="Ask for the named cabinet when viewport selection is unavailable")
    parser.add_argument("--width-um", type=int, required=True)
    parser.add_argument("--command", required=True, help="Absolute path to the worker Python or FormaMill MCP launcher")
    parser.add_argument("--script", help="Absolute path to start_agent_mcp.py when command is worker Python")
    parser.add_argument("--freecad-app", type=Path, help="Engine path for a packaged macOS launcher outside /Applications")
    parser.add_argument("--evidence", type=Path, required=True, help="A new directory for test results")
    parser.add_argument("--resume-undo", action="store_true", help="Retry the exact approved Undo for an existing applied receipt")
    parser.add_argument(f"--{backend}", default=backend)
    parser.add_argument("--model", help="Explicit model ID available to this account")
    parser.add_argument("--timeout", type=int, default=150, help="Seconds allowed per chat turn")
    args = parser.parse_args()
    args.backend = backend
    args.chat_runner = chat_runner
    args.evidence = args.evidence.resolve()
    if not args.resume_undo:
        args.evidence.mkdir(mode=0o700)
    try:
        acceptance(args)
    except (ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"{exc}\nEvidence: {args.evidence}\n")
    print(args.evidence / "result.json")


if __name__ == "__main__":
    main()
