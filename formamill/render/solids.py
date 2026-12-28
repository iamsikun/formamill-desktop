"""Closed display solids in board-local millimetres. World geometry is in metres."""
from __future__ import annotations

import math

from manifold3d import CrossSection, FillRule, Manifold, OpType
import numpy as np

from ..domain import EDGE_FACES, POINT_OPS, RECT_OPS, DesignError
from ..geometry import tessellate


def rounded_box(size, radius):
    if not radius:
        return Manifold.cube(size)
    core = Manifold.cube(np.asarray(size) - 2 * radius).translate([radius] * 3)
    return core.minkowski_sum(Manifold.sphere(radius, 12))


def polygon(path):
    return CrossSection([np.asarray(tessellate(path, True, 200)) / 1000], FillRule.EvenOdd)


def _mill(op):
    # Same round-ended sweep of the stored centre line as freecad_host._extended_cutter.
    points = np.asarray(tessellate(op["path"], op["closed"], 200)) / 1000
    radius = op["tool_diameter"] / 2000
    shapes = [CrossSection.circle(radius, 32).translate(p) for p in points]
    if op["closed"]:
        points = np.vstack((points, points[0]))
    for a, b in zip(points, points[1:]):
        dx, dy = b - a
        n = np.array([-dy, dx]) * radius / math.hypot(dx, dy)
        shapes.append(CrossSection([[a - n, b - n, b + n, a + n]]))
    return CrossSection.batch_boolean(shapes, OpType.Add)


def cutters(op, size):
    length, width, thickness = size
    kind, face = op["type"], op["face"]
    depth = op["depth"] / 1000
    span = depth + 1
    z = thickness - depth if face == "front" else -1
    if face in EDGE_FACES:
        u, v = np.asarray(op["at"]) / 1000
        rotation, start = {"x_min": ((0, 90, 0), (-1, u, v)), "x_max": ((0, -90, 0), (length + 1, u, v)),
                           "y_min": ((-90, 0, 0), (u, -1, v)), "y_max": ((90, 0, 0), (u, width + 1, v))}[face]
        yield Manifold.cylinder(span, op["size"][0] / 2000, circular_segments=48).rotate(rotation).translate(start)
    elif kind == "kerf_slots":
        for i in range(op["count"]):
            low, kerf = (op["start"] + i * op["pitch"]) / 1000, op["width"] / 1000
            if op["axis"] == "x":
                yield Manifold.cube((length + 2, kerf, span)).translate((-1, low, z))
            else:
                yield Manifold.cube((kerf, width + 2, span)).translate((low, -1, z))
    elif kind in {"pocket", "mill_path"}:
        section = polygon(op["path"]) if kind == "pocket" else _mill(op)
        yield section.extrude(span).translate((0, 0, z))
    elif kind in POINT_OPS | RECT_OPS:
        xy = np.asarray(op["at"]) / 1000
        dims = np.asarray(op["size"]) / 1000
        shape = (Manifold.cylinder(span, dims[0] / 2, circular_segments=64) if kind in POINT_OPS
                 else Manifold.cube((*dims, span)))
        yield shape.translate((*xy, z))
    else:
        raise DesignError(f"Unknown render operation {kind}.")


def board_solid(row, operations, *, bevel=True):
    size = np.asarray(row["finished"], dtype=float) / 1000
    radius = min(0.95, min(size) * .05) if bevel else 0
    if outline := row.get("outline"):
        radius = 0
        section = polygon(outline["path"])
        for hole in outline.get("cutouts", []):
            section -= polygon(hole)
        solid = section.extrude(size[2])
    else:
        solid = rounded_box(size, radius)
    cuts = []
    for key in row["operation_ids"]:
        op = operations[key]
        if op["validation_errors"] or op["part_id"] != row["part_id"]:
            raise DesignError(f"Unverified render operation {key}.")
        cuts.extend(cutters(op, size))
    if cuts:
        solid = Manifold.batch_boolean([solid, *cuts], OpType.Subtract)
    if solid.is_empty() or solid.volume() <= 0:
        raise DesignError(f"Invalid render solid {row['part_id']}.")
    return solid, radius


def mesh(solid, *, size=None, radius=0, smooth=False, grain="y"):
    """Expand triangle corners so every surface has its own UV projection and edges stay sharp."""
    raw = solid.to_mesh()
    tri = raw.vert_properties[raw.tri_verts, :3].astype(float)
    return _triangles(tri, grain, size, radius, raw if smooth else None)


def _triangles(tri, grain, size, radius, raw=None):
    normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lengths = np.linalg.norm(normals, axis=1)
    valid = lengths > 1e-15
    normals = normals[valid] / lengths[valid, None]
    positions = tri[valid].reshape(-1, 3)
    # Project in physical units. On an edge retain the in-plane axis and use thickness for the other.
    dominant = np.argmax(abs(normals), axis=1).repeat(3)
    uv = positions[:, :2].copy()
    for axis in (0, 1):
        mask = dominant == axis
        uv[mask, axis] = positions[mask, 2]
    if grain == "x":
        uv = uv[:, ::-1]
    if raw is not None:
        sums = np.zeros((len(raw.vert_properties), 3))
        indices = raw.tri_verts[valid].ravel()
        np.add.at(sums, indices, normals.repeat(3, axis=0))
        n = sums[indices]
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    else:
        n = normals.repeat(3, axis=0)
        if radius:
            # Analytic fillet normals. Machining walls keep the original face normals.
            radial = positions - np.clip(positions, radius, np.asarray(size) - radius)
            length = np.linalg.norm(radial, axis=1)
            edge = (abs(length - radius) < radius * .002) & ((radial * n).sum(axis=1) > radius * .8)
            n[edge] = radial[edge] / length[edge, None]
    return positions, n, uv


def board_mesh(row, operations, *, bevel=True):
    axes = np.asarray(row["axes"])
    size = np.asarray(row["finished"]) / 1000
    if not np.array_equal(axes @ axes.T, np.eye(3)):
        raise DesignError("Invalid board axes.")
    grain = row["grain"]
    if grain == "none":
        grain = "y" if axes[1, 2] else "x"
    if native := row.get("native_mesh_mm"):
        # The verified FreeCAD solid already includes the cuts. Convert world millimetres back
        # to board space for unwrapping only, keeping its winding when transformed back.
        local = (np.asarray(native["points"]) - np.asarray(row["origin"]) / 1000) @ axes.T
        tri = local[np.asarray(native["triangles"])]
        if np.linalg.det(axes) < 0:
            tri = tri[:, ::-1]
        pos, normals, uv = _triangles(tri, grain, size, 0)
    else:
        solid, radius = board_solid(row, operations, bevel=bevel)
        pos, normals, uv = mesh(solid, size=size, radius=radius, grain=grain)
    # The compiler already re-expresses mirrored operations and board axes. Don't mirror again.
    if np.linalg.det(axes) < 0:
        pos, normals, uv = pos[::-1], normals[::-1], uv[::-1]
    return pos @ axes / 1000 + np.asarray(row["origin"]) / 1e6, normals @ axes, uv / 1000
