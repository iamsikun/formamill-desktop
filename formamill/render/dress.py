"""What each surface of a SketchUp scene is made of. Photos, tours and the material list all read it from here.

A picture in the file is kept. It only gains relief and uneven gloss. A person's choice from the library replaces it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from . import guess, recipes
from .library import BUILTIN
from .surfaces import linear

PLAIN = (.76, .75, .73)
# A plain colour of these kinds gains the texture of the real thing in its own colour.
TEXTURED = {"fabric": ("fabric", .10), "leather": ("leather", .35), "steel": ("brushed", 0.), "brass": ("brushed", 0.), "paint": ("paint", 0.),
            "concrete": ("concrete", .25)}
EDGE = {"marble": .002, "wood": .0014, "tile": .0015, "concrete": .002, "gloss": .0014, "paint": .0014, None: .0014}


@dataclass(frozen=True)
class Dress:
    kind: str | None = None
    why: str = ""                        # name, picture, place or person
    material: str | None = None          # from the library
    color: tuple = PLAIN                 # linear
    pixels: np.ndarray | None = None
    alpha: np.ndarray | None = None
    rough: float = .4
    gloss: np.ndarray | None = None      # roughness per pixel
    height: np.ndarray | None = None     # metres per pixel
    metal: float = 0.
    specular: float = .45
    metres: float = 0.                   # size of one repeat. 0 keeps the file's own layout
    grain: bool = False                  # runs along the longest side of its part

    @property
    def edge(self):
        return EDGE.get(self.kind, 0.)

    @property
    def relief(self):
        """Typical height in metres, for the walk."""
        return 0. if self.height is None else float(np.ptp(self.height[::4, ::4]))

    @property
    def vary(self):
        return 0. if self.gloss is None else float(self.gloss[::4, ::4].std())


def from_recipe(recipe, key=None, why="person"):
    p = recipes.pictures(recipe)
    base = recipe["base"]
    kind = {"stone": "marble", "terrazzo": "marble", "metal": "steel", "brushed": "steel", "paint": "paint"}.get(base, base)
    flat = p.color.reshape(-1, 3)
    plain = bool(flat[::97].std(axis=0).max() < .012)
    return Dress(kind, why, key, tuple(float(v) for v in flat.mean(axis=0)), None if plain else p.color, None, float(p.rough.mean()),
                 p.rough if p.rough[::8, ::8].std() > .004 else None, p.height if np.ptp(p.height[::4, ::4]) > 1e-6 else None,
                 p.metal, {"fabric": .15, "leather": .4}.get(base, .5), p.metres, base in ("wood", "brushed"))


def from_picture(path, metres, gloss=.5, kind="wood", key=None):
    """A person's own picture of a real board, for example from a supplier."""
    from PIL import Image, ImageOps

    from ..domain import DesignError
    try:
        with Image.open(path, formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 24_000_000:
                raise DesignError("Choose a picture of up to 24 megapixels.")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((2048, 2048))
            pixels = np.clip(linear(np.asarray(image, dtype=np.float32) / 255), 0, .88).astype(np.float32)
    except (OSError, ValueError) as exc:
        raise DesignError("The picture of this material cannot be read.") from exc
    h, w = pixels.shape[:2]
    side = max(h, w)
    if h != w:                                           # one repeat is as wide as said, and as high as the picture is
        pixels = np.tile(pixels, (max(1, round(side / h)), max(1, round(side / w)), 1))
        metres = metres * max(1, round(side / w))
    rough = recipes.roughness(gloss)
    vary, height = recipes.own_detail(pixels, kind, rough)
    return Dress(kind, "person", key, tuple(float(v) for v in pixels.reshape(-1, 3).mean(axis=0)), pixels, None, rough, vary, height, 0., .5, metres, kind == "wood")


def library_dress(key, own=None, pictures=None):
    """A library material by ID: built-in, one of the person's own recipes, or a picture."""
    if key in BUILTIN:
        return from_recipe(BUILTIN[key]["recipe"], key)
    if pictures and key in pictures:
        row = pictures[key]
        return from_picture(row["file"], row["size_mm"] / 1000, row.get("gloss", .5), row.get("kind", "wood"), key)
    return from_recipe(own[key], key)


def from_file(material, pixels, alpha, place, chosen=None):
    """A material as the file has it, with what is missing worked out. ``chosen`` is a kind picked by a person."""
    color = linear(np.asarray(material["color"]) / 255)
    facts = guess.picture_facts(pixels) if pixels is not None and alpha is None and chosen is None and guess.kind(material["name"]) is None else None
    shown = facts["mean"] if facts else np.asarray(material["color"]) / 255
    kind, why = (chosen, "person") if chosen else guess.recognise(material["name"], shown, facts, place)
    rough, metal, specular = guess.surface(material["name"], kind)
    dress = Dress(kind, why, None, tuple(float(v) for v in np.clip(color, 0, .88)), pixels, alpha, rough, None, None, metal, specular)
    if material["opacity"] < .95:
        return dress
    if pixels is not None:
        vary, height = (None, None) if alpha is not None else recipes.own_detail(pixels, kind, rough)
        return replace(dress, gloss=vary, height=height)
    if kind not in TEXTURED:
        return dress
    base, contrast = TEXTURED[kind]
    own = "#" + "".join(f"{int(v):02x}" for v in material["color"][:3])
    made = from_recipe(recipes.check({"base": base, "color": own, "contrast": contrast, "detail": .6}))
    # Only the texture is ours. Gloss and colour stay what they were for this kind of surface.
    gloss = None if made.gloss is None else np.clip(made.gloss - made.rough + rough, .05, 1).astype(np.float32)
    pixels = None if made.pixels is None else np.clip(made.pixels / np.maximum(np.asarray(made.color), 1e-4) * np.asarray(dress.color), 0, .88).astype(np.float32)
    return replace(dress, pixels=pixels, gloss=gloss, height=made.height, metres=made.metres, grain=made.grain)


def wrap(pos, normal, tri, metres, grain, seed):
    """(positions, normals, uv, triangles) with a pattern of real size. A pattern on a top runs on over its edges, as cut
    from one slab. ``grain`` follows the longest side instead."""
    p, n = pos[tri], normal[tri]
    flat = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    facing = np.argmax(abs(flat), axis=1)
    low, high = p.reshape(-1, 3).min(axis=0), p.reshape(-1, 3).max(axis=0)
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    if grain:
        along = int(np.argmax(high - low))
        others = [k for k in range(3) if k != along]
        u = np.where((facing == others[0])[:, None], p[..., others[1]], p[..., others[0]])
        v = np.where((facing == along)[:, None], p[..., others[1]], p[..., along])
    else:
        side = np.sign(n.mean(axis=1))
        down = high[2] - z
        u = np.where((facing == 0)[:, None], np.where(side[:, :1] > 0, high[0] + down, low[0] - down), x)
        v = np.where((facing == 1)[:, None], np.where(side[:, 1:2] > 0, high[1] + down, low[1] - down), y)
    rng = np.random.default_rng(seed)
    uv = np.stack([u, v], axis=-1) / metres + (rng.random(2) if grain else 0)
    return p.reshape(-1, 3), n.reshape(-1, 3), uv.reshape(-1, 2), np.arange(3 * len(tri)).reshape(-1, 3)
