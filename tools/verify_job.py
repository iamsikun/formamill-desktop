"""Verify reference-job hashes, CAD metadata, CSV, DXF tags and PDF QR labels."""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal
from hashlib import file_digest
import io
import json
from pathlib import Path
from shutil import copyfileobj
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import unquote
from zipfile import ZipFile

from formamill.domain import compile_project, digest
from formamill.native_file import read_native_project
from formamill.nesting import verify as verify_nesting


def tags(data):
    lines = data.decode("utf-8").splitlines()
    if len(lines) % 2:
        raise ValueError("Invalid ASCII DXF tag count.")
    return [(int(a), b.strip()) for a, b in zip(lines[::2], lines[1::2])]


def read_dxf(data):
    parsed = tags(data)
    entities = []
    for name, expected in (("$INSUNITS", (70, "4")), ("$ACADVER", (1, "AC1024"))):
        idx = parsed.index((9, name))
        assert parsed[idx + 1] == expected, name
    idx = parsed.index((2, "ENTITIES")) + 1
    for tag, value in parsed[idx:]:
        if tag == 0 and value == "ENDSEC":
            break
        if tag == 0:
            entities.append((value, {}))
        else:
            fields = entities[-1][1]
            if tag == 10 and entities[-1][0] == "LWPOLYLINE":
                fields.setdefault("bulges", []).append(0.0)
            if tag == 42 and entities[-1][0] == "LWPOLYLINE":
                fields["bulges"][-1] = float(value)
            fields.setdefault(tag, []).append(value)
    return entities


def mm_um(value):
    return Decimal(value) * 1000


def _path(entity, layer, path, closed=True):
    from math import atan2, tan, isclose
    kind, g = entity
    assert kind == "LWPOLYLINE" and g[70] == [str(int(closed))] and g[8] == [layer]
    assert int(g[90][0]) == len(path)
    for axis, tag in enumerate((10, 20)):
        assert list(map(mm_um, g[tag])) == [v[axis] for v in path]
    for i, v in enumerate(path):
        expected = 0
        if len(v) == 4:
            # Twice the signed turning angle of the two chords gives the arc sweep.
            x, y, mx, my = v
            u, w = path[(i+1) % len(path)][:2]
            ax, ay, bx, by = mx-x, my-y, u-mx, w-my
            expected = tan(atan2(ax*by-ay*bx, ax*bx+ay*by) / 2)
        assert isclose(g["bulges"][i], expected, abs_tol=1e-10)


def _rect(x0, y0, x1, y1):
    return [[x0,y0], [x1,y0], [x1,y1], [x0,y1]]


def compare_geometry(entities, row, ops):
    stream = iter(entities)
    x, y, t = row["finished"]
    pid = row["part_id"]
    shape = row.get("outline") or {}
    item = next(stream)
    _path(item, "FM_FINISHED_OUTLINE", shape.get("path", _rect(0, 0, x, y)))
    g = item[1]
    assert g[1001] == ["FORMAMILL"] and g[1000] == [pid, "finished_outline", "hand=" + (row["hand"] or "-")]
    assert mm_um(g[1040][0]) == t and int(g[1070][0]) == int(row["mirrored"])
    for i, path in enumerate(shape.get("cutouts", []), 1):
        item = next(stream)
        _path(item, "FM_CUTOUT", path)
        assert item[1][1000] == [pid, f"cutout_{i}"] and mm_um(item[1][1040][0]) == t
    for name, allowance in (("core", 0), ("blank", row["allowance"])):
        item = next(stream)
        d = row["net_edge_deduction"]
        a, b = d["x_min"]-allowance, d["y_min"]-allowance
        w, h = row[name][:2]
        _path(item, f"FM_{name.upper()}_OUTLINE", _rect(a,b,a+w,b+h))
        assert item[1][1001] == ["FORMAMILL"] and item[1][1000] == [pid, name+"_outline"]
        assert list(map(mm_um, item[1][1040])) == [w, h]
    for op in ops:
        item = next(stream)
        kind, g = item
        face, typ = op.get("face"), op.get("type")
        assert g[1001] == ["FORMAMILL"]
        assert g[1000][:3] == [op["operation_id"], str(typ), str(face)]
        assert mm_um(g[1040][0]) == (op["depth"] if type(op.get("depth")) is int else 0)
        if errors := op["validation_errors"]:
            layer = "FM_REVIEW_INVALID_OPERATION"
            assert g[8] == [layer] and g[1000][3:] == ["INVALID:" + error for error in errors]
            label_kind, label = next(stream)
            assert label_kind == "TEXT" and label[8] == [layer]
            assert label[1] == [f"NOT MACHINABLE {op['operation_id']}: {', '.join(errors)}"]
            at, size = op.get("at"), op.get("size")
            if not (isinstance(at, list) and len(at) == 2 and isinstance(size, list)
                    and len(size) in (1, 2) and all(type(v) is int for v in at + size)):
                assert kind == "POINT" and mm_um(g[10][0]) == mm_um(g[20][0]) == 0
                continue
        else:
            layer = f"FM_{face.upper()}_{typ.upper()}"
        assert g[8] == [layer]
        if not errors and typ in ("pocket", "mill_path"):
            _path(item, layer, op["path"], typ == "pocket" or op["closed"])
            if typ == "mill_path":
                assert mm_um(g[1040][1]) == op["tool_diameter"]
                assert g[1000][3:] == ["side=" + op.get("side", "on")]
        elif not errors and typ == "kerf_slots":
            for i in range(op["count"]):
                low = op["start"] + i*op["pitch"]
                high = low + op["width"]
                path = _rect(0,low,x,high) if op["axis"] == "x" else _rect(low,0,high,y)
                _path(next(stream) if i else item, layer, path)
        elif not errors and face in ("x_min", "x_max", "y_min", "y_max"):
            a, b = op["at"]
            depth = op["depth"]
            expected = {"x_min": [0,a,depth,a], "x_max": [x,a,x-depth,a],
                        "y_min": [a,0,a,depth], "y_max": [a,y,a,y-depth]}[face]
            assert kind == "LINE" and [mm_um(g[k][0]) for k in (10,20,11,21)] == expected
            assert list(map(mm_um, g[1040][1:])) == [op["size"][0], b]
        else:
            a, b = op["at"]
            if len(op["size"]) == 1:
                assert kind == "CIRCLE"
                assert [mm_um(g[10][0]), mm_um(g[20][0]), 2*mm_um(g[40][0])] == [a,b,op["size"][0]]
            else:
                w, h = op["size"]
                _path(item, layer, _rect(a,b,a+w,b+h))
    assert next(stream, None) is None


def _decode_labels(path, out):
    from PIL import Image
    import zxingcpp

    subprocess.run(["pdftoppm", "-r", "180", "-png", str(path), str(out / "label")], check=True)
    decoded = []
    for page in sorted(out.glob("label-*.png")):
        with Image.open(page) as image:
            for code in zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormat.QRCode):
                prefix, payload = code.text.split(":", 1)
                assert prefix == "formamill"
                decoded.append(tuple(unquote(component) for component in payload.split("/")))
    return decoded


def verify(path, *, qa=None):
    if not __debug__:
        raise RuntimeError("Verification requires Python assertions. Disable optimized mode.")
    with ZipFile(path) as archive:
        load = lambda name: json.loads(archive.read(name))
        manifest = load("manifest.json")
        p, c = load("project.json"), load("bom.json")
        rev = manifest["revision"]
        assert digest(c) == digest(compile_project(p)), "BOM differs from the project snapshot"
        assert digest(p) == rev and manifest["compiler_version"] == c["compiler_version"]
        assert len(set(archive.namelist())) == len(archive.namelist())
        assert set(manifest["files"]) | {"manifest.json"} == set(archive.namelist())
        for name, file_hash in manifest["files"].items():
            with archive.open(name) as member:
                assert file_digest(member, "sha256").hexdigest() == file_hash, name
        assert all(manifest[key] is False for key in ("machine_ready", "production_eligible"))
        assert manifest["status"] == "reference" and c["revision"] == rev
        for name in ("operations.json", "purchasing.json", "nesting.json", "validation-report.json",
                     "quote.json", "reference-dxf/index.json"):
            assert load(name)["revision"] == rev, name
        parts = {r["part_id"]: r for r in c["parts"] if r["in_draft_scope"] and r["classification"] == "make"}
        csv_data = list(csv.DictReader(io.StringIO(archive.read("parts.csv").decode("utf-8-sig"))))
        assert sorted(r["part_id"] for r in csv_data) == sorted(parts) == manifest["part_ids"]
        for row in csv_data:
            src = parts[row["part_id"]]
            assert row["material"] == src["material"] and row["grain"] == src["grain"] and row["quantity"] == "1"
            assert mm_um(row["thickness_mm"]) == src["finished"][2]
            for key in ("finished", "core", "blank"):
                assert [mm_um(row[f"{key}_{axis}_mm"]) for axis in "xy"] == src[key][:2]
            assert json.loads(row["operation_ids"]) == src["operation_ids"]
        ops = {op["operation_id"]: op for op in load("operations.json")["operations"]}
        assert list(ops.values()) == [op for op in c["operations"] if op["part_id"] in parts]
        index = load("reference-dxf/index.json")
        assert index["reference_only"] and index["unit"] == "mm"
        assert sorted(row["part_id"] for row in index["board_files"]) == sorted(parts)
        for entry in index["board_files"]:
            row = parts[entry["part_id"]]
            assert entry["mirrored"] == row["mirrored"] and entry["hand"] == row["hand"]
            expected = [opid for opid in row["operation_ids"] if not ops[opid]["validation_errors"]]
            assert entry["drawn_operations"] == expected
            invalid = [key for key in row["operation_ids"] if ops[key]["validation_errors"]]
            assert entry["flagged_invalid_operations"] == invalid
            entities = read_dxf(archive.read(entry["file"]))
            compare_geometry(entities, row, [ops[opid] for opid in row["operation_ids"]])
        n = verify_nesting(c, load("nesting.json"))
        native = "project.FCStd" in manifest["files"]
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            output = Path(qa) if qa else folder
            output.mkdir(parents=True, exist_ok=True)
            if native:
                with archive.open("project.FCStd") as snapshot:
                    assert read_native_project(snapshot) == (p, rev)
            for name in ("drawings", "labels", "quote"):
                file = output / f"{name}.pdf"
                assert file.name in manifest["files"]
                if not qa and name != "labels":
                    continue  # Already hashed. Only the label decoder needs a file on disk.
                with archive.open(file.name) as member, file.open("wb") as destination:
                    copyfileobj(member, destination)
                if name == "labels":
                    expected = sorted((manifest["project_id"], rev, pid) for pid in parts)
                    assert sorted(_decode_labels(file, output)) == expected
                elif qa:
                    subprocess.run(["pdftoppm", "-r", "85", "-png", str(file), str(output / name)], check=True)
    return {"revision": rev, "reference_only": True, "verified_files": len(manifest["files"]),
            "native_project": native, "dxfs": len(parts), "labels_decoded": len(parts),
            "operations": len(ops), "unresolved_operations": sum(bool(op["validation_errors"]) for op in ops.values()),
            "nesting": n}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("job", type=Path)
    p.add_argument("--qa", type=Path)
    p.add_argument("--against", type=Path, help="Check current project against the frozen package.")
    args = p.parse_args()
    result = verify(args.job, qa=args.qa)
    if args.against:
        current = digest(json.loads(args.against.read_text(encoding="utf-8")))
        result["current_project_revision"] = current
        result["artifact_state"] = "current" if current == result["revision"] else "stale"
    print(json.dumps(result, indent=2))
    if args.qa:
        (args.qa / "readback.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
