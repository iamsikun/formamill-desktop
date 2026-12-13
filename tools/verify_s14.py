"""Read back the actual dual-platform installation and offline workflow receipts."""
import argparse
from datetime import datetime
from hashlib import file_digest
import json
from ntpath import normcase
from pathlib import Path

from formamill.native_file import read_native_project
from formamill.domain import digest as data_digest
from formamill.storage import load
from tools.verify_job import verify as verify_job

STEPS = ["cold-start", "native-edit", "reopen", "export", "skp-import", "skp-import", "render"]


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify_windows_isolation(path, launch, report):
    assert report["windows_offline_verified"] and report["mode"] == "offline-workflow"
    isolation = report["windows_network_isolation"]
    snapshots = [report[snap] for snap in ("windows_before", "windows_after")]
    for info in snapshots:
        assert info["os"]["ProductType"] == 1 and int(info["os"]["BuildNumber"]) >= 22000
        assert info["processors"] and all(cpu["Architecture"] == 9 for cpu in info["processors"])
    if isolation == "adapters-disconnected":
        assert all(not info["active_adapters"] and not info["default_routes"] for info in snapshots)
        return isolation

    assert isolation == "application-firewall"
    guard = read(path / "firewall-guard.json")
    assert launch["independent_control_tcp"] and launch["worker_connect_ex"] == 10013
    assert guard["group"] == launch["firewall_group"] and guard["rules_remaining"] == 0 and guard["state"] == "CLEANED_UP"
    assert datetime.fromisoformat(guard["activated_at"]) <= datetime.fromisoformat(report["started_at"])
    assert datetime.fromisoformat(report["finished_at"]) <= datetime.fromisoformat(guard["finished_at"])
    blocked_programs = {normcase(program) for program in guard["programs"]}
    required = {"freecad.exe", "python.exe"}
    if report["steps"][-1].get("engine") != "Mitsuba":
        required.add("blender.exe")  # historical receipts
    assert required <= {program.rsplit("\\", 1)[-1] for program in blocked_programs}
    for info in snapshots:
        assert len(info["firewall_profiles"]) == 3 and all(profile["Enabled"] for profile in info["firewall_profiles"])
        rules = {(normcase(rule["program"]), rule["direction"]) for rule in info["firewall_rules"]
                 if (rule["action"], rule["enabled"], rule["profile"]) == ("Block", "True", "Any")}
        assert {(program, direction) for program in blocked_programs for direction in ("Inbound", "Outbound")} <= rules
    return isolation


def sample_seconds(origin, report):
    start = datetime.fromisoformat(report["started_at"])
    return (start - datetime.fromisoformat(origin)).total_seconds() + report["steps"][0]["seconds"]


def windows_timing(path, receipt, report):
    launch = read(path / "launch.json")
    setup = read(path / "installation.json")
    first_launch = read(path / "first-launch.json")
    first_workflow = read(path / "first-workflow.json")
    assert not setup["initial_preferences_present"] and not launch["prior_prefs_present"]
    assert not first_launch["prior_prefs_present"] and first_workflow["steps"][0]["name"] == "cold-start"
    initial_seconds = sample_seconds(first_launch["archive_arrived"], first_workflow)
    assert abs(initial_seconds - setup["first_sample_seconds_from_download"]) < 0.01
    installed = {entry["DisplayVersion"] for entry in setup.get("registry_products", [])}
    if report["steps"][-1].get("engine") == "Mitsuba":
        assert setup.get("freecad_bundled") or (setup["freecad_installer_exit"] == 0 and "1.1.4" in installed)
        assert first_workflow["steps"][-1]["engine"] == "Mitsuba"
    elif setup.get("freecad_bundled"):
        assert setup["blender_installer_exit"] == 0 and "4.5.4" in installed
    else:
        assert setup["freecad_installer_exit"] == setup["blender_installer_exit"] == 0
        assert {"1.1.4", "4.5.4"} <= installed
    assert launch["archive_sha256"] == receipt["release_sha256"]
    origin = launch.get("archive_replay_started") or launch["archive_arrived"]
    final_seconds = sample_seconds(origin, report)
    assert abs(final_seconds - receipt["final_archive_to_sample_seconds"]) < 0.01
    return initial_seconds, final_seconds, verify_windows_isolation(path, launch, report)


def verify_run(path, platform, source_hashes, archive_hash):
    run = path / "run"
    report = read(run / "offline-core-workflow.json")
    receipt = read(path / ("removal.json" if platform == "windows" else "installation-and-removal.json"))
    assert receipt["release_sha256"] == archive_hash
    assert receipt["preview_removed"] and report["workflow_status"] == "PASS"
    assert report["freecad"][:3] == ["1", "1", "4"]
    assert [step["name"] for step in report["steps"]] == STEPS
    assert all((run / step["screenshot"]).is_file() for step in report["steps"])
    assert {step["source"]: step["sha256"] for step in report["steps"] if step["name"] == "skp-import"} == source_hashes
    assert len(receipt["retained_project_sha256"]) == 2
    for file, digest in receipt["retained_project_sha256"].items():
        assert sha(run / file) == digest
    portable, = run.glob("*.fmill")
    native, = run.glob("*.FCStd")
    project, revision = load(portable)
    assert project["definitions"]["box"]["width"] == 700000 and read_native_project(native) == (project, revision)
    job, = run.glob("*.zip")
    assert sha(job) == report["steps"][3]["sha256"]
    job_readback = verify_job(job)
    assert job_readback["revision"] == revision and job_readback["native_project"] and job_readback["labels_decoded"] == 5
    render_folder = run / "Render 验证"
    render = read(render_folder / "render-manifest.json")
    assert render["revision"] == revision and render["dimensions"] == [1920, 1080] and len(render["views"]) == 3
    if report["steps"][-1].get("engine") == "Mitsuba":
        assert render["engine"] == "Mitsuba" and render["engine_version"] == "3.9.1"
        assert render["settings_sha256"] == data_digest(read(render_folder / "settings.json"))
        assert all(sha(render_folder / view["preview"]) == view["preview_sha256"] for view in render["views"].values())
    else:
        assert render["engine"] == "Blender Cycles" and render["engine_version"].startswith("4.5.4")
        assert sha(render_folder / "scene.blend") == render["scene_sha256"]
    assert all(sha(render_folder / view["file"]) == view["sha256"] for view in render["views"].values())
    if platform == "windows":
        install_seconds, final_seconds, isolation = windows_timing(path, receipt, report)
    else:
        assert report["machine"] == "arm64" and not receipt["prior_preferences_present"]
        isolation = receipt["isolation"]
        assert isolation == "sandbox-exec deny network*"
        install_seconds = final_seconds = receipt["seconds_from_available_archive_to_sample"]
    assert 0 < install_seconds <= 600 and 0 < final_seconds <= 600
    (path / "reference-job-independent-readback.json").write_text(json.dumps(job_readback, indent=2) + "\n")
    return {"release_sha256": archive_hash, "first_sample_seconds_from_download": round(install_seconds, 3),
            "final_archive_to_sample_seconds": round(final_seconds, 3), "offline_isolation": isolation,
            "source_imports": len(source_hashes), "boards": job_readback["labels_decoded"],
            "render_views": len(render["views"]), "revision": revision,
            "preview_removed": True, "retained_projects": len(receipt["retained_project_sha256"]),
            "actual_workflow_seconds": round((datetime.fromisoformat(report["finished_at"]) -
                                               datetime.fromisoformat(report["started_at"])).total_seconds(), 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("raw", type=Path)
    args = parser.parse_args()
    root = args.release / "s14"
    hashes = {file: digest for digest, file in (line.split() for line in (args.release / "SHA256SUMS").read_text().splitlines())}
    source_hashes = {path.name: sha(path) for path in args.raw.glob("*.skp")}
    assert len(source_hashes) == 2
    results = {}
    for name, platform in (("windows", "Windows-x64"), ("macos", "macOS-arm64")):
        archive = args.release / f"FormaMill-0.1.0-{platform}-preview.{'dmg' if name == 'macos' else 'zip'}"
        digest = sha(archive)
        assert hashes[archive.name] == digest
        results[name] = verify_run(root / name, name, source_hashes, digest)
    output = json.dumps(results, indent=2) + "\n"
    (root / "verified-platforms.json").write_text(output)
    print(output, end="")


if __name__ == "__main__":
    main()
