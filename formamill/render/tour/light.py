"""Work out the light on every stored point, one channel at a time. Needs a graphics chip.

A café can have several hundred small lamps. Choosing one at random leaves blotches, so every point looks at all lamps
and picks by how strongly each one shines there. A slow, exact answer at a few points then sets the level.
"""
from __future__ import annotations

import drjit as dr
import mitsuba as mi
import numpy as np

from ..device import filtered
from .space import dim

STEP = 13_000_000                                       # rays in flight
CAP = 25.


def calm(light, triangles, rounds=3):
    """Remove the grain that is left in light stored at corners: pull in lone bright ones, then average along the surface."""
    a, b = np.concatenate([triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]]]).T
    a, b = np.concatenate([a, b]), np.concatenate([b, a])
    count = np.maximum(np.bincount(a, minlength=len(light)), 1)[:, None]

    def around(values):
        return np.stack([np.bincount(a, weights=values[b, k], minlength=len(light)) for k in range(3)], axis=1) / count

    light = np.minimum(light, 1.6 * around(light) + 1e-3)
    for _ in range(rounds):
        light = .4 * light + .6 * around(light)
    return light


def _colour(row):
    return np.ravel(row["emitter"]["radiance"]["value"] if "emitter" in row else row.get("intensity", {}).get("value", [0])).astype(float)


def _paired(rows):
    """(flat lamps, the beam that leaves each one or None), or None when a beam has no lamp."""
    flat, beams = {k: r for k, r in rows.items() if r["type"] != "spot"}, {k: r for k, r in rows.items() if r["type"] == "spot"}
    pairs = [(r, beams.pop("beam" + k[4:], None) if k.startswith("down") else None) for k, r in flat.items()]
    return None if beams else pairs


class Lamps:
    """Flat lamps of one colour, sampled by how strongly each one shines at a point. A lamp can also throw a beam."""

    def __init__(self, rows):
        pairs = _paired(rows)
        rows, beams = [p[0] for p in pairs], [p[1] for p in pairs]
        m = np.array([np.array(r["to_world"].matrix, float).reshape(4, 4) for r in rows])
        cross = np.cross(m[:, :3, 0], m[:, :3, 1])
        area = np.linalg.norm(cross, axis=1)
        vector = lambda a: mi.Vector3f(np.ascontiguousarray(a, np.float32).T)     # noqa: E731
        self.n, self.centre, self.x, self.y = len(rows), vector(m[:, :3, 3]), vector(m[:, :3, 0]), vector(m[:, :3, 1])
        self.way, self.area = vector(cross / area[:, None]), mi.Float((4 * area).astype(np.float32))
        self.colour = _colour(rows[0])
        # A beam is as strong as this many times the lamp's own light, inside a cone with a soft border.
        k = np.array([0. if b is None else float((_colour(b) / self.colour).mean()) for b in beams])
        self.beam = mi.Float(k.astype(np.float32)) if k.any() else None
        first = next((b for b in beams if b), {"cutoff_angle": 40., "beam_width": 18.})
        self.wide, self.core = float(np.radians(first["cutoff_angle"])), float(np.radians(first["beam_width"]))

    @staticmethod
    def fits(rows):
        """``rows`` maps names to lamps."""
        pairs = _paired(rows)
        if not pairs or not all(a["type"] in ("rectangle", "disk") for a, _ in pairs):
            return False
        base = _colour(pairs[0][0])
        same = [(_colour(b), _colour(b).mean() / max(base.mean(), 1e-9) * base) for _, b in pairs if b]
        beams = {(b["cutoff_angle"], b["beam_width"]) for _, b in pairs if b}
        return len(base) == 3 and base.min() > 0 and len(beams) < 2 and all(np.allclose(_colour(a), base, rtol=1e-3) for a, _ in pairs) and all(
            np.allclose(x, y, rtol=1e-2) for x, y in same)

    def one(self, j, p, n, u, v):
        q = dr.gather(mi.Vector3f, self.centre, j) + dr.gather(mi.Vector3f, self.x, j) * u + dr.gather(mi.Vector3f, self.y, j) * v
        d = q - p
        far = dr.maximum(dr.squared_norm(d), 1e-4)
        d = d * dr.rsqrt(far)
        c = dr.maximum(-dr.dot(d, dr.gather(mi.Vector3f, self.way, j)), 0)
        power = c * dr.gather(mi.Float, self.area, j)
        if self.beam is not None:
            power += dr.gather(mi.Float, self.beam, j) * dr.clip((self.wide - dr.safe_acos(c)) / (self.wide - self.core), 0, 1)
        return dr.maximum(dr.dot(d, n), 0) * power / far, q

    def pick(self, p, n, sampler, active, count=None):
        """A point on one lamp, and the weight that makes the pick fair."""
        u, r = sampler.next_2d() * 2 - 1, sampler.next_1d()
        start, step, k = mi.UInt32(0), 1, self.n
        if count and count < self.n:
            start = mi.UInt32(sampler.next_1d() * self.n)
            step, k = next(a for a in (11, 13, 17) if self.n % a), count
        total = self._sum(p, n, u.x, u.y, start, step, k, active)
        j = self._find(p, n, u.x, u.y, start, step, k, r * total, active & (total > 0))
        return self.one(j, p, n, u.x, u.y)[1], total * (self.n / k)

    @dr.syntax
    def _sum(self, p, n, u, v, start, step, k, active):
        i, t = mi.UInt32(0), mi.Float(0)
        while active & (i < k):
            t += self.one((start + i * step) % self.n, p, n, u, v)[0]
            i += 1
        return t

    @dr.syntax
    def _find(self, p, n, u, v, start, step, k, goal, active):
        i, t, j, going = mi.UInt32(0), mi.Float(0), mi.UInt32(start), mi.Bool(active)
        while going & (i < k):
            jj = (start + i * step) % self.n
            w = self.one(jj, p, n, u, v)[0]
            t += w
            if w > 0:
                j = mi.UInt32(jj)
            going &= t < goal
            i += 1
        return j


def _open(scene, p, q):
    d = q - p
    t = dr.norm(d)
    ray = mi.Ray3f(p, d / t)
    ray.maxt = t * (1 - 1e-3) - 1e-3
    return ~scene.ray_test(ray)


@dr.syntax
def _gather(scene, lamps, p, n, s, depth=6, many=32, cap=1.):
    """Light at a surface point from all lamps, straight and after bounces, for one random ray each."""
    q, w = lamps.pick(p, n, s, mi.Bool(True))
    direct = dr.select((w > 0) & _open(scene, p, q), w * dr.inv_pi, 0)
    ray = mi.Ray3f(p, mi.Frame3f(n).to_world(mi.warp.square_to_cosine_hemisphere(s.next_2d())))
    go, light, active, k, ctx = mi.Color3f(1), mi.Color3f(0), mi.Bool(True), mi.UInt32(1), mi.BSDFContext()
    while active & (k < depth):
        si = scene.ray_intersect(ray, mi.RayFlags.All, coherent=False, active=active)
        active &= si.is_valid()
        paint = si.bsdf()
        nn = dr.select(dr.dot(si.sh_frame.n, ray.d) > 0, -si.sh_frame.n, si.sh_frame.n)
        o = si.p + nn * 1e-3
        q, w = lamps.pick(o, nn, s, active, many)
        d = dr.normalize(q - o)
        vis = active & (w > 0)
        vis &= _open(scene, o, q)
        c = dr.abs(dr.dot(d, si.sh_frame.n))
        light[vis] += go * paint.eval(ctx, si, si.to_local(d), vis) * w / dr.maximum(c, 1e-3)
        bs, bw = paint.sample(ctx, si, s.next_1d(), s.next_2d(), active)
        go *= bw
        ray = si.spawn_ray(si.to_world(bs.wo))
        k += 1
        top = dr.max(go)
        keep = dr.minimum(top, .95)
        roll = k > 3
        active &= (top > 0) & (~roll | (s.next_1d() < keep))
        go[roll] = go / dr.maximum(keep, 1e-4)
    light = dr.select(dr.isfinite(light), light, 0)
    top = dr.max(light)
    return direct + light * dr.select(top > cap, cap / dr.maximum(top, 1e-6), 1)


def _each(points, ways, spp, per, size, ask):
    """Average ``ask(point, normal, sampler)`` over ``spp`` rays at every point."""
    n, total = len(points), np.zeros((len(points), 3))
    for a in range(0, n, size):
        p = mi.Point3f((points[a:a + size] + ways[a:a + size] * 2e-3).T)
        w, m = mi.Normal3f(ways[a:a + size].T), len(points[a:a + size])
        index = dr.repeat(dr.arange(mi.UInt32, m), per)
        for k in range(0, spp, per):
            s = mi.load_dict({"type": "independent"})
            s.seed(a + k * 7919 + 1, m * per)
            light = ask(dr.gather(mi.Point3f, p, index), dr.gather(mi.Normal3f, w, index), s)
            out = dr.zeros(mi.Color3f, m)
            dr.scatter_add(out, dr.select(dr.isfinite(light), light, 0), index)
            total[a:a + m] += np.array(out).T
    return total / (int(np.ceil(spp / per)) * per)


def _daylight(scene, exact):
    path = mi.load_dict({"type": "path", "max_depth": 8, "rr_depth": 4, "hide_emitters": False})

    def ask(p, n, s):
        frame = mi.Frame3f(n)
        way = frame.to_world(mi.warp.square_to_cosine_hemisphere(s.next_2d()))
        ray = mi.RayDifferential3f(p, way)
        light = mi.Color3f(path.sample(scene, s, ray)[0])
        light = dr.select(dr.isfinite(light), light, 0)
        if not exact:
            return dr.minimum(light, CAP)
        # A sun is never met by chance. Ask for it directly, and weigh that against what the random ray found.
        ref = dr.zeros(mi.SurfaceInteraction3f, dr.width(p))
        ref.p, ref.n, ref.sh_frame, ref.t = p, n, frame, 0
        hit = scene.ray_intersect(ray)
        lamp = hit.emitter(scene)
        lit = lamp != None                              # noqa: E711 (a Dr.Jit comparison)
        chance = scene.pdf_emitter_direction(ref, mi.DirectionSample3f(scene, hit, ref), lit)
        own, met = dr.dot(way, n) * dr.inv_pi, dr.select(lit, lamp.eval(hit, lit), 0)
        light = dr.minimum(dr.maximum(light - met, 0), CAP) + met * (own / dr.maximum(own + chance, 1e-9))
        ds, value = scene.sample_emitter_direction(ref, s.next_2d(), True)
        c = dr.dot(ds.d, n) * dr.inv_pi
        share = dr.select(ds.delta, 1., ds.pdf / dr.maximum(ds.pdf + c, 1e-9))
        return light + dr.select((ds.pdf > 0) & (c > 0), value * c * share, 0)
    return ask


def _buried(scene, points, ways):
    """Points pressed against another surface. Nobody sees them, so their darkness must not spread."""
    def ask(p, n, s):
        way = mi.Frame3f(n).to_world(mi.warp.square_to_cosine_hemisphere(s.next_2d()))
        return mi.Color3f(dr.select(scene.ray_intersect_preliminary(mi.Ray3f(p, way)).t < .012, 1., 0.))
    return _each(points, ways, 16, 16, STEP // 16, ask)[:, 0] > .6


def _unseen(scene, points, ways, stand, rare=0):
    """Points that nobody in the room can see, or only from this share of the places to stand."""
    eye = mi.Point3f(np.asarray(stand, np.float32).T)

    def ask(p, n, s):
        to = dr.gather(mi.Point3f, eye, dr.minimum(mi.UInt32(s.next_1d() * len(stand)), len(stand) - 1)) - p
        far = dr.norm(to)
        ray = mi.Ray3f(p, to / far)
        ray.maxt = far
        return mi.Color3f(dr.select((dr.dot(to, n) > 0) & ~scene.ray_test(ray), 1., 0.))
    return _each(points, ways, 256, 16, STEP // 16, ask)[:, 0] <= rare


def _reference(scene, points, ways, hidden=False):
    """``hidden`` lamps, such as a beam, are never met by a random ray, so they are asked for directly."""
    if hidden:
        return _each(points, ways, 16384, 8192, len(points), _daylight(scene, True))
    path = mi.load_dict({"type": "path", "max_depth": 9, "rr_depth": 5, "hide_emitters": False})

    def ask(p, n, s):
        way = mi.Frame3f(n).to_world(mi.warp.square_to_cosine_hemisphere(s.next_2d()))
        return mi.Color3f(path.sample(scene, s, mi.RayDifferential3f(p, way))[0])
    return _each(points, ways, 32768, 8192, len(points), ask)


def _grow(image, known, piece, rounds, inside):
    """Fill unknown texels from their neighbours, within the same piece or anywhere."""
    image, known = image.copy(), known.copy()
    for _ in range(rounds):
        total, count = np.zeros_like(image), np.zeros(known.shape, np.float32)
        for d, axis in ((1, 1), (-1, 1), (1, 0), (-1, 0)):
            k = np.roll(known, d, axis)
            if inside:
                k = k & (np.roll(piece, d, axis) == piece)
            total += np.roll(image, d, axis) * k[..., None]
            count += k
        new = ~known & (count > 0) & ((piece >= 0) if inside else True)
        image[new] = total[new] / count[new][:, None]
        known |= new
    return image, known


def bake(space, charts, stand, quality="standard", say=lambda text: None):
    """{channel: (page of light, light at small corners)} and which texels were really measured."""
    source, points, ways = space.source, charts.points, charts.ways
    spp = {"draft": 64, "standard": 192, "fine": 384}[quality]
    w, h = charts.size
    clear, n = source.scene(glass=False), len(charts.used)
    hidden, rng, raw = _buried(clear, points, ways), np.random.default_rng(1), {}
    good = np.flatnonzero(~hidden)
    for number, channel in enumerate(source.channels()):
        say(f"progress light {number + 1}/{len(source.channels())}")
        rows = source.lamps(channel)
        beams, sun = any(v["type"] == "spot" for v in rows.values()), any(v["type"] == "directional" for v in rows.values())
        if channel != "daylight" and Lamps.fits(rows):
            lamps, per = Lamps(rows), 8
            light = _each(points, ways, spp + spp // 3, per, STEP // per // 2, lambda p, n_, s: _gather(clear, lamps, p, n_, s)) * lamps.colour * source.gains[channel]
        else:
            lit = source.scene([channel], glass=False)
            light = _each(points, ways, spp, 16, STEP // 16, _daylight(lit, source.exact_daylight or sun or channel != "daylight"))
        if not source.exact_daylight and not sun and len(good):    # a design has few lamps and needs no correction
            some = rng.choice(good, min(1500, len(good)), replace=False)
            exact = np.minimum(_reference(source.scene([channel]), points[some], ways[some], beams).mean(axis=1), 6).sum()
            light *= exact / max(np.minimum(light[some].mean(axis=1), 6).sum(), 1e-9)
        raw[channel] = light.astype(np.float32)
    total = sum(v.mean(axis=1) for v in raw.values())
    ok = ~hidden & (total >= 2e-3 * np.median(total))
    # A wall often runs on behind the next one. That pocket is dark, and it would show as a black line in the corner.
    weak = np.flatnonzero(ok & (total < .06 * np.median(total)))
    if len(weak):
        ok[weak[_unseen(clear, points[weak], ways[weak], stand)]] = False
    if space.whole.any():                               # the light seen through a gap must not spread over the wall behind
        shell = np.zeros(charts.piece.max() + 1, bool)
        shell[charts.piece[charts.part == 0]] = True
        behind = np.flatnonzero(ok[:n] & shell[charts.owner])
        if len(behind):
            ok[behind[_unseen(clear, points[behind], ways[behind], stand, .01)]] = False
    mask, piece = np.zeros(w * h, bool), np.full(w * h, -1)
    mask[charts.used[ok[:n]]], piece[charts.used] = True, charts.owner
    piece = piece.reshape(h, w)
    # The denoiser keeps edges it can see, so give every piece a colour of its own.
    tint, near, facing = rng.uniform(.25, .95, (charts.piece.max() + 1, 3)), np.full((h * w, 3), .5, np.float32), np.zeros((h * w, 3), np.float32)
    near[charts.used], facing[charts.used] = tint[charts.owner], ways[:n]
    result = {}
    for channel, light in raw.items():
        page = np.zeros((h * w, 3), np.float32)
        page[charts.used] = light[:n]
        page[~mask] = 0
        page, known = _grow(page.reshape(h, w, 3), mask.reshape(h, w), piece, 8, True)
        # What nobody sees is only shown when furniture is taken apart. Give it the ordinary light of its surface.
        flat, lit = np.where(piece >= 0, piece, 0).ravel(), (known & (piece >= 0)).ravel()
        size = np.bincount(flat, lit, len(tint))
        level = np.stack([np.bincount(flat, page[..., k].ravel() * lit, len(tint)) for k in range(3)], axis=1)
        usual = .5 * level.sum(axis=0) / max(size.sum(), 1)
        fill = np.where(size[:, None] > 0, level / np.maximum(size, 1)[:, None], usual).astype(np.float32)
        page = np.where((known | (piece < 0))[..., None], page, fill[np.maximum(piece, 0)])
        page, _ = _grow(page, known | (piece >= 0), piece, 6, False)
        page = filtered(page, near.reshape(h, w, 3), facing.reshape(h, w, 3)).astype(np.float32)
        corner = light[n:]
        if len(charts.small):
            corner = calm(corner, charts.corner.reshape(-1, 3), 6)
        result[channel] = page, corner
    return result, mask.reshape(h, w)


def octahedron(size):
    """A direction for every pixel of a square, all around."""
    y, x = np.mgrid[:size, :size]
    u, v = (x + .5) / size * 2 - 1, (y + .5) / size * 2 - 1
    z = 1 - abs(u) - abs(v)
    t = np.maximum(-z, 0)
    d = np.stack([u - np.where(u >= 0, t, -t), v - np.where(v >= 0, t, -t), z], axis=-1).reshape(-1, 3)
    return d / np.linalg.norm(d, axis=1, keepdims=True)


PROBES, PROBE, FINE = 16, 96, 3                         # sharp reflections have three times as many pixels each way


ROUNDS = 5


def probes(space, land):
    """Small all-round pictures at 16 spots, for reflections: (spots, {channel: sharp pictures})."""
    cells = land.cells()
    pick = [int(np.argmin(np.hypot(*(cells - cells.mean(axis=0)).T)))]
    far = np.hypot(*(cells - cells[pick[0]]).T)
    while len(pick) < min(PROBES, len(cells)):
        pick.append(int(np.argmax(far)))
        far = np.minimum(far, np.hypot(*(cells - cells[pick[-1]]).T))
    for _ in range(6):                                  # move each to the middle of its own floor
        own = np.argmin(np.hypot(*(cells[:, None] - cells[pick][None]).transpose(2, 0, 1)), axis=1)
        pick = [int(np.flatnonzero(own == k)[np.argmin(np.hypot(*(cells[own == k] - cells[own == k].mean(axis=0)).T))]) if (own == k).any()
                else pick[k] for k in range(len(pick))]
    spots = np.column_stack([cells[pick], np.full(len(pick), land.base + 1.3)])
    spots = spots[np.arange(PROBES) % len(spots)]
    size = PROBE * FINE
    n, per, result = PROBES * size ** 2, 8, {}
    ways, origin = np.tile(octahedron(size), (PROBES, 1)).astype(np.float32), np.repeat(spots, size ** 2, axis=0).astype(np.float32)
    index = dr.repeat(dr.arange(mi.UInt32, n), per)
    path = mi.load_dict({"type": "path", "max_depth": 8, "rr_depth": 4, "hide_emitters": False})
    for channel in space.source.channels():
        scene, total = space.source.scene([channel]), 0
        sun = space.source.sunlit() if channel == "daylight" else None
        for k in range(ROUNDS):
            s = mi.load_dict({"type": "independent"})
            s.seed(k + 5, n * per)
            shake = (mi.Vector3f(s.next_1d(), s.next_1d(), s.next_1d()) - .5) * (2.2 / size)
            way = dr.normalize(dr.gather(mi.Vector3f, mi.Vector3f(ways.T), index) + shake)
            light = mi.Color3f(path.sample(scene, s, mi.RayDifferential3f(dr.gather(mi.Point3f, mi.Point3f(origin.T), index), way))[0])
            if sun:
                light += path.sample(sun, s, mi.RayDifferential3f(dr.gather(mi.Point3f, mi.Point3f(origin.T), index), way))[0]
            out = dr.zeros(mi.Color3f, n)
            dr.scatter_add(out, dr.minimum(dr.select(dr.isfinite(light), light, 0), 40), index)
            total = total + np.array(out).T / per / ROUNDS
        pictures = total.reshape(PROBES, size, size, 3).astype(np.float32)
        result[channel] = np.stack([filtered(v, fast=True) for v in pictures]).astype(np.float32)
    return spots, result


def outside(space, size=256):
    """The sky as a square picture, for windows."""
    source = space.source
    lamps = {k: v for k, v in source.lamps("daylight").items() if v["type"] in ("envmap", "constant")}
    if not lamps:
        return np.zeros((size, size, 3), np.float32)
    scene = mi.load_dict({"type": "scene", **{k: dim(v, source.gains["daylight"]) for k, v in lamps.items()}})
    si = dr.zeros(mi.SurfaceInteraction3f, size * size)
    si.wi = -mi.Vector3f(octahedron(size).T.astype(np.float32))
    return np.array(scene.environment().eval(si)).T.reshape(size, size, 3)

