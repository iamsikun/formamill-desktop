"""Make one HTML file from a design: a living photo a customer can relight and repaint, or a room to walk through.

    python -m formamill.render.share bom.json output --job job.json

{"mode": "living" | "walk" | "looks", "settings": {...}, "repaint": ["fronts"], "names": false, "note": "..."}
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from ..agent_commands import BOOL, array, check, choices, number, record
from ..domain import DesignError, compile_project
from . import SLOTS, dimensions

TEXT = {"type": "string", "maxLength": 200}
SCHEMA = record({"mode": choices("living", "walk", "looks")}, {
    "settings": {"type": "object"}, "repaint": array(choices(*SLOTS), 0, 3), "xray": BOOL, "around": BOOL, "names": BOOL,
    "note": TEXT, "title": TEXT, "language": choices("zh", "zh-Hant", "en"),
    "offer": {"type": "object"}, "ideas": array({"type": "object"}, 1, 30), "count": number(1, 27), "seed": number(0, 10**6)})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--job", type=Path, required=True)
    p.add_argument("--artwork", type=Path)
    p.add_argument("--sample", type=Path)
    p.add_argument("--device", choices=("auto", "cpu", "cuda", "metal"), default="auto")
    args = p.parse_args(argv)
    data = json.loads(args.input.read_text(encoding="utf-8"))
    compiled = data if "parts" in data else compile_project(data)
    if args.output.exists() and any(args.output.iterdir()):
        p.error("Choose an empty output folder to keep previous images safe.")
    args.output.mkdir(parents=True, exist_ok=True)
    try:
        spec = json.loads(args.job.read_text(encoding="utf-8"))
        check(SCHEMA, spec, "share")
        from .device import choose
        device = choose(args.device)
        manifest = {"living": living, "walk": walk, "looks": looks}[spec["mode"]](
            compiled, spec, args.output, sample=args.sample, artwork=args.artwork)
    except DesignError as exc:
        print(f"error {exc}", file=sys.stderr, flush=True)
        return 2
    manifest.update(mode=spec["mode"], device=device, revision=compiled["revision"], manufacturing_digest=compiled["manufacturing_digest"])
    manifest["files"] = [{"name": f.name, "sha256": sha256(f.read_bytes()).hexdigest()} for f in sorted(args.output.iterdir()) if f.is_file()]
    (args.output / "share-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def living(compiled, spec, output, **images):
    from . import living as photo
    from .board_stage import BoardStage
    from .offer import targets as finish_targets

    stage = BoardStage(compiled, spec.get("settings", {}), **images)
    recipe = stage.recipe
    w, h = dimensions(recipe)
    targets = finish_targets(compiled, recipe, spec.get("repaint", []), spec.get("language", "zh"))
    pages = stage.pages(w / h) + (stage.around() if spec.get("around") else [])
    baked = photo.bake(stage, pages, quality={"preview": "draft", "print": "fine"}.get(recipe["quality"], "standard"), targets=targets,
                       aspect=w / h, exposure=recipe["exposure"], metered=False, xray=spec.get("xray", False),
                       progress=lambda text: print(text, flush=True))
    data = photo.write(baked, output / "living.html", title=spec.get("title") or "FormaMill", groups=stage.groups(), targets=targets,
                       names=spec.get("names", False), note=spec.get("note"), tone=recipe["tone"],
                       language=spec.get("language", "zh"), offer=spec.get("offer"))
    photo.desktop_copy(data, baked, output / "desktop")
    return {"contents": photo.contents(data), "settings": recipe}


def walk(compiled, spec, output, **images):
    from .walk import export
    return export(compiled, spec, output, **images)


def looks(compiled, spec, output, **_):
    from .looks import sheet
    return sheet(compiled, spec, output)


if __name__ == "__main__":
    raise SystemExit(main())
