"""Choose the renderer's hardware once, and trace on it. NVIDIA first, then Apple, then the processor."""
from __future__ import annotations

import ctypes
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import drjit as dr
import mitsuba as mi
import numpy as np

VARIANTS = {"cuda": "cuda_ad_rgb", "metal": "metal_ad_rgb", "cpu": "scalar_rgb"}
DENOISERS = {"cuda": "OptiX", "metal": "Open Image Denoise", "cpu": "Open Image Denoise"}
BATCH = 4_200_000                        # samples per wavefront, so a GPU never allocates hundreds of millions of paths
METAL_BATCH = 20_500_000                  # Apple chips share the main memory and prefer fewer, larger steps: two samples of a tour photo
ROOMY = 15 * 2**30                       # with this much memory, twice as many


@lru_cache(maxsize=None)
def _card_memory():
    """Bytes on the NVIDIA card, or 0 when its driver does not say."""
    try:
        driver = ctypes.WinDLL("nvcuda.dll") if sys.platform == "win32" else ctypes.CDLL("libcuda.so.1")
        card, size = ctypes.c_int(), ctypes.c_size_t()
        if driver.cuInit(0) or driver.cuDeviceGet(ctypes.byref(card), 0) or driver.cuDeviceTotalMem_v2(ctypes.byref(size), card):
            return 0
        return size.value
    except (OSError, AttributeError):
        return 0


def _batch():
    """Every step costs the same start-up time, so large steps are much faster. Small cards keep small ones."""
    if not wants_colours():
        gigabytes = _card_memory() / 2**30
        return BATCH * (4 if gigabytes > 11 else 2 if gigabytes > 7 else 1)
    return METAL_BATCH * (2 if os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") > ROOMY else 1)


def choose(device="auto"):
    """Set the Mitsuba variant and return cuda, metal or cpu."""
    if device == "auto":
        backend = getattr(dr, "JitBackend", None)
        device = next((name for name, key in (("cuda", "CUDA"), ("metal", "Metal"))
                       if hasattr(backend, key) and VARIANTS[name] in mi.variants()
                       and dr.has_backend(getattr(backend, key))), "cpu")
    mi.set_variant(VARIANTS[device])
    return device


def on_gpu():
    return not mi.variant().startswith("scalar")


def develop(scene, eye, integrator, spp, seed):
    """Every film channel as linear values, normalized."""
    if sys.platform != "darwin" or on_gpu():
        return np.array(mi.render(scene, sensor=eye, integrator=integrator, spp=spp, seed=seed))
    # The signed FreeCAD Python on macOS cannot run the JIT bitmap converter used by
    # HDRFilm.develop(). Read the raw scalar accumulation and normalize the sums here.
    integrator.render(scene, sensor=eye, spp=spp, seed=seed, develop=False)
    raw = np.asarray(eye.film().develop(raw=True))
    if raw.ndim != 3 or raw.shape[-1] < 4:
        raise RuntimeError("Expected an RGB film with a sample weight channel.")
    weight = raw[..., 3:4]
    values = np.concatenate([raw[..., :3], raw[..., 4:]], axis=-1)
    return values / np.where(weight == 0, 1.0, weight)


def flat_colours(scene, eye, spp):
    """Surface colours for the denoiser on a processor. ``scene`` shows each material as plain light, so one ray per
    sample is enough. The renderer's own guide pass costs seven times as much as the picture here. On a GPU that pass is
    cheap, so a scene without any light is read directly."""
    if on_gpu() and not scene.emitters():
        return develop(scene, eye, mi.load_dict({"type": "aov", "aovs": "albedo:albedo"}), spp, 11)[..., -3:]
    return develop(scene, eye, mi.load_dict({"type": "path", "max_depth": 1, "hide_emitters": False}), spp, 11)


def filtered(pixels, albedo=None, normal=None, *, fast=False):
    import pyoidn

    def plain(a):
        return np.ascontiguousarray(a, dtype=np.float32)

    extra = {}
    if albedo is not None:
        extra["albedo"] = np.clip(plain(albedo), 0, 1)
        if normal is not None:
            extra["normal"] = plain(normal)
    return np.maximum(pyoidn.denoise(plain(pixels), **extra, hdr=True, quality="balanced" if fast else "high"), 0)


def wants_colours():
    """OptiX brings its own guides. The other two are sharper behind glass with ``flat_colours``."""
    return not mi.variant().startswith("cuda")


def _part(scene, eye, integrator, spp, seed):
    """Like ``develop``, but the picture stays on the graphics chip until all parts are added up."""
    return mi.render(scene, sensor=eye, integrator=integrator, spp=spp, seed=seed) if on_gpu() else develop(scene, eye, integrator, spp, seed)


class Aside:
    """Finishes a picture (noise, tone, file) beside the tracing of the next one, in order and never more than one behind.
    The denoiser of an NVIDIA card belongs to the main thread, so there only the rest runs aside."""

    def __enter__(self):
        self.pool, self.last = ThreadPoolExecutor(1), None
        return self

    def do(self, finish, then):
        self.wait()
        if not wants_colours():
            done = finish()
            self.last = self.pool.submit(then, done)
        else:
            self.last = self.pool.submit(lambda: then(finish()))

    def wait(self):
        if self.last is not None:
            self.last.result()
            self.last = None

    def __exit__(self, kind, *_):
        try:
            if kind is None:
                self.wait()
        finally:
            self.pool.shutdown()


def trace(scene, eye, size, spp, path, *, fast=False, colours=None, sun=None, sky=None, hold=None):
    """(denoised linear RGB, trace seconds, denoise seconds). ``colours`` comes from flat_colours. Several cameras in
    ``eye`` share the samples, for a soft background.

    ``sun`` is one more scene whose light is added. ``sky`` shows only the view outside, and ``hold(pixels)`` says how much of
    it to keep. It is taken away along the very same rays, before the noise is removed, so window frames stay clean."""
    finish, seconds = rays(scene, eye, size, spp, path, fast=fast, colours=colours, sun=sun, sky=sky, hold=hold)
    start = time.perf_counter()
    return finish(), seconds, time.perf_counter() - start


def rays(scene, eye, size, spp, path, *, fast=False, colours=None, sun=None, sky=None, hold=None):
    """(what removes the noise and returns the picture, trace seconds). See ``trace``. Without an NVIDIA card the noise is
    removed on the processor, so that part may run in another thread while the next picture is traced."""
    start = time.perf_counter()
    eyes = eye if isinstance(eye, list) else [eye]
    eye = eyes[0]
    w, h = size
    cuda = not wants_colours()
    integrator = mi.load_dict({"type": "aov", "aovs": "albedo:albedo,normals:sh_normal", "beauty": path} if cuda else path)
    batch = min(spp, max(1, _batch() // (w * h))) if on_gpu() else spp
    batch = -(-spp // -(-spp // batch))                  # steps of the same size
    if len(eyes) > 1:
        batch = max(1, min(batch, spp // len(eyes)))
        spp = max(spp // (batch * len(eyes)), 1) * batch * len(eyes)      # every camera gets the same share
    result = seen = None
    first_hit = mi.load_dict({"type": "path", "max_depth": 1}) if sky else None
    for first in range(0, spp, batch):
        n = min(spp - first, batch)
        if sky:
            view = _part(sky, eyes[first // batch % len(eyes)], first_hit, n, 197 + first) * (n / spp)
            seen = view if seen is None else seen + view
            if on_gpu():
                dr.eval(seen)
        if on_gpu():
            sample = mi.render(scene, sensor=eyes[first // batch % len(eyes)], integrator=integrator, spp=n, seed=197 + first)
            result = sample * (n / spp) if result is None else result + sample * (n / spp)
            dr.eval(result)
        else:
            part = develop(scene, eyes[first // batch % len(eyes)], integrator, n, 197 + first) * (n / spp)
            result = part if result is None else result + part
    dr.sync_thread()
    if sun or sky:
        seen = np.array(seen)[..., :3] if sky else None
        raw = np.nan_to_num(np.array(result), nan=0., posinf=0., neginf=0.)       # one bad pixel would spread through the whole picture
        few = max(len(eyes), spp // 6)
        bounce, share = mi.load_dict({"type": "path", "max_depth": 5}) if sun else None, max(1, few // len(eyes))
        for k, one in enumerate(eyes if sun else ()):
            for first in range(0, share, batch):         # in steps too, or a large photo would need all the memory at once
                n = min(share - first, batch)
                light = develop(sun, one, bounce, n, 7 + k + 101 * first)[..., :3]
                raw[..., :3] += np.nan_to_num(light, nan=0., posinf=0., neginf=0.) * (n / share / len(eyes))
        if sky:
            from .lens import through
            level, away = raw[..., :3].mean(axis=2, keepdims=True), (1 - hold(raw[..., :3])) * through(raw[..., :3], seen) * seen.mean(axis=2, keepdims=True)
            raw[..., :3] *= np.clip(1 - away / np.maximum(level, 1e-9), 0, 1)
        result = mi.TensorXf(raw) if cuda else raw
    seconds = time.perf_counter() - start
    if cuda:
        def finish():
            denoise = mi.OptixDenoiser([w, h], albedo=True, normals=True)
            return np.array(denoise(result[:, :, :3], result[:, :, 3:6], result[:, :, 6:9], to_sensor=eye.world_transform().inverse()))
    else:
        pixels = np.array(result)

        def finish():
            return filtered(pixels, colours, fast=fast)
    return finish, seconds


def _position(scene, numbers):
    """On a GPU a shape carries a number that counts every shape in the program. Turn it into its place in this scene."""
    known = np.array(dr.reinterpret_array(mi.UInt32, scene.shapes_dr())).astype(np.int64)
    table = np.full(max(known.max(), numbers.max()) + 2, -1, dtype=np.int64)
    table[known] = np.arange(len(known))
    return table[numbers]


def page_sensor(page, w, h):
    """A camera as SketchUp stores it: eye, target, up and a vertical field of view."""
    turn = mi.ScalarTransform4f
    film = {"type": "hdrfilm", "width": w, "height": h, "rfilter": {"type": "box"}, "pixel_format": "rgb"}
    world = turn().look_at(origin=page["eye"], target=page["target"], up=page["up"])
    if page.get("parallel"):
        half = max(page["height"], .1) / 2
        return mi.load_dict({"type": "orthographic", "to_world": world @ turn().scale([half * w / h, half * w / h, 1]),
                             "near_clip": page.get("clip", .001), "far_clip": 1000., "film": film, "sampler": {"type": "independent"}})
    return mi.load_dict({"type": "perspective", "to_world": world, "fov": min(page["fov"], 120.), "fov_axis": "y",
                         "principal_point_offset_y": page.get("shift", 0.),
                         "near_clip": page.get("clip", .02), "far_clip": 1000., "film": film, "sampler": {"type": "independent"}})


def look(scene, page, w, h, clips=(.02,)):
    """What a coarse grid of rays meets: (shape, triangle, depth), one row per clip distance. All clips are one step,
    because a new camera would make the GPU compile again."""
    eye, target, up = (np.asarray(page[k], dtype=float) for k in ("eye", "target", "up"))
    ahead = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross(ahead, up)
    right /= np.linalg.norm(right)
    above = np.cross(right, ahead)
    x, y = np.meshgrid((np.arange(w) + .5) / w * 2 - 1, 1 - (np.arange(h) + .5) / h * 2)
    if page.get("parallel"):
        half = max(page["height"], .1) / 2
        start = eye + (x[..., None] * right * w / h + y[..., None] * above) * half
        way = np.broadcast_to(ahead, start.shape)
    else:
        half = np.tan(np.radians(min(page["fov"], 120.)) / 2)
        way = ahead + (x[..., None] * right * w / h + y[..., None] * above) * half
        start = np.broadcast_to(eye, way.shape)
    clips = np.asarray(clips, dtype=float)
    origin = (start + way * clips[:, None, None, None]).reshape(-1, 3)
    length = np.linalg.norm(way, axis=-1, keepdims=True)
    way = np.broadcast_to(way / length, (len(clips), h, w, 3)).reshape(-1, 3)
    if on_gpu():
        ray = mi.Ray3f(mi.Point3f(origin.T.astype(np.float32)), mi.Vector3f(way.T.astype(np.float32)))
        found = scene.ray_intersect_preliminary(ray)
        reach = np.array(found.t)
        shape = np.array(dr.reinterpret_array(mi.UInt32, found.shape)).astype(np.int64)
        hit = np.isfinite(reach) & (shape > 0)
        shape, prim = np.where(hit, _position(scene, shape), -1), np.array(found.prim_index).astype(np.int64)
    else:
        place = {s.id(): i for i, s in enumerate(scene.shapes())}
        rows = []
        for o, d in zip(origin.tolist(), way.tolist()):
            found = scene.ray_intersect_preliminary(mi.Ray3f(o, d))
            rows.append((place.get(found.shape.id(), -1), found.prim_index, found.t) if found.is_valid() else (-1, 0, 0.))
        shape, prim, reach = (np.array(c) for c in zip(*rows))
    size = len(clips), h, w
    reach = np.where(shape >= 0, reach, 0)
    return shape.reshape(size), prim.reshape(size), reach.reshape(size) / length[None, ..., 0]


def identify(scene, eye, *, depth=False):
    """(index in scene.shapes(), triangle index) seen by each pixel. Shape -1 is the background."""
    integrator = mi.load_dict({"type": "aov", "aovs": "shape:shape_index,prim:prim_index,depth:depth"})
    data = develop(scene, eye, integrator, 1, 5)[..., -3:]
    hit = data[..., 2] > 0
    shape, prim = np.where(hit, np.rint(data[..., 0]), -1).astype(np.int64), np.rint(data[..., 1]).astype(np.int64)
    if on_gpu():
        shape = _position(scene, shape)
    return (shape, prim, data[..., 2]) if depth else (shape, prim)


def check():
    """Can photos be made here? The release check runs this inside the finished package."""
    three = np.full((3, 3), 2, np.float32)
    assert (three @ three == 12).all(), "NumPy multiplies wrongly on this computer"
    for device in ("auto", "cpu"):
        print(choose(device), flush=True)
        sky = mi.Bitmap(np.ones((8, 16, 3), np.float32))
        eye = page_sensor({"eye": [0, 0, 0], "target": [0, 1, 0], "up": [0, 0, 1], "fov": 60.}, 16, 16)
        scene = mi.load_dict({"type": "scene", "sky": {"type": "envmap", "bitmap": sky}})
        out, _, _ = trace(scene, eye, (16, 16), 4, {"type": "path"}, fast=True)
        assert abs(float(out.mean()) - 1) < .05, "the renderer does not work here"


if __name__ == "__main__":
    check()
