"""Gloss and metal from a SketchUp material's name, in the languages our sample files use. A person or an assistant can correct it."""
from __future__ import annotations

import re

# kind: (pattern, roughness, metallic, specular)
KINDS = {
    "mirror": (r"mirror|espelho|espejo|gương|镜|鏡", .02, 1., .5),
    "chrome": (r"chrome|polished (?:steel|metal)|镀铬|鍍鉻", .08, 1., .5),
    "brass": (r"brass|\bgold|bronze|铜|銅|金色", .25, 1., .5),
    "steel": (r"stainless|\bsteel|metal|alumin|iron|inox|不锈钢|不鏽鋼|金属|金屬|inoxid|铝|鋁|铁|鐵", .34, .9, .5),
    "marble": (r"marble|quartz|granite|terrazzo|calacatta|carrara|travert|大理石|mármore|mármol|đá|石英|花岗|花崗|水磨石|岩板", .18, 0., .5),
    "tile": (r"tile|ceramic|porcelain|瓷|砖|磚", .22, 0., .5),
    "gloss": (r"gloss|lacquer|acrylic|plastic|plast|bóng|brilh|brillo|烤漆|亚克力|壓克力|塑", .18, 0., .5),
    "leather": (r"leather|vinyl|couro|cuero|皮革|皮", .45, 0., .4),
    "fabric": (r"fabric|cloth|carpet|linen|cotton|velvet|wool|rug|curtain|drapery|tecido|tela|vải|布|绒|絨|地毯|窗帘|窗簾", .92, 0., .15),
    "concrete": (r"concrete|cement|plaster|stucco|gypsum|brick|混凝土|水泥|石膏", .85, 0., .25),
    "wood": (r"wood|timber|veneer|\boak|walnut|\bash\b|birch|maple|teak|pine|plywood|laminate|parquet|madeira|madera|gỗ|木|橡|胡桃|板", .42, 0., .45),
    "paint": (r"\bpaint|emulsion|drywall|乳胶漆|乳膠漆|涂料|塗料|墙漆|牆漆|tinta|\bsơn", .55, 0., .4),
    "paper": (r"paper|book|label|poster|print|纸|紙|书|書", .7, 0., .3),
    "foliage": (r"leaf|leaves|plant|grass|vegetation|foliage|folha|hoja|\blá\b|叶|葉|草|植", .55, 0., .35),
}
DEFAULT = (.40, 0., .45)


def kind(name):
    lower = name.casefold().replace("_", " ")
    return next((key for key, row in KINDS.items() if re.search(row[0], lower)), None)


def surface(name, override=None):
    """(roughness, metallic, specular) for a material name, or for a kind someone chose."""
    key = override or kind(name)
    return KINDS[key][1:] if key in KINDS else DEFAULT


# ------------------------------------------------------------------------------------------ without a helpful name
def picture_facts(pixels):
    """What a picture looks like, in a few numbers. ``pixels`` is linear RGB of any size."""
    import numpy as np
    step = max(1, min(pixels.shape[:2]) // 128)
    image = np.sqrt(np.clip(pixels[::step, ::step], 0, 1))
    level, mean = image.mean(axis=2), image.reshape(-1, 3).mean(axis=0)
    high, low = image.max(axis=2), image.min(axis=2)
    color = (high - low) / np.maximum(high, 1e-3)
    across, along = (float(abs(np.diff(level, axis=k)).mean()) for k in (1, 0))
    strong = color > .18
    turn = np.arctan2(np.sqrt(3) * (image[..., 1] - image[..., 2]), 2 * image[..., 0] - image[..., 1] - image[..., 2])[strong]
    # How much the hues agree: 1 is one hue, 0 is every hue, as on a poster.
    agree = float(np.hypot(np.cos(turn).mean(), np.sin(turn).mean())) if strong.mean() > .1 else 1.
    return {"mean": mean, "color": float(color.mean()), "grain": max(across, along) / max(min(across, along), 1e-4),
            "busy": float(level.std()), "agree": agree, "fine": max(across, along)}


def recognise(name, color, facts=None, place=None):
    """(kind or None, why). ``color`` is sRGB 0..1. ``place`` has metres: area, flat (share that faces up), height, thick.

    The name wins. What is only likely stays a suggestion that a person can change."""
    if found := kind(name):
        return found, "name"
    r, g, b = (float(v) for v in color)
    high, low = max(r, g, b), min(r, g, b)
    tint = (high - low) / max(high, 1e-3)
    brown = r > g > b and .12 < tint < .8 and high < .93 and (g - b) / max(r - b, 1e-3) > .25
    counter = place and place["flat"] > .25 and .68 < place["height"] < 1.2 and place["thick"] < .09 and place["area"] > .25
    if facts:
        if facts["agree"] < .75:
            return "paper", "picture"                    # many hues: a poster, a box or a screen
        if brown and (facts["grain"] > 1.35 or facts["busy"] < .16) and facts["fine"] > .004:
            return "wood", "picture"
        if counter and tint < .16 and high > .5:
            return "marble", "place"
        if tint < .14 and facts["busy"] < .2 and facts["fine"] > .03:
            return "concrete", "picture"
        return None, ""
    if counter and tint < .12 and high > .75:
        return "marble", "place"
    if place and place["area"] > 6 and place["flat"] < .3 and tint < .2 and high > .55:
        return "paint", "place"
    return None, ""
