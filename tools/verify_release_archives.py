"""Verify both preview archives and their pinned upstream companions."""
import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from zipfile import ZipFile

from tools import stage_windows_engine as windows_engine
from tools.stage_render_runtime import VERSIONS as RENDER_DEPS, keep

ARCHIVES = {"macOS-arm64": "FormaMill-0.1.0-macOS-arm64-preview.dmg",
            "Windows-x64": "FormaMill-0.1.0-Windows-x64-preview.zip"}
# FreeCAD 1.1.4 is bundled unmodified inside FormaMill.app on macOS. Its signature seal (CodeResources) is
# pinned: together with `codesign --verify --deep --strict` it proves every engine file is the upstream one.
BUNDLED_ENGINE = "FormaMill.app/Contents/Helpers/FreeCAD.app"
BUNDLED_ENGINE_SEAL = "3556b8dd471d90fab63689a1ace9db31852d1ac7d190ee053df889afe311e6b9"
# On Windows the official FreeCAD 1.1.4 portable build is unpacked into engine/; every file is pinned.
WINDOWS_ENGINE = windows_engine.ENGINE + "/"
# Volume bookkeeping that macOS itself creates on a disk image; not shipped content.
VOLUME_SYSTEM = (".fseventsd/", ".Trashes", ".Spotlight-V100/", ".TemporaryItems/")
# Both engines now ship inside the package. No companion installers are required.
ENGINES = {name: {} for name in ARCHIVES}


class Folder:
    """Read a mounted disk image through the same small interface as ZipFile."""

    def __init__(self, root):
        self.root = Path(root)

    def namelist(self):
        names = []
        for folder, dirs, files in os.walk(self.root):
            rel = Path(folder).relative_to(self.root)
            for name in files + [d for d in dirs if (Path(folder) / d).is_symlink()]:
                names.append((rel / name).as_posix())
        return [n for n in names if not n.startswith(VOLUME_SYSTEM)]

    def read(self, name):
        return (self.root / name).read_bytes()

    def open(self, name):
        return (self.root / name).open("rb")


@contextmanager
def mounted(image):
    mount = tempfile.mkdtemp(prefix="formamill-verify-")
    subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-quiet", "-mountpoint", mount,
                    str(image)], check=True)
    try:
        yield Folder(mount)
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", mount], check=False)
        try:
            os.rmdir(mount)
        except OSError:
            pass


def hygiene(archive, *, allow_dirty=False, commit=None):
    """Release hygiene shared by both platforms: no Finder/AppleDouble litter, a build stamp from a clean
    commit, and the source offer for the bundled FreeCAD engine."""
    paths = archive.namelist()
    litter = [x for x in paths if x.startswith("__MACOSX/") or any(
        part.startswith("._") or part == ".DS_Store" for part in PurePosixPath(x).parts)]
    assert not litter, f"macOS metadata in archive: {litter[:5]}"
    info = json.loads(archive.read("metadata/build-info.json"))
    assert re.fullmatch(r"[0-9a-f]{40}", info["source_commit"]), "build stamp has no source commit"
    assert info["tree_clean"] or allow_dirty, "archive was built from uncommitted code"
    assert commit is None or info["source_commit"] == commit, "archive was built from a different commit"
    offer = archive.read("SOURCE-OFFER.txt").decode("utf-8")
    for needle in ("Mitsuba 3.9.1", "FreeCAD 1.1.4",
                   "4fd3bf320d9566a27e60069fc8387448aaa3a094", "Written offer", info["source_commit"]):
        assert needle in offer, f"source offer lacks {needle}"
    contact = offer.split("Ask:", 1)[1].splitlines()[0].strip()
    assert contact and "{" not in offer, "source offer has no contact or an unfilled field"
    return info


def windows_engine_tree(archive):
    """File count and tree digest of engine/ in the Windows zip, comparable with stage_windows_engine's pin."""
    entries = []
    for item in archive.infolist():
        if item.filename.startswith(WINDOWS_ENGINE) and not item.is_dir():
            with archive.open(item) as stream:
                entries.append((item.filename[len(WINDOWS_ENGINE):], file_digest(stream, "sha256").hexdigest()))
    return windows_engine.tree_digest(entries)


def verify(base, platform, *, assistant=False, allow_dirty=False, commit=None):
    path = base / ARCHIVES[platform]
    with (mounted(path) if path.suffix == ".dmg" else ZipFile(path)) as archive:
        paths = set(archive.namelist())
        assert not any(x.startswith("raw/") or "fixtures/private/" in x for x in paths)
        info = hygiene(archive, allow_dirty=allow_dirty, commit=commit)
        for name, digest in ENGINES[platform].items():
            with archive.open(name) as stream:
                assert file_digest(stream, "sha256").hexdigest() == digest
        manifest = json.loads(archive.read("metadata/python-sbom.cdx.json"))
        assert manifest["bomFormat"] == "CycloneDX"
        assert {"numpy", "ezdxf", "reportlab", "openskp", "qrcode"} <= {item["name"].lower() for item in manifest["components"]}
        assert not any(x.lower().startswith("blender-") or x.endswith("/render_blender.py") for x in paths)
        versions = {item["name"].lower(): item["version"] for item in manifest["components"]}
        for name, version in RENDER_DEPS.items():
            assert versions.get(name) == version, f"Missing or wrong version of {name}"
        # The FormaMill interface (ADR-003) ships with every archive: tokens, the window shell and its icon set.
        root = "FormaMill.app/Contents/Resources/" if platform == "macOS-arm64" else ""
        repo = Path(__file__).resolve().parents[1]
        for name in ("render_view", "render_widgets", "render_quick", "render_session", "render_background",
                     "render_online"):
            local = f"formamill/ui/views/{name}.py"
            entry = root + "root/" + local
            assert entry in paths and archive.read(entry) == (repo / local).read_bytes(), entry
        assert root + "root/docs/rendering.md" in paths
        assert root + "root/formamill/render_phrases.py" in paths
        assert {root + "root/docs/licenses/OIDN-" + f for f in ("LICENSE.txt", "THIRD-PARTY.txt")} <= paths
        render = Path(__file__).resolve().parents[1] / "formamill" / "render"
        for original in [*render.glob("*.py"), *(render / "assets").glob("*")]:
            if original.is_file():
                entry = root + "root/formamill/render/" + original.relative_to(render).as_posix()
                assert entry in paths and sha256(archive.read(entry)).digest() == sha256(original.read_bytes()).digest(), entry
        assert {root + f for f in ("root/formamill/ui/tokens.py", "root/formamill/ui/views/shell.py",
                                   "root/formamill/ui/views/app.py", "root/desktop/FormaMill/assets/icons/ui/select.svg")} <= paths, \
            "the FormaMill interface is missing from the archive"
        if platform == "macOS-arm64":
            assert "FormaMill.app/Contents/MacOS/FormaMill" in paths
            assert "Applications" in paths, "drag-to-install shortcut missing"
            assert any(x.endswith(".cpython-311-darwin.so") for x in paths)
            seal = sha256(archive.read(BUNDLED_ENGINE + "/Contents/_CodeSignature/CodeResources")).hexdigest()
            assert seal == BUNDLED_ENGINE_SEAL, "bundled FreeCAD is not the pinned 1.1.4 build"
            app = archive.root / "FormaMill.app"
            subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
            team = subprocess.run(["codesign", "-dv", str(archive.root / BUNDLED_ENGINE)], capture_output=True,
                                  text=True).stderr
            assert "TeamIdentifier=289DJRF23X" in team, "bundled FreeCAD lost its FreeCAD project signature"
        else:
            runtime = json.loads(archive.read("metadata/renderer-runtime.json"))
            assert runtime["versions"] == RENDER_DEPS
            assert runtime["runtime_bytes"] == sum(f["bytes"] for f in runtime["files"].values())
            assert runtime["runtime_bytes"] > 0 and runtime["excluded_bytes"] > 0
            assert not any(p.startswith("site/") and not keep(p[5:]) and not p.endswith("/") for p in paths)
            for name, item in runtime["files"].items():
                with archive.open("site/" + name) as stream:
                    assert file_digest(stream, "sha256").hexdigest() == item["sha256"], name
            assert {"Launch-FormaMill.cmd", "Run-Windows-Verification.cmd", "root/tools/offline_workflow.FCMacro",
                    "root/desktop/packaging/make-shortcuts.ps1", "root/desktop/FormaMill/assets/formamill.ico"} <= paths
            assert any(x.endswith(".cp311-win_amd64.pyd") for x in paths)
            assert not any(x.lower().startswith("freecad-") and x.lower().endswith(".exe") for x in paths), \
                "the Windows archive still ships a FreeCAD installer"
            tree = windows_engine_tree(archive)
            assert tree == (windows_engine.ENGINE_FILES, windows_engine.ENGINE_TREE_SHA256), \
                f"bundled FreeCAD is not the pinned 1.1.4 portable build: {tree}"
        if assistant:
            root = "FormaMill.app/Contents/Resources/" if platform == "macOS-arm64" else ""
            assert {root + file for file in (
                "root/tools/start_agent_mcp.py", "root/formamill/agent_service.py", "root/formamill/assistant_dock.py",
                "root/desktop/connectors/ui/preview.html", "root/desktop/connectors/claude-desktop/manifest.json",
                "root/docs/agent-quickstart.md", "site/mcp-2.3.0.dist-info/METADATA",
            )} <= paths
            assert any(item["name"].lower() == "mcp" and item["version"] == "2.3.0" for item in manifest["components"])
            if platform == "macOS-arm64":
                assert root + "mcp" in paths
        if isinstance(archive, ZipFile):
            assert archive.testzip() is None
    with path.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    return {"platform": platform, "file": path.name, "bytes": path.stat().st_size, "sha256": digest,
            "python_components": len(manifest["components"]), "companion_engine_digests": ENGINES[platform],
            "archive_crc": "pass",
            "bundled_engine": BUNDLED_ENGINE if platform == "macOS-arm64" else WINDOWS_ENGINE,
            "source_commit": info["source_commit"], "tree_clean": info["tree_clean"], "macos_metadata_files": 0,
            "source_offer": "SOURCE-OFFER.txt"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("--assistant", action="store_true", help="Require the Design Assistant and bundled MCP resources")
    parser.add_argument("--allow-dirty", action="store_true", help="Accept a development build from uncommitted code")
    parser.add_argument("--commit", help="Require archives built from exactly this commit")
    parser.add_argument("--platform", choices=ENGINES, action="append",
                        help="Verify only this archive (repeatable); the macOS image needs a Mac")
    args = parser.parse_args()
    result = [verify(args.release, platform, assistant=args.assistant, allow_dirty=args.allow_dirty,
                     commit=args.commit) for platform in args.platform or ENGINES]
    (args.release / "archive-readback.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
