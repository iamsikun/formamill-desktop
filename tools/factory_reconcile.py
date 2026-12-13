"""Reconcile readback exported from the target CAM; review evidence remains external."""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

TOLERANCE_MM = Decimal("0.1")


def _match(expected, actual, identity, lengths):
    found = {}
    issues = []
    for row in actual:
        key = row.get(identity)
        if not key or key in found:
            issues.append({"id": key, "error": "Missing or duplicate ID"})
        else:
            found[key] = row
    for key in sorted(expected.keys() - found.keys()):
        issues.append({"id": key, "error": "Missing from actual CAM"})
    for key in sorted(found.keys() - expected.keys()):
        issues.append({"id": key, "error": "Unexpected actual CAM item"})
    for key in sorted(expected.keys() & found.keys()):
        row = found[key]
        for field, value in expected[key].items():
            reported = row.get(field, "")
            equal = reported == value
            if field in lengths and value != "":
                try:
                    n = Decimal(reported)
                    equal = n.is_finite() and abs(n - Decimal(value)) <= TOLERANCE_MM
                except (InvalidOperation, TypeError):
                    equal = False
            if not equal:
                issues.append({"id": key, "field": field, "expected": value, "actual": reported})
    return issues


def _mm(value):
    return format(Decimal(value) / 1000, "f")


def _vertices(expected, prefix, path):
    for i, vertex in enumerate(path, 1):
        expected[f"{prefix}/{i}"] = {
            key: _mm(vertex[j]) if j < len(vertex) else ""
            for j, key in enumerate(("x_mm", "y_mm", "arc_x_mm", "arc_y_mm"))
        }


def reconcile(job, actual_parts, actual_ops, actual_vertices=()):
    with ZipFile(job) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for name in ("bom.json", "operations.json"):
            if sha256(archive.read(name)).hexdigest() != manifest["files"][name]:
                raise ValueError(f"Job checksum mismatch for {name}.")
        b = json.loads(archive.read("bom.json"))
        operations = json.loads(archive.read("operations.json"))
        if b["revision"] != manifest["revision"] or operations["revision"] != manifest["revision"]:
            raise ValueError("Job revision mismatch.")
        records = operations["operations"]
    rows = {row["part_id"]: row for row in b["parts"] if row["part_id"] in manifest["part_ids"]}
    parts = {
        pid: {"finished_x_mm": _mm(r["finished"][0]), "finished_y_mm": _mm(r["finished"][1]),
              "thickness_mm": _mm(r["finished"][2]), "material": r["material"]}
        for pid, r in rows.items()
    }
    ops = {}
    vertices = {}
    if not rows or sorted(rows) != sorted(manifest["part_ids"]):
        raise ValueError("Job part IDs do not match the BOM.")
    for pid, row in rows.items():
        if shape := row.get("outline"):
            _vertices(vertices, pid + "/outline", shape["path"])
            for i, path in enumerate(shape.get("cutouts", []), 1):
                _vertices(vertices, f"{pid}/cutout_{i}", path)
    unresolved = []
    for r in records:
        if r["validation_errors"]:
            unresolved.append(r["operation_id"])
            continue
        oid = r["operation_id"]
        if oid in ops or r["part_id"] not in rows:
            raise ValueError("Duplicate operation or missing parent board.")
        values = ops[oid] = {"part_id": r["part_id"], "type": r["type"], "face": r["face"],
                             "depth_mm": _mm(r["depth"])}
        if r["type"] in ("pocket", "mill_path"):
            _vertices(vertices, oid + "/path", r["path"])
            if r["type"] == "mill_path":
                values.update(tool_mm=_mm(r["tool_diameter"]), side=r.get("side", "on"),
                              closed=str(r["closed"]).lower())
        elif r["type"] == "kerf_slots":
            values.update(axis=r["axis"], start_mm=_mm(r["start"]), pitch_mm=_mm(r["pitch"]),
                          count=str(r["count"]), width_mm=_mm(r["width"]))
        else:
            values.update(x_mm=_mm(r["at"][0]), y_mm=_mm(r["at"][1]), size_x_mm=_mm(r["size"][0]),
                          size_y_mm=_mm(r["size"][1]) if len(r["size"]) == 2 else "")
    deltas = _match(parts, actual_parts, "part_id", {"finished_x_mm", "finished_y_mm", "thickness_mm"})
    deltas += _match(ops, actual_ops, "operation_id", {"x_mm", "y_mm", "size_x_mm", "size_y_mm", "depth_mm",
                                                       "tool_mm", "start_mm", "pitch_mm", "width_mm"})
    deltas += _match(vertices, actual_vertices, "vertex_id", {"x_mm", "y_mm", "arc_x_mm", "arc_y_mm"})
    return {"reference_job": manifest["status"] == "reference", "revision": manifest["revision"],
            "expected_parts": len(parts), "expected_supported_operations": len(ops),
            "expected_vertices": len(vertices), "unresolved_operations": unresolved, "differences": deltas,
            "numerical_reconciliation_pass": not deltas and not unresolved, "factory_approval": False}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("job", type=Path)
    p.add_argument("cam_parts", type=Path)
    p.add_argument("cam_operations", type=Path)
    p.add_argument("--vertices", type=Path, help="CAM contour and pocket vertices, in board-local order")
    args = p.parse_args()
    vertices = []
    if args.vertices:
        with args.vertices.open(encoding="utf-8-sig", newline="") as stream:
            vertices = list(csv.DictReader(stream))
    with args.cam_parts.open(encoding="utf-8-sig", newline="") as a, args.cam_operations.open(
            encoding="utf-8-sig", newline="") as b:
        result = reconcile(args.job, list(csv.DictReader(a)), list(csv.DictReader(b)), vertices)
    print(json.dumps(result, indent=2))
    return 0 if result["numerical_reconciliation_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
