"""Unpack FreeCAD's official portable Windows build, unmodified, into a Windows stage as `engine/`.

The archive is the `.7z` published on https://github.com/FreeCAD/FreeCAD/releases/tag/1.1.4. It is read with
libarchive's `bsdtar`, which ships with both Windows 10+ (System32\\tar.exe) and macOS (/usr/bin/tar), so the
Windows package can be staged on either machine with no extra tool. The unpacked tree is pinned file by file.
"""
import argparse
from hashlib import file_digest, sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys

ARCHIVE = "FreeCAD_1.1.4-Windows-x86_64-py311.7z"
ARCHIVE_SHA256 = "4828741fc91ee37fafcdb97a1abacb18b04ba451ac4372d9ff7a7349b36f4d6d"
TOP = "FreeCAD_1.1.4-Windows-x86_64-py311"
ENGINE = "engine"
# Every regular file under engine/, as `tree_digest` computes it. Pinned from a fresh unpack of ARCHIVE.
ENGINE_FILES = 35582
ENGINE_TREE_SHA256 = "9b868eb70aad8dfd924fe49ed39abddf3bf0120364e4d99839a1b3738f5d5005"


def tree_digest(entries):
    """SHA-256 over sorted `relative/posix/path NUL sha256` lines of (path, file digest) pairs."""
    lines = sorted(f"{path}\0{digest}\n" for path, digest in entries)
    return len(lines), sha256("".join(lines).encode("utf-8")).hexdigest()


def folder_entries(root):
    for folder, _, files in os.walk(root):
        for name in files:
            path = Path(folder) / name
            with path.open("rb") as stream:
                yield path.relative_to(root).as_posix(), file_digest(stream, "sha256").hexdigest()


def bsdtar():
    if os.name == "nt":
        tool = Path(os.environ["SystemRoot"]) / "System32" / "tar.exe"
    else:
        tool = Path(shutil.which("bsdtar") or "/usr/bin/tar")
    version = subprocess.run([str(tool), "--version"], capture_output=True, text=True).stdout
    if "bsdtar" not in version:
        raise SystemExit(f"{tool} is not libarchive bsdtar; it cannot read the FreeCAD .7z archive.")
    return tool


def stage(archive, target):
    with archive.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != ARCHIVE_SHA256:
            raise SystemExit(f"{archive} is not the pinned FreeCAD 1.1.4 portable archive.")
    engine = target / ENGINE
    unpack = target / ".engine-unpack"
    for path in (engine, unpack):
        if path.exists():
            shutil.rmtree(path)
    unpack.mkdir(parents=True)
    # Windows tar.exe takes ANSI arguments, so a Chinese folder name in either path would break -C or -f. Run it in
    # the target folder and hand it the archive on stdin: no path goes through its command line.
    with archive.open("rb") as stream:
        subprocess.run([str(bsdtar()), "-xf", "-"], stdin=stream, cwd=unpack, check=True)
    (unpack / TOP).rename(engine)
    unpack.rmdir()
    count, digest = tree_digest(folder_entries(engine))
    if (count, digest) != (ENGINE_FILES, ENGINE_TREE_SHA256):
        raise SystemExit(f"Unpacked engine does not match the pin: {count} files, tree {digest}.")
    return count, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help=ARCHIVE)
    parser.add_argument("stage", type=Path, help="Windows stage folder; the engine lands in <stage>/engine")
    args = parser.parse_args()
    count, digest = stage(args.archive, args.stage)
    print(f"engine: {count} files, tree {digest}")


if __name__ == "__main__":
    sys.exit(main())
