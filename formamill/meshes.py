"""Turn visual models into meshes, and read local OBJ, STL and GLB files. Loaded only when a mesh is needed."""
from __future__ import annotations

import base64
from collections import OrderedDict, defaultdict
import json
import math
from pathlib import Path
import struct
import zlib

from .libraries import ensure

ensure()          # numpy and Manifold ship beside the app, not inside the CAD engine

import numpy as np

from .domain import DesignError
from .models import MAX_MESH_TEXT, bounds

MAX_TRIANGLES = 20_000
MAX_FILE = 64 * 1024 * 1024
DEFAULT_FINISH = "steel"
_CACHE = OrderedDict()


def _solid(row):
    from manifold3d import CrossSection, FillRule, Manifold
    from .render.solids import rounded_box

    def mm(value):
        return np.asarray(value, dtype=float) / 1000

    def section():
        return CrossSection([mm(row["profile"])], FillRule.EvenOdd)

    kind = row["shape"]
    if kind == "box":
        size = mm(row["size"])
        solid = rounded_box(size, min(row.get("round", 0) / 1000, min(size) * .49))
    elif kind == "ellipsoid":
        solid = Manifold.sphere(1, 32).scale(mm(row["size"]) / 2)
    elif kind == "cylinder":
        r = row["radius"] / 1000
        solid = Manifold.cylinder(row["height"] / 1000, r, row.get("radius_top", row["radius"]) / 1000,
                                  _segments(max(r, row.get("radius_top", 0) / 1000)))
    elif kind == "lathe":
        solid = section().revolve(_segments(max(q[0] for q in row["profile"]) / 1000))
    elif kind == "extrude":
        solid = section().extrude(row["height"] / 1000)
    else:
        path, r = mm(row["path"]), row["radius"] / 1000
        pieces = [Manifold.sphere(r, 16).translate(p) for p in path[1:-1]]
        for a, b in zip(path, path[1:]):
            d = b - a
            pieces.append(Manifold.cylinder(np.linalg.norm(d), r, r, 16).rotate(
                (0, math.degrees(math.atan2(math.hypot(d[0], d[1]), d[2])), math.degrees(math.atan2(d[1], d[0])))
            ).translate(a))
        solid = Manifold.batch_boolean(pieces, _add())
    if "rotate" in row:
        solid = solid.rotate(row["rotate"])
    return solid.translate(mm(row.get("at", (0, 0, 0))))


def _add():
    from manifold3d import OpType
    return OpType.Add


def _segments(radius_mm):
    return 16 if radius_mm < 12 else 32 if radius_mm < 80 else 48


def _smooth(tri, crease=.72):
    """Corner normals averaged over neighbours that meet at a shallow angle, so round parts look round."""
    flat = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(flat, axis=1)
    keep = area > 1e-9
    tri, flat, area = tri[keep], flat[keep], area[keep]
    unit = flat / area[:, None]
    _, corner = np.unique(np.round(tri.reshape(-1, 3) * 200).astype(np.int64), axis=0, return_inverse=True)
    corner = corner.ravel()
    sums = np.zeros((corner.max() + 1, 3)) if len(corner) else np.zeros((0, 3))
    np.add.at(sums, corner, flat.repeat(3, axis=0))
    n = sums[corner]
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    own = unit.repeat(3, axis=0)
    sharp = (n * own).sum(axis=1) < crease
    n[sharp] = own[sharp]
    return tri.reshape(-1, 3), n


def build(model):
    """[(finish, corner positions, corner normals)] in millimetres. Every three rows are one triangle."""
    key = json.dumps(model, sort_keys=True)
    if key in _CACHE:
        _CACHE.move_to_end(key)
        return _CACHE[key]
    if "mesh" in model:
        result = _decode(model["mesh"])
    else:
        solids = []
        for row in model["shapes"]:
            solid = _solid(row)
            if solid.is_empty() or solid.volume() <= 0:
                raise DesignError(f"A {row['shape']} in this model encloses no space.")
            if row.get("cut"):
                solids = [(f, s - solid) for f, s in solids]
            else:
                solids.append((row.get("finish", DEFAULT_FINISH), solid))
        groups = defaultdict(list)
        for finish, solid in solids:
            if not solid.is_empty():
                raw = solid.to_mesh()
                groups[finish].append(_smooth(raw.vert_properties[raw.tri_verts, :3].astype(float)))
        if not groups:
            raise DesignError("The cuts leave nothing of this model.")
        result = [(f, np.vstack([p for p, _ in g]), np.vstack([n for _, n in g])) for f, g in groups.items()]
    _CACHE[key] = result
    while len(_CACHE) > 64:
        _CACHE.popitem(last=False)
    return result


def placed(visual):
    """Yield (placement, [(finish, positions, normals, local positions)]) with positions in world millimetres."""
    for row in visual["placements"]:
        model = visual["models"][row["model"]]
        scale = list(row["scale"])
        axes = np.asarray(row["axes"], dtype=float)
        if "height" in scale or "width" in scale:
            low, high = bounds(model)
            for i, name in enumerate(scale):
                if isinstance(name, str):
                    scale[i] = row["length"] * 1000 / (high[i] - low[i])
        scale = np.asarray(scale, dtype=float)
        shapes = []
        for finish, pos, normal in build(model):
            local = pos * scale
            world = local @ axes + np.asarray(row["origin"]) / 1000
            n = normal / scale
            n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12) @ axes
            if np.linalg.det(axes) < 0:
                world, n, local = world[::-1], n[::-1], local[::-1]
            shapes.append((row.get("finish", finish), world, n, local))
        yield row, shapes


# ------------------------------------------------------------------------------------------ stored meshes
def _pack(array, kind):
    return base64.b64encode(zlib.compress(np.ascontiguousarray(array, dtype=kind).tobytes(), 9)).decode("ascii")


def _unpack(text, kind, limit):
    engine = zlib.decompressobj()
    raw = engine.decompress(base64.b64decode(text, validate=True), limit)
    if engine.unconsumed_tail or not engine.eof:
        raise ValueError
    return np.frombuffer(raw, dtype=kind)


def _decode(mesh):
    try:
        points = _unpack(mesh["points"], "<u2", MAX_TRIANGLES * 3 * 6).reshape(-1, 3)
        index = _unpack(mesh["triangles"], "<u4", MAX_TRIANGLES * 12).reshape(-1, 3)
        if sum(n for _, n in mesh["groups"]) != len(index) or index.max() >= len(points):
            raise ValueError
    except (ValueError, zlib.error) as exc:
        raise DesignError("This imported model is damaged. Import it again.") from exc
    size = np.asarray(mesh["size"]) / 1000
    pos = points / 65535 * size - size * [.5, .5, 0]
    result, start = [], 0
    for finish, count in mesh["groups"]:
        result.append((finish, *_smooth(pos[index[start:start + count]])))
        start += count
    return result


def _simplify(points, index, limit):
    """Merge vertices on a grid, coarser until the model fits. Keeps each triangle's original group."""
    size = np.ptp(points, axis=0).max()
    low = points.min(axis=0)
    for cells in (65535, 2048, 1024, 640, 400, 256, 180, 128, 96, 64, 48, 32, 20):
        _, first, inverse = np.unique(np.round((points - low) / size * cells).astype(np.int64), axis=0,
                                      return_index=True, return_inverse=True)
        tri = inverse.ravel()[index]
        keep = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
        if keep.sum() <= limit:
            return points[first], tri[keep], keep
    raise DesignError("This model is too detailed to simplify. Export a simpler version.")


# ------------------------------------------------------------------------------------------ files
def _hex(rgb):
    return "#" + "".join(f"{round(255 * min(1, max(0, float(c)))):02x}" for c in rgb[:3])


def _srgb(rgb):
    return [12.92 * c if c < .0031308 else 1.055 * c ** (1 / 2.4) - .055 for c in (max(0, float(v)) for v in rgb[:3])]


def _read_obj(path):
    points, groups, colour, colours = [], defaultdict(list), "#b8b4ac", {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] == "v":
            points.append([float(v) for v in words[1:4]])
        elif words[0] == "f":
            ids = [int(w.split("/")[0]) for w in words[1:]]
            ids = [i - 1 if i > 0 else len(points) + i for i in ids]
            groups[colour].extend((ids[0], a, b) for a, b in zip(ids[1:], ids[2:]))
        elif words[0] == "mtllib":
            # Only a plain file name next to the model is read, never a path.
            other = path.with_name(Path(line.split(None, 1)[1].strip().replace("\\", "/")).name)
            if other.is_file() and other.stat().st_size < 4_000_000:
                name = None
                for row in other.read_text(encoding="utf-8", errors="replace").splitlines():
                    w = row.split()
                    if w[:1] == ["newmtl"]:
                        name = " ".join(w[1:])
                    elif w[:1] == ["Kd"] and name and len(w) >= 4:
                        colours[name] = _hex([float(v) for v in w[1:4]])
        elif words[0] == "usemtl":
            colour = colours.get(" ".join(words[1:]), "#b8b4ac")
    return np.asarray(points, dtype=float).reshape(-1, 3), groups


def _read_stl(path):
    raw = path.read_bytes()
    count = struct.unpack_from("<I", raw, 80)[0] if len(raw) >= 84 else -1
    if len(raw) == 84 + 50 * count:
        data = np.frombuffer(raw, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), offset=84)
        points = data["v"].reshape(-1, 3).astype(float)
    else:
        points = np.asarray([[float(v) for v in line.split()[1:4]] for line in raw.decode("ascii", "replace").splitlines()
                             if line.split()[:1] == ["vertex"]], dtype=float).reshape(-1, 3)
    return points, {"#b8b4ac": np.arange(len(points)).reshape(-1, 3)}


_TYPES = {5120: "<i1", 5121: "<u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}


def _read_glb(path):
    raw = path.read_bytes()
    if raw[:4] != b"glTF" or struct.unpack_from("<I", raw, 4)[0] != 2:
        raise DesignError("Choose a GLB 2.0 file.")
    chunks, at = {}, 12
    while at + 8 <= len(raw):
        length, kind = struct.unpack_from("<II", raw, at)
        chunks.setdefault(kind, raw[at + 8:at + 8 + length])
        at += 8 + length
    doc, binary = json.loads(chunks[0x4E4F534A]), chunks.get(0x004E4942, b"")
    if set(doc.get("extensionsRequired", [])) & {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_mesh_quantization"}:
        raise DesignError("This GLB is compressed. Export it without mesh compression.")

    def accessor(i, width):
        a = doc["accessors"][i]
        if "sparse" in a or "bufferView" not in a or doc["buffers"][doc["bufferViews"][a["bufferView"]]["buffer"]].get("uri"):
            raise DesignError("Export the GLB with its geometry inside the file.")
        view, kind = doc["bufferViews"][a["bufferView"]], np.dtype(_TYPES[a["componentType"]])
        stride = view.get("byteStride") or kind.itemsize * width
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        if a["count"] < 1 or start < 0 or start + stride * (a["count"] - 1) + kind.itemsize * width > len(binary):
            raise ValueError("accessor")
        return np.ndarray((a["count"], width), kind, binary, start, (stride, kind.itemsize)).astype(float if width == 3 else np.int64)

    points, groups, total = [], defaultdict(list), 0

    def visit(i, parent, depth=0):
        nonlocal total
        if depth > 64:
            raise ValueError("nodes")
        node = doc["nodes"][i]
        if "matrix" in node:
            m = np.asarray(node["matrix"], dtype=float).reshape(4, 4).T
        else:
            x, y, z, w = node.get("rotation", (0, 0, 0, 1))
            m = np.eye(4)
            m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * node.get("scale", (1, 1, 1))
            m[:3, 3] = node.get("translation", (0, 0, 0))
        m = parent @ m
        for prim in doc["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            if prim.get("mode", 4) != 4 or "POSITION" not in prim["attributes"]:
                continue
            pos = accessor(prim["attributes"]["POSITION"], 3)
            index = accessor(prim["indices"], 1).ravel() if "indices" in prim else np.arange(len(pos))
            material = doc["materials"][prim["material"]] if "material" in prim else {}
            base = material.get("pbrMetallicRoughness", {}).get("baseColorFactor", (.5, .48, .45, 1))
            tri = index[:len(index) // 3 * 3].reshape(-1, 3)
            groups[_hex(_srgb(base))].append((tri[:, ::-1] if np.linalg.det(m[:3, :3]) < 0 else tri) + total)
            points.append(pos @ m[:3, :3].T + m[:3, 3])
            total += len(pos)
            if total > 6_000_000:
                raise DesignError("This model is too detailed. Export a simpler version.")
        for child in node.get("children", ()):
            visit(child, m, depth + 1)

    for i in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        visit(i, np.eye(4))
    if not points:
        return np.zeros((0, 3)), {}
    # glTF is Y-up in metres and faces +z. FormaMill is Z-up and fronts face -y.
    world = np.vstack(points)
    return np.column_stack((world[:, 0], -world[:, 2], world[:, 1])) * 1000, {k: np.vstack(v) for k, v in groups.items()}


READERS = {".obj": _read_obj, ".stl": _read_stl, ".glb": _read_glb}


def read_file(path, kind="decor", *, unit="mm", y_up=False, limit=MAX_TRIANGLES):
    """Read a local model, centre it on the floor and simplify it. Returns a project model."""
    path = Path(path)
    if path.suffix.lower() not in READERS:
        raise DesignError("Choose an OBJ, STL or GLB file.")
    if path.stat().st_size > MAX_FILE:
        raise DesignError("Choose a model file up to 64 MB.")
    try:
        points, groups = READERS[path.suffix.lower()](path)
        index = np.vstack([np.asarray(g, dtype=np.int64).reshape(-1, 3) for g in groups.values()]) if groups else np.zeros((0, 3), int)
        if not len(index) or index.min() < 0 or index.max() >= len(points) or not np.isfinite(points).all():
            raise ValueError("geometry")
    except DesignError:
        raise
    except (ValueError, KeyError, IndexError, TypeError, struct.error, RecursionError) as exc:
        raise DesignError("This model file could not be read. Export it again as OBJ, STL or GLB.") from exc
    if path.suffix.lower() != ".glb":
        points = points * {"mm": 1, "cm": 10, "m": 1000, "in": 25.4}[unit]
        if y_up:
            points = np.column_stack((points[:, 0], -points[:, 2], points[:, 1]))
    colours = list(groups)[:64]
    owner = np.concatenate([np.full(len(np.asarray(g).reshape(-1, 3)), min(i, 63)) for i, g in enumerate(groups.values())])
    used, flat = np.unique(index, return_inverse=True)
    points, index = points[used], flat.reshape(-1, 3)
    size = np.maximum(np.ptp(points, axis=0), .1)
    if max(size) > 10_000 or max(size) < 1:
        raise DesignError(f"The model is {max(size):.0f} mm long. Check the unit it was drawn in.")
    while True:
        p, tri, keep = _simplify(points, index, limit)
        group = owner[keep]
        order = np.argsort(group, kind="stable")
        tri, group = tri[order], group[order]
        q = np.rint((p - points.min(axis=0)) / size * 65535).clip(0, 65535)
        mesh = {"size": [round(v * 1000) for v in size], "points": _pack(q, "<u2"), "triangles": _pack(tri, "<u4"),
                "groups": [[colours[g], int((group == g).sum())] for g in np.unique(group)]}
        if len(mesh["points"]) + len(mesh["triangles"]) <= MAX_MESH_TEXT:
            return {"kind": kind, "label": path.stem[:120] or "Model", "mesh": mesh}
        limit = limit * 3 // 4


def main(argv=None):
    """The desktop reads model files in a worker process, so a broken file cannot disturb the open project."""
    import argparse
    cli = argparse.ArgumentParser(description="Read an OBJ, STL or GLB file as a FormaMill visual model.")
    cli.add_argument("source", type=Path)
    cli.add_argument("target", type=Path)
    cli.add_argument("--kind", required=True)
    cli.add_argument("--unit")
    cli.add_argument("--up", choices=("y", "z"))
    a = cli.parse_args(argv)
    options = {**({"unit": a.unit} if a.unit else {}), **({"y_up": a.up == "y"} if a.up else {})}
    try:
        model = read_file(a.source, a.kind, **options)
    except DesignError as exc:
        raise SystemExit(str(exc)) from None
    a.target.write_text(json.dumps(model), encoding="utf-8")


if __name__ == "__main__":
    main()
