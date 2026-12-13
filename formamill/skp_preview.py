"""Build a per-object reference mesh stream from a local SKP.

Stream format (gzip JSON lines): line 1 is a header object, every following line is one mesh
(name/rgba/points/triangles). The header additionally carries ``instance_tree``: the source instance
hierarchy (paths use the ledger scheme ``/root/13/0``) as pure data for a later ImportMapping step.
"""
import argparse
import gc
from hashlib import file_digest
import gzip
import json
from pathlib import Path

import numpy as np
from openskp import SkpFile
from openskp._core import _fold_scale, multiply_matrices

from formamill.source_audit import (IDENTITY, coords, definition_local_bounds, dynamic_length_candidates,
                                    instance_local_extent_mm)

TREE_SCHEMA = 1


def _opaque(value):
    """JSON-safe copy of plugin attribute data. Bytes become hex; nothing is interpreted."""
    if isinstance(value, dict):
        return {str(key): _opaque(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_opaque(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return {"opaque_bytes_hex": bytes(value).hex()}
    if isinstance(value, float) and not np.isfinite(value):
        return {"non_finite": repr(value)}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return {"opaque_repr": repr(value)}


def instance_tree(source):
    """Return the placed instance hierarchy of an SKP as a flat, parent-linked list of plain dicts.

    ``source`` is a path to a .skp or an already-parsed ``openskp`` ``SkpModel``. No FreeCAD is needed.
    Each node keeps source identity, composed transform (inches, OpenSKP 13-value layout), mirroring,
    effective layer/material, opaque attribute dictionaries and world bounds in mm. ``mapping`` is always
    ``"unresolved"``: semantic SKP-to-cabinet conversion is a separate, human-confirmed step.
    """
    model = SkpFile.open(source).parse() if isinstance(source, (str, Path)) else source
    definitions = {"root": model.root, **{str(key): value for key, value in model.definitions.items()}}
    materials = {key: value.name for key, value in model.materials_by_id.items()}
    vertex_cache, bounds_cache, nodes = {}, {}, []

    def vertices(key):
        if key not in vertex_cache:
            values = definitions[key].vertices.values()
            vertex_cache[key] = np.array([(v.x, v.y, v.z) for v in values], dtype=float).reshape(-1, 3)
        return vertex_cache[key]

    def visit(key, path, parent, transform, material, layer, hidden, stack, instance):
        definition = definitions.get(key)
        linear = np.array(transform[:9], dtype=float).reshape(3, 3)
        determinant = float(np.linalg.det(linear))
        node = {
            "path": path, "parent": parent, "depth": path.count("/") - 1, "children": [],
            "definition_id": key, "definition_name": definition.name if definition else None,
            "definition_guid": definition.guid if definition else None,
            "is_group": bool(definition.is_group) if definition else None,
            "instance_name": instance.name if instance else None,
            "instance_guid": instance.guid if instance else None,
            "local_transform_inch": list(instance.matrix) if instance else list(IDENTITY),
            "transform_inch": list(transform), "origin_mm": coords(transform[9:12]),
            "determinant": determinant, "mirrored": determinant < 0,
            "layer": layer, "own_layer": instance.layer if instance else None,
            "material_id": material, "material_name": materials.get(material),
            "own_material_id": instance.material_id if instance else None,
            "hidden": hidden,
            "attribute_dictionaries": _opaque(instance.attribute_dictionaries) if instance else {},
            "properties": _opaque(instance.properties) if instance else {},
            "dynamic_length_candidates": {}, "bounds_mm": None, "mapping": "unresolved",
        }
        nodes.append(node)
        if definition is None or key in stack or abs(determinant) < 1e-12:
            node["mapping"] = "import_failed"
            return None
        if instance is not None:
            node["dynamic_length_candidates"] = dynamic_length_candidates(instance, instance_local_extent_mm(
                definition_local_bounds(definitions, key, bounds_cache), instance.matrix))
        points = vertices(key)
        boxes = []
        if len(points):
            world = points @ linear.T + np.array(transform[9:12], dtype=float)
            boxes.append((world.min(axis=0), world.max(axis=0)))
        for index, child in enumerate(definition.instances):
            child_path = f"{path}/{index}"
            node["children"].append(child_path)
            box = visit(str(child.ref_idx), child_path, path, multiply_matrices(transform, child.matrix),
                        child.material_id if child.material_id is not None else material,
                        child.layer or layer, hidden or child.hidden, (*stack, key), child)
            if box is not None:
                boxes.append(box)
        if not boxes:
            return None
        low = np.min([box[0] for box in boxes], axis=0)
        high = np.max([box[1] for box in boxes], axis=0)
        node["bounds_mm"] = [coords(low), coords(high)]
        return low, high

    visit("root", "/root", None, list(_fold_scale(IDENTITY)), None, None, False, (), None)
    return nodes


def convert(source, output):
    reader = SkpFile.open(source)
    model = reader.parse()
    units = model.units
    tree = instance_tree(model)
    # OpenSKP reparses the file in build_scene. Release the typed graph and recursive
    # instance_tree closures before allocating the triangulated scene.
    del model
    gc.collect()
    with source.open("rb") as stream:
        source_hash = file_digest(stream, "sha256").hexdigest()
    with gzip.open(output, "wt", encoding="utf-8") as stream:
        stream.write(json.dumps({"sha256": source_hash, "display_units": units,
                                 "unit": "mm", "file": source.name, "classification": "reference",
                                 "instance_tree_schema": TREE_SCHEMA, "instance_tree_unit": "mm",
                                 "instance_tree_transform_unit": "inch", "instance_tree": tree},
                                ensure_ascii=False, allow_nan=False) + "\n")
        del tree
        scene = reader.build_scene()
        for group in scene.glb_primitives:
            p = group.positions
            positions = [(p[i] * 1000, -p[i + 2] * 1000, p[i + 1] * 1000) for i in range(0, len(p), 3)]
            rgba = scene.gltf_materials[group.material_index].get("pbrMetallicRoughness", {}).get(
                "baseColorFactor", [0.8, 0.8, 0.8, 1])
            stream.write(json.dumps({"name": group.geom_name, "rgba": rgba, "points": positions,
                                     "triangles": list(group.indices)}) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    convert(args.source, args.output)


if __name__ == "__main__":
    main()
