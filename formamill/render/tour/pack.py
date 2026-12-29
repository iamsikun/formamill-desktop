"""Write a finished space, its photos and its story as one HTML file, or as a small folder for a web server."""
from __future__ import annotations

from base64 import b64encode
from gzip import compress
import html
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from ..tone import encode
from .seen import CELL

HERE = Path(__file__).parent
CHANNELS = ("daylight", "ceiling", "cabinet")
WORDS = {"en": {"day": "Day", "evening": "Evening", "hint": "Slide a picture sideways to look around.", "view": "Tour"},
         "zh": {"day": "白天", "evening": "傍晚", "hint": "左右滑动图片即可环视。", "view": "漫游"},
         "zh-Hant": {"day": "白天", "evening": "傍晚", "hint": "左右滑動圖片即可環視。", "view": "漫遊"}}


def webp(pixels, quality, **options):
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "WEBP", quality=quality, method=5, **options)
    return stream.getvalue()


def _bytes(light, scale):
    return (np.clip(light / scale, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)


def _wide(light, scale):
    """Pictures for reflections. Lamps are far brighter than a wall and must still shine, so bright values are pressed together."""
    k = np.maximum(light, 0) / scale
    return (np.clip(k / (1 + k), 0, .98) ** (1 / 2.2) * 255 + .5).astype(np.uint8)


def _join(pos, uv, normal, light, paint, part, grid):
    """Join corners of small things that are closer than ``grid``, and drop triangles that collapse."""
    if not len(pos):
        return (*(np.zeros((0, v.shape[-1])) for v in (pos, uv, normal, light)), np.zeros((0, 3), int), paint, part)
    q, way = np.rint(pos.reshape(-1, 3) / grid).astype(np.int64), np.rint(normal.reshape(-1, 3) * 1.2).astype(np.int64)
    own = np.column_stack([np.repeat(paint, 3), np.repeat(part, 3), q])
    _, same = np.unique(np.column_stack([own, way]), axis=0, return_inverse=True)
    same, (_, solo) = same.ravel(), np.unique(own, axis=0, return_inverse=True)
    count = np.bincount(same)

    def average(v):
        v = v.reshape(len(same), -1)
        return np.column_stack([np.bincount(same, v[:, k]) / count for k in range(v.shape[1])])

    t, w = same.reshape(-1, 3), solo.ravel().reshape(-1, 3)
    keep = (w[:, 0] != w[:, 1]) & (w[:, 1] != w[:, 2]) & (w[:, 0] != w[:, 2])
    t, w, paint, part = t[keep], np.sort(w[keep], axis=1), paint[keep], part[keep]
    _, one = np.unique(w, axis=0, return_index=True)
    return average(pos), average(uv), average(normal), average(light), t[one], paint[one], part[one]


class _Blobs:
    def __init__(self):
        self.rows, self.meta, self.size = [], {}, 0

    def put(self, name, data, kind=None):
        raw = data if kind is None else np.ascontiguousarray(data, kind).tobytes()
        self.meta[name] = [self.size, len(raw)]
        self.rows.append(raw + b"\0" * (-len(raw) % 4))
        self.size += len(self.rows[-1])


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)


def _picture(paint, metres, most=2048):
    """A file small enough for how large one picture is in the room."""
    image = np.clip(encode(paint.pixels), 0, 1)
    h, w = image.shape[:2]
    want = min(max(w, h), most, max(32, metres * (1100 if metres > .6 else 2200)))
    image = Image.fromarray((image * 255 + .5).astype(np.uint8))
    if paint.alpha is not None:
        image.putalpha(Image.fromarray((paint.alpha[..., 0] * 255).astype(np.uint8)))
    k = want / max(w, h)
    if k < 1:
        image = image.resize((max(4, round(w * k)), max(4, round(h * k))), Image.Resampling.LANCZOS)
    stream = io.BytesIO()
    image.save(stream, "WEBP", quality=82, method=5)
    return stream.getvalue()


def _glow(space):
    """Corners of every visible lamp, and which channel lights it."""
    corners, kinds = [], []
    square = np.array([[-1, -1, 0, 1], [1, -1, 0, 1], [1, 1, 0, 1], [-1, 1, 0, 1]], float)
    for kind, channel in enumerate(CHANNELS[1:], 1):
        for lamp in space.source.lamps(channel).values():
            if "to_world" in lamp and lamp["type"] in ("rectangle", "disk"):
                m = np.array(lamp["to_world"].matrix, float).reshape(4, 4)
                corners.append((square * [.886, .886, 1, 1] if lamp["type"] == "disk" else square) @ m.T[:, :3])
                kinds.append(kind)
            elif lamp["type"] == "sphere":               # a bulb, drawn as a small cube
                c, r = np.asarray(lamp["center"]), lamp["radius"] * .8
                for axis in range(3):
                    for side in (-1, 1):
                        u, v = np.eye(3)[(axis + 1) % 3], np.eye(3)[(axis + 2) % 3]
                        u = u * side
                        corners.append(np.array([c + r * (side * np.eye(3)[axis] + a * u + b * v) for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]))
                        kinds.append(kind)
    if not corners:
        return np.zeros((0, 4), np.float32), 0
    return np.column_stack([np.concatenate(corners), np.repeat(kinds, 4)]), len(kinds)


def geometry(space, land, soft, charts, light, spots, reflections, sky):
    """(numbers for the page, compressed-to-be shapes, pictures) for the walk."""
    blobs, (pages, measured) = _Blobs(), light
    channels = [c for c in CHANNELS if c in pages]
    scale = {c: max(float(np.percentile(pages[c][0][measured], 99.7)) if measured.any() else 0, float(np.percentile(pages[c][1], 99)) if len(pages[c][1]) else 0, 1e-4)
             for c in channels}
    pos, uv = space.pos[charts.tri].astype(float), space.uv[charts.tri].astype(float)
    low = np.full((charts.piece.max() + 1, 2), np.inf)
    for j in range(3):
        np.minimum.at(low, charts.piece, uv[:, j])
    uv -= np.floor(low)[charts.piece][:, None]
    big, sm = np.flatnonzero(charts.mapped), charts.small
    lit = np.concatenate([pages[c][1][charts.corner].reshape(-1, 3, 3) / scale[c] if c in pages else np.zeros((len(sm), 3, 3)) for c in CHANNELS], axis=2)
    sp, su, sn, sl, st, sm_paint, sm_part = _join(pos[sm], uv[sm], charts.normal[sm], lit, charts.paint[sm], charts.part[sm], .0002 if space.source.solids else .0022)
    glass, leaves = soft[space.glass[soft]], soft[~space.glass[soft]]
    gt = space.tri[glass]
    gp, _, gn, _, gi, g_paint, g_part = _join(space.pos[gt].astype(float), np.zeros((len(gt), 3, 2)), space.normal[gt].astype(float),
                                              np.zeros((len(gt), 3, 1)), space.front[glass], space.part[glass], .004)
    paints = np.unique(np.concatenate([charts.paint[big], sm_paint, space.front[leaves]]))
    corners = [pos.reshape(-1, 3)] + ([gp] if len(gp) else [])
    lo, hi = np.min([c.min(axis=0) for c in corners], axis=0), np.max([c.max(axis=0) for c in corners], axis=0)
    span = np.maximum(hi - lo, 1e-6)
    place = lambda p: np.rint((p - lo) / span * 65535).clip(0, 65535).astype(int)                    # noqa: E731
    w, h = charts.size
    # Leaves have no stored light of their own. They get a little less than the usual light of the room.
    shade = np.repeat([.6 * float(np.median(pages[c][0][measured].mean(axis=1))) / scale[c] if c in pages and measured.any() else 0. for c in CHANNELS], 3)
    rows, pictures, index, base, first = [], [], [], 0, 0
    columns = {k: [] for k in "pnuab"}
    for m in paints:
        parts, k = [], big[charts.paint[big] == m]
        if len(k):
            parts.append((pos[k].reshape(-1, 3), charts.normal[k].reshape(-1, 3), uv[k].reshape(-1, 2), charts.spot[k].reshape(-1, 2), None,
                          np.arange(3 * len(k)).reshape(-1, 3), np.repeat(charts.part[k], 3)))
        k = sm_paint == m
        if k.any():
            used, t = np.unique(st[k], return_inverse=True)
            own = np.zeros(len(sp), int)
            own[st[k].ravel()] = np.repeat(sm_part[k], 3)
            parts.append((sp[used], sn[used], su[used], None, sl[used], t.reshape(-1, 3), own[used]))
        k = leaves[space.front[leaves] == m]
        if len(k):
            f = space.tri[k].ravel()
            parts.append((space.pos[f].astype(float), space.normal[f].astype(float), space.uv[f].astype(float), None, np.tile(shade, (len(f), 1)),
                          np.arange(len(f)).reshape(-1, 3), np.repeat(space.part[k], 3)))
        all_uv = np.concatenate([p[2] for p in parts])
        a, b, start = all_uv.min(axis=0), np.maximum(all_uv.max(axis=0), all_uv.min(axis=0) + 1e-6), first
        wide = flat = 0.                                # how large one picture is in the room
        for p, _, u, _, _, t, _ in parts:
            wide += np.linalg.norm(np.cross(p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]), axis=1).sum()
            d, e = u[t[:, 1]] - u[t[:, 0]], u[t[:, 2]] - u[t[:, 0]]
            flat += abs(d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]).sum()
        for p, n, u, spot, corner, t, part in parts:
            on_page = spot is not None
            record = np.column_stack([
                place(p), part, np.rint(_unit(n) * 127).astype(int), np.rint((u - a) / (b - a) * 65535).astype(int),
                np.rint((spot + .5) / [w, h] * 65535).astype(int) if on_page else np.zeros((len(p), 2), int),
                np.zeros((len(p), 9), int) if on_page else np.rint(corner.clip(0, 1) ** (1 / 2.2) * 255).astype(int),
                np.full(len(p), 0 if on_page else 255)])
            one, same = np.unique(record, axis=0, return_inverse=True)
            same = same.ravel()[t]
            for key, cols in zip("pnuab", ((0, 4), (4, 7), (7, 9), (9, 11), (11, 21))):
                columns[key].append(one[:, cols[0]:cols[1]])
            index.append(same + base)
            base += len(one)
            first += same.size
        paint = space.paints[m]
        row = {"f": start, "n": first - start, "u": [*map(float, a), *map(float, b - a)], "s": [float(paint.rough), float(paint.metal), float(paint.specular)]}
        if paint.relief or paint.vary:
            row["b"] = [round(float(min(paint.relief, .004)), 6), round(float(paint.vary), 4)]
        if paint.pixels is not None:
            row["t"] = len(pictures)
            pictures.append(_picture(paint, float(np.sqrt(wide / max(flat, 1e-9)))))
            if paint.alpha is not None:
                row["cut"] = 1
        else:
            row["c"] = [float(v) for v in paint.color]
        if paint.target is not None:
            row["k"], row["m"] = paint.target + 1, float(paint.metres)
        rows.append(row)
    for key, kind, pad in (("p", "<u2", 0), ("n", "i1", 1), ("u", "<u2", 0), ("a", "<u2", 0), ("b", "u1", 2)):
        v = np.concatenate(columns[key])
        blobs.put(key, np.column_stack([v, np.zeros((len(v), pad), int)]), kind)
    blobs.put("i", np.concatenate(index), "<u4")
    clear = np.zeros(len(gp))
    owner = np.zeros(len(gp), int)
    if len(gi):
        tone = np.array([.62 + .38 * np.mean(space.paints[m].color) for m in g_paint])
        clear[gi.ravel()], owner[gi.ravel()] = np.repeat(tone, 3), np.repeat(g_part, 3)
    blobs.put("gp", np.column_stack([place(gp), owner]) if len(gp) else np.zeros((0, 4)), "<u2")
    blobs.put("gn", np.column_stack([np.rint(_unit(gn) * 127), np.rint(clear * 127)]) if len(gp) else np.zeros((0, 4)), "i1")
    blobs.put("gi", gi, "<u4")
    glow, lamps = _glow(space)
    blobs.put("lp", glow, "<f4")
    from ..edges import lines
    from .light import CAP, FINE, PROBE, octahedron
    edges = lines(space.rims, (np.array([*space.box[0], space.base]) - .3, np.array([*space.box[1], space.ceiling]) + .3))
    blobs.put("ep", np.column_stack([place(edges[:, :3]), place(edges[:, 3:6])]), "<u2")
    blobs.put("en", np.column_stack([np.rint(edges[:, 6:9] * 127), np.rint(edges[:, 12:] * 1e4), np.rint(edges[:, 9:12] * 127), np.zeros((len(edges), 1))]), "i1")
    shapes = blobs.size
    for c in channels:
        blobs.put("L" + c, webp(_bytes(pages[c][0], scale[c]), 95))
    ways, strength = octahedron(PROBE).astype(np.float32), {c: max(float(np.percentile(reflections[c], 98)), 1e-4) for c in channels}
    dots, sharp_ones = ways @ ways.T, np.concatenate([reflections[c] for c in channels])                 # (channel and spot, y, x, 3)
    seen, soft_steps = sharp_ones.reshape(len(sharp_ones), PROBE, FINE, PROBE, FINE, 3).mean(axis=(2, 4)), []
    table = seen.astype(np.float32).transpose(1, 2, 0, 3).reshape(PROBE * PROBE, -1)
    for sharp in (60., 14.):
        weight = np.exp(sharp * (dots - 1))
        weight[weight < 1e-9] = 0                       # Intel processors are a hundred times slower with numbers this close to zero
        weight /= weight.sum(axis=1, keepdims=True)
        soft_steps.append((weight @ table).reshape(PROBE, PROBE, -1, 3).transpose(2, 0, 1, 3))
    square = lambda v: np.concatenate([np.concatenate(v[i:i + 4], axis=1) for i in range(0, 16, 4)])      # noqa: E731
    for k, c in enumerate(channels):                    # 4 x 4 spots, sharp at the left, the two soft steps at the right
        own, a = slice(k * 16, (k + 1) * 16), PROBE * 4
        sheet = np.zeros((a * FINE, a * (FINE + 1), 3), np.float32)
        sheet[:, :a * FINE] = square(sharp_ones[own])
        for step, v in enumerate(soft_steps):
            sheet[step * a:(step + 1) * a, a * FINE:] = square(v[own])
        blobs.put("R" + c, webp(_wide(sheet, strength[c]), 90))
    bright = min(max(float(np.percentile(sky, 99.8)), 1e-4), CAP)
    blobs.put("sky", webp(_bytes(sky, bright), 90))
    surfaces = []
    known, spot = {}, anchors(space)
    for n, target in enumerate(space.targets):          # an exact wood or stone brings its own picture
        choices = []
        for choice in target["choices"]:
            row = {k: choice[k] for k in ("name", "paint", "stain", "swatch") if k in choice}
            if (paint := choice.get("material")) is not None:
                key = choice.get("key", id(paint))
                if paint.pixels is None:
                    row["paint"] = "#" + "".join(f"{int(v * 255 + .5):02x}" for v in np.clip(encode(np.asarray(paint.color)), 0, 1))
                else:
                    if key not in known:
                        known[key] = len(pictures)
                        pictures.append(_picture(paint, paint.metres, 2048 if "key" not in choice else 768))
                    row["t"], row["m"] = known[key], float(paint.metres)
                row["s"], row["b"] = [float(paint.rough), float(paint.metal), float(paint.specular)], [round(float(min(paint.relief, .004)), 6), round(float(paint.vary), 4)]
            choices.append(row)
        surfaces.append({"id": n, "label": target["label"], "swatch": target["swatch"], "choices": choices, **({"at": spot[n]} if n in spot else {})})
    for i, data in enumerate(pictures):
        blobs.put(f"t{i}", data)
    reach, (a, b) = land.reach, space.box
    head = {"lo": lo.tolist(), "span": span.tolist(), "rows": rows, "lamps": lamps, "light": [scale.get(c, 0) for c in CHANNELS],
            "edges": len(edges), "probe": [strength.get(c, 0) for c in CHANNELS], "sky": bright, "at": spots.tolist(), "page": [w, h],
            "room": [*map(float, a), float(space.base), *map(float, b), float(space.ceiling)], "surfaces": surfaces,
            "grid": {"w": reach.shape[1], "h": reach.shape[0], "x": land.x, "y": land.y, "c": CELL,
                     "bits": np.packbits(reach).tobytes().hex()}, "blobs": blobs.meta, "geo": shapes}
    total = sum((pages[c][0][measured].mean(axis=1) for c in channels), np.zeros(int(measured.sum())))
    head["lift"] = float(.3 * np.percentile(total, 75)) if len(total) else 0.
    data = b"".join(blobs.rows)
    return head, data[:shapes], data[shapes:], {"triangles": first // 3, "corners": base, "texel_mm": round(charts.texel * 1000)}


def anchors(space):
    """{changeable surface: [x, y, z, facing x, y, z]}, a spot worth a close look: large, and between knee and eye height."""
    owner = np.array([-1 if p.target is None else p.target for p in space.paints])[space.front]
    result = {}
    for n in range(len(space.targets)):
        tri = space.tri[(owner == n) & ~space.glass]
        if not len(tri):
            continue
        p = space.pos[tri].astype(float)
        cross, middle = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]), p.mean(axis=1)
        size, high = np.linalg.norm(cross, axis=1), middle[:, 2] - space.base
        size *= np.where((high > .4) & (high < 1.7), 1., .05)
        k = int(np.argmax(size))
        n_ = cross[k] / max(np.linalg.norm(cross[k]), 1e-9)
        n_ = n_ if n_ @ space.normal[tri[k]].mean(axis=0) > 0 else -n_
        result[n] = [round(float(v), 3) for v in (*middle[k], *n_)]
    return result


def moves(space):
    """How far each part travels when the design is taken apart, and when it starts."""
    boxes = {}
    for n in range(1, len(space.parts)):
        mine = space.pos[np.unique(space.tri[space.part == n])]
        if len(mine):
            boxes[n] = mine.min(axis=0), mine.max(axis=0)
    result = np.zeros((len(space.parts), 4))
    if not boxes:
        return result
    middle = (np.min([b[0] for b in boxes.values()], axis=0) + np.max([b[1] for b in boxes.values()], axis=0)) / 2
    order = sorted(boxes, key=lambda n: (round(float(boxes[n][0][2]), 2), float(boxes[n][0][0])))
    for k, n in enumerate(order):
        way = (boxes[n][0] + boxes[n][1]) / 2 - middle
        result[n] = [*(way * [.55, .9, .5] + [0, -.35, .25]), k / len(order)]
    return result


def _json(value):
    return json.dumps(value, ensure_ascii=False, default=lambda v: v.item(), separators=(",", ":")).replace("<", "\\u003c")


def write(output, story, picked, pictures, moods, walk=None, *, folder=False):
    """``tour.html``, a small ``cover.jpg``, and on request a ``tour`` folder with index.html beside its pictures. Returns tour.html."""
    output, photos = Path(output), {}
    for (n, mood), pixels in pictures.items():
        image, later = Image.fromarray(pixels), mood != moods[0]["id"]
        if later and image.width > 1800:                # evening mostly comes from the day photo and stored light
            image = image.resize((1800, round(image.height * 1800 / image.width)), Image.Resampling.LANCZOS)
        stream = io.BytesIO()
        image.save(stream, "WEBP", quality=80 if later else 82, method=6)
        photos[n, mood] = *image.size, stream.getvalue()
    if walk is not None:
        walk = walk[0], compress(walk[1], 9, mtime=0), walk[2]
    cover = Image.fromarray(pictures[0, moods[0]["id"]])
    cover.thumbnail((1280, 800))
    cover.save(output / "cover.jpg", quality=86)
    for inside in (True, False) if folder else (False,):
        path = _page(output, story, picked, photos, moods, walk, inside)
    return path


def _page(output, story, picked, photos, moods, walk, folder):
    language = story["language"]
    words, title = WORDS[language], story["title"] or WORDS[language]["view"]
    target = output / "tour" if folder else output
    if folder:
        (target / "photos").mkdir(parents=True)

    def source(name, data, kind):
        if folder:
            (target / name).write_bytes(data)
            return name
        return f"data:{kind};base64," + b64encode(data).decode()

    figures = []
    for n, place in enumerate(picked):
        shown = []
        for m, mood in enumerate(moods):
            wide, tall, data = photos[n, mood["id"]]
            name = html.escape(f"{place['name']}, {words[mood['id']]}")
            address = source(f"photos/{n}-{mood['id']}.webp", data, "image/webp")
            shown.append(f'<img {"class=eve " if m else ""}width="{wide}" height="{tall}" alt="{name}"{" loading=lazy" if folder and n else ""} '
                         f'src="{address}">')
        figures.append(f'<figure class="shot" data-place="{n}"><div class="pan">{"".join(shown)}</div>'
                       f'<figcaption><b>{html.escape(place["name"])}</b><span>{html.escape(place["caption"])}</span></figcaption></figure>')
    head, shapes, images = {}, b"", b""
    if walk is not None:
        head, shapes, images = walk
        head = {**head, "title": title, "language": language, "note": story["note"], "live": False,
                "moods": [{"id": m["id"], "levels": m["levels"]} for m in moods],
                "places": [{"eye": p["eye"], "way": p["way"], "label": p["name"], "caption": p["caption"]} for p in picked]}
        if folder:
            (target / "space.bin").write_bytes(shapes)
            (target / "pictures.bin").write_bytes(images)
            head["files"] = {"geo": "space.bin", "pic": "pictures.bin"}
            shapes = images = b""
    tabs = "" if len(moods) < 2 else ('<input class="mood" type="radio" name="m" id="m0" checked><input class="mood" type="radio" name="m" id="m1">'
                                      f'<div class="tabs"><label for="m0">{words["day"]}</label><label for="m1">{words["evening"]}</label></div>')
    page = (HERE / "tour.html").read_text(encoding="utf-8")
    values = {"/*LANG*/": {"zh": "zh-Hans"}.get(language, language), "/*TITLE*/": html.escape(title), "<!--NAME-->": html.escape(title),
              "<!--HINT-->": words["hint"], "/*CONNECT*/": "'self'" if folder else "'none'", "/*IMG*/": " 'self'" if folder else "",
              "<!--TABS-->": tabs, "<!--STILLS-->": "\n".join(figures),
              "/*HEAD*/": _json(head), "/*GEO*/": b64encode(shapes).decode(), "/*PIC*/": b64encode(images).decode(),
              "/*JS*/": (HERE / "tour.js").read_text(encoding="utf-8")}
    for mark, value in values.items():
        if page.count(mark) != 1:
            raise RuntimeError(f"tour.html needs {mark} once")
    pieces = [page]                                     # each mark is looked up in the template only, never in inserted text
    for mark, value in values.items():
        pieces = _swap(pieces, mark, value)
    path = target / ("index.html" if folder else "tour.html")
    path.write_text("".join(p if isinstance(p, str) else p[0] for p in pieces), encoding="utf-8")
    return path


def _swap(pieces, mark, value):
    out = []
    for piece in pieces:
        if isinstance(piece, str) and mark in piece:
            a, _, b = piece.partition(mark)
            out += [a, (value,), b]
        else:
            out.append(piece)
    return out
