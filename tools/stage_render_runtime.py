"""Build a private desktop runtime from the locked wheels, never editing the development environment.

Both platforms ship the same subset of the renderer: the plugins below, the processor variant and one graphics variant.
Native binaries that ship are byte-for-byte unmodified. Preserve upstream notices and record the selection.
"""
from __future__ import annotations

import argparse
import csv
from hashlib import file_digest
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
from tempfile import TemporaryDirectory

VERSIONS = {"mitsuba": "3.9.1", "drjit": "1.5.0", "manifold3d": "3.5.5", "pyoidn": "2.5.1.0"}
# Include defaults created internally by Mitsuba as well as the BSDFs, cameras and integrators we request.
PLUGINS = frozenset("""
    aov area bitmap box bumpmap constant d65 dielectric diffuse directional disk envmap gaussian hdrfilm independent
    mask merge null orthographic path perspective principled rawconstant rectangle regular sphere spot srgb thindielectric twosided uniform
""".split())
# OIDN handles CPU arrays only. CUDA tracing and denoising both use Mitsuba/OptiX.
OIDN = {"OpenImageDenoise.dll", "OpenImageDenoise_core.dll", "OpenImageDenoise_device_cpu.dll",
        "tbb12.dll", "tbbbind.dll", "tbbbind_2_0.dll", "tbbbind_2_5.dll",
        "libOpenImageDenoise.dylib", "libOpenImageDenoise_core.2.5.1.dylib",
        "libOpenImageDenoise_device_cpu.2.5.1.dylib", "libtbb.12.dylib"}
VARIANTS = {"mitsuba_alias", "mitsuba_ext", "scalar_rgb", "cuda_ad_rgb", "metal_ad_rgb"}
MACOS = "14.0"                                           # also LSMinimumSystemVersion in package_desktop.sh
PLATFORMS = {"windows": "x86_64-pc-windows-msvc", "macos": "aarch64-apple-darwin"}
REQUIRED = {
    "windows": {"mitsuba/plugins/path.dll", "mitsuba/plugins/aov.dll", "mitsuba/plugins/merge.dll", "mitsuba/embree3.dll",
                "mitsuba/mitsuba_alias.cp311-win_amd64.pyd", "mitsuba/mitsuba_ext.cp311-win_amd64.pyd",
                "manifold3d.cp311-win_amd64.pyd",
                "mitsuba/scalar_rgb.cp311-win_amd64.pyd", "mitsuba/cuda_ad_rgb.cp311-win_amd64.pyd",
                "pyoidn/oidn/bin/OpenImageDenoise_device_cpu.dll"},
    "macos": {"mitsuba/plugins/path.dylib", "mitsuba/plugins/aov.dylib", "mitsuba/plugins/merge.dylib",
              "mitsuba/libembree3.dylib", "mitsuba/mitsuba_alias.cpython-311-darwin.so",
              "mitsuba/mitsuba_ext.cpython-311-darwin.so", "manifold3d.cpython-311-darwin.so",
              "mitsuba/scalar_rgb.cpython-311-darwin.so", "mitsuba/metal_ad_rgb.cpython-311-darwin.so",
              *(f"pyoidn/oidn/lib/{n}" for n in OIDN if n.endswith(".dylib"))},
}


def keep(filename):
    """Allowlist for the pinned wheels of both platforms. Other Python packages are untouched."""
    p = PurePosixPath(filename)
    if p.name.lower().startswith(("license", "notice", "copying", "copyright")):
        return True
    if p.parts[:2] == ("pyoidn", "oidn"):
        return p.name in OIDN
    if p.parts[:1] not in {("mitsuba",), ("drjit",)}:
        return True
    if p.parts[:2] == ("mitsuba", "plugins"):
        return p.suffix in {".dll", ".dylib"} and p.stem in PLUGINS
    if p.parts[:2] == ("mitsuba", "data"):
        return False  # no spectral reconstruction, measured conductor database or sun/sky model
    if p.parent == PurePosixPath("mitsuba") and p.suffix in {".pyd", ".so"}:
        return p.name.split(".")[0] in VARIANTS
    if p.as_posix() == "mitsuba/mitsuba":
        return False  # the command-line program
    if len(p.parts) > 1 and p.parts[1] in {"include", "cmake", "pkgconfig", "mitsuba_stubs"}:
        return False
    return p.suffix not in {".lib", ".pyi", ".pdb"}


def inventory(site):
    for name in VERSIONS:
        for file in sorted(site.glob(name + ".*")):
            if file.is_file():
                yield file.name, file
        for file in sorted((site / name).rglob("*")):
            if file.is_file() and "__pycache__" not in file.parts:
                yield file.relative_to(site).as_posix(), file


def stage_runtime(source, target, platform):
    if target.exists() and any(target.iterdir()):
        raise ValueError("Choose a new stage so a previous wheel cannot shadow the renderer.")
    versions = {d.name.lower(): d.version for d in importlib.metadata.distributions(path=[str(source)])}
    if any(versions.get(n) != v for n, v in VERSIONS.items()):
        raise ValueError("Revalidate the native subset for the new locked versions.")
    excluded = {name: file.stat().st_size for name, file in inventory(source) if not keep(name)}

    def ignore(folder, names):
        prefix = Path(folder).relative_to(source)
        return [item for item in names if (prefix / item).as_posix() in excluded]

    shutil.copytree(source, target, ignore=ignore, dirs_exist_ok=True)
    for name, version in VERSIONS.items():
        record = target / f"{name}-{version}.dist-info" / "RECORD"
        with record.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        with record.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(row for row in rows if row[0] not in excluded)
    files = {}
    for name, file in inventory(target):
        with file.open("rb") as stream:
            files[name] = {"sha256": file_digest(stream, "sha256").hexdigest(), "bytes": file.stat().st_size}
    if REQUIRED[platform] - files.keys():
        raise ValueError(f"Missing native runtime files: {REQUIRED[platform] - files.keys()}")
    return {"versions": VERSIONS, "excluded_bytes": sum(excluded.values()), "excluded": sorted(excluded),
            "runtime_bytes": sum(f["bytes"] for f in files.values()), "files": files}


def install(requirements, stage, platform, base):
    with TemporaryDirectory(prefix="formamill-wheels-") as name:
        source = Path(name)
        subprocess.run(["uv", "pip", "install", "--target", str(source), "--python-version", "3.11",
                        "--python-platform", PLATFORMS[platform], "-r", str(requirements)], check=True,
                       # From macOS 14, NumPy uses Apple's own library. Its build for older systems multiplies single
                       # precision numbers wrongly on recent Apple chips, without any error.
                       env={**os.environ, "MACOSX_DEPLOYMENT_TARGET": MACOS})
        result = stage_runtime(source, base / "site", platform)
    metadata = stage / "metadata"
    metadata.mkdir(exist_ok=True)
    (metadata / "renderer-runtime.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Renderer libraries for {platform}: {result['runtime_bytes']:,} bytes, {result['excluded_bytes']:,} omitted.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("requirements", type=Path)
    cli.add_argument("stage", type=Path)
    cli.add_argument("platform", choices=PLATFORMS)
    cli.add_argument("--base", type=Path, help="Folder for site/ when it is not the stage: Resources in the Mac app")
    args = cli.parse_args()
    install(args.requirements, args.stage, args.platform, args.base or args.stage)
