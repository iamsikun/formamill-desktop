"""Make one HTML file from a design: a tour a customer can walk through, or one photo to relight and repaint.

    python -m formamill.render.share bom.json output --job job.json

{"mode": "tour" | "living" | "looks", "settings": {...}, "repaint": ["fronts"], "names": false, "note": "..."}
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
SCHEMA = record({"mode": choices("tour", "living", "looks")}, {
    "settings": {"type": "object"}, "repaint": array(choices(*SLOTS), 0, 3), "xray": BOOL, "around": BOOL, "apart": BOOL, "measure": BOOL, "folder": BOOL,
    "places": {"type": "array", "maxItems": 12, "items": {"type": "object"}}, "names": BOOL,
    "note": TEXT, "title": TEXT, "language": choices("zh", "zh-Hant", "en"),
    "offer": {"type": "object"}, "ideas": array({"type": "object"}, 1, 30), "count": number(1, 27), "seed": number(0, 10**6)})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--job", type=Path, required=True)
    p.add_argument("--artwork", type=Path)
    p.add_argument("--sample", type=Path)
    p.add_argument("--cache", type=Path, help="keep the prepared space here, so new words or places take less time")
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
        manifest = {"tour": tour, "living": living, "looks": looks}[spec["mode"]](
            compiled, spec, args.output, sample=args.sample, artwork=args.artwork, cache=args.cache)
    except DesignError as exc:
        print(f"error {exc}", file=sys.stderr, flush=True)
        return 2
    manifest.update(mode=spec["mode"], device=device, revision=compiled["revision"], manufacturing_digest=compiled["manufacturing_digest"])
    manifest["files"] = [{"name": f.relative_to(args.output).as_posix(), "sha256": sha256(f.read_bytes()).hexdigest()} for f in sorted(args.output.rglob("*")) if f.is_file()]
    (args.output / "share-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


def living(compiled, spec, output, *, cache=None, **images):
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


def tour(compiled, spec, output, *, cache=None, **images):
    from .board_stage import BoardStage
    from .offer import targets as finish_targets
    from .surfaces import named
    from .tour import make, story
    from .tour.space import from_design, painted

    staged = compiled.get("visual", {}).get("staging", {})
    language = spec.get("language", "zh")
    words = story.from_project(staged.get("tour"), language=language, names=spec.get("names", False), apart=spec.get("apart", False), measure=spec.get("measure", False),
                               note=spec.get("note", ""), **{k: spec[k] for k in ("title", "places") if spec.get(k)},
                               **({"finishes": spec["repaint"]} if "repaint" in spec else {}))
    settings = {k: v for k, v in spec.get("settings", {}).items() if k not in ("focus", "camera", "canvas_view", "angle", "product_mask")}
    stage = BoardStage(compiled, {**settings, "views": ["overview"], "isolate": False}, **images, closed=True)
    recipe = stage.recipe
    targets = finish_targets(compiled, recipe, words["finishes"], language, library=True)
    shown = [{**t, "choices": [{**c, "material": painted(stage.source.materials, named(c["finish"], stage.source.made))} if c.get("swap") else c
                               for c in t["choices"]]} for t in targets]
    space = from_design(stage, shown)
    saved = {p["name"]: p for p in space.starts if p.get("saved")}
    look = {k: v for k, v in recipe.items() if k not in ("quality", "views", "exposure")}
    made = make.tour(space, words, saved, output, offer=spec.get("offer"), cache=cache, key=[compiled["revision"], look],
                     quality={"preview": "draft", "print": "fine"}.get(recipe["quality"], "standard"), exposure=recipe["exposure"],
                     folder=spec.get("folder", False), check_facts=story.facts(compiled))
    return {"contents": made, "settings": recipe}


def looks(compiled, spec, output, **_images):
    from .looks import sheet
    return sheet(compiled, spec, output)


if __name__ == "__main__":
    raise SystemExit(main())
