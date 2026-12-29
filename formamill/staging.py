"""The room, lights and cameras a project keeps for its photos, and the rules it must keep. Plain data, no renderer.

None of it is ever a board. A project that uses none of it keeps its revision. Lengths are micrometres. Light and camera
points are in project coordinates. The room is described from the viewer's side: its back wall stands behind the
cabinets, ``offset`` slides it sideways, and an opening's ``at`` runs from the left end of the back wall, or from the
back corner of a side wall.
"""
from __future__ import annotations

from collections import Counter
import math
import re

WALLS = ("back", "left", "right")
OPENINGS = ("window", "door", "opening")
LIGHTS = ("pendant", "spot", "strip")
FLOORS = ("planks", "parquet", "plain", "marble")
PAINTS = ("white", "ivory", "taupe", "graphite", "sage")
RULES = ("min_width", "max_width", "min_depth", "max_depth", "min_height", "max_height", "max_run", "max_budget")
KEYS = {"room", "lights", "cameras", "tour"}
SURFACES = ("fronts", "body", "counter")
METRE = 1_000_000
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class StagingError(ValueError):
    pass


def _need(condition, message):
    if not condition:
        raise StagingError(message)


def _int(value, low, high):
    return type(value) is int and low <= value <= high


def _real(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _point(value):
    return isinstance(value, list) and len(value) == 3 and all(_int(v, -100 * METRE, 100 * METRE) for v in value)


def check_room(room):
    _need(isinstance(room, dict) and {"width", "depth", "height"} <= set(room)
          <= {"width", "depth", "height", "offset", "floor", "walls", "openings", "sun"}, "A room needs a width, depth and height.")
    _need(_int(room["width"], METRE, 30 * METRE) and _int(room["depth"], METRE, 30 * METRE)
          and _int(room["height"], 2 * METRE, 8 * METRE), "Use a room 1 to 30 m wide and deep, and 2 to 8 m high.")
    _need(_int(room.get("offset", 0), -15 * METRE, 15 * METRE), "The sideways offset is too large.")
    _need(room.get("floor", "planks") in FLOORS and room.get("walls", "ivory") in PAINTS, "Choose a listed floor and wall.")
    openings = room.get("openings", [])
    _need(isinstance(openings, list) and len(openings) <= 12, "Use up to 12 windows and doors.")
    taken = {}
    for n, row in enumerate(openings, 1):
        where = f"Opening {n}"
        _need(isinstance(row, dict) and {"wall", "kind", "at", "size"} <= set(row) <= {"wall", "kind", "at", "size", "sill"}
              and row["wall"] in WALLS and row["kind"] in OPENINGS, f"{where}: give a wall, kind, position and size.")
        size = row["size"]
        _need(isinstance(size, list) and len(size) == 2 and all(_int(v, 200_000, 30 * METRE) for v in size), f"{where}: invalid size.")
        length = room["width" if row["wall"] == "back" else "depth"]
        _need(_int(row["at"], 0, length) and row["at"] + size[0] <= length, f"{where} does not fit its wall.")
        _need(_int(row.get("sill", 0), 0, room["height"]) and row.get("sill", 0) + size[1] <= room["height"],
              f"{where} is taller than the room.")
        for a, b in taken.setdefault(row["wall"], []):
            _need(row["at"] >= b or row["at"] + size[0] <= a, f"{where} overlaps another opening.")
        taken[row["wall"]].append((row["at"], row["at"] + size[0]))
    if "sun" in room:
        sun = room["sun"]
        _need(isinstance(sun, dict) and set(sun) == {"latitude", "month", "day", "hour", "facing"}
              and _real(sun["latitude"], -66, 66) and _int(sun["month"], 1, 12) and _int(sun["day"], 1, 31)
              and _real(sun["hour"], 0, 24) and _real(sun["facing"], 0, 360), "Give the latitude, date, solar hour and facing.")


def check_light(key, row):
    _need(isinstance(row, dict) and row.get("kind") in LIGHTS and set(row) <= {
        "kind", "at", "over", "drop", "count", "length", "kelvin", "strength"}, f"{key}: choose a pendant, spot or strip.")
    _need(("at" in row) != ("over" in row), f"{key}: give a position, or an object to hang over.")
    _need("at" not in row or _point(row["at"]), f"{key}: invalid position.")
    _need("over" not in row or isinstance(row["over"], str) and 0 < len(row["over"]) <= 96, f"{key}: invalid object.")
    _need(_int(row.get("count", 1), 1, 12) and _int(row.get("kelvin", 3000), 1800, 8000)
          and _int(row.get("strength", 100), 1, 400) and _int(row.get("drop", 700_000), 100_000, 4 * METRE)
          and _int(row.get("length", METRE), 100_000, 12 * METRE), f"{key}: a light setting is out of range.")


def check_camera(key, row):
    _need(isinstance(row, dict) and set(row) <= {"eye", "target", "look_at", "angle", "height", "distance", "lens_mm"},
          f"{key}: unexpected camera setting.")
    placed = _point(row.get("eye")) and _point(row.get("target")) and row["eye"] != row["target"]
    _need(placed != ("look_at" in row), f"{key}: give an eye and a target, or an object to look at.")
    _need("look_at" not in row or isinstance(row["look_at"], str) and 0 < len(row["look_at"]) <= 160, f"{key}: invalid object.")
    _need(_real(row.get("angle", 0), -90, 90) and _int(row.get("height", 1_350_000), 100_000, 6 * METRE)
          and _int(row.get("distance", 2 * METRE), 200_000, 20 * METRE) and _int(row.get("lens_mm", 28), 14, 100),
          f"{key}: a camera setting is out of range.")


def check_tour(tour, cameras):
    """Where a customer's tour stops, in order, and what is said there. Every stop is a saved camera."""
    _need(isinstance(tour, dict) and set(tour) <= {"title", "places", "finishes"}, "Invalid tour.")
    _need(isinstance(tour.get("title", ""), str) and len(tour.get("title", "")) <= 80, "Use a tour title of up to 80 characters.")
    places, finishes = tour.get("places", []), tour.get("finishes", [])
    _need(isinstance(finishes, list) and len(set(map(str, finishes))) == len(finishes) and all(f in SURFACES for f in finishes),
          "A customer can change fronts, body or counter.")
    _need(isinstance(places, list) and len(places) <= 12, "Use up to 12 places in a tour.")
    seen = set()
    for row in places:
        _need(isinstance(row, dict) and "camera" in row and set(row) <= {"camera", "name", "caption"}, "A place needs a saved camera.")
        key = row["camera"]
        _need(isinstance(key, str) and key in cameras and key not in seen, f"{key}: use each saved camera once.")
        _need(isinstance(row.get("name", ""), str) and len(row.get("name", "")) <= 60
              and isinstance(row.get("caption", ""), str) and len(row.get("caption", "")) <= 240, f"{key}: the words are too long.")
        seen.add(key)


def check_staging(p):
    staging = p.get("staging", {})
    _need(isinstance(staging, dict) and set(staging) <= KEYS, "Invalid photo set.")
    if "room" in staging:
        check_room(staging["room"])
    for name, check, limit in (("lights", check_light, 24), ("cameras", check_camera, 24)):
        rows = staging.get(name, {})
        _need(isinstance(rows, dict) and len(rows) <= limit, f"Use up to {limit} {name}.")
        for key, row in rows.items():
            _need(isinstance(key, str) and ID.match(key), f"Invalid ID: {key!r}")
            check(key, row)
    if "tour" in staging:
        check_tour(staging["tour"], staging.get("cameras", {}))
    rules = p.get("limits", {})
    _need(isinstance(rules, dict) and len(rules) <= 24, "Use up to 24 project rules.")
    for key, row in rules.items():
        _need(isinstance(key, str) and ID.match(key) and isinstance(row, dict) and row.get("rule") in RULES
              and set(row) <= {"rule", "value", "target"} and _int(row.get("value"), 1, 10**12), f"{key}: invalid rule.")
        _need(("target" in row) != (row["rule"] in ("max_run", "max_budget")), f"{key}: this rule needs "
              + ("no cabinet." if "target" in row else "a cabinet."))


def broken_rules(p, compiled):
    """The project's own rules that the current design does not keep. Reported, and never part of the cut list."""
    issues = []
    for key, row in sorted(p.get("limits", {}).items()):
        rule, limit, subject = row["rule"], row["value"], row.get("target", p["id"])
        if rule == "max_budget":
            from .quotation import estimate
            value = float(estimate(compiled, p.get("quote_rates"))["priced_subtotal_php"]) * 1000
        elif rule == "max_run":
            ends = [r["origin"][0] + sum(min(0, a[0] * f) for a, f in zip(r["axes"], r["finished"])) for r in compiled["parts"]]
            far = [r["origin"][0] + sum(max(0, a[0] * f) for a, f in zip(r["axes"], r["finished"])) for r in compiled["parts"]]
            value = max(far, default=0) - min(ends, default=0)
        elif subject not in p["instances"]:
            continue                                     # the cabinet was deleted, so there is nothing to measure
        else:
            value = p["definitions"][p["instances"][subject]["definition"]][rule[4:]]
        if value < limit if rule.startswith("min_") else value > limit:
            issues.append({"code": "PROJECT_RULE_BROKEN", "subject": subject, "rule": key, "severity": "error"})
    return issues


def facing(rows, modules, focus=None):
    """The horizontal direction from the front of a design to its back wall, and whether its runs face more than one way."""
    directions, ends = Counter(), {r["module_id"] for r in rows if r["role"] == "side-L"}
    for r in rows:
        # An L-shaped corner has no left side, so its right side says where the back is.
        if r["module_id"] in modules and (r["role"] == "side-L" or r["role"] == "side-R" and r["module_id"] not in ends):
            directions[tuple(r["axes"][1])] += r["finished"][0]
    if not directions:
        for r in rows:
            if (not focus or focus in (r["module_id"], r["part_id"])) and r["role"] == "board" and r["axes"][2][2] == 0:
                directions[tuple(-n for n in r["axes"][2])] += r["finished"][1]
    dx, dy, _ = directions.most_common(1)[0][0] if directions else (0, 1, 0)
    opposed_x = (1, 0, 0) in directions and (-1, 0, 0) in directions
    opposed_y = (0, 1, 0) in directions and (0, -1, 0) in directions
    if not focus and opposed_x and not opposed_y and any(v[1] for v in directions):
        dx, dy = 0, 1 if directions[0, 1, 0] >= directions[0, -1, 0] else -1
    elif not focus and opposed_y and not opposed_x and any(v[0] for v in directions):
        dx, dy = 1 if directions[1, 0, 0] >= directions[-1, 0, 0] else -1, 0
    return dx, dy, len(directions) > 1


def wall_fit(p, compiled):
    """Whether the cabinets fit the room they are drawn in, with the room placed exactly as the photos place it."""
    room = p["staging"]["room"]
    rows = [r for r in compiled["parts"] if r["classification"] in ("make", "purchased")]
    if not rows:
        return []
    dx, dy, _ = facing(rows, {r["module_id"] for r in rows})
    boxes = {}
    for r in rows:
        corners = [[o + sum(r["axes"][i][k] * r["finished"][i] * (n >> i & 1) for i in range(3))
                    for k, o in enumerate(r["origin"])] for n in range(8)]
        points = [(dy * x - dx * y, dx * x + dy * y, z) for x, y, z in corners]
        low, high = [min(c) for c in zip(*points)], [max(c) for c in zip(*points)]
        a, b = boxes.get(r["module_id"], (low, high))
        boxes[r["module_id"]] = [min(v) for v in zip(a, low)], [max(v) for v in zip(b, high)]
    low = [min(v) for v in zip(*(a for a, _ in boxes.values()))]
    high = [max(v) for v in zip(*(b for _, b in boxes.values()))]
    low[2] = min(low[2], 0)                              # wall cabinets alone still hang above the floor
    span = [b - a for a, b in zip(low, high)]
    issues = []

    def report(code, subject, detail, **more):
        issues.append({"code": code, "subject": subject, "severity": "warning", "detail": detail, **more})

    for axis, key, code in ((0, "width", "WALL_FIT_WIDTH"), (1, "depth", "WALL_FIT_DEPTH")):
        if span[axis] > room[key]:
            report(code, p["id"], f"The cabinets need {span[axis] / 1000:g} mm; the room has {room[key] / 1000:g} mm.")
    for iid, (_, top) in sorted(boxes.items()):
        if top[2] - low[2] > room["height"]:
            report("WALL_FIT_HEIGHT", iid, f"Its top is at {(top[2] - low[2]) / 1000:g} mm; the ceiling is at {room['height'] / 1000:g} mm.")
    if issues and any(row["code"] != "WALL_FIT_HEIGHT" for row in issues):
        return issues                                    # without a fit there is no place on the wall to compare
    slack = (room["width"] - span[0]) // 2
    left = (low[0] + high[0]) // 2 + max(-slack, min(slack, room.get("offset", 0))) - room["width"] // 2
    right, back = left + room["width"], high[1]
    for n, row in enumerate(room.get("openings", []), 1):
        wide, tall = row["size"]
        sill = low[2] + row.get("sill", 0)
        for iid, (a, b) in sorted(boxes.items()):
            if row["wall"] == "back":
                near, start, end = back - b[1], a[0] - left, b[0] - left
            else:
                near = a[0] - left if row["wall"] == "left" else right - b[0]
                start, end = back - b[1], back - a[1]
            if near < 100_000 and min(end, row["at"] + wide) > max(start, row["at"]) and min(b[2], sill + tall) > max(a[2], sill):
                report("WALL_OPENING_BLOCKED", iid, f"It covers {row['kind']} {n} in the {row['wall']} wall.", other=f"opening-{n}")
    return issues


def sun_direction(sun):
    """Unit vector towards the sun as (right, into the back wall, up), or None at night. Solar time, so no longitude."""
    day = sum((31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[:sun["month"] - 1]) + sun["day"]
    tilt = math.radians(-23.44 * math.cos(math.tau * (day + 10) / 365))
    latitude, turn = math.radians(sun["latitude"]), math.radians(15 * (sun["hour"] - 12))
    up = math.sin(latitude) * math.sin(tilt) + math.cos(latitude) * math.cos(tilt) * math.cos(turn)
    if up < .02:
        return None
    east = -math.cos(tilt) * math.sin(turn)
    north = math.cos(latitude) * math.sin(tilt) - math.sin(latitude) * math.cos(tilt) * math.cos(turn)
    # ``facing`` is the compass direction a person looks in when they face the back wall.
    f = math.radians(sun["facing"])
    return (east * math.cos(f) - north * math.sin(f), east * math.sin(f) + north * math.cos(f), up)


def kelvin(value):
    """Linear RGB of a warm or cool lamp, brightest channel 1. Close enough for 1800 to 8000 K."""
    t = value / 100
    red = 255 if t <= 66 else 329.7 * (t - 60) ** -.1332
    green = 99.47 * math.log(t) - 161.12 if t <= 66 else 288.12 * (t - 60) ** -.0755
    blue = 255 if t >= 66 else 0 if t <= 19 else 138.52 * math.log(t - 10) - 305.04
    rows = [max(0., min(255., c)) / 255 for c in (red, green, blue)]
    rows = [c / 12.92 if c < .04045 else ((c + .055) / 1.055) ** 2.4 for c in rows]
    return [c / max(rows) for c in rows]
