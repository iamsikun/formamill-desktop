"""Fit the actual displayed parts. Local +Y points into the dominant cabinet run."""
from __future__ import annotations

from collections import Counter
from itertools import product
import math

import numpy as np


def corners(row):
    return (np.asarray(row["origin"]) + np.asarray(list(product(*[(0, v) for v in row["finished"]]))) @
            np.asarray(row["axes"])) / 1e6


def intervals(lower, upper, ray):
    """Entry and exit distances for AABBs intersected by a ray from the origin."""
    divisor = np.where(np.abs(ray) < 1e-12, 1e-12, ray)
    a, b = lower / divisor, upper / divisor
    start = np.minimum(a, b).max(axis=1)
    end = np.maximum(a, b).min(axis=1)
    valid = (end >= start) & (end >= 0)
    return start[valid], end[valid]


class Layout:
    def __init__(self, rows, focus=None, isolate=False, canvas=None, aisle=None, legs=()):
        self.focus = focus
        self.canvas = canvas
        self.aisle = aisle
        self.framed = [r for r in rows if not focus or focus in (r["module_id"], r["part_id"])]
        if not self.framed:
            raise ValueError("Choose an existing module or part.")
        self.rows = self.framed if isolate else rows
        modules = {r["module_id"] for r in self.framed}
        directions = Counter()
        for r in rows:
            if r["module_id"] in modules and r["role"] == "side-L":
                directions[tuple(r["axes"][1])] += r["finished"][0]
        if not directions:
            for r in self.framed:
                if r["role"] == "board" and r["axes"][2][2] == 0:
                    directions[tuple(-n for n in r["axes"][2])] += r["finished"][1]
        dx, dy, _ = directions.most_common(1)[0][0] if directions else (0, 1, 0)
        opposed_x = (1, 0, 0) in directions and (-1, 0, 0) in directions
        opposed_y = (0, 1, 0) in directions and (0, -1, 0) in directions
        if not focus and opposed_x and not opposed_y and any(v[1] for v in directions):
            dx, dy = 0, 1 if directions[0, 1, 0] >= directions[0, -1, 0] else -1
        elif not focus and opposed_y and not opposed_x and any(v[0] for v in directions):
            dx, dy = 1 if directions[1, 0, 0] >= directions[-1, 0, 0] else -1, 0
        if aisle:
            dx, dy = aisle.direction
        if canvas:
            # Turn the *set* to face the eye, including side/rear views. The project stays in world space.
            direction = np.asarray(canvas["back"])[:2]
            if np.linalg.norm(direction) > 1e-5:
                index = np.argmax(abs(direction))
                normal = np.zeros(2, dtype=int)
                normal[index] = -np.sign(direction[index])
                dx, dy = normal
        self.axes = np.array([[dy, -dx, 0], [dx, dy, 0], [0, 0, 1]])
        world = {r["part_id"]: corners(r) @ self.axes.T for r in self.rows}
        points = np.vstack(list(world.values()))
        lo, hi = points.min(0), points.max(0)
        shown = {r["module_id"] for r in self.rows}
        for leg in legs:                 # a cabinet on legs stands on them, not on its lowest board
            if leg["module_id"] in shown:
                lo[2] = min(lo[2], leg["origin"][2] / 1e6)
        self.origin = np.array([(lo[0] + hi[0]) / 2, lo[1], lo[2]])
        self.span = hi - lo
        self.points = {k: v - self.origin for k, v in world.items()}
        self.modules = {}
        for row in self.rows:
            self.modules.setdefault(row["module_id"], []).append(row)
        self.corner = len(directions) > 1

    def bounds(self, rows):
        points = np.vstack([self.points[r["part_id"]] for r in rows])
        return points.min(0), points.max(0)

    def to_world(self, p):
        return ((p + self.origin) @ self.axes).tolist()

    def angle(self):
        if self.canvas:
            x, y, _ = self.axes @ self.canvas["back"]
            return math.degrees(math.atan2(x, -y)) if math.hypot(x, y) > 1e-5 else 0
        w, d, h = self.span
        if self.corner:
            return 0
        if w >= 1.4 * h and w > 2.4 and h >= 1.6:
            return 5
        return 19 if d < w else 26

    def detail(self, centre):
        """Prefer a furnished niche, then a counter edge, a shelf, or a door joint."""
        if len(self.framed) == 1:
            lo, hi = self.bounds(self.framed)
            if (hi - lo)[2] < .16 * min((hi - lo)[:2]):
                centre[2] = hi[2]
            else:
                centre[1] = lo[1]
            return centre, 0.
        inward = {r["module_id"]: self.axes @ r["axes"][1] for r in self.rows if r["role"] == "side-L"}
        opaque_doors = {key for key, rows in self.modules.items()
                        if any(r["role"].startswith("door-") for r in rows)
                        and not any(r["material"] == "REF_GLASS_6" for r in rows)}
        candidates = []
        for r in self.framed:
            lo, hi = self.bounds([r])
            target = (lo + hi) / 2
            direction = inward.get(r["module_id"], np.array([0, 1, 0]))
            target -= (hi - lo) * direction * .5
            role = r["role"]
            if role == "bottom" and lo[2] > .8 and not any(
                    b["role"].startswith("door-") for b in self.modules[r["module_id"]]):
                rank = 0
                target[2] += .05
            elif role == "board" and hi[2] - lo[2] < .12 and lo[2] > .4:
                rank = 1
            elif role.startswith("shelf-") and r["module_id"] not in opaque_doors:
                rank = 2
            elif role.startswith("door-") or (role.startswith("drawer-") and role.endswith("-front")):
                target[2] += min(.28, (hi[2] - lo[2]) * .38)
                rank = 3
            else:
                continue
            score = abs(target[0] - centre[0]) + .5 * abs(target[2] - centre[2]) + target[1]
            if self.aisle and direction[0]:
                middle = (self.axes @ self.aisle.entrance - self.origin)[1] + self.aisle.length / 2
                score = abs(target[1] - middle) + .5 * abs(target[2] - centre[2])
            yaw = math.degrees(math.atan2(-direction[0], direction[1]))
            candidates.append((rank, score, target, yaw))
        return min(candidates, key=lambda c: c[:2])[2:] if candidates else (centre, 0.)

    def detail_view(self, target, distance, angle, pitch, lift, fixed, yaw):
        """Keep the lens out of facing cabinets. Never remove blockers from the scene."""
        boxes = [self.bounds(rows) for rows in self.modules.values()]
        lower, upper = np.asarray(boxes).transpose(1, 0, 2) - target

        def trial(yaw):
            a, p = math.radians(yaw), math.radians(pitch)
            back = np.array([math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p)])
            up = np.cross(back, [math.cos(a), math.sin(a), 0.])
            # Slab intersection along the shifted centre ray, in metres of camera travel.
            ray = back + lift * up
            enter, leave = intervals(lower, upper, ray)
            # The target itself often lies on the edge of a shelf or inside a cabinet envelope.
            ahead = enter > .001
            limit = min(distance, float(enter[ahead].min(initial=np.inf)) - .055)
            if np.any((enter <= .001) & (leave > limit) & (leave > .025)):
                limit = 0.
            return limit, back, up

        best = trial(yaw + (-angle if yaw > 0 and not fixed else angle))
        if not fixed and best[0] < distance:
            for offset in (16, 8, 0, -8, -16, -32, 48, -48):
                alternate = trial(yaw + offset)
                if alternate[0] > best[0]:
                    best = alternate
                if best[0] >= distance:
                    break
        if best[0] > min(.16, distance * .35):
            return best
        # For a buried detail, keep the camera outside all panels. Actual occlusion remains visible.
        _, back, up = best
        nearest = np.where(back >= 0, upper, lower) @ back
        return max(distance, float(nearest.max()) + .06), back, up

    def focus_distance(self, target, ray, desired, near):
        """Find room for the camera between the framed subject and the nearest facing cabinets."""
        boxes = [self.bounds(rows) for rows in self.modules.values()]
        lower, upper = np.asarray(boxes).transpose(1, 0, 2) - target
        enter, leave = intervals(lower, upper, ray)
        # Preserve space in front of the entire subject. Skip gaps narrower than the lens clearance.
        start = near + .055
        for a, b in sorted(zip(enter, leave)):
            if a - .055 > start:
                return max(start, min(desired, a - .055))
            start = max(start, b + .055)
        return max(start, desired)


def camera(layout, recipe, view, aspect):
    """Perspective views use off-axis shift for parallel verticals, except the elevated study."""
    points = np.vstack([layout.points[r["part_id"]] for r in layout.framed])
    lo, hi = points.min(0), points.max(0)
    target = (lo + hi) / 2
    w, d, h = hi - lo
    flat = h < .16 * min(w, d)
    detail = view == "detail"
    elevated = view == "high" or (flat and view != "elevation")
    ortho = view == "elevation"
    if (not layout.canvas and recipe["preset"] == "loft" and recipe["decor"] and not layout.focus
            and not (detail or elevated or ortho) and w >= 1.65 and h > 1.6):
        target[2] += min(.28, h * .11)
    angle = 0 if ortho else recipe.get("angle", 32 if detail else layout.angle())
    pitch = (50 if flat else 31) if elevated else 0
    a, p = map(math.radians, (angle, pitch))
    right = np.array([math.cos(a), math.sin(a), 0.])
    back = np.array([math.sin(a) * math.cos(p), -math.cos(a) * math.cos(p), math.sin(p)])
    up = np.cross(back, right)
    if layout.canvas:
        # Reuse the CAD orientation (including roll) and projection. Refit to the selected aspect.
        back = layout.axes @ np.asarray(layout.canvas["back"], dtype=float)
        back /= np.linalg.norm(back)
        right = np.cross(layout.axes @ layout.canvas["up"], back)
        right /= np.linalg.norm(right)
        up = np.cross(back, right)
        ortho = layout.canvas["orthographic"]
        elevated = True  # Do not apply an extra automatic lens shift to the captured view.
    offset = points - target
    x, y, z = offset @ right, offset @ up, offset @ back
    # Use the horizontal focal length for landscapes and the vertical one for portraits.
    half_x = 18 / recipe["lens_mm"] * min(1, aspect)
    half_y = half_x / aspect
    shift = 0.
    reframed = False
    fill = .84 if recipe["preset"] == "studio" else .76 if recipe["decor"] else .80
    scale = max(np.abs(x).max(), aspect * np.abs(y).max()) / fill
    if view == "aisle":
        aisle = layout.aisle
        entrance = layout.axes @ aisle.entrance - layout.origin
        height = aisle.height - layout.origin[2]
        distance = aisle.length + .14
        target = np.array([entrance[0], entrance[1] + aisle.length, .49 * height])
        back, up = np.array([0., -1., 0.]), np.array([0., 0., 1.])
        # A level wide-angle lens, with a small shift. Include the back wall and the facing bays.
        half_x = min(1.18, max(.44, max(.57 * height * aspect, .67 * aisle.width) / distance))
        half_y = half_x / aspect
        shift = .055 * height / (2 * distance * half_y)
    elif ortho:
        distance = np.linalg.norm(layout.span) + 1
    elif detail:
        target, yaw = layout.detail(target)
        radius = min(.53, max(w, h, d) * .28)
        distance = radius / min(half_x, half_y * 1.5)
        shift = 0.19 if not elevated else 0
        distance, back, up = layout.detail_view(target, distance, angle, pitch, shift * 2 * half_y,
                                                "angle" in recipe, yaw)
    else:
        # Lift the camera to see worktops. With a vertical lens shift the sightline through
        # the centre pixel hits 'target', while the optical axis remains horizontal.
        lift = 0 if elevated else min(.26 * max(w, h), max(.08 * h, 1.44 - target[2]))
        distance = max(np.max(z + np.abs(x) / (half_x * fill)), np.max(z + np.abs(y) / (half_y * fill)))
        # Near edges see a slightly larger vertical displacement. Fit them too.
        for _ in range(6):
            needed = np.max(z + np.abs(y - lift * z / distance) / (half_y * fill))
            distance = max(distance, needed)
        if layout.focus and len(layout.framed) != len(layout.rows):
            slope = lift / distance
            clear = layout.focus_distance(target, back + up * slope, distance, np.max(z))
            if abs(clear - distance) > 1e-5:
                reframed = True
                distance = clear
                lift = distance * slope
                # Keep the perspective centred and refit the subject without cutting holes in the scene.
                fit = np.max(np.maximum(abs(x), aspect * abs(y - slope * z)) / ((distance - z) * fill))
                half_x = min(fit, 2.1 * min(1, aspect))
                half_y = half_x / aspect
        shift = lift / (2 * distance * half_y)
    eye = target + back * distance + up * (shift * 2 * distance * half_y)
    zoom = recipe["zoom"] / 100
    return {"type": "orthographic" if ortho else "perspective", "eye": eye.tolist(),
            "look": (eye - back).tolist(), "target": target.tolist(), "up": up.tolist(),
            "clearance_refit": reframed,
            "position_m": layout.to_world(eye), "target_m": layout.to_world(target),
            "fov": math.degrees(2 * math.atan(half_x / zoom)), "shift": shift * zoom, "scale": float(scale / zoom)}
