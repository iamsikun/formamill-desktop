"""Render recipes shared by the desktop, worker and MCP. No CAD or renderer imports here."""
from __future__ import annotations

from copy import deepcopy
import math
import re

from ..agent_commands import BOOL, ID, array, check, choices, number, record
from ..domain import DesignError
from ..models import FINISH_NAMES, LIGHTS, is_finish

MATERIAL = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
TONES = ("photo", "true")                # the curves are in tone.py, which needs NumPy

PRESETS = {
    "daylight": {"floor": "planks", "wall": "ivory", "lighting": 65, "decor": True},
    "boutique": {"floor": "parquet", "wall": "taupe", "lighting": 100, "decor": True},
    "loft": {"floor": "planks", "wall": "ivory", "lighting": 80, "decor": True},
    "studio": {"floor": "plain", "wall": "white", "lighting": 0, "decor": False},
}
VIEWS = ("overview", "elevation", "detail", "high", "aisle")
LONG_EDGE = {"preview": 768, "standard": 1920, "print": 3840}
ASPECTS = {"16:9": (16, 9), "4:3": (4, 3), "1:1": (1, 1), "4:5": (4, 5), "9:16": (9, 16)}
FINISHES = FINISH_NAMES
SLOTS = ("fronts", "body", "counter")
DEFAULTS = {"preset": "daylight", "quality": "standard", "aspect": "16:9",
            "views": ["overview", "elevation", "detail"], "exposure": 0, "lens_mm": 42, "zoom": 100,
            "key": "left", "light": "noon", "tone": "photo", "finishes": [], "isolate": False, "product_mask": False, "facts": False}
FINISH = record({"target": {**ID, "maxLength": 160,
                             "description": "fronts, body, counter, material SKU, module ID or exact part_id."},
                 "finish": {"type": "string", "minLength": 2, "maxLength": 48,
                            "description": "One of " + ", ".join(FINISHES) + ", or a material ID."}},
                {"color": {"type": "string", "minLength": 7, "maxLength": 7,
                           "description": "#RRGGBB in sRGB. For wood or stone this tints the grain."},
                 "roughness": number(0.05, 1, "number"),
                 "grain_scale": {**number(0.25, 4, "number"), "description": "2 doubles the size of the wood or stone pattern."}})
SCHEMA = record({}, {
    "preset": choices(*PRESETS), "quality": choices(*LONG_EDGE), "aspect": choices(*ASPECTS),
    "views": array(choices(*VIEWS), 1, len(VIEWS)),
    "focus": {**ID, "maxLength": 160, "description": "Frame a module or part ID. The rest of the design stays in view where visible."},
    "camera": {**ID, "description": "Take the overview from one of the project's saved cameras."},
    "facts": {**BOOL, "description": "Also label each object and measure the picture: burnt or black areas, product share, clashes."},
    "isolate": {**BOOL, "description": "Show only the focus module or part, hiding other products."},
    "product_mask": {**BOOL, "description": "Also output a grayscale PNG per shot, white for the CAD product, black for background. Use to preserve the product when restyling."},
    "angle": {**number(-65, 65), "description": "Camera angle in degrees from the cabinet front, positive to the right."},
    "lens_mm": number(24, 100), "exposure": {**number(-2, 2, "number"), "description": "Exposure offset in stops."},
    "zoom": {**number(70, 160), "description": "Framing in percent. 100 fits the subject. Larger values can crop the product."},
    "key": choices("left", "right"), "light": choices(*LIGHTS), "floor": choices("planks", "parquet", "plain", "marble"),
    "wall": choices("white", "ivory", "taupe", "graphite", "sage"),
    "lighting": {**number(0, 150), "description": "Cabinet accent lighting in percent. 0 disables it."},
    "tone": {**choices(*TONES), "description": "photo looks like a camera. true keeps finish colours exact for comparing samples."},
    "decor": BOOL, "finishes": array(FINISH, 0, 48),
})
# The only place a file-backed finish can be chosen is the local desktop/CLI. In particular,
# there is no filename, URL or asset reference for an external client to substitute.
LOCAL_SCHEMA = deepcopy(SCHEMA)
LOCAL_SCHEMA["properties"]["finishes"]["items"]["properties"]["finish"] = {"type": "string", "minLength": 2, "maxLength": 48}
LOCAL_SCHEMA["properties"]["sample_width_mm"] = number(50, 10000)
_VECTOR = array(number(-1.000001, 1.000001, "number"), 3, 3)
LOCAL_SCHEMA["properties"]["canvas_view"] = record({"back": _VECTOR, "up": _VECTOR, "orthographic": BOOL})


def slot(row):
    role = row["role"]
    if role.startswith("door-") or re.fullmatch(r"drawer-\d+-front", role):
        return "fronts"
    if role == "board" and (row["material"] == "REF_STONE_20" or abs(row["axes"][2][2]) == 1):
        return "counter"
    return "body"


def boards(compiled):
    rows = [r for r in compiled["parts"] if r["classification"] in {"make", "purchased"}]
    if not rows or len({r["part_id"] for r in rows}) != len(rows):
        raise DesignError("A render needs a non-empty set of unique cabinet parts.")
    return rows


def finish_targets(compiled):
    return {k for r in boards(compiled) if r["material"] != "REF_GLASS_6"
            for k in (r["part_id"], r["module_id"], r["material"], slot(r))}


def _saved_look(options, compiled):
    """The project's saved look sits between the preset and this photo's own settings."""
    visual = (compiled or {}).get("visual", {})
    look, own = visual.get("look", {}), visual.get("staging", {}).get("room", {})
    if own:
        options = {"floor": own.get("floor", "planks"), "wall": own.get("walls", "ivory"), **options}
    if not look:
        return options
    result = dict(options)
    if "room" in look:
        result.setdefault("preset", look["room"])
    if "light" in look:
        result.setdefault("light", look["light"])
    if "cabinet_light" in look:
        result.setdefault("lighting", look["cabinet_light"])
    known, chosen = finish_targets(compiled), {f["target"] for f in options.get("finishes", [])}
    saved = [{"target": k, **v} for k, v in sorted(look.get("finishes", {}).items()) if k in known - chosen]
    if saved:
        result["finishes"] = [*options.get("finishes", []), *saved]
    return result


def settings(options=None, compiled=None, *, local=False):
    """Expand once for approval. Never allow a client to choose paths, engine flags or programs."""
    options = {} if options is None else options
    check(LOCAL_SCHEMA if local else SCHEMA, options, "render.settings")
    options = _saved_look(options, compiled)
    preset = options.get("preset", DEFAULTS["preset"])
    result = deepcopy({**DEFAULTS, **PRESETS[preset], **options})
    if len(set(result["views"])) != len(result["views"]):
        raise DesignError("Select each render view only once.")
    if pose := result.get("canvas_view"):
        if result["views"] != ["overview"] or "angle" in result:
            raise DesignError("Use the canvas orientation on a single hero shot, without an angle override.")
        back, up = pose["back"], pose["up"]
        if (abs(math.hypot(*back) - 1) > 1e-5 or abs(math.hypot(*up) - 1) > 1e-5
                or abs(sum(x * y for x, y in zip(back, up))) > 1e-5):
            raise DesignError("Invalid canvas orientation.")
    if "camera" in result:
        if "canvas_view" in result or "overview" not in result["views"]:
            raise DesignError("Use a saved camera for the overview shot only.")
        if compiled is not None and result["camera"] not in compiled.get("visual", {}).get("staging", {}).get("cameras", {}):
            raise DesignError(f"This project has no camera called {result['camera']}.")
    if result["isolate"] and "focus" not in result:
        raise DesignError("Choose a focus to photograph in isolation.")
    if "aisle" in result["views"] and "focus" in result:
        raise DesignError("Use the entire design for an aisle view.")
    if result["decor"] and preset == "studio":
        raise DesignError("For set dressing choose daylight or boutique.")
    targets = set()
    if any(item["finish"] == "sample" for item in result["finishes"]):
        result.setdefault("sample_width_mm", 1200)
    elif "sample_width_mm" in result:
        raise DesignError("Apply the local material sample to a surface first.")

    materials = (compiled.get("visual") or {}).get("materials", {}) if compiled is not None else None
    for item in result["finishes"]:
        # Without the project only the form can be checked. The render itself always has the project.
        if not (local and item["finish"] == "sample" or is_finish(item["finish"], materials or ())
                or materials is None and MATERIAL.match(item["finish"])):
            raise DesignError("Choose a listed finish or a material of this project.")
        if "color" in item and not re.fullmatch("#[0-9a-fA-F]{6}", item["color"]):
            raise DesignError("Use an sRGB colour such as #B58965.")
        if item["target"] in targets:
            raise DesignError("Select one finish per target.")
        targets.add(item["target"])
    if compiled is not None:
        rows = boards(compiled)
        if "aisle" in result["views"]:
            from .aisle import find_aisle
            if find_aisle(rows) is None:
                raise DesignError("An aisle shot requires a clear passage between two facing rows of tall cabinets.")
        visible = {key for r in rows for key in (r["part_id"], r["module_id"])}
        if "focus" in result and result["focus"] not in visible:
            raise DesignError("Choose a focus from the current cabinet or part IDs.")
        known = finish_targets(compiled)
        if targets - known:
            raise DesignError("No opaque surfaces match: " + ", ".join(sorted(targets - known)))
        for op in compiled["operations"]:
            if op["validation_errors"] and op["part_id"] in visible:
                raise DesignError(f"Cannot render unvalidated operation: {op['operation_id']}")
    return result


def dimensions(recipe):
    w, h = ASPECTS[recipe["aspect"]]
    size = LONG_EDGE[recipe["quality"]]
    return round(w * size / max(w, h)), round(h * size / max(w, h))


def describe(recipe, zh=False):
    """Show the parameters covered by the one-use approval, including every finish override."""
    from .labels import LABELS

    def label(key):
        return LABELS[key][1] if zh and key in LABELS else key

    r = settings(recipe)
    w, h = dimensions(r)
    rows = [f"{label(r['preset'])} · {w} × {h} · {', '.join(map(label, r['views']))}"]
    labels = ("焦点", "角度", "主光", "灯带", "时间", "地板", "墙面", "软装") if zh else (
        "Focus", "Angle", "Key", "LED", "Time", "Floor", "Wall", "Decor")
    angle = f"{r['angle']}°" if "angle" in r else ("自动" if zh else "Auto")
    values = [r.get("focus", "—"), angle, label(r["key"]), f"{r['lighting']}%", label(r["light"]),
              label(r["floor"]), label(r["wall"]), "✓" if r["decor"] else "—"]
    rows.append(" · ".join(f"{k} {v}" for k, v in zip(labels, values)))
    rows.append(f"{r['lens_mm']} mm · {r['zoom']}% · {r['exposure']:+g} EV")
    if r["isolate"]:
        rows.append("仅拍所选" if zh else "Isolate selection")
    if r["tone"] == "true":
        rows.append("真实色彩" if zh else "True colour")
    if r["product_mask"]:
        rows.append("附带产品蒙版" if zh else "Include product masks")
    for f in r["finishes"]:
        roughness = f" · {f['roughness']}" if "roughness" in f else ""
        target = label(f["target"]) if f["target"] in SLOTS else f["target"]
        rows.append(f"{target} → {label(f['finish'])} {f.get('color', '')}{roughness}")
    return "\n".join(rows)
