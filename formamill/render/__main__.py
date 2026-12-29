"""Render a FormaMill project or verified BOM offline. Write the manifest last."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from ..domain import compile_project, encode
from . import ASPECTS, LONG_EDGE, PRESETS, VIEWS, settings


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path, help="saved .fmill project, project.json or bom.json")
    p.add_argument("output", type=Path, help="new or empty folder")
    p.add_argument("--settings", type=Path, help="JSON recipe or a previous render-manifest.json")
    p.add_argument("--preset", choices=PRESETS)
    p.add_argument("--views", nargs="+", choices=VIEWS)
    p.add_argument("--quality", choices=LONG_EDGE)
    p.add_argument("--aspect", choices=ASPECTS)
    p.add_argument("--device", choices=("auto", "cpu", "cuda", "metal"), default=os.environ.get("FORMAMILL_RENDER_DEVICE", "auto"))
    p.add_argument("--artwork", type=Path, help="Local JPEG or PNG gallery print (never a remote URL)")
    p.add_argument("--sample", type=Path, help="Local JPEG or PNG for the sample finish")
    args = p.parse_args(argv)
    raw = args.input.read_bytes()
    if args.input.suffix.lower() == ".fmill":
        from ..storage import load
        data, _ = load(args.input)
        if args.input.read_bytes() != raw:
            p.error("The saved project changed. Please try again.")
    else:
        data = json.loads(raw)
    compiled = data if "parts" in data else compile_project(data)
    options = json.loads(args.settings.read_text(encoding="utf-8")) if args.settings else {}
    if isinstance(options, dict) and "settings" in options and "views" in options:
        options = options["settings"]
    if not isinstance(options, dict):
        p.error("Expected a render settings object.")
    if args.preset and "preset" in options and options["preset"] != args.preset:
        options.update(PRESETS[args.preset])
    options.update({key: vars(args)[key] for key in ("preset", "views", "quality", "aspect") if vars(args)[key]})
    recipe = settings(options, compiled, local=True)
    for f in (args.artwork, args.sample):
        if f and (not f.is_file() or f.stat().st_size > 24 * 1024 * 1024):
            p.error("Choose a local JPEG or PNG file up to 24 MiB.")
    if (args.sample is not None) != ("sample_width_mm" in recipe):
        p.error("Use --sample together with a sample finish in the settings.")
    if args.artwork and not recipe["decor"]:
        p.error("Enable set dressing for a custom print.")
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        p.error("Choose an empty output folder to keep previous images safe.")
    from .engine import render
    with TemporaryDirectory(dir=args.output) as tmp:
        folder = Path(tmp)
        kwargs = {"artwork": args.artwork, "sample": args.sample, "input_sha256": sha256(raw).hexdigest()}
        try:
            render(compiled, recipe, folder, device=args.device, **kwargs)
        except RuntimeError as exc:
            import mitsuba as mi
            if args.device != "auto" or mi.variant() == "scalar_rgb":
                raise
            print(f"GPU unavailable, retrying on CPU: {exc}", file=sys.stderr)
            render(compiled, recipe, folder, device="cpu", **kwargs)
        (folder / "settings.json").write_text(encode(recipe) + "\n", encoding="utf-8")
        manifest = folder / "render-manifest.json"
        for path in folder.iterdir():
            if path != manifest:
                path.replace(args.output / path.name)
        manifest.replace(args.output / manifest.name)


if __name__ == "__main__":
    main()
