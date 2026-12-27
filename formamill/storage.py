"""Local transactional project storage and explicit autosave recovery."""
from __future__ import annotations

from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path
import sqlite3
import shutil

from .domain import DesignError, compile_project, digest, encode

STORE_SCHEMA = 1
CREATE_SNAPSHOTS = """
    CREATE TABLE IF NOT EXISTS project_snapshots (
        revision TEXT PRIMARY KEY,
        payload TEXT NOT NULL
    )
"""
CREATE_HEADS = """
    CREATE TABLE IF NOT EXISTS project_heads (
        name TEXT PRIMARY KEY CHECK (name IN ('saved', 'autosave')),
        revision TEXT NOT NULL REFERENCES project_snapshots(revision),
        base_revision TEXT
    )
"""


class StorageError(DesignError):
    pass


def _connect(path, *, create=False, preview=False):
    path = Path(path).resolve()
    try:
        if not create and not path.is_file():
            raise StorageError(f"Missing project file: {path.name}")
        mode = "ro" if preview else "rwc" if create else "rw"
        uri = f"{path.as_uri()}?mode={mode}"
        # A busy project may be skipped during a Start refresh. Normal opens still allow SQLite recovery.
        db = sqlite3.connect(uri, uri=True, timeout=0 if preview else 3, isolation_level=None)
    except sqlite3.Error as exc:
        if create:
            raise StorageError(f"Cannot write project: {path.name} (check that the folder can be written to)") from exc
        raise StorageError(f"Cannot open project: {path.name}") from exc
    return db


def initialize(path):
    path = Path(path)
    if path.exists():
        with closing(_connect(path)) as db:
            try:
                _schema(db)
            except sqlite3.Error as exc:
                raise StorageError("Project storage is busy or unreadable. The last committed snapshot "
                                   "remains on disk.") from exc
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect(path, create=True)) as db:
        try:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] not in (0, STORE_SCHEMA):
                raise StorageError("Unsupported storage schema.")
            db.execute(CREATE_SNAPSHOTS)
            db.execute(CREATE_HEADS)
            db.execute("PRAGMA user_version = 1")
            db.commit()
        except sqlite3.Error as exc:
            raise StorageError("Could not initialize project storage.") from exc


def _schema(db):
    if db.execute("PRAGMA user_version").fetchone()[0] != STORE_SCHEMA:
        raise StorageError("Unsupported storage schema. Preserve the original and use an explicit migration.")
    db.execute("PRAGMA foreign_keys = ON")


def _head(db, name):
    return db.execute("SELECT revision, base_revision FROM project_heads WHERE name=?", (name,)).fetchone()


def save(path, p, *, expected_revision, autosave=False):
    compile_project(p)
    initialize(path)
    revision = digest(p)
    with closing(_connect(path)) as db:
        try:
            _schema(db)
            db.execute("BEGIN IMMEDIATE")
            current = _head(db, "saved")
            prior = current[0] if current else None
            if prior != expected_revision:
                raise StorageError("Project changed on disk. Reopen before saving.")
            name = "autosave" if autosave else "saved"
            db.execute("INSERT OR IGNORE INTO project_snapshots VALUES (?, ?)", (revision, encode(p)))
            db.execute("INSERT OR REPLACE INTO project_heads VALUES (?, ?, ?)", (name, revision, prior))
            if not autosave:
                db.execute("DELETE FROM project_heads WHERE name='autosave'")
            db.commit()
        except sqlite3.Error as exc:
            raise StorageError("Save failed. The last committed snapshot remains on disk.") from exc
    return revision


def load(path, *, recovery=False):
    p, compiled = load_compiled(path, recovery=recovery)
    return p, compiled["revision"]


def load_compiled(path, *, recovery=False, preview=False):
    """Return both the integrity-checked snapshot and the compilation used to validate it."""
    with closing(_connect(path, preview=preview)) as db:
        try:
            _schema(db)
            name = "autosave" if recovery else "saved"
            head = _head(db, name)
            if head is None:
                raise StorageError(f"No {name} revision exists.")
            if recovery:
                current = _head(db, "saved")
                if head[1] != (current[0] if current else None):
                    raise StorageError("Autosave belongs to an older saved revision.")
            row = db.execute("SELECT payload FROM project_snapshots WHERE revision=?", (head[0],)).fetchone()
            if not row:
                raise StorageError("Stored revision is missing.")
            p = json.loads(row[0])
            if digest(p) != head[0]:
                raise StorageError("Stored revision failed its integrity check.")
            compiled = compile_project(p)
        except (sqlite3.Error, json.JSONDecodeError, KeyError, TypeError) as exc:
            raise StorageError("Project storage is corrupt. Restore a known copy.") from exc
    return p, compiled


def check_resources(project, base):
    """Check only declared relative assets. Never follow paths outside the project."""
    base = Path(base).resolve()
    missing = []
    for entry in project.get("resources", []):
        target = (base / entry["file"]).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            missing.append({"file": entry["file"], "reason": "MISSING_OR_OUTSIDE_PROJECT"})
            continue
        with target.open("rb") as stream:
            actual = file_digest(stream, "sha256").hexdigest()
        if actual != entry["sha256"]:
            missing.append({"file": entry["file"], "reason": "CHECKSUM_MISMATCH"})
    return missing


def migrate_v0(path):
    """Migrate a legacy single-state database after preserving a byte-verifiable backup."""
    path = Path(path)
    backup = path.with_suffix(path.suffix + ".v0.bak")
    if backup.exists():
        raise StorageError("Migration backup already exists. Preserve it before retrying.")
    try:
        with closing(_connect(path)) as source, closing(_connect(path)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            if writer.execute("PRAGMA user_version").fetchone()[0] != 0:
                raise StorageError("Expected a v0 project for this migration.")
            rows = writer.execute("SELECT payload FROM project_state").fetchall()
            if len(rows) != 1:
                raise StorageError("Expected exactly one legacy project state.")
            p = json.loads(rows[0][0])
            compile_project(p)
            if writer.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                with closing(_connect(backup, create=True)) as copy:
                    source.backup(copy)
            else:
                shutil.copyfile(path, backup)
            with closing(_connect(backup)) as copy:
                if copy.execute("SELECT payload FROM project_state").fetchall() != rows:
                    raise StorageError("Backup verification failed.")
            revision = digest(p)
            writer.execute(CREATE_SNAPSHOTS)
            writer.execute(CREATE_HEADS)
            writer.execute("INSERT INTO project_snapshots VALUES (?, ?)", (revision, encode(p)))
            writer.execute("INSERT INTO project_heads VALUES ('saved', ?, NULL)", (revision,))
            writer.execute("DROP TABLE project_state")
            writer.execute("PRAGMA user_version = 1")
            writer.commit()
    except (sqlite3.Error, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise StorageError("Legacy migration failed. The original transaction was rolled back.") from exc
    return backup
