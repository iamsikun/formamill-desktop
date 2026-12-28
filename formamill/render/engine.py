"""Worker-only path tracing, denoising and display conversion. Never loaded into FreeCAD."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

import drjit as dr
import mitsuba as mi
import numpy as np
from PIL import Image

from ..domain import digest
from . import boards, dimensions, settings
from .camera import Layout, camera
from .scene import Scene, stage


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


def denoise_cpu(pixels, preview):
    import pyoidn
    return pyoidn.denoise(np.ascontiguousarray(pixels, dtype=np.float32),
                          hdr=True, quality="balanced" if preview else "high")


def render_rgb(scene, eye, integrator, spp, seed):
    """Return linear RGB for our three-channel HDR film, including visibility passes."""
    if sys.platform != "darwin" or mi.variant() != "scalar_rgb":
        return np.array(mi.render(scene, sensor=eye, integrator=integrator, spp=spp, seed=seed))
    # The signed FreeCAD Python on macOS cannot run the JIT bitmap converter used by
    # HDRFilm.develop(). Read the raw scalar accumulation and normalize the RGB sums here.
    integrator.render(scene, sensor=eye, spp=spp, seed=seed, develop=False)
    rgbw = np.asarray(eye.film().develop(raw=True))
    if rgbw.ndim != 3 or rgbw.shape[-1] != 4:
        raise RuntimeError("Expected an RGB film with a sample weight channel.")
    weight = rgbw[..., 3:]
    return rgbw[..., :3] / np.where(weight == 0, 1.0, weight)


def trace(scene, cam, size, quality, gpu):
    start_time = time.perf_counter()
    w, h = size
    eye = sensor(cam, w, h)
    spp = ({"preview": 12, "standard": 64, "print": 160} if gpu else
           {"preview": 5, "standard": 20, "print": 64})[quality]
    path = {"type": "path", "max_depth": 7 if quality == "preview" else 10, "rr_depth": 4,
            "hide_emitters": cam["hide_emitters"]}
    if not gpu:
        # The scalar AOV integrator is disproportionately expensive. The CPU filter uses RGB alone.
        raw = render_rgb(scene, eye, mi.load_dict(path), spp, 197)
        traced = time.perf_counter()
        pixels = denoise_cpu(raw, quality == "preview")
        return pixels, spp, traced - start_time, time.perf_counter() - traced
    integrator = mi.load_dict({"type": "aov", "aovs": "albedo:albedo,normals:sh_normal", "beauty": path})
    # Dr.Jit works in wavefronts. Avoid allocating hundreds of millions of paths at once.
    batch = min(spp, max(1, 4_200_000 // (w * h)))
    result = None
    for start in range(0, spp, batch):
        n = min(spp - start, batch)
        sample = mi.render(scene, sensor=eye, integrator=integrator, spp=n, seed=197 + start)
        result = sample * (n / spp) if result is None else result + sample * (n / spp)
        dr.eval(result)
    dr.sync_thread()
    traced = time.perf_counter()
    denoise = mi.OptixDenoiser([w, h], albedo=True, normals=True)
    result = denoise(result[:, :, :3], result[:, :, 3:6], result[:, :, 6:9],
                     to_sensor=eye.world_transform().inverse())
    return np.array(result), spp, traced - start_time, time.perf_counter() - traced


def display(data, stops):
    """Soft shoulder in scene linear, then sRGB. Keep white paint and stone distinct."""
    image = np.empty(data.shape, dtype=np.uint8)
    for y in range(0, len(data), 256):
        rgb = np.maximum(data[y:y + 256] * (2. ** stops), 0)
        x = rgb * .72
        film = (x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14)
        srgb = np.where(film < .0031308, 12.92 * film, 1.055 * film ** (1 / 2.4) - .055)
        image[y:y + 256] = np.rint(255 * np.clip(srgb, 0, 1)).astype(np.uint8)
    return Image.fromarray(image)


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


def mask_coverage(scene, cam, size, gpu):
    """A one-bounce visibility pass. A white hit includes transparent panes, down to their real contour."""
    w, h = size
    eye = sensor(cam, w, h)
    integrator = mi.load_dict({"type": "path", "max_depth": 1})
    samples = 4 if gpu else 2
    batch = min(samples, max(1, 4_200_000 // (w * h))) if gpu else samples
    coverage = np.ones((h, w), dtype=np.float32)
    for start in range(0, samples, batch):
        n = min(samples - start, batch)
        result = render_rgb(scene, eye, integrator, n, 197 + start)
        coverage -= result[:, :, 0] * (n / samples)
    return np.rint(255 * np.clip(coverage, 0, 1)).astype(np.uint8)


def write_mask(scene, foreground, cam, size, output, view, gpu):
    mask = mask_coverage(scene, cam, size, gpu)
    path = output / (view + "-mask.png")
    Image.fromarray(mask).save(path)
    info = {"mask": path.name, "mask_sha256": checksum(path)}
    if foreground is not None:
        combined = np.maximum(mask, mask_coverage(foreground, cam, size, gpu))
        if not np.array_equal(combined, mask):
            path = output / (view + "-foreground.png")
            Image.fromarray(combined).save(path)
            info.update(foreground=path.name, foreground_sha256=checksum(path))
    return info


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
    gpu = device == "cuda" or (device == "auto" and dr.has_backend(dr.JitBackend.CUDA))
    mi.set_variant("cuda_ad_rgb" if gpu else "scalar_rgb")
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
        "denoiser": "OptiX" if gpu else "Open Image Denoise",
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
        cam = camera(layout, recipe, view, size[0] / size[1])
        mode = ("elevation" if view == "elevation" else
                "open" if cam["eye"][2] >= source.ceiling_height - .005 or view == "high" else "interior")
        if layout.canvas:
            mode = "open" if layout.canvas["back"][2] > .0001 else "elevation"
        if mode not in scenes:
            scenes[mode] = source.for_camera(mode)
        scene = scenes[mode]
        cam["set"] = mode
        # At extreme camera rotations or fields of view a softbox may be seen from the front.
        cam["hide_emitters"] = mode != "interior" or (
            abs(recipe.get("angle", 32 if view == "detail" else layout.angle())) + .5 * cam["fov"] > 45)
        pixels, samples, tracing, denoising = trace(scene, cam, size, recipe["quality"], gpu)
        info = write_image(display(pixels, recipe["exposure"]), output, view)
        if mask is not None:
            info.update(write_mask(mask, foreground, cam, size, output, view, gpu))
        seconds = round(time.perf_counter() - started, 3)
        manifest["views"][view] = {**info, **cam, "seconds": seconds, "samples": samples,
                                   "trace_seconds": round(tracing, 3), "denoise_seconds": round(denoising, 3)}
        print(f"{view} / {seconds}s", flush=True)
    (output / "render-manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                                encoding="utf-8")
    return manifest
