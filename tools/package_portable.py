"""Build a standalone desktop for Windows or macOS, on a Mac, with FreeCAD and no installers. See docs/portable.md."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from tools import release_metadata, sbom, slim_package
from tools.verify_release_archives import PORTABLE, PORTABLE_INPUTS, mounted, verify


def run(*command, cwd=None, **env):
    subprocess.run(command, check=True, cwd=cwd, env={**os.environ, "COPYFILE_DISABLE": "1", **env})


def photo_python(app, engine):
    """A copy of the engine's Python that may run the machine code Mitsuba writes for itself, for photos only.

    The engine's own files stay as FreeCAD signed them, and every other worker keeps using those.
    """
    copy = app / "Contents/Resources/photo-python"
    shutil.copyfile(engine / "bin/python", copy)
    copy.chmod(0o755)
    run("/usr/bin/codesign", "--force", "--options", "runtime", "--entitlements",
        "desktop/packaging/macos-photo.entitlements", "-s", "-", copy)


def seal(app):
    """Sign the finished app. The engine's own files keep the FreeCAD project's signatures."""
    run("/usr/bin/xattr", "-cr", app)
    run("/usr/bin/codesign", "--force", "--sign", "-", app)
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", app)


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
                slim_package.slim_package(stage)
            run("/usr/bin/zip", "-X", "-q", "-9", "-r", result, ".", cwd=stage)
        else:
            app = stage / "FormaMill.app"
            engine = app / "Contents/Helpers/FreeCAD.app"
            try:
                with mounted(source) as image:
                    upstream = image.root / "FreeCAD.app"
                    run(*build, "macos", stage, "--portable", FORMAMILL_ENGINE_APP=str(upstream) if full_engine else "")
                    contents = upstream / "Contents/Resources"
                    sbom.build(app / "Contents/Resources/site", stage / "metadata", conda=contents / "conda-meta",
                               binary=[source])
                    if not full_engine:
                        slim_package.slim_package(stage, contents)
                    photo_python(app, contents)
                    if full_engine:                     # FreeCAD signs some files through attributes, which must stay
                        run("/usr/bin/codesign", "--force", "--sign", "-", app)
                    else:
                        seal(app)
                (stage / "Applications").symlink_to("/Applications")
                run("hdiutil", "create", "-quiet", "-volname", "FormaMill Portable", "-srcfolder", stage,
                    "-fs", "HFS+", "-format", "ULMO", result)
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
                        help="Ship all of FreeCAD, including FEM, CAM and BIM (several times the size)")
    args = parser.parse_args()
    print(json.dumps(package(args.platform, args.engine, args.destination, allow_dirty=args.allow_dirty,
                             full_engine=args.full_engine), indent=2))


if __name__ == "__main__":
    main()
