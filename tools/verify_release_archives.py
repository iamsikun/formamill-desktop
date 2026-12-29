"""Verify the desktop preview or portable archives, their runtime files and pinned FreeCAD engines."""
import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tempfile
from zipfile import ZipFile

from tools import release_metadata, slim_package, stage_windows_engine as windows_engine
from tools.stage_render_runtime import VERSIONS as RENDER_DEPS, keep

MAC_ROOT = "FormaMill.app/Contents/Resources/"
ARCHIVES = {"macOS-arm64": "FormaMill-0.1.0-macOS-arm64-preview.dmg",
            "Windows-x64": "FormaMill-0.1.0-Windows-x64-preview.zip"}
PORTABLE = {key: name.replace("-preview.", "-portable.") for key, name in ARCHIVES.items()}
PORTABLE_INPUTS = {
    "macOS-arm64": "071343b4abb70492b75c973f41eaf1d2528f9b9c7ea018d22a4f46ae14d27ac0",
    "Windows-x64": windows_engine.ARCHIVE_SHA256,
}
# A full macOS build bundles FreeCAD 1.1.4 unmodified inside FormaMill.app. Its signature seal (CodeResources) is
# pinned: together with `codesign --verify --deep --strict` it proves every engine file is the upstream one.
BUNDLED_ENGINE = "FormaMill.app/Contents/Helpers/FreeCAD.app"
BUNDLED_ENGINE_SEAL = "3556b8dd471d90fab63689a1ace9db31852d1ac7d190ee053df889afe311e6b9"
# On Windows the official FreeCAD 1.1.4 portable build is unpacked into engine/; every file is pinned.
WINDOWS_ENGINE = windows_engine.ENGINE + "/"
# Volume bookkeeping that macOS itself creates on a disk image; not shipped content.
VOLUME_SYSTEM = (".fseventsd/", ".Trashes", ".Spotlight-V100/", ".TemporaryItems/")
# DLLs that Windows 10 1809 and later provide. Anything else the engine loads must ship with it.
SYSTEM_DLLS = frozenset("""
    advapi32 api-ms-win-core-path-l1-1-0 api-ms-win-core-winrt-l1-1-0 api-ms-win-core-winrt-string-l1-1-0
    api-ms-win-shcore-scaling-l1-1-1 authz bcrypt comdlg32 crypt32 d3d11 d3d12 d3d9 dbghelp dnsapi dwmapi dwrite dxgi
    gdi32 hid imagehlp imm32 iphlpapi kernel32 mpr ncrypt netapi32 ole32 oleaut32 opengl32 psapi rpcrt4 secur32 setupapi
    shell32 shlwapi uiautomationcore user32 userenv uxtheme version winhttp winmm ws2_32 wsock32 wtsapi32
""".split())
SYSTEM_DLLS = frozenset(name + ".dll" for name in SYSTEM_DLLS) | {"winspool.drv"}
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

    def is_link(self, name):
        return (self.root / name).is_symlink()


@contextmanager
def mounted(image):
    mount = tempfile.mkdtemp(prefix="formamill-verify-")
    try:
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-quiet", "-mountpoint", mount,
                        str(image)], check=True)
        try:
            yield Folder(mount)
        finally:
            if subprocess.run(["hdiutil", "detach", "-quiet", mount]).returncode:
                subprocess.run(["hdiutil", "detach", "-quiet", "-force", mount], check=True)
    finally:
        if os.path.isdir(mount) and not os.path.ismount(mount):
            os.rmdir(mount)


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


def verify_slim_package(archive):
    """The reduced engine holds only upstream binaries, every library they load, and compiled Python code."""
    record = json.loads(archive.read("metadata/slim-package.json"))
    paths = {name for name in archive.namelist() if not name.endswith("/")}
    macos = any(name.startswith(MAC_ROOT) for name in paths)
    layout = slim_package.MACOS if macos else slim_package.WINDOWS
    if macos:
        links = {name.removeprefix(MAC_ROOT) for name in paths if archive.is_link(name)}
        paths = {name.removeprefix(MAC_ROOT) for name in paths if name.startswith(MAC_ROOT)}
        read = lambda name: archive.open(MAC_ROOT + name)
    else:
        links, read = set(), archive.open
    lower = {PurePosixPath(name).name.lower() for name in paths if name.startswith("engine/")}
    for part in ("engine", "site"):
        expected = {f"{part}/{name}": digest for name, digest in record[part]["native_files"].items()}
        shipped = {n for n in paths - links if n.startswith(part + "/") and layout.is_native(n[len(part) + 1:])}
        assert shipped == set(expected), f"native files differ from the record: {sorted(shipped ^ set(expected))[:5]}"
        for name, digest in expected.items():
            with read(name) as stream:
                assert file_digest(stream, "sha256").hexdigest() == digest, name
    system = set(record["engine"]["system_libraries"])
    if macos:
        missing = {name for name in system if not slim_package.is_macos_library(name)}
    else:
        absent = system & lower
        assert not absent, f"DLLs recorded as part of Windows are in the engine: {sorted(absent)}"
        missing = system - SYSTEM_DLLS
    assert not missing, f"Libraries neither shipped nor part of {'macOS' if macos else 'Windows 10'}: {sorted(missing)}"
    sources = [n for n in paths if n.endswith(".py") and n.startswith(("engine/", "site/"))
               and PurePosixPath(n).name not in {"Init.py", "InitGui.py"}
               and not (n.startswith("site/") and n.split("/")[1] in slim_package.KEEP_SOURCE)]
    assert not sources, f"uncompiled Python code: {sources[:5]}"
    assert {"engine/" + layout.archive, "site/" + slim_package.PURE} <= paths
    for mod in record["engine"]["workbenches"]:
        assert any(n.startswith(f"engine/Mod/{mod}/") for n in paths), mod
    offer = archive.read("SOURCE-OFFER.txt").decode("utf-8")
    engine = release_metadata.REDUCED_ENGINE[release_metadata.INSTALLERS["macos" if macos else "windows"][1]]
    assert engine in offer and all(text in offer for text in release_metadata.REDUCED_NOTICE.values()), \
        "the source offer does not say the engine is reduced"
    return record


def verify_windows_modules(archive):
    """Check the target of every native wheel, including DLLs without Python ABI tags."""
    modules = []
    for name in archive.namelist():
        if not name.startswith("site/"):
            continue
        assert not name.lower().endswith((".so", ".dylib")), f"non-Windows library: {name}"
        if name.lower().endswith((".pyd", ".dll")):
            with archive.open(name) as stream:
                header = stream.read(65536)
            assert header.startswith(b"MZ") and len(header) >= 64, f"invalid Windows module: {name}"
            offset = struct.unpack_from("<I", header, 0x3C)[0]
            assert header[offset:offset+6] == b"PE\0\0\x64\x86", f"expected x64 PE module: {name}"
            modules.append(name)
    assert any(name.endswith(".cp311-win_amd64.pyd") for name in modules), "missing Python 3.11 Windows extensions"


def verify_freecad_signatures(files):
    """Every native engine file still carries the FreeCAD project's own valid signature."""
    subprocess.run(["codesign", "--verify", "--strict", *map(str, files)], check=True)
    shown = subprocess.run(["codesign", "-dv", *map(str, files)], capture_output=True, text=True, check=True).stderr
    assert shown.count("TeamIdentifier=289DJRF23X") == len(files), "an engine file lost its FreeCAD project signature"


def verify_macos_helpers(app):
    """Start the packaged Python helpers from the read-only image: the assistant connection, exports and the renderer."""
    folder = app / "Contents/Resources"
    env = {"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin"}
    subprocess.run([str(folder / "mcp"), "--help"], check=True, env=env, stdout=subprocess.DEVNULL, timeout=120)
    if (folder / "engine").is_dir():
        code = ("import formamill.job, formamill.skp_preview, mitsuba, pyoidn, manifold3d; "
                "mitsuba.set_variant('scalar_rgb'); pyoidn.Device()")
        subprocess.run([str(folder / "worker"), "-c", code], check=True, timeout=120,
                       env={**env, "FORMAMILL_RUNTIME": str(folder / "engine")})
        # A sky makes Mitsuba write machine code for itself. The photo worker must be allowed to.
        with tempfile.TemporaryDirectory() as temporary:
            subprocess.run([str(folder / "worker"), "-m", "formamill.render.device"], check=True, timeout=120,
                           cwd=temporary, env={**env, "FORMAMILL_RUNTIME": str(folder / "engine")})


def verify(base, platform, *, assistant=False, allow_dirty=False, commit=None, portable=False):
    if not __debug__:
        raise RuntimeError("Archive checks require Python assertions.")
    path = base / (PORTABLE if portable else ARCHIVES)[platform]
    with (mounted(path) if path.suffix == ".dmg" else ZipFile(path)) as archive:
        paths = set(archive.namelist())
        assert not any(x.startswith("raw/") or "fixtures/private/" in x for x in paths)
        info = hygiene(archive, allow_dirty=allow_dirty, commit=commit)
        if portable:
            assert info["distribution"] == "portable"
            assert "portable package" in archive.read("SOURCE-OFFER.txt").decode("utf-8")
            assert not any(name.lower().endswith((".dmg", ".msi", ".7z")) for name in paths), \
                "unexpected installer in portable package"
            binaries = json.loads(archive.read("metadata/upstream-inventory.json"))["upstream_binaries"]
            assert [b["sha256"] for b in binaries] == [PORTABLE_INPUTS[platform]]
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
        if portable:
            for local in ("LICENSE", "THIRD_PARTY_NOTICES.md", "docs/licenses/OIDN-LICENSE.txt",
                          "docs/licenses/OIDN-THIRD-PARTY.txt"):
                assert archive.read(root + "root/" + local) == (repo / local).read_bytes(), local
        render = Path(__file__).resolve().parents[1] / "formamill" / "render"
        for original in [*render.rglob("*.py"), *render.rglob("*.html"), *render.rglob("*.js"), *(render / "assets").glob("*")]:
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
            app = archive.root / "FormaMill.app"
            subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
            if "metadata/slim-package.json" in paths:
                record = verify_slim_package(archive)
                signed = [archive.root / MAC_ROOT / "engine" / name for name in record["engine"]["native_files"]]
            else:
                seal = sha256(archive.read(BUNDLED_ENGINE + "/Contents/_CodeSignature/CodeResources")).hexdigest()
                assert seal == BUNDLED_ENGINE_SEAL, "bundled FreeCAD is not the pinned 1.1.4 build"
                signed = [archive.root / BUNDLED_ENGINE]
            verify_freecad_signatures(signed)
            verify_macos_helpers(app)
        site = root + "site/"
        runtime = json.loads(archive.read("metadata/renderer-runtime.json"))
        assert runtime["versions"] == RENDER_DEPS
        assert runtime["runtime_bytes"] == sum(f["bytes"] for f in runtime["files"].values())
        assert runtime["runtime_bytes"] > 0 and runtime["excluded_bytes"] > 0
        extra = [p for p in paths if p.startswith(site) and not keep(p[len(site):]) and not p.endswith("/")]
        assert not extra, f"renderer files outside the selection: {extra[:5]}"
        for name, item in runtime["files"].items():
            with archive.open(site + name) as stream:
                assert file_digest(stream, "sha256").hexdigest() == item["sha256"], name
        assert versions["numpy"] == "2.3.5", "Windows and macOS ship one NumPy, which older CPUs also run"
        if platform == "Windows-x64":
            assert {"Launch-FormaMill.cmd", "Run-Windows-Verification.cmd", "root/tools/offline_workflow.FCMacro",
                    "root/desktop/packaging/make-shortcuts.ps1", "root/desktop/FormaMill/assets/formamill.ico"} <= paths
            verify_windows_modules(archive)
            if portable:
                assert len(archive.namelist()) == len({name.casefold() for name in paths}), "duplicate Windows path"
                assert {"Launch-Low-Space.cmd", "engine/bin/freecad.exe", "engine/bin/python.exe",
                        "site/numpy-2.3.5.dist-info/METADATA"} <= paths
                assert max(map(len, paths)) <= 210, "paths too long for a short Windows install folder"
            assert not any(x.lower().startswith("freecad-") and x.lower().endswith(".exe") for x in paths), \
                "the Windows archive still ships a FreeCAD installer"
            slim = verify_slim_package(archive) if "metadata/slim-package.json" in paths else None
            tree = windows_engine_tree(archive) if slim is None else (windows_engine.ENGINE_FILES, windows_engine.ENGINE_TREE_SHA256)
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
            "bundled_engine": WINDOWS_ENGINE if platform == "Windows-x64" else
                              BUNDLED_ENGINE if any(p.startswith(BUNDLED_ENGINE) for p in paths) else MAC_ROOT + "engine",
            "source_commit": info["source_commit"], "tree_clean": info["tree_clean"], "macos_metadata_files": 0,
            "source_offer": "SOURCE-OFFER.txt"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument("--portable", action="store_true", help="Verify the portable build instead of the preview")
    parser.add_argument("--assistant", action="store_true", help="Require the Design Assistant and bundled MCP resources")
    parser.add_argument("--allow-dirty", action="store_true", help="Accept a development build from uncommitted code")
    parser.add_argument("--commit", help="Require archives built from exactly this commit")
    parser.add_argument("--platform", choices=ENGINES, action="append",
                        help="Verify only this archive (repeatable); the macOS image needs a Mac")
    args = parser.parse_args()
    result = [verify(args.release, platform, assistant=args.assistant, allow_dirty=args.allow_dirty,
                     commit=args.commit, portable=args.portable) for platform in args.platform or ENGINES]
    name = "portable-readback.json" if args.portable else "archive-readback.json"
    (args.release / name).write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
