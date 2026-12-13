"""Run the released FormaMill workflow on Windows after the operator disconnects networking."""
import argparse
from datetime import datetime
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from zipfile import ZipFile

INSTALLATION_RECORDS = ("installation.json", "first-launch.json", "first-workflow.json")


def now():
    return datetime.now().astimezone().isoformat()


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def require_disconnected():
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    query = """
    $ErrorActionPreference = 'Stop'
    @{
        adapters = @(Get-NetAdapter | Where-Object Status -eq 'Up').Count
        routes = @(Get-NetRoute | Where-Object DestinationPrefix -in '0.0.0.0/0','::/0').Count
    } | ConvertTo-Json -Compress
    """
    process = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", query],
                             capture_output=True, check=True, timeout=40)
    network = json.loads(process.stdout)
    if network["adapters"] or network["routes"]:
        raise ValueError(f"Windows reports {network['adapters']} active adapters and {network['routes']} default routes. "
                         "Disconnect networking before running this check.")


def wait_for_receipt(evidence):
    deadline = time.monotonic() + 20 * 60
    while time.monotonic() < deadline:
        reports = list(evidence.glob("*/offline-core-workflow.json"))
        if reports:
            path, = reports
            try:
                report = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                time.sleep(1)
                continue
            if report.get("finished_at"):
                if (report["workflow_status"] != "PASS" or not report["windows_offline_verified"]
                        or report["windows_network_isolation"] != "adapters-disconnected"):
                    raise ValueError(f"The offline workflow did not pass. See {path}")
                return path.parent, report
        time.sleep(2)
    raise TimeoutError(f"The workflow did not finish. Inspect the FreeCAD window and {evidence}.")


def remove_preview(preview):
    deadline = time.monotonic() + 30
    while True:
        try:
            shutil.rmtree(preview)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def run(args):
    if os.name != "nt":
        raise ValueError("This check runs on the Windows 11 workstation.")
    inputs = [args.archive, *args.skp,
              *(args.installation / name for name in INSTALLATION_RECORDS)]
    if args.freecad:
        inputs.append(args.freecad / "bin/python.exe")
    if not all(path.is_file() for path in inputs) or len(set(args.skp)) != 2:
        raise ValueError("Supply the archive, both original SKPs and the original installation records.")
    require_disconnected()
    replay_started = now()
    archive_hash = digest(args.archive)
    if archive_hash != args.sha256.lower():
        raise ValueError("The local archive SHA-256 does not match the published hash.")

    args.evidence.mkdir(parents=True)
    preview = args.evidence / ".test-install"
    with ZipFile(args.archive) as archive:
        archive.extractall(preview)
    for name in INSTALLATION_RECORDS:
        shutil.copyfile(args.installation / name, args.evidence / name)
    if not args.freecad and not (preview / "engine/bin/python.exe").is_file():
        raise ValueError("The archive has no bundled engine folder; pass --freecad for an installed FreeCAD 1.1.4.")
    logs = []
    if args.freecad:
        logs.append((args.freecad / "install.log", "freecad-installer.log"))
    for source, name in logs:
        if source.is_file():
            shutil.copyfile(source, args.evidence / name)

    preferences = preview / ".preferences"
    env = os.environ.copy()
    for name in ("ZOTERO_API_KEY", "FORMAMILL_VERIFY_CONNECTED_DIAGNOSTIC", "FORMAMILL_VERIFY_FIREWALL_GROUP"):
        env.pop(name, None)
    if args.freecad:
        env["FORMAMILL_FREECAD_PATH"] = str(args.freecad)
    else:
        env.pop("FORMAMILL_FREECAD_PATH", None)
    env.update(FORMAMILL_PREFERENCES_DIR=str(preferences), FORMAMILL_VERIFY_OUTPUT=str(args.evidence),
               FORMAMILL_VERIFY_SOURCES=json.dumps(list(map(str, args.skp))))
    write(args.evidence / "launch.json", {"archive_sha256": archive_hash, "archive_replay_started": replay_started,
                                        "launch_started": now(), "prior_prefs_present": preferences.exists()})
    subprocess.run([os.environ["COMSPEC"], "/d", "/c", "Run-Windows-Verification.cmd"], cwd=preview, env=env,
                   check=True, timeout=20)
    run_dir, report = wait_for_receipt(args.evidence)
    started = datetime.fromisoformat(report["started_at"])
    seconds = (started - datetime.fromisoformat(replay_started)).total_seconds() + report["steps"][0]["seconds"]
    if not 0 < seconds <= 600:
        raise ValueError(f"The sample opened in {seconds:.1f} seconds. The limit is 600 seconds.")
    native, = run_dir.glob("*.FCStd")
    portable, = run_dir.glob("*.fmill")
    projects = {path.name: digest(path) for path in (native, portable)}
    remove_preview(preview)
    if preview.exists() or any(digest(run_dir / name) != expected for name, expected in projects.items()):
        raise ValueError("Could not verify removal of the preview and retention of both projects.")
    run_dir.rename(args.evidence / "run")
    write(args.evidence / "removal.json", {"release_sha256": archive_hash, "preview_removed": True,
                                          "final_archive_to_sample_seconds": round(seconds, 3),
                                          "retained_project_sha256": projects, "companion_engines_retained": True})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "installation", "evidence"):
        parser.add_argument(f"--{name}", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--freecad", type=lambda value: Path(value).resolve(),
                        help="An installed FreeCAD 1.1.4 for archives without the bundled engine folder")
    parser.add_argument("--skp", nargs=2, type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Saved Windows workflow and removal receipts in {args.evidence}")


if __name__ == "__main__":
    main()
