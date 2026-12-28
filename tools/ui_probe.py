"""Run a probe macro in the FreeCAD engine against this checkout (ROADMAP G7).

The engine is launched the way the packaged app launches it (desktop/packaging/macos-launch on macOS,
Launch-FormaMill.cmd on Windows), but -P and -M point at this worktree and the preferences folder is a fresh,
isolated one. The probe writes screenshots and JSON to FORMAMILL_UI_PROBE_OUT and quits the app.

    uv run --frozen python -m tools.ui_probe tools/ui_probes/ui_matrix.FCMacro audit/evidence/ui/UI1
    uv run --frozen python -m tools.ui_probe <probe> <out> --engine "C:\\FormaMill\\engine"   (Windows)

``--engine`` is a FreeCAD.app bundle or a packaged engine folder (macOS) or a FreeCAD install folder containing bin\\FreeCAD.exe (Windows). On
macOS it defaults to the engine bundled in the newest packaged FormaMill.app under artifacts/release. Extra
``KEY=VALUE`` arguments after ``--env`` are passed to the probe through the environment.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def find_engine(explicit=None):
    if explicit:
        return Path(explicit).resolve()
    if os.environ.get("FORMAMILL_FREECAD_APP"):
        return Path(os.environ["FORMAMILL_FREECAD_APP"])
    if sys.platform == "darwin":
        apps = "artifacts/release/*/macos/FormaMill.app/Contents/"
        bundles = sorted([*ROOT.glob(apps + "Helpers/FreeCAD.app"), *ROOT.glob(apps + "Resources/engine")],
                         key=lambda p: p.stat().st_mtime, reverse=True)
        if bundles:
            return bundles[0]
    raise SystemExit("No engine found; pass --engine.")


def command(engine, probe, pref):
    brand = ROOT / "desktop" / "FormaMill" / "assets"
    env = dict(os.environ)
    if sys.platform == "darwin":
        host = engine / "Contents" / "Resources" if (engine / "Contents").is_dir() else engine
        exe = host / "bin" / "freecad"
        env.update(PYTHONHOME=str(host), PYTHONPATH=str(host / "lib"), FORMAMILL_RUNTIME=str(host))
        link = pref / "bin" / "FormaMill"
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(exe)
        exe = link
        icon = brand / "formamill.png"
    else:
        exe = engine / "bin" / "FreeCAD.exe"
        if not exe.exists():
            exe = engine / "FreeCAD.exe"
        env["FORMAMILL_WORKER"] = str(engine / "bin" / "python.exe")
        icon = brand / "formamill.ico"
    if not exe.exists():
        raise SystemExit(f"Engine executable missing: {exe}")
    args = [str(exe), "--user-cfg", str(pref / "user.cfg"), "--system-cfg", str(pref / "system.cfg"),
            "--set-config", "Application=FormaMill", "ExeName=FormaMill", "StartWorkbench=FormaMillWorkbench",
            f"AppIcon={icon}", f"SplashScreen={brand / 'splash.png'}", f"AboutImage={brand / 'splash.png'}",
            "-P", str(ROOT), "-M", str(ROOT / "desktop" / "FormaMill"),
            str(ROOT / "desktop" / "packaging" / "start.FCMacro"), str(probe)]
    return args, env


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("probe")
    parser.add_argument("out")
    parser.add_argument("--engine")
    parser.add_argument("--preferences", help="Reuse a preferences folder instead of a fresh one.")
    parser.add_argument("--env", nargs="*", default=[], help="KEY=VALUE pairs for the probe.")
    parser.add_argument("--timeout", type=int, default=900)
    a = parser.parse_args(argv)
    if not Path(a.probe).is_file():
        # Otherwise the engine starts with nothing to run and its window stays open until the timeout.
        raise SystemExit(f"Probe macro not found: {a.probe}")
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    pref = Path(a.preferences or tempfile.mkdtemp(prefix="formamill-ui-probe-")).resolve()
    pref.mkdir(parents=True, exist_ok=True)
    args, env = command(find_engine(a.engine), Path(a.probe).resolve(), pref)
    env.update(FORMAMILL_PREFERENCES_DIR=str(pref), FORMAMILL_UI_PROBE_OUT=str(out), FORMAMILL_ROOT=str(ROOT),
               PYTHONDONTWRITEBYTECODE="1")
    for pair in a.env:
        key, _, value = pair.partition("=")
        env[key] = value
    with open(out / "engine.log", "w", encoding="utf-8", errors="replace") as log:
        try:
            code = subprocess.run(args, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=a.timeout).returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
        log.write(f"\nengine exit {code}; preferences {pref}\n")
        sealed = True
        if sys.platform == "darwin":
            # A probe must leave the signed engine untouched (no __pycache__ inside the bundle).
            engine = find_engine(a.engine)
            sealed = subprocess.run(["codesign", "--verify", "--deep", "--strict", str(engine)],
                                    capture_output=True).returncode == 0
            log.write(f"engine signature after probe: {'valid' if sealed else 'BROKEN'}\n")
    # Python errors the engine printed (tracebacks, and FreeCAD's "file.py(line)<class '...'>" lines from callbacks).
    import re
    text = (out / "engine.log").read_text(encoding="utf-8", errors="replace")
    errors = text.count("Traceback (most recent call last)") + len(re.findall(r"\.py\(\d+\)<class '", text))
    with open(out / "engine.log", "a", encoding="utf-8") as log:
        log.write(f"python errors in engine log: {errors}\n")
    print(f"engine exit {code}; signature {'valid' if sealed else 'BROKEN'}; python errors {errors}; evidence in {out}")
    return 0 if code == 0 and sealed and errors == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
