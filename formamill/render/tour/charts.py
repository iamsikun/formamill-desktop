"""Lay flat visible surfaces out on one page, so light can be stored on it like paint. NumPy only.

Pieces shorter than ``LONG`` are too small for a page. They keep light at their corners instead.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

LONG = .08
WIDTH = 2048                                            # every WebGL 2 device can show a page this wide
HEIGHT = 4096


@dataclass
class Charts:
    tri: np.ndarray                                     # corners of each visible side, facing the viewer
    paint: np.ndarray
    part: np.ndarray
    normal: np.ndarray                                  # per corner
    piece: np.ndarray                                   # flat piece each side belongs to
    mapped: np.ndarray                                  # has room on the page
    spot: np.ndarray                                    # page position per corner, texel centres are whole numbers
    size: tuple                                         # width, height
    used: np.ndarray                                    # texels that show something
    owner: np.ndarray                                   # piece of each used texel
    points: np.ndarray                                  # where to work out light: used texels, then small corners
    ways: np.ndarray
    small: np.ndarray                                   # sides that are not on the page
    corner: np.ndarray                                  # small corner -> its place after the texels
    texel: float


def _pieces(p, g):
    """Join triangles that share an edge and lie in one plane. Returns a piece number per triangle and welded corners."""
    n = len(p)
    _, w = np.unique(np.rint(p.reshape(-1, 3) * 1e4).astype(np.int64), axis=0, return_inverse=True)
    w = w.reshape(-1, 3)
    edge = np.sort(np.concatenate([w[:, [0, 1]], w[:, [1, 2]], w[:, [2, 0]]]), axis=1)
    order = np.lexsort((edge[:, 1], edge[:, 0]))
    edge, t = edge[order], np.tile(np.arange(n), 3)[order]
    pairs = []
    for k in (1, 2, 3):
        same = (edge[k:] == edge[:-k]).all(axis=1)
        a, b = t[k:][same], t[:-k][same]
        flat = (g[a] * g[b]).sum(axis=1) > .9998
        pairs.append(np.column_stack([a[flat], b[flat]]))
    a, b = np.concatenate(pairs).T
    label = np.arange(n)
    while True:
        old, low = label.copy(), np.minimum(label[a], label[b])
        np.minimum.at(label, a, low)
        np.minimum.at(label, b, low)
        label = label[label]
        if (old == label).all():
            return np.unique(label, return_inverse=True)[1], w


def _shelves(size):
    """Top left corner for each rectangle on a page of fixed width, and the page's height. Tallest first."""
    place, shelves, y = np.zeros((len(size), 2), int), [], 0
    for i in np.lexsort((-size[:, 0], -size[:, 1])):
        w, h = size[i] + 1
        for row in shelves:                             # [top, height, filled]
            if row[2] + w <= WIDTH and h <= row[1]:
                place[i] = row[2], row[0]
                row[2] += w
                break
        else:
            shelves.append([y, h, w])
            place[i] = 0, y
            y += h
        if len(shelves) > 60:
            shelves = [r for r in shelves if r[2] < WIDTH - 6][-60:]
    return place, y


def _texels(spots, low, high, height):
    """Which triangle each texel shows, and where on it."""
    a = np.maximum(np.floor(spots.min(axis=1)).astype(int) - 1, low)
    b = np.minimum(np.ceil(spots.max(axis=1)).astype(int) + 1, high)
    wide = b - a + 1
    count = wide.prod(axis=1)
    total = np.r_[0, np.cumsum(count)]
    best, owner = np.full(WIDTH * height, 9., np.float32), np.full(WIDTH * height, -1, np.int64)
    where, first = np.zeros((WIDTH * height, 3), np.float32), 0
    while first < len(spots):
        last = max(first + 1, np.searchsorted(total, total[first] + 4_000_000, "right") - 1)
        k = np.repeat(np.arange(first, last), count[first:last])
        j = np.arange(len(k)) - (total[k] - total[first])
        at = np.column_stack([a[k, 0] + j % wide[k, 0], a[k, 1] + j // wide[k, 0]])
        c0, c1, c2 = spots[k, 0], spots[k, 1], spots[k, 2]
        e1, e2, v = c1 - c0, c2 - c0, at - c0
        d = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
        d = np.where(abs(d) < 1e-9, 1e-9, d)
        s = (v[:, 0] * e2[:, 1] - v[:, 1] * e2[:, 0]) / d
        t = (e1[:, 0] * v[:, 1] - e1[:, 1] * v[:, 0]) / d
        bary = np.clip(np.column_stack([1 - s - t, s, t]), 0, None)
        bary /= bary.sum(axis=1, keepdims=True)
        back = c0 * bary[:, :1] + c1 * bary[:, 1:2] + c2 * bary[:, 2:]
        off = np.hypot(back[:, 0] - at[:, 0], back[:, 1] - at[:, 1]).astype(np.float32)
        good = off < 1.6
        f, off, k, bary = (at[:, 1] * WIDTH + at[:, 0])[good], off[good], k[good], bary[good]
        order = np.lexsort((off, f))
        f, off, k, bary = f[order], off[order], k[order], bary[order]
        if len(f):
            one = np.r_[True, f[1:] != f[:-1]]
            f, off, k, bary = f[one], off[one], k[one], bary[one]
            win = off < best[f]
            best[f[win]], owner[f[win]], where[f[win]] = off[win], k[win], bary[win]
        first = last
    used = np.flatnonzero(owner >= 0)
    return used, owner[used], where[used].astype(float)


def lay(space, hard, seen, texel=.02):
    rows, side = np.nonzero(seen > 0)
    src = hard[rows]
    tri = space.tri[src].copy()
    tri[side == 1] = tri[side == 1][:, ::-1]
    paint = np.where((side == 1) & (space.back[src] >= 0), space.back[src], space.front[src])
    p = space.pos[tri].astype(float)
    g = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area = np.linalg.norm(g, axis=1) / 2
    keep = area > 1e-9
    tri, paint, p, g, area, side, src = (v[keep] for v in (tri, paint, p, g, area, side, src))
    g /= 2 * area[:, None]
    normal = space.normal[tri] * np.where(side == 1, -1., 1.)[:, None, None]
    bad = (normal * g[:, None]).sum(axis=2) < .2
    normal[bad] = np.repeat(g[:, None], 3, axis=1)[bad]
    n = len(tri)
    piece, welded = _pieces(p, g)
    count = piece.max() + 1
    # Turn each piece so that its longest outer edge lies along the page.
    ends = np.sort(np.stack([welded[:, [0, 1]], welded[:, [1, 2]], welded[:, [2, 0]]], axis=1), axis=2)
    _, inverse, times = np.unique(np.concatenate([np.repeat(piece, 3)[:, None], ends.reshape(-1, 2)], axis=1), axis=0,
                                  return_inverse=True, return_counts=True)
    outer = (times[inverse.ravel()] == 1).reshape(n, 3)
    edges = np.stack([p[:, 1] - p[:, 0], p[:, 2] - p[:, 1], p[:, 0] - p[:, 2]], axis=1)
    length = np.linalg.norm(edges, axis=2)
    square = abs(edges).max(axis=2) > .9999 * length    # along the room, so the texels follow walls and doors
    length = length * np.where(outer, 1, .01) * np.where(square, 1, .5)
    longest = length.argmax(axis=1)
    order = np.lexsort((-length.max(axis=1), piece))
    first = order[np.r_[True, piece[order][1:] != piece[order][:-1]]]
    x = edges[first, longest[first]]
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    y = np.cross(g[first], x)
    q = np.stack([(p * x[piece][:, None]).sum(axis=2), (p * y[piece][:, None]).sum(axis=2)], axis=2)
    low, high = np.full((count, 2), np.inf), np.full((count, 2), -np.inf)
    for j in range(3):
        np.minimum.at(low, piece, q[:, j])
        np.maximum.at(high, piece, q[:, j])
    extent = high - low
    mapped = extent.max(axis=1) >= LONG
    flip = extent[:, 1] > extent[:, 0]
    index = np.flatnonzero(mapped)
    while True:                                         # a very large place gets coarser light, not a larger page
        cells = np.maximum(2, np.ceil(extent / texel).astype(int) + 1)
        shown = np.where(flip[:, None], cells[:, ::-1], cells)
        if not len(index) or shown[index, 0].max() < WIDTH:
            place, height = _shelves(shown[index])
            if height <= HEIGHT:
                break
        texel *= 1.2
    height = max(4, height + 3 & ~3)
    corner = np.zeros((count, 2), int)
    corner[index] = place
    r = (q - low[piece][:, None]) / np.maximum(extent, 1e-9)[piece][:, None] * (cells[piece][:, None] - 1)
    spot = np.where(flip[piece][:, None, None], r[..., ::-1], r) + corner[piece][:, None]
    on = np.flatnonzero(mapped[piece])
    used, which, bary = _texels(spot[on], corner[piece[on]], corner[piece[on]] + shown[piece[on]] - 1, height)
    which = on[which]
    ease = np.minimum(.25, .004 / np.sqrt(area[which]))[:, None]      # keep points off the very edge
    bary = bary * (1 - ease) + ease / 3
    points, ways = (p[which] * bary[..., None]).sum(axis=1), (normal[which] * bary[..., None]).sum(axis=1)
    small = np.flatnonzero(~mapped[piece])
    sp, sn = p[small].reshape(-1, 3), normal[small].reshape(-1, 3)
    _, one, same = np.unique(np.concatenate([np.rint(sp * 5e3), np.rint(sn * 8)], axis=1).astype(np.int64), axis=0,
                             return_index=True, return_inverse=True)
    points, ways = np.concatenate([points, sp[one]]), np.concatenate([ways, sn[one]])
    ways /= np.maximum(np.linalg.norm(ways, axis=1, keepdims=True), 1e-9)
    return Charts(tri, paint, space.part[src], normal.astype(np.float32), piece, mapped[piece], spot.astype(np.float32), (WIDTH, height),
                  used, piece[which], points.astype(np.float32), ways.astype(np.float32), small, same.ravel(), texel)
