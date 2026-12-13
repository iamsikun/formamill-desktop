"""Read-only SketchUp source ledger. All customer output belongs in a private directory."""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict
from decimal import Decimal
from hashlib import file_digest
import gzip
import json
from pathlib import Path
import struct
import time
from zipfile import ZipFile

import numpy as np
from openskp import SkpFile
from openskp.export.instanced_glb import export as export_reference
from openskp._core import _fold_scale, multiply_matrices, transform_point

COMMIT = "c98561147ea502c6d4d53a257fa4581d0c6cde1d"
# Names, sizes and digests of a shop's own source files live in a private, git-ignored registry.
REGISTRY = Path(__file__).resolve().parents[1] / "fixtures" / "private" / "source-registry.json"
_registry = json.loads(REGISTRY.read_text(encoding="utf-8")) if REGISTRY.is_file() else {}
EXPECTED_SKP = {name: tuple(entry) for name, entry in _registry.get("skp", {}).items()}
SCREENSHOTS = _registry.get("screenshots", {})
TITLE_NAMES = set(_registry.get("titles", ()))
IDENTITY = [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def mm(value, unit):
    return Decimal(str(value)) * {"inch": Decimal("25.4"), "cm": Decimal("10"), "mm": Decimal("1")}[unit]


def coords(values):
    return [round(float(mm(value, "inch")), 6) for value in values]



DYNAMIC_LENGTH_METHOD = (
    "SketchUp dynamic-component lenx/leny/lenz are stored in internal inches (x25.4 mm); "
    "_lengthunits is the display unit only and is not applied to the stored number"
)
GEOMETRY_TOLERANCE_MM = Decimal("0.1")


def definition_local_bounds(definitions, key, cache=None, stack=()):
    """Axis-aligned bounds (inches) of a definition and its nested instances, in the definition's own frame."""
    cache = {} if cache is None else cache
    if key in cache:
        return cache[key]
    definition = definitions.get(key)
    if definition is None or key in stack:
        return None
    points = [(v.x, v.y, v.z) for v in definition.vertices.values()]
    for child in definition.instances:
        box = definition_local_bounds(definitions, str(child.ref_idx), cache, (*stack, key))
        if box is None:
            continue
        points.extend(transform_point((x, y, z), child.matrix)
                      for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1]) for z in (box[0][2], box[1][2]))
    result = ([float(v) for v in np.min(points, axis=0)], [float(v) for v in np.max(points, axis=0)]) if points else None
    cache[key] = result
    return result


def instance_local_extent_mm(local_bounds, matrix):
    """Instance size along its own x/y/z axes, measured in the parent frame (mm). This is what lenx/leny/lenz describe."""
    if local_bounds is None or not matrix or len(matrix) < 12:
        return None
    linear = np.array(_fold_scale(list(matrix))[:9]).reshape(3, 3)
    return [float((local_bounds[1][axis] - local_bounds[0][axis]) * np.linalg.norm(linear[:, axis]) * 25.4)
            for axis in range(3)]


def dynamic_length_candidates(instance, local_extent_mm=None):
    """Read dynamic_attributes lenx/leny/lenz as SketchUp internal inches.

    ``local_extent_mm`` is the instance's extent along its own axes in the parent frame (see
    ``instance_local_extent_mm``); when given, each value is cross-checked against geometry.
    Formulas are never evaluated and the stored attributes are not modified."""
    attrs = instance.attribute_dictionaries.get("dynamic_attributes", {})
    display_unit = attrs.get("_lengthunits")
    result = {}
    for axis, key in enumerate(("lenx", "leny", "lenz")):
        if (raw := attrs.get(key)) is None or isinstance(raw, bool):
            continue
        try:
            converted = mm(raw, "inch")
        except ArithmeticError:
            continue
        if not converted.is_finite():
            continue
        entry = {"raw": raw, "stored_unit": "inch", "display_unit": display_unit,
                 "candidate_mm": str(converted), "status": "unresolved", "method": DYNAMIC_LENGTH_METHOD}
        if local_extent_mm is not None:
            geometry = Decimal(str(round(local_extent_mm[axis], 6)))
            delta = abs(geometry - converted)
            entry["geometry_mm"] = str(geometry)
            entry["geometry_delta_mm"] = str(delta.quantize(Decimal("0.000001")))
            entry["status"] = "matches_geometry" if delta <= GEOMETRY_TOLERANCE_MM else "conflicts_geometry"
        result[key] = entry
    return result


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def dimension_record(dim):
    record = asdict(dim)
    record["reader_endpoint_unit"] = "inch"
    record["projection_mm"] = None
    record["status"] = "unresolved"
    if dim.a is None or dim.b is None:
        return record
    record["a_mm"], record["b_mm"] = coords(dim.a), coords(dim.b)
    delta = np.subtract(dim.b, dim.a)
    record["endpoint_span_mm"] = float(np.linalg.norm(delta) * 25.4)
    if dim.normal is None or dim.plane_x is None:
        return record
    normal, axis = np.array(dim.plane_x), np.array(dim.normal)
    if np.linalg.norm(normal) < 1e-9 or np.linalg.norm(axis) < 1e-9:
        return record
    normal, axis = normal / np.linalg.norm(normal), axis / np.linalg.norm(axis)
    if abs(normal @ axis) > 1e-5 or abs(normal @ delta) * 25.4 > 0.1:
        return record
    # Plane X is a candidate measurement direction. Retain it alongside the
    # original record and leave anchor/override interpretation unresolved.
    record["projection_mm"] = float(abs(delta @ axis) * 25.4)
    record["plane_y_projection_mm"] = float(abs(delta @ np.cross(normal, axis)) * 25.4)
    return record


def bounds(points):
    if len(points):
        return [coords(np.min(points, axis=0)), coords(np.max(points, axis=0))]
    return None


def face_clusters(root):
    """Connected loose root faces by shared edges. Cluster IDs use source face IDs."""
    adjacent = defaultdict(list)
    points = {}
    for fid, face in root.faces.items():
        vertices = set()
        for loop in face.loops:
            for eid, _ in loop:
                adjacent[eid].append(fid)
                if eid in root.edges:
                    edge = root.edges[eid]
                    vertices.update([edge.v1_id, edge.v2_id])
        points[fid] = vertices
    neighbors = defaultdict(set)
    for ids in adjacent.values():
        for fid in ids:
            neighbors[fid].update(ids)
    pending = set(points)
    clusters = []
    while pending:
        key = min(pending)
        pending.remove(key)
        component, queue = [key], [key]
        while queue:
            for other in sorted(neighbors[queue.pop()] & pending):
                pending.remove(other)
                component.append(other)
                queue.append(other)
        vertices = set().union(*(points[f] for f in component))
        xyz = [(v.x, v.y, v.z) for k in vertices if (v := root.vertices.get(k)) is not None]
        clusters.append({"path": f"/root/face/{key}", "faces": sorted(component), "bounds_mm": bounds(xyz)})
    return clusters


def source_status(path, digest=None):
    """Registered sources are integrity-checked by name; any other .skp is accepted and its hash recorded."""
    digest = digest or sha(path)
    size = path.stat().st_size
    if path.name in EXPECTED_SKP:
        if (size, digest) != EXPECTED_SKP[path.name]:
            raise ValueError(f"Registered source failed integrity check: {path.name} "
                             f"({size} bytes, sha256 {digest})")
        return "registered_verified"
    if any(expected == (size, digest) for expected in EXPECTED_SKP.values()):
        return "registered_content_renamed"
    return "unregistered_source"


def audit(path, dest):
    started = time.perf_counter()
    original = sha(path)
    status = source_status(path, original)
    reader = SkpFile.open(path)
    model = reader.parse()
    definitions = {"root": model.root, **{str(key): value for key, value in model.definitions.items()}}
    local_bounds_cache = {}
    visited = set()
    occurrences, failures = [], []

    def visit(key, source_path, transform, material=None, layer=None, hidden=False, stack=(), instance=None):
        definition = definitions.get(key)
        linear = np.array(transform[:9]).reshape(3, 3)
        determinant = float(np.linalg.det(linear))
        singular_values = np.linalg.svd(linear, compute_uv=False)
        row = {
            "path": source_path, "definition": key, "name": definition.name if definition else None,
            "mapping": "unresolved", "transform_inch": transform, "origin_mm": coords(transform[9:12]),
            "determinant": determinant, "mirrored": determinant < 0,
            "nonuniform_scale": float(max(singular_values) - min(singular_values)) > 1e-7,
            "material_id": material, "layer": layer, "hidden": hidden,
            "instance": asdict(instance) if instance else None,
            "dynamic_length_candidates": dynamic_length_candidates(instance, instance_local_extent_mm(
                definition_local_bounds(definitions, key, local_bounds_cache), instance.matrix)) if instance else {},
        }
        occurrences.append(row)
        if definition is None or key in stack or abs(determinant) < 1e-12:
            row["mapping"] = "import_failed"
            failures.append(source_path)
            return None
        visited.add(key)
        if source_path.count("/") == 2 and definition.name in TITLE_NAMES and not definition.instances:
            row["mapping"] = "reference"
            row["reason"] = "Named 3D title candidate, corroborated by screenshot."
        geometry = [transform_point((v.x, v.y, v.z), transform) for v in definition.vertices.values()]
        row["own_bounds_mm"] = bounds(geometry)
        row["face_material_inheritance"] = {
            "default_material_id": material,
            "unpainted_front_count": sum(f.material_id is None for f in definition.faces.values()),
            "unpainted_back_count": sum(f.back_material_id is None for f in definition.faces.values()),
        }
        child_bounds = [row["own_bounds_mm"]] if row["own_bounds_mm"] else []
        for index, child in enumerate(definition.instances):
            child_box = visit(
                str(child.ref_idx), f"{source_path}/{index}", multiply_matrices(transform, child.matrix),
                child.material_id if child.material_id is not None else material,
                child.layer or layer, hidden or child.hidden, (*stack, key), child,
            )
            if child_box:
                child_bounds.append(child_box)
        if child_bounds:
            row["subtree_bounds_mm"] = [
                [min(box[0][axis] for box in child_bounds) for axis in range(3)],
                [max(box[1][axis] for box in child_bounds) for axis in range(3)],
            ]
        return row.get("subtree_bounds_mm")

    visit("root", "/root", IDENTITY)
    dynamic_status = defaultdict(int)
    for row in occurrences:
        for entry in row["dynamic_length_candidates"].values():
            dynamic_status[entry["status"]] += 1
    clusters = face_clusters(model.root)
    ledger = {
        "input_sha256": original, "source_status": status, "reader": COMMIT, "display_units": model.units,
        "reader_geometry_unit": "inch", "bounds_unit": "mm",
        "occurrences": occurrences, "root_face_clusters": clusters,
        "world_dimensions": [dimension_record(dim) for dim in model.dimensions],
        "materials": [asdict(m) for m in model.materials],
        "material_aliases": {key: value.id for key, value in model.materials_by_id.items()},
        "layers": [asdict(layer) for layer in model.layers],
        "definitions": {
            key: {"mapping": "unresolved" if key in visited else "reference",
                  "placed": key in visited, "geometry": asdict(definition)}
            for key, definition in definitions.items()
        },
    }
    with gzip.open(dest / (path.stem + ".ledger.json.gz"), "wt", encoding="utf-8") as stream:
        json.dump(ledger, stream, ensure_ascii=False, allow_nan=False,
                  default=lambda value: {"opaque_bytes_hex": value.hex()} if isinstance(value, bytes)
                  else vars(value))
    scene = reader.build_scene()
    export_reference(reader, str(dest / (path.stem + ".reference.glb")), textures=True)
    with ZipFile(path) as container:
        members = {}
        for item in container.infolist():
            with container.open(item) as stream:
                if item.filename in members:
                    raise ValueError(f"Duplicate ZIP member: {item.filename}")
                members[item.filename] = file_digest(stream, "sha256").hexdigest()
    assert original == sha(path), "Source file changed during read"
    report = {
        "sha256": original, "source_status": status, "file": path.name, "bytes": path.stat().st_size,
        "reader": COMMIT, "version": model.version, "display_units": model.units,
        "definitions": len(model.definitions), "top_instances": len(model.root.instances),
        "layers": len(model.layers), "materials": len(model.materials), "pages": len(model.pages),
        "world_dimensions": len(model.dimensions), "placed_paths_including_root": len(occurrences),
        "triangulated_vertices": sum(len(p.positions) // 3 for p in scene.glb_primitives),
        "triangles": sum(len(p.indices) // 3 for p in scene.glb_primitives),
        "definition_vertices_including_root": sum(len(d.vertices) for d in definitions.values()),
        "definition_faces_including_root": sum(len(d.faces) for d in definitions.values()),
        "mirrored_paths": sum(r["mirrored"] for r in occurrences),
        "nonuniform_paths": sum(r["nonuniform_scale"] for r in occurrences),
        "failed_paths": failures, "dynamic_length_status": dict(sorted(dynamic_status.items())), "zip_members": members,
        "root_entities": len(model.root.faces), "root_face_clusters": len(clusters),
        "seconds": round(time.perf_counter() - started, 3),
        "limitations": [
            "Coverage is relative to the pinned reader; independent SketchUp/SDK completeness is unverified.",
            "Dimensions retain candidate projections. No anchor or custom text is accepted as a production dimension.",
            "Plugin attributes are opaque. Dynamic formulas are never evaluated. No manufacturing scope is approved.",
        ],
    }
    write_json(dest / (path.stem + ".audit.json"), report)
    return report


def skp_sources(raw):
    """A single .skp file, or every .skp in a directory (registered names first, then others by name)."""
    if raw.is_file():
        return [raw]
    found = {path.name: path for path in raw.glob("*.skp") if path.is_file()}
    return [found[name] for name in EXPECTED_SKP if name in found] + [
        found[name] for name in sorted(found) if name not in EXPECTED_SKP]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path, help="A .skp file or a directory of .skp files")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    paths = skp_sources(args.raw)
    if not paths:
        raise SystemExit(f"No .skp source found in {args.raw}")
    sources, reports = [], []
    for path in paths:
        report = audit(path, args.output)
        reports.append(report)
        sources.append({"file": path.name, "bytes": report["bytes"], "sha256": report["sha256"],
                        "source_status": report["source_status"],
                        "origin": "user attachment", "reader": {"version": "1.5.0", "commit": COMMIT},
                        "pipeline": ["VFF ZIP member hash", "OpenSKP typed parse", "recursive instance ledger",
                                     "world-bound millimetre conversion", "OpenSKP reference scene triangulation"]})
    folder = args.raw if args.raw.is_dir() else args.raw.parent
    for name, zones in SCREENSHOTS.items():
        path = folder / name
        if not path.is_file():
            continue
        with path.open("rb") as stream:
            header = stream.read(24)
        if header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            raise ValueError(f"Invalid PNG header: {name}")
        sources.append({"file": name, "bytes": path.stat().st_size, "sha256": sha(path),
                        "origin": "user attachment", "zones": zones, "pixels": struct.unpack(">II", header[16:]),
                        "pipeline": ["PNG header", "visual inspection"]})
    manifest = {"schema_version": 2, "files": sources}
    registered = [report for report in reports if report["source_status"] == "registered_verified"]
    if len(registered) == 2:
        left, right = (report["zip_members"] for report in registered)
        manifest["differing_skp_members"] = sorted(
            key for key in left.keys() | right.keys() if left.get(key) != right.get(key))
    write_json(args.output / "source-manifest.json", manifest)
    for entry in reports:
        print({k: v for k, v in entry.items() if k not in {"zip_members", "limitations"}})
    if "differing_skp_members" in manifest:
        print("Differing ZIP members:", manifest["differing_skp_members"])


if __name__ == "__main__":
    main()
