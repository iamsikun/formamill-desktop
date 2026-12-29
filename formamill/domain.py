"""Editable furniture semantics. Dimensions and coordinates are integer micrometres."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from itertools import combinations
import re
from uuid import uuid4

from . import geometry, joinery, models, staging
from .rules import effective_rules, hinge_count

AXIS_X = (1, 0, 0)
AXIS_Y = (0, 1, 0)
AXIS_Z = (0, 0, 1)
NEG_X = (-1, 0, 0)
NEG_Y = (0, -1, 0)
NEG_Z = (0, 0, -1)
FAMILIES = {"base", "wall", "wardrobe", "open", "vanity", "drawers", "corner", "panel", "worktop"}
EDGE_KEYS = ("x_min", "x_max", "y_min", "y_max")
# Board faces: the two large faces plus the four edges. An edge face is named by the edge it lies on.
BOARD_FACES = ("front", "back")
EDGE_FACES = EDGE_KEYS
POINT_OPS = {"blind_hole", "through_hole", "round_opening"}
RECT_OPS = {"straight_groove", "rectangular_opening"}
PATH_OPS = {"pocket", "mill_path"}
OPERATION_TYPES = POINT_OPS | RECT_OPS | PATH_OPS | {"kerf_slots"}
MILL_SIDES = {"on", "left", "right"}
EDGE_CLASSES = {"thick", "thin"}
COMPILER_VERSION = "reference-compiler-2"
GRAINS = {"none", "x", "y", "vertical", "horizontal"}
CLASSIFICATIONS = {"make", "purchased", "reference", "unresolved"}
RAIL = (15_000, 30_000)                  # depth and height of an oval wardrobe tube
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class DesignError(ValueError):
    pass


def um(value, unit="mm"):
    """Convert a human-entered decimal exactly, rejecting sub-micrometre values."""
    if isinstance(value, bool):
        raise DesignError("A length must be numeric.")
    try:
        scaled = Decimal(str(value)) * {"mm": 1000, "cm": 10000, "in": 25400}[unit]
        if not scaled.is_finite() or scaled != scaled.to_integral_value():
            raise DesignError("Use finite lengths with micrometre precision.")
        return int(scaled)
    except (InvalidOperation, KeyError) as exc:
        raise DesignError("Use an explicit mm, cm, or inch length.") from exc


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(data):
    return sha256(encode(data).encode("utf-8")).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise DesignError(f"Invalid identifier: {value!r}")
    return value


def integer(value, label, lower=0, upper=100_000_000):
    if type(value) is not int or not lower <= value <= upper:
        raise DesignError(f"{label}: expected an integer from {lower} to {upper}.")
    return value


def project(project_id, label=None):
    return {
        "schema_version": 1, "id": identifier(project_id), "label": label or project_id,
        "unit": "um", "language": "en", "room": "Room 1", "classification": "reference",
        "rules_version": "REF_JOINERY_1", "manufacturing_scope": None,
        "definitions": {}, "instances": {}, "source_refs": [],
    }


def definition(family, width, depth, height, *, thickness=18, shelves=(), **options):
    data = {
        "family": family, "width": um(width), "depth": um(depth), "height": um(height),
        "thickness": um(thickness), "shelves": {f"s{i + 1}": um(z) for i, z in enumerate(shelves)},
        "material": "REF_WHITE_18", "front_material": "REF_WHITE_18",
        "grain": "none", "back": 0, "toe": 0, "doors": 0, "drawers": 0, "internal_drawers": 0,
        "gap": um(2), "shelf_front_clearance": um(40), "shelf_side_clearance": um(2),
        "edge": {}, "allowance": 0, "operations": {}, "classification": "make",
        "source": {"method": "reference rule", "status": "proposed"},
    }
    data.update(options)
    return data


def placement(definition_id, origin=(0, 0, 0), *, turn=0, mirror=False, group=None):
    return {
        "definition": identifier(definition_id), "origin": [um(v) for v in origin], "turn": turn,
        "mirror": mirror, "group": group or definition_id,
    }


def add(p, instance_id, shape, origin=(0, 0, 0), **options):
    if instance_id in p["instances"] or instance_id in p["definitions"]:
        raise DesignError(f"Duplicate object ID: {instance_id}.")
    p["instances"][instance_id] = placement(instance_id, origin, **options)
    p["definitions"][instance_id] = shape


def bays(d):
    """Clear openings between the uprights, left to right, as (start, end) from the cabinet's left face."""
    t = d["thickness"]
    edges = [t, *(v for x in sorted(d.get("dividers", {}).values()) for v in (x, x + t)), d["width"] - t]
    return list(zip(edges[::2], edges[1::2]))


def zones(d):
    """(door zone, drawer zone, split) as heights from the floor. Without ``drawer_zone`` both are the whole body."""
    low, high = d["toe"], d["height"]
    zone = d.get("drawer_zone")
    if not zone:
        return (low, high), (low, high), None
    split = low + zone["height"] if zone["at"] == "bottom" else high - zone["height"]
    return ((split, high), (low, split), split) if zone["at"] == "bottom" else ((low, split), (split, high), split)


def _need_keys(value, keys, label):
    if not isinstance(value, dict) or set(value) - set(keys):
        raise DesignError(f"{label}: use {', '.join(keys)}.")


def _validate_interior(d):
    """Dividers, hanging rails, a drawer bank beside doors, and corner units. All are optional fields, so a design
    that uses none of them keeps its revision."""
    w, y, h, t = (d[k] for k in ("width", "depth", "height", "thickness"))
    corner, zone = d.get("corner"), d.get("drawer_zone")
    if corner is not None:
        _need_keys(corner, ("type", "arm", "blind"), "Corner")
        if corner.get("type") == "L" and set(corner) == {"type", "arm"}:
            integer(corner["arm"], "Corner leg depth", 2 * t + d["back"] + 1)
            if min(w, y) - corner["arm"] < 4 * t:
                raise DesignError("The corner legs are too short. Use a wider and deeper cabinet or a smaller leg depth.")
            if d["doors"] not in (0, 2) or any(d.get(k) for k in ("drawers", "internal_drawers", "glass", "dividers", "rails")):
                raise DesignError("An L-shaped corner takes no front or one folding pair of doors (count 2), and shelves.")
        elif corner.get("type") == "blind" and set(corner) == {"type", "blind"}:
            integer(corner["blind"], "Blind width", 2 * t + 1, w - 4 * t)
            if d["doors"] not in (0, 1) or d["drawers"] or d["internal_drawers"]:
                raise DesignError("A blind corner takes one door, hinged away from the corner, and no drawers.")
        else:
            raise DesignError("A corner is type L with arm, or type blind with blind.")
    if zone is not None:
        _need_keys(zone, ("height", "at"), "Drawer zone")
        if zone.get("at") not in ("top", "bottom") or not (d["doors"] and d["drawers"]):
            raise DesignError("A drawer zone at the top or bottom needs both doors and drawers.")
        integer(zone.get("height"), "Drawer zone height", 3 * t, h - d["toe"] - 3 * t)
    dividers = d.get("dividers", {})
    if not isinstance(dividers, dict) or len(dividers) > 12:
        raise DesignError("Use up to 12 dividers.")
    if dividers and (d["internal_drawers"] or d["drawers"] and not d["doors"]):
        raise DesignError("Drawers run the full width. Remove the dividers, or combine doors and drawers.")
    at = t
    for name, x in sorted(dividers.items(), key=lambda item: item[1]):
        identifier(name)
        integer(x, "Divider position", at + 1, w - 2 * t - 1)
        at = x + t
    rails = d.get("rails", {})
    if not isinstance(rails, dict) or len(rails) > 12:
        raise DesignError("Use up to 12 hanging rails.")
    if rails and d["drawers"] and not d["doors"]:
        raise DesignError("A drawer bank has no room for a hanging rail.")
    count = len(dividers) + 1
    low, high = zones(d)[0]
    for name, rail in rails.items():
        identifier(name)
        _need_keys(rail, ("z", "bay"), "Hanging rail")
        integer(rail.get("z"), "Hanging rail height", low + t, high - t - RAIL[1])
        integer(rail.get("bay", 0), "Bay", 0, count)
    places = d.get("shelf_bays", {})
    if not isinstance(places, dict) or set(places) - set(d["shelves"]):
        raise DesignError("shelf_bays names a bay for existing shelves.")
    for bay in places.values():
        integer(bay, "Bay", 1, count)


def _validate_shape(d):
    if d.get("contour") not in (None, "rectangle") or set(d) & {"polygon", "mesh", "brep", "outline"}:
        raise DesignError("This build supports rectangular board outlines. Preserve other contours as reference geometry.")
    if d["family"] not in FAMILIES or d["classification"] not in CLASSIFICATIONS:
        raise DesignError("Unsupported furniture family or classification.")
    outlines = d.get("board_outlines", {})
    if not isinstance(outlines, dict) or not all(isinstance(k, str) and isinstance(v, dict)
                                                 for k, v in outlines.items()):
        raise DesignError("board_outlines maps a board role to {path, cutouts}.")
    for key in ("width", "depth", "height", "thickness"):
        integer(d[key], key, 1)
    for key in ("back", "toe", "gap", "shelf_front_clearance", "shelf_side_clearance", "allowance"):
        integer(d[key], key)
    for key in ("doors", "drawers", "internal_drawers"):
        integer(d[key], key, 0, 24)
    for key in ("material", "front_material"):
        identifier(d[key])
    if d["grain"] not in GRAINS or not isinstance(d.get("grain_overrides", {}), dict) or any(
            value not in GRAINS for value in d.get("grain_overrides", {}).values()):
        raise DesignError("Grain must be none, x, y, vertical or horizontal.")
    if d["family"] in {"panel", "worktop"}:
        if any(d.get(k) for k in ("shelves", "back", "toe", "doors", "drawers", "internal_drawers",
                                    "dividers", "rails", "shelf_bays", "drawer_zone", "corner")):
            raise DesignError("An independent board cannot contain cabinet fittings.")
        return
    w, y, h, t = (d[k] for k in ("width", "depth", "height", "thickness"))
    if min(w, y, h) <= 2 * t or d["back"] >= y or d["toe"] + 2 * t >= h:
        raise DesignError("Cabinet envelope cannot contain this construction.")
    _validate_interior(d)
    if d["doors"] and d["drawers"] and not d.get("drawer_zone"):
        raise DesignError("Overlaid doors and drawer fronts overlap; use internal drawers or separate bays.")
    if d["drawers"] and not d["doors"] and d["shelves"]:
        raise DesignError("An external drawer bank cannot share its height with fixed shelves.")
    if d["internal_drawers"] and d["drawers"]:
        raise DesignError("Choose a drawer bank or drawers behind the doors, not both.")
    if d["internal_drawers"] and not d["doors"]:
        raise DesignError("Internal drawer stacks require a door configuration.")
    if d["shelves"] and (min(b - a for a, b in bays(d)) - 2 * d["shelf_side_clearance"] <= 0
                         or y - d["back"] - d["shelf_front_clearance"] <= 0):
        raise DesignError("Shelf clearance exceeds interior.")
    (low, high), _, split = zones(d)
    low += t if split is None or low == d["toe"] else t - t // 2     # half of the fixed board at the split
    high -= t if split is None or high == h else t // 2
    if d["internal_drawers"]:
        low += (high - low) // 3
    free = dict.fromkeys(range(1, len(bays(d)) + 1), low)
    for name, z in sorted(d["shelves"].items(), key=lambda item: item[1]):
        identifier(name)
        bay = d.get("shelf_bays", {}).get(name)
        across = [bay] if bay else list(free)
        integer(z, "Shelf height", max(free[n] for n in across), high - t)
        free.update(dict.fromkeys(across, z + t))


def _transform(instance, width):
    quarter = integer(instance["turn"], "Quarter turns", 0, 3)
    mirrored = instance["mirror"]
    if type(mirrored) is not bool:
        raise DesignError("Mirror must be boolean.")
    x0, y0, z0 = [integer(x, "Origin coordinate", -100_000_000) for x in instance["origin"]]

    def vector(p):
        x, y, z = p
        x = -x if mirrored else x
        ax, ay = ((x, y), (-y, x), (-x, -y), (y, -x))[quarter]
        return ax, ay, z

    def point(p):
        bx, by, bz = vector((p[0] - (width if mirrored else 0), p[1], p[2]))
        return x0 + bx, y0 + by, z0 + bz

    return point, vector


def _size(d, role, x, y):
    treatments = d["edge"].get(role, d["edge"].get("*", {}))
    if set(treatments) - set(EDGE_KEYS):
        raise DesignError(f"{role}: unknown edge.")
    edges = {}
    for key in EDGE_KEYS:
        rule = treatments.get(key)
        edges[key] = None
        if rule is not None:
            if set(rule) - {"class"} != {"sku", "thickness", "net_deduction"}:
                raise DesignError(f"{role}: incomplete edge rule on {key}.")
            if "class" in rule and rule["class"] not in EDGE_CLASSES:
                raise DesignError(f"{role}: edge class on {key} must be thick or thin.")
            identifier(rule["sku"])
            integer(rule["thickness"], "Edge thickness", 1)
            integer(rule["net_deduction"], "Net edge deduction", -10_000)
            edges[key] = deepcopy(rule)
    deductions = {key: rule["net_deduction"] if rule else 0 for key, rule in edges.items()}
    core = [x - deductions["x_min"] - deductions["x_max"],
            y - deductions["y_min"] - deductions["y_max"]]
    if min(core) <= 0:
        raise DesignError(f"{role}: edge deductions exhaust core dimensions.")
    blank = [v + 2 * d["allowance"] for v in core]
    return edges, deductions, core, blank


def _ints(*values):
    return all(type(v) is int for v in values)


def _edge_hole_errors(op, x, y, t):
    """A blind hole bored into an edge. ``at`` is [position along the edge, height above the back face];
    ``depth`` runs inward, perpendicular to the edge."""
    at, size, depth = op.get("at"), op.get("size"), op.get("depth")
    if (not isinstance(at, list) or len(at) != 2 or not isinstance(size, list) or len(size) != 1
            or not _ints(*at, *size, depth) or min(size[0], depth) <= 0):
        return ["INVALID_OPERATION_NUMBERS"], True
    length, across = (x, y) if op["face"] in ("y_min", "y_max") else (y, x)
    (u, v), diameter = at, size[0]
    errors = []
    if depth >= across:
        errors.append("BLIND_DEPTH_REACHES_OTHER_FACE")
    if not (diameter <= 2 * u <= 2 * length - diameter and diameter <= 2 * v <= 2 * t - diameter):
        errors.append("OPERATION_OUT_OF_BOUNDS")
    return errors, False


def _mill_margin(op):
    if op["type"] == "pocket":
        return 0
    tool = op["tool_diameter"]
    return (tool + 1) // 2 if op.get("side", "on") == "on" else tool


def _path_errors(op, x, y, t):
    """``pocket``: a closed region milled to ``depth``. ``mill_path``: a tool centre line (``side`` on, left or
    right of travel) with ``tool_diameter``, open or ``closed``, up to the full board thickness."""
    kind, path, depth = op["type"], op.get("path"), op.get("depth")
    closed = True if kind == "pocket" else op.get("closed")
    if type(closed) is not bool or type(depth) is not int or depth <= 0:
        return ["INVALID_OPERATION_NUMBERS"], True
    if kind == "mill_path" and (type(op.get("tool_diameter")) is not int or op["tool_diameter"] <= 0
                                or op.get("side", "on") not in MILL_SIDES):
        return ["INVALID_OPERATION_NUMBERS"], True
    try:
        box = geometry.bbox(path, closed)
        if kind == "pocket":
            geometry.closed_polygon(path)
    except geometry.GeometryError:
        return ["INVALID_OPERATION_NUMBERS"], True
    errors = []
    if kind == "pocket" and depth >= t:
        errors.append("BLIND_DEPTH_REACHES_OTHER_FACE")
    if kind == "mill_path" and depth > t:
        errors.append("INVALID_THROUGH_DEPTH")
    margin = _mill_margin(op)
    if box[0] - margin < 0 or box[1] - margin < 0 or box[2] + margin > x or box[3] + margin > y:
        errors.append("OPERATION_OUT_OF_BOUNDS")
    return errors, False


def _kerf_span(op):
    return op["start"], op["start"] + (op["count"] - 1) * op["pitch"] + op["width"]


def _kerf_errors(op, x, y, t):
    """Parallel bending kerfs across the whole board. ``axis`` names the local axis the slots run along;
    ``start`` is the low edge of the first slot measured on the other axis."""
    values = [op.get(k) for k in ("start", "pitch", "count", "width", "depth")]
    if (op.get("axis") not in {"x", "y"} or not _ints(*values) or op["count"] < 1 or op["width"] <= 0
            or op["depth"] <= 0 or op["start"] < 0 or (op["count"] > 1 and op["pitch"] <= op["width"])):
        return ["INVALID_OPERATION_NUMBERS"], True
    errors = []
    if op["depth"] >= t:
        errors.append("BLIND_DEPTH_REACHES_OTHER_FACE")
    if _kerf_span(op)[1] > (y if op["axis"] == "x" else x):
        errors.append("OPERATION_OUT_OF_BOUNDS")
    return errors, False


def _outline_errors(op, x, y, t, outline):
    """On a shaped board every face operation must lie on material, outside cut-outs."""
    region, holes = outline
    if op["type"] == "pocket":
        pocket = geometry.tessellate(op["path"], True)
        if geometry.strictly_inside(pocket, region) and not any(geometry.overlap(pocket, h) for h in holes):
            return []
        return ["OPERATION_OUT_OF_BOUNDS"]
    if op["face"] in EDGE_FACES:
        (u, _), depth = op["at"], op["depth"]
        inward = {"x_min": lambda s: (s, u), "x_max": lambda s: (x - s, u),
                  "y_min": lambda s: (u, s), "y_max": lambda s: (u, y - s)}[op["face"]]
        probes = [inward(min(1000, depth)), inward(depth)]
    else:
        box = _operation_bounds(op, t, x, y)
        (x0, x1), (y0, y1) = box[0], box[1]
        probes = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2)]
    if all(geometry.contains(region, *p) and not any(geometry.contains(h, *p) for h in holes) for p in probes):
        return []
    return ["OPERATION_OUT_OF_BOUNDS"]


def _op_errors(op, x, y, t, outline=None):
    errors = []
    face = op.get("face")
    if face not in BOARD_FACES and face not in EDGE_FACES:
        errors.append("UNKNOWN_OR_UNSUPPORTED_FACE")
    kind = op.get("type")
    if kind not in OPERATION_TYPES or (face in EDGE_FACES and kind != "blind_hole"):
        return [*errors, "UNSUPPORTED_OPERATION"]
    if face in EDGE_FACES or kind in PATH_OPS or kind == "kerf_slots":
        checker = _edge_hole_errors if face in EDGE_FACES else _path_errors if kind in PATH_OPS else _kerf_errors
        found, fatal = checker(op, x, y, t)
        errors += found
        if fatal:
            return errors
        if outline is not None and not errors and kind != "kerf_slots":
            errors += _outline_errors(op, x, y, t, outline)
        if not op.get("source"):
            errors.append("MISSING_OPERATION_SOURCE")
        return errors
    origin, size, depth = op.get("at"), op.get("size"), op.get("depth")
    count = 1 if kind in {"blind_hole", "through_hole", "round_opening"} else 2
    if (not isinstance(origin, list) or len(origin) != 2 or not isinstance(size, list) or len(size) != count
            or any(type(v) is not int for v in [*origin, *size, depth]) or min(*size, depth) <= 0):
        return [*errors, "INVALID_OPERATION_NUMBERS"]
    if kind in {"through_hole", "rectangular_opening", "round_opening"}:
        if depth != t:
            errors.append("INVALID_THROUGH_DEPTH")
    elif depth >= t:
        errors.append("BLIND_DEPTH_REACHES_OTHER_FACE")
    a, b = origin
    if count == 1:
        diameter = size[0]
        in_bounds = diameter <= 2 * a <= 2 * x - diameter and diameter <= 2 * b <= 2 * y - diameter
    else:
        in_bounds = a >= 0 and b >= 0 and a + size[0] <= x and b + size[1] <= y
    if not in_bounds:
        errors.append("OPERATION_OUT_OF_BOUNDS")
    elif outline is not None and face in BOARD_FACES:
        errors += _outline_errors(op, x, y, t, outline)
    if not op.get("source"):
        errors.append("MISSING_OPERATION_SOURCE")
    return errors



def _occupied_box(row):
    bounds = []
    for start, *axes in zip(row["origin"], *row["axes"]):
        offsets = [size * axis for size, axis in zip(row["finished"], axes)]
        bounds.append((start + sum(min(0, x) for x in offsets), start + sum(max(0, x) for x in offsets)))
    return bounds


def _clashes(parts):
    """Report inter-module overlaps in the orthogonal draft geometry."""
    ordered = sorted(((_occupied_box(row), row) for row in parts
                      if row["classification"] in {"make", "purchased"}), key=lambda entry: entry[0][0][0])
    active = []
    for box, row in ordered:
        active = [(other, mate) for other, mate in active if other[0][1] - box[0][0] > 100]
        for other, mate in active:
            if row["module_id"] == mate["module_id"]:
                continue
            overlap = [min(a[1], b[1]) - max(a[0], b[0]) for a, b in zip(box, other)]
            if min(overlap) > 100:
                yield {"code": "DRAFT_INTERFERENCE", "subject": row["part_id"], "other": mate["part_id"],
                       "overlap_um": overlap}
        active.append((box, row))


def _operation_bounds(op, thickness, board_x=None, board_y=None):
    """Local (x, y, z) extent of a valid operation; z is measured up from the back face."""
    face = op["face"]
    if face in EDGE_FACES:
        (u, v), radius, d = op["at"], op["size"][0] / 2, op["depth"]
        along, height = (u - radius, u + radius), (v - radius, v + radius)
        return {"x_min": [(0, d), along, height], "x_max": [(board_x - d, board_x), along, height],
                "y_min": [along, (0, d), height], "y_max": [along, (board_y - d, board_y), height]}[face]
    if op["type"] in PATH_OPS:
        x0, y0, x1, y1 = geometry.bbox(op["path"], True if op["type"] == "pocket" else op["closed"])
        m = _mill_margin(op)
        xy = [(x0 - m, x1 + m), (y0 - m, y1 + m)]
    elif op["type"] == "kerf_slots":
        span = _kerf_span(op)
        xy = [(0, board_x), span] if op["axis"] == "x" else [span, (0, board_y)]
    else:
        x, y = op["at"]
        if len(op["size"]) == 1:
            radius = op["size"][0] / 2
            xy = [(x-radius, x+radius), (y-radius, y+radius)]
        else:
            w, h = op["size"]
            xy = [(x, x+w), (y, y+h)]
    d = op["depth"]
    return [*xy, (thickness-d, thickness) if op["face"] == "front" else (0, d)]


def _check_operation_conflicts(ops, thickness, board_x=None, board_y=None):
    valid = [op for op in ops if not op["validation_errors"]]
    for left, right in combinations(valid, 2):
        if left.get("feature_group") is not None and left.get("feature_group") == right.get("feature_group"):
            continue  # one designed feature, e.g. a cam pocket and the bolt bore that enters it
        spans = zip(_operation_bounds(left, thickness, board_x, board_y),
                    _operation_bounds(right, thickness, board_x, board_y))
        if all(min(a[1], b[1]) > max(a[0], b[0]) for a, b in spans):
            for op in (left, right):
                if "OPERATION_CONFLICT" not in op["validation_errors"]:
                    op["validation_errors"].append("OPERATION_CONFLICT")


def _module_axis(vector):
    """Name the module-frame axis ('X', 'Y' or 'Z') that an orthogonal board axis runs along."""
    return "XYZ"[next(i for i, v in enumerate(vector) if v)]


def _part_grain(setting, axes):
    """Map a cabinet grain setting onto the board's local x/y axis.

    'x'/'y' are legacy board-local axes. 'vertical' and 'horizontal' are physical directions in the cabinet frame:
    vertical boards take the vertical in-plane axis; horizontal boards run grain along the cabinet width."""
    if setting in {"none", "x", "y"}:
        return setting
    plane = [_module_axis(axes[0]), _module_axis(axes[1])]
    if setting == "vertical":
        target = "Z" if "Z" in plane else "X"
    else:
        target = "X" if "X" in plane else "Y"
    return "xy"[plane.index(target)]


def _mirror_local_x(spec, x):
    """Re-express a definition-frame operation in the right-handed frame of a mirrored board (x -> X - x)."""
    at, size = spec.get("at"), spec.get("size")
    if (isinstance(at, list) and len(at) == 2 and all(type(v) is int for v in at)
            and isinstance(size, list) and size and all(type(v) is int for v in size)):
        width = size[0] if len(size) == 2 else 0
        return {**spec, "at": [x - at[0] - width, at[1]], "definition_at": list(at)}
    return {**spec, "definition_at": at}


def _mirror_op(spec, x):
    """Mirror any operation into a board whose local x is reversed. Face holes and rectangles keep the legacy
    re-expression; edge holes swap the x edges or reverse their position along a y edge; paths are mirrored
    point by point; kerf slots across x move their start."""
    face, kind = spec.get("face"), spec.get("type")
    if face in EDGE_FACES:
        at = spec.get("at")
        out = {**spec, "definition_face": face, "definition_at": at}
        if face in ("x_min", "x_max"):
            out["face"] = "x_max" if face == "x_min" else "x_min"
        elif isinstance(at, list) and len(at) == 2 and _ints(*at):
            out["at"] = [x - at[0], at[1]]
        return out
    if kind in PATH_OPS:
        closed = True if kind == "pocket" else spec.get("closed")
        try:
            return {**spec, "path": geometry.mirror_x(spec.get("path"), closed, x), "definition_path": spec.get("path")}
        except (geometry.GeometryError, TypeError):
            return {**spec, "definition_path": spec.get("path")}
    if kind == "kerf_slots":
        if spec.get("axis") == "y" and _ints(*(spec.get(k) for k in ("start", "pitch", "count", "width"))):
            return {**spec, "start": x - _kerf_span(spec)[1], "definition_start": spec["start"]}
        return dict(spec)
    return _mirror_local_x(spec, x)


def _board_outline(spec, x, y, role):
    """Validate a shaped board outline in its finished x-by-y envelope. Returns (stored outline, polygons)."""
    if not isinstance(spec, dict) or set(spec) - {"path", "cutouts"} or "path" not in spec:
        raise DesignError(f"{role}: a board outline is {{path, cutouts}}.")
    cutouts = spec.get("cutouts", [])
    if not isinstance(cutouts, list):
        raise DesignError(f"{role}: cutouts must be a list of closed paths.")
    try:
        region = geometry.closed_polygon(spec["path"])
        x0, y0, x1, y1 = geometry.bbox(spec["path"], True)
        holes = [geometry.closed_polygon(c) for c in cutouts]
    except geometry.GeometryError as exc:
        raise DesignError(f"{role}: {exc}") from exc
    if not (-1 <= x0 <= 1 and -1 <= y0 <= 1 and x - 1 <= x1 <= x + 1 and y - 1 <= y1 <= y + 1):
        raise DesignError(f"{role}: the outline must fill its finished {x} x {y} um envelope exactly.")
    for i, hole in enumerate(holes):
        if not geometry.strictly_inside(hole, region):
            raise DesignError(f"{role}: cut-out {i + 1} leaves the outline.")
        for other in holes[:i]:
            if geometry.overlap(hole, other):
                raise DesignError(f"{role}: cut-outs overlap.")
    return deepcopy(spec), (region, holes)


def _mirror_outline(outline, x):
    return {"path": geometry.mirror_x(outline["path"], True, x),
            **({"cutouts": [geometry.mirror_x(c, True, x) for c in outline["cutouts"]]} if "cutouts" in outline else {})}


EXTERIOR_ROLES = re.compile(r"^(door-\d+(-(left|right|top|bottom))?|drawer-\d+-front|toe(-2)?|blind-panel)$")
INTERIOR_ROLES = re.compile(r"^(side-[LR]|end-L|top|bottom|back(-2)?|drawer-\d+-(left|right|inner-front|inner-back|bottom))$")
CARCASS_ROLES = ("side-L", "side-R", "end-L", "top", "bottom", "mid")


def _front_meaning(role):
    if EXTERIOR_ROLES.match(role):
        return "exterior"
    if INTERIOR_ROLES.match(role):
        return "interior"
    return "upper_or_+local_z"


def _compile_instance(iid, instance, d, rules, joinery_rules=None):
    _validate_shape(d)
    w, y, h, t = (d[k] for k in ("width", "depth", "height", "thickness"))
    point, vector = _transform(instance, w)
    parts, operations, purchasing, issues = [], [], [], []
    roles = set()
    mirrored = instance["mirror"]
    outlines = d.get("board_outlines", {})
    confirmed = d.get("confirmed", {})
    if not isinstance(confirmed, dict):
        raise DesignError("Confirmed facts must be a mapping.")

    def part(role, dims, anchor, axes=(AXIS_X, AXIS_Y, AXIS_Z), *,
             material=None, classification=None, hand=None, outline=None):
        x, y0, thick = dims
        if min(dims) <= 0:
            raise DesignError(f"{role}: construction yields a nonpositive dimension.")
        if role in roles:
            raise DesignError(f"Duplicate part role {role}.")
        roles.add(role)
        edges, deductions, core, blank = _size(d, role, x, y0)
        pid = f"{iid}/{role}"
        classification = classification or d["classification"]
        origin, world_axes = point(anchor), [vector(axis) for axis in axes]
        if mirrored:
            # A mirror makes the board frame left-handed. Reverse local x so every exported frame stays
            # right-handed; operations, edges and hand are re-expressed so local coordinates give the mirror image.
            origin = point(tuple(a + x * u for a, u in zip(anchor, axes[0])))
            world_axes[0] = tuple(-v for v in world_axes[0])
            edges = {**edges, "x_min": edges["x_max"], "x_max": edges["x_min"]}
            deductions = {**deductions, "x_min": deductions["x_max"], "x_max": deductions["x_min"]}
            if hand:
                hand = "right" if hand == "left" else "left"
        setting = d.get("grain_overrides", {}).get(role, d["grain"])
        grain = "none" if classification == "purchased" else _part_grain(setting, axes)
        row = {
            "part_id": pid, "definition_part_id": f"{instance['definition']}/{role}", "module_id": iid,
            "group": instance["group"], "role": role, "quantity": 1, "classification": classification,
            "material": d.get("finish_overrides", {}).get(role, material or d["material"]), "grain": grain,
            "grain_module_axis": None if grain == "none" else _module_axis(axes["xy".index(grain)]),
            "stock_batch": d.get("stock_batch", "REF_UNSPECIFIED"),
            "allow_rotate_90": grain == "none",
            "finished": list(dims), "core": [*core, thick], "blank": [*blank, thick],
            "edges": edges, "net_edge_deduction": deductions, "allowance": d["allowance"],
            "origin": origin, "axes": world_axes,
            "hand": hand, "mirrored": mirrored, "local_x_reversed": mirrored, "source": d["source"],
            "faces": {"front": "+local_z", "back": "-local_z", "front_is": _front_meaning(role)},
            "operation_ids": [],
        }
        polygons = None
        if role in outlines or outline is not None:
            stored, _ = _board_outline(outlines.get(role, outline), x, y0, role)
            if mirrored:
                stored = _mirror_outline(stored, x)
            _, polygons = _board_outline(stored, x, y0, role)
            row["outline"] = stored
        parts.append(row)
        if classification == "purchased":
            purchasing.append({"item_id": pid, "sku": None, "quantity": 1, "status": "unresolved",
                               "kind": role, "part_id": pid})
        row_ops = []
        for index, spec in enumerate(d["operations"].get(role, []), 1):
            op_id = identifier(spec.get("id", f"op{index}"))
            if mirrored:
                spec = _mirror_op(spec, x)
            op = {**spec, "operation_id": f"{pid}/{op_id}", "part_id": pid}
            if op["operation_id"] in row["operation_ids"]:
                raise DesignError(f"Duplicate operation ID on {pid}.")
            row["operation_ids"].append(op["operation_id"])
            row_ops.append({**op, "validation_errors": _op_errors(op, x, y0, thick, polygons)})
        _check_operation_conflicts(row_ops, thick, x, y0)
        operations.extend(row_ops)
        for op in row_ops:
            issues.extend({"code": error, "subject": op["operation_id"]} for error in op["validation_errors"])

    def hardware(kind, qty, longest=None):
        proposed = d.get("hardware_models", {}).get(kind)
        if proposed is not None:
            sku = identifier(proposed["sku"])
            if not proposed.get("source"):
                raise DesignError("A proposed hardware model requires a source.")
        else:
            sku = None
        lengths = (proposed or {}).get("lengths")
        fits = max((n for n in lengths if longest is None or n <= longest), default=None) if lengths else None
        if lengths and fits is None:
            issues.append({"code": "SLIDE_LENGTH_UNAVAILABLE", "subject": f"{iid}/{kind}"})
        purchasing.append({"item_id": f"{iid}/{kind}", "sku": sku, "quantity": qty,
                           "status": "proposed" if sku else "unresolved", "kind": kind,
                           "module_id": iid, **({"source": proposed["source"]} if proposed else {}),
                           **({"length_um": fits} if fits else {})})
        issues.append({"code": "HARDWARE_MODEL_UNCONFIRMED", "subject": f"{iid}/{kind}"})

    if d["family"] in {"panel", "worktop"}:
        panel_axes = {"horizontal": (AXIS_X, AXIS_Y, AXIS_Z),
                      "vertical": (AXIS_X, AXIS_Z, NEG_Y)}
        orientation = d.get("orientation", "horizontal")
        if orientation not in panel_axes:
            raise DesignError("Independent board orientation must be horizontal or vertical.")
        part("board", (w, y, t), (0, 0, 0), panel_axes[orientation])
    else:
        back, toe, gap = (d[k] for k in ("back", "toe", "gap"))
        body_height = h - toe
        inner_w, inner_d = w - 2 * t, y - back
        # Carcass boards: +local z ("front" face) points into the cabinet on every board.
        left_axes = (NEG_Z, AXIS_Y, AXIS_X)
        right_axes = (AXIS_Z, AXIS_Y, NEG_X)
        vertical = (AXIS_X, AXIS_Z, NEG_Y)
        facing_right = (AXIS_Y, AXIS_Z, AXIS_X)          # an upright board seen from the right, as in a corner leg
        corner = d.get("corner", {})
        doors, drawers, split = zones(d)
    if d["family"] not in {"panel", "worktop"} and corner.get("type") == "L":
        # Two legs around the inside corner: backs on x = 0 and y = depth, fronts on x = arm and y = depth - arm.
        arm, front_y = corner["arm"], y - corner["arm"]

        def leg_board(role, level, front, side, **options):
            """An L-shaped horizontal board between the backs and the leg ends, set back from the fronts."""
            x0, y0 = back + (side if role.startswith("shelf-") and not back else 0), t + side
            long_x, long_y = w - t - side - x0, y - back - y0
            notch_x, notch_y = arm - front - x0, front_y + front - y0
            path = [[0, 0], [notch_x, 0], [notch_x, notch_y], [long_x, notch_y], [long_x, long_y], [0, long_y]]
            if options.pop("down", False):               # its face points down, so local x runs the other way
                part(role, (long_x, long_y, t), (x0 + long_x, y0, level), (NEG_X, AXIS_Y, NEG_Z),
                     outline={"path": geometry.mirror_x(path, True, long_x)})
            else:
                part(role, (long_x, long_y, t), (x0, y0, level), outline={"path": path})

        part("end-L", (body_height, arm, t), (0, 0, toe), (AXIS_Z, AXIS_X, AXIS_Y))
        part("side-R", (body_height, arm, t), (w, front_y, toe), right_axes, hand="right")
        leg_board("bottom", toe, 0, 0)
        leg_board("top", h, 0, 0, down=True)
        if back:
            part("back", (w - t - back, body_height - 2 * t, back), (back, y, toe + t), vertical)
            part("back-2", (y - t, body_height - 2 * t, back), (0, t, toe + t), facing_right)
        if toe and "leg" not in d.get("fittings", {}):
            inset = min(rules["toe_setback"], arm - t)
            part("toe", (w - t - (arm - inset), toe, t), (arm - inset, front_y + inset, 0), vertical)
            part("toe-2", (front_y + inset - 2 * t, toe, t), (arm - inset, t, 0), facing_right)
        for name, z in sorted(d["shelves"].items()):
            leg_board(f"shelf-{name}", z, d["shelf_front_clearance"], d["shelf_side_clearance"])
        if d["doors"]:
            # A folding pair: door 1 hangs on the right side, door 2 is hinged to door 1 in the inside corner.
            door_height = body_height - 2 * gap
            count = hinge_count(rules, door_height)
            hardware("hinges", count)
            hardware("folding-hinges", count)
            part("door-1", (w - gap - (arm + t + gap), door_height, t), (arm + t + gap, front_y, toe + gap),
                 vertical, material=d["front_material"], hand="right")
            part("door-2", (front_y - 2 * gap, door_height, t), (arm, gap, toe + gap),
                 facing_right, material=d["front_material"], hand="right")
    elif d["family"] not in {"panel", "worktop"}:
        part("side-L", (body_height, y, t), (0, 0, h), left_axes, hand="left")
        part("side-R", (body_height, y, t), (w, 0, toe), right_axes, hand="right")
        part("bottom", (inner_w, inner_d, t), (t, 0, toe))
        part("top", (inner_w, inner_d, t), (t + inner_w, 0, h), (NEG_X, AXIS_Y, NEG_Z))
        if back:
            part("back", (inner_w, body_height - 2 * t, back), (t, y, toe + t), vertical)
        if toe and "leg" not in d.get("fittings", {}):      # legs stand in the open where the plinth was
            part("toe", (inner_w, toe, t), (t, min(rules["toe_setback"], y - t), 0), vertical)
        floor, ceiling = doors[0] + t, doors[1] - t
        if split is not None:                            # a fixed board separates the doors from the drawer bank
            level = split - t // 2
            part("mid", (inner_w, inner_d, t), (t, 0, level))
            floor, ceiling = (level + t, ceiling) if doors[0] == split else (floor, level)
        for name, x in sorted(d.get("dividers", {}).items()):
            part(f"divider-{name}", (ceiling - floor, inner_d, t), (x + t, 0, floor), right_axes)
        openings = bays(d)
        for name, z in sorted(d["shelves"].items()):
            clear = d["shelf_side_clearance"]
            front_clear = d["shelf_front_clearance"]
            bay = d.get("shelf_bays", {}).get(name)
            for n, (left, right) in enumerate(openings, 1):
                if bay in (None, n):
                    role = f"shelf-{name}" + (f"-{n}" if bay is None and len(openings) > 1 else "")
                    part(role, (right - left - 2 * clear, inner_d - front_clear, t), (left + clear, front_clear, z))
        for name, rail in sorted(d.get("rails", {}).items()):
            for n, (left, right) in enumerate(openings, 1):
                if rail.get("bay", 0) in (0, n):
                    role = f"rail-{name}" + (f"-{n}" if not rail.get("bay") and len(openings) > 1 else "")
                    part(role, (right - left, RAIL[1], RAIL[0]), (left, (inner_d + RAIL[0]) // 2, rail["z"]), vertical,
                         material="REF_RAIL", classification="purchased")
        # Where doors meet the drawer bank, the two fronts share one gap centred on the split.
        half = gap // 2
        if d["doors"]:
            blind = corner.get("blind", 0)
            openings = [(left + max(0, blind - gap), length) for left, length in
                        distribute(w - max(0, blind - gap), d["doors"], gap)]
            door_z = doors[0] + (gap - half if split is not None and doors[0] == split else gap)
            door_height = doors[1] - (half if split is not None and doors[1] == split else gap) - door_z
            hardware("hinges", d["doors"] * hinge_count(rules, door_height))
            for index, (left, length) in enumerate(openings, 1):
                hand = "right" if blind else "left" if index % 2 else "right"
                if d.get("glass"):
                    rail = min(rules["glass_rail"], length // 4, door_height // 4)
                    for suffix, edge in (("left", left), ("right", left + length - rail)):
                        part(f"door-{index}-{suffix}", (rail, door_height, t),
                             (edge, 0, door_z), vertical, material=d["front_material"], hand=hand)
                    for suffix, level in (("bottom", door_z), ("top", door_z + door_height - rail)):
                        part(f"door-{index}-{suffix}", (length - 2 * rail, rail, t),
                             (left + rail, 0, level), vertical, material=d["front_material"], hand=hand)
                    glass_t = rules["glass_thickness"]
                    part(f"door-{index}-glass", (length - 2 * rail, door_height - 2 * rail, glass_t),
                         (left + rail, -(t - glass_t) // 2, door_z + rail), vertical,
                         material="REF_GLASS_6", classification="purchased", hand=hand)
                else:
                    part(f"door-{index}", (length, door_height, t), (left, 0, door_z),
                         vertical, material=d["front_material"], hand=hand)
        if corner.get("type") == "blind":                # closes the part the next run of cabinets stands against
            part("blind-panel", (corner["blind"] - 2 * gap, body_height - 2 * gap, t), (gap, 0, toe + gap), vertical,
                 material=d["front_material"])
        drawer_count = d["drawers"] or d["internal_drawers"]
        if drawer_count:
            internal = bool(d["internal_drawers"])
            hardware("slide-pairs", drawer_count,
                     longest=inner_d - (2 * t if internal else 0) - rules["drawer_depth_clearance"])
            low, high, box_top = toe, h, h - t
            if split is not None:
                low, high = (split - half, h) if drawers[0] == split else (toe, split + gap - half)
                box_top = h - t if drawers[0] == split else level
            box_floor = level + t if split is not None and drawers[0] == split else toe + t
            levels = distribute((body_height - 2 * t) // 3 if internal else high - low, drawer_count, gap)
            slides = {} if internal else d.get("hardware_models", {}).get("slide-pairs", {})
            for index, (offset, span) in enumerate(levels, 1):
                z = low + offset + (t if internal else 0)
                face_y = t * 2 if internal else 0
                face_w = inner_w - 2 * gap if internal else w - 2 * gap
                face_x = t + gap if internal else gap
                part(f"drawer-{index}-front", (face_w, span, t), (face_x, face_y, z),
                     vertical, material=d["front_material"])
                wall, base = rules["drawer_wall"], rules["drawer_base"]
                clear = rules["internal_drawer_side_clearance" if internal else "drawer_side_clearance"]
                if "inside_deduction" in slides:         # undermount: the maker fixes the drawer's inside width
                    clear = slides["inside_deduction"] // 2 - wall
                elif "side_clearance" in slides:
                    clear = slides["side_clearance"]
                drawer_w, drawer_d = inner_w - 2 * clear, inner_d - face_y - rules["drawer_depth_clearance"]
                z0 = max(z + rules["drawer_lift"], box_floor)
                wall_h = min(span - 2 * rules["drawer_lift"], rules["drawer_max_wall_height"], box_top - z0 - base)
                if min(wall_h, drawer_w - 2 * wall, drawer_d - 2 * wall) <= 0:
                    raise DesignError("Reference drawer box cannot fit its available interior.")
                x0, y0 = t + clear, face_y + rules["drawer_front_offset"]
                part(f"drawer-{index}-bottom", (drawer_w, drawer_d, base), (x0, y0, z0),
                     material="REF_DRAWER_BOTTOM_6")
                part(f"drawer-{index}-left", (wall_h, drawer_d, wall), (x0, y0, z0 + base + wall_h),
                     left_axes, material="REF_DRAWER_12", hand="left")
                part(f"drawer-{index}-right", (wall_h, drawer_d, wall), (x0 + drawer_w, y0, z0 + base),
                     right_axes, material="REF_DRAWER_12", hand="right")
                part(f"drawer-{index}-inner-front", (drawer_w - 2 * wall, wall_h, wall),
                     (x0 + drawer_w - wall, y0, z0 + base), (NEG_X, AXIS_Z, AXIS_Y), material="REF_DRAWER_12")
                part(f"drawer-{index}-inner-back", (drawer_w - 2 * wall, wall_h, wall),
                     (x0 + wall, y0 + drawer_d, z0 + base), vertical, material="REF_DRAWER_12")

    joints = _apply_joinery(iid, parts, operations, purchasing, issues, rules, joinery_rules,
                            d.get("hardware_models", {}).get("hinges", {}))

    placements = []
    if d.get("fittings"):
        placements, counts = models.fitting_rows(iid, d, parts, point, vector)
        for kind, quantity in counts.items():
            purchasing.append({"item_id": f"{iid}/{kind}", "sku": None, "quantity": quantity, "status": "unresolved",
                               "kind": kind, "module_id": iid, "model": d["fittings"][kind]["model"],
                               **({"length_um": w} if kind == "trim" else {})})
            issues.append({"code": "HARDWARE_MODEL_UNCONFIRMED", "subject": f"{iid}/{kind}"})

    for key, required in d.get("plumbing_clearances", {}).items():
        if key not in roles or not isinstance(required, list) or len(required) != 4:
            raise DesignError("Plumbing clearance requires a target board and XY rectangle.")
        a, b, width, height = required
        if any(type(v) is not int for v in required) or min(a, b) < 0 or min(width, height) <= 0:
            raise DesignError("Invalid plumbing clearance.")
        target = f"{iid}/{key}"
        openings = [op for op in operations if op["part_id"] == target and
                    op["type"] == "rectangular_opening" and not op["validation_errors"]]
        if mirrored:
            row = next(r for r in parts if r["part_id"] == target)
            a = row["finished"][0] - a - width
        if not any(op["at"][0] <= a and op["at"][1] <= b and
                   op["at"][0] + op["size"][0] >= a + width and op["at"][1] + op["size"][1] >= b + height
                   for op in openings):
            issues.append({"code": "PLUMBING_CLEARANCE_MISSING", "subject": target})
    if (clearance := d.get("front_clearance")) is not None:
        integer(clearance, "Front clearance")
        if d["doors"] and max(span for _, span in distribute(w, d["doors"], d["gap"])) > clearance:
            issues.append({"code": "DOOR_SWING_CLEARANCE", "subject": iid})
        if d["drawers"] or d["internal_drawers"]:
            travel = d.get("drawer_travel")
            if travel is None:
                issues.append({"code": "DRAWER_TRAVEL_UNCONFIRMED", "subject": iid})
            elif integer(travel, "Drawer travel", 1) > clearance:
                issues.append({"code": "DRAWER_OPEN_CLEARANCE", "subject": iid})

    for role in sorted(d["operations"].keys() - roles):
        issues.append({"code": "OPERATION_TARGET_MISSING", "subject": f"{iid}/{role}",
                       "operations": d["operations"][role]})
    for role in sorted(d["edge"].keys() - roles - {"*"}):
        issues.append({"code": "EDGE_TARGET_MISSING", "subject": f"{iid}/{role}"})
    for role in sorted(outlines.keys() - roles):
        issues.append({"code": "OUTLINE_TARGET_MISSING", "subject": f"{iid}/{role}"})
    issues.extend(_completeness(iid, d, parts, confirmed))
    return parts, operations, purchasing, issues, joints, placements


def _apply_joinery(iid, parts, operations, purchasing, issues, rules, joinery_rules, hinge=None):
    """Add rule-generated drilling to one cabinet (joinery.py). Hand-entered operations marked ``override`` win over
    any generated operation they overlap; everything else is validated and conflict-checked together."""
    if joinery_rules is None:
        return []
    cup = {f"hinge_{k}": hinge[k] for k in ("cup_diameter", "cup_depth") if k in (hinge or {})}
    if cup:                                             # the chosen hinge decides its own cup
        joinery_rules = {**joinery_rules, **cup}
    source = f"rule:{joinery_rules['id']}@{digest(joinery_rules)[:12]}"
    generated, joints, joint_issues = joinery.generate(parts, joinery_rules, source,
                                                       lambda height: hinge_count(rules, height))
    issues.extend(joint_issues)
    for row in parts:
        new = generated.get(row["part_id"], [])
        if not new:
            continue
        x, y, t = row["finished"]
        polygons = _board_outline(row["outline"], x, y, row["role"])[1] if row.get("outline") else None
        manual = [op for op in operations if op["part_id"] == row["part_id"]]
        before = {op["operation_id"]: list(op["validation_errors"]) for op in manual}
        kept = []
        for spec in new:
            op = {**spec, "operation_id": f"{row['part_id']}/{spec['id']}", "part_id": row["part_id"]}
            op["validation_errors"] = _op_errors(op, x, y, t, polygons)
            if not op["validation_errors"] and any(
                    m.get("override") and not m["validation_errors"] and all(
                        min(a[1], b[1]) > max(a[0], b[0]) for a, b in zip(_operation_bounds(m, t, x, y),
                                                                         _operation_bounds(op, t, x, y)))
                    for m in manual):
                continue
            kept.append(op)
        _check_operation_conflicts(manual + kept, t, x, y)
        for op in manual:
            issues.extend({"code": code, "subject": op["operation_id"]}
                          for code in op["validation_errors"] if code not in before[op["operation_id"]])
        for op in kept:
            row["operation_ids"].append(op["operation_id"])
            issues.extend({"code": code, "subject": op["operation_id"]} for code in op["validation_errors"])
        operations.extend(kept)
    counts = {"cam-connectors": sum(j["connectors"] for j in joints if j["method"] == "cam_dowel"),
              "dowels": sum(j["dowels"] for j in joints),
              "screws": sum(j["connectors"] for j in joints if j["method"] == "screw"),
              "shelf-pins": sum(1 for ops in generated.values() for op in ops if op["generated"] == "shelf-pin")}
    for kind, quantity in counts.items():
        if quantity:
            purchasing.append({"item_id": f"{iid}/joinery-{kind}", "sku": None, "quantity": quantity,
                               "status": "unresolved", "kind": kind, "module_id": iid, "source": source})
            issues.append({"code": "HARDWARE_MODEL_UNCONFIRMED", "subject": f"{iid}/joinery-{kind}"})
    return joints


def _completeness(iid, d, parts, confirmed):
    """Name each category of missing manufacturing information instead of one generic block."""
    makes = [row for row in parts if row["classification"] == "make"]
    no_machining = confirmed.get("no_machining", [])
    if no_machining is not True and (not isinstance(no_machining, list)
                                     or not all(isinstance(r, str) for r in no_machining)):
        raise DesignError("confirmed.no_machining must be true or a list of roles.")
    for row in makes:
        role = row["role"]
        if any(row["edges"].values()):
            edges = "defined"
        elif role in d["edge"] or "*" in d["edge"]:
            edges = "none_confirmed"
        else:
            edges = "undefined"
        if row["operation_ids"]:
            machining = "defined"
        elif no_machining is True or role in no_machining:
            machining = "none_confirmed"
        else:
            machining = "undefined"
        row["completeness"] = {"thickness": "confirmed" if confirmed.get("thickness") is True else "assumed",
                               "edges": edges, "machining": machining}
    for row in parts:
        row.setdefault("completeness", None)
    if not makes:
        return
    if confirmed.get("thickness") is not True:
        yield {"code": "THICKNESS_ASSUMED", "subject": iid,
               "detail": f"{d['thickness'] / 1000:g} mm board thickness is not confirmed against a material catalogue"}
    if missing := sorted(r["role"] for r in makes if r["completeness"]["edges"] == "undefined"):
        yield {"code": "EDGE_BANDING_UNDEFINED", "subject": iid, "roles": missing}
    undefined = {r["role"] for r in makes if r["completeness"]["machining"] == "undefined"}
    if d["family"] in {"panel", "worktop"}:
        if undefined:
            yield {"code": "MACHINING_UNDEFINED", "subject": iid, "roles": sorted(undefined)}
        return
    if carcass := sorted(undefined & set(CARCASS_ROLES)):
        yield {"code": "JOINERY_UNDEFINED", "subject": iid, "roles": carcass}
    door_roles = {r["role"] for r in makes if r["role"].startswith("door-")}
    if door_roles and door_roles <= undefined:
        yield {"code": "HARDWARE_DRILLING_UNDEFINED", "subject": f"{iid}/hinges", "roles": sorted(door_roles)}
    if d["drawers"] or d["internal_drawers"]:
        slide_roles = {r["role"] for r in makes if re.match(r"^drawer-\d+-(left|right)$", r["role"])}
        if slide_roles <= undefined:
            yield {"code": "HARDWARE_DRILLING_UNDEFINED", "subject": f"{iid}/slide-pairs",
                   "roles": sorted(slide_roles)}
    vertical_grain = {r["grain_module_axis"] == "Z" for r in makes
                      if r["grain"] != "none" and any(axis[2] for axis in r["axes"][:2])}
    if len(vertical_grain) > 1:
        yield {"code": "GRAIN_DIRECTION_MIXED", "subject": iid,
               "detail": "Visible vertical boards mix vertical and horizontal grain; use grain 'vertical' or "
                         "'horizontal' or per-role grain_overrides"}


def distribute(length, count, gap):
    available = length - (count + 1) * gap
    if available < count:
        raise DesignError("Opening does not fit count and gaps.")
    base, remainder = divmod(available, count)
    start = gap
    result = []
    for index in range(count):
        span = base + (index < remainder)
        result.append((start, span))
        start += span + gap
    return result


def compile_project(p):
    if p.get("schema_version") != 1 or p.get("unit") != "um" or p.get("rules_version") != "REF_JOINERY_1":
        raise DesignError("Unknown schema, unit, or rule set.")
    identifier(p["id"])
    if p.get("classification") not in {"reference", "proposed"}:
        raise DesignError("This build permits proposed and reference projects only.")
    rules = effective_rules(p)
    try:
        joinery_rules = joinery.effective(p)
    except joinery.JoineryError as exc:
        raise DesignError(str(exc)) from exc
    parts, operations, purchasing, issues, joints, fittings = [], [], [], [], [], []
    for key in sorted(p["definitions"]):
        identifier(key)
        _validate_shape(p["definitions"][key])
    try:
        models.check_project(p)
    except models.ModelError as exc:
        raise DesignError(str(exc)) from exc
    scope = p["manufacturing_scope"]
    if scope is None:
        issues.append({"code": "MANUFACTURING_SCOPE_UNCONFIRMED", "subject": p["id"]})
    elif (not isinstance(scope, list) or len(set(scope)) != len(scope)
          or not set(scope) <= p["instances"].keys()):
        raise DesignError("Invalid manufacturing scope.")
    for iid, instance in sorted(p["instances"].items()):
        identifier(iid)
        try:
            d = p["definitions"][instance["definition"]]
        except KeyError as exc:
            raise DesignError(f"{iid}: definition is missing.") from exc
        new_parts, new_operations, new_purchasing, new_issues, new_joints, placed = _compile_instance(
            iid, instance, d, rules, joinery_rules)
        fittings.extend(placed)
        joints.extend(new_joints)
        for row in new_parts:
            row["in_draft_scope"] = scope is None or iid in scope
        parts.extend(new_parts)
        operations.extend(new_operations)
        purchasing.extend(new_purchasing)
        issues.extend(new_issues)
    issues.extend(_clashes(parts))
    classified = _classified_items(p)
    issues.extend({"code": "PURCHASED_ITEM_UNCONFIRMED", "subject": item["source_path"], "label": item["label"]}
                  for item in classified if item["classification"] == "purchased")
    issues.append({"code": "REFERENCE_RULES_AND_MACHINE_UNAPPROVED", "subject": p["id"]})
    visual = models.visual(p, fittings)
    rules_digest = digest(rules)
    production_identity = digest({
        "compiler": COMPILER_VERSION, "rules": p["rules_version"], "rules_digest": rules_digest,
        "scope": scope, "parts": parts,
        "operations": operations, "purchasing": purchasing, "issues": issues,
        **({"stock_profile": p["stock_profile"]} if "stock_profile" in p else {}),
        **({"router_profile": p["router_profile"]} if "router_profile" in p else {}),
        **({"joinery": joinery_rules, "joints": joints} if joinery_rules is not None else {}),
    })
    compiled = {"schema_version": 1, "unit": "um", "project_id": p["id"], "revision": digest(p),
                "compiler_version": COMPILER_VERSION, "manufacturing_digest": production_identity,
                "visual_materials": p.get("visual_materials", {}),
                "rules_version": p["rules_version"], "rules_digest": rules_digest, "rules": rules,
                "classification": p["classification"], "classified_items": classified,
                "completeness": _completeness_summary(parts),
                "production_eligible": False, "parts": parts, "operations": operations, "purchasing": purchasing,
                "issues": issues, **({"visual": visual} if visual else {}),
                **({"joinery_rules": joinery_rules, "joints": joints} if joinery_rules is not None else {})}
    if p.get("staging", {}).get("room"):
        # Also added last: the room is a check on the design, not a part of it.
        compiled["issues"] = [*compiled["issues"], *staging.wall_fit(p, compiled)]
    if p.get("limits"):
        # Added last, so a rule never changes the cut list or its digest.
        compiled["issues"] = [*compiled["issues"], *staging.broken_rules(p, compiled)]
    return compiled


def _classified_items(p):
    """Source objects deliberately kept out of the cut list stay visible with their classification."""
    items = []
    for entry in p.get("source_exclusions", []):
        if not isinstance(entry, list) or len(entry) != 3 or entry[2] not in CLASSIFICATIONS - {"make"}:
            raise DesignError("Source exclusions need [source path, label, classification].")
        items.append({"source_path": str(entry[0]), "label": str(entry[1]), "classification": entry[2]})
    return items


def _completeness_summary(parts):
    rows = [r for r in parts if r.get("completeness")]
    summary = {"boards": len(rows)}
    for key in ("thickness", "edges", "machining"):
        counts = {}
        for row in rows:
            counts[row["completeness"][key]] = counts.get(row["completeness"][key], 0) + 1
        summary[key] = dict(sorted(counts.items()))
    return summary


class EditSession:
    """Keep each validated change, including compound operations, as one revision."""

    def __init__(self, value):
        compile_project(value)
        self.current = deepcopy(value)
        self.past = []
        self.future = []

    def apply(self, edit):
        after = deepcopy(self.current)
        edit(after)
        compiled = compile_project(after)
        if after != self.current:
            self.past.append(self.current)
            self.current = after
            self.future.clear()
        return compiled

    def undo(self):
        if self.past:
            self.future.append(self.current)
            self.current = self.past.pop()

    def redo(self):
        if self.future:
            self.past.append(self.current)
            self.current = self.future.pop()


def duplicate(p, instance_id, origin, *, independent=False, mirrored=False, new_id=None):
    iid = identifier(new_id or f"m-{uuid4().hex[:12]}")
    if iid in p["instances"]:
        raise DesignError(f"Duplicate object ID: {iid}.")
    item = deepcopy(p["instances"][instance_id])
    item["origin"] = [um(value) for value in origin]
    item["mirror"] ^= mirrored
    p["instances"][iid] = item
    if independent:
        detach(p, iid)
    return iid


def detach(p, instance_id):
    item = p["instances"][instance_id]
    key = f"d-{digest([instance_id, item['definition']])[:16]}"
    if key in p["definitions"]:
        raise DesignError("This definition ID is already in use.")
    p["definitions"][key] = deepcopy(p["definitions"][item["definition"]])
    item["definition"] = key


def resize_run(p, ordered_ids, total_width, *, locked=(), allocation=None):
    draft = deepcopy(p)
    _resize_linear_row(draft, ordered_ids, total_width, locked, allocation)
    link = next((row for row in draft.get("run_links", []) if row["members"] == list(ordered_ids)), None)
    if link:
        if link.get("companion"):
            _resize_linear_row(draft, link["companion"], total_width, (), allocation)
        for iid in link.get("span_panels", []):
            item = draft["instances"][iid]
            shape = draft["definitions"][item["definition"]]
            if shape["family"] not in {"panel", "worktop"}:
                raise DesignError("Run span must be linked to a board or worktop.")
            shape["width"] = um(total_width)
        for iid in link.get("follow_end", []):
            draft["instances"][iid]["origin"][0] = draft["instances"][ordered_ids[0]]["origin"][0] + um(total_width)
    compile_project(draft)
    p.update(draft)


def _resize_linear_row(p, ordered_ids, total_width, locked, allocation):
    """Resize one orthogonal cabinet row with explicit proportional allocation."""
    if not ordered_ids or len(ordered_ids) != len(set(ordered_ids)) or not set(locked) <= set(ordered_ids):
        raise DesignError("Select a unique ordered row and the cabinets to lock.")
    if allocation not in {"equal", "proportional"}:
        raise DesignError("Choose equal or proportional allocation for unlocked cabinet widths.")
    items = [p["instances"][iid] for iid in ordered_ids]
    shapes = [p["definitions"][item["definition"]] for item in items]
    if len({item["definition"] for item in items}) != len(items):
        raise DesignError("Make linked cabinets independent before resizing a run.")
    if any(item["turn"] != 0 or item["origin"][1] != items[0]["origin"][1] for item in items):
        raise DesignError("Run must be aligned on the positive X axis.")
    flexible = [i for i, iid in enumerate(ordered_ids) if iid not in locked]
    if not flexible:
        raise DesignError("At least one cabinet width must be unlocked.")
    available = um(total_width) - sum(shape["width"] for i, shape in enumerate(shapes) if i not in flexible)
    if available <= 0:
        raise DesignError("Locked widths exceed target.")
    weights = [shapes[i]["width"] if allocation == "proportional" else 1 for i in flexible]
    denominator = sum(weights)
    allocated = 0
    weighted = 0
    for i, weight in zip(flexible, weights):
        weighted += weight
        new_allocated = available * weighted // denominator
        shapes[i]["width"] = new_allocated - allocated
        allocated = new_allocated
    x = items[0]["origin"][0]
    for item, shape in zip(items, shapes):
        item["origin"][0] = x
        x += shape["width"]
