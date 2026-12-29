"""A material as a short recipe: a few numbers become matching pictures of colour, gloss and height.

Nothing is stored as an image, so a hundred materials cost a few kilobytes. The same recipe always gives the same
pictures. Every picture repeats without a seam. No renderer and no Qt here.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json

from ..recipe import BASES, COLOR, KIND, NUMBERS, STATUS, WOODS, check  # noqa: F401 (re-exported)

EDGE = 1024


@dataclass(frozen=True)
class Pictures:
    color: object                        # linear RGB, 0..1
    rough: object                        # 0..1
    height: object                       # metres
    metres: float                        # size of one repeat
    metal: float


# What a list shows before a sample is drawn, for a recipe that names no colour.
FACE = {"oak": "#b98d62", "walnut": "#6f4d38", "planks": "#a8825c", "parquet": "#a8825c", "terrazzo": "#e4dfd6", "tile": "#e8e5de", "concrete": "#a5a29c",
        "brushed": "#b9babb", "metal": "#c6c7c8"}


def face(recipe):
    """One colour that stands for a material."""
    return recipe.get("color") or FACE.get(recipe.get("wood", recipe["base"]), "#b0a89c")


def metres(recipe):
    """The size of one repeat, without making its pictures."""
    return recipe["size_mm"] / 1000 * (4 if recipe["base"] == "tile" else 1)


def pictures(recipe, edge=EDGE):
    return _pictures(json.dumps(check(recipe), sort_keys=True), edge)


def rgb(value):
    import numpy as np
    from .surfaces import linear
    return linear(np.asarray(list(bytes.fromhex(value[1:]))) / 255).astype(np.float32)


def roughness(gloss):
    """Gloss as people say it, to the renderer's roughness. 1 is a polished slab, not a mirror."""
    return .06 + .88 * (1 - gloss) ** 1.4


# ------------------------------------------------------------------------------------------------ patterns
def _noise(edge, seed, slope=1.8, low=1., high=None, stretch=(1., 1.), angle=0.):
    """Seamless noise between 0 and 1. ``stretch`` draws it out along x or y after turning by ``angle``."""
    import numpy as np
    rng = np.random.default_rng(seed)
    fy, fx = np.fft.fftfreq(edge)[:, None] * edge, np.fft.rfftfreq(edge)[None] * edge
    c, s = np.cos(angle), np.sin(angle)
    f = np.hypot((fx * c + fy * s) * stretch[0], (fy * c - fx * s) * stretch[1])
    band = np.where(f > 0, np.maximum(f, low) ** -slope, 0)
    if high:
        band = band * np.exp(-(f / high) ** 2)
    field = np.fft.irfft2(np.fft.rfft2(rng.standard_normal((edge, edge))) * band, (edge, edge))
    a, b = np.percentile(field, (.5, 99.5))
    return np.clip((field - a) / (b - a), 0, 1).astype(np.float32)


def _sample(image, u, v):
    """Look a seamless picture up at any place, in pixels, with blending."""
    import numpy as np
    h, w = image.shape[:2]
    x, y = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    a, b = (u - x).astype(np.float32), (v - y).astype(np.float32)
    get = lambda i, j: image[(y + j) % h, (x + i) % w]                                              # noqa: E731
    if image.ndim == 3:
        a, b = a[..., None], b[..., None]
    return (get(0, 0) * (1 - a) + get(1, 0) * a) * (1 - b) + (get(0, 1) * (1 - a) + get(1, 1) * a) * b


def _cells(edge, count, seed):
    """Seamless cells: (which one, distance to its middle, distance to the next cell), in pixels."""
    import numpy as np
    rng = np.random.default_rng(seed)
    step = edge / count
    at = (rng.uniform(.08, .92, (count, count, 2)) + np.stack(np.meshgrid(range(count), range(count)), axis=-1)) * step
    y, x = np.mgrid[:edge, :edge].astype(np.float32) + .5
    cx, cy = (x / step).astype(int), (y / step).astype(int)
    near, second, which = np.full((edge, edge), 1e9, np.float32), np.full((edge, edge), 1e9, np.float32), np.zeros((edge, edge), np.int32)
    for j in (-1, 0, 1):
        for i in (-1, 0, 1):
            gx, gy = cx + i, cy + j
            p = at[gy % count, gx % count]
            d = np.hypot(p[..., 0] + (gx - gx % count) * step - x, p[..., 1] + (gy - gy % count) * step - y).astype(np.float32)
            better = d < near
            second = np.where(better, near, np.minimum(second, d))
            which, near = np.where(better, (gy % count) * count + gx % count, which), np.where(better, d, near)
    return which, near, second - near


def _ridge(field, width):
    """Thin lines where a smooth field crosses its middle."""
    import numpy as np
    return np.exp(-((field - .5) / width) ** 2)


def _marble(r, edge):
    """Large soft clouds, a few strong veins that wander and fade, and fine hairlines between them."""
    import numpy as np
    seed, angle, thin = r["seed"] * 17, np.radians(r["angle"]), 1.35 - r["detail"]
    y, x = np.mgrid[:edge, :edge].astype(np.float32)
    bend = [(_noise(edge, seed + k, 2.2, 1.5) - .5) * edge * .16 for k in (1, 2)]
    veins = np.zeros((edge, edge), np.float32)
    for k, (width, power, stretch) in enumerate(((.020, 1., 2.6), (.011, .7, 2.0), (.006, .45, 1.4))):
        field = _sample(_noise(edge, seed + 5 + k, 2.5 - .3 * k, 1.5 + 2 * k, None, (stretch, 1 / stretch), -angle), x + bend[0], y + bend[1])
        fade = _noise(edge, seed + 9 + k, 2., 2) ** 1.6
        veins = np.maximum(veins, power * _ridge(field, width * thin) * fade * 1.5)
    halo = _noise(edge, seed + 14, 2.4, 1.5, None, (2., .5), -angle)
    soft = np.clip(halo - .45, 0, 1) * .42
    mix = np.clip(veins + soft, 0, 1)
    return mix, .5 * veins, None


def _stone(r, edge):
    import numpy as np
    seed, angle = r["seed"] * 17, np.radians(r["angle"])
    bands = _noise(edge, seed + 1, 1.7, 1.5, None, (3.5, .6), -angle)
    grain = _noise(edge, seed + 2, .7, 1, 40 + 300 * r["detail"])
    pits = np.clip(_noise(edge, seed + 3, 1., 6, 90, (2., .7), -angle) - .74, 0, 1) * 4
    return np.clip(.65 * bands + .35 * grain, 0, 1), pits, -np.clip(pits, 0, 1) + .25 * grain


def _terrazzo(r, edge):
    """Chips of several sizes in a smooth ground. Returns its own colours."""
    import numpy as np
    rng, result = np.random.default_rng(r["seed"]), np.zeros((edge, edge), np.float32)
    shade = np.zeros((edge, edge), np.float32)
    for k, count in enumerate((int(16 + 26 * r["detail"]), int(34 + 60 * r["detail"]))):
        which, near, gap = _cells(edge, count, r["seed"] * 31 + k)
        size = rng.uniform(.10, .42, count * count)[which] * edge / count
        keep = (rng.random(count * count) < (.62 if k else .8))[which]
        chip = keep & (near + 2 * (_noise(edge, r["seed"] + 40 + k, 1.2, 6) - .5) * edge / count * .22 < size) & (gap > 1.5) & (result == 0)
        result[chip], shade[chip] = 1, rng.uniform(.35, 1.25, count * count)[which][chip]
    return result * shade, None, None


def _concrete(r, edge):
    import numpy as np
    seed = r["seed"] * 17
    cloud, fine = _noise(edge, seed + 1, 1.9, 1.5), _noise(edge, seed + 2, .6, 1, 260)
    holes = np.clip(_noise(edge, seed + 3, .6, 4, 70) - .86, 0, 1) * 8
    return np.clip(.75 * cloud + .25 * fine, 0, 1), holes, .35 * fine - np.clip(holes, 0, 1)


def _weave(edge, threads):
    """Warp over weft, then under. Whole threads, so it repeats."""
    import numpy as np
    t = (np.arange(edge) + .5) / edge * threads
    x, y = np.meshgrid(t, t)
    over = (np.floor(x) + np.floor(y)) % 2
    ridge = np.where(over, np.sin(np.pi * (x % 1)), np.sin(np.pi * (y % 1)))
    dip = np.where(over, np.sin(np.pi * (y % 1)), np.sin(np.pi * (x % 1)))
    return (.75 * ridge + .25 * dip).astype(np.float32), over


# ------------------------------------------------------------------------------------------------ pictures
@lru_cache(maxsize=32)
def _pictures(text, edge):
    import numpy as np
    r = json.loads(text)
    base, seed = r["base"], r["seed"] * 17
    _, _, _, depth, metal = KIND[base]
    metres, rough = r["size_mm"] / 1000, roughness(r["gloss"])
    defaults = {"marble": ("#e9e6e0", "#8f8b85"), "stone": ("#cfc3ae", "#a8977c"), "terrazzo": ("#e4dfd6", "#9a8d7d"),
                "tile": ("#e8e5de", "#b9b4aa"), "concrete": ("#a5a29c", "#8b8882"), "metal": ("#c6c7c8", "#c6c7c8"),
                "brushed": ("#b9babb", "#a4a5a6"), "fabric": ("#b8ab97", "#8f826f"), "leather": ("#7a4a2e", "#54301c"),
                "paint": ("#e6e2d9", "#e6e2d9"), "wood": (None, None)}[base]
    first = rgb(r.get("color") or defaults[0]) if base != "wood" or "color" in r else None
    other = rgb(r["second"]) if "second" in r else rgb(defaults[1]) if defaults[1] and "color" not in r else None
    if other is None and first is not None:
        other = first * (.55 if first.mean() > .12 else 2.6)         # a deeper tone of the same colour
    uneven, height = _noise(edge, seed + 70, 1.6, 2), None
    if base == "wood":
        color, rough_map, height = _wood(r, edge, first)
        rough = np.clip(rough + (rough_map - rough_map.mean()) * (.3 + 1.2 * r["gloss_change"]), .06, 1)
        return _done(color, rough, height, depth * r["relief"], metres, metal)
    if base in ("marble", "stone", "terrazzo", "concrete"):
        mix, dull, height = {"marble": _marble, "stone": _stone, "terrazzo": _terrazzo, "concrete": _concrete}[base](r, edge)
        k = np.clip(mix * 2 * r["contrast"], 0, 1.25)[..., None]
        color = first * (1 - np.minimum(k, 1)) + other * k if base == "terrazzo" else first * (1 - np.minimum(k, 1)) + other * np.minimum(k, 1)
        rough = rough + (uneven - .5) * .22 * r["gloss_change"] + (0 if dull is None else dull * .12)
    elif base == "tile":
        color, rough, height = _tile(r, edge, first, other, rough, uneven)
        metres *= 4
    elif base == "fabric":
        weave, over = _weave(edge, 20)
        fuzz = _noise(edge, seed + 1, .5, 1)
        color = first * (.70 + .45 * weave[..., None]) * (.9 + .2 * fuzz[..., None])
        color = color * (1 - r["contrast"] * .5 * over[..., None]) + other * (r["contrast"] * .5 * over[..., None])
        rough, height = np.full((edge, edge), max(rough, .75)), weave + .2 * fuzz
    elif base == "leather":
        _, near, gap = _cells(edge, int(26 + 40 * r["detail"]), seed + 1)
        crease = np.clip(gap / (edge / 60), 0, 1) ** .5
        color = other + (first - other) * (1 - r["contrast"] * (1 - crease))[..., None]
        color = color * (.88 + .24 * _noise(edge, seed + 2, 2., 1.5)[..., None])
        rough, height = rough + .18 * (1 - crease) + (uneven - .5) * .2 * r["gloss_change"], crease
    elif base == "brushed":
        lines = _noise(edge, seed + 1, .25, 1, None, (60., .5), np.radians(0 if abs(r["angle"]) < 45 else 90))
        color = first * (.86 + .28 * lines[..., None])
        rough, height = rough + (lines - .5) * .22, lines
    else:                                                # paint and plain metal
        roller = _noise(edge, seed + 1, .5, 8, 150)
        color = np.broadcast_to(first, (edge, edge, 3)) * (.985 + .03 * uneven[..., None])
        rough, height = rough + (uneven - .5) * .20 * r["gloss_change"], roller
    return _done(color, rough, height, depth * r["relief"], metres, metal)


def _done(color, rough, height, depth, metres, metal):
    import numpy as np
    shape = color.shape[:2]
    height = np.zeros(shape, np.float32) if height is None or not depth else np.asarray(height * depth, np.float32)
    rough = np.clip(np.broadcast_to(rough, shape), .05, 1).astype(np.float32)
    result = Pictures(np.clip(color, 0, .92).astype(np.float32), rough, height, float(metres), metal)
    for picture in (result.color, result.rough, result.height):
        picture.setflags(write=False)
    return result


def _tile(r, edge, first, other, rough, uneven):
    """Four by four tiles with slightly different tones, a soft edge and a sunken joint."""
    import numpy as np
    n, rng = 4, np.random.default_rng(r["seed"])
    t = (np.arange(edge) + .5) / edge * n
    x, y = np.meshgrid(t, t)
    near = np.minimum(np.minimum(x % 1, 1 - x % 1), np.minimum(y % 1, 1 - y % 1)) * r["size_mm"]        # mm to the joint
    joint = np.clip((near - 1.2) / .5, 0, 1)
    tone = (1 + (rng.random((n, n)) - .5) * .16 * r["gloss_change"])[y.astype(int), x.astype(int)]
    color = first * tone[..., None] * (.985 + .03 * uneven[..., None])
    color = color * joint[..., None] + other * (1 - joint[..., None])
    height = joint * (.55 + .45 * np.clip((near - 1.2) / 3, 0, 1)) + .04 * uneven
    return color, rough * joint + .85 * (1 - joint) + (uneven - .5) * .1 * r["gloss_change"] * joint, height


def _wood(r, edge, first):
    """Our photographed woods, with their own gloss picture as grain. Colour, size and gloss can change."""
    import numpy as np
    from PIL import Image
    from .palette import SURFACES, TEXTURES
    from .surfaces import ASSETS, linear
    prefix = TEXTURES[r["wood"]][0]

    def read(end, mode):
        with Image.open(ASSETS / f"{prefix}-{end}.jpg") as image:
            image.draft(mode, (edge, edge))
            return np.asarray(image.convert(mode).resize((edge, edge), Image.Resampling.LANCZOS), dtype=np.float32) / 255

    color, grain = linear(read("Diffuse", "RGB")).astype(np.float32), read("Rough", "L")
    mean = np.maximum(color.mean(axis=(0, 1)), 1e-6)
    ratio = color / mean
    ratio = 1 + (ratio - 1) * (.4 + 1.2 * r["contrast"])
    color = np.maximum(ratio, .05) * (first if first is not None else mean * np.asarray(SURFACES[r["wood"]][0], np.float32))
    return color, grain, grain


# kind: (relief in metres, change of gloss) worked out from the picture that a SketchUp material already has
OWN = {"wood": (.00035, .30), "marble": (0., .10), "tile": (.0005, .12), "concrete": (.0006, .12), "fabric": (.0007, .05),
       "leather": (.0005, .25), "steel": (.00004, .20), "brass": (.00004, .15), "foliage": (.0004, .15), "gloss": (0., .05)}


def own_detail(pixels, kind, rough):
    """(gloss picture, height in metres) for a picture from the file. Darker grain lies lower and shines less."""
    import numpy as np
    relief, change = OWN.get(kind, (0., 0.))
    if not relief and not change:
        return None, None
    level = np.sqrt(np.maximum(pixels @ np.array([.2126, .7152, .0722], np.float32), 0))
    # Only fine detail is relief. A large dark patch is colour, not a hollow.
    h, w = level.shape
    fy, fx = np.fft.fftfreq(h)[:, None] * h, np.fft.rfftfreq(w)[None] * w
    fine = np.fft.irfft2(np.fft.rfft2(level) * (1 - np.exp(-(np.hypot(fy, fx) / 12) ** 2)), (h, w))
    fine = np.clip(fine / max(4 * float(fine.std()), .04) + .5, 0, 1).astype(np.float32)
    return (np.clip(rough + (.5 - fine) * change, .05, 1).astype(np.float32) if change else None,
            np.ascontiguousarray(fine * relief, np.float32) if relief else None)


def preview(recipe, width=192, height=128):
    """A small lit sample as 8-bit RGB, quick enough to draw a whole list. Not a render."""
    import numpy as np
    from .tone import encode
    p = pictures(recipe, 512)
    n, step = 512, p.metres / 512
    look = 1 if p.metres < .2 else .8                    # how much of one repeat the sample shows
    y, x = np.mgrid[:2 * height, :2 * width] * (look * n / (2 * width))
    slopes = [np.gradient(p.height, axis=k) / step for k in (0, 1)]

    def show(picture):                                   # drawn twice as large, then halved, so thin veins stay whole
        big = _sample(picture, x, y)
        return big.reshape(height, 2, width, 2, *picture.shape[2:]).mean(axis=(1, 3))

    color, rough, gy, gx = show(p.color), show(p.rough), *(show(v) for v in slopes)
    normal = np.stack([-gx, gy, np.ones_like(gx)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    u, v = np.meshgrid(np.linspace(-1, 1, width), np.linspace(-.7, .7, height))
    half = np.stack([-.32 - .3 * u, .42 + .3 * v, np.ones_like(u)], axis=-1)
    half /= np.linalg.norm(half, axis=-1, keepdims=True)
    power = 2 / np.maximum(rough, .06) ** 3
    shine = np.maximum((normal * half).sum(axis=-1), 0) ** power * (.02 + .5 * (1 - rough) ** 3)
    light = .62 + .5 * np.clip(normal @ np.array([-.45, .5, .74]), 0, 1)
    out = color * light[..., None] * (1 - .35 * p.metal) + shine[..., None] * (color if p.metal else 1) * (2.2 if p.metal else 1)
    return (np.clip(encode(out), 0, 1) * 255 + .5).astype(np.uint8)
