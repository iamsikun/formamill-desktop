"""Recognize a clear passage between facing runs without importing the render runtime."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Aisle:
    direction: tuple[int, int]
    entrance: tuple[float, float, float]
    width: float
    length: float
    height: float


def _cabinets(rows):
    directions, boxes = {}, {}
    for r in rows:
        name = r["module_id"]
        if r["role"] in ("side-L", "side-R"):
            directions[name] = r["axes"][1][:2]
        lo, hi = boxes.setdefault(name, ([float("inf")] * 3, [-float("inf")] * 3))
        for i, start in enumerate(r["origin"]):
            offsets = [axis[i] * size for axis, size in zip(r["axes"], r["finished"])]
            lo[i] = min(lo[i], (start + sum(min(0, n) for n in offsets)) / 1e6)
            hi[i] = max(hi[i], (start + sum(max(0, n) for n in offsets)) / 1e6)
    return boxes, directions


def _runs(boxes, directions, axis, inward):
    along = 1 - axis
    faces = []
    for name, direction in directions.items():
        lo, hi = boxes[name]
        if direction[axis] != inward or hi[2] - lo[2] < 1.15 or hi[2] < 1.55:
            continue
        edge = lo[axis] if inward > 0 else hi[axis]
        faces.append((edge, lo[along], hi[along], hi[2]))
    runs = []
    for edge, start, end, top in sorted(faces, key=lambda face: face[1]):
        for group in runs:
            if abs(edge - group[0]) < .085 and start <= group[2] + .12:
                group[0] = min(edge, group[0]) if inward > 0 else max(edge, group[0])
                group[2] = max(group[2], end)
                group[3] = max(group[3], top)
                break
        else:
            runs.append([edge, start, end, top])
    return runs


def find_aisle(rows):
    """Find the longest usable, open-ended corridor. All tests are in world metres."""
    boxes, directions = _cabinets(rows)
    best, score = None, 0.
    for axis in (0, 1):
        along = 1 - axis
        right = _runs(boxes, directions, axis, 1)
        for a in _runs(boxes, directions, axis, -1):
            for b in right:
                width = b[0] - a[0]
                lo, hi = max(a[1], b[1]), min(a[2], b[2])
                length = hi - lo
                if not .55 <= width <= 4.5 or length < .9:
                    continue
                x, height = (a[0] + b[0]) * .5, min(a[3], b[3])
                obstacles = [(p[along], q[along]) for p, q in boxes.values()
                             if p[axis] < x + .14 and q[axis] > x - .14 and p[2] < height * .77
                             and q[2] > height * .41]
                if any(start < hi - .04 and end > lo + .04 for start, end in obstacles):
                    continue
                for sign in (1, -1):
                    front = lo if sign == 1 else hi
                    start_zone, end_zone = (lo - .72, lo + .06) if sign == 1 else (hi - .06, hi + .72)
                    if any(start < end_zone and end > start_zone for start, end in obstacles):
                        continue
                    if length <= score:
                        continue
                    entrance = (x, front, 0.) if axis == 0 else (front, x, 0.)
                    direction = (0, sign) if axis == 0 else (sign, 0)
                    best, score = Aisle(direction, entrance, width, length, height), length
    return best
