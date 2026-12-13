from copy import deepcopy
from hashlib import sha256
import json
import sqlite3
import subprocess
import sys

import pytest

from formamill.domain import DesignError, digest
from formamill.fixtures import syn_box
from formamill.review import DEPENDENCIES, binding, require_machine_release, state
from formamill.storage import StorageError, check_resources, load, migrate_v0, save


def test_interrupted_write_keeps_last_commit(tmp_path):
    target = tmp_path / "Interrupted.fmill"
    p = syn_box()
    rev = save(target, p, expected_revision=None)
    code = ("import os,sqlite3,sys; db=sqlite3.connect(sys.argv[1]); db.execute('BEGIN IMMEDIATE'); "
            "db.execute('DELETE FROM project_heads'); os._exit(99)")
    assert subprocess.run([sys.executable, "-c", code, str(target)]).returncode == 99
    assert load(target) == (p, rev)


def test_autosave_and_recovery(tmp_path):
    target = tmp_path / "工程 test.fmill"
    p = syn_box()
    original = save(target, p, expected_revision=None)
    proposed = deepcopy(p)
    proposed["definitions"]["box"]["width"] = 700000
    auto = save(target, proposed, expected_revision=original, autosave=True)
    assert load(target) == (p, original)
    assert load(target, recovery=True) == (proposed, auto)
    save(target, proposed, expected_revision=original)
    with pytest.raises(StorageError, match="No autosave"):
        load(target, recovery=True)


def test_missing_resources_diagnosed(tmp_path):
    p = syn_box()
    p["resources"] = [{"file": "board.jpg", "sha256": sha256(b"board").hexdigest()},
                      {"file": "../escape.png", "sha256": "x"}]
    assert len(check_resources(p, tmp_path)) == 2
    (tmp_path / "board.jpg").write_bytes(b"board")
    assert check_resources(p, tmp_path) == [{"file": "../escape.png", "reason": "MISSING_OR_OUTSIDE_PROJECT"}]


def test_corrupt_storage_preserves_original(tmp_path):
    path = tmp_path / "broken.fmill"
    original = b"bad sqlite file"
    path.write_bytes(original)
    with pytest.raises(StorageError, match="corrupt"):
        load(path)
    assert path.read_bytes() == original


def test_legacy_migration_keeps_usable_backup(tmp_path):
    path = tmp_path / "legacy.fmill"
    p = syn_box()
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE project_state(payload TEXT)")
        db.execute("INSERT INTO project_state VALUES (?)", (json.dumps(p),))
    before = path.read_bytes()
    backup = migrate_v0(path)
    assert load(path) == (p, digest(p))
    with sqlite3.connect(backup) as db:
        assert json.loads(db.execute("SELECT payload FROM project_state").fetchone()[0]) == p
    assert backup.read_bytes() == before


def test_concurrent_revision_check(tmp_path):
    path = tmp_path / "conflict.fmill"
    p = syn_box()
    old = save(path, p, expected_revision=None)
    a, b = deepcopy(p), deepcopy(p)
    a["definitions"]["box"]["width"], b["definitions"]["box"]["width"] = 660000, 630000
    save(path, a, expected_revision=old)
    with pytest.raises(StorageError, match="changed on disk"):
        save(path, b, expected_revision=old)
    assert load(path)[0] == a


def test_test_only_state_and_fail_closed_release():
    p = syn_box()
    v = {k: "ref-v1" for k in DEPENDENCIES}
    key = binding(p, v)
    evidence = [{"record_id": n, "stage": n, "binding": key, "actor": "TEST_ONLY_FACTORY",
                 "test_only": True} for n in ("reviewed", "released")]
    assert state(p, v, [], test_mode=True)["stage"] == "draft"
    assert state(p, v, evidence[:1], test_mode=True)["stage"] == "reviewed"
    released = state(p, v, evidence, test_mode=True)
    assert released["stage"] == "released" and released["classification"] == "test/reference"
    assert not released["production_eligible"] and not released["machine_ready"]
    assert state(p, v, evidence)["stage"] == "draft"
    for dependency in DEPENDENCIES:
        v2 = {**v, dependency: "ref-v2"}
        new = state(p, v2, evidence, test_mode=True)
        assert new["stage"] == "draft" and new["stale_records"] == ["reviewed", "released"]
    with pytest.raises(DesignError, match="approved target"):
        require_machine_release(p)
