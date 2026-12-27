"""Build a standalone desktop on macOS with FreeCAD and no installers. See docs/portable.md."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import subprocess
import tempfile

from tools import release_metadata, sbom, slim_windows
from tools.verify_release_archives import PORTABLE, PORTABLE_INPUTS, mounted, verify


def run(*command, cwd=None, **env):
    subprocess.run(command, check=True, cwd=cwd, env={**os.environ, "COPYFILE_DISABLE": "1", **env})


def package(platform, source, destination, *, allow_dirty=False, full_engine=False):
    if not __debug__:
        raise RuntimeError("Archive checks require Python assertions.")
    info = release_metadata.build_info()
    if not info["tree_clean"] and not allow_dirty:
        raise ValueError("Commit changes before releasing. Use --allow-dirty only for local previews.")
    source = source.resolve()
    with source.open("rb") as stream:
        if file_digest(stream, "sha256").hexdigest() != PORTABLE_INPUTS[platform]:
            raise ValueError(f"Expected the official FreeCAD 1.1.4 archive for {platform}.")
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    name = PORTABLE[platform]
    with tempfile.TemporaryDirectory(dir=destination, prefix=".formamill-build-") as temporary:
        work = Path(temporary)
        stage = work / "stage"
        result = work / name
        build = ["bash", "tools/package_desktop.sh"]
        if platform == "Windows-x64":
            run(*build, "windows", stage, "--portable", FORMAMILL_ENGINE_7Z=str(source))
            sbom.build(stage / "site", stage / "metadata", binary=[source])
            if not full_engine:
                slim_windows.slim_package(stage)
            run("/usr/bin/zip", "-X", "-q", "-9", "-r", result, ".", cwd=stage)
        else:
            app = stage / "FormaMill.app"
            engine = app / "Contents/Helpers/FreeCAD.app"
            try:
                with mounted(source) as image:
                    run(*build, "macos", stage, "--portable", FORMAMILL_ENGINE_APP=str(image.root / "FreeCAD.app"))
                resources = app / "Contents/Resources"
                sbom.build(resources / "site", stage / "metadata",
                           conda=engine / "Contents/Resources/conda-meta", binary=[source])
                (stage / "Applications").symlink_to("/Applications")
                run("hdiutil", "create", "-quiet", "-volname", "FormaMill Portable", "-srcfolder", stage,
                    "-fs", "HFS+", "-format", "ULFO", result)
            finally:
                # Only the disposable stage needs to be writable for cleanup. The sealed image stays read-only.
                if engine.is_dir():
                    for folder, _, _ in os.walk(engine):
                        os.chmod(folder, 0o700)
        receipt = verify(work, platform, assistant=True, portable=True, allow_dirty=allow_dirty,
                         commit=info["source_commit"])
        result.replace(destination / name)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=PORTABLE)
    parser.add_argument("engine", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--allow-dirty", action="store_true", help="Stamp this as a local development preview")
    parser.add_argument("--full-engine", action="store_true",
                        help="Windows: ship all of FreeCAD, including FEM, CAM and BIM (six times the size)")
    args = parser.parse_args()
    print(json.dumps(package(args.platform, args.engine, args.destination, allow_dirty=args.allow_dirty,
                             full_engine=args.full_engine), indent=2))


if __name__ == "__main__":
    main()
