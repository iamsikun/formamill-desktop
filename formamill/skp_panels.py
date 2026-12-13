"""Find reviewable box solids in a SketchUp file, without treating furniture and decor as approved stock."""
from collections import Counter
from hashlib import file_digest
from itertools import product
from pathlib import Path
import argparse


import numpy as np
from openskp import SkpFile

from .domain import encode
from .skp_preview import instance_tree


def box_size(d):
    """A strict cuboid must have the eight corners, twelve edges and six distinct quad faces."""
    if d.instances or (len(d.vertices), len(d.edges), len(d.faces)) != (8, 12, 6):
        return None
    vertices = {i: (v.x, v.y, v.z) for i, v in d.vertices.items()}
    pts = np.array(list(vertices.values()), dtype=float)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    if not np.isfinite(pts).all() or min(hi-lo) <= 1e-6:
        return None
    corners = {}
    for key, v in vertices.items():
        bits = tuple(int(x) for x in (v-lo > (hi-lo)/2))
        if max(abs(np.where(bits, hi, lo)-v)) > 1e-6:
            return None
        corners[key] = bits
    if set(corners.values()) != set(product((0,1), repeat=3)):
        return None
    edges = {}
    for key, edge in d.edges.items():
        if edge.v1_id not in corners or edge.v2_id not in corners:
            return None
        a, b = corners[edge.v1_id], corners[edge.v2_id]
        if sum(x != y for x,y in zip(a,b)) != 1:
            return None
        edges[key] = frozenset((a,b))
    if len(set(edges.values())) != 12:
        return None
    faces = set()
    for f in d.faces.values():
        if len(f.loops) != 1 or len(f.loops[0]) != 4:
            return None
        ids = {eid for eid, _ in f.loops[0]}
        if len(ids) != 4 or not ids <= edges.keys():
            return None
        points = frozenset().union(*(edges[i] for i in ids))
        if len(points) != 4 or not any(len(set(axis)) == 1 for axis in zip(*points)):
            return None
        faces.add(points)
    return hi-lo if len(faces) == 6 else None


def candidates(model):
    sizes = {str(key): box_size(d) for key, d in model.definitions.items()}
    counts = Counter()
    rows = []
    for node in instance_tree(model):
        counts["nodes"] += 1
        if node["children"] or node["hidden"] or node["mapping"] == "import_failed":
            continue
        counts["visible_leaf_instances"] += 1
        size = sizes.get(node["definition_id"])
        if size is None:
            continue
        transform = np.array(node["transform_inch"][:9], dtype=float).reshape(3,3)
        scale = np.linalg.norm(transform, axis=0)
        if not np.isfinite(scale).all() or min(scale) <= 1e-10:
            continue
        unit = transform / scale
        if not np.allclose(unit.T @ unit, np.eye(3), atol=1e-7, rtol=0):
            continue
        dims = [round(float(n)) for n in size * scale * 25400]
        if min(dims) <= 0:
            continue
        counts["cuboids"] += 1
        rows.append({k:node[k] for k in ("path","definition_name","instance_name","material_name",
                                         "mirrored","bounds_mm","transform_inch")} | {"axes_um": dims})
    return dict(counts), rows


def scan(source):
    source = Path(source)
    with source.open("rb") as f:
        digest = file_digest(f, "sha256").hexdigest()
    counts, rows = candidates(SkpFile.open(source).parse())
    return {"source": source.name, "sha256": digest, "counts": counts, "candidates": rows,
            "status": "reference", "production_eligible": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = scan(args.source)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(encode(data))
    print(data["counts"])


if __name__ == "__main__":
    main()
