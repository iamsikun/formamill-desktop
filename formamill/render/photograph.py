"""Photograph a SketchUp file: small pictures of every saved scene, full photos, one living HTML file, or a tour to walk through.

    python -m formamill.render.photograph model.skp output --cache folder --job job.json

The job is JSON: {"mode": "thumbnails" | "photos" | "living" | "tour", "scenes": [0, 3], "quality": "standard", ...}.
Pictures only. Nothing read here becomes a cabinet, a cut list or a price.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

from ..libraries import ensure

ensure()                                                # the app's own process has these libraries only on demand

import numpy as np
from PIL import Image

from ..agent_commands import BOOL, array, check, choices, number, record
from ..domain import DesignError, digest

MODES = ("thumbnails", "photos", "living", "tour")
WIDTHS = {"draft": 960, "standard": 1920, "fine": 3840}
SHAPES = {"16:9": 16 / 9, "3:2": 3 / 2, "4:3": 4 / 3, "1:1": 1., "4:5": 4 / 5, "9:16": 9 / 16}
TEXT = {"type": "string", "maxLength": 200}
SCHEMA = record({"mode": choices(*MODES)}, {
    "scenes": array(number(0, 999), 1, 60), "rooms": array(number(0, 999), 0, 24), "quality": choices(*WIDTHS),
    "aspect": choices(*SHAPES), "exposure": number(-3, 3, "number"), "tone": choices("photo", "true"),
    "floor": choices("planks", "parquet", "plain", "marble", "concrete", "keep"), "ceiling": BOOL,
    "lights": record({}, {k: BOOL for k in ("daylight", "ceiling", "cabinet", "file")}),
    "strength": record({}, {k: number(0, 3, "number") for k in ("daylight", "ceiling", "cabinet", "file")}),
    "materials": {"type": "object", "additionalProperties": TEXT},
    "repaint": array(TEXT, 0, 3), "names": BOOL, "title": TEXT, "folder": BOOL, "auto": BOOL, "offer": {"type": "object"},
    "places": {"type": "array", "maxItems": 12, "items": {"type": "object"}}, "language": choices("zh", "zh-Hant", "en"),
})
DEFAULTS = {"quality": "standard", "aspect": "16:9", "exposure": 0, "tone": "photo", "floor": "planks", "ceiling": True,
            "lights": {}, "strength": {}, "materials": {}, "repaint": [], "names": False, "language": "zh", "rooms": []}


def job(value):
    check(SCHEMA, value, "photograph")
    from .guess import KINDS
    if set(value.get("materials", {}).values()) - set(KINDS):
        raise DesignError("Choose a surface kind from: " + ", ".join(KINDS))
    result = {**DEFAULTS, **value}
    if result["lights"] and not any(result["lights"].get(k, True) for k in ("daylight", "ceiling", "cabinet", "file")):
        raise DesignError("Leave at least one light on.")
    return result


def prepare(scene, spec):
    """The stage with its cameras and balanced light. What was measured is kept beside the cached file."""
    from .skp_stage import SkpStage

    keys = ("floor", "ceiling", "lights", "materials")
    stage = SkpStage(scene, {k: spec[k] for k in keys})
    objects = stage.objects()
    saved = scene.folder / f"stage-{digest({k: spec[k] for k in keys})[:16]}.json"
    try:
        known = json.loads(saved.read_text(encoding="utf-8"))
        pages, stage.gains = known["pages"], known["gains"]
    except (OSError, ValueError, KeyError):
        pages = stage.cameras(objects)
        stage.balance(pages, objects)
        saved.write_text(json.dumps({"pages": pages, "gains": stage.gains}), encoding="utf-8")
    for group, k in spec["strength"].items():
        stage.gains[group] *= k
    return stage, objects, pages


def _named(name):
    return "".join(c if c.isalnum() or c in " -_" else "-" for c in name).strip()[:60] or "scene"


def run(source, output, spec, cache, *, device="auto"):
    from ..skp_scene import load
    from . import lights
    from .device import choose, flat_colours, on_gpu, trace, wants_colours
    from .tone import meter, to_bytes

    started = time.perf_counter()
    device = choose(device)
    print("progress reading", flush=True)
    scene = load(source, cache)
    print("progress staging", flush=True)
    stage, objects, pages = prepare(scene, spec)
    chosen = [pages[i] for i in spec.get("scenes", range(len(pages))) if i < len(pages)]
    if not chosen and not spec["rooms"] and spec["mode"] != "tour":
        raise DesignError("Choose at least one scene.")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"kind": "sketchup-photo", "source": Path(source).name, "source_sha256": scene.folder.name.rsplit("-", 1)[0],
                "settings": spec, "device": device, "scenes": [
                    {"index": i, "name": p["name"], **({"blocked": True} if p.get("blocked") else {})} for i, p in enumerate(pages)],
                "guesses": lights.describe(stage.found), "report": scene.info["report"], "files": [],
                "materials": _materials(stage)}

    def keep(name, image, **options):
        path = output / name
        image.save(path, **options)
        manifest["files"].append({"name": name, "sha256": sha256(path.read_bytes()).hexdigest()})
        print(f"file {name}", flush=True)

    if spec["mode"] == "tour":
        manifest["contents"] = _tour(stage, objects, pages, spec, output, scene.folder)
        for path in sorted(p for p in output.rglob("*") if p.is_file()):
            manifest["files"].append({"name": path.relative_to(output).as_posix(), "sha256": sha256(path.read_bytes()).hexdigest()})
    elif spec["mode"] == "living":
        from . import living
        targets = _targets(stage, spec)
        looks = [{**p, "name": p["name"]} for p in chosen]
        looks += [{**pages[i], "around": True} for i in spec["rooms"] if i < len(pages)]
        baked = living.bake(stage, looks, quality=spec["quality"], targets=targets,
                            aspect=SHAPES[spec["aspect"]], exposure=spec["exposure"],
                            progress=lambda text: print(text, flush=True))
        data = living.write(baked, output / "living.html", title=spec.get("title") or "FormaMill",
                            groups=stage.groups(), targets=targets, names=spec["names"], tone=spec["tone"],
                            language=spec["language"])
        manifest["contents"] = living.contents(data)
        manifest["files"].append({"name": "living.html", "sha256": sha256((output / "living.html").read_bytes()).hexdigest()})
        print("file living.html", flush=True)
    else:
        small = spec["mode"] == "thumbnails"
        width = 320 if small else WIDTHS[spec["quality"]]
        size = width, 2 * round(width / SHAPES["16:9" if small else spec["aspect"]] / 2)
        spp = {"draft": 48, "standard": 192, "fine": 256}[spec["quality"]] if on_gpu() else {"draft": 8, "standard": 24, "fine": 40}[spec["quality"]]
        spp = (32 if on_gpu() else 6) if small else spp
        lit, flat = stage.lit(objects=objects), stage.flat_scene() if wants_colours() else None
        for number, page in enumerate(chosen, 1):
            colours = flat_colours(flat, stage.sensor(page, *size), 4 if on_gpu() else 2) if flat else None
            pixels, _, _ = trace(lit, stage.sensor(page, *size), size, spp,
                                 {"type": "path", "max_depth": 6 if small else 10, "rr_depth": 5}, fast=small, colours=colours)
            data = to_bytes(pixels, meter(pixels, target=.30) + spec["exposure"], spec["tone"])
            index = pages.index(page)
            if small:
                keep(f"{index}.jpg", Image.fromarray(data), quality=82)
            else:
                keep(f"{index:02d} {_named(page['name'])}.png", Image.fromarray(data), compress_level=4)
            print(f"progress {number}/{len(chosen)}", flush=True)
    manifest["seconds"] = round(time.perf_counter() - started, 1)
    (output / "photo-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest


def _tour(stage, objects, pages, spec, output, cache):
    """Ticked scenes are the places to stop. With ``auto``, or none ticked, good places are found."""
    from .tour import make, story
    from .tour.space import from_sketch

    places = spec.get("places") or ([] if spec.get("auto") else [{"scene": n} for n in spec.get("scenes", [])[:story.MAX_PLACES]])
    words = story.story({"title": spec.get("title", ""), "language": spec["language"], "places": places, "names": False})
    space = from_sketch(stage, objects, pages, _targets(stage, spec))
    key = [stage.scene.folder.name, {k: spec[k] for k in ("floor", "ceiling", "lights", "materials", "strength")}]
    return make.tour(space, words, dict(enumerate(pages)), output, offer=spec.get("offer"), cache=cache, key=key, quality=spec["quality"], exposure=spec["exposure"],
                     folder=spec.get("folder", False))


def _materials(stage):
    """Materials by how much surface they cover, with the kind we guessed. A person can correct the list."""
    from .guess import kind

    area = {}
    for data, front, _ in stage.shapes.values():
        pos, tri = data[0], data[3]
        a, b, c = (pos[tri[:, k]] for k in range(3))
        area[front] = area.get(front, 0) + float(np.linalg.norm(np.cross(b - a, c - a), axis=1).sum() / 2)
    rows = []
    for index, size in sorted(area.items(), key=lambda kv: -kv[1])[:40]:
        if index >= 0:
            m = stage.scene.info["materials"][index]
            colour = m["color"]
            if "picture" in m and (pixels := stage._picture(m)[0]) is not None:
                mean = pixels.reshape(-1, 3).mean(axis=0)
                colour = np.rint(255 * np.where(mean < .0031308, 12.92 * mean, 1.055 * mean ** (1 / 2.4) - .055)).astype(int).tolist()
            rows.append({"name": m["name"], "color": "#%02x%02x%02x" % tuple(colour), "kind": kind(m["name"]),
                         "picture": "picture" in m, "area_m2": round(size, 1), "glass": stage._glass(index)})
    return rows


def _plain_label(name, number, zh):
    """What a customer reads instead of the file's own material name."""
    from .guess import kind
    metal, words = ("Metal", "金属"), {"wood": ("Wood", "木饰面"), "marble": ("Stone", "石材"), "fabric": ("Fabric", "布料"), "tile": ("Tile", "瓷砖")}
    words.update(dict.fromkeys(("steel", "brass", "chrome"), metal))
    return f"{words.get(kind(name), ('Finish', '材质'))[zh]} {number}"


def targets(materials, names, language="zh", show_names=False):
    """What a customer may repaint, from rows of ``_materials``. ``floor`` is the floor we added."""
    from . import living
    from .offer import PICTURED
    zh, known, result = language != "en", {m["name"]: m for m in materials}, []
    for number, name in enumerate(names, 1):
        if name == "floor":
            row = {"color": PICTURED["planks"], "picture": True}
            text = "地板" if zh else "Floor"
        elif name in known and not known[name]["glass"]:
            row = known[name]
            text = name if show_names else _plain_label(name, number, zh)
        else:
            raise DesignError(f"This file has no surface called {name}.")
        result.append({"id": name, "label": text, "swatch": row["color"], "choices": living.default_choices(row["picture"], zh)})
    return result


def _targets(stage, spec):
    if "floor" in spec["repaint"] and stage.floor is None:
        raise DesignError("This file already has a floor.")
    index = {m["name"]: i for i, m in enumerate(stage.scene.info["materials"])}
    return [{**t, "id": index.get(t["id"], t["id"])} for t in targets(_materials(stage), spec["repaint"], spec["language"], spec["names"])]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--job", type=Path)
    p.add_argument("--device", choices=("auto", "cpu", "cuda", "metal"), default="auto")
    args = p.parse_args(argv)
    if args.output.exists() and any(args.output.iterdir()):
        p.error("Choose an empty output folder to keep previous images safe.")
    try:
        spec = job(json.loads(args.job.read_text(encoding="utf-8")) if args.job else {"mode": "thumbnails"})
        run(args.source, args.output, spec, args.cache, device=args.device)
    except DesignError as exc:
        print(f"error {exc}", file=sys.stderr, flush=True)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
