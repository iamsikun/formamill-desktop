"""Reduce a staged Windows package to the files FormaMill runs, and ship its Python code compiled.

FreeCAD's portable build is a full development kit: compilers, QML, FEM solvers, video codecs, several hundred
Python packages. FormaMill uses the modelling core. This keeps the workbenches in MODS, follows the import table of
every native module to find the DLLs they load, and drops the rest. Kept binaries are byte-for-byte upstream files.

Python code ships as bytecode that does not depend on file times. A ZIP rounds and shifts those times, so upstream's
bytecode is stale after extraction and every start would compile the engine's Python code again.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import file_digest
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from tools.release_metadata import reduced_offer

PYTHON = "3.11"
# Workbenches the CAD tools offer. Each entry lists the native modules it loads from lib/.
MODS = {
    "Assembly": ("AssemblyApp", "AssemblyGui"), "Draft": ("DraftUtils",), "Help": (),
    "Import": ("Import", "ImportGui"), "Inspection": ("Inspection", "InspectionGui"),
    "Material": ("Materials", "MatGui"), "Measure": ("Measure", "MeasureGui"), "Mesh": ("Mesh", "MeshGui"),
    "MeshPart": ("MeshPart", "MeshPartGui"), "Part": ("Part", "PartGui"),
    "PartDesign": ("_PartDesign", "PartDesignGui"), "Points": ("Points", "PointsGui"), "Show": (),
    "Sketcher": ("Sketcher", "SketcherGui"), "Spreadsheet": ("Spreadsheet", "SpreadsheetGui"),
    "Start": ("Start", "StartGui"), "Surface": ("Surface", "SurfaceGui"),
    "TechDraw": ("TechDraw", "TechDrawGui"), "Tux": (),
}
EXTRA_LIB = ("flatmesh",)
PROGRAMS = ("bin/freecad.exe", "bin/python.exe", "bin/FreeCAD.pyd", "bin/FreeCADGui.pyd")
# Loaded by name at run time, so no import table mentions them.
RUNTIME_DLLS = ("bin/python3.dll", "bin/opengl32sw.dll", "bin/libEGL.dll", "bin/libGLESv2.dll")
QT_PLUGINS = ("platforms/qwindows", "platforms/qoffscreen", "iconengines/qsvgicon", "imageformats/qsvg", "imageformats/qico",
              "imageformats/qjpeg", "imageformats/qgif", "styles/qmodernwindowsstyle", "tls/qschannelbackend",
              "tls/qcertonlybackend", "networkinformation/qnetworklistmanager")
PYSIDE = ("QtCore", "QtGui", "QtNetwork", "QtOpenGL", "QtOpenGLWidgets", "QtPrintSupport", "QtSvg", "QtSvgWidgets",
          "QtUiTools", "QtWidgets", "QtXml")
# Python packages the kept workbenches import inside the engine. Workers use site/ instead.
ENGINE_PACKAGES = ("PySide6", "shiboken6", "pivy", "yaml", "ply", "six.py", "lark", "packaging", "defusedxml")
STDLIB_SKIP = {"site-packages", "test", "idlelib", "lib2to3", "tkinter", "turtledemo", "turtle.py", "ensurepip", "venv",
               "msilib", "pydoc_data", "distutils", "antigravity.py", "__phello__", "__hello__.py", "_aix_support.py",
               "_osx_support.py", "__pycache__"}
EXTENSION_SKIP = ("_test", "_tkinter", "_msi", "xxlimited", "_ctypes_test")
NATIVE = {".dll", ".exe", ".pyd"}


# ------------------------------------------------------------------------------------------------ native imports
def pe_imports(path):
    """DLL names in the import and delay-import tables of an x64 PE file, in lower case."""
    data = Path(path).read_bytes()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[:2] != b"MZ" or data[pe:pe + 6] != b"PE\0\0\x64\x86":
        raise ValueError(f"Expected an x64 Windows binary: {path}")
    sections, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    table = [struct.unpack_from("<IIII", data, pe + 24 + optional + 40 * i + 8) for i in range(sections)]

    def offset(rva):
        for virtual_size, virtual, raw_size, raw in table:
            if virtual <= rva < virtual + max(virtual_size, raw_size):
                return raw + rva - virtual
        raise ValueError(f"Bad address in {path}")

    names = []
    # Data directories 1 (imports, name at +12 of 20 bytes) and 13 (delay imports, name at +4 of 32 bytes).
    for index, stride, field in ((1, 20, 12), (13, 32, 4)):
        rva, size = struct.unpack_from("<II", data, pe + 24 + 112 + 8 * index)
        if not rva or not size:
            continue
        at = offset(rva)
        while (name := struct.unpack_from("<I", data, at + field)[0]):
            start = offset(name)
            names.append(data[start:data.index(b"\0", start)].decode("ascii").lower())
            at += stride
    return names


def _imports(item):
    root, name = item
    return name, pe_imports(Path(root) / name)


def native_closure(engine, roots):
    """Every engine binary that the roots load, directly or through other engine DLLs."""
    where = {p.name.lower(): p.relative_to(engine).as_posix() for p in (engine / "bin").glob("*.dll")}
    for folder in ("PySide6", "shiboken6"):
        for p in (engine / "bin/Lib/site-packages" / folder).glob("*.dll"):
            where.setdefault(p.name.lower(), p.relative_to(engine).as_posix())
    for p in (engine / "lib").glob("*.pyd"):
        where.setdefault(p.name.lower(), p.relative_to(engine).as_posix())
    seen, queue, outside = set(), list(roots), defaultdict(set)
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        while queue:
            batch, queue = sorted(set(queue) - seen), []
            seen.update(batch)
            for name, imported in pool.map(_imports, [(engine, n) for n in batch], chunksize=8):
                for dll in imported:
                    if dll in where:
                        queue.append(where[dll])
                    else:
                        outside[dll].add(name)
    return seen, outside


# ------------------------------------------------------------------------------------------------ selection
def select(engine):
    """Relative paths of the engine files to ship, and the Python standard library sources to pack."""
    keep = set()

    def tree(folder, *, skip=lambda p: False):
        base = engine / folder
        found = [p.relative_to(engine).as_posix() for p in base.rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts and not skip(p.relative_to(base))]
        if not found:
            raise ValueError(f"The engine has no {folder}")
        keep.update(found)

    roots = [*PROGRAMS, *(f"lib/{n}.pyd" for mods in MODS.values() for n in mods), *(f"lib/{n}.pyd" for n in EXTRA_LIB)]
    roots += [f"lib/qt6/plugins/{n}.dll" for n in QT_PLUGINS]
    roots += [f"bin/Lib/site-packages/PySide6/{n}.cp311-win_amd64.pyd" for n in PYSIDE]
    roots += [p.relative_to(engine).as_posix() for p in (engine / "bin/DLLs").glob("*.pyd")
              if not p.name.startswith(EXTENSION_SKIP)]
    roots += [p.relative_to(engine).as_posix() for name in ("shiboken6", "pivy", "yaml")
              for p in (engine / "bin/Lib/site-packages" / name).rglob("*.pyd")]
    missing = [r for r in roots if not (engine / r).is_file()]
    if missing:
        raise ValueError(f"The engine lacks {missing}")
    roots += [r for r in RUNTIME_DLLS if (engine / r).is_file()]
    binaries, outside = native_closure(engine, roots)
    keep |= binaries

    def tests(p):
        return any(part.lower().endswith(("tests", "test")) for part in p.parts[:-1]) or p.name.startswith("Test")

    for mod in MODS:
        tree(f"Mod/{mod}", skip=tests)
        if (engine / "data/Mod" / mod).is_dir():
            tree(f"data/Mod/{mod}")
    tree("data/Gui")
    tree("Ext", skip=lambda p: p.name == "RemoteDebugger.py")
    for package in ENGINE_PACKAGES:
        path = engine / "bin/Lib/site-packages" / package
        if path.is_file():
            keep.add(path.relative_to(engine).as_posix())
        elif path.is_dir():
            tree(f"bin/Lib/site-packages/{package}", skip=lambda p: p.suffix in {".pyi", ".pyd", ".dll", ".exe", ".lib"}
                 or p.parts[0] in {"QtAsyncio", "scripts", "support", "include", "typesystems", "doc", "glue"} or tests(p))
    # Text and licences.
    keep |= {p.relative_to(engine).as_posix() for p in (engine / "share/qt6/translations").glob("qt*.qm")
             if p.stem.split("_", 1)[-1] in {"en", "zh_CN", "zh_TW"}}
    for name in ("doc", "share/licenses"):
        tree(name)
    keep |= {"packages.txt", "bin/qt6.conf"}
    stdlib = {p.relative_to(engine / "bin/Lib").as_posix() for p in (engine / "bin/Lib").rglob("*")
              if p.is_file() and p.relative_to(engine / "bin/Lib").parts[0] not in STDLIB_SKIP
              and "__pycache__" not in p.parts and "test" not in p.relative_to(engine / "bin/Lib").parts}
    return keep, stdlib, {k: sorted(v) for k, v in sorted(outside.items())}


# ------------------------------------------------------------------------------------------------ bytecode
def compile_tree(folder, mode):
    """Compile every module below folder with the engine's Python version."""
    subprocess.run(["uv", "run", "--no-project", "--python", PYTHON, "python", "-I", "-m", "compileall", "-q", "-f",
                    "-j", "6", "--invalidation-mode", mode, "-s", str(folder), str(folder)], check=True)


def sourceless(folder, keep_source=lambda path: False):
    """Replace each module by its compiled form next to where the source was."""
    for cached in sorted(folder.rglob("__pycache__/*.pyc")):
        name = cached.name.split(".")[0]
        source = cached.parent.parent / (name + ".py")
        if source.exists() and not keep_source(source):
            cached.replace(source.with_suffix(".pyc"))
            source.unlink()
    for cache in sorted(folder.rglob("__pycache__")):
        if not any(cache.iterdir()):
            cache.rmdir()


def pack(folder, names, target):
    """Write a deterministic ZIP that Python imports from. Modules are stored so a slow CPU only reads them."""
    names = set(names)
    # zipimport finds a namespace package only through an entry for its folder.
    names |= {f"{parent}/" for name in names for parent in PurePosixPath(name).parents if parent.name}
    with ZipFile(target, "w", ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(names):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            if name.endswith("/"):
                info.external_attr = 0o40755 << 16 | 0x10
                archive.writestr(info, b"")
                continue
            info.external_attr = 0o644 << 16
            info.compress_type = ZIP_STORED if name.endswith(".pyc") else ZIP_DEFLATED
            archive.writestr(info, (folder / name).read_bytes())


def copy(source, target, names):
    for folder in {PurePosixPath(n).parent for n in names}:
        (target / folder).mkdir(parents=True, exist_ok=True)
    for name in names:
        shutil.copyfile(source / name, target / name)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def slim_engine(source, target):
    keep, stdlib, outside = select(source)
    copy(source, target, keep)
    lib = target / "stdlib-build"
    copy(source / "bin/Lib", lib, stdlib)
    compile_tree(lib, "unchecked-hash")
    sourceless(lib)
    pack(lib, [p.relative_to(lib).as_posix() for p in lib.rglob("*") if p.is_file()], target / "bin/python311.zip")
    shutil.rmtree(lib)
    for folder in ("Mod", "Ext", "bin/Lib/site-packages"):
        compile_tree(target / folder, "unchecked-hash")
        # The engine reads Init.py and InitGui.py as text.
        sourceless(target / folder, lambda p: p.name in {"Init.py", "InitGui.py"})
    native = {n: digest(target / n) for n in sorted(keep) if Path(n).suffix.lower() in NATIVE}
    return {"workbenches": sorted(MODS), "native_files": native, "system_dlls": outside}


# ------------------------------------------------------------------------------------------------ runtime packages
# Wheel content that no worker, renderer or MCP path loads. Everything else in site/ ships.
SITE_SKIP_TOP = {"pythonwin", "win32comext", "win32com", "adodbapi", "isapi", "include", "share", "bin", "PyWin32.chm",
                 "pythoncom.py", "pywin32.pth", "pywin32.version.txt", "manifold3d.pyi"}
SITE_SKIP_PARTS = {"tests", "test", "testing_data", "Demos", "demos", "benchmarks", "f2py", "_pyinstaller", "distutils"}
SITE_SKIP_SUFFIX = {".pyi", ".pxd", ".pyx", ".lib", ".a", ".h", ".c", ".cpp", ".pdb", ".exe", ".typed", ".pys", ".vbs"}
SITE_SKIP_FILES = {"PIL/_avif.cp311-win_amd64.pyd", "PIL/_imagingtk.cp311-win_amd64.pyd"}
WIN32_KEEP = {"win32api.pyd", "win32job.pyd", "win32event.pyd", "win32process.pyd", "win32file.pyd", "win32pipe.pyd",
              "win32security.pyd", "_win32sysloader.pyd", "License.txt"}
PURE = "pure.zip"
KEEP_SOURCE = {"drjit", "mitsuba"}      # drjit.syntax compiles functions again from their source text


def keep_site(name):
    p = PurePosixPath(name)
    if p.parts[0].endswith(".dist-info"):
        return p.name not in {"RECORD", "INSTALLER", "REQUESTED", "direct_url.json"}
    if p.parts[0] in SITE_SKIP_TOP or name in SITE_SKIP_FILES:
        return False
    if p.name.lower().startswith(("license", "notice", "copying", "copyright")):
        return True
    if p.parts[0] == "win32":
        return p.name in WIN32_KEEP or (p.parts[1] == "lib" and p.suffix == ".py")
    if p.name.startswith("_") and "_tests." in p.name and p.parts[0] == "numpy":
        return False
    return p.suffix not in SITE_SKIP_SUFFIX and not SITE_SKIP_PARTS & set(p.parts[:-1])


def pure_packages(site):
    """Top-level packages made only of Python modules. They import from one ZIP."""
    for path in sorted(site.iterdir()):
        if path.name.endswith(".dist-info") or path.name == PURE:
            continue
        files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
        if files and all(p.suffix == ".pyc" or p.name.lower().startswith(("license", "notice", "copying"))
                         for p in files):
            yield path, files


def slim_site(source, target):
    names = [p.relative_to(source).as_posix() for p in source.rglob("*")
             if p.is_file() and "__pycache__" not in p.parts]
    keep = {n for n in names if keep_site(n)}
    copy(source, target, keep)
    # The byte code of a package follows the sources. Workers never read module text.
    compile_tree(target, "unchecked-hash")
    sourceless(target, lambda p: p.relative_to(target).parts[0] in KEEP_SOURCE)
    packed = []
    members = {}
    for path, files in pure_packages(target):
        packed.append(path.name.removesuffix(".pyc"))
        members.update({p.relative_to(target).as_posix(): p for p in files})
    pack(target, members, target / PURE)
    for path in members.values():
        path.unlink()
    for folder in sorted((p for p in target.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    native = {n: digest(target / n) for n in sorted(keep) if Path(n).suffix.lower() in NATIVE}
    return {"packed": sorted(packed), "native_files": native, "omitted": len(names) - len(keep)}


def size(folder):
    files = [p.stat().st_size for p in Path(folder).rglob("*") if p.is_file()]
    return {"files": len(files), "bytes": sum(files)}


def slim_package(stage):
    """Reduce engine/ and site/ of a staged package in place and record what was kept."""
    before = size(stage)
    result = {"python": PYTHON}
    for part, reduce in (("engine", slim_engine), ("site", slim_site)):
        source, target = stage / part, stage / (part + ".slim")
        shutil.rmtree(target, ignore_errors=True)
        result[part] = reduce(source, target)
        shutil.rmtree(source)
        target.rename(source)
    # FormaMill's own sources stay readable. Python checks them against a hash, never against the file time.
    compile_tree(stage / "root/formamill", "checked-hash")
    # The renderer record lists its files. Keep the entries that still ship unchanged.
    record = stage / "metadata/renderer-runtime.json"
    runtime = json.loads(record.read_text(encoding="utf-8"))
    runtime["files"] = {n: f for n, f in runtime["files"].items() if (stage / "site" / n).is_file()}
    runtime["runtime_bytes"] = sum(f["bytes"] for f in runtime["files"].values())
    record.write_text(json.dumps(runtime, indent=2) + "\n", encoding="utf-8")
    offer = stage / "SOURCE-OFFER.txt"
    offer.write_text(reduced_offer(offer.read_text(encoding="utf-8")), encoding="utf-8")
    result["before"], result["after"] = before, size(stage)
    (stage / "metadata/slim-package.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("stage", type=Path, help="A staged Windows package with its full engine/ and site/")
    result = slim_package(cli.parse_args().stage.resolve())
    print(json.dumps({"before": result["before"], "after": result["after"]}))


if __name__ == "__main__":
    main()
