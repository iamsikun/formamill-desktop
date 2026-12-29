"""The materials a person can choose from: built-in ones, their own, and what they corrected before.

A material is {"label", "group", "status", "recipe"}. Status "idea" means nobody has confirmed that it can be bought.
Own materials and corrections are one small JSON file on this computer. No renderer and no Qt here.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

from ..domain import DesignError
from ..models import FINISH_NAMES
from .recipes import STATUS, check

GROUPS = ("stone", "wood", "metal", "fabric", "paint", "tile")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
PICTURE = re.compile(r"^[0-9a-f]{16}\.(?:jpg|png|webp)$")
PICTURE_KINDS = {"wood": "wood", "marble": "stone", "tile": "tile", "fabric": "fabric", "leather": "fabric", "concrete": "stone"}
FORMAT, LIMIT, MAX_OWN, MAX_KNOWN = 1, 512 * 1024, 200, 2000


def _m(group, words, **recipe):
    return {"label": words, "group": group, "status": "idea", "recipe": recipe}


BUILTIN = {
    "marble-white": _m("stone", ("White marble", "白色大理石", "白色大理石"), base="marble", color="#ece9e3", second="#8d8a86", contrast=.62, angle=35),
    "marble-gold": _m("stone", ("White marble, gold veins", "金纹白大理石", "金紋白大理石"), base="marble", color="#eeeae1", second="#a98a5c", contrast=.6, angle=-28, seed=4),
    "marble-black": _m("stone", ("Black marble", "黑色大理石", "黑色大理石"), base="marble", color="#1a1b1d", second="#b9b4aa", contrast=.42, angle=40, seed=7, detail=.75),
    "marble-green": _m("stone", ("Green marble", "绿色大理石", "綠色大理石"), base="marble", color="#28443a", second="#a9b8a6", contrast=.45, angle=-40, seed=9),
    "travertine": _m("stone", ("Travertine", "洞石", "洞石"), base="stone", color="#d6c8b0", second="#b39e7f", angle=0, contrast=.55),
    "limestone": _m("stone", ("Limestone", "石灰石", "石灰石"), base="stone", color="#c9c3b6", second="#aea698", contrast=.35, relief=.2, detail=.8),
    "terrazzo": _m("stone", ("Terrazzo", "水磨石", "水磨石"), base="terrazzo", color="#e3ded4", second="#8f7f6d"),
    "concrete-smooth": _m("stone", ("Smooth concrete", "清水混凝土", "清水混凝土"), base="concrete"),
    "oak-natural": _m("wood", ("Natural oak", "原色橡木", "原色橡木"), base="wood", wood="oak"),
    "oak-pale": _m("wood", ("Pale oak", "浅色橡木", "淺色橡木"), base="wood", wood="oak", color="#d2bc9a", gloss=.4),
    "oak-smoked": _m("wood", ("Smoked oak", "烟熏橡木", "煙燻橡木"), base="wood", wood="oak", color="#6d5440", gloss=.45),
    "walnut-warm": _m("wood", ("Walnut", "胡桃木", "胡桃木"), base="wood", wood="walnut", size_mm=1800),
    "walnut-dark": _m("wood", ("Dark walnut", "深色胡桃木", "深色胡桃木"), base="wood", wood="walnut", color="#46301f", size_mm=1800),
    "boards-oak": _m("wood", ("Oak floor boards", "橡木地板", "橡木地板"), base="wood", wood="planks", size_mm=1942, gloss=.5),
    "boards-grey": _m("wood", ("Grey floor boards", "灰色木地板", "灰色木地板"), base="wood", wood="planks", color="#9b9186", size_mm=1942, gloss=.4),
    "boards-herringbone": _m("wood", ("Herringbone floor", "人字拼地板", "人字拼地板"), base="wood", wood="parquet", size_mm=3400, gloss=.58),
    "steel-brushed": _m("metal", ("Brushed steel", "拉丝不锈钢", "拉絲不鏽鋼"), base="brushed"),
    "brass-brushed": _m("metal", ("Brushed brass", "拉丝黄铜", "拉絲黃銅"), base="brushed", color="#c49a56"),
    "brass-polished": _m("metal", ("Polished brass", "抛光黄铜", "拋光黃銅"), base="metal", color="#d4a657", gloss=.88),
    "metal-black": _m("metal", ("Black metal", "黑色金属", "黑色金屬"), base="paint", color="#1f2022", gloss=.45, relief=.3),
    "chrome": _m("metal", ("Chrome", "镀铬", "鍍鉻"), base="metal", color="#dcdddf", gloss=.98, gloss_change=0, relief=0),
    "linen-natural": _m("fabric", ("Natural linen", "原色亚麻", "原色亞麻"), base="fabric", color="#c9bca5", second="#a3947b"),
    "wool-grey": _m("fabric", ("Grey wool", "灰色羊毛", "灰色羊毛"), base="fabric", color="#77777a", second="#55565a", size_mm=100),
    "boucle-white": _m("fabric", ("White bouclé", "白色圈绒", "白色圈絨"), base="fabric", color="#e4dfd4", second="#cfc8b9", size_mm=140, relief=1),
    "leather-tan": _m("fabric", ("Tan leather", "棕色皮革", "棕色皮革"), base="leather", color="#a4673b", second="#6e3f20"),
    "leather-black": _m("fabric", ("Black leather", "黑色皮革", "黑色皮革"), base="leather", color="#252424", second="#121212"),
    "paint-white": _m("paint", ("White paint, satin", "白色漆，缎光", "白色漆，緞光"), base="paint", color="#eeece6"),
    "paint-warm": _m("paint", ("Warm white paint", "暖白漆", "暖白漆"), base="paint", color="#e6ddcc", gloss=.4),
    "paint-sage": _m("paint", ("Sage paint", "鼠尾草绿漆", "鼠尾草綠漆"), base="paint", color="#8b9a83", gloss=.4),
    "paint-graphite": _m("paint", ("Graphite paint", "石墨灰漆", "石墨灰漆"), base="paint", color="#3a3a3a", gloss=.4),
    "lacquer-white": _m("paint", ("White lacquer, high gloss", "白色烤漆，高光", "白色烤漆，亮面"), base="paint", color="#efeeea", gloss=.95, relief=0),
    "plaster": _m("paint", ("Plaster wall", "灰泥墙面", "灰泥牆面"), base="concrete", color="#ded7cb", second="#cfc7b9", gloss=.1, contrast=.35, relief=.3),
    "tile-white": _m("tile", ("White tile", "白色瓷砖", "白色瓷磚"), base="tile", size_mm=100, gloss=.9),
    "tile-green": _m("tile", ("Green glazed tile", "绿色釉面砖", "綠色釉面磚"), base="tile", size_mm=100, color="#4f6f5f", second="#c9c4b8", gloss=.92, gloss_change=.9),
    "tile-stone": _m("tile", ("Large stone tile", "大规格石砖", "大規格石磚"), base="tile", size_mm=600, color="#bdb5a7", second="#8f887c", gloss=.45, relief=.35),
}
# The finish a kind of surface gets when a person chooses only the kind, or when the file has no picture for it.
FOR_KIND = {"marble": "marble-white", "tile": "tile-white", "steel": "steel-brushed", "brass": "brass-brushed", "chrome": "chrome",
            "leather": "leather-tan", "fabric": "linen-natural", "concrete": "concrete-smooth", "wood": "oak-natural"}


def check_material(key, value):
    if not isinstance(key, str) or not ID.match(key):
        raise DesignError("A material ID uses small letters, numbers and dashes, for example warm-marble.")
    if key in BUILTIN:
        raise DesignError("That ID belongs to a built-in material. Choose another.")
    if not isinstance(value, dict) or set(value) - {"label", "group", "status", "product", "recipe"} or not {"label", "recipe"} <= set(value):
        raise DesignError("A material needs a label and a recipe.")
    label, product = value["label"], value.get("product", "")
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 60 or not isinstance(product, str) or len(product) > 120:
        raise DesignError("Use a label of up to 60 characters and a product of up to 120.")
    recipe, status = check(value["recipe"]), value.get("status", "idea")
    if status not in STATUS or status == "order" and not product.strip():
        raise DesignError("A material is an idea until it names the product that can be ordered.")
    group = {"wood": "wood", "metal": "metal", "brushed": "metal", "fabric": "fabric", "leather": "fabric", "paint": "paint",
             "tile": "tile"}.get(recipe["base"], "stone")
    return {"label": label.strip(), "group": value.get("group") if value.get("group") in GROUPS else group, "status": status,
            **({"product": product.strip()} if product.strip() else {}), "recipe": recipe}


def check_picture(key, value):
    """A person's own picture of a real board. Only the FormaMill window can add one."""
    if not isinstance(key, str) or not ID.match(key) or key in BUILTIN:
        raise DesignError("Choose another name for this material.")
    if not isinstance(value, dict) or set(value) != {"label", "file", "size_mm", "gloss", "kind", "product"}:
        raise DesignError("A picture needs a label and its real width.")
    if not isinstance(value["label"], str) or not 1 <= len(value["label"].strip()) <= 60 or not isinstance(value["product"], str) \
            or len(value["product"]) > 120 or not isinstance(value["file"], str) or not PICTURE.match(value["file"]):
        raise DesignError("Use a label of up to 60 characters and a product of up to 120.")
    if type(value["size_mm"]) not in (int, float) or not 20 <= value["size_mm"] <= 10000 or value["kind"] not in PICTURE_KINDS \
            or type(value["gloss"]) not in (int, float) or not 0 <= value["gloss"] <= 1:
        raise DesignError("Give the real width of the picture, from 20 to 10000 mm.")
    return dict(value)


def words(key, material, language="en"):
    """The name to show. Own materials have one name, built-in ones have three."""
    label = material["label"]
    return label if isinstance(label, str) else label[{"en": 0, "zh": 1, "zh-Hans": 1, "zh-Hant": 2}.get(language, 0)]


def folder():
    """The same private folder that already holds photos and the photo cache."""
    if override := os.environ.get("FORMAMILL_PREFERENCES_DIR"):
        return Path(override)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FormaMill"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "FormaMill"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "formamill"


class Library:
    """Built-in and own materials together, plus corrections by a SketchUp material's name."""

    def __init__(self, path=None):
        self.path = Path(path) if path else folder() / "materials.json"
        self.images = self.path.with_name("material-pictures")
        self.own, self.known, self.pictures = {}, {}, {}
        try:
            if self.path.stat().st_size <= LIMIT:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                for key, value in list(data.get("materials", {}).items())[:MAX_OWN]:
                    try:
                        self.own[key] = check_material(key, value)
                    except DesignError:
                        continue                         # one bad entry must not hide the others
                for key, value in list(data.get("pictures", {}).items())[:MAX_OWN]:
                    try:
                        self.pictures[key] = check_picture(key, value)
                    except DesignError:
                        continue
                self.known = {str(k): str(v) for k, v in data.get("corrections", {}).items() if isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            pass

    def all(self):
        """Every material to choose from. Those from a picture have a ``picture`` path in place of a recipe."""
        shown = {k: {"label": v["label"], "group": PICTURE_KINDS[v["kind"]], "status": "order" if v["product"] else "idea", "product": v["product"],
                     "picture": self.images / v["file"]} for k, v in self.pictures.items()}
        return {**BUILTIN, **self.own, **shown}

    def job(self, keys):
        """What a photo job needs to know about these materials. Built-in ones need nothing."""
        return {"own": {k: self.own[k]["recipe"] for k in keys if k in self.own},
                "pictures": {k: {"file": str(self.images / v["file"]), "size_mm": v["size_mm"], "gloss": v["gloss"], "kind": v["kind"]}
                             for k, v in self.pictures.items() if k in keys}}

    def free(self, label):
        """An unused ID made from a label."""
        stem = re.sub(r"[^a-z0-9]+", "-", label.casefold()).strip("-")[:40] or "material"
        used, n = {*self.all(), *FINISH_NAMES}, 2
        key = stem
        while key in used:
            key, n = f"{stem}-{n}", n + 1
        return key

    def add_picture(self, label, source, size_mm, *, gloss=.5, kind="wood", product=""):
        """Keep a copy, so the material still works when the original is moved."""
        from PIL import Image
        data = Path(source).read_bytes()
        if len(data) > 40_000_000:
            raise DesignError("Choose a picture up to 40 MB.")
        try:
            with Image.open(source, formats=("JPEG", "PNG", "WEBP")) as image:
                end, pixels = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image.format], image.width * image.height
        except (OSError, ValueError) as exc:
            raise DesignError("Choose a JPEG, PNG or WebP picture.") from exc
        if pixels > 24_000_000:
            raise DesignError("Choose a picture up to 24 megapixels.")
        if len(self.pictures) >= MAX_OWN:
            raise DesignError(f"The library holds up to {MAX_OWN} pictures. Remove one first.")
        key = self.free(label)
        value = check_picture(key, {"label": label.strip(), "file": f"{sha256(data).hexdigest()[:16]}.{end}", "size_mm": size_mm, "gloss": gloss,
                                    "kind": kind, "product": product.strip()})
        self.images.mkdir(parents=True, exist_ok=True)
        (self.images / value["file"]).write_bytes(data)
        self.pictures[key] = value
        self.save()
        return key

    def add(self, key, value):
        material = check_material(key, value)
        if len(self.own) >= MAX_OWN and key not in self.own:
            raise DesignError(f"The library holds up to {MAX_OWN} own materials. Remove one first.")
        self.own[key] = material
        self.save()
        return material

    def remove(self, key):
        if key in self.pictures:
            name = self.pictures.pop(key)["file"]
            if all(v["file"] != name for v in self.pictures.values()):
                (self.images / name).unlink(missing_ok=True)
        elif key in self.own:
            del self.own[key]
        else:
            raise DesignError("Choose one of your own materials.")
        self.known = {k: v for k, v in self.known.items() if v != key}
        self.save()

    def remember(self, name, choice):
        """``choice`` is a kind or a material ID. None forgets it."""
        self.known.pop(name, None)
        if choice:
            self.known[name] = choice
            while len(self.known) > MAX_KNOWN:
                del self.known[next(iter(self.known))]
        self.save()

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.path.with_suffix(".new")
        fresh.write_text(json.dumps({"format": FORMAT, "materials": self.own, "pictures": self.pictures, "corrections": self.known}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(fresh, self.path)
