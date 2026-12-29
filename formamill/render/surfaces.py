"""Which finish a board or model shows, and how its pattern is laid out. Shared by photos and the live view, so it
must not import the photo renderer."""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path

from ..libraries import ensure

ensure()                                                # the app's own process has these libraries only on demand

import numpy as np

from ..domain import DesignError
from ..models import recipe as recipe_of
from . import slot
from .palette import BY_SKU, TEXTURES, VENEERS
from .recipes import check

ASSETS = Path(__file__).with_name("assets")


@dataclass(frozen=True)
class Surface:
    name: str
    color: tuple | None = None
    roughness: float | None = None
    grain_scale: float = 1.
    shade: float = 1.                    # slight tone of one veneered board, photos only
    recipe: str | None = None            # a made material. ``name`` is then the nearest finish, for the live view


def varied(surface, identifier):
    """No two veneered boards match exactly. The part ID decides, so a photo never flickers between renders."""
    if surface.name not in VENEERS or surface.recipe:
        return surface
    return replace(surface, shade=(.95, 1., 1.05)[sha256(b"tone" + identifier.encode()).digest()[0] % 3])


def linear(x):
    return np.where(x < .04045, x / 12.92, ((x + .055) / 1.055) ** 2.4)


STAND_IN = {"marble": "marble", "stone": "concrete", "terrazzo": "concrete", "concrete": "concrete", "metal": "steel", "brushed": "steel",
            "fabric": "linen"}


def made(recipe, color=None, roughness=None, grain_scale=1.):
    """The surface of a made material, with the changes a person asked for already in its recipe."""
    from .dress import from_recipe
    recipe = dict(recipe)
    if color:
        recipe["color"] = color
    if roughness is not None:
        recipe["gloss"] = float(np.clip(1 - max((roughness - .06) / .88, 0) ** (1 / 1.4), 0, 1))
    recipe = check(recipe)
    recipe["size_mm"] = float(np.clip(recipe["size_mm"] * grain_scale, 20, 6000))
    shown = from_recipe(recipe)
    return Surface(recipe.get("wood") or STAND_IN.get(recipe["base"], "plain"), tuple(float(c) for c in shown.color),
                   recipe=json.dumps(recipe, sort_keys=True))


def finish(row, swatches, overrides, materials=()):
    sku = row["material"]
    if sku == "REF_GLASS_6":
        return Surface("glass")
    for key in (row["part_id"], row["module_id"], sku, slot(row)):
        if key in overrides:
            spec = overrides[key]
            if recipe := recipe_of(spec["finish"], materials):
                return made(recipe, spec.get("color"), spec.get("roughness"), spec.get("grain_scale", 1.))
            rgb = None
            if "color" in spec:
                rgb = tuple(linear(np.asarray(list(bytes.fromhex(spec["color"][1:]))) / 255))
            return Surface(spec["finish"], rgb, spec.get("roughness"), spec.get("grain_scale", 1.))
    if sku in swatches:
        rgb = swatches[sku]
        if not isinstance(rgb, (list, tuple)) or len(rgb) != 3 or any(
                type(n) not in (int, float) or not 0 <= n <= 1 for n in rgb):
            raise DesignError(f"Invalid visual swatch for {sku}.")
        return Surface(BY_SKU.get(sku, "plain"), tuple(rgb))
    return Surface(BY_SKU.get(sku, "plain"))


def named(value, materials=()):
    """A model's finish: a palette name, an sRGB colour or a made material."""
    if recipe := recipe_of(value, materials):
        return made(recipe)
    if value.startswith("#"):
        return Surface("plain", tuple(float(c) for c in linear(np.asarray(list(bytes.fromhex(value[1:]))) / 255)))
    return Surface(value)


def textured(surface):
    return surface.recipe is not None or surface.name in TEXTURES


def texture_uv(surface, uv, identifier, sample_size=None):
    if surface.recipe:
        from .recipes import metres
        offset = np.frombuffer(sha256(identifier.encode()).digest()[:2], dtype=np.uint8) / 256
        return uv / metres(json.loads(surface.recipe)) + offset
    if surface.name not in TEXTURES and surface.name != "sample":
        return uv
    # Stable cuts on the same sheet, including user-provided swatches.
    offset = np.frombuffer(sha256(identifier.encode()).digest()[:2], dtype=np.uint8) / 256
    if surface.name == "sample":
        if sample_size is None:
            raise DesignError("Choose a texture for this finish.")
        # Image Y points down, board-local V points up.
        return uv / sample_size / surface.grain_scale * [1, -1] + offset
    return uv / TEXTURES[surface.name][1] / surface.grain_scale + offset


def model_uv(local):
    """Project a model's own coordinates in metres, with the grain along its longest side."""
    tri = local.reshape(-1, 3, 3) / 1000
    n = abs(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]))
    along = int(np.argmax(np.ptp(local, axis=0)))
    others = [k for k in range(3) if k != along]
    facing = np.argmax(n, axis=1)
    u = np.where((facing == others[0])[:, None], tri[:, :, others[1]], tri[:, :, others[0]])
    v = np.where((facing == along)[:, None], tri[:, :, others[1]], tri[:, :, along])
    return np.stack([u, v], axis=2).reshape(-1, 2)
