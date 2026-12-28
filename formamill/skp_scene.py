"""Read a SketchUp file as something to photograph: triangles, pictures, glass, saved scenes and placed lights.

This is for pictures only. It never creates a cabinet or a cut list. Runs in a worker process, and keeps a cache keyed
by the file's hash because a large model takes half a minute to read.

Two things differ from the reader's own scene builder. A part without paint takes the whole material of the group it
sits in, including picture and transparency, and hidden parts are left out.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
from hashlib import file_digest, sha256
import json
from pathlib import Path
import shutil
from tempfile import mkdtemp

import numpy as np

INCH = .0254
SCHEMA = 3
KEEP = 3                                 # cached files
MAX_TRIANGLES = 12_000_000
SKIPPED_LIGHTS = ("enscape", "v-ray light", "vray light", "ies light", "omni light", "spot light")
IDENTITY = (1., 0., 0., 0., 1., 0., 0., 0., 1., 0., 0., 0., 1.)


def _smooth(definition, faces):
    """{(face, vertex): normal} for corners on edges the author softened, so a curved part is not faceted."""
    shared = {}
    for fid, _, loops, _ in faces:
        for loop in definition.faces[fid].loops:
            for edge, _ in loop:
                e = definition.edges.get(edge)
                if e is not None and (e.smooth or e.soft):
                    shared.setdefault(edge, []).append(fid)
    if not shared:
        return {}
    parent = {}

    def root(k):
        while parent.setdefault(k, k) != k:
            parent[k] = k = parent[parent[k]]
        return k

    for edge, owners in shared.items():
        e = definition.edges[edge]
        for other in owners[1:]:
            for v in (e.v1_id, e.v2_id):
                parent[root((other, v))] = root((owners[0], v))
    total = {}
    for key in parent:
        total[root(key)] = total.get(root(key), 0) + np.asarray(definition.faces[key[0]].normal, dtype=float)
    result = {}
    for key in parent:
        n = total[root(key)]
        length = np.linalg.norm(n)
        own = np.asarray(definition.faces[key[0]].normal, dtype=float)
        # A closed fold has opposing faces. Keep the flat normal there.
        if length > 1e-6 and n @ own > .2 * length:
            result[key] = n / length
    return result


def _faces(definition):
    """Each visible face of a component, triangulated once."""
    from openskp import _core
    from openskp._face_groups import reconstruct_loop_vertices

    points = {k: (v.x, v.y, v.z) for k, v in definition.vertices.items()}
    edges = {k: (e.v1_id, e.v2_id) for k, e in definition.edges.items()}
    result, failed = [], 0
    for fid, face in definition.faces.items():
        if face.hidden or not face.normal:
            continue
        loops = [v for v in (reconstruct_loop_vertices(loop, edges) for loop in face.loops) if v]
        if not loops:
            continue
        try:
            triangles = [t for t in _core.triangulate_face_3d(points, loops, face.normal) if all(v in points for v in t)]
        except Exception:                # one bad polygon should not cost the whole picture
            failed += 1
            continue
        if triangles:
            result.append((fid, face, loops, triangles))
    return result, points, failed


class _Local:
    """A component's triangles in its own inches, grouped by the paint on each side."""

    def __init__(self, definition):
        self.definition = definition
        self.faces, self.points, self.failed = _faces(definition)
        self.normals = _smooth(definition, self.faces)
        self.made = {}

    def groups(self, inherited, materials):
        if inherited not in self.made:
            self.made[inherited] = self._build(inherited, materials)
        return self.made[inherited]

    def _build(self, inherited, materials):
        from openskp._face_groups import compute_face_uv, face_uv_basis

        out = {}
        for fid, face, _, triangles in self.faces:
            front = face.material_id if face.material_id in materials else inherited
            back = face.back_material_id if face.back_material_id in materials else inherited
            tile, transform = (1., 1.), face.uv_transform
            # Only one mapping fits on a two-sided triangle. Use the side that has a picture.
            shown = front
            if (front is None or materials[front].texture is None) and back is not None and materials[back].texture:
                shown, transform = back, face.uv_transform_back
            if shown is not None and (texture := materials[shown].texture):
                tile = tuple(v if v and v > 1e-9 else 1. for v in (texture.width, texture.height))
            basis = face_uv_basis(face.normal)
            pos, normal, uv, tri = out.setdefault((front, back, face.layer), ([], [], [], []))
            seen = {}
            for t in triangles:
                for v in t:
                    if v not in seen:
                        seen[v] = len(pos)
                        pos.append(self.points[v])
                        normal.append(self.normals.get((fid, v), face.normal))
                        uv.append(compute_face_uv(self.points[v], *basis, transform, *tile))
                tri.append([seen[v] for v in t])
        return [(key, np.asarray(p), np.asarray(n, dtype=float), np.asarray(t), np.asarray(f, dtype=np.uint32))
                for key, (p, n, t, f) in out.items()]


def _finite(rows):
    return [float(v) for v in rows]


def extract(source, folder):
    """Write ``scene.json``, the triangle arrays and the pictures into ``folder``."""
    from openskp import SkpFile
    from openskp._core import _fold_scale, multiply_matrices

    model = SkpFile.open(source).parse()
    materials = model.materials_by_id
    unique, order = {}, []
    for material in materials.values():
        if id(material) not in unique:
            unique[id(material)] = len(order)
            order.append(material)
    index = {key: unique[id(m)] for key, m in materials.items()}
    layer_names = {i: layer.name for i, layer in enumerate(model.layers)}
    base = model.layers[0].name if model.layers else "Layer0"
    local, meshes, objects, lights, sets = {}, [], [], [], {}
    arrays = {k: [] for k in ("pos", "normal", "uv", "tri")}
    counts, report = [0, 0], Counter()

    def visit(definition, matrix, material, layers, names, stack):
        lower = definition.name.casefold()
        if any(word in lower for word in SKIPPED_LIGHTS):
            m = np.asarray(matrix)
            axes = m[:9].reshape(3, 3)
            lights.append({"name": definition.name, "position": _finite(m[9:12] * INCH),
                           "axes": [_finite(axes[:, k] / max(np.linalg.norm(axes[:, k]), 1e-9)) for k in range(3)]})
            return
        if definition.faces:
            key = id(definition)
            if key not in local:
                local[key] = _Local(definition)
                report["unreadable faces"] += local[key].failed
            m = np.asarray(matrix, dtype=float)
            linear = m[:9].reshape(3, 3)
            det = np.linalg.det(linear)
            if abs(det) > 1e-14:
                inverse = np.linalg.inv(linear)
                owner = len(objects)
                objects.append(names)
                for (front, back, layer), pos, normal, uv, tri in local[key].groups(material, materials):
                    own = layers
                    if (name := layer_names.get(layer)) and name != base:
                        own = layers | {name}
                    n = normal @ inverse      # inverse transpose, for row vectors
                    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
                    meshes.append([*counts, len(pos), len(tri), index.get(front, -1), index.get(back, -1),
                                   sets.setdefault(own, len(sets)), owner])
                    arrays["pos"].append(((pos @ linear.T + m[9:12]) * INCH).astype(np.float32))
                    arrays["normal"].append(n.astype(np.float32))
                    arrays["uv"].append(np.column_stack([uv[:, 0], 1 - uv[:, 1]]).astype(np.float32))
                    arrays["tri"].append(tri[:, ::-1] if det < 0 else tri)
                    counts[0] += len(pos)
                    counts[1] += len(tri)
                    if counts[1] > MAX_TRIANGLES:
                        raise ValueError(f"This model has more than {MAX_TRIANGLES:,} triangles. Hide or purge some parts first.")
        for child in definition.instances:
            if child.hidden:
                report["hidden parts left out"] += 1
                continue
            target = model.definitions.get(child.ref_idx)
            if target is None or child.ref_idx in stack:
                report["missing components"] += 1
                continue
            if target.always_faces_camera:
                report["flat figures that face the camera"] += 1
            name = child.name or ("" if target.is_group else target.name)
            visit(target, multiply_matrices(matrix, child.matrix),
                  child.material_id if child.material_id in materials else material,
                  layers | {child.layer} if child.layer and child.layer != base else layers,
                  names + (name,) if name else names, stack | {child.ref_idx})

    visit(model.root, list(_fold_scale(IDENTITY)), None, frozenset(), (), frozenset())
    if not meshes:
        raise ValueError("This file has no visible faces to photograph.")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in arrays.items():
        np.save(folder / (name + ".npy"), np.concatenate(rows))
    np.save(folder / "meshes.npy", np.asarray(meshes, dtype=np.int64))
    pictures, rows = {}, []
    for material in order:
        row = {"name": material.name, "color": [int(v) for v in material.color[:3]],
               "opacity": round(float(material.transparency) * (material.color[3] if len(material.color) > 3 else 255) / 255, 4)}
        data = material.texture.data if material.texture else None
        if data:
            digest = sha256(data).hexdigest()
            if digest not in pictures:
                pictures[digest] = f"picture-{len(pictures)}.bin"
                (folder / pictures[digest]).write_bytes(data)
            row["picture"] = pictures[digest]
            if material.colorized:
                row["retint"] = int(material.colorize_type)
        rows.append(row)
    pages = [{"name": p.name, "eye": _finite(np.multiply(p.eye, INCH)), "target": _finite(np.multiply(p.target, INCH)),
              "up": _finite(p.up or (0, 0, 1)), "fov": float(p.fov), "parallel": bool(p.parallel),
              "height": float(p.ortho_height) * INCH, "hidden_layers": sorted(p.hidden_layers)}
             for p in model.pages if p.eye and p.target and tuple(p.eye) != tuple(p.target)]
    info = {"schema": SCHEMA, "triangles": counts[1], "materials": rows, "pages": pages, "lights": lights,
            "layer_sets": [sorted(s) for s in sets], "hidden_layers": sorted(x.name for x in model.layers if x.hidden),
            "objects": [list(o[-3:]) for o in objects], "units": model.units,
            "report": {k: v for k, v in report.items() if v}}
    (folder / "scene.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


class SkpScene:
    """A cached file, opened without copying the large arrays into memory."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.info = json.loads((self.folder / "scene.json").read_text(encoding="utf-8"))
        self.pos, self.normal, self.uv, self.tri = (
            np.load(self.folder / (k + ".npy"), mmap_mode="r") for k in ("pos", "normal", "uv", "tri"))
        self.meshes = np.load(self.folder / "meshes.npy")

    def visible(self, hidden_layers):
        """Rows of ``meshes`` with no hidden layer above them."""
        hidden = set(hidden_layers)
        off = [i for i, names in enumerate(self.info["layer_sets"]) if hidden & set(names)]
        return np.flatnonzero(~np.isin(self.meshes[:, 6], off))

    def label(self, owner):
        names = [n for n in self.info["objects"][owner] if n]
        return " / ".join(OrderedDict.fromkeys(names[-2:]))


def file_hash(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def load(source, cache):
    """The scene of ``source``, from the cache when this exact file was read before."""
    cache = Path(cache)
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = cache / f"{file_hash(source)}-{SCHEMA}"
    if not (target / "scene.json").is_file():
        work = Path(mkdtemp(prefix="reading-", dir=cache))
        try:
            extract(source, work)
            if target.exists():
                shutil.rmtree(target)
            work.replace(target)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    (target / "scene.json").touch()
    entries = [d for d in cache.iterdir() if (d / "scene.json").is_file()]
    for old in sorted(entries, key=lambda d: (d / "scene.json").stat().st_mtime)[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)
    return SkpScene(target)
