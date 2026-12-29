"""Run every step from a project to a file. The space is kept, so a change of words or places does not make it again."""
from __future__ import annotations

from dataclasses import fields
import json
import time
from zipfile import BadZipFile

import numpy as np

from ...domain import DesignError, digest
from ..device import on_gpu
from . import pack, places
from .story import unsupported

DAY, EVENING = [1., 1., 1.], [.035, .7, 1.45]


def say(text):
    print(text, flush=True)


def moods(light):
    """Day as designed. Evening keeps a trace of sky and turns the lamps up until the room is comfortable."""
    pages, measured = light
    level = [float(np.median(pages[c][0][measured].mean(axis=1))) if c in pages and measured.any() else 0. for c in pack.CHANNELS]
    lamps = level[1] * EVENING[1] + level[2] * EVENING[2]
    if lamps <= 1e-3 * max(sum(level), 1e-9):
        return [{"id": "day", "levels": DAY}]           # no lamps, no evening
    want = .55 * sum(level)
    k = float(np.clip((want - level[0] * EVENING[0]) / lamps, 1, 6))
    return [{"id": "day", "levels": DAY}, {"id": "evening", "levels": [EVENING[0], EVENING[1] * k, EVENING[2] * k]}]


def even_out(space, light):
    """A design's lamps have no balance of their own yet. Let daylight lead and the ceiling follow."""
    pages, measured = light
    share = {"daylight": .55, "ceiling": .35, "cabinet": .10}
    level = {c: float(np.mean(np.minimum(p[0][measured].mean(axis=1), 20))) for c, p in pages.items()}
    total = sum(level.values())
    for c, (page, corner) in list(pages.items()):
        if level[c] <= 1e-6 * max(total, 1e-9):
            del pages[c]
            space.source.gains[c] = 0.
            continue
        k = float(np.clip(share[c] * total / level[c], .05, 20))
        if c == "cabinet":
            k = float(np.clip(k, .2, 4))
        space.source.gains[c] *= k
        pages[c] = page * np.float32(k), corner * np.float32(k)


def _keep(path, seen, charts, light, spots, reflections, gains):
    """Plain arrays only, so reading the file back can never run anything. One per project is enough."""
    from .charts import Charts
    for old in path.parent.glob("tour-*.npz"):
        old.unlink(missing_ok=True)
    pages, measured = light
    rows = {f"c_{f.name}": np.asarray(getattr(charts, f.name)) for f in fields(Charts)}
    rows |= {f"p_{c}": page.astype(np.float16) for c, (page, _) in pages.items()} | {f"v_{c}": v for c, (_, v) in pages.items()}
    rows |= {f"r_{c}": v.astype(np.float16) for c, v in reflections.items()}
    np.savez(path, soft=seen[2], measured=measured, spots=spots, gains=json.dumps(gains), **rows)


def _kept(path):
    from .charts import Charts
    try:
        with np.load(path, allow_pickle=False) as z:
            charts = Charts(**{f.name: z[f"c_{f.name}"] for f in fields(Charts)})
            charts.size, charts.texel = tuple(int(v) for v in charts.size), float(charts.texel)
            channels = [c for c in pack.CHANNELS if f"p_{c}" in z]
            light = {c: (z[f"p_{c}"].astype(np.float32), z[f"v_{c}"]) for c in channels}, z["measured"]
            return (None, None, z["soft"]), charts, light, z["spots"], {c: z[f"r_{c}"].astype(np.float32) for c in channels}, json.loads(str(z["gains"]))
    except (OSError, ValueError, KeyError, EOFError, BadZipFile):
        return None


def tour(space, story, saved, output, *, offer=None, cache=None, key=None, quality="standard", exposure=0., folder=False,
         check_facts=None):
    """Returns what the caller writes into its manifest."""
    from .seen import eyes, ground, visible
    started = time.perf_counter()
    say("progress floor")
    land = ground(space)
    if not land.reach.any():
        raise DesignError("There is no free floor to stand on. Save a scene at eye height, or add a room.")
    walk = light = None
    stored = cache / f"tour-{digest([key, quality, 2])[:20]}.npz" if cache is not None and key is not None else None
    if on_gpu():
        from .charts import lay
        from .light import bake, outside, probes
        if kept := _kept(stored) if stored else None:
            seen, charts, light, spots, reflections, space.source.gains = kept
        else:
            say("progress surfaces")
            seen = visible(space, land)
            charts = lay(space, *seen[:2], {"draft": .035}.get(quality, .02))
            light = bake(space, charts, eyes(land), quality, say)
            if space.source.exact_daylight:
                even_out(space, light)
            say("progress reflections")
            spots, reflections = probes(space, land)
            if stored:
                stored.parent.mkdir(parents=True, exist_ok=True)
                _keep(stored, seen, charts, light, spots, reflections, space.source.gains)
        times = moods(light)
    else:
        times = [{"id": "day", "levels": DAY}] + ([{"id": "evening", "levels": [.035, 1.4, 2.]}] if {"ceiling", "cabinet"} & set(space.source.channels()) else [])
    picked = places.choose(space, land, story, saved)
    stop, hold, pictures = places.photographs(space, picked, times, quality, exposure, say)
    say("progress packing")
    counts = {}
    if on_gpu():
        head, shapes, images, counts = pack.geometry(space, land, seen[2], charts, light, spots, reflections, outside(space))
        apart = bool(story["apart"] and space.whole.any())
        head.update(window=round(hold, 4), measure=bool(story["measure"]), decor=any(p["id"] == "decoration" for p in space.parts), stop=stop, offer=offer, apart=apart, moves=[[round(float(v), 4) for v in row] for row in pack.moves(space)] if apart else [],
                    parts=[[p["name"], p["size"]] for p in space.parts] if story["names"] else [])
        walk = head, shapes, images
    page = pack.write(output, story, picked, pictures, times, walk, folder=folder)
    issues = places.problems(space, picked, pictures, times[0]["id"])
    lengths, numbers = check_facts or ((), ())
    issues += [{"code": "number", "place": n, "detail": words} for n, words in unsupported(picked, lengths, numbers)]
    return {"walk": walk is not None, "places": [{"name": p["name"], "caption": p["caption"]} for p in picked], "issues": issues,
            "finishes": [t["label"] for t in space.targets] if walk else [], "names": bool(story["names"] and walk), "note": story["note"] if walk else "",
            "bytes": page.stat().st_size, "seconds": round(time.perf_counter() - started, 1), **counts}
