"""Choose where to stand, take the photos there, and check the result.

A place is good when it shows much that no earlier place showed. That needs no knowledge of what the things are.
"""
from __future__ import annotations

import numpy as np

from ..device import Aside, flat_colours, on_gpu, rays, trace, wants_colours
from ..tone import LUMA, to_bytes
from .seen import EYE
from .space import cast, dim, mesh
from .story import label

WIDE, TALL = 1.3, .78                                   # half width and height of a photo one metre away
GRID = 40, 24
MAX = 6
SIZES = {"draft": (1600, 960, 32), "standard": (4096, 2458, 48), "fine": (4096, 2458, 128)}
SIZES_CPU = {"draft": (960, 576, 6), "standard": (1600, 960, 16), "fine": (2048, 1230, 32)}


def _rays(eye, way):
    ahead = np.asarray(way) / np.linalg.norm(way)
    right = np.array([ahead[1], -ahead[0], 0]) / np.hypot(*ahead[:2])
    x, y = np.meshgrid((np.arange(GRID[0]) + .5) / GRID[0] * 2 - 1, 1 - (np.arange(GRID[1]) + .5) / GRID[1] * 2)
    d = (ahead + x[..., None] * right * WIDE + y[..., None] * np.cross(right, ahead) * TALL).reshape(-1, 3)
    return np.tile(eye, (len(d), 1)), d / np.linalg.norm(d, axis=1, keepdims=True)


def _level(eye, target, down=.2):
    """A direction to look, close to level so walls stay upright."""
    v = np.subtract(target, eye)
    flat = max(np.hypot(*v[:2]), 1e-6)
    return np.array([v[0] / flat, v[1] / flat, float(np.clip(v[2] / flat, -down, .12))])


def _inside(view, points):
    """Share of the points in the middle of the picture, which every screen shape shows."""
    ahead = np.asarray(view["way"]) / np.linalg.norm(view["way"])
    right = np.array([ahead[1], -ahead[0], 0]) / np.hypot(*ahead[:2])
    d = points - view["eye"]
    z = np.maximum(d @ ahead, 1e-6)
    return float(((d @ ahead > .1) & (np.abs(d @ right / z) < .95) & (np.abs(d @ np.cross(right, ahead) / z) < .68)).mean())


def _judge(space, scene, tri, views, room=1.):
    """What each view shows, as numbered bits of surface, and how much of it is blocked."""
    origin, way = (np.concatenate(v) for v in zip(*(_rays(v["eye"], v["way"]) for v in views)))
    t, prim = cast(scene, origin, way)
    n = GRID[0] * GRID[1]
    for i, view in enumerate(views):
        far, p = t[i * n:(i + 1) * n], prim[i * n:(i + 1) * n]
        hit = np.isfinite(far)
        at = origin[i * n:(i + 1) * n][hit] + way[i * n:(i + 1) * n][hit] * far[hit][:, None]
        src = tri[p[hit]]
        key = np.column_stack([np.floor(at / .4), space.front[src], space.part[src]]).astype(np.int64)
        rows, count = np.unique(key, axis=0, return_counts=True)
        view["shows"] = {tuple(r): (4. if r[4] else room) for r in rows[count > 1].tolist()}
        view["close"] = float((far < .7).mean())
        found, count = np.unique(space.part[src], return_counts=True)
        view["parts"] = dict(zip(found.tolist(), (count / n).tolist()))      # and how much of the picture each one fills


def _modules(space):
    """The parts of each cabinet, by the cabinet's name."""
    modules = {}
    for number, part in enumerate(space.parts):
        if "/" in part["id"]:
            modules.setdefault(part["id"].split("/")[0], []).append(number)
    return modules


def _missed(space, scene, tri, cells, picked, low):
    """One more place for each cabinet that no place shows yet, if there is somewhere to stand and see it."""
    for own in _modules(space).values():
        if len(picked) >= MAX:
            break
        if any(k in p["parts"] for p in picked for k in own):
            continue
        points = space.pos[np.unique(space.tri[np.isin(space.part, own)])]
        middle = (points.min(axis=0) + points.max(axis=0)) / 2
        away = np.hypot(*(cells - middle[:2]).T)
        near = np.flatnonzero((away > .7) & (away < 3.2))
        near = near[np.random.default_rng(5).permutation(len(near))[:48]]
        views = [{"eye": (eye := [*map(float, cells[k]), picked[0]["eye"][2]]), "way": _level(eye, middle, max(low, .6)),
                  "saved": ""} for k in near]
        if views:
            _judge(space, scene, tri, views)
            shown = lambda v: 0 if v["close"] > .4 else sum(v["parts"].get(k, 0) for k in own)          # noqa: E731
            best = max(views, key=shown)
            if shown(best) > .03:
                picked.append(best)


def choose(space, land, story, saved):
    """The tour's places in walking order. ``saved`` maps a camera ID or a scene number to its eye and target."""
    tri = np.flatnonzero(~space.glass)
    # In a design the cabinets are the subject, even low ones. A SketchUp file does not say what matters.
    own = np.isin(space.part, [n for n, p in enumerate(space.parts) if "/" in p["id"]])
    corners = space.pos[space.tri[own]].reshape(-1, 3) if own.any() else None
    low, room = (.42, .04) if own.any() else (.2, 1.)
    scene, cells = mesh(space.pos, space.tri[tri]), land.cells()
    stand = lambda e: [*map(float, cells[np.argmin(np.hypot(*(cells - e[:2]).T))]), land.base + EYE]     # noqa: E731
    asked = []
    for row in story["places"]:
        cam = row if "eye" in row else saved.get(row.get("camera", row.get("scene")))
        if cam is None:
            continue
        eye = stand(np.asarray(cam["eye"], float))
        asked.append({"eye": eye, "way": _level(eye, cam["target"], low) if np.hypot(*np.subtract(cam["target"], eye)[:2]) > .2 else _level(cam["eye"], cam["target"], low),
                      "name": row.get("name", ""), "caption": row.get("caption", ""), "saved": cam.get("name", ""),
                      "moved": float(np.hypot(*np.subtract(eye, cam["eye"])[:2]))})
    if asked:
        _judge(space, scene, tri, asked, room)
        picked = asked
    else:
        rng, views = np.random.default_rng(8), []
        inner = land.roomy(3).cells()
        inner = inner if len(inner) > 20 else land.roomy(1).cells() if len(land.roomy(1).cells()) else cells
        for page in space.starts:
            eye = stand(np.asarray(page["eye"], float))
            views.append({"eye": eye, "way": _level(eye, page["target"], low) if np.hypot(*np.subtract(page["target"], eye)[:2]) > .2
                          else _level(page["eye"], page["target"], low), "saved": page.get("name", ""), "bonus": 1.8 if page.get("saved") else 1.3})
        for x, y in inner[rng.permutation(len(inner))[:70 if on_gpu() else 24]]:
            for a in np.radians(np.arange(0, 360, 45) + rng.uniform(0, 45)):
                views.append({"eye": [float(x), float(y), land.base + EYE], "way": np.array([np.cos(a), np.sin(a), -.07]), "saved": "", "bonus": 1.})
            if own.any():                               # and straight at the furniture nearby
                near = np.argsort(np.hypot(*(corners[:, :2] - (x, y)).T))[:max(3, len(corners) // 4)]
                for aim in (corners.min(axis=0) + corners.max(axis=0)) / 2, corners[near].mean(axis=0):
                    if np.hypot(*(aim[:2] - (x, y))) > .5:
                        views.append({"eye": [float(x), float(y), land.base + EYE], "way": _level([x, y, land.base + EYE], aim, low), "saved": "", "bonus": 1.2})
        _judge(space, scene, tri, views, room)
        if own.any():                                   # whole cabinets before cut ones, and not the bare back of one
            most = max(len(v["parts"]) for v in views)
            for v in views:
                v["bonus"] *= (.25 + .75 * _inside(v, corners)) * min(1, 2.5 * len(v["parts"]) / most) ** 2
        known, picked, best = set(), [], None
        while len(picked) < MAX:
            def worth(v):
                near = any(np.hypot(*np.subtract(v["eye"], p["eye"])[:2]) < 1.2 and v["way"] @ p["way"] > .3 for p in picked)
                return 0 if near or v["close"] > .3 else (1 - 2 * v["close"]) * v["bonus"] * sum(w for k, w in v["shows"].items() if k not in known)
            top = max(views, key=worth)
            value = worth(top)
            best = value if best is None else best
            if picked and value < .16 * best or value <= 0:
                break
            picked.append(top)
            known |= top["shows"].keys()
        picked = picked or views[:1]
        _missed(space, scene, tri, cells, picked, low)
        # Walk to whatever is nearest next.
        order, rest = [picked[0]], picked[1:]
        while rest:
            order.append(rest.pop(int(np.argmin([np.hypot(*np.subtract(v["eye"], order[-1]["eye"])[:2]) for v in rest]))))
        picked = order
    for n, p in enumerate(picked, 1):
        p.update(name=label(p.get("name"), p.get("saved"), n, story["language"]), caption=p.get("caption", "").strip())
        p["way"] = [float(v) for v in p["way"]]
    return picked


def page(place):
    eye, way = np.asarray(place["eye"]), np.asarray(place["way"])
    return {"eye": eye.tolist(), "target": (eye + way * 5).tolist(), "up": [0, 0, 1], "fov": float(np.degrees(2 * np.arctan(TALL)))}


def photographs(space, picked, moods, quality="standard", exposure=0., say=lambda text: None):
    """(one brightness for the whole tour, how far the windows are held back, {(place, mood): picture as bytes}). One brightness, so rooms compare fairly."""
    from ..device import page_sensor
    from ..tone import meter
    w, h, spp = (SIZES if on_gpu() else SIZES_CPU)[quality]
    from .. import lens
    source, path = space.source, {"type": "path", "max_depth": 9, "rr_depth": 5, "hide_emitters": False}
    flat, small, pictures = source.flat() if wants_colours() else None, (320, 192), {}
    sky = next((v for v in source.lamps("daylight").values() if v["type"] == "envmap"), None) if space.window else None
    lit = {m["id"]: source.scene(source.channels(), levels=dict(zip(("daylight", "ceiling", "cabinet"), m["levels"]))) for m in moods}

    suns = {m["id"]: source.sunlit(m["levels"][0]) for m in moods}

    def shoot(make, place, mood, size, samples, fast=False):
        camera = page_sensor(page(place), *size)
        guide = flat_colours(flat, camera, 8 if on_gpu() else 2) if flat else None
        held = None if fast or not outdoors else outdoors[mood]
        if held and on_gpu() and not lens.seen(held, page_sensor(page(place), w // 4, h // 4)):
            held = None
        return make(lit[mood], camera, size, samples, path, fast=fast, colours=guide, sun=suns[mood], sky=held, hold=lambda _: keep[mood])[0]

    outdoors = {}
    stop = float(np.median([meter(np.maximum(shoot(trace, p, moods[0]["id"], small, 32 if on_gpu() else 6, True), 0), target=.26) for p in picked])) + exposure
    hold = lens.window(np.array(sky["bitmap"]) * source.gains["daylight"], stop) if sky else 1.
    keep = {m["id"]: min(1., hold / max(m["levels"][0], 1e-3)) for m in moods}      # held back only as far as it is too bright
    if sky:                                              # expose the window apart from the room, as the walk does
        outdoors = {m["id"]: lens.outside(source.shapes(glass=False), dim(sky, source.gains["daylight"] * m["levels"][0])) if m["levels"][0] > 0 and keep[m["id"]] < 1 else None for m in moods}
    total = len(picked) * len(moods)

    def keep_as(key):
        def then(pixels):
            pictures[key] = to_bytes(lens.glow(np.maximum(pixels, 0), stop), stop)
            say(f"progress photo {len(pictures)}/{total}")
        return then

    with Aside() as aside:
        for mood in moods:                              # one scene stays loaded while all places are taken
            for n, place in enumerate(picked):
                aside.do(shoot(rays, place, mood["id"], (w, h), spp), keep_as((n, mood["id"])))
    return stop, hold, pictures


def problems(space, picked, pictures, first_mood):
    """What a person should look at before sending: [{"code", "place"?, "detail"?}]."""
    rows, seen = [], set().union(*(p["parts"] for p in picked)) if picked else set()
    for n, p in enumerate(picked):
        if p["close"] > .45:
            rows.append({"code": "blocked", "place": n + 1})
        if p.get("moved", 0) > .8:
            rows.append({"code": "moved", "place": n + 1, "detail": f"{p['moved']:.1f} m"})
        image = pictures.get((n, first_mood))
        if image is not None:
            level = image[::8, ::8].astype(np.float32) @ LUMA
            if np.median(level) < 22:
                rows.append({"code": "dark", "place": n + 1})
            elif (level > 250).mean() > .25:
                rows.append({"code": "bright", "place": n + 1})
    for own in _modules(space).values():
        if not seen & set(own):
            rows.append({"code": "unseen", "detail": space.parts[own[0]]["name"]})
    return rows
