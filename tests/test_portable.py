"""Platform-independent checks for the portable desktop and its layout worker."""
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import ZipFile

import pytest

from formamill.domain import compile_project, encode
from formamill.fixtures import syn_box
from formamill.ui.make import layout_for
from tools import package_portable, release_metadata
from tools.verify_release_archives import verify_windows_modules

ROOT = Path(__file__).resolve().parents[1]


def test_worker_pipes_match_cli_and_leave_no_files(tmp_path):
    project = {**syn_box(), "label": "家具 – étagère"}
    payload = encode(project).encode("utf-8")
    command = [sys.executable, "-B", "-m", "formamill.ui.layout_worker"]
    piped = subprocess.run(command, input=payload, capture_output=True, check=True, cwd=ROOT)
    assert json.loads(piped.stdout) == layout_for(project, compile_project(project))
    source, target = tmp_path / "工程.json", tmp_path / "layout.json"
    source.write_bytes(payload)
    subprocess.run([*command, source, target], check=True, cwd=ROOT)
    assert target.read_bytes() == piped.stdout
    assert set(tmp_path.iterdir()) == {source, target}


def test_rejects_a_single_incompatible_native_dependency(tmp_path):
    header = b"MZ".ljust(60, b"\0") + (64).to_bytes(4, "little") + b"PE\0\0"
    path = tmp_path / "modules.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("site/test.cp311-win_amd64.pyd", header + b"\x64\x86")
        archive.writestr("site/lib/wrong.dll", header + b"\x4c\x01")
    with ZipFile(path) as archive, pytest.raises(AssertionError, match="wrong.dll"):
        verify_windows_modules(archive)


@pytest.mark.parametrize("platform", ["Windows-x64", "macOS-arm64"])
def test_wrong_upstream_is_rejected_before_staging(tmp_path, platform):
    source = tmp_path / "wrong"
    source.write_bytes(b"wrong input")
    out = tmp_path / "result"
    with pytest.raises(ValueError, match="FreeCAD 1.1.4"):
        package_portable.package(platform, source, out, allow_dirty=True)
    assert not out.exists()


@pytest.mark.parametrize("mode", ["windows", "macos"])
def test_portable_source_offer_describes_real_contents(mode):
    offer = release_metadata.source_offer(mode, {"source_commit": "1" * 40, "tree_clean": True},
                                          "test@example.test", portable=True)
    assert "Mitsuba 3.9.1" in offer and "portable" in offer and "Written offer" in offer
    assert release_metadata.PORTABLE_ENGINES[mode] in offer
    assert "metadata/blender-build-versions" not in offer and "{" not in offer


def test_both_launchers_keep_profile_local():
    scripts = ROOT / "desktop/packaging"
    launch = (scripts / "Launch-FormaMill.cmd").read_text(encoding="ascii")
    assert launch.index("%~dp0engine") < launch.index("%ProgramFiles%")
    assert 'if not exist "%FORMAMILL_WORKER%" set "FM_MISSING=1"' in launch
    assert 'DisableDelayedExpansion' in launch and 'PYTHONDONTWRITEBYTECODE=1' in launch
    low = (scripts / "Launch-Low-Space.cmd").read_text(encoding="ascii")
    assert "FORMAMILL_PREFERENCES_DIR" not in low and "LOCALAPPDATA" not in low
    assert r"TEMP=%FM_DATA%\Temp" in low and r"FORMAMILL_OUTPUT_DIR=%FM_DATA%\Outputs" in low
    assert 'FORMAMILL_NO_SHORTCUTS=1' in low
    assert 'FORMAMILL_LOW_SPACE=1' in low and '"%~dp0Launch-FormaMill.cmd"' in low


def test_diagnostic_allows_win10_x64_without_relaxing_release_gate():
    # Isolate the macro's platform check from its FreeCAD imports.
    tree = ast.parse((ROOT / "tools/offline_workflow.FCMacro").read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "check_windows"]
    namespace = {}
    exec(compile(tree, "offline_workflow.FCMacro", "exec"), namespace)
    check = namespace["check_windows"]

    def snapshot(build, arch=9, product=1):
        return {"os": {"ProductType": product, "BuildNumber": str(build)}, "processors": [{"Architecture": arch}],
                "active_adapters": [], "default_routes": []}

    for build in (17763, 19045, 22000, 26100):
        assert check(snapshot(build), False) == "adapters-disconnected"
    for invalid in (snapshot(17134), snapshot(19045, arch=0), snapshot(22000, product=3)):
        with pytest.raises(AssertionError):
            check(invalid, False)
    from tools.verify_s14 import verify_windows_isolation
    report = {"mode": "offline-workflow", "windows_offline_verified": True, "windows_network_isolation": "adapters-disconnected",
              "windows_before": snapshot(19045), "windows_after": snapshot(19045)}
    with pytest.raises(AssertionError):
        verify_windows_isolation(None, None, report)


@pytest.mark.skipif(os.name == "nt", reason="the Mac worker is a shell script")
def test_only_photos_use_the_python_that_may_run_generated_code(tmp_path):
    shutil.copy(ROOT / "desktop/packaging/macos-worker", tmp_path / "worker")
    for path, name in (("photo-python", "photo"), ("engine/bin/python", "engine")):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(f"#!/bin/sh\necho {name}\n")
        (tmp_path / path).chmod(0o755)

    def used(*args):
        return subprocess.run(["bash", tmp_path / "worker", *args], capture_output=True, text=True, check=True,
                              env={**os.environ, "FORMAMILL_RUNTIME": str(tmp_path / "engine")}).stdout.strip()

    assert used("-m", "formamill.render.share", "x") == used("-m", "formamill.render") == "photo"
    assert used("-m", "formamill.job") == used("start_agent_mcp.py") == used() == "engine"
    (tmp_path / "photo-python").unlink()                # a development build has no copy
    assert used("-m", "formamill.render.share") == "engine"


def test_the_mac_app_asks_for_the_system_its_numpy_was_built_for():
    from tools.stage_render_runtime import MACOS
    script = (ROOT / "tools/package_desktop.sh").read_text(encoding="utf-8")
    assert f"<key>LSMinimumSystemVersion</key><string>{MACOS}</string>" in script
