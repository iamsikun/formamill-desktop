"""Release archives: no macOS metadata litter, built from a clean commit, carrying the GPL/LGPL source offer."""
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

import pytest

from tools import release_metadata
from tools.verify_release_archives import hygiene

COMMIT = "a" * 40


def _offer(commit=COMMIT, contact="source@example.test"):
    info = {"source_commit": commit, "tree_clean": True}
    return release_metadata.source_offer("macos", info, contact)


def _zip(tmp_path, *, extra=(), info=None, offer=None):
    path = tmp_path / "a.zip"
    with ZipFile(path, "w") as z:
        z.writestr("metadata/build-info.json", json.dumps(info or {"source_commit": COMMIT, "tree_clean": True}))
        z.writestr("SOURCE-OFFER.txt", _offer() if offer is None else offer)
        z.writestr("FormaMill.app/Contents/MacOS/FormaMill", "#!/bin/bash\n")
        for name in extra:
            z.writestr(name, "x")
    return ZipFile(path)


def test_clean_archive_passes(tmp_path):
    assert hygiene(_zip(tmp_path), commit=COMMIT)["source_commit"] == COMMIT


@pytest.mark.parametrize("name", ["._START-HERE.txt", "FormaMill.app/Contents/._Info.plist",
                                  "__MACOSX/x", "site/.DS_Store"])
def test_macos_metadata_rejected(tmp_path, name):
    with pytest.raises(AssertionError, match="macOS metadata"):
        hygiene(_zip(tmp_path, extra=[name]))


def test_dirty_or_wrong_commit_rejected(tmp_path):
    dirty = _zip(tmp_path, info={"source_commit": COMMIT, "tree_clean": False})
    with pytest.raises(AssertionError, match="uncommitted"):
        hygiene(dirty)
    assert hygiene(dirty, allow_dirty=True)["tree_clean"] is False
    with pytest.raises(AssertionError, match="different commit"):
        hygiene(_zip(tmp_path), commit="b" * 40)


def test_source_offer_required_and_complete(tmp_path):
    with pytest.raises(AssertionError, match="contact"):
        hygiene(_zip(tmp_path, offer=_offer(contact="")))
    with pytest.raises(AssertionError, match="source offer lacks"):
        hygiene(_zip(tmp_path, offer=_offer().replace("Written offer", "")))
    with pytest.raises(KeyError):
        path = tmp_path / "b.zip"
        with ZipFile(path, "w") as z:
            z.writestr("metadata/build-info.json", json.dumps({"source_commit": COMMIT, "tree_clean": True}))
        hygiene(ZipFile(path))


def test_offer_names_installers_and_stamp_matches_head(tmp_path):
    for mode, installers in release_metadata.INSTALLERS.items():
        text = release_metadata.source_offer(mode, {"source_commit": COMMIT, "tree_clean": False}, "x@example.test")
        assert all(name in text for name in installers) and "uncommitted" in text and "{" not in text
    info = release_metadata.build_info()
    head = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    assert info["source_commit"] == head and len(info["uv_lock_sha256"]) == 64


def test_packaging_scripts_refuse_dirty_trees_and_strip_metadata():
    release = Path("tools/package_agent_release.sh").read_text()
    assert "git status --porcelain" in release and "exit 3" in release
    assemble = Path("tools/assemble_desktop_previews.sh").read_text()
    # macOS ships as a disk image (keeps the bundled engine's signature attributes), Windows as a clean zip
    assert "hdiutil create" in assemble and "-format ULFO" in assemble and "ditto -c -k" not in assemble
    assert "-x '*/.DS_Store' '.DS_Store' '*/._*' '._*'" in assemble
    assert "xattr -cr" in Path("tools/package_desktop.sh").read_text()


def test_windows_engine_pin_matches_between_staged_folder_and_zip(tmp_path):
    """stage_windows_engine pins the unpacked folder; verify_release_archives recomputes the same digest from the zip."""
    from tools import stage_windows_engine
    from tools.verify_release_archives import windows_engine_tree
    engine = tmp_path / "stage" / "engine"
    (engine / "bin").mkdir(parents=True)
    (engine / "FreeCAD.exe").write_bytes(b"launcher")
    (engine / "bin" / "python.exe").write_bytes(b"python")
    staged = stage_windows_engine.tree_digest(stage_windows_engine.folder_entries(engine))
    with ZipFile(tmp_path / "w.zip", "w") as z:
        z.writestr("engine/", "")
        z.writestr("engine/bin/python.exe", b"python")
        z.writestr("engine/FreeCAD.exe", b"launcher")
        z.writestr("Launch-FormaMill.cmd", "@echo off\n")
    with ZipFile(tmp_path / "w.zip") as z:
        assert windows_engine_tree(z) == staged and staged[0] == 2
    with ZipFile(tmp_path / "w.zip", "a") as z:
        z.writestr("engine/bin/extra.dll", b"x")
    with ZipFile(tmp_path / "w.zip") as z:
        assert windows_engine_tree(z) != staged


def test_windows_release_bundles_the_engine_instead_of_the_installer():
    package = Path("tools/package_desktop.sh").read_text()
    assert "tools.stage_windows_engine" in package and "FORMAMILL_ENGINE_7Z" in package and "rsync -a" not in package
    assemble = Path("tools/assemble_desktop_previews.sh").read_text()
    assert 'cp "$freecad_win"' not in assemble
    from tools import stage_windows_engine, verify_release_archives
    assert stage_windows_engine.ARCHIVE_SHA256 in assemble
    assert not any("FreeCAD" in name for name in verify_release_archives.ENGINES["Windows-x64"])
    assert "engine folder" in release_metadata.INSTALLERS["windows"][1]
