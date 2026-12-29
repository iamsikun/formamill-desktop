"""Contact-driven joinery: generate connector, hinge, slide and shelf-pin drilling from board geometry.

The generator works on compiled boards in world space, as the old split-order software does (its
``CJointRect3DHelper``):

- **Joints.** Where the edge of one board meets the face of another, connectors are laid along the joint. Examples are
  a bottom against a side, a drawer front wall against a drawer side, or a toe against a side. The connector depends
  on board thicknesses:
  - cam + dowel when both boards are thick enough;
  - a screw (clearance hole plus pilot) for thinner boards;
  - no machining for thin panels such as nailed backs.

  Each choice is named in the joint record.
- **Hinges.** Cups go on the inside face of each door (or its hinge-side stile), with mounting-plate holes in the
  adjacent side panel. ``hinge_plate`` names the plate, because its two holes run in different directions:
  - ``cross`` (cruciform, 37/32): one above the other, both at the setback, half the spacing above and below the
    hinge centre;
  - ``inline`` (linear, 21/32): one behind the other at the hinge centre, the first at the setback.

  Source: hole patterns of the Salice plates in the Häfele catalogue, pages FC 9.39 (cross, 37 and 32) and 9.42
  (inline, 21 then 32). Hettich's Sensys height-adjustment drawings show the same two screw directions.
- **Slides.** Screw holes go in the side panels and in the drawer-box sides.
- **Shelf pins.** Four pin holes go under every shelf.

Every hole is computed in world coordinates and then expressed in each board's own right-handed local frame. Mirrored
cabinets are therefore correct without special cases.

All values are REFERENCE rules (G2). A project opts in with ``"joinery": {"rules": "REF_CONNECT_1", "overrides":
{...}}``. Generated operations carry ``source: rule:<rules id>@<digest>``. A hand-entered operation marked
``override: true`` suppresses any generated operation it overlaps.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re

REFERENCE = {
    "REF_CONNECT_1": {
        "status": "reference",
        "connector": "cam_dowel",          # preferred carcass connector: cam_dowel | dowel | screw
        "cam_min_thickness": 15_000,       # both boards at least this thick for cam + dowel
        "screw_min_thickness": 10_000,     # edge board at least this thick for a screw pilot
        "end_distance": 50_000,            # first and last connector from the joint ends
        "max_spacing": 600_000,            # largest gap between neighbouring connectors
        "short_joint": 100_000,            # joints shorter than this get one centred connector
        "dowel_offset": 32_000,            # dowel beside each connector, towards the joint centre
        "cam_diameter": 15_000, "cam_depth": 12_500, "cam_setback": 34_000,
        "bolt_face_diameter": 5_000, "bolt_face_depth": 12_000,
        "bolt_edge_diameter": 8_000,
        "dowel_diameter": 8_000, "dowel_face_depth": 12_000, "dowel_edge_depth": 30_000,
        "screw_clearance_diameter": 4_500, "screw_pilot_diameter": 3_000, "screw_pilot_depth": 25_000,
        "hinge_cup_diameter": 35_000, "hinge_cup_depth": 12_500, "hinge_cup_edge_distance": 22_500,
        "hinge_end_distance": 100_000,
        "hinge_plate": "cross",            # mounting plate: cross | inline
        "hinge_plate_diameter": 5_000, "hinge_plate_depth": 12_000, "hinge_plate_setback": 37_000,
        "hinge_plate_spacing": 32_000,
        "slide_screw_diameter": 3_000, "slide_screw_depth": 10_000, "slide_box_screw_depth": 8_000,
        "slide_height_offset": 20_000, "slide_positions": [37_000, 165_000, 293_000, 421_000],
        "shelf_pin_diameter": 5_000, "shelf_pin_depth": 12_000, "shelf_pin_drop": 6_000,
        "shelf_pin_setback": 37_000,
    },
}
CONNECTORS = {"cam_dowel", "dowel", "screw"}
HINGE_PLATES = {"cross": 37_000, "inline": 21_000}     # plate -> the usual distance of its first hole from the front
# Named choices an approved proposal may refer to. Each changes the connector only and keeps the shop's own sizes.
PRESETS = {name: {"rules": "REF_CONNECT_1", "connector": name} for name in ("cam_dowel", "dowel", "screw")}
MOVING = re.compile(r"^(door-\d+(-(left|right|top|bottom))?|drawer-\d+-front)$")


class JoineryError(ValueError):
    pass


def effective(p):
    """The joinery rule set a project opted into, with validated overrides; None when joinery is off."""
    spec = p.get("joinery")
    if spec is None:
        return None
    if not isinstance(spec, dict) or set(spec) - {"rules", "overrides"} or spec.get("rules") not in REFERENCE:
        raise JoineryError("joinery is {rules: REF_CONNECT_1, overrides: {...}}.")
    rules = deepcopy(REFERENCE[spec["rules"]])
    overrides = spec.get("overrides", {})
    if not isinstance(overrides, dict) or set(overrides) - set(rules) - {"note"}:
        raise JoineryError("Unknown joinery override.")
    for key, value in overrides.items():
        if key == "connector":
            if value not in CONNECTORS:
                raise JoineryError("Connector must be cam_dowel, dowel or screw.")
        elif key == "hinge_plate":
            if value not in HINGE_PLATES:
                raise JoineryError("Hinge plate must be cross or inline.")
        elif key == "slide_positions":
            if not isinstance(value, list) or not value or any(type(v) is not int or v <= 0 for v in value):
                raise JoineryError("Slide positions are positive micrometre values.")
        elif key == "note":
            value = str(value)
        elif type(value) is not int or not 0 < value <= 10_000_000:
            raise JoineryError(f"Joinery rule {key} must be a positive integer (um).")
        rules[key] = value
    rules["id"] = spec["rules"]
    return rules


def with_values(spec, values, rules="REF_CONNECT_1"):
    """The project's joinery entry with some rules changed. A value equal to the reference is not stored, so setting
    a rule back gives the same revision as never having changed it."""
    spec = deepcopy(spec) if spec else {"rules": rules}
    reference = REFERENCE[spec["rules"]]
    overrides = {**spec.pop("overrides", {}), **values}
    overrides = {k: v for k, v in overrides.items() if k not in reference or v != reference[k]}
    return {**spec, **({"overrides": overrides} if overrides else {})}


# ---------------------------------------------------------------------------------------------- frames

def _box(row):
    out = []
    for start, *axes in zip(row["origin"], *row["axes"]):
        offsets = [size * axis for size, axis in zip(row["finished"], axes)]
        out.append((start + sum(min(0, v) for v in offsets), start + sum(max(0, v) for v in offsets)))
    return out


def _local(row, point):
    d = [p - o for p, o in zip(point, row["origin"])]
    return tuple(sum(a * b for a, b in zip(d, axis)) for axis in row["axes"])


def _world_axis(row, local_index):
    return next(k for k, v in enumerate(row["axes"][local_index]) if v)


def _local_axis(row, world_index):
    return next(i for i in range(3) if row["axes"][i][world_index])


class _Ops:
    def __init__(self, source):
        self.source, self.by_part, self.counts = source, {}, {}

    def add(self, row, kind, face, op_type, at, size, depth, group=None):
        pid = row["part_id"]
        n = self.counts[(pid, kind)] = self.counts.get((pid, kind), 0) + 1
        self.by_part.setdefault(pid, []).append({
            "id": f"g-{kind}-{n}", "face": face, "type": op_type, "at": [int(at[0]), int(at[1])], "size": size,
            "depth": depth, "source": self.source, "generated": kind,
            **({"feature_group": group} if group else {})})

    def face_hole(self, row, point, kind, diameter, depth, *, through=False, opposite=False):
        lx, ly, lz = _local(row, point)
        t = row["finished"][2]
        if lz not in (0, t):
            raise JoineryError(f"{row['part_id']}: face point is not on a face.")
        on_front = (lz == t) != opposite
        self.add(row, kind, "front" if on_front else "back", "through_hole" if through else "blind_hole",
                 (lx, ly), [diameter], t if through else depth)

    def edge_hole(self, row, point, kind, diameter, depth, group=None):
        lx, ly, lz = _local(row, point)
        x, y, _ = row["finished"]
        if lx in (0, x):
            face, at = ("x_min" if lx == 0 else "x_max"), (ly, lz)
        elif ly in (0, y):
            face, at = ("y_min" if ly == 0 else "y_max"), (lx, lz)
        else:
            raise JoineryError(f"{row['part_id']}: edge point is not on an edge.")
        self.add(row, kind, face, "blind_hole", at, [diameter], depth, group)


def _positions(lo, hi, rules):
    length = hi - lo
    if length < rules["short_joint"]:
        return [lo + length // 2]
    e = min(rules["end_distance"], length // 4)
    span = length - 2 * e
    n = max(2, math.ceil(span / rules["max_spacing"]) + 1)
    return [lo + e + span * i // (n - 1) for i in range(n)]


# ---------------------------------------------------------------------------------------------- joints

def _contacts(rows):
    boxes = [(_box(r), r) for r in rows]
    for i, (a_box, a) in enumerate(boxes):
        for b_box, b in boxes[i + 1:]:
            for k in range(3):
                if a_box[k][1] == b_box[k][0]:
                    plane = a_box[k][1]
                elif b_box[k][1] == a_box[k][0]:
                    plane = a_box[k][0]
                else:
                    continue
                others = [j for j in range(3) if j != k]
                overlap = [(max(a_box[j][0], b_box[j][0]), min(a_box[j][1], b_box[j][1])) for j in others]
                if all(hi > lo for lo, hi in overlap):
                    yield a, b, k, plane, dict(zip(others, overlap))


def _joint(face_row, edge_row, k, plane, overlap, rules, ops, joints, issues):
    along = _world_axis(edge_row, 1 - _local_axis(edge_row, k))
    across = _world_axis(edge_row, 2)
    lo, hi = overlap[along]
    mid = (overlap[across][0] + overlap[across][1]) // 2
    t_face, t_edge = face_row["finished"][2], edge_row["finished"][2]
    if rules["connector"] != "screw" and min(t_face, t_edge) >= rules["cam_min_thickness"]:
        method = rules["connector"]
    elif t_edge >= rules["screw_min_thickness"]:
        method = "screw"
    else:
        method = "fixing_without_machining"
    record = {"face_part": face_row["part_id"], "edge_part": edge_row["part_id"], "method": method,
              "length": hi - lo, "connectors": 0, "dowels": 0}
    joints.append(record)
    if method == "fixing_without_machining":
        return

    def point(s):
        p = [0, 0, 0]
        p[k], p[along], p[across] = plane, s, mid
        return tuple(p)

    edge_axis = _local_axis(edge_row, k)
    entry = _local(edge_row, point(lo))[edge_axis]
    inward = 1 if entry == 0 else -1
    centre = (lo + hi) // 2
    for s in _positions(lo, hi, rules):
        if method == "cam_dowel":
            ops.face_hole(face_row, point(s), "bolt", rules["bolt_face_diameter"], rules["bolt_face_depth"])
            group = f"cam@{edge_row['part_id']}:{s}"
            ops.edge_hole(edge_row, point(s), "bolt", rules["bolt_edge_diameter"], rules["cam_setback"], group)
            lx, ly, _ = _local(edge_row, point(s))
            cam = [lx, ly]
            cam[edge_axis] += inward * rules["cam_setback"]
            interior = "front" if edge_row["faces"]["front_is"] != "exterior" else "back"
            ops.add(edge_row, "cam", interior, "blind_hole", cam, [rules["cam_diameter"]], rules["cam_depth"], group)
            record["connectors"] += 1
            if hi - lo >= rules["short_joint"] + 2 * rules["dowel_offset"]:
                d = s + (rules["dowel_offset"] if s < centre else -rules["dowel_offset"])
                ops.face_hole(face_row, point(d), "dowel", rules["dowel_diameter"], rules["dowel_face_depth"])
                ops.edge_hole(edge_row, point(d), "dowel", rules["dowel_diameter"], rules["dowel_edge_depth"])
                record["dowels"] += 1
        elif method == "dowel":
            ops.face_hole(face_row, point(s), "dowel", rules["dowel_diameter"], rules["dowel_face_depth"])
            ops.edge_hole(edge_row, point(s), "dowel", rules["dowel_diameter"], rules["dowel_edge_depth"])
            record["dowels"] += 1
        else:
            ops.face_hole(face_row, point(s), "screw", rules["screw_clearance_diameter"], 0, through=True)
            depth = min(rules["screw_pilot_depth"], edge_row["finished"][1 - edge_axis] - 1_000)
            ops.edge_hole(edge_row, point(s), "pilot", rules["screw_pilot_diameter"], depth)
            record["connectors"] += 1


# ---------------------------------------------------------------------------------------------- fittings

def _world_of(row, local):
    return tuple(o + sum(c * a[i] for c, a in zip(local, row["axes"])) for i, o in enumerate(row["origin"]))


def _side_hole(ops, side, kind, z_world, depth_from_front, diameter, depth):
    """A hole on a side panel's interior face at a world height and a distance from the cabinet front. Side panels
    run local x vertically and local y from the front, in every turn and mirror."""
    ax0 = side["axes"][0]
    if not ax0[2]:
        raise JoineryError(f"{side['part_id']}: side panel is not vertical.")
    lx = (z_world - side["origin"][2]) * ax0[2]
    face = "front" if side["faces"]["front_is"] == "interior" else "back"
    ops.add(side, kind, face, "blind_hole", (lx, depth_from_front), [diameter], depth)


def _distance(box, point):
    return max(max(lo - v, 0, v - hi) for (lo, hi), v in zip(box, point))


def _hinges(rows, rules, hinge_count, ops, issues):
    by_role = {r["role"]: r for r in rows}
    sides = [by_role[r] for r in ("side-L", "side-R") if r in by_role]
    folding = "end-L" in by_role             # an L-shaped corner: door 2 hangs on door 1, not on a side panel
    index = 1
    while f"door-{index}" in by_role or f"door-{index}-left" in by_role:
        plain = by_role.get(f"door-{index}")
        first = plain or by_role[f"door-{index}-left"]
        hand = first["hand"]
        # Stile roles keep their definition side; a mirrored door flips its hand, so pick the stile by the
        # definition hand: the stile that carried the hinges before mirroring still carries them.
        definition_hand = hand if not first["mirrored"] else ("left" if hand == "right" else "right")
        target = plain or by_role[f"door-{index}-{definition_hand}"]
        x, y, _ = target["finished"]
        # Door local x runs left to right seen from the front in every frame (mirroring re-expresses the board and
        # flips its hand), so the hand alone names the hinge edge.
        hinge_at_x_min = hand == "left"
        count = hinge_count(y if plain else by_role[f"door-{index}-left"]["finished"][1])
        e = rules["hinge_end_distance"]
        heights = [e + (y - 2 * e) * i // (count - 1) for i in range(count)] if count > 1 else [y // 2]
        cx = rules["hinge_cup_edge_distance"] if hinge_at_x_min else x - rules["hinge_cup_edge_distance"]
        face = "back" if target["faces"]["front_is"] == "exterior" else "front"
        for h in heights:
            ops.add(target, "hinge-cup", face, "blind_hole", (cx, h), [rules["hinge_cup_diameter"]],
                    rules["hinge_cup_depth"])
        edge = _world_of(target, (0 if hinge_at_x_min else x, y // 2, 0))
        if folding and index == 2:
            # The hinge between the two doors has its own pattern in door 1, which no rule covers yet. Say so.
            issues.append({"code": "HARDWARE_DRILLING_UNDEFINED", "subject": f"{target['part_id'].rsplit('/', 1)[0]}/folding-hinges",
                           "roles": ["door-1"]})
            break
        side = min(sides, key=lambda s: _distance(_box(s), edge), default=None)
        if side is None or _distance(_box(side), edge) > 25_000:
            issues.append({"code": "HINGE_PLATE_TARGET_MISSING", "subject": target["part_id"]})
        else:
            for h in heights:
                z = _world_of(target, (cx, h, 0))[2]
                setback, spacing = rules["hinge_plate_setback"], rules["hinge_plate_spacing"]
                half = spacing // 2
                holes = ([(z - half, setback), (z + spacing - half, setback)] if rules["hinge_plate"] == "cross"
                         else [(z, setback), (z, setback + spacing)])
                for height, back in holes:
                    _side_hole(ops, side, "hinge-plate", height, back, rules["hinge_plate_diameter"],
                               rules["hinge_plate_depth"])
        index += 1


def _slides(rows, rules, ops):
    by_role = {r["role"]: r for r in rows}
    index = 1
    while f"drawer-{index}-left" in by_role:
        for hand, side_role in (("left", "side-L"), ("right", "side-R")):
            wall, side = by_role.get(f"drawer-{index}-{hand}"), by_role.get(side_role)
            if wall is None or side is None:
                continue
            z = min(_box(wall)[2]) + rules["slide_height_offset"]
            lx = (z - wall["origin"][2]) * wall["axes"][0][2]
            outer = "back" if wall["faces"]["front_is"] == "interior" else "front"
            for pos in rules["slide_positions"]:
                if pos > wall["finished"][1] - rules["slide_screw_diameter"]:
                    break
                side_y = _local(side, _world_of(wall, (lx, pos, 0)))[1]
                _side_hole(ops, side, "slide", z, side_y, rules["slide_screw_diameter"], rules["slide_screw_depth"])
                ops.add(wall, "slide", outer, "blind_hole", (lx, pos), [rules["slide_screw_diameter"]],
                        rules["slide_box_screw_depth"])
        index += 1


def _shelf_pins(rows, rules, ops):
    uprights = [r for r in rows if r["role"] in ("side-L", "side-R", "end-L") or r["role"].startswith("divider-")]
    if len(uprights) < 2:
        return
    for row in rows:
        if not row["role"].startswith("shelf-"):
            continue
        box = _box(row)
        z = box[2][0] - rules["shelf_pin_drop"]
        for side in uprights:
            # The shelf rests on the two uprights it reaches; a divider in between carries the shelves on both sides.
            across = _world_axis(side, 2)
            a, b = _box(side)[across], box[across]
            lo, hi = _box(side)[2]
            if max(a[0] - b[1], b[0] - a[1]) > 30_000 or not lo < z < hi:
                continue
            divider = side["role"].startswith("divider-")
            depth = min(rules["shelf_pin_depth"], side["finished"][2] // 2 - 1_000) if divider else rules["shelf_pin_depth"]
            middle = [sum(v) // 2 for v in box]
            face = "front" if _local(side, middle)[2] > 0 else "back"
            # Opposite plan corners of the shelf project onto the side's depth axis in any quarter turn.
            ys = sorted(_local(side, (box[0][j], box[1][j], box[2][0]))[1] for j in (0, 1))
            ys = [max(ys[0], 0), min(ys[1], side["finished"][1])]
            for y in (ys[0] + rules["shelf_pin_setback"], ys[1] - rules["shelf_pin_setback"]):
                lx = (z - side["origin"][2]) * side["axes"][0][2]
                ops.add(side, "shelf-pin", face, "blind_hole", (lx, y), [rules["shelf_pin_diameter"]], depth)


def generate(rows, rules, source, hinge_count):
    """Generate operations for one cabinet's make boards. Returns (ops by part id, joint records, issues)."""
    rows = [r for r in rows if r["classification"] == "make"]
    ops, joints, issues = _Ops(source), [], []
    # Doors and drawer fronts move; they touch the carcass but are never joined to it.
    fixed = [r for r in rows if not MOVING.match(r["role"])]
    for a, b, k, plane, overlap in _contacts(fixed):
        a_axis, b_axis = _local_axis(a, k), _local_axis(b, k)
        if a_axis == 2 and b_axis != 2:
            _joint(a, b, k, plane, overlap, rules, ops, joints, issues)
        elif b_axis == 2 and a_axis != 2:
            _joint(b, a, k, plane, overlap, rules, ops, joints, issues)
    _hinges(rows, rules, hinge_count, ops, issues)
    _slides(rows, rules, ops)
    _shelf_pins(rows, rules, ops)
    return ops.by_part, joints, issues
