"""The Start list must stay cheap to refresh, without bypassing project integrity checks."""
from contextlib import closing
import os
import sqlite3
from xml.sax.saxutils import quoteattr
from zipfile import ZipFile

from formamill import storage
from formamill.domain import digest, encode
from formamill.fixtures import syn_box, syn_f01
from formamill.ui import projects


def test_portable_compiles_once_and_refreshes_display_fields(tmp_path, monkeypatch):
    path = tmp_path / "工程 test.fmill"
    p = syn_f01()
    revision = storage.save(path, p, expected_revision=None)
    calls = []
    compile_project = storage.compile_project

    def counted(project):
        calls.append(project["id"])
        return compile_project(project)

    monkeypatch.setattr(storage, "compile_project", counted)
    monkeypatch.setattr(projects, "compile_project", counted)
    first, = projects.rows([path], thumbnails=tmp_path)
    assert first["thumbnail"] is None and first["revision"] == revision[:6]
    first["cabinets"].clear()
    thumb = tmp_path / projects.thumbnail_name(path)
    thumb.touch()
    second, = projects.rows([path], "zh-Hans", stages={str(path): "make"}, thumbnails=tmp_path)
    assert calls == [p["id"]]
    assert second["stage"] == "生产" and second["status"].endswith("个问题")
    assert second["thumbnail"] == str(thumb) and second["cabinets"] == sorted(p["instances"])
    assert second["boards"] == len(compile_project(p)["parts"])
    changed = storage.save(path, syn_box(), expected_revision=revision)
    assert projects.rows([path])[0]["revision"] == changed[:6]


def test_portable_refresh_uses_committed_head_even_with_live_wal(tmp_path):
    path = tmp_path / "save.fmill"
    revision = storage.save(path, syn_box(), expected_revision=None)
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        assert projects.rows([path])[0]["revision"] == revision[:6]
        update = syn_f01()
        storage.save(path, update, expected_revision=revision, autosave=True)
        assert projects.rows([path])[0]["revision"] == revision[:6]
        saved = storage.save(path, update, expected_revision=revision)
        assert projects.rows([path])[0]["revision"] == saved[:6]
        db.execute("UPDATE project_snapshots SET payload='{}' WHERE revision=?", (saved,))
        db.commit()
        assert projects.rows([path])[0]["tone"] == "err"


def test_locked_preview_is_read_only_and_retried(tmp_path, monkeypatch):
    path = tmp_path / "busy.fmill"
    p = syn_box()
    revision = storage.save(path, p, expected_revision=None)
    connect = sqlite3.connect
    calls = []

    def track(database, **kwargs):
        calls.append((database.split("?")[-1], kwargs["timeout"]))
        return connect(database, **kwargs)

    with closing(connect(path)) as editor:
        editor.execute("BEGIN EXCLUSIVE")
        monkeypatch.setattr(sqlite3, "connect", track)
        assert projects.rows([path])[0]["tone"] == "err"
        editor.rollback()
        assert projects.rows([path])[0]["revision"] == revision[:6]
    assert calls == [("mode=ro", 0), ("mode=ro", 0)]
    assert storage.load(path) == (p, revision)
    assert calls[-1] == ("mode=rw", 3)


def test_replaced_file_and_transient_read_failure(tmp_path, monkeypatch):
    path = tmp_path / "recent.json"
    original, update = syn_box(), syn_box()
    update["label"] = "x" * len(original["label"])
    path.write_text(encode(original), encoding="utf-8")
    before = path.stat()
    read_any = projects.read_any
    calls = []

    def busy_once(path):
        calls.append(path)
        return None if len(calls) == 1 else read_any(path)

    monkeypatch.setattr(projects, "read_any", busy_once)
    assert projects.rows([path])[0]["tone"] == "err"
    assert projects.rows([path])[0]["label"] == original["label"]
    assert projects.rows([path])[0]["label"] == original["label"]
    assert len(calls) == 2
    replacement = path.with_suffix(".tmp")
    replacement.write_text(encode(update), encoding="utf-8")
    os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
    replacement.replace(path)
    assert projects.rows([path])[0]["label"] == update["label"]
    path.unlink()
    assert projects.rows([path]) == []


def test_native_stream_checks_the_whole_document(tmp_path, monkeypatch):
    path = tmp_path / "test.FCStd"
    bad = tmp_path / "truncated.FCStd"
    p = syn_box()
    prefix = (f'<Document><Property name="ProjectJSON"><String value={quoteattr(encode(p))}/></Property>'
              + '<Property name="Other"><String value="unrelated"/></Property>' * 3000)
    with ZipFile(path, "w") as archive:
        archive.writestr("Document.xml", prefix + "</Document>")
    with ZipFile(bad, "w") as archive:
        archive.writestr("Document.xml", prefix)

    def no_whole_file_read(*args, **kwargs):
        raise AssertionError("Start should stream native XML")

    monkeypatch.setattr(ZipFile, "read", no_whole_file_read)
    assert projects.rows([path])[0]["revision"] == digest(p)[:6]
    assert projects.rows([bad])[0]["tone"] == "err"
