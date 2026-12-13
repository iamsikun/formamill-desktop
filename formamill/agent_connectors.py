"""Write local client configuration for an explicitly selected pairing and launcher."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "desktop" / "connectors"


def _json(value):
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def _absolute(path):
    path = Path(path).expanduser()
    if not path.is_absolute():
        raise ValueError("Use absolute paths for the worker, script and pairing.")
    return str(path)


def launcher_spec(command, pairing, script=None, *, freecad_app=None):
    spec = {
        "version": 1, "command": _absolute(command), "pairing": _absolute(pairing),
        "script": _absolute(script) if script else None,
    }
    if not script and Path(command).name == "mcp" and sys.platform == "darwin" and freecad_app is None:
        runtime = Path(os.environ.get("FORMAMILL_RUNTIME", "."))
        freecad_app = os.environ.get("FORMAMILL_FREECAD_APP")
        if not freecad_app and runtime.is_absolute() and runtime.parts[-2:] == ("Contents", "Resources"):
            freecad_app = runtime.parent.parent
    if freecad_app:
        spec["freecad_app"] = _absolute(freecad_app)
    return spec


def stdio_entry(spec):
    args = ["--pairing", spec["pairing"]]
    if spec["script"]:
        args.insert(0, spec["script"])
    entry = {"command": spec["command"], "args": args}
    if spec.get("freecad_app"):
        entry["env"] = {"FORMAMILL_FREECAD_APP": spec["freecad_app"]}
    return entry


def codex_config(spec):
    entry = stdio_entry(spec)
    result = (
        "[mcp_servers.formamill]\n"
        f"command = {json.dumps(entry['command'], ensure_ascii=False)}\n"
        f"args = {json.dumps(entry['args'], ensure_ascii=False)}\n"
    )
    if entry.get("env"):
        result += "\n[mcp_servers.formamill.env]\n"
        result += f"FORMAMILL_FREECAD_APP = {json.dumps(entry['env']['FORMAMILL_FREECAD_APP'], ensure_ascii=False)}\n"
    return result


def write_client_bundle(destination, spec):
    """Create a new directory of install files. Existing client settings are not edited."""
    destination = Path(destination)
    destination.mkdir(mode=0o700)
    entry = stdio_entry(spec)
    (destination / "codex-mcp.toml").write_text(codex_config(spec), encoding="utf-8")
    (destination / "claude-launch.json").write_text(_json(spec), encoding="utf-8")
    (destination / "claude-code.json").write_text(
        _json({"mcpServers": {"formamill": {"type": "stdio", **entry}}}), encoding="utf-8",
    )

    portable = destination / "codex" / "formamill"
    shutil.copytree(RESOURCES / "formamill", portable)
    (portable / "mcp.json").write_text(_json({
        "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
        "mcpServers": {"formamill": {"type": "stdio", **entry}},
    }), encoding="utf-8")
    marketplace = portable.parent / ".agents" / "plugins"
    marketplace.mkdir(parents=True)
    (marketplace / "marketplace.json").write_text(_json({
        "name": "formamill-local", "interface": {"displayName": "FormaMill Local"},
        "plugins": [{"name": "formamill", "source": {"source": "local", "path": "./formamill"},
                     "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                     "category": "Productivity"}],
    }), encoding="utf-8")

    claude = destination / "claude-code" / "formamill"
    claude.mkdir(parents=True)
    (claude / ".claude-plugin").mkdir()
    (claude / ".claude-plugin" / "plugin.json").write_text(_json({
        "name": "formamill", "version": "0.1.0",
        "description": "Design and review the active FormaMill project.",
        "author": {"name": "FormaMill"},
        "license": "MIT",
    }), encoding="utf-8")
    shutil.copyfile(destination / "claude-code.json", claude / ".mcp.json")
    shutil.copyfile(portable / "README.md", claude / "README.md")
    shutil.copytree(portable / "skills", claude / "skills")

    gemini = destination / "gemini" / "formamill"
    gemini.mkdir(parents=True)
    (gemini / "gemini-extension.json").write_text(_json({
        "name": "formamill", "version": "0.1.0",
        "description": "Design and review the active FormaMill project.",
        "mcpServers": {"formamill": entry},
    }), encoding="utf-8")
    shutil.copytree(portable / "skills", gemini / "skills")

    mcpb = RESOURCES / "claude-desktop"
    with ZipFile(destination / "formamill.mcpb", "x", compression=ZIP_DEFLATED) as archive:
        for member in sorted(mcpb.rglob("*")):
            if member.is_file():
                archive.write(member, member.relative_to(mcpb).as_posix())
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description="Create local FormaMill client installation files")
    parser.add_argument("--command", required=True, help="Absolute path to the FormaMill MCP launcher or worker Python")
    parser.add_argument("--script", help="Absolute path to start_agent_mcp.py when using worker Python")
    parser.add_argument("--freecad-app", help="Absolute path to FreeCAD.app for a nonstandard macOS engine location")
    parser.add_argument("--pairing", required=True, help="Absolute path to the pairing created by FormaMill")
    parser.add_argument("--output", required=True, help="New directory for generated client installation files")
    args = parser.parse_args(argv)
    try:
        result = write_client_bundle(args.output, launcher_spec(
            args.command, args.pairing, args.script, freecad_app=args.freecad_app,
        ))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(result)


if __name__ == "__main__":
    main()
