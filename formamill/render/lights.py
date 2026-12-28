"""Work out the light a SketchUp model leaves out. Every guess is listed, named and can be switched off.

Groups: ``daylight`` through the openings, ``ceiling`` downlights, ``cabinet`` strips under shelves and wall units,
``file`` for lights the author placed. Distances are metres.
"""
from __future__ import annotations

import numpy as np

GROUPS = ("daylight", "ceiling", "cabinet", "file")
WARM, NEUTRAL, SKY = (1., .80, .58), (1., .90, .78), (.93, 1., 1.09)
MAX_STRIPS, MAX_SPOTS = 260, 180


def bounds(scene, rows):
    """Low and high corner of each visible mesh."""
    low, high = np.empty((len(rows), 3)), np.empty((len(rows), 3))
    for i, r in enumerate(rows):
        start, _, count = scene.meshes[r][:3]
        points = scene.pos[start:start + count]
        low[i], high[i] = points.min(axis=0), points.max(axis=0)
    return low, high


def room(low, high, eyes):
    """The floor height and the box people stand in: what surrounds the saved cameras, without a far-off site plan."""
    tall = (high[:, 2] - low[:, 2] > .3) & (low[:, 2] < 1.5)
    base = float(np.percentile(low[tall, 2], 20)) if tall.any() else float(low[:, 2].min())
    a, b = low[:, :2].min(axis=0), high[:, :2].max(axis=0)
    if len(eyes):
        eyes = np.asarray(eyes)[:, :2]
        a, b = np.maximum(a, eyes.min(axis=0) - 9), np.minimum(b, eyes.max(axis=0) + 9)
    return base, a, b


def strips(scene, rows, low, high, base):
    """Long thin boards with room below: shelves, wall-unit bottoms, canopies."""
    size, seen, found = high - low, set(), []
    long, short = size[:, :2].max(axis=1), size[:, :2].min(axis=1)
    shelf = ((size[:, 2] > .004) & (size[:, 2] < .05) & (long > .45) & (long < 3.2) & (short > .14) & (short < .7)
             & (low[:, 2] > base + .45) & (low[:, 2] < base + 3))
    for i in np.flatnonzero(shelf & (scene.meshes[rows, 3] < 400)):
        centre = (low[i] + high[i]) / 2
        key = tuple(np.round(centre / .06).astype(int))
        if key in seen:
            continue
        seen.add(key)
        along = int(np.argmax(size[i, :2]))
        extent = [.012, .012]
        extent[along] = float(size[i, along] * .94)
        found.append({"at": [float(centre[0]), float(centre[1]), float(low[i, 2] - .004)], "size": extent})
    found.sort(key=lambda s: -max(s["size"]))
    return found[:MAX_STRIPS]


def showcases(scene, rows, low, high, centre, free):
    """Upright strips just inside the glass doors of a cabinet. A pane with nothing close behind it is a window."""
    size, found, seen = high - low, [], set()
    materials = scene.info["materials"]
    glass = np.array([scene.meshes[r, 4] >= 0 and materials[scene.meshes[r, 4]]["opacity"] < .95 for r in rows], dtype=bool)
    thin, wide = size[:, :2].min(axis=1), size[:, :2].max(axis=1)
    panes = np.flatnonzero(glass & (thin < .05) & (wide > .3) & (wide < 1.6) & (size[:, 2] > .4) & (size[:, 2] < 3))
    for i in panes:
        axis = int(np.argmin(size[i, :2]))
        middle = (low[i] + high[i]) / 2
        inward = np.zeros(3)
        inward[axis] = 1. if middle[axis] > centre[axis] else -1.
        if not free(middle[None] + inward * (size[i, axis] / 2 + .02), inward, .08)[0] < .9:
            continue
        for side in (-1, 1):
            at = middle + inward * (size[i, axis] / 2 + .025)
            at[1 - axis] += side * (wide[i] / 2 - .035)
            key = tuple(np.round(at / .05).astype(int))
            if key not in seen:
                seen.add(key)
                found.append({"at": at.tolist(), "size": [.012, float(size[i, 2] * .94)], "way": inward.tolist()})
    return found[:MAX_STRIPS]


def downlights(a, b, height, spacing=1.3):
    centre, half = (a + b) / 2, (b - a) / 2 - .35
    while True:
        counts = [max(1, int(2 * h / spacing) + 1) for h in half]
        if counts[0] * counts[1] <= MAX_SPOTS:
            break
        spacing *= 1.15
    grid = [centre[k] + (np.arange(counts[k]) - (counts[k] - 1) / 2) * spacing for k in (0, 1)]
    return [{"at": [float(x), float(y), height - .012], "size": [.09, .09]} for x in grid[0] for y in grid[1]]


UP = np.array([0., 0., 1.])


def rig(scene, rows, eyes, free):
    """``free(points, direction, skip)`` is the distance to the next surface, or infinity in the open."""
    low, high = bounds(scene, rows)
    base, a, b = room(low, high, eyes)
    probes = np.asarray(eyes, dtype=float) if len(eyes) else np.column_stack([
        *(np.random.default_rng(3).uniform(a, b, (48, 2)).T), np.full(48, base + 1.5)])
    above = free(probes, UP, .35)
    covered = np.isfinite(above)
    around = np.mean([np.isfinite(free(probes, np.array(way, dtype=float), .1))
                      for way in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))])
    # Furniture laid out without a building: give it a floor and open light, not a made-up ceiling.
    layout = not len(eyes) and covered.mean() < .5 and around < .7
    has_ceiling = covered.mean() > .5
    if has_ceiling:
        height = float(np.median((probes[:, 2] + above)[covered]))
    else:
        walls = high[(high[:, 2] - low[:, 2] > 1.6) & (high[:, 2] < base + 6), 2]
        height = max(base + 2.4, float(np.percentile(walls, 98)) + .04 if len(walls) else base + 2.8)
    return {
        "base": base, "ceiling": height, "box": [a.tolist(), b.tolist()], "layout": bool(layout),
        "add_ceiling": not has_ceiling and not layout, "add_floor": bool(layout),
        "ceiling_lights": [] if layout else downlights(a, b, height),
        "cabinet_lights": strips(scene, rows, low, high, base) + showcases(
            scene, rows, low, high, np.append((a + b) / 2, base + 1.5) if not len(eyes) else np.mean(eyes, axis=0), free),
        "file_lights": [{"at": row["position"], "name": row["name"]} for row in scene.info["lights"]],
    }


def describe(found):
    """One line per guess, for the window and the manifest."""
    rows = [{"id": "daylight", "count": 1, "source": "guess"},
            {"id": "ceiling", "count": len(found["ceiling_lights"]), "source": "guess"},
            {"id": "cabinet", "count": len(found["cabinet_lights"]), "source": "guess"},
            {"id": "file", "count": len(found["file_lights"]), "source": "file"}]
    rows += [{"id": "added" + key[3:], "count": 1, "source": "guess"} for key in ("add_ceiling", "add_floor") if found[key]]
    return [r for r in rows if r["count"]]
