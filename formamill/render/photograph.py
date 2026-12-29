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
FLOORS = ("planks", "parquet", "plain", "marble", "concrete", "keep")
TEXT = {"type": "string", "maxLength": 200}
SCHEMA = record({"mode": choices(*MODES)}, {
    "scenes": array(number(0, 999), 1, 60), "rooms": array(number(0, 999), 0, 24), "quality": choices(*WIDTHS),
    "aspect": choices(*SHAPES), "exposure": number(-3, 3, "number"), "tone": choices("photo", "true"),
    "floor": {"type": "string", "maxLength": 48}, "ceiling": BOOL,
    "sun": choices("auto", "morning", "midday", "low", "none"), "lamps": choices("file", "warm", "neutral", "cool"), "edges": BOOL,
    "blur": number(0, 1, "number"), "glow": number(0, 3, "number"), "window": BOOL, "decor": BOOL, "measure": BOOL, "samples": BOOL, "compose": choices("saved", "straight", "eye", "detail"),
    "mine": array(record({"key": TEXT, "name": TEXT, "group": TEXT, "order": TEXT, "swatch": TEXT}, {}), 0, 200),
    "own": {"type": "object"}, "pictures": {"type": "object"},
    "lights": record({}, {k: BOOL for k in ("daylight", "ceiling", "cabinet", "file")}),
    "strength": record({}, {k: number(0, 3, "number") for k in ("daylight", "ceiling", "cabinet", "file")}),
    "materials": {"type": "object", "additionalProperties": TEXT},
    "repaint": array(TEXT, 0, 3), "names": BOOL, "title": TEXT, "folder": BOOL, "auto": BOOL, "offer": {"type": "object"},
    "places": {"type": "array", "maxItems": 12, "items": {"type": "object"}}, "language": choices("zh", "zh-Hant", "en"),
})
DEFAULTS = {"quality": "standard", "aspect": "16:9", "exposure": 0, "tone": "photo", "floor": "planks", "ceiling": True,
            "lights": {}, "strength": {}, "materials": {}, "repaint": [], "names": False, "language": "zh", "rooms": [],
            "sun": "auto", "lamps": "file", "edges": True, "blur": 0, "glow": 1, "window": True, "decor": False, "compose": "saved", "samples": True, "own": {}, "pictures": {}, "mine": []}
TARGET = .25                                             # middle brightness of a photo. Leaves room for shading on white things
STAGE = ("floor", "ceiling", "lights", "materials", "sun", "lamps", "edges", "decor", "own", "pictures")   # what a stage is built from


def job(value):
    check(SCHEMA, value, "photograph")
    from . import recipes
    from .guess import KINDS
    from .library import BUILTIN
    own, pictures = value.get("own", {}), value.get("pictures", {})
    for key, row in pictures.items():
        if not isinstance(row, dict) or set(row) - {"file", "size_mm", "gloss", "kind"} or not isinstance(row.get("file"), str) \
                or type(row.get("size_mm")) not in (int, float) or not 20 <= row["size_mm"] <= 10000 or row.get("kind", "wood") not in KINDS \
                or type(row.get("gloss", .5)) not in (int, float) or not 0 <= row.get("gloss", .5) <= 1:
            raise DesignError(f"{key}: give a picture and its real width in millimetres.")
    value = {**value, "own": {key: recipes.check(recipe) for key, recipe in own.items()}}
    known = {*BUILTIN, *own, *pictures}
    if set(value.get("materials", {}).values()) - {*KINDS, *known}:
        raise DesignError("Choose a library material or a surface kind from: " + ", ".join(KINDS))
    if value.get("floor", "planks") not in {*FLOORS, *known}:
        raise DesignError("Choose a floor from: " + ", ".join(FLOORS) + ", or a library material.")
    result = {**DEFAULTS, **value}
    if result["lights"] and not any(result["lights"].get(k, True) for k in ("daylight", "ceiling", "cabinet", "file")):
        raise DesignError("Leave at least one light on.")
    return result


def prepare(scene, spec):
    """The stage with its cameras and balanced light. What was measured is kept beside the cached file."""
    from .skp_stage import SkpStage

    stage = SkpStage(scene, {k: spec[k] for k in STAGE})
    objects = stage.decorate(stage.objects())
    saved = scene.folder / f"stage-{digest([5, {k: spec[k] for k in STAGE}])[:16]}.json"
    try:
        known = json.loads(saved.read_text(encoding="utf-8"))
        pages, stage.gains, stage.sun = known["pages"], known["gains"], known["sun"]
        stage.level = stage.gains.get("daylight", 1.)
    except (OSError, ValueError, KeyError):
        pages = stage.cameras(objects)
        stage.aim(objects, pages)
        stage.balance(pages, objects)
        saved.write_text(json.dumps({"pages": pages, "gains": stage.gains, "sun": None if stage.sun is None else [float(v) for v in stage.sun]}), encoding="utf-8")
    for group, k in spec["strength"].items():
        stage.gains[group] *= k
    return stage, objects, pages


def _named(name):
    return "".join(c if c.isalnum() or c in " -_" else "-" for c in name).strip()[:60] or "scene"


def run(source, output, spec, cache, *, device="auto"):
    from ..skp_scene import load
    from . import lens, lights
    from .device import Aside, choose, flat_colours, look, on_gpu, rays, wants_colours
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
                "guesses": lights.describe(stage.found) + ([{"id": "sun", "count": 1, "source": "guess"}] if stage.sun is not None else []), "report": scene.info["report"], "files": [],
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
        spp = {"draft": 48, "standard": 128, "fine": 256}[spec["quality"]] if on_gpu() else {"draft": 8, "standard": 24, "fine": 40}[spec["quality"]]
        spp = (32 if on_gpu() else 6) if small else spp
        lit, flat = stage.lit(objects=objects), stage.flat_scene() if wants_colours() else None
        clear, sun = None, stage.sunlit(objects)
        outdoors = view_outside = None
        if spec["window"] and "daylight" in stage.groups() and not stage.found["layout"]:
            sky = stage.emitters("daylight", stage.gains["daylight"])["sky"]
            outdoors, view_outside = lens.outside(stage.opaque(objects), sky), np.array(sky["bitmap"])
        def finished(number, page):
            def then(pixels):
                stops = meter(pixels, target=TARGET) + spec["exposure"]
                if not small:
                    pixels = lens.glow(pixels, stops, lens.GLOW * spec["glow"])
                data = to_bytes(pixels, stops, spec["tone"])
                index = pages.index(page)
                if small:
                    keep(f"{index}.jpg", Image.fromarray(data), quality=82)
                else:
                    keep(f"{index:02d} {_named(page['name'])}.png", Image.fromarray(data), compress_level=4)
                print(f"progress {number}/{len(chosen)}", flush=True)
            return then

        with Aside() as aside:
            for number, page in enumerate(chosen, 1):
                view = page if small else stage.compose(page, spec["compose"])
                looks = [view]
                if spec["blur"] and not small:
                    near = view.get("clip", .02)        # SketchUp cuts away what is closer than this, so do not focus on it
                    depth = look(clear := clear or stage.clear(objects), view, 48, 27, (near,))[2][0][9:18, 16:32]
                    looks = lens.positions(view, spec["blur"], near + float(np.median(depth[depth > 0])) if (depth > 0).any() else 3.)
                eyes = [stage.sensor(p, *size) for p in looks]
                colours = np.mean([flat_colours(flat, eye, max(1, (4 if on_gpu() else 2) // len(eyes))) for eye in eyes], axis=0) if flat else None
                sky = outdoors
                if sky and on_gpu() and not small and not lens.seen(sky, stage.sensor(view, size[0] // 4, size[1] // 4)):
                    sky = None
                aside.do(rays(lit, eyes, size, spp, {"type": "path", "max_depth": 6 if small else 10, "rr_depth": 5}, fast=small, colours=colours,
                              sun=sun, sky=sky, hold=lambda raw: lens.window(view_outside, meter(raw, target=TARGET) + spec["exposure"]))[0], finished(number, page))
    manifest["seconds"] = round(time.perf_counter() - started, 1)
    (output / "photo-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest


def _tour(stage, objects, pages, spec, output, cache):
    """Ticked scenes are the places to stop. With ``auto``, or none ticked, good places are found."""
    from .tour import make, story
    from .tour.space import from_sketch, sample

    places = spec.get("places") or ([] if spec.get("auto") else [{"scene": n} for n in spec.get("scenes", [])[:story.MAX_PLACES]])
    words = story.story({"title": spec.get("title", ""), "language": spec["language"], "places": places, "names": False, "measure": spec.get("measure", False)})
    rows = _targets(stage, spec)
    for row in rows:
        row["choices"] = [{**c, "material": sample(c["key"], spec["own"], spec["pictures"])} if "key" in c else c for c in row["choices"]]
    space = from_sketch(stage, objects, pages, rows, spec["window"])
    key = [stage.scene.folder.name, {k: spec[k] for k in (*STAGE, "strength")}]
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
                mean = pixels[::4, ::4].reshape(-1, 3).mean(axis=0)
                colour = np.rint(255 * np.where(mean < .0031308, 12.92 * mean, 1.055 * mean ** (1 / 2.4) - .055)).astype(int).tolist()
            own = stage.dresses[index]
            if own.material is None and not own.why == "person":
                guessed = own.kind, own.why
            else:                                        # what we would say without the person's choice
                guessed = kind(m["name"]), "name" if kind(m["name"]) else ""
            rows.append({"name": m["name"], "color": "#%02x%02x%02x" % tuple(colour), "kind": guessed[0], "why": guessed[1],
                         "picture": "picture" in m, "area_m2": round(size, 1), "glass": stage._glass(index)})
    return rows


def _plain_label(name, number, zh):
    """What a customer reads instead of the file's own material name."""
    from .guess import kind
    metal, words = ("Metal", "金属"), {"wood": ("Wood", "木饰面"), "marble": ("Stone", "石材"), "fabric": ("Fabric", "布料"), "tile": ("Tile", "瓷砖")}
    words.update(dict.fromkeys(("steel", "brass", "chrome"), metal))
    return f"{words.get(kind(name), ('Finish', '材质'))[zh]} {number}"


# Library materials offered for each kind of surface in a tour.
SAMPLES = {"wood": ("oak-natural", "oak-smoked", "walnut-warm"), "marble": ("marble-white", "marble-black", "terrazzo"), "tile": ("tile-white", "tile-green", "tile-stone"),
           "fabric": ("linen-natural", "wool-grey", "boucle-white"), "leather": ("leather-tan", "leather-black", "linen-natural"),
           "steel": ("steel-brushed", "brass-brushed", "metal-black"), "brass": ("brass-brushed", "steel-brushed", "metal-black"),
           "floor": ("boards-oak", "boards-herringbone", "tile-stone"), None: ("oak-natural", "walnut-warm", "marble-white")}


def samples(kind, language, mine=()):
    """Rows a visitor can choose. ``order`` names a product that can be bought, or nothing. ``mine`` are the person's own."""
    from .library import BUILTIN, words
    from .recipes import face
    wanted = {BUILTIN[k]["group"] for k in SAMPLES.get(kind, SAMPLES[None])}
    own = [{k: m[k] for k in ("name", "key", "order", "swatch")} for m in mine if m["group"] in wanted][:6]
    return own + [{"name": words(k, BUILTIN[k], language), "key": k, "order": BUILTIN[k].get("product", "") if BUILTIN[k]["status"] == "order" else "",
             "swatch": face(BUILTIN[k]["recipe"])}
            for k in SAMPLES.get(kind, SAMPLES[None])]


def targets(materials, names, language="zh", show_names=False, library=False, mine=()):
    """What a customer may repaint, from rows of ``_materials``. ``floor`` is the floor we added. ``library`` adds real
    materials, which a tour can show and flat photos cannot."""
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
        more = samples("floor" if name == "floor" else row["kind"], language, mine) if library else []
        plain = [c for c in living.default_choices(row["picture"], zh) if c["name"] not in {m["name"] for m in more}]
        result.append({"id": name, "label": text, "swatch": row["color"], "choices": more + plain})
    return result


def _targets(stage, spec):
    if "floor" in spec["repaint"] and stage.floor is None:
        raise DesignError("This file already has a floor.")
    index = {m["name"]: i for i, m in enumerate(stage.scene.info["materials"])}
    return [{**t, "id": index.get(t["id"], t["id"])} for t in targets(_materials(stage), spec["repaint"], spec["language"], spec["names"],
                                                                        spec["mode"] == "tour" and spec["samples"], spec["mine"])]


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
