"""Typed furniture commands. The model never supplies a replacement project graph."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal

from . import models, production, recipe as recipes, staging, starter
from .brief import FIELDS as BRIEF_FIELDS, validate as validate_brief
from .domain import DesignError, _occupied_box, add, compile_project, definition, detach, duplicate, integer, resize_run, um, RAIL, zones

MATERIALS = ("REF_WHITE_18", "REF_OAK_18", "REF_DARK_18", "REF_BLUE_18", *starter.MATERIALS)
DIMENSIONS = ("width", "depth", "height", "thickness")
FAMILIES = ("base", "wall", "wardrobe", "open", "vanity", "drawers", "corner", "panel", "worktop")
LENGTH_FIELDS = ("width", "depth", "height", "thickness", "back", "toe", "gap",
                 "shelf_front_clearance", "shelf_side_clearance", "allowance")
WARNING_CODES = {
    "MANUFACTURING_SCOPE_UNCONFIRMED", "REFERENCE_RULES_AND_MACHINE_UNAPPROVED",
    "HARDWARE_MODEL_UNCONFIRMED", "PLUMBING_CLEARANCE_MISSING", "DOOR_SWING_CLEARANCE",
    "DRAWER_TRAVEL_UNCONFIRMED", "DRAWER_OPEN_CLEARANCE", "SLIDE_LENGTH_UNAVAILABLE",
    # Not decided yet: every new cabinet starts with these. They are reported, and still stop release for manufacture.
    "THICKNESS_ASSUMED", "EDGE_BANDING_UNDEFINED", "JOINERY_UNDEFINED", "HARDWARE_DRILLING_UNDEFINED",
    "MACHINING_UNDEFINED", "PURCHASED_ITEM_UNCONFIRMED",
}


def record(required, optional=None):
    return {"type": "object", "properties": {**required, **(optional or {})},
            "required": list(required), "additionalProperties": False}


def choices(*values):
    return {"enum": list(values)}


def array(items, minimum=0, maximum=100):
    return {"type": "array", "items": items, "minItems": minimum, "maxItems": maximum}


def number(lo, hi, kind="integer"):
    return {"type": kind, "minimum": lo, "maximum": hi}


MAX_COMMANDS = 1000          # one preview can hold a whole room; the operator still approves it as one change

TEXT = {"type": "string", "minLength": 1, "maxLength": 256}
ID = {**TEXT, "maxLength": 96}
BOOL = {"type": "boolean"}
UNIT = choices("mm", "cm", "in")
VALUE = number(-100000, 100000, "number")
POINT = array(VALUE, 3, 3)
MEASURE = {"value": VALUE, "unit": UNIT}
BAY = {**number(0, 13), "description": "Opening between uprights, 1 from the left. 0 is the full width."}
SCOPE = {"scope": choices("instance", "linked")}
TARGET = {"target": ID}
OPERATION = record({
    "type": choices("blind_hole", "through_hole", "straight_groove", "rectangular_opening", "round_opening"),
    "face": choices("front", "back"), "at": array(VALUE, 2, 2), "size": array(VALUE, 1, 2), "depth": VALUE,
})
REQUIREMENTS = record({}, {key: {"type": "string", "maxLength": 500} for key in BRIEF_FIELDS})
FINISH = {"type": "string", "minLength": 2, "maxLength": 48,
          "description": "A listed finish, a material ID or #RRGGBB. command_schema for a visual command lists them."}
PROFILE = array(array(VALUE, 2, 2), 3, models.MAX_POINTS)
SHAPE = record({"shape": choices(*models.SHAPES)}, {
    "size": POINT, "radius": VALUE, "radius_top": VALUE, "height": VALUE, "round": VALUE, "profile": PROFILE,
    "path": array(POINT, 2, models.MAX_POINTS), "at": POINT, "rotate": array(number(-360, 360, "number"), 3, 3),
    "finish": FINISH, "cut": BOOL})
HEX = {"type": "string", "minLength": 7, "maxLength": 7, "description": "#RRGGBB in sRGB."}
SIDES = ("left", "right", "front", "top")
# Looks, fittings and decor. They never change a board, so their sizes are not manufacturing measurements.
VISUAL_COMMANDS = {
    "DefineModel": ({"id": ID, "label": {**TEXT, "maxLength": 120}, "kind": choices(*models.KINDS), "unit": UNIT,
                     "shapes": array(SHAPE, 1, models.MAX_SHAPES)}, {}),
    "RemoveModel": ({"id": ID}, {}),
    "DefineMaterial": ({"id": {**ID, "maxLength": 48, "description": "Small letters, numbers and dashes."},
                        "label": {**TEXT, "maxLength": 60}, "base": choices(*recipes.BASES)},
                       {"color": HEX, "second": HEX, "wood": choices(*recipes.WOODS),
                        **{k: {**number(low, high, "integer" if k == "seed" else "number"), "description": words}
                           for k, (low, high, _, words) in recipes.NUMBERS.items()}}),
    "RemoveMaterial": ({"id": ID}, {}),
    "SetFitting": ({**TARGET, "part": choices(*models.FITTINGS), "model": {**ID, "description": "A model ID, or none."}},
                   {**SCOPE, "finish": FINISH}),
    "PlaceItem": ({"id": ID}, {"model": ID, "position": POINT, "unit": UNIT, "beside": ID, "side": choices(*SIDES),
                               "turn": number(0, 359), "scale": number(10, 1000), "finish": FINISH}),
    "RemoveItem": ({"id": ID}, {}),
    "SetLook": ({}, {"room": choices(*models.ROOMS), "light": choices(*models.LIGHTS), "cabinet_light": number(0, 150)}),
    "SetFinish": ({"surface": {**ID, "maxLength": 160,
                               "description": "fronts, body, counter, a material SKU, cabinet ID or part ID."},
                   "finish": {**FINISH, "description": "A listed finish, a material ID, or default. command_schema lists them."}},
                  {"color": {"type": "string", "minLength": 7, "maxLength": 7}, "roughness": number(.05, 1, "number"),
                   "grain_scale": number(.25, 4, "number")}),
    "SetRoom": ({}, {"unit": UNIT, "width": VALUE, "depth": VALUE, "height": VALUE, "offset": VALUE,
                     "floor": choices(*staging.FLOORS), "walls": choices(*staging.PAINTS), "openings": array(record(
                         {"wall": choices(*staging.WALLS), "kind": choices(*staging.OPENINGS), "at": VALUE,
                          "size": array(VALUE, 2, 2)}, {"sill": VALUE}), 0, 12),
                     "sun": record({"latitude": number(-66, 66, "number"), "month": number(1, 12), "day": number(1, 31),
                                    "hour": number(0, 24, "number"), "facing": number(0, 360, "number")}), "remove": BOOL}),
    "SetLight": ({"id": ID, "kind": choices(*staging.LIGHTS)}, {
        "position": POINT, "unit": UNIT, "over": ID, "drop": VALUE, "length": VALUE, "count": number(1, 12),
        "kelvin": number(1800, 8000), "strength": number(1, 400)}),
    "SetCamera": ({"id": ID}, {"eye": POINT, "look_to": POINT, "look_at": ID, "angle": number(-90, 90), "height": VALUE,
                               "distance": VALUE, "unit": UNIT, "lens_mm": number(14, 100)}),
    "SetPlace": ({"camera": ID}, {"name": {"type": "string", "maxLength": 60}, "caption": {"type": "string", "maxLength": 240},
                                  "stop": number(1, 12)}),
    "SetTour": ({}, {"title": {"type": "string", "maxLength": 80}, "order": array(ID, 0, 12),
                     "finishes": array(choices(*staging.SURFACES), 0, 3), "remove": BOOL}),
    "RemoveStaging": ({"id": ID, "kind": choices("light", "camera", "place")}, {}),
}
STAGING = frozenset({"SetRoom", "SetLight", "SetCamera", "SetPlace", "SetTour", "RemoveStaging"})
COMMANDS = {
    "SetDimension": ({**TARGET, "field": choices(*DIMENSIONS), **MEASURE}, SCOPE),
    "AdjustDimension": ({**TARGET, "field": choices(*DIMENSIONS), **MEASURE}, SCOPE),
    "MatchDimension": ({**TARGET, "field": choices(*DIMENSIONS), "reference": ID}, SCOPE),
    "SetConstruction": ({**TARGET, "field": choices(*LENGTH_FIELDS[4:]), **MEASURE}, SCOPE),
    "SetShelfHeight": ({**TARGET, "shelf": ID, **MEASURE}, {**SCOPE, "bay": BAY}),
    "AddShelf": ({**TARGET, "shelf": ID, **MEASURE}, {**SCOPE, "bay": BAY}),
    "RemoveShelf": ({**TARGET, "shelf": ID}, SCOPE),
    # An upright board. ``value`` is its left face, measured from the left side of the cabinet.
    "SetDivider": ({**TARGET, "divider": ID, **MEASURE}, SCOPE),
    "RemoveDivider": ({**TARGET, "divider": ID}, SCOPE),
    # A hanging rail. ``value`` is its underside, measured like a shelf from the underside of the cabinet.
    "SetRail": ({**TARGET, "rail": ID, **MEASURE}, {**SCOPE, "bay": BAY}),
    "RemoveRail": ({**TARGET, "rail": ID}, SCOPE),
    # mixed: ``count`` doors and ``drawers`` drawers in a bank ``drawer_height`` high at the top or bottom.
    "SetFront": ({**TARGET, "front": choices("open", "doors", "drawers", "mixed"), "count": number(0, 12)},
                 {**SCOPE, "drawers": number(1, 12), "drawer_height": VALUE, "drawers_at": choices("top", "bottom"), "unit": UNIT}),
    # L: two legs, ``size`` deep, with a folding pair of doors. blind: ``size`` is the width hidden by the next run.
    "SetCorner": ({**TARGET, "type": choices("L", "blind", "none")}, {**SCOPE, "size": VALUE, "unit": UNIT}),
    "SetHardware": ({**TARGET, "kind": choices(*starter.KINDS), "model": choices(*starter.HARDWARE, "none")}, SCOPE),
    "SetMaterial": ({**TARGET, "surface": choices("body", "front"), "material": choices(*MATERIALS)}, SCOPE),
    "SetGrain": ({**TARGET, "grain": choices("vertical", "horizontal", "none", "x", "y")}, SCOPE),
    "SetGlass": ({**TARGET, "glazed": BOOL}, SCOPE),
    "SetInternalDrawers": ({**TARGET, "count": number(0, 24)}, SCOPE),
    "Move": ({**TARGET, "position": POINT, "unit": UNIT}, {"relative": BOOL}),
    "Rotate": ({**TARGET, "quarter_turns": number(0, 3)}, {}),
    "Mirror": ({**TARGET, "mirrored": BOOL}, {}),
    "Copy": ({**TARGET, "new_id": ID, "position": POINT, "unit": UNIT,
              "mode": choices("linked", "independent", "mirrored")}, {}),
    "Detach": (TARGET, {}),
    "Delete": (TARGET, {}),
    "Align": ({"targets": array(ID, 2), "axis": choices("x", "y", "z")}, {}),
    "ResizeRun": ({"targets": array(ID, 1), "locked": array(ID), "allocation": choices("equal", "proportional")},
                  {**MEASURE, "keep_total": BOOL}),
    "Insert": ({"id": ID, "family": choices(*FAMILIES), "width": VALUE, "depth": VALUE, "height": VALUE,
                "unit": UNIT}, {"position": POINT, "doors": number(0, 12), "drawers": number(0, 12),
                               "corner": choices("L", "blind"), "corner_size": VALUE}),
    "SetEdging": ({**TARGET, "board": ID, "edge": choices("x_min", "x_max", "y_min", "y_max"), **MEASURE}, SCOPE),
    "SetMachining": ({**TARGET, "board": ID, "unit": UNIT, "operations": array(OPERATION, 0, 24)}, SCOPE),
    "SetRequirements": ({"fields": REQUIREMENTS}, {}),
    "SetRule": ({"id": ID, "rule": choices(*staging.RULES, "none")}, {**MEASURE, "target": ID, "amount": number(1, 10**8, "number")}),
    "SetManufacturingScope": ({"targets": array(ID)}, {}),
    # The named presets only. Their sizes, the machine and the construction rules are DESKTOP_COMMANDS.
    "SetJoineryPreset": ({"preset": choices(*production.PRESETS)}, {}),
    **VISUAL_COMMANDS,
}
COMMAND_SCHEMA = {"anyOf": [record({"action": choices(action), **required}, optional)
                            for action, (required, optional) in COMMANDS.items()]}
# Reference shop settings edited in the FormaMill window only. They are not part of the public tool schema, so a
# model or an external client can never propose them, and a model-written plan containing one is rejected.
RATE = {"type": "string", "minLength": 1, "maxLength": 32}
DESKTOP_COMMANDS = {
    "SetStockProfile": ({"width": VALUE, "height": VALUE, "trim": VALUE, "kerf": VALUE, "unit": UNIT}, {}),
    "SetQuoteRates": ({"rates": {"type": "object", "additionalProperties": {
        "type": "object", "additionalProperties": RATE}}}, {}),
    # A model read from a local file. Agents cannot open files, so only the FormaMill window can send one.
    "ImportModel": ({"id": ID, "model": {"type": "object"}}, {}),
    # A material from this computer's own library. Only a person can say which product it is.
    "ImportMaterial": ({"id": ID, "material": {"type": "object"}}, {}),
    # Shop rules and the router. ``sizes`` holds lengths in ``unit``; what is not named keeps its value.
    "SetJoineryRules": ({}, {
        "unit": UNIT, "sizes": record({}, dict.fromkeys(production.JOINERY_SIZES, VALUE)),
        "slide_positions": array(VALUE, 1, 24), "hinge_plate": choices(*production.HINGE_PLATES),
        "reset": BOOL, "remove": BOOL}),
    "SetConstructionRules": ({}, {
        "unit": UNIT, "sizes": record({}, dict.fromkeys(production.RULE_SIZES, VALUE)),
        "hinges": array(record({"count": number(1, 12)}, {"up_to": VALUE}), 1, 12), "reset": BOOL}),
    "SetRouterProfile": ({}, {
        "unit": UNIT, "sizes": record({}, dict.fromkeys(production.ROUTER_SIZES, VALUE)),
        "grain_axis": choices("x", "y", "none"), "remove": BOOL}),
}
DESKTOP_ONLY = frozenset(DESKTOP_COMMANDS)
DESKTOP_SCHEMA = {"anyOf": [*COMMAND_SCHEMA["anyOf"], *(record({"action": choices(action), **required}, optional)
                                                          for action, (required, optional) in DESKTOP_COMMANDS.items())]}
# Keys whose numbers are lengths. Each needs an explicit unit on the same command.
LENGTH_KEYS = ("value", "width", "depth", "height", "position", "operations", "trim", "kerf",
               "shapes", "offset", "openings", "drop", "length", "eye", "look_to", "distance",
               "drawer_height", "size", "corner_size", "sizes", "slide_positions", "hinges")
# Changes that alter what is released for manufacture. Never accepted from an external client:
# a person makes them in FormaMill and confirms twice.
HIGH_RISK = frozenset({"SetManufacturingScope"})


def require_units(cmd):
    """Reject a length without an explicit unit before anything interprets it."""
    if any(key in cmd for key in LENGTH_KEYS) and cmd.get("unit") not in UNIT["enum"]:
        raise DesignError("State a unit (mm, cm or in) for every length.")


def check(schema, value, path="input"):
    """Validate the small JSON Schema vocabulary used on the wire."""
    if "anyOf" in schema:
        named = {c["properties"]["action"]["enum"][0]: c for c in schema["anyOf"] if "action" in c.get("properties", {})}
        if named:                    # commands: report what is wrong with this one, not that none of them match
            action = value.get("action") if isinstance(value, dict) else None
            if not isinstance(action, str) or action not in named:
                raise DesignError(f"{path}.action: use one of {', '.join(named)}.")
            try:
                return check(named[action], value, path)
            except DesignError as exc:
                raise DesignError(f"{action} at {exc}") from exc
        for candidate in schema["anyOf"]:
            try:
                check(candidate, value, path)
                return
            except DesignError:
                pass
        raise DesignError(f"{path}: no supported schema matches.")
    if "enum" in schema and not any(type(value) is type(item) and value == item for item in schema["enum"]):
        raise DesignError(f"{path}: use one of {schema['enum']}.")
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
            raise DesignError(f"{path}: expected an object.")
        fields = schema.get("properties", {})
        if missing := sorted(set(schema.get("required", [])) - value.keys()):
            raise DesignError(f"{path}: missing required fields: {', '.join(missing)}.")
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in fields:
                check(fields[key], item, f"{path}.{key}")
            elif additional is False:
                raise DesignError(f"{path}: unexpected field {key}.")
            elif isinstance(additional, dict):
                check(additional, item, f"{path}.{key}")
    if kind == "array":
        if not isinstance(value, list) or not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 100):
            raise DesignError(f"{path}: unexpected list length.")
        for i, item in enumerate(value):
            check(schema["items"], item, f"{path}[{i}]")
    if kind == "string" and (not isinstance(value, str) or
                             not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 4000)):
        raise DesignError(f"{path}: unexpected text length.")
    if kind == "boolean" and type(value) is not bool:
        raise DesignError(f"{path}: expected a boolean.")
    if kind in {"number", "integer"} and (
        type(value) not in ((int,) if kind == "integer" else (int, float))
        or not schema.get("minimum", -1e12) <= value <= schema.get("maximum", 1e12)
    ):
        raise DesignError(f"{path}: number outside allowed range or precision.")


def _require_targets(project, ids):
    if any(iid not in project["instances"] for iid in ids):
        raise DesignError("An object is missing. Select a current cabinet or board.")
    if len(ids) != len(set(ids)):
        raise DesignError("Select each object once.")


def _shape(project, iid, scope=None):
    instances = project["instances"]
    key = instances[iid]["definition"]
    if sum(item["definition"] == key for item in instances.values()) > 1:
        if scope is None:
            raise DesignError("This cabinet is linked. Choose this instance only or all linked instances.")
        if scope == "instance":
            detach(project, iid)
    return project["definitions"][instances[iid]["definition"]]


def _point(values, unit):
    return [integer(um(n, unit), "Position", -100_000_000) for n in values]


def _millimetres(n):
    return Decimal(n) / 1000


def _instance_shape(p, iid):
    return p["definitions"][p["instances"][iid]["definition"]]


def _delete(p, iid):
    del p["instances"][iid]
    if finishes := p.get("look", {}).get("finishes"):
        for key in [k for k in finishes if k == iid or k.startswith(iid + "/")]:
            del finishes[key]
        _drop_empty(p["look"], "finishes")
        _drop_empty(p, "look")
    if p["manufacturing_scope"] is not None:
        p["manufacturing_scope"] = [other for other in p["manufacturing_scope"] if other != iid]
    keep = []
    for link in p.get("run_links", []):
        if iid in link.get("members", []) or iid in link.get("companion", []):
            continue
        for key in ("span_panels", "follow_end"):
            if key in link:
                link[key] = [other for other in link[key] if other != iid]
        keep.append(link)
    if "run_links" in p:
        p["run_links"] = keep


def _um_shape(row, unit):
    out = {}
    for key, value in row.items():
        if key in ("shape", "rotate", "finish", "cut"):
            out[key] = value
        elif key in ("profile", "path"):
            out[key] = [[um(n, unit) for n in point] for point in value]
        else:
            out[key] = [um(n, unit) for n in value] if isinstance(value, list) else um(value, unit)
    return out


def _models_in_use(p):
    return ({item["model"] for item in p.get("decor", {}).values()}
            | {f["model"] for d in p["definitions"].values() for f in d.get("fittings", {}).values()})


def _beside(p, model, cmd, turn, scale):
    """A position next to a cabinet, so an agent can say where something goes instead of computing it."""
    if "side" not in cmd:
        raise DesignError("Say which side of the cabinet: left, right, front or top.")
    _require_targets(p, [cmd["beside"]])
    rows = [r for r in compile_project(p)["parts"] if r["module_id"] == cmd["beside"]]
    boxes = [_occupied_box(r) for r in rows]
    low = [min(b[k][0] for b in boxes) for k in range(3)]
    high = [max(b[k][1] for b in boxes) for k in range(3)]
    a, b = models.bounds(model)
    axes = models._turned(turn)
    ends = [[sum((a, b)[i >> j & 1][j] * axes[j][k] for j in range(3)) * scale / 100 for i in range(8)] for k in range(3)]
    least, most = [min(v) for v in ends], [max(v) for v in ends]
    gap, side = 20_000, cmd["side"]
    x, y = ((low[k] + high[k]) / 2 - (least[k] + most[k]) / 2 for k in (0, 1))
    z = 0
    if side == "left":
        x = low[0] - gap - most[0]
    elif side == "right":
        x = high[0] + gap - least[0]
    elif side == "front":
        y = low[1] - 400_000 - most[1]
    else:
        z = high[2] - least[2]
    return [round(x), round(y), round(z)]


def _drop_empty(p, *keys):
    """An unused visual field is removed, so undoing a look by hand also restores the original revision."""
    for key in keys:
        if key in p and not p[key]:
            del p[key]


def _materials_in_use(p):
    rows = [*p.get("look", {}).get("finishes", {}).values(), *p.get("decor", {}).values(),
            *(entry for d in p["definitions"].values() for entry in d.get("fittings", {}).values()),
            *(shape for m in p.get("models", {}).values() for shape in m.get("shapes", []))]
    return {row.get("finish") for row in rows}


def _apply_visual(p, cmd):
    action = cmd["action"]
    if action in ("DefineModel", "ImportModel"):
        key = cmd["id"]
        if key.startswith("std."):
            raise DesignError("The std. prefix belongs to built-in models. Choose another ID.")
        model = cmd["model"] if action == "ImportModel" else {
            "kind": cmd["kind"], "label": cmd["label"], "shapes": [_um_shape(s, cmd["unit"]) for s in cmd["shapes"]]}
        models.check_model(key, model)
        from .meshes import build
        build(model)                       # refuses a recipe that leaves no solid
        p.setdefault("models", {})[key] = deepcopy(model)
    elif action == "RemoveModel":
        if cmd["id"] not in p.get("models", {}):
            raise DesignError("Choose a model defined in this project.")
        if cmd["id"] in _models_in_use(p):
            raise DesignError("This model is still used. Remove its items and fittings first.")
        del p["models"][cmd["id"]]
        _drop_empty(p, "models")
    elif action in ("DefineMaterial", "ImportMaterial"):
        from .render.library import check_material
        key = cmd["id"]
        if key in models.FINISH_NAMES:
            raise DesignError("That name belongs to a listed finish. Choose another ID.")
        material = cmd["material"] if action == "ImportMaterial" else {
            "label": cmd["label"], "recipe": {k: v for k, v in cmd.items() if k not in ("action", "id", "label")}}
        p.setdefault("materials", {})[key] = check_material(key, material)
    elif action == "RemoveMaterial":
        if cmd["id"] not in p.get("materials", {}):
            raise DesignError("Choose a material made for this project.")
        if cmd["id"] in _materials_in_use(p):
            raise DesignError("This material is still used. Choose another finish there first.")
        del p["materials"][cmd["id"]]
        _drop_empty(p, "materials")
    elif action == "SetFitting":
        if _instance_shape(p, cmd["target"])["family"] in {"panel", "worktop"}:
            raise DesignError("A loose board has no handles, legs or trim.")
        d = _shape(p, cmd["target"], cmd.get("scope"))
        fittings = d.setdefault("fittings", {})
        if cmd["model"] == "none":
            fittings.pop(cmd["part"], None)
        else:
            if models.lookup(p, cmd["model"])["kind"] != cmd["part"]:
                raise DesignError(f"{cmd['model']} is not a {cmd['part']}.")
            if cmd["part"] == "handle" and not (d["doors"] or d["drawers"]):
                raise DesignError("Add doors or drawers before choosing a handle.")
            if cmd["part"] == "leg" and not d["toe"]:
                raise DesignError("Legs fill the toe space. Set a toe height with SetConstruction first.")
            fittings[cmd["part"]] = {"model": cmd["model"], **({"finish": cmd["finish"]} if "finish" in cmd else {})}
        if not fittings:
            del d["fittings"]
    elif action == "PlaceItem":
        items = p.setdefault("decor", {})
        old = items.get(cmd["id"])
        if old is None and "model" not in cmd:
            raise DesignError("Choose a model for a new item.")
        item = {**(old or {"turn": 0, "scale": 100, "origin": None}),
                **{k: cmd[k] for k in ("model", "turn", "scale", "finish") if k in cmd}}
        model = models.lookup(p, item["model"])
        if "beside" in cmd and "position" in cmd:
            raise DesignError("Give a position or a cabinet to stand beside, not both.")
        if "beside" in cmd:
            item["origin"] = _beside(p, model, cmd, item["turn"], item["scale"])
        elif "position" in cmd:
            item["origin"] = _point(cmd["position"], cmd["unit"])
        elif item["origin"] is None:
            raise DesignError("Say where the item goes: a position, or a cabinet to stand beside.")
        items[cmd["id"]] = item
    elif action == "RemoveItem":
        if cmd["id"] not in p.get("decor", {}):
            raise DesignError("Choose an existing decor item.")
        del p["decor"][cmd["id"]]
        _drop_empty(p, "decor")
    elif action == "SetLook":
        values = {k: cmd[k] for k in ("room", "light", "cabinet_light") if k in cmd}
        if not values:
            raise DesignError("Choose a room, a light or a cabinet light level.")
        p.setdefault("look", {}).update(values)
    elif action == "SetFinish":
        look = p.setdefault("look", {})
        finishes = look.setdefault("finishes", {})
        if cmd["finish"] == "default":
            finishes.pop(cmd["surface"], None)
        else:
            from .render import finish_targets
            if not models.is_finish(cmd["finish"], p.get("materials", {})):
                raise DesignError("Choose a listed finish or a material of this project.")
            if cmd["surface"] not in finish_targets(compile_project(p)):
                raise DesignError("Choose fronts, body, counter, or a current material, cabinet or part ID.")
            finishes[cmd["surface"]] = {k: cmd[k] for k in ("finish", "color", "roughness", "grain_scale") if k in cmd}
        _drop_empty(look, "finishes")
        _drop_empty(p, "look")


def _drop_place(values, camera):
    tour = values.get("tour", {})
    left = [r for r in tour.get("places", []) if r["camera"] != camera]
    if len(left) == len(tour.get("places", [])):
        raise DesignError("Choose an existing place.")
    tour["places"] = left
    _drop_empty(tour, "places")
    _drop_empty(values, "tour")


def _apply_tour(values, cmd):
    """The words and order of a customer's tour. Its places are saved cameras."""
    cameras, tour = values.get("cameras", {}), values.get("tour", {})
    places = tour.get("places", [])
    if cmd["action"] == "SetPlace":
        if cmd["camera"] not in cameras:
            raise DesignError("Save this camera first, with SetCamera.")
        row = next((r for r in places if r["camera"] == cmd["camera"]), {"camera": cmd["camera"]})
        at = places.index(row) if row in places else len(places)
        rest = [r for r in places if r is not row]
        row = {**row, **{k: cmd[k].strip() for k in ("name", "caption") if k in cmd}}
        rest.insert(cmd.get("stop", at + 1) - 1, {k: v for k, v in row.items() if v})
        tour["places"] = rest
    elif cmd.get("remove"):
        tour = {}
    else:
        if "order" in cmd:
            own = {r["camera"]: r for r in places}
            if len(set(cmd["order"])) != len(cmd["order"]) or set(cmd["order"]) - set(cameras):
                raise DesignError("Name each saved camera once.")
            tour["places"] = [own.get(k, {"camera": k}) for k in cmd["order"]]
        tour.update({k: cmd[k] for k in ("title", "finishes") if k in cmd})
        for key in ("title", "finishes", "places"):
            _drop_empty(tour, key)
    values["tour"] = tour
    _drop_empty(values, "tour")


def _apply_staging(p, cmd):
    action, unit = cmd["action"], cmd.get("unit")
    values = p.setdefault("staging", {})

    def lengths(*keys):
        return {k: um(cmd[k], unit) for k in keys if k in cmd}

    if action == "SetRoom":
        if cmd.get("remove"):
            values.pop("room", None)
        else:
            room = values.setdefault("room", {"width": 5_000_000, "depth": 4_200_000, "height": 2_700_000})
            room.update(lengths("width", "depth", "height", "offset"), **{k: cmd[k] for k in ("floor", "walls", "sun") if k in cmd})
            if "openings" in cmd:
                room["openings"] = [{**row, "at": um(row["at"], unit), "size": [um(v, unit) for v in row["size"]],
                                     **({"sill": um(row["sill"], unit)} if "sill" in row else {})} for row in cmd["openings"]]
    elif action == "SetLight":
        row = {k: cmd[k] for k in ("kind", "over", "count", "kelvin", "strength") if k in cmd} | lengths("drop", "length")
        if "position" in cmd:
            row["at"] = _point(cmd["position"], unit)
        values.setdefault("lights", {})[cmd["id"]] = row
    elif action == "SetCamera":
        row = {k: cmd[k] for k in ("look_at", "angle", "lens_mm") if k in cmd} | lengths("height", "distance")
        for key, name in (("eye", "eye"), ("look_to", "target")):
            if key in cmd:
                row[name] = _point(cmd[key], unit)
        values.setdefault("cameras", {})[cmd["id"]] = row
    elif action in ("SetPlace", "SetTour"):
        _apply_tour(values, cmd)
    elif cmd["kind"] == "place":
        _drop_place(values, cmd["id"])
    else:
        rows = values.get(cmd["kind"] + "s", {})
        if cmd["id"] not in rows:
            raise DesignError(f"Choose an existing {cmd['kind']}.")
        del rows[cmd["id"]]
        if cmd["kind"] == "camera" and any(r["camera"] == cmd["id"] for r in values.get("tour", {}).get("places", [])):
            _drop_place(values, cmd["id"])
    known = {*p["instances"], *p.get("decor", {})}
    for key in ("over", "look_at"):
        if key in cmd and cmd[key].split("/")[0] not in known:
            raise DesignError(f"{cmd[key]} is not a cabinet, board or item in this design.")
    _drop_empty(values, "lights", "cameras")
    _drop_empty(p, "staging")


def _clean(d, *keys):
    """Drop an unused optional field, so taking a feature out again restores the original revision."""
    for key in keys:
        if key in d and not d[key]:
            del d[key]


def _set_corner(d, kind, size):
    if kind == "none":
        d.pop("corner", None)
        return
    if size is None:
        size = min(560_000, min(d["width"], d["depth"]) * 5 // 8) if kind == "L" else d["width"] // 2
    if kind == "L":
        d["corner"] = {"type": "L", "arm": size}
        d["doors"] = 2 if d["doors"] else 0
    else:
        d["corner"] = {"type": "blind", "blind": size}
        d["doors"] = min(d["doors"], 1)


def _set_front(d, cmd):
    front, count = cmd["front"], cmd["count"]
    if (front == "open") != (count == 0):
        raise DesignError("Choose a compatible front and count.")
    extra = {"drawers", "drawer_height", "drawers_at"} & cmd.keys()
    if front != "mixed" and extra:
        raise DesignError(f"{', '.join(sorted(extra))}: use these with front mixed.")
    old = d.get("drawer_zone")
    d.update(doors=count if front in ("doors", "mixed") else 0,
             drawers=count if front == "drawers" else cmd.get("drawers", (d["drawers"] if old else 0) or 1) if front == "mixed" else 0)
    if front != "doors":
        d["internal_drawers"] = 0
    d.pop("drawer_zone", None)
    if front == "drawers":
        d["shelves"] = {}
        for key in ("dividers", "rails", "shelf_bays"):
            d.pop(key, None)
    if front == "mixed":
        body = d["height"] - d["toe"]
        high = um(cmd["drawer_height"], cmd["unit"]) if "drawer_height" in cmd else (
            old["height"] if old else min(180_000 * d["drawers"], body // 2))
        d["drawer_zone"] = {"height": high, "at": cmd.get("drawers_at", old["at"] if old else "top")}
        _drop_outside(d)


def _drop_outside(d):
    """Shelves and rails that the drawer bank now takes the place of are removed; the change lists them."""
    t, (low, high) = d["thickness"], zones(d)[0]
    d["shelves"] = {k: z for k, z in d["shelves"].items() if low + t <= z <= high - 2 * t}
    if "rails" in d:
        d["rails"] = {k: r for k, r in d["rails"].items() if low + t <= r["z"] <= high - t - RAIL[1]}
    if "shelf_bays" in d:
        d["shelf_bays"] = {k: n for k, n in d["shelf_bays"].items() if k in d["shelves"]}
    _clean(d, "rails", "shelf_bays")


def _interior(d, cmd, facts):
    """Dividers and hanging rails."""
    action = cmd["action"]
    kind = "divider" if "divider" in cmd else "rail"
    rows, key = d.setdefault(kind + "s", {}), cmd[kind]
    if action.startswith("Remove"):
        if key not in rows:
            raise DesignError(f"Select an existing {kind}.")
        del rows[key]
        count = len(d.get("dividers", {})) + 1
        if kind == "divider":                        # what stood in a bay that is gone goes back to the full width
            if "shelf_bays" in d:
                d["shelf_bays"] = {k: n for k, n in d["shelf_bays"].items() if n <= count}
            for rail in d.get("rails", {}).values():
                if rail.get("bay", 0) > count:
                    del rail["bay"]
    else:
        value = integer(um(cmd["value"], cmd["unit"]), kind, 1)
        old = rows.get(key)
        if kind == "divider":
            rows[key] = value
        else:
            bay = cmd.get("bay", (old or {}).get("bay", 0))
            rows[key] = {"z": value, **({"bay": bay} if bay else {})}
        facts.append({"object": cmd["target"], "field": f"{kind} {key}", "input": cmd["value"], "input_unit": cmd["unit"],
                      "source": "requested", "rule": "explicit", "result_um": value})
    _clean(d, "dividers", "rails", "shelf_bays")


def _apply(p, cmd, facts):
    action = cmd["action"]
    if action in VISUAL_COMMANDS or action in ("ImportModel", "ImportMaterial"):
        try:
            (_apply_staging if action in STAGING else _apply_visual)(p, cmd)
        except models.ModelError as exc:
            raise DesignError(str(exc)) from exc
        return
    iid = cmd.get("target")
    ids = cmd.get("targets", [])
    _require_targets(p, [iid] if iid is not None else ids)
    unit = cmd.get("unit")
    if action == "Insert":
        sizes = [_millimetres(um(cmd[k], unit)) for k in ("width", "depth", "height")]
        add(p, cmd["id"], definition(cmd["family"], *sizes, doors=cmd.get("doors", 0),
                                     drawers=cmd.get("drawers", 0)),
            [_millimetres(n) for n in _point(cmd.get("position", [0, 0, 0]), unit)])
        if "corner" in cmd:
            size = um(cmd["corner_size"], unit) if "corner_size" in cmd else None
            _set_corner(p["definitions"][cmd["id"]], cmd["corner"], size)
        elif "corner_size" in cmd:
            raise DesignError("Choose the corner type for this corner_size.")
        for key, result in zip(("width", "depth", "height"), sizes):
            facts.append({"object": cmd["id"], "field": key, "input": cmd[key], "input_unit": unit,
                          "rule": "explicit", "result_um": um(result), "source": "requested"})
        return
    if action == "SetRequirements":
        values = {key: "" for key in BRIEF_FIELDS}
        values.update(p.get("requirements", {}).get("fields", {}))
        values.update(cmd["fields"])
        p["requirements"] = {"status": "draft", "fields": validate_brief(values)}
        return
    if action == "SetRule":
        rules = p.setdefault("limits", {})
        if cmd["rule"] == "none":
            rules.pop(cmd["id"], None)
        elif cmd["rule"] == "max_budget":
            if "amount" not in cmd:
                raise DesignError("Give the budget as an amount.")
            rules[cmd["id"]] = {"rule": "max_budget", "value": round(cmd["amount"] * 1000)}
        else:
            if "value" not in cmd:
                raise DesignError("Give the length and its unit.")
            rules[cmd["id"]] = {"rule": cmd["rule"], "value": um(cmd["value"], unit), **({"target": iid} if iid else {})}
        _drop_empty(p, "limits")
        return
    if action == "SetManufacturingScope":
        p["manufacturing_scope"] = ids
        return
    if action == "SetStockProfile":
        from .nesting import REFERENCE, plan
        profile = dict(p.get("stock_profile", REFERENCE))
        profile.update({key: integer(um(cmd[key], unit), key, 1) for key in ("width", "height", "trim", "kerf")})
        p["stock_profile"] = profile
        plan(compile_project(p), profile)        # rejects a profile the layout cannot use
        return
    if action in production.ACTIONS:
        production.apply(p, cmd)
        return
    if action == "SetQuoteRates":
        from .quotation import estimate
        p["quote_rates"] = deepcopy(cmd["rates"])
        estimate(compile_project(p), p["quote_rates"])   # rejects malformed rates
        return
    if action == "Align":
        index = "xyz".index(cmd["axis"])
        anchor = p["instances"][ids[0]]["origin"][index]
        for other in ids[1:]:
            p["instances"][other]["origin"][index] = anchor
        return
    if action == "ResizeRun":
        _require_targets(p, cmd["locked"])
        keep = cmd.get("keep_total", False)
        if (keep and ("value" in cmd or "unit" in cmd)) or (not keep and ("value" not in cmd or "unit" not in cmd)):
            raise DesignError("Choose keep total or provide an explicit new width and unit.")
        total = sum(_instance_shape(p, k)["width"] for k in ids) if keep else um(cmd["value"], unit)
        resize_run(p, ids, _millimetres(total), locked=cmd["locked"], allocation=cmd["allocation"])
        facts.append({"objects": ids, "field": "run_width", "result_um": total,
                      "rule": "sum_current_widths" if keep else "explicit",
                      "source": "current_project" if keep else "requested"})
        return
    item = p["instances"][iid]
    if action == "Move":
        xyz = _point(cmd["position"], unit)
        item["origin"] = [integer(a+b, "Position", -100_000_000) for a, b in zip(item["origin"], xyz)] if cmd.get("relative") else xyz
        return
    if action == "Rotate":
        item["turn"] = cmd["quarter_turns"]
        return
    if action == "Mirror":
        item["mirror"] = cmd["mirrored"]
        return
    if action == "Copy":
        mode = cmd["mode"]
        duplicate(p, iid, [_millimetres(n) for n in _point(cmd["position"], unit)],
                  independent=mode != "linked", mirrored=mode == "mirrored", new_id=cmd["new_id"])
        return
    if action == "Detach":
        _shape(p, iid, "instance")
        return
    if action == "Delete":
        _delete(p, iid)
        return
    d = _shape(p, iid, cmd.get("scope"))
    if action in {"SetDimension", "AdjustDimension", "MatchDimension", "SetConstruction", "SetShelfHeight", "AddShelf"}:
        field = cmd.get("field", cmd.get("shelf"))
        values = d["shelves"] if "shelf" in cmd else d
        base = values.get(field)
        if action == "SetShelfHeight" and base is None or action == "AddShelf" and base is not None:
            raise DesignError("Check whether the shelf already exists.")
        if action == "MatchDimension":
            reference = cmd["reference"]
            _require_targets(p, [reference])
            value = _instance_shape(p, reference)[field]
            evidence = {"reference": reference, "rule": "copy_current_field", "source": "current_project"}
        else:
            input_um = um(cmd["value"], unit)
            relative = action == "AdjustDimension"
            value = base + input_um if relative else input_um
            evidence = {"input": cmd["value"], "input_unit": unit, "source": "requested",
                        "rule": "add_to_current_field" if relative else "explicit"}
        values[field] = integer(value, field, 0 if action == "SetConstruction" else 1)
        if "bay" in cmd:
            places = d.setdefault("shelf_bays", {})
            places.pop(field, None)
            if cmd["bay"]:
                places[field] = cmd["bay"]
            _clean(d, "shelf_bays")
        facts.append({"object": iid, "field": field, "base_um": base, "result_um": value, **evidence})
    elif action == "RemoveShelf":
        if cmd["shelf"] not in d["shelves"]:
            raise DesignError("Select an existing shelf.")
        del d["shelves"][cmd["shelf"]]
        d.get("shelf_bays", {}).pop(cmd["shelf"], None)
        _clean(d, "shelf_bays")
    elif action in ("SetDivider", "RemoveDivider", "SetRail", "RemoveRail"):
        _interior(d, cmd, facts)
    elif action == "SetCorner":
        _set_corner(d, cmd["type"], um(cmd["size"], unit) if "size" in cmd else None)
    elif action == "SetHardware":
        chosen = d.setdefault("hardware_models", {})
        if cmd["model"] == "none":
            chosen.pop(cmd["kind"], None)
        else:
            if starter.HARDWARE[cmd["model"]]["kind"] != starter.KINDS[cmd["kind"]]:
                raise DesignError(f"{cmd['model']} is not for {cmd['kind']}.")
            chosen[cmd["kind"]] = starter.proposal(cmd["model"])
        _clean(d, "hardware_models")
    elif action == "SetFront":
        _set_front(d, cmd)
    elif action == "SetMaterial":
        d["material" if cmd["surface"] == "body" else "front_material"] = cmd["material"]
    elif action == "SetGrain":
        d["grain"] = cmd["grain"]
    elif action == "SetGlass":
        if cmd["glazed"] and not d["doors"]:
            raise DesignError("Add a door before specifying a glass front.")
        if cmd["glazed"] or "glass" in d:
            d["glass"] = cmd["glazed"]
    elif action == "SetInternalDrawers":
        d["internal_drawers"] = cmd["count"]
    elif action in {"SetEdging", "SetMachining"}:
        board_id = f"{iid}/{cmd['board']}"
        board = next((row for row in compile_project(p)["parts"] if row["part_id"] == board_id), None)
        if board is None:
            raise DesignError("Choose an existing board role on the target.")
        role = board["role"]
        if action == "SetEdging":
            n = integer(um(cmd["value"], unit), "Edge thickness", 0, 10000)
            edges = d["edge"].setdefault(role, deepcopy(d["edge"].get("*", {})))
            if n:
                edges[cmd["edge"]] = {"sku": f"REF_EDGE_{n}", "thickness": n, "net_deduction": n}
            else:
                edges.pop(cmd["edge"], None)
        else:
            d["operations"][role] = [
                {**op, "at": [um(n, unit) for n in op["at"]], "size": [um(n, unit) for n in op["size"]],
                 "depth": um(op["depth"], unit), "source": "Requested reference operation"}
                for op in cmd["operations"]
            ]


    for key in ("material", "front_material"):
        board = starter.MATERIALS.get(d[key])
        if board and board["thickness"] != d["thickness"]:
            raise DesignError(f"{board['name']} is {_millimetres(board['thickness']):g} mm thick. Set the board thickness to match, "
                              "or choose another material.")


def issue_diff(before, after):
    def count_issues(compiled):
        counts = Counter()
        for row in compiled["issues"]:
            subject, other = row["subject"], row.get("other", "")
            if row["code"] == "DRAFT_INTERFERENCE":
                subject, other = sorted((subject, other))
            level = row.get("severity", "warning" if row["code"] in WARNING_CODES else "error")
            counts[(row["code"], subject, other, level, tuple(row.get("overlap_um", [])))] += 1
        return counts

    def rows(counts):
        return [dict(code=code, subject=subject, severity=level, count=count,
                     **({"other": other} if other else {}),
                     **({"overlap_um": list(overlap)} if overlap else {}))
                for (code, subject, other, level, overlap), count in sorted(counts.items())]

    a, b = count_issues(before), count_issues(after)
    removed, added = a - b, b - a
    prior_keys = {k[:3] for k in a}
    rank = {"info": 0, "warning": 1, "error": 2}
    def worsened(k):
        old = [x for x in removed if x[:3] == k[:3]]
        if not old or sum(n for x, n in added.items() if x[:3] == k[:3]) > sum(removed[x] for x in old):
            return True
        return any(rank.get(k[3], 2) > rank.get(x[3], 2)
                   or k[3] == x[3] and any(a > b for a, b in zip(k[4], x[4])) for x in old)

    return {"added": rows({k: n for k, n in added.items() if k[:3] not in prior_keys}),
            "worsened": rows({k: n for k, n in added.items() if k[:3] in prior_keys and worsened(k)}),
            "existing": rows(a & b), "resolved": rows(removed),
            "changed": rows({k: n for k, n in added.items() if k[:3] in prior_keys and not worsened(k)})}


def _brief(value):
    """Imported geometry is described by its size in a diff, never sent as data."""
    if isinstance(value, dict) and "mesh" in value:
        return {**value, "mesh": {"size": value["mesh"]["size"], "triangles": sum(n for _, n in value["mesh"]["groups"])}}
    if isinstance(value, dict) and any(isinstance(v, dict) and "mesh" in v for v in value.values()):
        return {k: _brief(v) for k, v in value.items()}
    return value


def describe_change(prior, next_project, before, after):
    fields = []

    def diff(path, a, b):
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys()):
                diff([*path, key], a.get(key), b.get(key))
        else:
            fields.append({"field": path, "before": _brief(a), "after": _brief(b)})

    diff([], prior, next_project)
    a = {row["part_id"]: row for row in before["parts"]}
    b = {row["part_id"]: row for row in after["parts"]}
    instances = [iid for iid in sorted(prior["instances"].keys() | next_project["instances"].keys())
                 if prior["instances"].get(iid) != next_project["instances"].get(iid) or
                 (iid in prior["instances"] and _instance_shape(prior, iid) != _instance_shape(next_project, iid))]
    return {"unit": "um", "fields": fields, "instances": instances,
            "parts": {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()),
                      "changed": sorted(pid for pid in a.keys() & b.keys() if a[pid] != b[pid])},
            "issues": issue_diff(before, after)}


def build_candidate(project, commands, *, desktop=False):
    """``desktop=True`` also accepts the desktop-only shop-setting commands (the FormaMill window's own edits)."""
    check(array(DESKTOP_SCHEMA if desktop else COMMAND_SCHEMA, 1, MAX_COMMANDS), commands, "commands")
    before = compile_project(project)
    draft = deepcopy(project)
    facts = []
    for i, cmd in enumerate(commands):
        try:
            require_units(cmd)
            _apply(draft, cmd, facts)
        except DesignError as exc:
            if len(commands) == 1:
                raise
            raise DesignError(f"commands[{i}] {cmd['action']}: {exc}") from exc
    after = compile_project(draft)
    change = describe_change(project, draft, before, after)
    return draft, after, {**change, "measurements": facts}
