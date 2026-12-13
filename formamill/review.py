"""Derive reference review state and invalidate evidence when its inputs change."""
from __future__ import annotations

from .domain import DesignError, compile_project, digest

DEPENDENCIES = ("compiler", "rules", "materials", "hardware", "adapter", "machine_profile")


def binding(project, versions):
    if set(versions) != set(DEPENDENCIES) or any(not isinstance(v, str) or not v for v in versions.values()):
        raise DesignError("Every evidence dependency requires an explicit version.")
    return digest({"manufacturing_digest": compile_project(project)["manufacturing_digest"], "versions": versions})


def state(project, versions, records, *, test_mode=False):
    """Reference test transitions are isolated from production release."""
    expected = binding(project, versions)
    synthetic_test = test_mode and project["id"].startswith("SYN_") and project["classification"] == "reference"
    valid = []
    stale = []
    for row in records:
        if row.get("binding") != expected:
            stale.append(row.get("record_id"))
        elif synthetic_test and row.get("test_only") is True and row.get("actor") == "TEST_ONLY_FACTORY":
            valid.append(row.get("stage"))
    stage = "draft"
    if valid and valid[0] == "reviewed":
        stage = "reviewed"
        if valid[1:] == ["released"]:
            stage = "released"
    return {"binding": expected, "stage": stage, "stale_records": stale,
            "classification": "test/reference" if synthetic_test else project["classification"],
            "production_eligible": False, "machine_ready": False}


def require_machine_release(project):
    compile_project(project)
    raise DesignError("Machine release requires an approved target adapter and factory evidence.")
