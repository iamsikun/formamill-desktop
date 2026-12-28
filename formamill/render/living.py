"""One HTML file with a picture you can relight, repaint and click, or a room you can look around in.

Light adds up. Each group of lamps is rendered alone and stored as its own layer, so any mix of the sliders is still a
correct picture. Repainting works the same way: with one part black and then white, every colour between is a blend.
The browser only adds layers.
"""
from __future__ import annotations

from base64 import b64decode, b64encode
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from . import tone as tones
from .layers import WHITE, mix, pick, unpack, weights  # noqa: F401 (part of this module's interface)

FACES = (((1, 0, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1)), ((0, 1, 0), (0, 0, 1)),
         ((0, -1, 0), (0, 0, 1)), ((0, 0, 1), (0, -1, 0)), ((0, 0, -1), (0, 1, 0)))
PAD = .04                                # each cube face is rendered a little wide, so its denoised edge is cut off
QUALITY = {"draft": (960, 384, 24), "standard": (1600, 1024, 48), "fine": (1920, 1280, 128)}   # edge, face, samples.
# Every picture adds up three or four light groups, each denoised alone, so 48 samples each look like 128.
PAINTS = [("White", "白色", "#EFEDE6"), ("Sand", "沙色", "#CDBB9E"), ("Clay", "陶土", "#A9694C"), ("Sage", "鼠尾草绿", "#8B9A83"),
          ("Forest", "墨绿", "#34473A"), ("Navy", "藏青", "#2B3A52"), ("Graphite", "石墨", "#3A3A3A")]
STAINS = [("Bleached", "漂白", (1.32, 1.42, 1.58)), ("Honey", "蜂蜜", (1.12, .98, .74)), ("Walnut", "胡桃", (.52, .42, .34)),
          ("Smoked", "烟熏", (.27, .25, .24))]
VIEWER = Path(__file__).with_name("viewer.html")


def uri(image, kind="WEBP", **options):
    stream = io.BytesIO()
    image.save(stream, kind, **options)
    return f"data:image/{kind.lower()};base64," + b64encode(stream.getvalue()).decode()


def pack(light, quality=88):
    """(8-bit picture, scale). Bright lamps clip a little; the scale keeps the rest of the range useful."""
    scale = max(float(np.percentile(light, 99.8)), 1e-4)
    data = (np.clip(light / scale, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)
    return data, scale


def crop_face(image, size):
    edge = (image.shape[0] - size) // 2
    return image[edge:edge + size, edge:edge + size]


def atlas(faces):
    return np.concatenate([np.concatenate(faces[:3], axis=1), np.concatenate(faces[3:], axis=1)], axis=0)


def face_pages(page, size):
    """Six square cameras that share the page's eye point."""
    wide = 2 * round(size * PAD / 2)
    fov = float(np.degrees(2 * np.arctan((size + wide) / size)))
    eye = np.asarray(page["eye"], dtype=float)
    return [{"eye": eye.tolist(), "target": (eye + way).tolist(), "up": list(up), "fov": fov, "parallel": False,
             "height": 0., "clip": .02} for way, up in FACES], size + wide


def bake(stage, pages, *, quality="standard", targets=(), aspect=16 / 9, exposure=0., metered=True, tone="photo", progress=print,
         xray=False, samples=None):
    """Render every layer of every page. ``stage`` supplies scenes, cameras and part numbers (SkpStage or BoardStage).
    ``targets`` are {"id", "choices"}. A choice marked ``swap`` is rendered itself, so woods and stones are exact."""
    from .device import flat_colours, on_gpu, trace, wants_colours

    edge, face, spp = QUALITY[quality]
    spp = samples or (spp if on_gpu() else max(6, spp // 6))
    result = []
    for page in pages:
        around = page.get("around")
        views, w, h = [page], edge, 2 * round(edge / aspect / 2)
        if around:
            views, w = face_pages(page, face)
            h = w
        result.append({"page": page, "views": views, "size": (w, h), "layers": [], "pictures": [], "dark": set()})
    passes = [("base", None, None)]
    for t in targets:
        if any(not c.get("swap") for c in t["choices"]):
            passes += [("black", t["id"], None), ("white", t["id"], None)]
        passes += [("swap", t["id"], n) for n, c in enumerate(t["choices"]) if c.get("swap")]
    if xray:
        passes.append(("xray", None, None))
    lean = max(6, spp // 2)              # the paint passes only say how a finish changes the light
    groups = stage.groups()
    options = {t["id"]: t["choices"] for t in targets}
    done, total = 0, len(passes) * len(groups) * sum(len(r["views"]) for r in result)
    for kind, target, number in passes:
        objects = stage.variant(kind, target, None if number is None else options[target][number])
        if kind == "base":
            for row in result:
                w, h = row["size"]
                pairs = [stage.identify(objects, stage.sensor(v, *((w, h) if row["page"].get("around") else (w // 2, h // 2))), row["page"])
                         for v in row["views"]]
                row["ids"], row["table"] = join_ids(pairs, face if row["page"].get("around") else None)
        flats = {}
        for row in result:
            row["wanted"] = target is None or any(t["target"] == target for t in row["table"].values())
            if row["wanted"] and wants_colours():
                place = stage.place(row["page"])
                if place not in flats:
                    flats[place] = stage.flat(objects, row["page"])
                row["guides"] = [flat_colours(flats[place], stage.sensor(v, *row["size"]), 4) for v in row["views"]]
            else:
                row["guides"] = [None] * len(row["views"])
        flats.clear()
        for group in groups:
            scenes = {}
            for row in result:
                if not row["wanted"] or kind in ("black", "white", "swap") and group in row["dark"]:
                    done += len(row["views"])
                    continue
                place = stage.place(row["page"])
                if place not in scenes:
                    scenes[place] = stage.lit([group], objects, row["page"])
                path = {"type": "path", "max_depth": 9, "rr_depth": 5, "hide_emitters": bool(row["page"].get("hide_emitters"))}
                parts = []
                for view, colour in zip(row["views"], row["guides"]):
                    parts.append(trace(scenes[place], stage.sensor(view, *row["size"]), row["size"],
                                       lean if kind in ("black", "white") else spp, path, colours=colour)[0])
                    done += 1
                    progress(f"progress {done}/{total}")
                light = atlas([crop_face(p, face) for p in parts]) if row["page"].get("around") else parts[0]
                row["layers"].append({"group": group, "kind": kind, **({"target": target} if target is not None else {}),
                                      **({"option": number} if number is not None else {})})
                row["pictures"].append(light)
                if kind == "base" and float(np.percentile(light, 99.8)) < 2e-5:
                    row["dark"].add(group)       # these lamps do not reach the camera, whatever the finish
    for row in result:
        kept = [n for n, layer in enumerate(row["layers"]) if layer["kind"] != "base" or layer["group"] not in row["dark"]] or [0]
        row["layers"], row["pictures"] = [row["layers"][n] for n in kept], [row["pictures"][n] for n in kept]
        base = sum(p for p, layer in zip(row["pictures"], row["layers"]) if layer["kind"] == "base")
        if row["page"].get("around"):    # expose for the way the visitor first looks, not for the windows behind
            way = np.subtract(row["page"]["target"], row["page"]["eye"])
            facing = np.argsort([-np.dot(way, f[0]) for f in FACES])[:2]
            base = np.concatenate([base[k // 3 * face:(k // 3 + 1) * face, k % 3 * face:(k % 3 + 1) * face] for k in facing])
        stops = (tones.meter(base, target=.30) if metered else 0) + exposure
        row["pictures"] = [p * 2. ** stops for p in row["pictures"]]
        row["stops"] = stops
    return result


def join_ids(pairs, face):
    """One part map for a page. The six faces of a room share one numbering."""
    if face is None:
        return pairs[0]
    table, known, parts = {}, {}, []
    for ids, rows in pairs:
        lookup = np.zeros(max(rows, default=0) + 1, dtype=np.uint16)
        for number, row in rows.items():
            key = json.dumps(row, sort_keys=True)
            if key not in known:
                known[key] = len(known) + 1
                table[known[key]] = row
            lookup[number] = known[key]
        parts.append(crop_face(lookup[ids], face))
    return atlas(parts), table


def desktop_copy(data, baked, folder, edge=1100):
    """Small JPEG layers for the viewer inside the app, whose slim Windows build cannot read WebP. It also keeps every part
    ID, which the shared file never does."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    result = {k: data[k] for k in ("title", "tone", "groups", "targets", "white")} | {"pages": []}
    for n, (page, source) in enumerate(zip(data["pages"], baked)):
        if page["around"]:
            continue                     # looking around is for the browser
        layers = []
        for i, layer in enumerate(page["layers"]):
            image = Image.open(io.BytesIO(b64decode(layer["src"].partition(",")[2]))).convert("RGB")
            image.thumbnail((edge, edge))
            image.save(folder / f"{n}-{i}.jpg", quality=90)
            layers.append({**{k: v for k, v in layer.items() if k != "src"}, "file": f"{n}-{i}.jpg"})
        row = {"name": page["name"], "size": page["size"], "layers": layers}
        links = {int(k): entry["part"] for k, entry in source["table"].items() if entry.get("part")}
        if links:
            ids = source["ids"]
            Image.fromarray(np.stack([ids & 255, ids >> 8, 0 * ids], axis=-1).astype(np.uint8)).save(folder / f"{n}-ids.png")
            row.update(ids=f"{n}-ids.png", links=links)
        result["pages"].append(row)
    (folder / "view.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")


def write(baked, output, *, title, groups, targets=(), names=False, tone="photo", language="zh", offer=None, note=None,
          defaults=None):
    """Write the file. Part names and sizes are left out unless ``names`` is on. ``note`` is one line under the title."""
    pages, thumbs = [], []
    lit = {layer["group"] for row in baked for layer in row["layers"]}
    groups = [g for g in groups if g in lit]     # no slider for lamps that never show
    defaults = {g: 1. for g in groups} | (defaults or {})
    ids = [t["id"] for t in targets]
    for row in baked:
        layers = []
        for picture, layer in zip(row["pictures"], row["layers"]):
            data, scale = pack(picture)
            row.setdefault("packed", []).append(unpack(data, scale))
            info = {"group": layer["group"], "kind": layer["kind"], "scale": round(scale, 6),
                    "src": uri(Image.fromarray(data), quality=86 if layer["kind"] == "base" else 80, method=4)}
            if "target" in layer:
                info["target"] = ids.index(layer["target"])
            if "option" in layer:
                info["option"] = layer["option"]
            layers.append(info)
        table, used = {}, np.zeros(65536, dtype=np.uint16)
        for number, entry in row["table"].items():
            target = ids.index(entry["target"]) if entry["target"] in ids else -1
            text = [entry["label"], entry["finish"], entry.get("size", "")] if names else ["", "", ""]
            if any(text) or target >= 0:
                used[number] = len(table) + 1
                table[len(table) + 1] = [target, *text]
        page = {"name": row["page"]["name"], "layers": layers, "around": bool(row["page"].get("around")),
                "size": [row["pictures"][0].shape[1], row["pictures"][0].shape[0]]}
        if page["around"]:
            way = np.subtract(row["page"]["target"], row["page"]["eye"])
            page["yaw"], page["eye"] = round(float(np.degrees(np.arctan2(way[1], way[0]))), 1), [round(v, 3) for v in row["page"]["eye"]]
        if table:
            numbers = used[row["ids"]]
            page["ids"] = uri(Image.fromarray(np.stack([numbers & 255, numbers >> 8, 0 * numbers], axis=-1).astype(np.uint8)),
                              "PNG", optimize=True)
            page["parts"] = table
        shown = mix(row["packed"], row["layers"], defaults, tone=tone)
        small = Image.fromarray(shown if not page["around"] else shown[:shown.shape[0] // 2, :shown.shape[1] // 3])
        small.thumbnail((224, 126))
        thumbs.append(uri(small.convert("RGB"), "JPEG", quality=72))
        pages.append(page)
    data = {"title": title, "language": language, "tone": tone, "groups": [{"id": g, "value": defaults[g]} for g in groups],
            "pages": pages, "thumbs": thumbs, "white": WHITE,
            "targets": [{k: v for k, v in t.items() if k != "id"} for t in targets], **({"offer": offer} if offer else {}), **({"note": note} if note else {})}
    # Nothing in the data may end the script early or open a tag.
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = VIEWER.read_text(encoding="utf-8")
    if page.count("/*DATA*/null") != 1:
        raise RuntimeError("The viewer template changed.")
    Path(output).write_text(page.replace("/*DATA*/null", text), encoding="utf-8")
    return data


def contents(data):
    """What a customer can read in the file, for the review step before it is shared."""
    parts = [row for page in data["pages"] for row in page.get("parts", {}).values()]
    return {"pictures": len(data["pages"]), "part_names": sorted({r[1] for r in parts if len(r) > 1 and r[1]}),
            "finish_names": sorted({r[2] for r in parts if len(r) > 2 and r[2]}),
            "sizes": any(len(r) > 3 and r[3] for r in parts), "note": data.get("note", ""),
            "customer_choices": [t["label"] for t in data["targets"]]}


def default_choices(textured, zh=True):
    """Finishes a customer can try: stains that keep the grain, then plain paints."""
    rows = [{"name": b if zh else a, "stain": list(v)} for a, b, v in STAINS] if textured else []
    return rows + [{"name": b if zh else a, "paint": c} for a, b, c in PAINTS]
