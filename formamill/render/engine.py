"""Worker-only path tracing, denoising and display conversion. Never loaded into FreeCAD."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import time

import mitsuba as mi
import numpy as np
from PIL import Image

from ..domain import digest
from . import boards, dimensions, room, settings
from .camera import Layout, camera
from .device import BATCH, DENOISERS, choose, develop, flat_colours, on_gpu, trace, wants_colours
from .scene import Scene, stage
from .tone import to_bytes


def sensor(cam, w, h):
    transform = mi.ScalarTransform4f.look_at(origin=cam["eye"], target=cam["look"], up=cam["up"])
    extra = {}
    if cam["type"] == "orthographic":
        transform = transform @ mi.ScalarTransform4f.scale([cam["scale"], cam["scale"], 1])
    else:
        extra = {"fov": cam["fov"], "fov_axis": "x", "principal_point_offset_y": cam["shift"]}
    return mi.load_dict({"type": cam["type"], "to_world": transform, "near_clip": .0001, "far_clip": 5000.,
                         "sampler": {"type": "independent"},
                         "film": {"type": "hdrfilm", "width": w, "height": h,
                                  "rfilter": {"type": "box"}, "pixel_format": "rgb"}, **extra})


SAMPLES = {True: {"preview": 12, "standard": 64, "print": 160}, False: {"preview": 5, "standard": 16, "print": 56}}


def path_integrator(quality, hide):
    return {"type": "path", "max_depth": 7 if quality == "preview" else 10, "rr_depth": 4, "hide_emitters": hide}


def display(data, stops, tone="photo"):
    """Soft shoulder in scene linear, then sRGB. Keep white paint and stone distinct."""
    return Image.fromarray(to_bytes(data, stops, tone))


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def write_image(image, output, name):
    file = output / (name + ".png")
    image.save(file, compress_level=4)
    # One directly viewable image for MCP clients, kept within the 64 KiB read_artifact limit.
    preview = output / (name + "-preview.jpg")
    image.thumbnail((640, 480), Image.Resampling.LANCZOS)
    for quality in (87, 76, 58, 40):
        image.save(preview, quality=quality, optimize=True)
        if preview.stat().st_size <= 65536:
            break
    else:
        image.thumbnail((320, 240), Image.Resampling.LANCZOS)
        image.save(preview, quality=50, optimize=True)
    return {"file": file.name, "sha256": checksum(file),
            "preview": preview.name, "preview_sha256": checksum(preview)}


def mask_coverage(scene, cam, size):
    """A one-bounce visibility pass. A white hit includes transparent panes, down to their real contour."""
    w, h = size
    eye = sensor(cam, w, h)
    integrator = mi.load_dict({"type": "path", "max_depth": 1})
    samples = 4 if on_gpu() else 2
    batch = min(samples, max(1, BATCH // (w * h))) if on_gpu() else samples
    coverage = np.ones((h, w), dtype=np.float32)
    for start in range(0, samples, batch):
        n = min(samples - start, batch)
        result = develop(scene, eye, integrator, n, 197 + start)
        coverage -= result[:, :, 0] * (n / samples)
    return np.rint(255 * np.clip(coverage, 0, 1)).astype(np.uint8)


def write_mask(scene, foreground, cam, size, output, view):
    mask = mask_coverage(scene, cam, size)
    path = output / (view + "-mask.png")
    Image.fromarray(mask).save(path)
    info = {"mask": path.name, "mask_sha256": checksum(path)}
    if foreground is not None:
        combined = np.maximum(mask, mask_coverage(foreground, cam, size))
        if not np.array_equal(combined, mask):
            path = output / (view + "-foreground.png")
            Image.fromarray(combined).save(path)
            info.update(foreground=path.name, foreground_sha256=checksum(path))
    return info


def shot(source, view, aspect):
    """The camera for one view, which set it needs and whether the off-camera softboxes must be hidden."""
    recipe, layout = source.recipe, source.layout
    saved = view == "overview" and recipe.get("camera")
    cam = room.camera(source, recipe["camera"], aspect) if saved else camera(layout, recipe, view, aspect)
    mode = ("elevation" if view == "elevation" else
            "open" if cam["eye"][2] >= source.ceiling_height - .005 or view == "high" else "interior")
    if layout.canvas:
        mode = "open" if layout.canvas["back"][2] > .0001 else "elevation"
    # At extreme camera rotations or fields of view a softbox may be seen from the front.
    hide = bool(saved) or mode != "interior" or (
        abs(recipe.get("angle", 32 if view == "detail" else layout.angle())) + .5 * cam["fov"] > 45)
    if room.of(source):                  # the open side of a room holds one softbox, and the sky must stay visible
        hide = False
    return {**cam, "mode": mode, "hide_emitters": hide, "open_walls": room.open_sides(source, cam["eye"])}


def render(compiled, options, output, *, device="auto", artwork=None, sample=None, input_sha256=None):
    prepared = time.perf_counter()
    recipe = settings(options, compiled, local=True)
    rows = boards(compiled)
    from .aisle import find_aisle
    aisle = find_aisle(rows) if "focus" not in recipe and "canvas_view" not in recipe else None
    layout = Layout(rows, recipe.get("focus"), recipe["isolate"], recipe.get("canvas_view"), aisle,
                    [r for r in compiled.get("visual", {}).get("placements", []) if r["part"] == "leg"])
    rows = layout.rows
    size = dimensions(recipe)
    device = choose(device)
    print(f"Mitsuba {mi.__version__} / {mi.variant()} / {len(rows)} parts", flush=True)
    geometry = time.perf_counter()
    source = Scene(layout, recipe, compiled, artwork, sample)
    stage(source)
    built = time.perf_counter()
    source.build()
    mask = source.mask_scene() if recipe["product_mask"] else None
    foreground = source.mask_scene(with_props=True) if mask is not None and source.props else None
    scenes = {}
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {
        "project_id": compiled["project_id"], "revision": compiled["revision"],
        "manufacturing_digest": compiled["manufacturing_digest"], "compiler_version": compiled["compiler_version"],
        "input_sha256": input_sha256 or digest(compiled),
        "engine": "Mitsuba", "engine_version": mi.__version__, "variant": mi.variant(),
        "denoiser": DENOISERS[device],
        "setup_seconds": {"device": round(geometry - prepared, 3), "geometry": round(built - geometry, 3),
                          "materials_bvh": round(time.perf_counter() - built, 3)},
        "renderer_source_sha256": digest({p.name: checksum(p) for p in Path(__file__).parent.glob("*.py")}),
        "dimensions": list(size), "part_ids": sorted(source.finishes),
        "materials": dict(Counter(r["material"] for r in rows)), "resolved_finishes": source.finishes,
        "staging": source.staging, "assets": source.materials.assets,
        "settings": recipe, "settings_sha256": digest(recipe), "views": {},
    }
    for view in recipe["views"]:
        started = time.perf_counter()
        cam = shot(source, view, size[0] / size[1])
        mode, walls = cam.pop("mode"), cam.pop("open_walls")
        if (mode, walls) not in scenes:
            scenes[mode, walls] = (source.for_camera(mode, open_walls=walls),
                                   source.flat_scene(mode, walls) if wants_colours() else None)
        scene, flat = scenes[mode, walls]
        cam["set"] = mode
        samples = SAMPLES[on_gpu()][recipe["quality"]]
        fast = recipe["quality"] == "preview"
        colours = flat and flat_colours(flat, sensor(cam, *size), 2 if fast else 6)
        pixels, tracing, denoising = trace(scene, sensor(cam, *size), size, samples,
                                           path_integrator(recipe["quality"], cam["hide_emitters"]),
                                           fast=fast, colours=colours)
        image = display(pixels, recipe["exposure"], recipe["tone"])
        info = {}
        if recipe["facts"]:
            from .facts import label, measure, save_label
            ids, table = source.identify(scene, sensor(cam, *size))
            info["facts"] = measure(source, cam, np.asarray(image), ids, table)
            save_label(label(image, ids, table), output / (view + "-labels.jpg"))
            info["labels_sha256"] = checksum(output / (view + "-labels.jpg"))
        info.update(write_image(image, output, view))
        if mask is not None:
            info.update(write_mask(mask, foreground, cam, size, output, view))
        seconds = round(time.perf_counter() - started, 3)
        manifest["views"][view] = {**info, **cam, "seconds": seconds, "samples": samples,
                                   "trace_seconds": round(tracing, 3), "denoise_seconds": round(denoising, 3)}
        print(f"{view} / {seconds}s", flush=True)
    (output / "render-manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                                encoding="utf-8")
    return manifest
