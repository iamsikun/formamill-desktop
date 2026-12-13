"""Independently reconcile source hashes, recursive placements and frozen candidates."""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
from hashlib import file_digest
import json
from pathlib import Path

import numpy as np


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def affine(matrix):
    """Build an independent homogeneous transform from OpenSKP's raw layout."""
    m = np.eye(4)
    m[:3, :3] = np.asarray(matrix[:9]).reshape(3, 3) * matrix[12]
    m[:3, 3] = np.asarray(matrix[9:12]) * matrix[12]
    return m


def compare(ledger, candidates):
    seen, inherited = {}, 0
    paths = ledger["occurrences"]
    defs = ledger["definitions"]
    unique = Counter(row["definition"] for row in paths)
    min_delta = 0.0
    mirror = 0
    scales = 0
    plugin = Counter()
    abf = 0
    cm = 0
    for row in paths:
        key = row["path"]
        assert key not in seen and row["mapping"] in {"unresolved", "reference", "import_failed"}
        if row["instance"] is None:
            assert key == "/root"
            transform = np.eye(4)
        else:
            parent = key.rsplit("/", 1)[0]
            transform = seen[parent][0] @ affine(row["instance"]["matrix"])
            material = row["instance"]["material_id"]
            assert row["material_id"] == (material if material is not None else seen[parent][1])
            inherited += material is None and row["material_id"] is not None
            dictionaries = row["instance"]["attribute_dictionaries"]
            plugin.update(dictionaries.keys())
            abf += "is-board" in dictionaries.get("ABF", {}) or "board-index" in dictionaries.get("ABF", {})
            cm += dictionaries.get("dynamic_attributes", {}).get("_lengthunits", "").upper() == "CENTIMETERS"
        assert np.allclose(affine(row["transform_inch"]), transform, rtol=1e-10, atol=1e-9)
        assert np.allclose(row["origin_mm"], transform[:3, 3] * 25.4, rtol=0, atol=1e-5)
        det = np.linalg.det(transform[:3, :3])
        assert row["mirrored"] == (det < 0)
        mirror += det < 0
        scales += row["nonuniform_scale"]
        data = defs[row["definition"]]["geometry"]
        if data["vertices"]:
            vertices = np.array([[v["x"], v["y"], v["z"]] for v in data["vertices"].values()])
            world = (vertices @ transform[:3, :3].T + transform[:3, 3]) * 25.4
            expected = [world.min(axis=0), world.max(axis=0)]
            min_delta = max(min_delta, float(np.max(np.abs(expected - np.array(row["own_bounds_mm"])))))
        seen[key] = (transform, row["material_id"])
    assert min_delta <= 0.1
    assert all(key in unique or not record["placed"] for key, record in defs.items())
    all_paths = seen.keys() | {c["path"] for c in ledger["root_face_clusters"]}
    missing = sorted(candidates - all_paths)
    assert not missing
    return {"source_sha256": ledger["input_sha256"], "paths": len(seen), "repeated_definitions": sum(n > 1 for n in unique.values()),
            "mirrored_paths": int(mirror), "nonuniform_paths": int(scales), "inherited_material_placements": inherited,
            "max_aabb_delta_mm": min_delta, "candidate_paths_resolved_to_ledger": len(candidates),
            "opaque_plugin_keys": dict(plugin), "abf_board_attribute_placements": abf, "dynamic_cm_placements": cm,
            "unmapped_manufacturing_scope": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("raw", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("scope", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.source / "source-manifest.json").read_text())
    for entry in manifest["files"]:
        p = args.raw / entry["file"]
        assert sha(p) == entry["sha256"] and p.stat().st_size == entry["bytes"]
    scope = json.loads(args.scope.read_text())
    ids = [row[0] for zone in scope["zones"] for row in zone["groups"]]
    candidates = {path for zone in scope["zones"] for row in zone["groups"] for path in row[4]}
    assert len(ids) == len(set(ids)) == 50
    result = []
    for item in scope["source_files"]:
        stem = Path(item).stem
        with gzip.open(args.source / f"{stem}.ledger.json.gz", "rt", encoding="utf-8") as stream:
            row = compare(json.load(stream), candidates)
        assert row["source_sha256"] == sha(args.raw / item)
        result.append(row)
    data = {"sources_verified": len(manifest["files"]), "scope_sha256": sha(args.scope), "commitments": len(ids),
            "source_versions": result}
    (args.source / "reconciliation.json").write_text(json.dumps(data, indent=2)+"\n")
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
