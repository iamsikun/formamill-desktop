"""Rounded edges, for looks only. Real boards are never perfectly sharp, and the thin line of light on their edges is
what tells the eye how thick they are.

Each sharp outer edge gets two narrow strips that lie 0.15 mm above its faces. Their shading turns from one face to the
other, as on a rounded edge. The model itself does not change.
"""
from __future__ import annotations

import numpy as np

LIFT = .00015
LONG = .12                                               # shorter edges are too small to see in a room
MOST = 40_000


def rounded(pos, normal, uv, tri, radius):
    """(positions, normals, uv, triangles) of the strips, or None. Metres."""
    p = pos[tri]
    ends = np.array([[0, 1], [1, 2], [2, 0]])
    along = p[:, ends[:, 1]] - p[:, ends[:, 0]]
    length = np.linalg.norm(along, axis=2)
    face, side = np.nonzero(length > LONG)
    if len(face) < 2:
        return None
    flat = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    size = np.linalg.norm(flat, axis=1)
    flat = flat / np.maximum(size, 1e-12)[:, None]
    flat *= np.where((flat * normal[tri].mean(axis=1)).sum(axis=1) < 0, -1, 1)[:, None]            # towards the front
    a, b = tri[face, ends[side, 0]], tri[face, ends[side, 1]]
    keys = np.rint(np.concatenate([pos[a], pos[b]]) / 1e-4).astype(np.int64)
    _, place = np.unique(keys, axis=0, return_inverse=True)
    place = place.ravel().reshape(2, -1)
    turned = place[0] > place[1]
    pair = np.where(turned, place[::-1], place)
    code = pair[0] * (place.max() + 1) + pair[1]
    order = np.argsort(code, kind="stable")
    _, start, count = np.unique(code[order], return_index=True, return_counts=True)
    start = start[count == 2]                            # an edge between exactly two faces
    if not len(start):
        return None
    one, two = order[start], order[start + 1]
    third = tri[face, 3 - ends[side].sum(axis=1)]
    p0, p1 = pos[np.where(turned, b, a)[one]], pos[np.where(turned, a, b)[one]]
    way = (p1 - p0) / np.linalg.norm(p1 - p0, axis=1, keepdims=True)

    def inward(k):
        d = pos[third[k]] - p0
        d = d - (d * way).sum(axis=1, keepdims=True) * way
        return d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)

    n1, n2, d1, d2 = flat[face[one]], flat[face[two]], inward(one), inward(two)
    thick = np.minimum(np.linalg.norm(pos[third[one]] - p0, axis=1), np.linalg.norm(pos[third[two]] - p0, axis=1))
    outer = ((n1 * n2).sum(axis=1) < .5) & ((n1 * n2).sum(axis=1) > -.3) & ((n1 * d2).sum(axis=1) < -.3) & ((n2 * d1).sum(axis=1) < -.3)
    keep = np.flatnonzero(outer & (thick > 4 * radius))
    if not len(keep):
        return None
    if len(keep) > MOST:
        keep = keep[np.argsort(-np.linalg.norm(p1 - p0, axis=1)[keep])[:MOST]]
    p0, p1, n1, n2, d1, d2, one, two = (v[keep] for v in (p0, p1, n1, n2, d1, d2, one, two))
    middle = n1 + n2
    middle /= np.linalg.norm(middle, axis=1, keepdims=True)
    corner = (n1 + n2) / (1 + (n1 * n2).sum(axis=1, keepdims=True)) * LIFT
    rows = []
    for n, d, k in ((n1, d1, one), (n2, d2, two)):
        s, t = np.where(turned[k], b[k], a[k]), np.where(turned[k], a[k], b[k])
        points = np.stack([p0 + corner, p1 + corner, p1 + d * radius + n * LIFT, p0 + d * radius + n * LIFT], axis=1)
        shade = np.stack([middle, middle, n, n], axis=1)
        q = np.stack([uv[s], uv[t], uv[t], uv[s]], axis=1)
        # Wind the strip so that its front looks the same way as its face.
        front = (np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]) * n).sum(axis=1) > 0
        index = np.where(front[:, None], [[0, 1, 2, 0, 2, 3]], [[0, 2, 1, 0, 3, 2]])
        rows.append((points, shade, q, index))
    points, shade, q, index = (np.concatenate(v) for v in zip(*rows))
    index = index + 4 * np.arange(len(points))[:, None]
    return points.reshape(-1, 3), shade.reshape(-1, 3), q.reshape(-1, 2), index.reshape(-1, 3)


def lines(rims, box, most=12_000):
    """The longest rounded edges inside ``box`` as rows of (start, end, one face's direction, the other's, radius), for the
    walk. It draws the strips itself, so an edge needs 20 bytes."""
    rows = []
    for (points, shade, _, _), radius in rims:
        half, p, n = len(points) // 8, points.reshape(-1, 4, 3), shade.reshape(-1, 4, 3)
        rows.append(np.column_stack([p[:half, 0], p[:half, 1], n[:half, 2], n[half:, 2], np.full(half, radius)]))
    if not rows:
        return np.zeros((0, 13), np.float32)
    rows, (low, high) = np.concatenate(rows), box
    middle = (rows[:, :3] + rows[:, 3:6]) / 2
    rows = rows[((middle > low) & (middle < high)).all(axis=1)]
    order = np.argsort(-np.linalg.norm(rows[:, 3:6] - rows[:, :3], axis=1), kind="stable")[:most]
    return rows[np.sort(order)].astype(np.float32)
