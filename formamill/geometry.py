"""Planar board geometry in integer micrometres.

A path is a list of vertices. ``[x, y]`` starts a straight segment to the next vertex; ``[x, y, mx, my]`` starts a
circular arc to the next vertex that passes through the integer point ``(mx, my)``. A three-point arc keeps every
stored number an integer (rule G1) and is unambiguous, unlike a DXF bulge. In a closed path the last vertex's segment
returns to the first vertex; in an open path the last vertex may not carry an arc point.

Derived quantities (arc centres, extents, tessellations) are computed exactly with fractions or, for drawing only,
with floats. Nothing derived is written back into project data.
"""
from __future__ import annotations

from fractions import Fraction
import math


class GeometryError(ValueError):
    pass


def _int(v):
    return type(v) is int


def segments(path, closed):
    """Yield (start, mid_or_None, end) for each segment. Raises GeometryError on malformed input."""
    if not isinstance(path, list) or len(path) < (3 if closed else 2):
        raise GeometryError("A path needs at least two vertices (three when closed).")
    for vertex in path:
        if not isinstance(vertex, list) or len(vertex) not in (2, 4) or not all(_int(v) for v in vertex):
            raise GeometryError("Path vertices are [x, y] or [x, y, arc_mid_x, arc_mid_y] in integer micrometres.")
    count = len(path) if closed else len(path) - 1
    if not closed and len(path[-1]) == 4:
        raise GeometryError("The last vertex of an open path cannot start an arc.")
    for i in range(count):
        a, b = path[i], path[(i + 1) % len(path)]
        start, end = (a[0], a[1]), (b[0], b[1])
        if start == end:
            raise GeometryError("Path has a zero-length segment.")
        mid = (a[2], a[3]) if len(a) == 4 else None
        if mid is not None and _cross(start, mid, end) == 0:
            raise GeometryError("Arc points are collinear; use a straight segment.")
        yield start, mid, end


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def arc_center(a, m, b):
    """Exact circumcentre of three non-collinear points."""
    d = 2 * (a[0] * (m[1] - b[1]) + m[0] * (b[1] - a[1]) + b[0] * (a[1] - m[1]))
    if d == 0:
        raise GeometryError("Arc points are collinear.")
    s = [p[0] ** 2 + p[1] ** 2 for p in (a, m, b)]
    ux = Fraction(s[0] * (m[1] - b[1]) + s[1] * (b[1] - a[1]) + s[2] * (a[1] - m[1]), d)
    uy = Fraction(s[0] * (b[0] - m[0]) + s[1] * (a[0] - b[0]) + s[2] * (m[0] - a[0]), d)
    return ux, uy


def arc_ccw(a, m, b):
    """True when the arc a -> m -> b turns counter-clockwise."""
    return _cross(a, m, b) > 0


def _arc_angles(a, m, b):
    cx, cy = (float(v) for v in arc_center(a, m, b))
    start = math.atan2(a[1] - cy, a[0] - cx)
    end = math.atan2(b[1] - cy, b[0] - cx)
    ccw = arc_ccw(a, m, b)
    sweep = (end - start) % (2 * math.pi) if ccw else -((start - end) % (2 * math.pi))
    return (cx, cy), math.hypot(a[0] - cx, a[1] - cy), start, sweep


def bulge(a, m, b):
    """DXF bulge (tan of a quarter of the signed sweep) for an exported arc."""
    _, _, _, sweep = _arc_angles(a, m, b)
    return math.tan(sweep / 4)


def _on_arc(angle, start, sweep):
    delta = (angle - start) % (2 * math.pi)
    return delta <= sweep if sweep >= 0 else (2 * math.pi - delta) % (2 * math.pi) <= -sweep


def bbox(path, closed):
    """Integer bounding box [xmin, ymin, xmax, ymax] including arc extremes, to the nearest micrometre."""
    xs, ys = [], []
    for a, m, b in segments(path, closed):
        xs += [a[0], b[0]]
        ys += [a[1], b[1]]
        if m is not None:
            (cx, cy), r, start, sweep = _arc_angles(a, m, b)
            for k in range(4):
                angle = k * math.pi / 2
                if _on_arc(angle, start, sweep):
                    xs.append(cx + r * math.cos(angle))
                    ys.append(cy + r * math.sin(angle))
    return [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]


def tessellate(path, closed, tolerance=50):
    """Float point list approximating the path within ``tolerance`` micrometres (closed paths do not repeat
    the first point)."""
    points = []
    for a, m, b in segments(path, closed):
        points.append((float(a[0]), float(a[1])))
        if m is not None:
            (cx, cy), r, start, sweep = _arc_angles(a, m, b)
            step = 2 * math.acos(max(-1.0, 1 - tolerance / r)) if r > tolerance else math.pi / 4
            n = max(2, math.ceil(abs(sweep) / max(step, 1e-3)))
            for i in range(1, n):
                angle = start + sweep * i / n
                points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
    if not closed:
        points.append((float(path[-1][0]), float(path[-1][1])))
    return points


def signed_area(points):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1])) / 2


def _segments_cross(p, q, r, s):
    if (max(p[0], q[0]) < min(r[0], s[0]) or max(r[0], s[0]) < min(p[0], q[0])
            or max(p[1], q[1]) < min(r[1], s[1]) or max(r[1], s[1]) < min(p[1], q[1])):
        return False
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-6 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(p, q, r), orient(p, q, s), orient(r, s, p), orient(r, s, q)
    return o1 * o2 <= 0 and o3 * o4 <= 0


def boundaries_meet(left, right):
    return any(_segments_cross(a, b, c, d)
               for a, b in zip(left, left[1:] + left[:1])
               for c, d in zip(right, right[1:] + right[:1]))


def strictly_inside(inner, outer):
    return contains(outer, *inner[0]) and not boundaries_meet(inner, outer)


def overlap(left, right):
    return contains(left, *right[0]) or contains(right, *left[0]) or boundaries_meet(left, right)


def is_simple(points):
    """True when a closed polygon does not cross itself (adjacent edges may share their vertex)."""
    n = len(points)
    edges = [(points[i], points[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_cross(*edges[i], *edges[j]):
                return False
    return True


def contains(points, x, y):
    """Point-in-polygon by ray casting (boundary points count as inside within float tolerance)."""
    inside = False
    n = len(points)
    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            cross = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if abs(cross - x) < 1e-6:
                return True
            if cross > x:
                inside = not inside
    return inside


def closed_polygon(path, tolerance=50):
    """Validate a closed path as a simple region and return its tessellation."""
    points = tessellate(path, True, tolerance)
    if abs(signed_area(points)) < 1 or not is_simple(points):
        raise GeometryError("Closed outline crosses itself or encloses no area.")
    return points


def mirror_x(path, closed, width):
    """Re-express a path in a board frame whose local x is reversed (x -> width - x).

    Closed paths keep their winding by reversing the vertex order; each arc keeps its own mid point."""
    segs = [((width - a[0], a[1]), None if m is None else (width - m[0], m[1]), (width - b[0], b[1]))
            for a, m, b in segments(path, closed)]
    if not closed:
        out =[[a[0], a[1], *([] if m is None else [m[0], m[1]])] for a, m, _ in segs]
        last = segs[-1][2]
        return out + [[last[0], last[1]]]
    reversed_segs = [(b, m, a) for a, m, b in reversed(segs)]
    return [[a[0], a[1], *([] if m is None else [m[0], m[1]])] for a, m, _ in reversed_segs]


def rect_path(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
