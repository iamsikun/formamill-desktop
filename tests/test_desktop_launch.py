"""Desktop launchers: macOS and Windows engine discovery, macOS install and menu-bar name, and the brand assets."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "desktop" / "packaging" / "macos-engine"
ASSETS = ROOT / "desktop" / "FormaMill" / "assets"


def _bash_exe():
    """A POSIX bash. On Windows `bash` on PATH is usually the WSL launcher (exit 127 without a distribution), so use
    the bash that ships with Git for Windows."""
    if sys.platform != "win32":
        return "bash"
    git = shutil.which("git")
    # git.exe sits in Git\cmd (cmd/PowerShell PATH) or Git\mingw64\bin (Git Bash PATH); bash.exe is in Git\bin.
    roots = Path(git).resolve().parents[:3] if git else ()
    candidate = next((r / "bin" / "bash.exe" for r in roots if (r / "bin" / "bash.exe").exists()), None)
    if candidate is None:
        pytest.skip("needs Git for Windows' bash.exe")
    return str(candidate)


def _bash(script, home, **env):
    full = {**{k: v for k, v in os.environ.items() if not k.startswith("FORMAMILL_")}, "HOME": str(home),
            "TMPDIR": str(home), **env}
    return subprocess.run([_bash_exe(), "-c", f'. "{ENGINE}"\n' + script], capture_output=True, text=True, env=full)


def _fake_engine(app, name="FreeCAD_1.1.4"):
    for tool in ("freecad", "python"):
        exe = app / "Contents" / "Resources" / "bin" / tool
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
    (app / "Contents" / "Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>'
        f"<key>CFBundleName</key><string>{name}</string></dict></plist>")
    return app


def test_launch_scripts_parse():
    for name in ("macos-launch", "macos-mcp", "macos-worker", "macos-engine"):
        subprocess.run([_bash_exe(), "-n", str(ROOT / "desktop" / "packaging" / name)], check=True)


@pytest.mark.skipif(sys.platform != "darwin", reason="uses macOS PlistBuddy")
def test_engine_discovery_prefers_override_then_formamill_copy(tmp_path):
    home = tmp_path / "home"
    own = _fake_engine(home / "Applications" / "FormaMill Engine" / "FreeCAD.app")
    other = _fake_engine(tmp_path / "Elsewhere" / "FreeCAD.app")
    wrong = _fake_engine(tmp_path / "Old" / "FreeCAD.app", name="FreeCAD_0.21")
    assert _bash("formamill_find_engine", home).stdout.strip() == str(own)
    assert _bash("formamill_find_engine", home, FORMAMILL_FREECAD_APP=str(other)).stdout.strip() == str(other)
    # a different FreeCAD version is never used, even when named explicitly
    assert _bash("formamill_find_engine", home, FORMAMILL_FREECAD_APP=str(wrong)).stdout.strip() == str(own)


@pytest.mark.skipif(sys.platform != "darwin", reason="uses macOS PlistBuddy")
def test_bundled_engine_wins_over_installed_ones(tmp_path):
    home = tmp_path / "home"
    _fake_engine(home / "Applications" / "FormaMill Engine" / "FreeCAD.app")
    resources = tmp_path / "FormaMill.app" / "Contents" / "Resources"
    resources.mkdir(parents=True)
    (resources / "find-engine").write_text(ENGINE.read_text())
    bundled = _fake_engine(tmp_path / "FormaMill.app" / "Contents" / "Helpers" / "FreeCAD.app")
    full = {**{k: v for k, v in os.environ.items() if not k.startswith("FORMAMILL_")}, "HOME": str(home)}
    found = subprocess.run(["bash", "-c", f'. "{resources / "find-engine"}"\nformamill_find_engine'],
                           capture_output=True, text=True, env=full).stdout.strip()
    assert Path(found).resolve() == bundled.resolve()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS launcher")
def test_reduced_engine_has_the_windows_folder_layout_and_wins(tmp_path):
    home = tmp_path / "home"
    installed = _fake_engine(home / "Applications" / "FormaMill Engine" / "FreeCAD.app")
    resources = tmp_path / "柜 (FM)" / "FormaMill.app" / "Contents" / "Resources"
    engine = resources / "engine"
    (engine / "bin").mkdir(parents=True)
    (resources / "find-engine").write_text(ENGINE.read_text())
    for tool in ("freecad", "python"):
        (engine / "bin" / tool).write_text("#!/bin/sh\n")
        (engine / "bin" / tool).chmod(0o755)

    def run(script):
        full = {**{k: v for k, v in os.environ.items() if not k.startswith("FORMAMILL_")}, "HOME": str(home)}
        return subprocess.run(["bash", "-c", f'. "{resources / "find-engine"}"\n{script}'],
                              capture_output=True, text=True, env=full).stdout.strip()

    (engine / "packages.txt").write_text("freecad      1.0.2     x\n")
    assert Path(run("formamill_find_engine")).resolve() == installed.resolve()      # another version is never used
    (engine / "packages.txt").write_text("freecad      1.1.4     x\n")
    assert Path(run("formamill_find_engine")).resolve() == engine.resolve()
    root = run('formamill_engine_root "$(formamill_find_engine)"')
    assert Path(root).resolve() == engine.resolve()
    assert run(f'formamill_engine_root "{installed}"') == str(installed / "Contents" / "Resources")


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS launcher: DMG install uses hdiutil and PlistBuddy")
def test_dmg_found_next_to_app_and_wrong_image_rejected(tmp_path):
    home = tmp_path / "home"
    folder = tmp_path / "FormaMill-0.1.0"
    folder.mkdir(parents=True)
    dmg = folder / "FreeCAD-1.1.4-macOS-arm64.dmg"
    dmg.write_bytes(b"not the engine")
    home.mkdir()
    assert _bash(f'formamill_find_dmg "{folder}"', home).stdout.strip() == str(dmg)
    result = _bash(f'formamill_alert() {{ echo "ALERT $1"; }}\nformamill_install_engine "{dmg}"; echo rc=$?', home)
    assert "ALERT This is not the FormaMill engine" in result.stdout and "rc=1" in result.stdout
    assert not (home / "Applications").exists()


def test_launcher_requires_engine_and_names_process_formamill():
    launch = (ROOT / "desktop" / "packaging" / "macos-launch").read_text()
    assert '. "$here/find-engine"' in launch and "formamill_require_engine" in launch
    assert 'ln -sfn "$host/bin/freecad" "$link_dir/FormaMill"' in launch
    assert "/Applications/FreeCAD.app" not in launch
    assert 'cp desktop/packaging/macos-engine "$base/find-engine"' in (ROOT / "tools" / "package_desktop.sh").read_text()


def test_brand_assets():
    with Image.open(ASSETS / "splash.png") as one, Image.open(ASSETS / "splash@2x.png") as two:
        assert one.size == (640, 380) and two.size == (1280, 760)
    icons = {p.stem for p in (ASSETS / "icons").glob("*.svg")}
    assert {"home", "new", "open", "save", "import", "insert", "edit", "bill", "export", "render", "assistant",
            "engineering", "language"} <= icons


def _windows_launcher_probe(folder):
    """Launch-FormaMill.cmd up to engine selection, then print the choice instead of starting FreeCAD."""
    text = (ROOT / "desktop" / "packaging" / "Launch-FormaMill.cmd").read_text()
    head = text.split("if not defined FORMAMILL_PREFERENCES_DIR", 1)[0]
    probe = head + "echo FREECAD=%FORMAMILL_FREECAD_PATH%\r\necho WORKER=%FORMAMILL_WORKER%\r\n"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "Launch-FormaMill.cmd").write_text(probe.replace("\r\n", "\n").replace("\n", "\r\n"), encoding="ascii")
    return folder / "Launch-FormaMill.cmd"


def _run_cmd(script, **env):
    full = {k: v for k, v in os.environ.items() if not k.upper().startswith("FORMAMILL_")}
    full.update(env)
    # /u makes cmd write UTF-16 to the pipe, so paths with Chinese characters survive the round trip
    return subprocess.run([os.environ.get("COMSPEC", "cmd.exe"), "/d", "/u", "/c", "call", str(script)],
                          capture_output=True, text=True, env=full, stdin=subprocess.DEVNULL, encoding="utf-16-le",
                          errors="replace")


def _fake_windows_engine(path):
    (path / "bin").mkdir(parents=True)
    (path / "FreeCAD.exe").write_bytes(b"")
    (path / "bin" / "python.exe").write_bytes(b"")
    return path


@pytest.mark.skipif(sys.platform != "win32", reason="runs the Windows launcher in cmd.exe")
def test_windows_launcher_prefers_the_bundled_engine(tmp_path):
    release = tmp_path / "Form Mill 工厂 (x86)"
    script = _windows_launcher_probe(release)
    engine = _fake_windows_engine(release / "engine")
    installed = _fake_windows_engine(tmp_path / "Elsewhere" / "FreeCAD 1.1")
    result = _run_cmd(script)
    assert f"FREECAD={engine}" in result.stdout and f"WORKER={engine / 'bin' / 'python.exe'}" in result.stdout
    # an explicit engine still wins, like FORMAMILL_FREECAD_APP on macOS
    result = _run_cmd(script, FORMAMILL_FREECAD_PATH=str(installed))
    assert f"FREECAD={installed}" in result.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="runs the Windows launcher in cmd.exe")
def test_windows_launcher_explains_a_missing_engine(tmp_path):
    # cmd.exe resets %ProgramFiles% itself, so the installed-FreeCAD fallback cannot be faked here.
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    if any((program_files / name / "bin" / "python.exe").exists() for name in ("FreeCAD 1.1", "FreeCAD 1.1.4")):
        pytest.skip("this PC has FreeCAD 1.1 installed, which the launcher falls back to")
    result = _run_cmd(_windows_launcher_probe(tmp_path / "release"))
    assert result.returncode == 1 and "Extract All" in result.stdout and "FREECAD=" not in result.stdout


def _windows_release_until_start(folder):
    """A fake release whose Launch-FormaMill.cmd runs everything up to starting FreeCAD, then prints STARTED."""
    text = (ROOT / "desktop" / "packaging" / "Launch-FormaMill.cmd").read_text()
    probe = text.split('start "FormaMill"', 1)[0] + "echo STARTED\n"
    folder.mkdir(parents=True)
    (folder / "Launch-FormaMill.cmd").write_text(probe.replace("\r\n", "\n").replace("\n", "\r\n"), encoding="ascii")
    _fake_windows_engine(folder / "engine")
    packaging = folder / "root" / "desktop" / "packaging"
    packaging.mkdir(parents=True)
    shutil.copy(ROOT / "desktop" / "packaging" / "make-shortcuts.ps1", packaging)
    (folder / "root" / "desktop" / "FormaMill" / "assets").mkdir(parents=True)
    with Image.open(ASSETS / "formamill.png") as mark:  # the .ico itself is generated at packaging time
        mark.save(folder / "root" / "desktop" / "FormaMill" / "assets" / "formamill.ico")
    return folder / "Launch-FormaMill.cmd"


def _shortcut_target(link):
    """Where a .lnk points, read back through the Windows shell (Unicode-safe)."""
    script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; $item = (New-Object -ComObject Shell.Application)"
              ".Namespace($env:FM_DIR).ParseName('FormaMill.lnk'); $item.GetLink.Path")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                         env={**os.environ, "FM_DIR": str(link.parent)}, check=True)
    return out.stdout.decode("utf-8").strip()


def _points_at(link, target):
    return _shortcut_target(link) == str(target)


@pytest.mark.skipif(sys.platform != "win32", reason="runs the Windows launcher and shell links")
def test_windows_first_start_adds_shortcuts_once(tmp_path):
    desktop, programs = tmp_path / "Desktop", tmp_path / "Programs"
    desktop.mkdir(), programs.mkdir()
    env = {"FORMAMILL_SHORTCUT_FOLDERS": f"{desktop};{programs}", "FORMAMILL_PREFERENCES_DIR": str(tmp_path / "prefs")}
    old = _windows_release_until_start(tmp_path / "FormaMill 0.1.0 工厂 (x86)")
    assert "STARTED" in _run_cmd(old, **env).stdout
    for folder in (desktop, programs):
        assert _points_at(folder / "FormaMill.lnk", old)
    # a shortcut the user deleted stays deleted
    (desktop / "FormaMill.lnk").unlink()
    assert "STARTED" in _run_cmd(old, **env).stdout
    assert not (desktop / "FormaMill.lnk").exists()
    # a newly extracted version re-points the shortcuts
    new = _windows_release_until_start(tmp_path / "FormaMill 0.2.0")
    _run_cmd(new, **env)
    assert all(_points_at(folder / "FormaMill.lnk", new) and not _points_at(folder / "FormaMill.lnk", old)
               for folder in (desktop, programs))


@pytest.mark.skipif(sys.platform != "win32", reason="runs the Windows launcher")
def test_windows_verification_runs_leave_the_desktop_alone(tmp_path):
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    script = _windows_release_until_start(tmp_path / "release")
    for flag in ("FORMAMILL_VERIFY_OFFLINE", "FORMAMILL_NO_SHORTCUTS"):
        result = _run_cmd(script, FORMAMILL_SHORTCUT_FOLDERS=str(desktop), FORMAMILL_PREFERENCES_DIR=str(tmp_path / "p"),
                          **{flag: "1"})
        assert "STARTED" in result.stdout and not any(desktop.iterdir())


@pytest.mark.skipif(sys.platform != "win32", reason="runs the Windows preview launcher")
def test_windows_render_trial_keeps_normal_profile_and_shortcuts_untouched(tmp_path):
    release = tmp_path / "FormaMill 试拍 (x64)"
    normal = _windows_release_until_start(release)
    trial = Path(shutil.copy(ROOT / "desktop" / "packaging" / "Try-FormaMill.cmd", release))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    data = tmp_path / "Local AppData"
    settings = tmp_path / "normal"
    with normal.open("a", encoding="ascii") as probe:
        probe.write("echo ENGINE=%FORMAMILL_FREECAD_PATH%\n")
    result = _run_cmd(trial, LOCALAPPDATA=str(data), FORMAMILL_PREFERENCES_DIR=str(settings),
                      FORMAMILL_FREECAD_PATH=str(tmp_path / "Elsewhere"), FORMAMILL_SHORTCUT_FOLDERS=str(desktop))
    assert result.returncode == 0 and "STARTED" in result.stdout
    assert f"ENGINE={release / 'engine'}" in result.stdout
    assert (data / "FormaMill-Render-Preview").is_dir() and not settings.exists()
    assert not any(desktop.iterdir()) and not (release / "root" / "shortcuts-created").exists()


def test_windows_package_ships_the_shortcut_script():
    package = (ROOT / "tools" / "package_desktop.sh").read_text()
    assert 'cp desktop/packaging/Try-FormaMill.cmd "$base/"' in package
    assert 'cp desktop/packaging/make-shortcuts.ps1 "$root/desktop/packaging/"' in package
    script = (ROOT / "desktop" / "packaging" / "make-shortcuts.ps1").read_bytes()
    assert script.isascii(), "Windows PowerShell 5.1 reads a BOM-less script as ANSI"


@pytest.mark.skipif(sys.platform != "win32", reason="uses cmd.exe and Windows path resolution")
def test_low_space_uses_sibling_storage_and_leaves_shortcuts_alone(tmp_path):
    release = tmp_path / "移动盘 (FM)" / "FM"
    normal = _windows_release_until_start(release)
    launcher = Path(shutil.copy(ROOT / "desktop" / "packaging" / "Launch-Low-Space.cmd", release))
    desktop = tmp_path / "Desktop"
    desktop.mkdir()
    with normal.open("a", encoding="ascii") as probe:
        probe.write("echo TEMP=%TEMP%\necho OUTPUTS=%FORMAMILL_OUTPUT_DIR%\necho LOW=%FORMAMILL_LOW_SPACE%\n")
    result = _run_cmd(launcher, FORMAMILL_SHORTCUT_FOLDERS=str(desktop),
                      FORMAMILL_PREFERENCES_DIR=str(tmp_path / "profile"))
    assert result.returncode == 0 and "STARTED" in result.stdout and "LOW=1" in result.stdout
    data = release.parent / "FormaMill-Data"
    for key, name in (("TEMP", "Temp"), ("OUTPUTS", "Outputs")):
        assert f"{key}={data / name}" in result.stdout and (data / name).is_dir()
    assert not any(desktop.iterdir()) and not (release / "root" / "shortcuts-created").exists()
