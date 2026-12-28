"""One HTML file to walk through. Light is path traced once and stored on the surfaces, so a phone only draws triangles.

Each board face is split into cells of about ten centimetres. The light arriving at each corner is measured by the same
renderer as the photos. Finishes stay as small pictures, multiplied by that light. Needs a graphics card to bake.
"""
from __future__ import annotations

from base64 import b64encode
from gzip import compress
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from ..domain import DesignError
from .palette import SURFACES, TEXTURES

VIEWER = Path(__file__).with_name("walk.html")
CELL = .11
MAX_TRIANGLES = 420_000
FAR = 9.                                 # metres of the set to keep around the product


def split(pos, normal, uv, longest=CELL, core=None):
    """Cut triangles until every edge is short enough to hold a smooth shadow. Away from ``core``, the box around the
    product, cells grow, and what lies far outside is dropped."""
    pos, normal, uv = (np.asarray(a, dtype=np.float32).reshape(-1, 3, a.shape[-1]) for a in (pos, normal, uv))
    owner, done = np.arange(len(pos)), []
    for _ in range(22):
        edge = np.linalg.norm(pos - np.roll(pos, -1, axis=1), axis=2)
        wanted = longest
        if core is not None:
            away = np.linalg.norm(np.maximum(0, np.maximum(core[0] - pos.max(axis=1), pos.min(axis=1) - core[1])), axis=1)
            keep = away < FAR
            pos, normal, uv, owner, edge, away = (v[keep] for v in (pos, normal, uv, owner, edge, away))
            wanted = longest * (1 + 1.6 * away)
        big = edge.max(axis=1) > wanted
        done.append((pos[~big], normal[~big], uv[~big], owner[~big]))
        if not big.any():
            break
        pos, normal, uv, owner, first = pos[big], normal[big], uv[big], owner[big], edge[big].argmax(axis=1)
        i = np.arange(len(pos))
        a, b, c = first, (first + 1) % 3, (first + 2) % 3
        halves = []
        for v in (pos, normal, uv):
            middle = (v[i, a] + v[i, b]) / 2
            halves.append(np.concatenate([np.stack([v[i, a], middle, v[i, c]], axis=1), np.stack([middle, v[i, b], v[i, c]], axis=1)]))
        pos, normal, uv = halves
        owner = np.concatenate([owner, owner])
    else:
        done.append((pos, normal, uv, owner))
    return [np.concatenate(v) for v in zip(*done)]


def calm(light, triangles, rounds=3):
    """Remove the grain that is left in stored light: pull in lone bright corners, then average along the surface."""
    a, b = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]).T
    a, b = np.concatenate([a, b]), np.concatenate([b, a])
    count = np.maximum(np.bincount(a, minlength=len(light)), 1)[:, None]

    def around(values):
        return np.stack([np.bincount(a, weights=values[b, k], minlength=len(light)) for k in range(3)], axis=1) / count

    light = np.minimum(light, 1.6 * around(light) + 1e-3)
    for _ in range(rounds):
        light = .4 * light + .6 * around(light)
    return light


def irradiance(scene, points, normals, spp=1024, batch=12_000_000):
    """Light arriving at each point from its whole hemisphere, divided by pi. One reflection of white paint gives this."""
    import drjit as dr
    import mitsuba as mi
    integrator = mi.load_dict({"type": "path", "max_depth": 8, "rr_depth": 4})
    n = len(points)
    total = np.zeros((n, 3), dtype=np.float64)
    step = max(1, min(spp, batch // n))
    p = mi.Point3f((points + normals * 2e-3).T.astype(np.float32))
    frame = mi.Frame3f(mi.Vector3f(normals.T.astype(np.float32)))
    for first in range(0, spp, step):
        sampler = mi.load_dict({"type": "independent"})
        sampler.seed(first + 7, n * step)
        index = dr.repeat(dr.arange(mi.UInt32, n), step)
        way = mi.warp.square_to_cosine_hemisphere(sampler.next_2d())
        local = dr.gather(mi.Frame3f, frame, index)
        ray = mi.RayDifferential3f(dr.gather(mi.Point3f, p, index), local.to_world(way))
        light, _, _ = integrator.sample(scene, sampler, ray)
        light = dr.select(dr.isfinite(light), dr.minimum(light, 25), 0)                    # a lamp seen by one lucky ray would leave a bright speck
        out = dr.zeros(mi.Color3f, n)
        dr.scatter_add(out, mi.Color3f(light), index)
        total += np.array(out).T.reshape(n, 3)
    return total / (int(np.ceil(spp / step)) * step)


def _data(array):
    return b64encode(compress(np.ascontiguousarray(array).tobytes(), 8, mtime=0)).decode()


def _picture(library, surface, edge=512):
    from .device import on_gpu                           # noqa: F401 (the library needs a chosen variant)
    colour = library.paint(surface)[0]
    if colour["type"] != "bitmap":
        c = np.clip(np.array(colour["value"], dtype=float), 0, 1)
        data = np.broadcast_to(c, (4, 4, 3))
    else:
        data = np.array(colour["bitmap"])[..., :3]
    shown = np.where(data < .0031308, 12.92 * data, 1.055 * np.maximum(data, 1e-9) ** (1 / 2.4) - .055)
    image = Image.fromarray((np.clip(shown, 0, 1) * 255 + .5).astype(np.uint8))
    if max(image.size) > edge:
        image = image.resize((edge, edge), Image.Resampling.LANCZOS)
    stream = io.BytesIO()
    image.save(stream, "WEBP", quality=80, method=4)
    return "data:image/webp;base64," + b64encode(stream.getvalue()).decode()


def export(compiled, spec, output, **images):
    from .board_stage import BoardStage
    from .device import on_gpu
    from .labels import LABELS
    if not on_gpu():
        raise DesignError("A walkthrough needs a graphics card to prepare its light. A living photo works on any computer.")
    zh = spec.get("language", "zh") != "en"
    stage = BoardStage(compiled, {**spec.get("settings", {}), "views": ["overview"]}, **images)
    source = stage.source
    print("progress light", flush=True)
    inside, walls = "interior", ()
    groups = [(surface, elements) for surface, elements in source.groups.items()]
    for own in source.walls.values():
        groups += list(own.items())
    w, d, h = stage.layout.span
    if stage.room is None:
        extent = -w / 2 - 3.2, w / 2 + 3.2, -4., d + .9 * max(w, h, d)
    else:
        from .room import size
        extent = size(source, stage.room)
    for key in ("floor", "ceiling"):
        if key in source.planes:                         # the set's floor is far larger than anybody walks
            surface, (pos, normal, uv) = source.planes[key]
            to_uv = np.linalg.lstsq(np.column_stack([pos[:, :2], np.ones(len(pos))]), uv, rcond=None)[0]
            near = np.column_stack([np.clip(pos[:, :2], [extent[0], extent[2]], [extent[1], extent[3]]), pos[:, 2]])
            groups.append((surface, [(near, normal, np.column_stack([near[:, :2], np.ones(len(near))]) @ to_uv)]))
    if stage.room is None:                                # end the set in straight edges
        low, high = np.array([extent[0], extent[2], -.1]), np.array([extent[1], extent[3], source.ceiling_height + .02])
        groups = [(s, [(np.clip(e[0], low, high), *e[1:]) if np.ptp(e[0], axis=0).max() > 9 else e for e in rows]) for s, rows in groups]
    if source.trusses:
        from .surfaces import Surface
        groups.append((Surface("beam"), source.trusses))
    core = np.array([-w / 2, 0, 0]), np.array([w / 2, d, h])
    parts, batches, vertices, cell = {"": 0}, [], [], CELL
    for attempt in range(4):                             # a very large kitchen gets a coarser grid, not a larger file
        batches, vertices, count = [], [], 0
        for surface, elements in groups:
            if surface.name == "glass":
                continue
            tags = [source.tags.get(id(e[0]), "") for e in elements]
            ends = np.cumsum([len(e[0]) // 3 for e in elements])
            pos, normal, uv, owner = split(*(np.concatenate([e[k] for e in elements]) for k in range(3)), cell, core)
            which = np.array([parts.setdefault(t, len(parts)) for t in tags])[np.searchsorted(ends, owner, side="right")]
            batches.append((surface, len(pos)))
            vertices.append((pos.reshape(-1, 3), normal.reshape(-1, 3), uv.reshape(-1, 2), np.repeat(which, 3)))
            count += len(pos)
        if count <= MAX_TRIANGLES:
            break
        cell *= 1.3
    pos, normal, uv, part = (np.concatenate(v) for v in zip(*vertices))
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = np.where(length > 1e-6, normal / np.maximum(length, 1e-6), [0, 0, 1])
    # Corners that share a place and a direction share their light, so there are no seams and far fewer points to trace.
    key = np.concatenate([np.rint(pos * 2000), np.rint(normal * 6)], axis=1).astype(np.int32)
    _, first, same = np.unique(key, axis=0, return_index=True, return_inverse=True)
    light = calm(irradiance(source.for_camera(inside, open_walls=walls), pos[first], normal[first]), same.reshape(-1, 3))
    # Nothing in a lit room is fully black. The page lifts this further while boards are apart and hidden places show.
    light = np.maximum(light, .06 * np.median(light, axis=0))[same.ravel()]
    print("progress packing", flush=True)
    # One vertex per different corner.
    record = np.concatenate([np.rint(pos * 4000), np.rint(normal * 100), np.rint(uv * 4000), part[:, None]], axis=1).astype(np.int64)
    batch = np.repeat(np.arange(len(batches)), [n * 3 for _, n in batches])
    _, keep, index = np.unique(np.concatenate([batch[:, None], record], axis=1), axis=0, return_index=True, return_inverse=True)
    index = index.ravel().astype(np.uint32)
    scale = float(np.abs(pos).max())
    tone = light[keep] * 2. ** stage.recipe["exposure"]
    top = float(np.percentile(tone, 99.7))
    offset = uv[keep] - np.floor(uv[keep].min(axis=0))
    layout, boxes = stage.layout, {}
    for name, number in parts.items():
        mine = pos[part == number]
        if name and len(mine):
            boxes[number] = (mine.min(axis=0), mine.max(axis=0))
    order = {n: k for k, n in enumerate(sorted(boxes, key=lambda n: (round(float(boxes[n][0][2]), 2), float(boxes[n][0][0]))))}
    middle = np.array([0, d / 2, h / 2])
    moves = np.zeros((len(parts), 4))
    for number, (low, high) in boxes.items():
        way = (low + high) / 2 - middle
        moves[number] = [*(way * [.55, .9, .5] + [0, -.35, .25]), order[number] / max(1, len(order))]
    names = [""] * len(parts)
    if spec.get("names", False):
        for name, number in parts.items():
            row = stage.rows.get(name)
            names[number] = name + (" · " + " × ".join(f"{v / 1000:g}" for v in row["finished"]) + " mm" if row else "")
    surfaces = [{"src": _picture(source.materials, s), "count": n * 3, "gloss": round(float(max(0, .5 - (s.roughness or SURFACES[s.name][1]))), 3),
                 "tile": s.name in TEXTURES or s.name == "sample"} for s, n in batches]
    glass = [e for s, e in groups if s.name == "glass"]
    panes = np.concatenate([e[0] for rows in glass for e in rows]) if glass else np.zeros((0, 3))
    if stage.room is not None:
        left, right, front, back, _ = extent
        bounds = [left + .3, front + .3, right - .3, back - .3]
    else:
        bounds = [-w / 2 - 2.4, -3., w / 2 + 2.4, d - .1]
    blocks = [[round(float(v), 3) for v in (*(b[0][:2] - .22), *(b[1][:2] + .22))] for b in (layout.bounds(rows) for rows in layout.modules.values())
              if b[0][2] < 1.2 and np.ptp(np.stack(b), axis=0).min() > .1]
    data = {"title": spec.get("title") or "FormaMill", "language": spec.get("language", "zh"), "tone": stage.recipe["tone"], "scale": scale,
            "light": top, "lift": [round(float(v), 4) for v in .3 * np.percentile(tone, 75, axis=0)], "surfaces": surfaces, "names": names, "bounds": [round(float(v), 3) for v in bounds], "blocks": blocks,
            "start": [0, round(float(max(bounds[1] + .2, -2.6)), 2)], "look": round(float(min(1.35, h * .6)), 2),
            "pos": _data(np.rint(pos[keep] / scale * 32767).astype("<i2")), "normal": _data(np.rint(normal[keep] * 127).astype("i1")),
            "uv": _data(np.asarray(offset, dtype="<f2")), "lit": _data((np.clip(tone / top, 0, 1) ** (1 / 2.2) * 255 + .5).astype("u1")),
            "part": _data(part[keep].astype("<u2")), "index": _data(index.astype("<u4")), "moves": _data(moves.astype("<f4")),
            "glass": _data(np.rint(panes / scale * 32767).astype("<i2"))}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    page = VIEWER.read_text(encoding="utf-8")
    (output / "walk.html").write_text(page.replace("/*DATA*/null", text), encoding="utf-8")
    return {"triangles": len(index) // 3, "vertices": len(keep), "cell_m": round(cell, 3), "names": bool(spec.get("names")),
            "label": LABELS["overview"][1 if zh else 0]}
