"""Visual models: short shape recipes for handles, legs, trim, decor and appliances, and the project's saved look.

A model is data that a person picks or an agent writes. It is never a board: decor stays out of every manufacturing
output, and fittings only add purchasing lines. No geometry library is imported here, so compiling stays fast.

Frame (micrometres): x to the right, y into the room's back wall, z up, seen from the cabinet front.
- handle: the origin is the centre of the mounting face. x is its length and -y points towards the person.
- leg: stands on z = 0, centred on the origin. Its height is stretched to the cabinet's toe height.
- trim: runs along x from 0. Its length is stretched to the cabinet width. It sits on top of the front edge.
- decor, appliance: stands on z = 0, centred on the origin in x and y.
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
import re

from . import staging

KINDS = ("handle", "leg", "trim", "decor", "appliance")
FITTINGS = ("handle", "leg", "trim")
ITEM_KINDS = ("decor", "appliance")
SHAPES = {
    # shape: (required, optional) lengths and points, besides at, rotate, finish and cut
    "box": ({"size"}, {"round"}),
    "ellipsoid": ({"size"}, set()),
    "cylinder": ({"radius", "height"}, {"radius_top"}),
    "lathe": ({"profile"}, set()),
    "extrude": ({"profile", "height"}, set()),
    "tube": ({"path", "radius"}, set()),
}
FINISH_NAMES = (
    "oak", "ash", "walnut", "wenge", "marble", "black-marble", "white", "ivory", "taupe", "sage", "forest", "graphite",
    "blue", "navy", "terracotta", "blush", "concrete", "linen", "charcoal-fabric", "brass", "copper", "chrome", "steel",
    "black-metal")
ROOMS = ("daylight", "boutique", "loft", "studio")
LIGHTS = ("morning", "noon", "evening", "night")
MAX_SHAPES, MAX_POINTS, MAX_MODELS, MAX_ITEMS, MAX_MATERIALS = 48, 64, 64, 200, 64
MAX_MESH_TEXT, MAX_MESH_TOTAL = 900_000, 4_000_000
LIMIT = 10_000_000                       # 10 m
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


class ModelError(ValueError):
    pass


def _need(condition, message):
    if not condition:
        raise ModelError(message)


def _int(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def _point(value, n):
    return isinstance(value, list) and len(value) == n and all(_int(v, -LIMIT, LIMIT) for v in value)


def is_finish(value, materials=()):
    """A listed finish, a material of this project or a built-in material."""
    if not isinstance(value, str):
        return False
    if value in FINISH_NAMES or value in materials:
        return True
    from .render.library import BUILTIN
    return value in BUILTIN


def _finish(value, where, materials=()):
    _need(isinstance(value, str) and COLOR.match(value) or is_finish(value, materials),
          f"{where}: use a listed finish, a material of this project or a colour such as #B58965.")


def recipe(value, materials):
    """The recipe behind a finish, or None for a listed finish or a colour."""
    if not isinstance(value, str) or value in FINISH_NAMES or value.startswith("#"):
        return None
    if value in materials:
        return materials[value]["recipe"]
    from .render.library import BUILTIN
    return BUILTIN[value]["recipe"] if value in BUILTIN else None


def check_shape(row, where):
    _need(isinstance(row, dict) and row.get("shape") in SHAPES, f"{where}: use one of {', '.join(SHAPES)}.")
    required, optional = SHAPES[row["shape"]]
    keys = set(row) - {"shape", "at", "rotate", "finish", "cut"}
    _need(required <= keys <= required | optional,
          f"{where}: {row['shape']} needs {', '.join(sorted(required))}"
          + (f" and may have {', '.join(sorted(optional))}." if optional else "."))
    if "size" in row:
        _need(_point(row["size"], 3) and min(row["size"]) > 0, f"{where}: size is three positive lengths.")
    for key in ("radius", "radius_top", "height", "round"):
        if key in row:
            _need(_int(row[key], 0 if key in ("radius_top", "round") else 1, LIMIT), f"{where}: invalid {key}.")
    if "profile" in row:
        _need(isinstance(row["profile"], list) and 3 <= len(row["profile"]) <= MAX_POINTS
              and all(_point(q, 2) for q in row["profile"]), f"{where}: profile is 3 to {MAX_POINTS} points of two lengths.")
        if row["shape"] == "lathe":
            _need(all(q[0] >= 0 for q in row["profile"]), f"{where}: a lathe profile is [radius, height], radius from 0.")
    if "path" in row:
        _need(isinstance(row["path"], list) and 2 <= len(row["path"]) <= MAX_POINTS
              and all(_point(q, 3) for q in row["path"]), f"{where}: path is 2 to {MAX_POINTS} points.")
        _need(all(a != b for a, b in zip(row["path"], row["path"][1:])), f"{where}: path repeats a point.")
    if "at" in row:
        _need(_point(row["at"], 3), f"{where}: at is [x, y, z].")
    if "rotate" in row:
        _need(isinstance(row["rotate"], list) and len(row["rotate"]) == 3
              and all(type(v) in (int, float) and abs(v) <= 360 for v in row["rotate"]),
              f"{where}: rotate is three angles in degrees.")
    if "finish" in row:
        _finish(row["finish"], where)
    _need(type(row.get("cut", False)) is bool, f"{where}: cut is true or false.")


def check_model(key, model):
    _need(isinstance(key, str) and ID.match(key), f"Invalid model ID: {key!r}")
    _need(isinstance(model, dict) and model.get("kind") in KINDS, f"{key}: choose a kind from {', '.join(KINDS)}.")
    _need(isinstance(model.get("label"), str) and 1 <= len(model["label"]) <= 120, f"{key}: give the model a short name.")
    if "mesh" in model:
        _need(set(model) == {"kind", "label", "mesh"}, f"{key}: unexpected fields.")
        mesh = model["mesh"]
        _need(isinstance(mesh, dict) and set(mesh) == {"size", "points", "triangles", "groups"}
              and _point(mesh["size"], 3) and min(mesh["size"]) > 0
              and isinstance(mesh["points"], str) and isinstance(mesh["triangles"], str)
              and len(mesh["points"]) + len(mesh["triangles"]) <= MAX_MESH_TEXT, f"{key}: invalid imported mesh.")
        groups = mesh["groups"]
        _need(isinstance(groups, list) and 1 <= len(groups) <= 64 and all(
            isinstance(g, list) and len(g) == 2 and _int(g[1], 1, 100_000) for g in groups), f"{key}: invalid mesh groups.")
        for finish, _ in groups:
            _finish(finish, key)
        return
    _need(set(model) == {"kind", "label", "shapes"}, f"{key}: a model has a kind, label and shapes.")
    _need(isinstance(model["shapes"], list) and 1 <= len(model["shapes"]) <= MAX_SHAPES,
          f"{key}: use 1 to {MAX_SHAPES} shapes.")
    for i, row in enumerate(model["shapes"], 1):
        check_shape(row, f"{key} shape {i}")
    _need(not model["shapes"][0].get("cut"), f"{key}: the first shape cannot be a cut.")


# ------------------------------------------------------------------------------------------ built-in catalogue
def _mm(value):
    if isinstance(value, dict):
        return {k: list(v) if k == "rotate" else v if k in ("cut", "finish", "shape") else _mm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_mm(v) for v in value]
    return round(value * 1000)


def _s(shape, finish, at=(0, 0, 0), **options):
    return {"shape": shape, "finish": finish, "at": at, **options}


def _box(finish, w, d, h, x=0, y=0, z=0, r=0):
    """A box centred on x, y and standing on z."""
    return _s("box", finish, (x - w / 2, y - d / 2, z), size=(w, d, h), **({"round": r} if r else {}))


def _rod(finish, r, h, x=0, y=0, z=0, top=None, rotate=None):
    return _s("cylinder", finish, (x, y, z), radius=r, height=h, **({"radius_top": top} if top is not None else {}),
              **({"rotate": rotate} if rotate else {}))


def _four(make, x, y):
    return [make(sx * x, sy * y) for sx in (-1, 1) for sy in (-1, 1)]


def _posts(finish, spacing, reach, r=5):
    # A cylinder turned to point at the person (-y).
    return [_rod(finish, r, reach, x, rotate=(90, 0, 0)) for x in (-spacing / 2, spacing / 2)]


def _burners():
    return [_s("lathe", "charcoal-fabric", (x, y, 6), profile=[(r - 6, 0), (r, 0), (r, 1), (r - 6, 1)])
            for x, y, r in ((-150, -110, 90), (150, -110, 75), (-150, 120, 75), (150, 120, 90))]


_RAW = {
    # handles
    "std.bar": ("handle", "Bar handle", [*_posts("steel", 160, 30), _s("cylinder", "steel", (-94, -32, 0), radius=6, height=188, rotate=(0, 90, 0))]),
    "std.slim-bar": ("handle", "Slim square bar", [*[_box("black-metal", 8, 28, 8, x, -14, -4) for x in (-96, 96)], _box("black-metal", 200, 8, 8, 0, -32, -4, 1)]),
    "std.bow": ("handle", "Bow handle", [_s("tube", "brass", path=[(-64, -2, 0), (-60, -16, 0), (-44, -27, 0), (0, -32, 0), (44, -27, 0), (60, -16, 0), (64, -2, 0)], radius=5)]),
    "std.knob": ("handle", "Round knob", [_s("lathe", "brass", rotate=(90, 0, 0), profile=[(0, 0), (9, 0), (6, 6), (6, 14), (14, 19), (16, 24), (14, 28), (0, 30)])]),
    "std.cup": ("handle", "Cup pull", [_s("ellipsoid", "black-metal", (0, 0, 0), size=(96, 48, 44)), _s("ellipsoid", "black-metal", (0, 0, -2), size=(90, 42, 38), cut=True), _s("box", "black-metal", (-60, 0, -60), size=(120, 60, 120), cut=True), _s("box", "black-metal", (-60, -60, -60), size=(120, 120, 52), cut=True)]),
    "std.edge-pull": ("handle", "Edge pull", [_box("steel", 200, 22, 3, 0, -11, 0), _box("steel", 200, 3, 14, 0, -21, -11)]),
    # legs
    "std.tapered-leg": ("leg", "Tapered wood leg", [_rod("walnut", 11, 120, top=20)]),
    "std.square-leg": ("leg", "Square metal leg", [_box("black-metal", 30, 30, 118, z=2), _box("black-metal", 36, 36, 2)]),
    "std.turned-leg": ("leg", "Turned bun leg", [_s("lathe", "oak", profile=[(0, 0), (16, 0), (30, 14), (36, 38), (32, 62), (20, 76), (18, 84), (26, 92), (30, 104), (30, 120), (0, 120)])]),
    "std.round-leg": ("leg", "Round steel leg", [_rod("steel", 25, 6), _rod("steel", 16, 114, z=6)]),
    # trim: extruded along x from a [y, z] profile
    "std.crown": ("trim", "Crown moulding", [_s("extrude", "white", height=1000, rotate=(90, 0, 90), profile=[(18, 0), (-18, 0), (-18, 10), (-26, 16), (-32, 30), (-46, 42), (-52, 56), (-52, 70), (18, 70)])]),
    "std.cove": ("trim", "Cove moulding", [_s("extrude", "white", height=1000, rotate=(90, 0, 90), profile=[(18, 0), (-18, 0), (-20, 12), (-26, 24), (-36, 33), (-46, 36), (-46, 46), (18, 46)])]),
    "std.flat-trim": ("trim", "Flat cornice", [_s("extrude", "white", height=1000, rotate=(90, 0, 90), profile=[(18, 0), (-30, 0), (-30, 30), (18, 30)])]),
    # decor
    "std.sofa": ("decor", "Sofa", [_box("linen", 2000, 880, 200, z=120, r=30), _box("linen", 1960, 220, 480, y=320, z=300, r=50), *[_box("linen", 180, 860, 460, x, 0, 120, 45) for x in (-910, 910)], *[_box("linen", 800, 620, 170, x, -90, 310, 45) for x in (-405, 405)], *_four(lambda x, y: _rod("walnut", 14, 125, x, y, top=20), 900, 360)]),
    "std.armchair": ("decor", "Armchair", [_box("charcoal-fabric", 760, 760, 180, z=200, r=35), _box("charcoal-fabric", 740, 180, 480, y=300, z=330, r=50), *[_box("charcoal-fabric", 130, 740, 340, x, 0, 220, 45) for x in (-325, 325)], *_four(lambda x, y: _rod("oak", 12, 205, x, y, top=19), 300, 290)]),
    "std.dining-table": ("decor", "Dining table", [_box("oak", 1800, 900, 30, z=715, r=4), _box("oak", 1500, 40, 80, y=-330, z=635), _box("oak", 1500, 40, 80, y=330, z=635), *_four(lambda x, y: _rod("oak", 20, 716, x, y, top=36), 780, 340)]),
    "std.chair": ("decor", "Dining chair", [_box("linen", 450, 440, 50, z=430, r=16), *[_rod("walnut", 11, 432, x, -170, top=17) for x in (-180, 180)], *[_s("tube", "walnut", path=[(x, 215, 0), (x, 190, 430), (x, 235, 830)], radius=14) for x in (-185, 185)], _box("walnut", 390, 22, 130, y=228, z=690, r=6)]),
    "std.coffee-table": ("decor", "Coffee table", [_s("cylinder", "walnut", (0, 0, 380), radius=450, height=30), *_four(lambda x, y: _rod("black-metal", 9, 380, x, y), 260, 260)]),
    "std.stool": ("decor", "Bar stool", [_s("cylinder", "linen", (0, 0, 640), radius=180, height=50), _s("cylinder", "black-metal", (0, 0, 628), radius=176, height=12), *_four(lambda x, y: _s("tube", "black-metal", path=[(x * 1.35, y * 1.35, 0), (x, y, 630)], radius=9), 115, 115), _s("lathe", "brass", (0, 0, 220), profile=[(188, 0), (198, 0), (198, 10), (188, 10)])]),
    "std.floor-lamp": ("decor", "Floor lamp", [_rod("black-metal", 140, 18), _rod("black-metal", 9, 1360, z=18), _s("lathe", "linen", (0, 0, 1290), profile=[(196, 0), (200, 0), (150, 290), (146, 290)])]),
    "std.table-lamp": ("decor", "Table lamp", [_s("lathe", "terracotta", profile=[(0, 0), (60, 0), (92, 50), (88, 120), (30, 210), (14, 230), (14, 290), (0, 290)]), _s("lathe", "linen", (0, 0, 260), profile=[(136, 0), (140, 0), (105, 190), (101, 190)])]),
    "std.pendant": ("decor", "Pendant light", [_rod("black-metal", 3, 700, z=240), _s("lathe", "black-metal", profile=[(196, 0), (200, 0), (170, 110), (60, 215), (14, 245), (0, 245), (0, 238), (54, 206), (164, 106)])]),
    "std.rug": ("decor", "Rug", [_box("taupe", 2300, 1600, 10), _box("linen", 2140, 1440, 2, z=9)]),
    "std.vase": ("decor", "Vase", [_s("lathe", "ivory", profile=[(0, 0), (55, 0), (92, 60), (96, 130), (62, 210), (36, 245), (42, 280), (34, 280), (28, 245), (54, 205), (0, 40)])]),
    "std.bowl": ("decor", "Bowl", [_s("lathe", "terracotta", profile=[(0, 0), (55, 0), (58, 8), (120, 50), (150, 95), (143, 95), (114, 56), (0, 16)])]),
    "std.books": ("decor", "Row of books", [_box(f, 28, 150, h, x, 0, 0, 2) for f, h, x in (("navy", 220, -78), ("ivory", 205, -49), ("terracotta", 230, -20), ("sage", 212, 9), ("graphite", 224, 38), ("taupe", 200, 67))]),
    "std.plant": ("decor", "Potted plant", [_s("lathe", "terracotta", profile=[(0, 0), (120, 0), (165, 280), (175, 280), (175, 310), (150, 310), (148, 270), (0, 270)]), *[_s("tube", "forest", path=[(0, 0, 260), (round(60 * math.cos(a)), round(60 * math.sin(a)), 560 + 40 * (i % 3)), (round(170 * math.cos(a)), round(170 * math.sin(a)), 800 + 90 * (i % 3))], radius=5) for i, a in enumerate(k * math.tau / 7 for k in range(7))], *[_s("ellipsoid", "forest", (round(210 * math.cos(a)), round(210 * math.sin(a)), 850 + 90 * (i % 3)), size=(240, 110, 26), rotate=(0, 25, round(math.degrees(a)))) for i, a in enumerate(k * math.tau / 7 for k in range(7))]]),
    "std.mirror": ("decor", "Round mirror", [_s("cylinder", "brass", (0, 12, 400), radius=400, height=24, rotate=(90, 0, 0)), _s("cylinder", "chrome", (0, -11, 400), radius=385, height=3, rotate=(90, 0, 0))]),
    # appliances
    "std.fridge": ("appliance", "Fridge freezer", [_box("steel", 595, 640, 1830, z=20, r=4), _box("graphite", 570, 600, 20), _box("steel", 595, 24, 690, y=-334, z=30, r=4), _box("steel", 595, 24, 1118, y=-334, z=728, r=4), *[_s("cylinder", "chrome", (-250, -375, z), radius=8, height=h) for z, h in ((330, 340), (780, 420))], *[_box("chrome", 12, 40, 12, -250, -358, z) for z in (350, 645, 800, 1170)]]),
    "std.oven": ("appliance", "Built-in oven", [_box("graphite", 560, 540, 580, z=5), _box("steel", 595, 22, 595, y=-281, r=3), _box("black-marble", 480, 4, 330, y=-293, z=70), _s("cylinder", "chrome", (-230, -325, 440), radius=8, height=460, rotate=(0, 90, 0)), *[_box("chrome", 12, 36, 12, x, -308, 434) for x in (-200, 200)], *[_rod("chrome", 17, 20, x, -291, 530, rotate=(90, 0, 0)) for x in (-180, 180)]]),
    "std.microwave": ("appliance", "Microwave", [_box("graphite", 500, 380, 290, r=5), _box("black-marble", 350, 5, 220, -60, -191, 35), _box("steel", 90, 5, 250, 190, -191, 20)]),
    "std.dishwasher": ("appliance", "Dishwasher", [_box("graphite", 595, 560, 820), _box("steel", 595, 22, 720, y=-290, z=100, r=3), _s("cylinder", "chrome", (-230, -335, 760), radius=8, height=460, rotate=(0, 90, 0)), *[_box("chrome", 12, 36, 12, x, -318, 754) for x in (-200, 200)]]),
    "std.washer": ("appliance", "Washing machine", [_box("white", 598, 580, 848, r=8), _rod("chrome", 200, 24, 0, -290, 400, rotate=(90, 0, 0)), _rod("graphite", 165, 32, 0, -290, 400, rotate=(90, 0, 0)), _box("graphite", 200, 6, 60, 150, -292, 750), _rod("chrome", 30, 24, -30, -290, 780, rotate=(90, 0, 0))]),
    "std.cooktop": ("appliance", "Induction hob", [_box("black-metal", 590, 520, 6, r=1), *_burners()]),
    "std.hood": ("appliance", "Chimney hood", [_box("steel", 600, 480, 60, r=2), _box("steel", 260, 260, 640, y=80, z=60)]),
    "std.sink": ("appliance", "Kitchen sink", [_box("steel", 560, 440, 200, z=-198, r=14), {**_box("steel", 500, 380, 200, z=-180, r=30), "cut": True}, _rod("chrome", 38, 4, z=-181)]),
    "std.tap": ("appliance", "Mixer tap", [_rod("chrome", 26, 40), _s("tube", "chrome", path=[(0, 0, 30), (0, 0, 280), (0, -18, 325), (0, -60, 350), (0, -120, 350), (0, -165, 325), (0, -180, 280), (0, -180, 235)], radius=12), _s("tube", "chrome", path=[(20, 0, 60), (80, -10, 85)], radius=7)]),
}
CATALOG = {key: {"kind": kind, "label": label, "shapes": _mm(shapes)} for key, (kind, label, shapes) in _RAW.items()}
LABELS_ZH = {
    "std.bar": ("圆杆拉手", "圓桿把手"), "std.slim-bar": ("细方拉手", "細方把手"), "std.bow": ("弓形拉手", "弓形把手"),
    "std.knob": ("圆钮", "圓鈕"), "std.cup": ("半圆扣手", "半圓扣手"), "std.edge-pull": ("封边拉手", "封邊把手"),
    "std.tapered-leg": ("锥形木脚", "錐形木腳"), "std.square-leg": ("方形金属脚", "方形金屬腳"),
    "std.turned-leg": ("车木圆脚", "車木圓腳"), "std.round-leg": ("圆形钢脚", "圓形鋼腳"),
    "std.crown": ("顶线", "頂線"), "std.cove": ("弧形顶线", "弧形頂線"), "std.flat-trim": ("平顶线", "平頂線"),
    "std.sofa": ("沙发", "沙發"), "std.armchair": ("单人沙发", "單人沙發"), "std.dining-table": ("餐桌", "餐桌"),
    "std.chair": ("餐椅", "餐椅"), "std.coffee-table": ("茶几", "茶几"), "std.stool": ("吧椅", "吧台椅"),
    "std.floor-lamp": ("落地灯", "落地燈"), "std.table-lamp": ("台灯", "檯燈"), "std.pendant": ("吊灯", "吊燈"),
    "std.rug": ("地毯", "地毯"), "std.vase": ("花瓶", "花瓶"), "std.bowl": ("碗", "碗"), "std.books": ("书籍", "書籍"),
    "std.plant": ("盆栽", "盆栽"), "std.mirror": ("圆镜", "圓鏡"), "std.fridge": ("冰箱", "冰箱"),
    "std.oven": ("嵌入式烤箱", "嵌入式烤箱"), "std.microwave": ("微波炉", "微波爐"), "std.dishwasher": ("洗碗机", "洗碗機"),
    "std.washer": ("洗衣机", "洗衣機"), "std.cooktop": ("电磁炉", "電磁爐"), "std.hood": ("抽油烟机", "抽油煙機"),
    "std.sink": ("水槽", "水槽"), "std.tap": ("水龙头", "水龍頭"),
}


def lookup(p, key):
    model = CATALOG.get(key) or p.get("models", {}).get(key)
    _need(model is not None, f"Unknown model {key!r}. Use a listed model or define one first.")
    return model


def label(p, key, lang="en"):
    if key in LABELS_ZH and lang != "en":
        return LABELS_ZH[key][1 if lang in ("zh-Hant", "zh-TW") else 0]
    return lookup(p, key)["label"]


# ------------------------------------------------------------------------------------------ measurements
def _rotation(angles):
    """Rows of the matrix that turns about x, then y, then z, as Manifold does."""
    a, b, c = (math.radians(v) for v in angles)
    sa, ca, sb, cb, sc, cc = math.sin(a), math.cos(a), math.sin(b), math.cos(b), math.sin(c), math.cos(c)
    return ((cc * cb, cc * sb * sa - sc * ca, cc * sb * ca + sc * sa),
            (sc * cb, sc * sb * sa + cc * ca, sc * sb * ca - cc * sa),
            (-sb, cb * sa, cb * ca))


def _extent(row):
    """Local box of a shape before rotate and at."""
    kind = row["shape"]
    if kind == "box":
        return (0, 0, 0), tuple(row["size"])
    if kind == "ellipsoid":
        return tuple(-v / 2 for v in row["size"]), tuple(v / 2 for v in row["size"])
    if kind == "cylinder":
        r = max(row["radius"], row.get("radius_top", 0))
        return (-r, -r, 0), (r, r, row["height"])
    if kind == "lathe":
        r, z = max(q[0] for q in row["profile"]), [q[1] for q in row["profile"]]
        return (-r, -r, min(z)), (r, r, max(z))
    if kind == "extrude":
        x, y = zip(*row["profile"])
        return (min(x), min(y), 0), (max(x), max(y), row["height"])
    r = row["radius"]
    axes = list(zip(*row["path"]))
    return tuple(min(a) - r for a in axes), tuple(max(a) + r for a in axes)


@lru_cache(maxsize=256)
def _bounds(text):
    low, high = [math.inf] * 3, [-math.inf] * 3
    for row in json.loads(text):
        if row.get("cut"):
            continue
        a, b = _extent(row)
        m, at = _rotation(row.get("rotate", (0, 0, 0))), row.get("at", (0, 0, 0))
        for i in range(8):
            q = [b[k] if i >> k & 1 else a[k] for k in range(3)]
            for k in range(3):
                v = sum(m[k][j] * q[j] for j in range(3)) + at[k]
                low[k], high[k] = min(low[k], v), max(high[k], v)
    return tuple(round(v) for v in low), tuple(round(v) for v in high)


def bounds(model):
    """A box around the model, slightly generous for turned round shapes."""
    if "mesh" in model:
        x, y, z = model["mesh"]["size"]
        return (-x // 2, -y // 2, 0), (x - x // 2, y - y // 2, z)
    return _bounds(json.dumps(model["shapes"], sort_keys=True))


def size(model):
    low, high = bounds(model)
    return [b - a for a, b in zip(low, high)]


# ------------------------------------------------------------------------------------------ project fields
def check_project(p):
    """Validate the optional visual fields. Projects without them cost nothing and keep their revision."""
    models = p.get("models", {})
    _need(isinstance(models, dict) and len(models) <= MAX_MODELS, f"Use up to {MAX_MODELS} project models.")
    total = 0
    for key, model in models.items():
        _need(not str(key).startswith("std."), "The std. prefix belongs to built-in models.")
        check_model(key, model)
        if "mesh" in model:
            total += len(model["mesh"]["points"]) + len(model["mesh"]["triangles"])
    _need(total <= MAX_MESH_TOTAL, "The imported models are too large for one project. Remove one first.")
    materials = p.get("materials", {})
    _need(isinstance(materials, dict) and len(materials) <= MAX_MATERIALS, f"Use up to {MAX_MATERIALS} project materials.")
    if materials:
        from .domain import DesignError
        from .render.library import check_material
        for key, material in materials.items():
            _need(key not in FINISH_NAMES, "That name belongs to a listed finish. Choose another ID.")
            try:
                same = check_material(key, material) == material
            except DesignError as exc:
                raise ModelError(str(exc)) from exc
            _need(same, f"{key}: invalid material.")
    items = p.get("decor", {})
    _need(isinstance(items, dict) and len(items) <= MAX_ITEMS, f"Use up to {MAX_ITEMS} decor items.")
    for key, item in items.items():
        _need(isinstance(key, str) and ID.match(key), f"Invalid item ID: {key!r}")
        _need(isinstance(item, dict) and {"model", "origin", "turn", "scale"} <= set(item)
              <= {"model", "origin", "turn", "scale", "finish"}, f"{key}: invalid item.")
        _need(lookup(p, item["model"])["kind"] in ITEM_KINDS, f"{key}: only decor and appliances stand on their own.")
        _need(isinstance(item["origin"], list) and len(item["origin"]) == 3
              and all(_int(v, -100_000_000, 100_000_000) for v in item["origin"]), f"{key}: invalid position.")
        _need(_int(item["turn"], 0, 359) and _int(item["scale"], 10, 1000), f"{key}: invalid turn or scale.")
        if "finish" in item:
            _finish(item["finish"], key, materials)
    for key, d in p["definitions"].items():
        if "fittings" in d:
            check_fittings(p, key, d)
    check_look(p.get("look", {}), materials)
    try:
        staging.check_staging(p)
    except staging.StagingError as exc:
        raise ModelError(str(exc)) from exc


def check_fittings(p, key, d):
    fittings = d["fittings"]
    _need(isinstance(fittings, dict) and set(fittings) <= set(FITTINGS), f"{key}: invalid fittings.")
    for part, entry in fittings.items():
        _need(isinstance(entry, dict) and "model" in entry and set(entry) <= {"model", "finish"}, f"{key}: invalid {part}.")
        _need(lookup(p, entry["model"])["kind"] == part, f"{key}: {entry['model']} is not a {part}.")
        if "finish" in entry:
            _finish(entry["finish"], key, p.get("materials", {}))
    _need(d["family"] not in {"panel", "worktop"} or not fittings, "A loose board has no handles, legs or trim.")


def check_look(look, materials=()):
    _need(isinstance(look, dict) and set(look) <= {"room", "light", "cabinet_light", "finishes"}, "Invalid saved look.")
    _need(look.get("room", "daylight") in ROOMS and look.get("light", "noon") in LIGHTS
          and _int(look.get("cabinet_light", 0), 0, 150), "Invalid room or light.")
    finishes = look.get("finishes", {})
    _need(isinstance(finishes, dict) and len(finishes) <= 24, "Use up to 24 saved finishes.")
    for target, spec in finishes.items():
        _need(isinstance(target, str) and 0 < len(target) <= 160 and isinstance(spec, dict)
              and is_finish(spec.get("finish"), materials)
              and set(spec) <= {"finish", "color", "roughness", "grain_scale"}, "Invalid saved finish.")
        _need("color" not in spec or isinstance(spec["color"], str) and COLOR.match(spec["color"]),
              "Use an sRGB colour such as #B58965.")
        for name, lo, hi in (("roughness", .05, 1), ("grain_scale", .25, 4)):
            _need(name not in spec or type(spec[name]) in (int, float) and lo <= spec[name] <= hi,
                  f"{name}: use {lo} to {hi}.")


# ------------------------------------------------------------------------------------------ placement
def _turned(degrees):
    if degrees % 90 == 0:
        c, s = ((1, 0), (0, 1), (-1, 0), (0, -1))[degrees // 90 % 4]
    else:
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return [[c, s, 0], [-s, c, 0], [0, 0, 1]]


def fitting_rows(iid, d, parts, point, vector):
    """Where each handle, leg and trim of one cabinet goes, plus its purchasing quantity.

    ``axes`` are the world directions of the model's x, y and z. ``scale`` stretches the model before turning."""
    placements, counts = [], {}
    fittings = d.get("fittings", {})
    rows = {r["role"]: r for r in parts}

    def put(part, origin, axes, scale=(1, 1, 1), length=None):
        entry = fittings[part]
        placements.append({"id": f"{iid}/{part}-{counts.get(part, 0) + 1}", "module_id": iid, "part": part,
                           "model": entry["model"], "origin": [round(v) for v in origin],
                           "axes": [list(a) for a in axes], "scale": list(scale),
                           **({"length": length / 1000} if length else {}),
                           **({"finish": entry["finish"]} if "finish" in entry else {})})
        counts[part] = counts.get(part, 0) + 1

    if "handle" in fittings:
        for role, row in rows.items():
            if d.get("corner", {}).get("type") == "L" and role == "door-1":
                continue                 # a folding pair opens by the handle on its free door
            drawer = d["drawers"] and re.fullmatch(r"drawer-\d+-front", role)
            hand = row["hand"]
            # Roles keep the definition's left and right; a mirrored row swaps its hand. A glazed door carries the
            # handle on the stile opposite its hinges.
            free = "right" if (hand == "left") != row["mirrored"] else "left"
            stile = re.fullmatch(r"door-\d+-" + free, role)
            if not (drawer or stile or re.fullmatch(r"door-\d+", role)):
                continue
            a, b, c = row["axes"]
            length, height, thick = row["finished"]
            back = [-v for v in c]
            if drawer:
                u, v, axes = length / 2, height / 2, (a, back, b)
            else:
                inset = length / 2 if stile else min(45_000, length / 2)
                u = length - inset if hand == "left" else inset
                reach = min(150_000, height / 2)
                v = reach if d["family"] == "wall" else height / 2 if d["family"] == "wardrobe" else height - reach
                axes = (b, back, [-n for n in a])
            put("handle", [o + u * a[i] + v * b[i] + thick * c[i] for i, o in enumerate(row["origin"])], axes)
    frame = [vector(axis) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    if "leg" in fittings and d["toe"]:
        inset = min(50_000, d["width"] // 4, d["depth"] // 4)
        for x in (inset, d["width"] - inset):
            for y in (inset, d["depth"] - inset):
                put("leg", point((x, y, 0)), frame, (1, 1, "height"), d["toe"])
    if "trim" in fittings:
        put("trim", point((0, 0, d["height"])), frame, ("width", 1, 1), d["width"])
    return placements, counts


def visual(p, fittings):
    """Everything the live view and the photos draw besides boards. None when a project has no visual fields."""
    items = [{"id": key, "part": "item", "model": item["model"], "origin": item["origin"],
              "axes": _turned(item["turn"]), "scale": [item["scale"] / 100] * 3,
              **({"finish": item["finish"]} if "finish" in item else {})}
             for key, item in sorted(p.get("decor", {}).items())]
    placed = [*fittings, *items]
    if not placed and not p.get("look") and not p.get("staging") and not p.get("materials"):
        return None
    return {**({"staging": p["staging"]} if p.get("staging") else {}), "look": p.get("look", {}), "placements": placed,
            "models": {key: lookup(p, key) for key in sorted({row["model"] for row in placed})},
            **({"materials": p["materials"]} if p.get("materials") else {})}


# ------------------------------------------------------------------------------------------ what an agent reads
def guide(p=None):
    """The on-demand reference returned with the schema of a visual command. Kept short on purpose."""
    models = {**CATALOG, **((p or {}).get("models", {}))}
    listed = {kind: {key: [round(v / 1000) for v in size(m)] for key, m in models.items() if m["kind"] == kind}
              for kind in KINDS}
    from .render import library, recipes
    return {
        "models_mm": listed, "finishes": list(FINISH_NAMES),
        "materials": [*library.BUILTIN, *(p or {}).get("materials", {})],
        "material_recipe": "SetFinish takes a listed finish or a material. When none fits, write one with DefineMaterial, then use its id in "
                           "the same batch. base sets the pattern: " + ", ".join(recipes.BASES) + ". color is the ground, second the veins, "
                           "chips, joints or weft. Keep contrast below .7 and real sizes: a marble slab repeats every 2000 to 3000 mm. "
                           "Fields left out get good defaults. A made material is a visual idea, never a product that can be ordered.",
        "material_example": {"action": "DefineMaterial", "id": "warm-gold-marble", "label": "Warm marble, thin gold veins", "base": "marble",
                             "color": "#efe8dc", "second": "#b08a4e", "contrast": 0.5, "detail": 0.8, "gloss": 0.35, "angle": 35},
        "frame": "x right, y towards the back wall, z up. A handle is centred on its mounting face, runs along x and "
                 "sticks out along -y. A leg, decor or appliance stands on z=0, centred. Trim starts at x=0, is 1000 mm "
                 "long and is stretched to the cabinet width.",
        "shapes": {
            "box": "size [x,y,z] from its low corner; round = corner radius",
            "ellipsoid": "size [x,y,z], centred", "cylinder": "radius, height along z; radius_top makes a taper",
            "lathe": "profile [[radius,z],...], a closed outline spun around z",
            "extrude": "profile [[x,y],...] closed, raised along z by height",
            "tube": "path [[x,y,z],...] with radius, for bent bars",
            "every shape": "optional at [x,y,z], rotate [x,y,z] degrees, finish, cut:true removes it from earlier shapes",
        },
        "photo_set": "SetRoom, SetLight, SetCamera, SetPlace, SetTour and RemoveStaging describe the room for photos, never the boards. Opening "
                     "'at' runs from the left end of the back wall, or from the back corner of a side wall. A light hangs 'over' "
                     "a cabinet, board or item, or sits at a position. A camera looks at an ID, or from eye to look_to. "
                     "Use a saved camera with the render setting camera.",
        "tour": "A customer walks through the room in one HTML file. SetPlace turns a saved camera into a stop with a short name "
                "and one plain sentence. Use only numbers that the design confirms. SetTour sets the title, the order and which "
                "finishes the customer may change. Stand cameras at eye height on free floor, and show every cabinet at least once.",
        "example": {"action": "DefineModel", "id": "leaf-pull", "label": "Leaf pull", "kind": "handle", "unit": "mm",
                    "shapes": [{"shape": "tube", "path": [[-60, 0, 0], [0, -30, 0], [60, 0, 0]], "radius": 5,
                                "finish": "brass"}]},
    }
