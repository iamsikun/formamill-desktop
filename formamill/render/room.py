"""Build the project's own room around the cabinets: walls with real openings, sky and sun outside, lamps inside."""
from __future__ import annotations

from collections import defaultdict
import math

import mitsuba as mi
import numpy as np

from ..staging import kelvin, sun_direction
from .materials import rgb
from .palette import TIMES

THICK = .12
BEHIND = 12.                             # metres of side wall, floor and ceiling behind the open front


def of(scene):
    """The room to photograph in, or None. A studio cut-out ignores it."""
    room = scene.visual.get("staging", {}).get("room")
    return room if room and scene.recipe["preset"] != "studio" and not scene.recipe["isolate"] else None


def size(scene, room):
    """(left, right, front, back, height) in scene metres. The room always clears the cabinets."""
    w, d, h = scene.layout.span
    back = d + .035
    width = max(room["width"] / 1e6, w + .02)
    slack = (width - w) / 2 - .005
    middle = float(np.clip(room.get("offset", 0) / 1e6, -slack, slack))
    return middle - width / 2, middle + width / 2, back - max(room["depth"] / 1e6, d + .8), back, max(room["height"] / 1e6, h + .02)


def _panels(length, height, openings):
    """Rectangles (along, up, wide, tall) that fill a wall around its openings."""
    at = 0.
    for row in sorted(openings, key=lambda r: r["at"]):
        a, wide, tall, sill = row["at"] / 1e6, row["size"][0] / 1e6, row["size"][1] / 1e6, row.get("sill", 0) / 1e6
        if a > at:
            yield at, 0., a - at, height
        if sill > 0:
            yield a, 0., wide, sill
        if sill + tall < height:
            yield a, sill + tall, wide, height - sill - tall
        at = a + wide
    if at < length:
        yield at, 0., length - at, height


def build(scene, room):
    left, right, front, back, height = size(scene, room)
    paint = scene.recipe["wall"]
    scene.ceiling_height = height
    # Floor and ceiling end at the side walls, or they would hide the sun and the ground outside.
    behind = THICK if scene.closed else BEHIND
    box = left - THICK, right + THICK, front - behind, back + THICK
    scene.plane(scene.recipe["floor"], 0, 40, box=box)
    scene.plane("plaster", height, 40, down=True, box=box)
    openings = room.get("openings", [])

    def place(wall, along, up, wide, tall, thick, inset=0.):
        """Corner and size of a slab in a wall. ``inset`` moves it out from the inner face."""
        if wall == "back":
            return (left + along, back + inset, up), (wide, thick, tall)
        y = back - along - wide
        return (left - thick - inset if wall == "left" else right + inset, y, up), (thick, wide, tall)

    for wall, length in (("back", right - left), ("left", back - front), ("right", back - front)):
        mine = [r for r in openings if r["wall"] == wall]
        main, scene.groups = scene.groups, defaultdict(list)
        for along, up, wide, tall in _panels(length, height, mine):
            scene.box(paint, *place(wall, along, up, wide, tall, THICK))
            if up == 0 and tall > .1:                    # skirting
                scene.box("white", *place(wall, along, .001, wide, .08, .012, -.012), .001)
        if wall != "back" and not scene.closed:          # behind the camera, so the sky does not pour in
            scene.box(paint, *place(wall, length, 0., BEHIND, height, THICK))
        for row in mine:
            at, wide, tall = row["at"] / 1e6, row["size"][0] / 1e6, row["size"][1] / 1e6
            sill = row.get("sill", 0) / 1e6
            if row["kind"] == "door":
                scene.box("walnut", *place(wall, at + .02, .004, wide - .04, tall - .02, .04, .03), .002)
            if row["kind"] != "opening":
                for a, u, w, t in ((at, sill, .05, tall), (at + wide - .05, sill, .05, tall),
                                   (at, sill + tall - .05, wide, .05), *(((at, sill, wide, .05),) if sill else ())):
                    scene.box("white", *place(wall, a, u, w, t, .07, .01), .002)
            if row["kind"] == "window":
                for k in range(1, max(1, round(wide / .9))):
                    scene.box("white", *place(wall, at + wide * k / max(1, round(wide / .9)) - .02, sill, .04, tall, .05, .02), .002)
        scene.walls[wall], scene.groups = scene.groups, main
    if scene.closed:
        _front(scene, paint, left, right, front, height)
        openings = [*openings, {"kind": "window"}]
    lights(scene, room, openings, (left, right, front, back, height))
    scene.staging.append("project room")


def _front(scene, paint, left, right, front, height):
    """The wall a visitor sees when they turn around: a wide window with a slim frame, so daylight reaches the cabinets."""
    main, scene.groups = scene.groups, defaultdict(list)
    wide, side = right - left, min(.6, .14 * (right - left))
    sill, top = .25, height - min(.3, .12 * height)
    y = front - THICK
    for x, z, w, h in ((left, 0, side, height), (right - side, 0, side, height), (left + side, 0, wide - 2 * side, sill),
                       (left + side, top, wide - 2 * side, height - top)):
        scene.box(paint, (x, y, z), (w, THICK, h))
    panes = max(1, round((wide - 2 * side) / 1.1))
    for k in range(panes + 1):
        scene.box("white", (left + side + (wide - 2 * side) * k / panes - .025, front - .06, sill), (.05, .05, top - sill), .002)
    for z in (sill, top - .05):
        scene.box("white", (left + side, front - .06, z), (wide - 2 * side, .05, .05), .002)
    scene.walls["front"], scene.groups = scene.groups, main
    # Ordinary downlights. A photo has the photographer's own soft light instead.
    columns, rows = max(2, round(wide / 1.3)), max(2, round(-front / 1.4))
    for i in range(columns):
        for j in range(rows):
            at = [left + wide * (i + .5) / columns, front - front * (j + .5) / rows - .2, height - .004]
            scene.ceiling[f"spot{len(scene.ceiling)}"] = {
                "type": "disk", "to_world": mi.ScalarTransform4f.translate(at) @ mi.ScalarTransform4f.rotate([1, 0, 0], 180)
                @ mi.ScalarTransform4f.scale(.048), "bsdf": {"type": "null"},
                "emitter": {"type": "area", "radiance": rgb([62., 54., 43.]), "sampling_weight": .6}}


def lights(scene, room, openings, extent):
    left, right, front, back, height = extent
    (key, tint), (fill, cool), outside, _ = TIMES.get(scene.recipe["light"], ((1, (1, 1, 1)), (1, (1, 1, 1)), 1, False))
    if any(r["kind"] != "door" for r in openings):
        from .skp_stage import sky
        scene.lights["sky"] = {"type": "envmap", "bitmap": mi.Bitmap(sky() * np.float32(4.5 * max(outside, .02)) * np.float32(cool)),
                               "to_world": mi.ScalarTransform4f().rotate([1, 0, 0], 90)}
        towards = sun_direction(room["sun"]) if "sun" in room else None
        if towards:
            low = min(1., towards[2] / .5)
            scene.lights["sun"] = {"type": "directional", "direction": [-float(v) for v in towards],
                                   "irradiance": rgb(np.array([1., .74 + .22 * low, .48 + .42 * low]) * 42 * low * outside)}
    if scene.closed:
        return
    # The photographer's own soft light comes from the open side of the room, so nobody has to build a perfect one.
    wide, middle = right - left, (left + right) / 2
    scene.area([middle, front + .02, height * .62], [0, 1, -.12], (wide * .96, height * .7),
               (1.5 if openings else 3.4) * max(fill, .2), np.multiply([1., .95, .88], tint if key < .9 else 1), 2., transparent=True)
    if not openings:
        scene.lights["sky"] = {"type": "constant", "radiance": rgb([.2, .21, .22]), "sampling_weight": 1.}


def _find(scene, key):
    """Bounds of a cabinet, board or decor item in scene metres."""
    if key in scene.layout.modules:
        return scene.layout.bounds(scene.layout.modules[key])
    if key in scene.layout.points:
        p = scene.layout.points[key]
        return p.min(axis=0), p.max(axis=0)
    parts = [e[0] for rows in scene.groups.values() for e in rows if scene.tags.get(id(e[0])) == key]
    if not parts:
        return None
    return np.min([p.min(axis=0) for p in parts], axis=0), np.max([p.max(axis=0) for p in parts], axis=0)


def _local(scene, point):
    return np.asarray(point, dtype=float) / 1e6 @ scene.layout.axes.T - scene.layout.origin


def fixtures(scene):
    """The project's own lamps. Each is a light a slider can dim."""
    from manifold3d import Manifold
    count = 0
    for key, row in sorted(scene.visual.get("staging", {}).get("lights", {}).items()):
        n = row.get("count", 1)
        along, span = np.array([1., 0, 0]), row.get("length", 1_000_000) / 1e6
        if "over" in row:
            found = _find(scene, row["over"])
            if found is None:
                scene.staging.append(f"light {key} skipped: {row['over']} is missing")
                continue
            low, high = found
            centre = (low + high) / 2
            axis = int(np.argmax((high - low)[:2]))
            along = np.eye(3)[axis]
            span = float((high - low)[axis]) * (n - 1) / n if n > 1 else float((high - low)[axis]) * .9
            centre[2] = high[2] + (row.get("drop", 700_000) / 1e6 if row["kind"] != "spot" else 0)
        else:
            centre = _local(scene, row["at"])
        if row["kind"] == "spot":
            centre[2] = scene.ceiling_height - .004
        colour, power = kelvin(row.get("kelvin", 3000)), row.get("strength", 100) / 100
        spots = [centre] if n == 1 or row["kind"] == "strip" else [centre + along * span * (k / (n - 1) - .5) for k in range(n)]
        for at in spots:
            name = f"area{len(scene.lights)}"
            scene.roles[name] = "lamps"
            count += 1
            if row["kind"] == "strip":
                scene.area(at, [0, 0, -1], (max(span, .02), .015) if along[0] else (.015, max(span, .02)), 90 * power, colour, .8)
            elif row["kind"] == "spot":
                scene.area(at, [0, 0, -1], (.09, .09), 95 * power, colour, .7)
            else:
                scene.lights[name] = {"type": "sphere", "center": at.tolist(), "radius": .055,
                                      "emitter": {"type": "area", "radiance": rgb(np.multiply(colour, 30 * power)), "sampling_weight": .8}}
                shade = Manifold.cylinder(.13, .12, .055, 40) - Manifold.cylinder(.128, .117, .052, 40).translate((0, 0, -.001))
                scene.object("brass", shade.translate((at[0], at[1], at[2] - .005)), smooth=False)
                scene.box("ink", (at[0] - .0025, at[1] - .0025, at[2] + .12), (.005, .005, max(.01, scene.ceiling_height - at[2] - .12)))
    if count:
        scene.staging.append(f"project lights × {count}")


def camera(scene, key, aspect):
    """A saved camera in the shape the engine uses."""
    row = scene.visual["staging"]["cameras"][key]
    if "look_at" in row:
        found = _find(scene, row["look_at"])
        if found is None:
            from ..domain import DesignError
            raise DesignError(f"Camera {key} looks at {row['look_at']}, which is not in this design.")
        low, high = found
        target, angle = (low + high) / 2, math.radians(row.get("angle", 20))
        distance = row.get("distance", 2_600_000) / 1e6
        reach = distance + float((high - low)[1]) / 2
        eye = np.array([target[0] + reach * math.sin(angle), target[1] - reach * math.cos(angle), row.get("height", 1_350_000) / 1e6])
    else:
        eye, target = _local(scene, row["eye"]), _local(scene, row["target"])
    ahead = (target - eye) / np.linalg.norm(target - eye)
    up = np.array([0., 0, 1]) if abs(ahead[2]) < .99 else np.array([0., 1, 0])
    # Keep verticals upright on a nearly level view, as an architectural lens does.
    fov = math.degrees(2 * math.atan(18 / row.get("lens_mm", 28) * min(1, aspect)))
    shift = 0.
    if abs(ahead[2]) < .35:
        level = np.array([ahead[0], ahead[1], 0]) / np.linalg.norm(ahead[:2])
        shift = -ahead[2] / np.linalg.norm(ahead[:2]) / (2 * math.tan(math.radians(fov) / 2) / aspect)
        ahead = level
    return {"type": "perspective", "eye": eye.tolist(), "look": (eye + ahead).tolist(), "target": target.tolist(),
            "up": up.tolist(), "clearance_refit": False, "position_m": scene.layout.to_world(eye),
            "target_m": scene.layout.to_world(target), "fov": fov, "shift": float(shift), "scale": 1.}


def open_sides(scene, eye):
    """Walls the camera stands behind. They are left out, as a film set would do."""
    room = of(scene)
    if room is None:
        return ()
    left, right, _, back, _ = size(scene, room)
    return tuple(w for w, out in (("left", eye[0] < left + .02), ("right", eye[0] > right - .02), ("back", eye[1] > back - .02)) if out)
