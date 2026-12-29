"""Optional set dressing. None of these objects enters the design or part list."""
from __future__ import annotations

import math
import random

from manifold3d import CrossSection, FillRule, Manifold
import numpy as np

from .solids import rounded_box

VESSELS = {
    "flask": [(0, 0), (.23, 0), (.24, .04), (.28, .09), (.32, .21), (.33, .36),
              (.30, .54), (.24, .65), (.12, .77), (.10, .83), (.10, .98), (.11, 1),
              (.075, 1), (.075, .83), (0, .73)],
    "pot": [(0, 0), (.32, 0), (.34, .04), (.43, .12), (.50, .29), (.52, .47),
            (.48, .63), (.39, .78), (.22, .88), (.21, .95), (.23, 1), (.19, 1), (.17, .92), (0, .81)],
    "bowl": [(0, 0), (.45, 0), (.46, .08), (.72, .15), (.96, .33), (1.15, .57), (1.27, .85),
             (1.31, .98), (1.30, 1), (1.25, 1), (1.14, .68), (.96, .41), (.70, .23), (0, .15)],
    "jar": [(0, 0), (.31, 0), (.34, .04), (.34, .73), (.32, .80), (.25, .87), (.25, .95),
            (.28, .97), (.28, 1), (0, 1)],
}


def vessel(scene, name, style, x, y, z, height):
    section = CrossSection([VESSELS[style]], FillRule.EvenOdd)
    scene.object(name, section.revolve(56).scale((height,) * 3).translate((x, y, z)))


def arrangement(scene, x, y, z, size):
    """Ceramic vase with sprays of olive leaves."""
    vessel(scene, "ceramic", "pot", x, y, z, .36 * size)
    rng = random.Random(74)
    for i in range(7):
        length = size * rng.uniform(.46, .68)
        angle = rng.uniform(-50, 50)
        turn = rng.uniform(-35, 35)
        origin = (x, y, z + .30 * size)

        def place(shape):
            return shape.rotate((0, angle, turn)).translate(origin)
        scene.object("walnut", place(Manifold.cylinder(length, .004 * size, .0015 * size, 8)))
        for j in range(8):
            side = (-1) ** j
            tilt = rng.uniform(34, 71) * side
            leaf = Manifold.sphere(1, 12).scale((.022 * size, .006 * size, .078 * size))
            leaf = leaf.translate([0, 0, .069 * size]).rotate([rng.uniform(-45, 45), tilt, rng.uniform(-50, 50)])
            scene.object("leaf" if (i + j) % 3 else "leaf-light",
                         place(leaf.translate([0, 0, length * (.28 + j * .10)])))


def dowel(scene, material, a, b, base, tip=None):
    """Tapered wooden rail between two measured points."""
    dx, dy, dz = np.subtract(b, a)
    tilt = math.degrees(math.atan2(math.hypot(dx, dy), dz))
    rotation = math.degrees(math.atan2(dy, dx))
    rod = Manifold.cylinder(math.dist(a, b), base, base if tip is None else tip, 32)
    scene.object(material, rod.rotate((0, tilt, rotation)).translate(a), smooth=False)


def stool(scene, x, y, turn):
    """A curved ash back, tapered frame and upholstered seat. Removable set dressing."""
    a = math.radians(turn)

    def at(u, v, z):
        return (x + u * math.cos(a) - v * math.sin(a), y + v * math.cos(a) + u * math.sin(a), z)

    for i in (-1, 1):
        for j in (-1, 1):
            dowel(scene, "walnut", at(.179 * i, .16 * j, .002), at(.147 * i, .138 * j, .60), .012, .022)
        dowel(scene, "walnut", at(.147 * i, -.138, .59), at(.167 * i, -.197, .792), .02, .011)
        dowel(scene, "walnut", at(.17 * i, -.153, .218), at(.17 * i, .153, .218), .011)
        dowel(scene, "brass" if i == 1 else "walnut",
              at(-.166, .15 * i, .245), at(.166, .15 * i, .245), .011)
    for material, w, d, z, t in (("walnut", .399, .356, .573, .039), ("linen", .416, .37, .608, .05)):
        shape = rounded_box((w, d, t), t * .44).translate((-.5 * w, -.5 * d, 0)).rotate((0, 0, turn)).translate((x, y, z))
        scene.object(material, shape, smooth=False)
    arc = np.linspace(-.22, .22, 24)
    path = [(u, .82 * u**2 - .235) for u in arc] + [(u, .82 * u**2 - .208) for u in arc[::-1]]
    back = CrossSection([path], FillRule.EvenOdd).extrude(.089)
    scene.object("walnut", back.rotate((0, 0, turn)).translate((x, y, .759)), smooth=False)


def display(scene, x, y, z, scale, variant):
    if variant == 0:
        for i, mat in enumerate(("graphite", "ivory", "taupe")):
            scene.box(mat, (x - .14 + i * .01, y - .08, z + i * .024), (.28, .16, .024), .002)
        vessel(scene, "ceramic", "bowl", x, y, z + .072, .062)
    elif variant == 1:
        for offset, name, s in ((-.09, "ink", .96), (.04, "taupe", .68), (.15, "ceramic", .44)):
            vessel(scene, name, "flask", x + offset, y, z, scale * s)
    elif variant == 2:
        for i in range(3):
            vessel(scene, "ceramic", "jar", x + i * .14 - .14, y, z, (.84 - .088 * i) * scale)
    elif variant == 3:
        vessel(scene, "clay", "pot", x - .08, y, z, scale * .79)
        vessel(scene, "ink", "bowl", x + .11, y, z, scale * .27)
    elif variant == 4:
        # Cloth-bound books with subtle foil bands on the spines.
        for i, name in enumerate(("ink", "taupe", "linen", "graphite", "taupe", "ivory")):
            length, height = .137 + .004 * (i % 2), scale * (1.11 - .048 * (i % 3))
            scene.box(name, (x - .09 + i * .031, y - length / 2, z), (.030, length, height), .002)
            scene.box("brass", (x - .088 + i * .031, y - length / 2 - .0002, z + height * .65), (.026, .0003, .004))
    elif variant == 5:
        vessel(scene, "taupe", "bowl", x, y, z, scale * .40)
        vessel(scene, "ceramic", "bowl", x, y, z + scale * .11, scale * .38)
    elif variant == 6:
        arrangement(scene, x, y, z, scale)
    else:
        for i, name in enumerate(("ceramic", "graphite")):
            vessel(scene, name, "pot", x + i * .18 - .09, y, z, scale * (.91 - .38 * i))


def display_on_shelf(scene, low, high, inward, headroom, index, variant):
    """Rotate the objects and their normals with the shelf so books face the opening."""
    dx, dy = inward[:2]
    axes = np.array([[dy, -dx, 0], [dx, dy, 0], [0, 0, 1]])
    width, depth, _ = np.abs(axes @ (high - low))
    if width < .56 or depth < .25:
        return False
    offset = (.14, -.12, .06, -.04, .21, 0, -.18)[index % 7] * max(0, width - .42)
    centre = (low + high) / 2
    centre[2] = high[2]
    before = {k: len(v) for k, v in scene.groups.items()}
    display(scene, offset, 0., 0., min(.235, headroom * .78), variant)
    for surface, shapes in scene.groups.items():
        for i in range(before.get(surface, 0), len(shapes)):
            pts, normals, uv = shapes[i]
            shapes[i] = (pts @ axes + centre, normals @ axes, uv)
    return True


def counter(scene, low, high, headroom, bounds, index):
    width, depth, _ = high - low
    x, y, z = (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, high[2]
    if depth >= .8 and width > 1.65 and .83 < z < 1.03 and low[1] < .10:
        arrangement(scene, x - .18, y, z, min(.63, headroom * .88))
        vessel(scene, "ink", "bowl", x + .29, y - .03, z, .093)
        # Only seat a deep island with unobstructed knee room.
        clear = all(a[2] > .86 or a[0] > x + .81 or b[0] < x - .81 or
                    a[1] > low[1] + .24 or b[1] < low[1] - .45
                    for a, b in bounds.values() if b[2] < z - .0001 or b[2] > z + .0001)
        if clear and low[2] > .82:
            stool(scene, x - .465, low[1] - .10, -9)
            stool(scene, x + .465, low[1] - .06, 7)
            scene.staging.append("counter stools × 2")
        return
    pos = low[0] + min(.41, width * .42)
    if index == 0:
        arrangement(scene, pos, y + .04, z, min(.52, headroom * .82))
    elif headroom >= .44 and width > 1.1 and depth > .44:
        # Two leaning boards with rounded shoulders and a drilled leather-loop hole.
        for j, timber in enumerate(("oak", "walnut")):
            w, h = .224 - j * .042, .311 - j * .066
            paddle = CrossSection.square((w - .05, h - .05)).offset(.025, circular_segments=32)
            handle = CrossSection.square((.029, .084)).offset(.011, circular_segments=32)
            paddle += handle.translate(((w - .079) / 2, h - .04))
            paddle -= CrossSection.circle(.008, 28).translate(((w - .05) / 2, h + .024))
            prop = paddle.extrude(.016).rotate((78, 0, 0))
            scene.object(timber, prop.translate((pos - .21 + j * .129, high[1] - .12 - .035 * j,
                                                  z + .025 * math.sin(math.radians(78)))), smooth=False)
        vessel(scene, "ceramic", "jar", pos + .19, y + .04, z, .185)
        vessel(scene, "taupe", "jar", pos + .045, y, z, .125)
    else:
        display(scene, pos, y, z, min(.215, headroom * .8), 2)
    if width > 1.35:
        vessel(scene, "walnut", "bowl", high[0] - .42, y, z, .107)
        for i in range(6):
            a = math.pi * i / 3
            scene.object("clay", Manifold.sphere(.04, 20).translate(
                (high[0] - .42 + .081 * math.cos(a), y + .081 * math.sin(a), z + .098)))
        scene.object("clay", Manifold.sphere(.042, 20).translate((high[0] - .42, y, z + .13)))


def timber_frame(scene, wall):
    """Exposed trusses above the entire cabinet envelope. Never obstruct a high-angle view."""
    w, _, h = scene.layout.span
    top, tie = scene.ceiling_height - .057, h + .225
    reach = w * .5 + .82
    for k in (-1, 1):
        x = k * reach
        scene.timber((x, wall - 9., top), (x, wall, top), .15, .114)
        scene.timber((x, wall - 9., tie - .079), (x, wall, tie - .079), .19, .178)
        scene.timber((x, wall - .20, 0), (x, wall - .20, tie - .155), .18, .18)
    for station in range(3):
        y = wall - .195 - station * 2.48
        scene.timber((-reach, y, tie), (reach, y, tie), .148, .14)
        scene.timber((0, y, tie + .085), (0, y, top), .115, .127)
        for k in (-1, 1):
            scene.timber((.03 * k, y, tie + .063), (1.02 * k, y, top + .022), .104, .108)
            scene.timber((k * reach, y, tie), (k * reach, y, top), .145, .176)
            scene.timber((k * (reach - .05), y, tie + .063), (k * (reach - 1), y, top + .022), .104, .108)
    scene.staging.append("exposed timber trusses")


def architecture(scene, wall):
    """Room details occupy the free wall, entirely outside the product's measured lateral extent."""
    width, _, h = scene.layout.span
    if h < 1.55 or width < 1.65:
        return
    ceiling = scene.ceiling_height
    side = -1 if scene.recipe["key"] == "left" else 1
    angle = scene.recipe.get("angle", scene.layout.angle())
    if abs(angle) > 12:
        side = -1 if angle > 0 else 1
    if scene.recipe["preset"] in {"daylight", "loft"}:
        # Recessed window with a slender frame and a separate garden plate beyond the glazing.
        offset = width * .5 + (.73 if scene.loft else .155)
        panel = min(2.28, .86 * ceiling)
        x = side * (offset + panel / 2)
        u0, u1 = ((.50, .02) if side == 1 else (.52, .98))
        scene.print(x, wall - .014, ceiling / 2, panel, ceiling, "garden", u0, u1)
        for k in (0, .58, 1):
            scene.box("ink", (side * (offset + k * panel) - .022, wall - .128, 0), (.044, .115, ceiling), .002)
        for z in (0, ceiling - .045):
            scene.box("ink", (x - panel / 2, wall - .123, z), (panel, .10, .045), .002)
        # Reflect a broad patch of daylight from the outdoor plate.
        scene.roles[f"area{len(scene.lights)}"] = "outside"
        scene.area([x, wall - .155, ceiling * .5], [0, 1, 0], (panel * .97, ceiling * .99),
                   1.6, [1., 1., 1.], .5, transparent=True)
        scene.staging.append("courtyard window")
    else:
        # Warm, vertically reeded screen and narrow concealed wall wash.
        x = side * (width * .5 + .245)
        for j in range(28):
            scene.box("walnut", (x + side * .042 * j - .016, wall - .048, 0), (.032, .047, ceiling),
                      .003, grain="z")
        scene.box("brass", (x - side * .048 - .005, wall - .06, 0), (.01, .06, ceiling), .002)
        scene.roles[f"area{len(scene.lights)}"] = "accent"
        scene.area([x - side * .07, wall - .045, ceiling / 2], [-side, 1, 0],
                   (.018, ceiling * .98), 52, [1., .58, .26], .5)
        scene.staging.append("reeded wall")
    x = -side * (width * .5 + min(.46, width * .105))
    z = min(1.55, h * .64)
    size = min(.42, width * .096)
    scene.box("walnut", (x - size * .58, wall - .036, z - size * .705), (size * 1.16, .036, size * 1.41), .003)
    scene.box("white", (x - size * .55, wall - .037, z - size * .675), (size * 1.10, .003, size * 1.35))
    scene.print(x, wall - .038, z, size, size * 1.25)
    scene.staging.append("framed print")


def decorate(scene, depth, surfaces=True):
    layout = scene.layout
    architecture(scene, depth)
    if not surfaces:          # the person placed their own decor, so do not add more on the shelves
        return
    before = {surface: len(shapes) for surface, shapes in scene.groups.items()}
    # Place objects only on flat, uninterrupted surfaces with known headroom.
    bounds = {r["part_id"]: layout.bounds([r]) for r in layout.rows}
    count = shelves = 0
    counters = int(any(b[0] - a[0] > 1.65 and b[1] - a[1] >= .8 and .83 < b[2] < 1.03
                       and a[1] < .10 for a, b in bounds.values()))
    exhibits = (1, 2, 3, 0, 4, 5, 7, 6, 2, None, 0, 6, 4, 1, None, 3, 7, 5, 2, 6, 1, 4, 0)
    for rows in layout.modules.values():
        closed = any(r["role"].startswith(("door-", "drawer-")) for r in rows)
        glazed = any(r["material"] == "REF_GLASS_6" for r in rows)
        inward = next((np.asarray(r["axes"][1]) @ layout.axes.T for r in rows if r["role"] in ("side-L", "side-R")),
                      np.array([0, 1, 0]))
        for row in rows:
            if row.get("outline") or row["operation_ids"] or count >= 48:
                continue
            low, high = bounds[row["part_id"]]
            width, depth, thickness = high - low
            z = high[2]
            if thickness > .09 or max(width, depth) < .56 or min(width, depth) < .25 or z > 2.2:
                continue
            role = row["role"]
            headroom = min([a[2] - z for a, b in bounds.values()
                            if a[2] >= z - .00001 and a[0] < high[0] - .02 and b[0] > low[0] + .02
                            and b[1] > low[1] + .03 and a[1] < high[1] - .03] + [1.])
            if headroom < .18:
                continue
            if role in ("board", "top") and .45 < z < 1.32 and width >= .85 and depth > .37:
                counter(scene, low, high, headroom, bounds, counters)
                counters += 1
                count += 1
            elif (role == "bottom" or role.startswith("shelf-")) and (not closed or glazed):
                # Stagger the two sides of an aisle instead of repeating identical arrangements.
                variant = exhibits[(shelves + (8 if inward[0] < 0 else 0)) % len(exhibits)]
                shelves += 1
                if variant is None:
                    continue
                count += display_on_shelf(scene, low, high, inward, headroom, shelves, variant)
    if count:
        scene.staging.append(f"decor groups × {count}")
        # Keep the legs of stools and the tips of leaves that extend beyond the CAD silhouette.
        scene.props = [points for surface, shapes in scene.groups.items()
                       for points, _, _ in shapes[before.get(surface, 0):]]
