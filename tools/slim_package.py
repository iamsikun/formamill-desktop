"""Reduce a staged package to the files FormaMill runs, and ship its Python code compiled. Windows and macOS alike.

FreeCAD's official builds are full development kits: compilers, QML, FEM solvers, video codecs, several hundred
Python packages. FormaMill uses the modelling core. This keeps the workbenches in MODS, follows the import table of
every native module to find the libraries they load, and drops the rest. Kept binaries are byte-for-byte upstream files.

The two official builds hold the same FreeCAD, Qt, OpenCascade and Python. What ships is therefore listed once, below,
and a Layout says where each platform's build keeps it. Add a workbench, a Qt module or a package to the shared lists
and both platforms get it.

Python code ships as bytecode that does not depend on file times. A ZIP rounds and shifts those times, so upstream's
bytecode is stale after extraction and every start would compile the engine's Python code again.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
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

# ------------------------------------------------------------------------------------------------ shared contents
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
QT_PLUGINS = ("platforms/qoffscreen", "iconengines/qsvgicon", "imageformats/qsvg", "imageformats/qico",
              "imageformats/qjpeg", "imageformats/qgif", "tls/qcertonlybackend")
PYSIDE = ("QtCore", "QtGui", "QtNetwork", "QtOpenGL", "QtOpenGLWidgets", "QtPrintSupport", "QtSvg", "QtSvgWidgets",
          "QtUiTools", "QtWidgets", "QtXml")
# Python packages the kept workbenches import inside the engine. Workers use site/ instead.
ENGINE_PACKAGES = ("PySide6", "shiboken6", "pivy", "yaml", "ply", "six.py", "lark", "packaging", "defusedxml")
STDLIB_SKIP = {"site-packages", "lib-dynload", "config-3.11-darwin", "test", "idlelib", "lib2to3", "tkinter",
               "turtledemo", "turtle.py", "ensurepip", "venv",
               "pydoc_data", "distutils", "antigravity.py", "__phello__", "__hello__.py", "_aix_support.py", "__pycache__"}
EXTENSION_SKIP = ("_test", "_tkinter", "_msi", "xxlimited", "_ctypes_test", "_xxtestfuzz")
LANGUAGES = {"en", "zh_CN", "zh_TW"}


@dataclass(frozen=True)
class Layout:
    """Where one platform's official FreeCAD build keeps the shared contents."""
    programs: tuple          # executables and embedding modules in bin/
    libraries: str           # folder of shared libraries
    data: str                # folder that holds Mod/ and Gui/ resources
    stdlib: str
    extensions: str          # compiled standard library modules
    module: str              # suffix of a native module in lib/
    tagged: str              # suffix of a Python 3.11 extension module
    plugin: str              # Qt plugin path, relative to the engine
    plugins: tuple           # Qt plugins that exist only here
    text: tuple              # folders of licences and documentation
    files: tuple
    native: frozenset        # suffixes of native files
    foreign: frozenset       # standard library modules that only other systems use
    runtime: tuple = ()      # loaded by name at run time, so no import table mentions them

    @property
    def packages(self):
        return self.stdlib + "/site-packages"

    @property
    def archive(self):
        return self.libraries + "/python311.zip"

    def is_native(self, name):
        return PurePosixPath(name).suffix.lower() in self.native or name in self.programs


WINDOWS = Layout(
    programs=("bin/freecad.exe", "bin/python.exe", "bin/FreeCAD.pyd", "bin/FreeCADGui.pyd"),
    libraries="bin", data="data", stdlib="bin/Lib", extensions="bin/DLLs", module=".pyd", tagged=".cp311-win_amd64.pyd",
    plugin="lib/qt6/plugins/{}.dll", text=("doc", "share/licenses"), files=("packages.txt", "bin/qt6.conf"),
    plugins=("platforms/qwindows", "styles/qmodernwindowsstyle", "tls/qschannelbackend",
             "networkinformation/qnetworklistmanager"),
    native=frozenset({".dll", ".exe", ".pyd"}), foreign=frozenset({"_osx_support.py", "msilib"}),
    runtime=("bin/python3.dll", "bin/opengl32sw.dll", "bin/libEGL.dll", "bin/libGLESv2.dll"))
MACOS = Layout(
    programs=("bin/freecad", "bin/python", "lib/FreeCAD.so", "lib/FreeCADGui.so"),
    libraries="lib", data="share", stdlib="lib/python3.11", extensions="lib/python3.11/lib-dynload", module=".so",
    tagged=".cpython-311-darwin.so", plugin="lib/qt6/plugins/{}.dylib", files=(),
    text=tuple(f"share/doc/{n}" for n in ("FreeCAD", "OpenEXR", "expat", "libjpeg-turbo", "libraw", "opencascade",
                                          "pcre2", "qt6")) + ("share/licenses",),
    plugins=("platforms/qcocoa", "styles/qmacstyle", "tls/qsecuretransportbackend",
             "networkinformation/qscnetworkreachability"),
    # sysconfig imports _osx_support on a Mac, and the assistant connection needs sysconfig.
    native=frozenset({".dylib", ".so"}), foreign=frozenset({"msilib"}))
LAYOUTS = {"windows": WINDOWS, "macos": MACOS}
NATIVE = WINDOWS.native | MACOS.native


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


def macho_imports(path):
    """Libraries an arm64 Mach-O file loads. Names found through @rpath or @loader_path lose their folder. An absolute
    path stays whole, because it names a file of macOS. Optional absolute libraries (3Dconnexion drivers) are left out."""
    data = Path(path).read_bytes()
    start = 0
    if data[:4] == b"\xca\xfe\xba\xbe":
        count = struct.unpack_from(">I", data, 4)[0]
        slices = [struct.unpack_from(">IIIII", data, 8 + 20 * i) for i in range(count)]
        start = next((offset for cpu, _, offset, _, _ in slices if cpu == 0x0100000C), 0)
    if data[start:start + 8] != b"\xcf\xfa\xed\xfe\x0c\0\0\x01":
        raise ValueError(f"Expected an arm64 macOS binary: {path}")
    count, at, names = struct.unpack_from("<I", data, start + 16)[0], start + 32, []
    for _ in range(count):
        command, size = struct.unpack_from("<II", data, at)
        # LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB, LC_REEXPORT_DYLIB, LC_LAZY_LOAD_DYLIB, LC_LOAD_UPWARD_DYLIB
        if command in {0xC, 0x80000018, 0x8000001F, 0x20, 0x80000023}:
            begin = at + struct.unpack_from("<I", data, at + 8)[0]
            name = data[begin:data.index(b"\0", begin)].decode("utf-8")
            if name.startswith("@"):
                names.append(name.rsplit("/", 1)[-1])
            elif command != 0x80000018 or is_macos_library(name):
                names.append(name)
        at += size
    return names


def is_macos_library(name):
    return name.startswith(("/usr/lib/", "/System/Library/"))


def _imports(item):
    root, name, windows = item
    return name, (pe_imports if windows else macho_imports)(Path(root) / name)


def native_closure(engine, roots, layout=WINDOWS):
    """Every engine binary that the roots load, directly or through other engine libraries. A macOS library is often
    a link to its versioned file. Both are kept."""
    windows = layout is WINDOWS
    key = str.lower if windows else str
    suffix = ".dll" if windows else ".dylib"
    folders = [layout.libraries, f"{layout.packages}/PySide6", f"{layout.packages}/shiboken6"]
    where = {}
    for folder, pattern in [*((f, "*" + suffix) for f in folders), ("lib", "*" + layout.module)]:
        for p in (engine / folder).glob(pattern):
            where.setdefault(key(p.name), p.relative_to(engine).as_posix())
    seen, queue, outside = set(), list(roots), defaultdict(set)
    with ProcessPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        while queue:
            batch, queue = sorted(set(queue) - seen), []
            seen.update(batch)
            links = [n for n in batch if (engine / n).is_symlink()]
            queue += [(engine / n).parent.joinpath(os.readlink(engine / n)).relative_to(engine).as_posix() for n in links]
            files = [(engine, n, windows) for n in batch if n not in links]
            for name, imported in pool.map(_imports, files, chunksize=8):
                for library in imported:
                    if library in where:
                        queue.append(where[library])
                    else:
                        outside[library].add(name)
    return seen, outside


# ------------------------------------------------------------------------------------------------ selection
def select(engine, layout=WINDOWS):
    """Relative paths of the engine files to ship, and the Python standard library sources to pack."""
    keep = set()

    def tree(folder, *, skip=lambda p: False):
        base = engine / folder
        found = [p.relative_to(engine).as_posix() for p in base.rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts and not skip(p.relative_to(base))]
        if not found:
            raise ValueError(f"The engine has no {folder}")
        keep.update(found)

    packages = layout.packages
    roots = [*layout.programs, *(f"lib/{n}{layout.module}" for mods in (*MODS.values(), EXTRA_LIB) for n in mods)]
    roots += [layout.plugin.format(name if layout is WINDOWS else name.replace("/", "/lib"))
              for name in (*QT_PLUGINS, *layout.plugins)]
    roots += [f"{packages}/PySide6/{n}{layout.tagged}" for n in PYSIDE]
    roots += [p.relative_to(engine).as_posix() for p in (engine / layout.extensions).glob("*" + layout.module)
              if not p.name.startswith(EXTENSION_SKIP)]
    roots += [p.relative_to(engine).as_posix() for name in ("shiboken6", "pivy", "yaml")
              for p in (engine / packages / name).rglob("*" + layout.module)]
    missing = [r for r in roots if not (engine / r).is_file()]
    if missing:
        raise ValueError(f"The engine lacks {missing}")
    roots += [r for r in layout.runtime if (engine / r).is_file()]
    binaries, outside = native_closure(engine, roots, layout)
    keep |= binaries

    def tests(p):
        return any(part.lower().endswith(("tests", "test")) for part in p.parts[:-1]) or p.name.startswith("Test")

    for mod in MODS:
        tree(f"Mod/{mod}", skip=tests)
        if (engine / layout.data / "Mod" / mod).is_dir():
            tree(f"{layout.data}/Mod/{mod}")
    tree(f"{layout.data}/Gui")
    tree("Ext", skip=lambda p: p.name == "RemoteDebugger.py")
    for package in ENGINE_PACKAGES:
        path = engine / packages / package
        if path.is_file():
            keep.add(path.relative_to(engine).as_posix())
        elif path.is_dir():
            tree(f"{packages}/{package}", skip=lambda p: p.suffix in {".pyi", ".exe", ".lib"} | NATIVE
                 or p.parts[0] in {"QtAsyncio", "scripts", "support", "include", "typesystems", "doc", "glue"} or tests(p))
    # Text and licences.
    keep |= {p.relative_to(engine).as_posix() for p in (engine / "share/qt6/translations").glob("qt*.qm")
             if p.stem.split("_", 1)[-1] in LANGUAGES}
    for name in layout.text:
        tree(name)
    keep |= set(layout.files)
    base = engine / layout.stdlib
    unused = STDLIB_SKIP | layout.foreign
    stdlib = set()
    for folder, folders, files in os.walk(base):
        parts = Path(folder).relative_to(base).parts
        folders[:] = [f for f in folders if f not in {"__pycache__", "test"} and (parts or f not in unused)]
        stdlib |= {PurePosixPath(*parts, f).as_posix() for f in files
                   if (parts or f not in unused) and not f.endswith(".orig")}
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
    names = set(names)
    for folder in {PurePosixPath(n).parent for n in names}:
        (target / folder).mkdir(parents=True, exist_ok=True)
    for name in names:
        old, new = source / name, target / name
        # A link whose target ships too stays a link. Two copies of one macOS library would both be loaded.
        if old.is_symlink() and (PurePosixPath(name).parent / os.readlink(old)).as_posix() in names:
            new.symlink_to(os.readlink(old))
        else:
            shutil.copyfile(old, new)
            if os.access(old, os.X_OK):
                new.chmod(0o755)


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def native_digests(folder, names, layout):
    return {n: digest(folder / n) for n in sorted(names) if layout.is_native(n) and not (folder / n).is_symlink()}


def slim_engine(source, target, layout=WINDOWS):
    keep, stdlib, outside = select(source, layout)
    copy(source, target, keep)
    if layout is MACOS:
        shutil.copyfile(source.parent / "packages.txt", target / "packages.txt")     # beside Resources in FreeCAD.app
    lib = target / "stdlib-build"
    copy(source / layout.stdlib, lib, stdlib)
    compile_tree(lib, "unchecked-hash")
    sourceless(lib)
    pack(lib, [p.relative_to(lib).as_posix() for p in lib.rglob("*") if p.is_file()], target / layout.archive)
    shutil.rmtree(lib)
    for folder in ("Mod", "Ext", layout.packages):
        compile_tree(target / folder, "unchecked-hash")
        # The engine reads Init.py and InitGui.py as text.
        sourceless(target / folder, lambda p: p.name in {"Init.py", "InitGui.py"})
    return {"workbenches": sorted(MODS), "native_files": native_digests(target, keep, layout), "system_libraries": outside}


# ------------------------------------------------------------------------------------------------ runtime packages
# Wheel content that no worker, renderer or MCP path loads. Everything else in site/ ships.
SITE_SKIP_TOP = {"pythonwin", "win32comext", "win32com", "adodbapi", "isapi", "include", "share", "bin", "PyWin32.chm",
                 "pythoncom.py", "pywin32.pth", "pywin32.version.txt", "manifold3d.pyi"}
SITE_SKIP_PARTS = {"tests", "test", "testing_data", "Demos", "demos", "benchmarks", "f2py", "_pyinstaller", "distutils"}
SITE_SKIP_SUFFIX = {".pyi", ".pxd", ".pyx", ".lib", ".a", ".h", ".c", ".cpp", ".pdb", ".exe", ".typed", ".pys", ".vbs"}
# Without their platform suffix.
SITE_SKIP_FILES = {"PIL/_avif", "PIL/_imagingtk"}
WIN32_KEEP = {"win32api.pyd", "win32job.pyd", "win32event.pyd", "win32process.pyd", "win32file.pyd", "win32pipe.pyd",
              "win32security.pyd", "_win32sysloader.pyd", "License.txt"}
PURE = "pure.zip"
KEEP_SOURCE = {"drjit", "mitsuba"}      # drjit.syntax compiles functions again from their source text


def keep_site(name):
    p = PurePosixPath(name)
    if p.parts[0].endswith(".dist-info"):
        return p.name not in {"RECORD", "INSTALLER", "REQUESTED", "direct_url.json"}
    if p.parts[0] in SITE_SKIP_TOP or name.split(".")[0] in SITE_SKIP_FILES:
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


def bundled_libraries(site, keep):
    """The files of keep without the libraries in .dylibs folders that no kept module loads. macOS wheels carry them."""
    bundled = {n for n in keep if "/.dylibs/" in n}
    queue, used = [n for n in keep - bundled if n.endswith((".so", ".dylib"))], set()
    while queue:
        name = queue.pop()
        package = PurePosixPath(name).parts[0]
        found = {f"{package}/.dylibs/{library}" for library in macho_imports(site / name)} & bundled - used
        used |= found
        queue += found
    return keep - (bundled - used)


def slim_site(source, target, layout=WINDOWS):
    names = [p.relative_to(source).as_posix() for p in source.rglob("*")
             if p.is_file() and "__pycache__" not in p.parts]
    keep = {n for n in names if keep_site(n)}
    if layout is MACOS:
        keep = bundled_libraries(source, keep)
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
    return {"packed": sorted(packed), "native_files": native_digests(target, keep, layout), "omitted": len(names) - len(keep)}


def size(folder):
    files = [p.stat().st_size for p in Path(folder).rglob("*") if p.is_file() and not p.is_symlink()]
    return {"files": len(files), "bytes": sum(files)}


def package_root(stage):
    """The folder with engine/, site/ and root/. On macOS that is inside the app."""
    app = stage / "FormaMill.app/Contents/Resources"
    return (app, MACOS) if app.is_dir() else (stage, WINDOWS)


def slim_package(stage, engine=None):
    """Reduce engine/ and site/ of a staged package in place and record what was kept. Give engine to read an
    unpacked FreeCAD from elsewhere, such as a mounted disk image, instead of from the stage."""
    base, layout = package_root(stage)
    result = {"python": PYTHON}
    before = size(stage)
    if engine is not None:
        extra = size(engine)
        before = {k: before[k] + extra[k] for k in before}
    for part, reduce, given in (("engine", slim_engine, engine), ("site", slim_site, None)):
        source, target = given or base / part, base / (part + ".slim")
        shutil.rmtree(target, ignore_errors=True)
        result[part] = reduce(source, target, layout)
        if given is None:
            shutil.rmtree(source)
        target.rename(base / part)
    # FormaMill's own sources stay readable. Python checks them against a hash, never against the file time.
    compile_tree(base / "root/formamill", "checked-hash")
    # The renderer record lists its files. Keep the entries that still ship unchanged.
    record = stage / "metadata/renderer-runtime.json"
    runtime = json.loads(record.read_text(encoding="utf-8"))
    runtime["files"] = {n: f for n, f in runtime["files"].items() if (base / "site" / n).is_file()}
    runtime["runtime_bytes"] = sum(f["bytes"] for f in runtime["files"].values())
    record.write_text(json.dumps(runtime, indent=2) + "\n", encoding="utf-8")
    offer = stage / "SOURCE-OFFER.txt"
    offer.write_text(reduced_offer(offer.read_text(encoding="utf-8")), encoding="utf-8")
    result["before"], result["after"] = before, size(stage)
    (stage / "metadata/slim-package.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("stage", type=Path, help="A staged package with its full site/")
    cli.add_argument("--engine", type=Path, help="Read the full engine from here instead of from the stage")
    args = cli.parse_args()
    result = slim_package(args.stage.resolve(), args.engine)
    print(json.dumps({"before": result["before"], "after": result["after"]}))


if __name__ == "__main__":
    main()
