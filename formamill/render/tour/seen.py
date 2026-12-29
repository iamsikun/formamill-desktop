"""Where a person can stand, and which surfaces can be seen from there. What nobody can see is never sent."""
from __future__ import annotations

from dataclasses import dataclass

import mitsuba as mi
import numpy as np

from .space import cast, mesh

CELL = .1
EYE = 1.55
STANDING = (.35, .8, 1.2, 1.6)                          # heights at which something would stop a person
RAYS = 1 << 20


@dataclass
class Ground:
    """Floor cells a person can reach. Row 0 is the lowest y."""
    reach: np.ndarray
    x: float
    y: float
    base: float

    def cells(self):
        j, i = np.nonzero(self.reach)
        return np.column_stack([self.x + (i + .5) * CELL, self.y + (j + .5) * CELL])

    def holds(self, x, y):
        i, j = int((x - self.x) // CELL), int((y - self.y) // CELL)
        return 0 <= j < self.reach.shape[0] and 0 <= i < self.reach.shape[1] and bool(self.reach[j, i])

    def roomy(self, steps=1):
        """Cells with free floor around them."""
        ok = self.reach
        for _ in range(steps):
            p = np.pad(ok, 1)
            ok = ok & p[2:, 1:-1] & p[:-2, 1:-1] & p[1:-1, 2:] & p[1:-1, :-2]
        return Ground(ok, self.x, self.y, self.base)


def _spread(seed, ok):
    while True:
        p = np.pad(seed, 1)
        new = (seed | p[2:, 1:-1] | p[:-2, 1:-1] | p[1:-1, 2:] | p[1:-1, :-2]) & ok
        if (new == seed).all():
            return seed
        seed = new


def ground(space):
    a, b = (np.asarray(v, float) for v in space.box)
    nx, ny = np.maximum(1, np.ceil((b - a) / CELL).astype(int))
    x, y = np.meshgrid(a[0] + (np.arange(nx) + .5) * CELL, a[1] + (np.arange(ny) + .5) * CELL)
    q, n = np.column_stack([x.ravel(), y.ravel()]), nx * ny
    solid, walls = mesh(space.pos, space.tri[space.solid]), mesh(space.pos, space.tri[~space.cut])
    t, _ = cast(solid, np.column_stack([q, np.full(n, space.base + 1.95)]), np.tile([0, 0, -1.], (n, 1)))
    ok = abs(1.95 - t) < .13
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        for h in STANDING:
            left = np.flatnonzero(ok)                   # a cell that is already out needs no more rays
            t, _ = cast(walls, np.column_stack([q[left], np.full(len(left), space.base + h)]), np.tile([dx, dy, 0.], (len(left), 1)), 2.2 * CELL)
            ok[left[np.isfinite(t)]] = False
    ok = ok.reshape(ny, nx)
    seed = np.zeros_like(ok)
    for page in space.starts:
        i, j = int((page["eye"][0] - a[0]) // CELL), int((page["eye"][1] - a[1]) // CELL)
        if 0 <= i < nx and 0 <= j < ny and ok[j, i]:
            seed[j, i] = True
    if not seed.any() and ok.any():                     # no author stood on free floor: take the largest open area
        rest, best = ok.copy(), None
        while rest.any():
            one = np.zeros_like(ok)
            one.flat[np.flatnonzero(rest)[0]] = True
            one = _spread(one, ok)
            rest &= ~one
            best = one if best is None or one.sum() > best.sum() else best
        seed = best
    return Ground(_spread(seed, ok), float(a[0]), float(a[1]), float(space.base))


def eyes(land, count=450):
    cells = land.cells()
    cells = cells[np.random.default_rng(3).permutation(len(cells))[:count]]
    return np.column_stack([np.repeat(cells, 2, axis=0), land.base + np.tile([1.3, 1.62], len(cells))])


def _strips(corner, seen):
    """Thin bevels beside a visible board. Rays rarely meet them, and without them the edge has holes."""
    sides = np.linalg.norm(corner - np.roll(corner, 1, axis=1), axis=2)
    area = np.linalg.norm(np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0]), axis=1)
    thin = area / np.maximum(sides.max(axis=1), 1e-9) < .006
    _, at = np.unique(np.rint(corner.reshape(-1, 3) * 1e4).astype(np.int64), axis=0, return_inverse=True)
    at = at.reshape(-1, 3)
    known = np.zeros(at.max() + 1, bool)
    known[at[seen]] = True
    return ~seen & thin & known[at].any(axis=1)


def visible(space, land):
    """(solid triangles, times each side was seen, soft triangles that were seen). Needs a graphics chip."""
    import drjit as dr
    hard, points = space.solid, eyes(land, min(450, max(60, int(land.reach.sum()) // 4)))
    scene, corner = mesh(space.pos, space.tri[hard]), space.pos[space.tri[hard]]
    face = np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0])
    face /= np.maximum(np.linalg.norm(face, axis=1, keepdims=True), 1e-12)
    face, count = mi.Vector3f(face.T.astype(np.float32)), dr.zeros(mi.UInt32, 2 * len(hard))

    def spot(eye):                                      # read from memory. A number in the program means compiling it again.
        p = mi.Point3f(*eye)
        dr.make_opaque(p)
        return p

    def ways(seed):
        s = mi.load_dict({"type": "independent"})
        s.seed(seed, RAYS)
        return mi.warp.square_to_uniform_sphere(s.next_2d())

    for i, eye in enumerate(points.tolist()):
        way = ways(i)
        f = scene.ray_intersect_preliminary(mi.Ray3f(spot(eye), way))
        side = dr.select(dr.dot(dr.gather(mi.Vector3f, face, f.prim_index, f.is_valid()), way) < 0, mi.UInt32(0), mi.UInt32(1))
        dr.scatter_reduce(dr.ReduceOp.Add, count, mi.UInt32(1), 2 * f.prim_index + side, f.is_valid())
        dr.eval(count)
    count = np.array(count).reshape(-1, 2)
    count[space.whole[hard]] += 1
    if space.source.solids:                             # closed shapes: an inside only shows through a hairline crack
        count[:, 1] = 0
        count[:, 0] += space.whole.any()                # the wall behind shows when the furniture is taken apart
        count[_strips(corner, count[:, 0] > 0), 0] += 1
    soft = np.flatnonzero(space.glass | space.cut)
    if not len(soft):
        return hard, count, soft
    # Panes and leaves: everything a ray passes before it reaches something solid.
    thin, hit = mesh(space.pos, space.tri[soft]), dr.zeros(mi.UInt32, len(soft))
    for i, eye in enumerate(points[::4].tolist()):
        way, eye = ways(9000 + i), spot(eye)
        far, at = scene.ray_intersect_preliminary(mi.Ray3f(eye, way)).t, dr.full(mi.Float, 1e-3, RAYS)
        dr.eval(way, far, at)                           # NVIDIA cards refuse two scenes in one program
        for _ in range(5):
            f = thin.ray_intersect_preliminary(mi.Ray3f(eye + way * at, way))
            ok = f.is_valid() & (at + f.t < far)
            dr.scatter(hit, mi.UInt32(1), f.prim_index, ok)
            at = dr.select(ok, at + f.t + 1e-3, 1e6)
            dr.eval(hit, at)
    return hard, count, soft[(np.array(hit) > 0) | space.whole[soft]]
