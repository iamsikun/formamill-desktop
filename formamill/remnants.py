"""Remnant (余料) inventory: offcuts kept for later jobs. Lengths are integer micrometres.

The store is a local SQLite file with the same race rules as project storage: every change is one ``BEGIN IMMEDIATE``
transaction, and history is append-only. A remnant moves ``available -> reserved -> consumed`` (or back from reserved
to available). A reservation names the job revision that holds it, so two planners cannot take the same offcut.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3

from .domain import DesignError, identifier, integer

SCHEMA = 1
STATES = {"available", "reserved", "consumed", "scrapped"}
CREATE = (
    """CREATE TABLE IF NOT EXISTS remnants (
        remnant_id TEXT PRIMARY KEY,
        material TEXT NOT NULL,
        thickness INTEGER NOT NULL CHECK (thickness > 0),
        width INTEGER NOT NULL CHECK (width > 0),
        height INTEGER NOT NULL CHECK (height > 0),
        grain_axis TEXT NOT NULL CHECK (grain_axis IN ('x', 'y', 'none')),
        origin TEXT NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('available', 'reserved', 'consumed', 'scrapped')),
        holder TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS remnant_events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        remnant_id TEXT NOT NULL REFERENCES remnants(remnant_id),
        event TEXT NOT NULL,
        holder TEXT,
        note TEXT
    )""",
)


class RemnantError(DesignError):
    pass


def _open(path):
    path = Path(path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        db = sqlite3.connect(f"{path.as_uri()}?mode=rwc", uri=True, timeout=5, isolation_level=None)
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, SCHEMA):
            raise RemnantError("Unsupported remnant store schema.")
        for statement in CREATE:
            db.execute(statement)
        db.execute(f"PRAGMA user_version = {SCHEMA}")
        db.execute("COMMIT")
    except sqlite3.Error as exc:
        raise RemnantError(f"Cannot open remnant store {path.name}.") from exc
    return db


def _row(r):
    keys = ("remnant_id", "material", "thickness", "width", "height", "grain_axis", "origin", "state", "holder")
    return dict(zip(keys, r))


def add(path, remnant_id, material, thickness, width, height, grain_axis="none", *, origin):
    """Record a new available offcut. ``origin`` names where it came from (a sheet in a job, or an import)."""
    identifier(remnant_id)
    identifier(material)
    for label, value in (("thickness", thickness), ("width", width), ("height", height)):
        integer(value, f"Remnant {label}", 1, 10_000_000)
    if grain_axis not in {"x", "y", "none"}:
        raise RemnantError("Remnant grain axis must be x, y or none.")
    with closing(_open(path)) as db:
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO remnants VALUES (?, ?, ?, ?, ?, ?, ?, 'available', NULL)",
                       (remnant_id, material, thickness, width, height, grain_axis, str(origin)))
            db.execute("INSERT INTO remnant_events (remnant_id, event, holder, note) VALUES (?, 'added', NULL, ?)",
                       (remnant_id, str(origin)))
            db.execute("COMMIT")
        except sqlite3.IntegrityError as exc:
            db.execute("ROLLBACK")
            raise RemnantError(f"Remnant {remnant_id} already exists.") from exc


def available(path, material=None, thickness=None):
    """Available remnants, optionally filtered, smallest area first (use small offcuts before large ones)."""
    with closing(_open(path)) as db:
        rows = [_row(r) for r in db.execute("SELECT * FROM remnants WHERE state='available'")]
    rows = [r for r in rows if (material is None or r["material"] == material)
            and (thickness is None or r["thickness"] == thickness)]
    return sorted(rows, key=lambda r: (r["width"] * r["height"], r["remnant_id"]))


def get(path, remnant_id):
    with closing(_open(path)) as db:
        row = db.execute("SELECT * FROM remnants WHERE remnant_id=?", (remnant_id,)).fetchone()
    if row is None:
        raise RemnantError(f"Unknown remnant {remnant_id}.")
    return _row(row)


def _move(path, remnant_ids, holder, allowed_from, to, event):
    with closing(_open(path)) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            for rid in remnant_ids:
                row = db.execute("SELECT state, holder FROM remnants WHERE remnant_id=?", (rid,)).fetchone()
                if row is None:
                    raise RemnantError(f"Unknown remnant {rid}.")
                state, current = row
                if state not in allowed_from or (state == "reserved" and current != holder):
                    raise RemnantError(f"Remnant {rid} is {state}" + (f" by {current}" if current else "") + ".")
                db.execute("UPDATE remnants SET state=?, holder=? WHERE remnant_id=?",
                           (to, holder if to == "reserved" or to == "consumed" else None, rid))
                db.execute("INSERT INTO remnant_events (remnant_id, event, holder) VALUES (?, ?, ?)",
                           (rid, event, holder))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise


def reserve(path, remnant_ids, holder):
    """Reserve all of the given remnants for ``holder`` (a job revision) or none of them."""
    _move(path, remnant_ids, holder, {"available"}, "reserved", "reserved")


def release(path, remnant_ids, holder):
    _move(path, remnant_ids, holder, {"reserved"}, "available", "released")


def consume(path, remnant_ids, holder):
    _move(path, remnant_ids, holder, {"reserved"}, "consumed", "consumed")


def history(path, remnant_id=None):
    with closing(_open(path)) as db:
        rows = db.execute("SELECT seq, remnant_id, event, holder, note FROM remnant_events ORDER BY seq").fetchall()
    return [dict(zip(("seq", "remnant_id", "event", "holder", "note"), r)) for r in rows
            if remnant_id is None or r[1] == remnant_id]
