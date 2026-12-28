"""The reduced package on Windows and macOS: which files it keeps, and what the release check refuses."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
from zipfile import ZipFile

import pytest

from tools import release_metadata, slim_package
from tools.verify_release_archives import SYSTEM_DLLS, verify_slim_package

ROOT = Path(__file__).resolve().parents[1]


def library(*imports, delayed=(), machine=0x8664):
    """A PE file with nothing but an import table and a delay-import table."""
    base, raw = 0x1000, 0x200
    tables = 20 * (len(imports) + 1), 32 * (len(delayed) + 1)
    names, at = b"", base + sum(tables)
    rows = [b"", b""]
    for index, group in enumerate((imports, delayed)):
        for name in group:
            address = struct.pack("<I", at + len(names))
            rows[index] += bytes(12) + address + bytes(4) if index == 0 else bytes(4) + address + bytes(24)
            names += name.encode() + b"\0"
        rows[index] = rows[index].ljust(tables[index], b"\0")
    body = rows[0] + rows[1] + names
    directories = bytearray(16 * 8)
    struct.pack_into("<II", directories, 8, base, tables[0])
    struct.pack_into("<II", directories, 13 * 8, base + tables[0], tables[1])
    optional = struct.pack("<H", 0x20B).ljust(112, b"\0") + bytes(directories)
    header = b"PE\0\0" + struct.pack("<HHIIIHH", machine, 1, 0, 0, 0, len(optional), 0x2022) + optional
    section = b".rdata\0\0" + struct.pack("<IIII", len(body), base, len(body), raw) + bytes(16)
    return (b"MZ".ljust(0x3C, b"\0") + struct.pack("<I", 0x40) + header + section).ljust(raw, b"\0") + body


def test_reads_normal_and_delayed_imports(tmp_path):
    path = tmp_path / "a.dll"
    path.write_bytes(library("KERNEL32.dll", "Qt6Core.dll", delayed=["opengl32.dll"]))
    assert slim_package.pe_imports(path) == ["kernel32.dll", "qt6core.dll", "opengl32.dll"]
    path.write_bytes(library())
    assert slim_package.pe_imports(path) == []


@pytest.mark.parametrize("data", [library("a.dll", machine=0x14C), b"MZ" + bytes(200), b"text" * 80])
def test_refuses_files_that_are_not_x64_libraries(tmp_path, data):
    path = tmp_path / "a.dll"
    path.write_bytes(data)
    with pytest.raises(ValueError, match="x64"):
        slim_package.pe_imports(path)


def mach(*imports, weak=(), cpu=0x0100000C):
    """An arm64 Mach-O file with nothing but load commands."""
    commands = b""
    for command, group in ((0xC, imports), (0x80000018, weak)):
        for name in group:
            text = name.encode() + b"\0"
            size = (24 + len(text) + 7) // 8 * 8
            commands += struct.pack("<IIIIII", command, size, 24, 0, 0, 0) + text.ljust(size - 24, b"\0")
    count = len(imports) + len(weak)
    return struct.pack("<IIIIIIII", 0xFEEDFACF, cpu, 0, 6, count, len(commands), 0, 0) + commands


def test_reads_macos_imports_from_thin_and_universal_files(tmp_path):
    path = tmp_path / "a.dylib"
    thin = mach("@rpath/libQt6Core.6.dylib", "/usr/lib/libSystem.B.dylib",
                weak=["/Library/Frameworks/3DconnexionClient.framework/Versions/A/3DconnexionClient"])
    names = ["libQt6Core.6.dylib", "/usr/lib/libSystem.B.dylib"]
    path.write_bytes(thin)
    assert slim_package.macho_imports(path) == names
    other = mach("@rpath/wrong.dylib", cpu=0x01000007)
    table = struct.pack(">II", 0xCAFEBABE, 2)
    table += struct.pack(">IIIII", 0x01000007, 3, 64, len(other), 0)
    table += struct.pack(">IIIII", 0x0100000C, 0, 64 + len(other), len(thin), 0)
    path.write_bytes(table.ljust(64, b"\0") + other + thin)
    assert slim_package.macho_imports(path) == names
    path.write_bytes(other)
    with pytest.raises(ValueError, match="arm64"):
        slim_package.macho_imports(path)


@pytest.mark.skipif(sys.platform == "win32", reason="macOS libraries are links")
def test_macos_libraries_stay_links_to_one_file(tmp_path):
    source = tmp_path / "engine"
    (source / "lib").mkdir(parents=True)
    (source / "lib/Part.so").write_bytes(mach("@rpath/libTKernel.7.8.dylib"))
    (source / "lib/libTKernel.7.8.1.dylib").write_bytes(mach("/usr/lib/libc++.1.dylib"))
    (source / "lib/libTKernel.7.8.dylib").symlink_to("libTKernel.7.8.1.dylib")
    (source / "lib/libTKernel.dylib").symlink_to("libTKernel.7.8.dylib")
    kept, outside = slim_package.native_closure(source, ["lib/Part.so"], slim_package.MACOS)
    assert kept == {"lib/Part.so", "lib/libTKernel.7.8.dylib", "lib/libTKernel.7.8.1.dylib"}
    assert dict(outside) == {"/usr/lib/libc++.1.dylib": {"lib/libTKernel.7.8.1.dylib"}}
    slim_package.copy(source, tmp_path / "out", kept)
    assert (tmp_path / "out/lib/libTKernel.7.8.dylib").readlink() == Path("libTKernel.7.8.1.dylib")
    assert set(slim_package.native_digests(tmp_path / "out", kept, slim_package.MACOS)) == {
        "lib/Part.so", "lib/libTKernel.7.8.1.dylib"}


def fake_engine(root, layout):
    """An official build's folders with one file for everything the shared lists name, and things to leave out."""
    windows = layout is slim_package.WINDOWS
    binary = library("KERNEL32.dll") if windows else mach("/usr/lib/libSystem.B.dylib")
    names = [*layout.programs, *(f"lib/{n}{layout.module}" for mods in slim_package.MODS.values() for n in mods),
             *(f"lib/{n}{layout.module}" for n in (*slim_package.EXTRA_LIB, "Fem", "PathApp")),
             *(layout.plugin.format(n if windows else n.replace("/", "/lib")) for n in
               (*slim_package.QT_PLUGINS, *layout.plugins, "sqldrivers/qsqlite")),
             *(f"{layout.packages}/PySide6/{n}{layout.tagged}" for n in (*slim_package.PYSIDE, "QtQuick")),
             f"{layout.packages}/pivy/_coin{layout.module}", f"{layout.extensions}/_ssl{layout.tagged}",
             f"{layout.extensions}/_tkinter{layout.tagged}"]
    text = [*(f"Mod/{m}/Init.py" for m in (*slim_package.MODS, "Fem", "CAM")), "Mod/Part/TestPart.py", "Ext/a.py",
            *(f"{layout.data}/Mod/{m}/a.svg" for m in ("Part", "Fem")), f"{layout.data}/Gui/a.qss",
            *(f"{layout.packages}/{p}" if p.endswith(".py") else f"{layout.packages}/{p}/__init__.py"
              for p in (*slim_package.ENGINE_PACKAGES, "scipy")),
            *(f"{folder}/a.txt" for folder in layout.text), *layout.files, "share/qt6/translations/qtbase_zh_CN.qm",
            "share/qt6/translations/qtbase_de.qm", f"{layout.stdlib}/os.py", f"{layout.stdlib}/json/__init__.py",
            f"{layout.stdlib}/idlelib/a.py", f"{layout.stdlib}/_osx_support.py", f"{layout.stdlib}/msilib/__init__.py", f"{layout.stdlib}/unittest/test/a.py"]
    for name, data in [*((n, binary) for n in names), *((n, b"") for n in text)]:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)


def test_both_platforms_ship_the_same_contents(tmp_path):
    """One list decides what ships. Only file names and folders may differ between Windows and macOS."""
    shipped, modules = {}, {}
    for name, layout in slim_package.LAYOUTS.items():
        fake_engine(tmp_path / name, layout)
        keep, modules[name], _ = slim_package.select(tmp_path / name, layout)
        own = {layout.plugin.format(p if name == "windows" else p.replace("/", "/lib")) for p in layout.plugins}
        assert own <= keep
        common = set()
        for path in keep - own - set(layout.files) - {f"{t}/a.txt" for t in layout.text}:
            for old, new in ((layout.packages, "packages"), (layout.extensions, "extensions"),
                             (layout.data + "/Mod", "data/Mod"), (layout.data + "/Gui", "data/Gui"),
                             (layout.tagged, ""), (layout.module, "")):
                path = path.replace(old, new)
            path = path.replace("/lib", "/").removesuffix(".dll").removesuffix(".dylib").removesuffix(".exe")
            common.add(path.replace("lib/FreeCAD", "bin/FreeCAD"))
        shipped[name] = common
    assert shipped["windows"] == shipped["macos"] and len(shipped["macos"]) > 80
    assert modules["windows"] == {"os.py", "json/__init__.py"}
    assert modules["macos"] == modules["windows"] | {"_osx_support.py"}
    assert not any("Fem" in n or "scipy" in n or "QtQuick" in n or "TestPart" in n for n in shipped["macos"])


def test_both_platforms_install_the_same_library_versions():
    import tomllib
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    versions = {}
    for item in lock["package"]:
        versions.setdefault(item["name"], set()).add(item["version"])
    assert {name: found for name, found in versions.items() if len(found) > 1} == {}
    assert versions["numpy"] == {"2.3.5"}


def test_unused_libraries_in_macos_wheels_are_left_out(tmp_path):
    files = {"PIL/_imaging.so": mach("@loader_path/.dylibs/libtiff.6.dylib"),
             "PIL/.dylibs/libtiff.6.dylib": mach("@loader_path/libzstd.1.dylib"),
             "PIL/.dylibs/libzstd.1.dylib": mach(), "PIL/.dylibs/libavif.16.dylib": mach()}
    for name, data in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    assert slim_package.bundled_libraries(tmp_path, set(files)) == set(files) - {"PIL/.dylibs/libavif.16.dylib"}


def test_follows_libraries_through_libraries(tmp_path):
    for folder in ("bin", "lib"):
        (tmp_path / folder).mkdir()
    for name, imports in (("lib/Part.pyd", ["TKernel.DLL", "KERNEL32.dll"]), ("bin/TKernel.dll", ["tbb12.dll"]),
                          ("bin/tbb12.dll", ["ucrtbase.dll"]), ("bin/ffmpeg.dll", ["KERNEL32.dll"])):
        (tmp_path / name).write_bytes(library(*imports))
    kept, outside = slim_package.native_closure(tmp_path, ["lib/Part.pyd"])
    assert kept == {"lib/Part.pyd", "bin/TKernel.dll", "bin/tbb12.dll"}
    assert dict(outside) == {"kernel32.dll": {"lib/Part.pyd"}, "ucrtbase.dll": {"bin/tbb12.dll"}}


@pytest.mark.parametrize("name, kept", [
    ("ezdxf/document.py", True), ("mitsuba/mitsuba.dll", True), ("numpy-2.3.5.dist-info/METADATA", True),
    ("numpy-2.3.5.dist-info/licenses/LICENSE.txt", True), ("numpy-2.3.5.dist-info/RECORD", False),
    ("win32/win32job.pyd", True), ("win32/lib/win32con.py", True), ("win32/win32gui.pyd", False),
    ("pythonwin/mfc140u.dll", False), ("PyWin32.chm", False), ("numpy/tests/test_a.py", False),
    ("numpy/typing/x.pyi", False), ("PIL/_avif.cp311-win_amd64.pyd", False), ("PIL/_imaging.cp311-win_amd64.pyd", True),
    ("PIL/_avif.cpython-311-darwin.so", False), ("mitsuba/libmitsuba.dylib", True), ("numpy/.dylibs/libgfortran.5.dylib", True),
    ("reportlab/fonts/LICENSE", True)])
def test_runtime_packages_keep_what_workers_load(name, kept):
    assert slim_package.keep_site(name) is kept


def test_packed_modules_import_without_sources_or_file_times(tmp_path):
    tree = tmp_path / "tree"
    for name, text in (("plain/__init__.py", "from .inner import VALUE"), ("plain/inner.py", "VALUE = 41"),
                       ("space/part/__init__.py", "VALUE = 1"), ("single.py", "VALUE = 0")):
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text)
    subprocess.run([sys.executable, "-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash", tree], check=True)
    slim_package.sourceless(tree, lambda path: path.name == "single.py")
    files = {p.relative_to(tree).as_posix() for p in tree.rglob("*") if p.is_file()}
    assert {"plain/__init__.pyc", "plain/inner.pyc", "space/part/__init__.pyc", "single.py"} <= files
    assert not any(name.endswith(".py") and name != "single.py" for name in files)
    target = tmp_path / "pure.zip"
    slim_package.pack(tree, files, target)
    # The namespace package has no __init__, so it needs an entry for its folder.
    code = "import plain, single; from space import part; print(plain.VALUE + part.VALUE + single.VALUE)"
    result = subprocess.run([sys.executable, "-S", "-c", code], env={"PYTHONPATH": str(target)}, capture_output=True, text=True)
    assert result.stdout.strip() == "42", result.stderr
    first = target.read_bytes()
    slim_package.pack(tree, files, target)
    assert target.read_bytes() == first


def package(path, *, record=None, extra=None, drop=()):
    """The smallest archive the reduced-package check accepts."""
    offer = release_metadata.source_offer("windows", {"source_commit": "1" * 40, "tree_clean": True}, "a@b.test", portable=True)
    dll = library("KERNEL32.dll")
    files = {"engine/bin/python311.zip": b"", "engine/bin/TKernel.dll": dll, "site/pure.zip": b"",
             "engine/Mod/Part/InitGui.py": b"", "site/drjit/syntax.py": b"", "site/a.pyd": dll,
             "SOURCE-OFFER.txt": release_metadata.reduced_offer(offer).encode()}
    files = {**files, **(extra or {})}
    base = {"engine": {"workbenches": ["Part"], "native_files": {"bin/TKernel.dll": sha256(dll).hexdigest()},
                       "system_libraries": {"kernel32.dll": ["bin/TKernel.dll"]}},
            "site": {"native_files": {"a.pyd": sha256(dll).hexdigest()}}}
    for part, change in (record or {}).items():
        base[part].update(change)
    with ZipFile(path, "w") as archive:
        archive.writestr("metadata/slim-package.json", json.dumps(base))
        for name, data in files.items():
            if name not in drop:
                archive.writestr(name, data)
    return ZipFile(path)


def test_accepts_a_consistent_reduced_package(tmp_path):
    with package(tmp_path / "a.zip") as archive:
        assert verify_slim_package(archive)["engine"]["workbenches"] == ["Part"]


@pytest.mark.parametrize("change, message", [
    ({"extra": {"engine/bin/TKernel.dll": b"patched"}}, "TKernel.dll"),
    ({"extra": {"engine/bin/extra.dll": b""}}, "native files differ"),
    ({"drop": ["engine/bin/TKernel.dll"]}, "native files differ"),
    ({"record": {"engine": {"system_libraries": {"tbb12.dll": ["bin/TKernel.dll"]}}}}, "neither shipped nor part of Windows"),
    ({"extra": {"engine/Mod/Part/tool.py": b""}}, "uncompiled Python"),
    ({"drop": ["engine/Mod/Part/InitGui.py"]}, "Part"),
    ({"extra": {"SOURCE-OFFER.txt": b"the unmodified FreeCAD engine"}}, "source offer"),
])
def test_refuses_an_inconsistent_reduced_package(tmp_path, change, message):
    with package(tmp_path / "a.zip", **change) as archive, pytest.raises(AssertionError, match=message):
        verify_slim_package(archive)


def test_system_libraries_are_named_like_import_tables():
    assert "kernel32.dll" in SYSTEM_DLLS and "winspool.drv" in SYSTEM_DLLS
    assert all(name == name.lower() and "." in name for name in SYSTEM_DLLS)


def test_source_offer_wording_changes_only_for_the_reduced_engine():
    info = {"source_commit": "1" * 40, "tree_clean": True}
    full = release_metadata.source_offer("windows", info, "a@b.test", portable=True)
    reduced = release_metadata.reduced_offer(full)
    assert "unmodified" in full and "unmodified" not in reduced
    assert "slim-package.json" in reduced and "Written offer" in reduced
    with pytest.raises(ValueError):
        release_metadata.reduced_offer(reduced)
    mac = release_metadata.reduced_offer(release_metadata.source_offer("macos", info, "a@b.test", portable=True))
    assert "Resources/engine" in mac and "macOS-arm64-py311.dmg" in mac and "unmodified" not in mac


def test_launchers_and_assistant_find_the_packed_modules():
    launch = (ROOT / "desktop/packaging/Launch-FormaMill.cmd").read_text(encoding="ascii")
    assert r'if exist "%~dp0site\pure.zip" set "FORMAMILL_SITE=%~dp0site;%~dp0site\pure.zip"' in launch
    assert launch.index("LSS 17763") < launch.index('start "FormaMill"')
    assert '"pure.zip"' in (ROOT / "tools/start_agent_mcp.py").read_text(encoding="utf-8")
    low = (ROOT / "desktop/packaging/Launch-Low-Space.cmd").read_text(encoding="ascii")
    assert low.index("compact.exe") < low.index('"%~dp0Launch-FormaMill.cmd"') and "/exe:lzx" in low
    assert "compact.exe" not in launch
