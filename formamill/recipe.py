"""What a made material may contain: a short recipe of a few checked numbers. The pictures are worked out in render/recipes.py."""
from __future__ import annotations

import re

from .domain import DesignError

BASES = ("marble", "stone", "terrazzo", "wood", "tile", "concrete", "metal", "brushed", "fabric", "leather", "paint")
WOODS = ("oak", "walnut", "planks", "parquet")
STATUS = ("idea", "order")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
# number: (lowest, highest, default, what it means)
NUMBERS = {
    "size_mm": (20, 6000, None, "Width of one full repeat. For tile: of one tile. For fabric: of one thread pair times ten."),
    "gloss": (0, 1, None, "0 is matt, 1 is polished."),
    "gloss_change": (0, 1, .3, "How uneven the gloss is."),
    "relief": (0, 1, None, "How deep the surface texture is. 0 is flat."),
    "contrast": (0, 1, .5, "How strongly the second colour shows."),
    "detail": (0, 1, .5, "Fineness: thin veins, small chips, fine grain."),
    "angle": (-90, 90, 30, "Direction of veins or grain, in degrees."),
    "seed": (0, 9999, 1, "Another number gives another pattern of the same kind."),
}
# base: size, gloss, relief, height in metres at relief 1, metal
KIND = {
    "marble": (2400, .86, 0., .0002, 0.), "stone": (1600, .45, .35, .0010, 0.), "terrazzo": (900, .72, .05, .0002, 0.),
    "wood": (1830, .55, .5, .0008, 0.), "tile": (300, .80, .6, .0020, 0.), "concrete": (1800, .22, .4, .0010, 0.),
    "metal": (600, .72, .05, .0002, 1.), "brushed": (400, .62, .35, .0001, 1.), "fabric": (60, .05, .6, .0010, 0.),
    "leather": (300, .45, .5, .0008, 0.), "paint": (500, .55, .15, .0002, 0.),
}
FIELDS = {"base", "color", "second", "wood", *NUMBERS}


def check(recipe):
    """The complete recipe, or a clear reason why not."""
    if not isinstance(recipe, dict) or recipe.get("base") not in BASES:
        raise DesignError("Choose a base material: " + ", ".join(BASES) + ".")
    if extra := set(recipe) - FIELDS:
        raise DesignError("A material recipe has no field called " + ", ".join(sorted(extra)) + ".")
    size, gloss, relief, _, _ = KIND[recipe["base"]]
    result = {"base": recipe["base"], "size_mm": size, "gloss": gloss, "relief": relief}
    for name, (low, high, default, _) in NUMBERS.items():
        value = recipe.get(name, result.get(name, default))
        if type(value) not in (int, float) or not low <= value <= high:
            raise DesignError(f"{name}: use {low} to {high}.")
        result[name] = int(value) if name == "seed" else float(value)
    for name in ("color", "second"):
        if name in recipe:
            if not isinstance(recipe[name], str) or not COLOR.match(recipe[name]):
                raise DesignError(f"{name}: use a colour such as #B58965.")
            result[name] = recipe[name].lower()
    if recipe["base"] == "wood":
        result["wood"] = recipe.get("wood", "oak")
        if result["wood"] not in WOODS:
            raise DesignError("wood: use " + ", ".join(WOODS) + ".")
    elif "wood" in recipe:
        raise DesignError("Only a wood recipe names a wood.")
    return result
