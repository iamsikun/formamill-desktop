"""Create a revision-bound review package. Shop release requires an approved adapter."""
from __future__ import annotations

import argparse
import csv
from functools import lru_cache
from hashlib import file_digest, sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

import ezdxf
from ezdxf.lldxf.tagwriter import TagWriter

from .domain import EDGE_FACES, PATH_OPS, compile_project, encode
from .drawings import cutting_diagrams, drawings, labels, mm, quote_pdf
from .geometry import bulge, segments
from .native_file import read_native_project
from .nesting import make_parts, ordered_cuts, plan, verify
from .quotation import estimate
from .router_nesting import plan_router, verify_router

EXPORTER = "formamill-reference-1"
APP_ID = "FORMAMILL"
COLUMNS = ["part_id", "definition_part_id", "module_id", "group", "role", "quantity",
           "material", "thickness_mm", "grain", "finished_x_mm", "finished_y_mm",
           "core_x_mm", "core_y_mm", "blank_x_mm", "blank_y_mm", "face_front",
           "edge_x_min", "edge_x_max", "edge_y_min", "edge_y_max", "operation_ids",
           "hand", "mirrored", "face_front_is", "thickness_status", "edge_status", "machining_status"]


def sha(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _add_file(archive, name, path, *, compression=ZIP_DEFLATED):
    """Hash the same chunks that go into the job. ZipInfo defaults to a fixed 1980 timestamp."""
    entry = ZipInfo(name)
    entry.compress_type = compression
    digest = sha256()
    with path.open("rb") as source:
        before = os.fstat(source.fileno())
        entry.file_size = before.st_size
        with archive.open(entry, "w") as destination:
            while chunk := source.read(256 * 1024):
                destination.write(chunk)
                digest.update(chunk)
        after = os.fstat(source.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError(f"{name} changed during export.")
    return digest.hexdigest()


def _add_bytes(archive, name, data):
    archive.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    return sha256(data).hexdigest()


def parts_csv(path, parts):
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for row in parts:
            writer.writerow([
                *[row[k] for k in COLUMNS[:7]], mm(row["finished"][2]), row["grain"],
                *[mm(n) for key in ("finished", "core", "blank") for n in row[key][:2]], "+local_z",
                *[encode(row["edges"][key]) if row["edges"][key] else "" for key in ("x_min", "x_max", "y_min", "y_max")],
                encode(row["operation_ids"]), row["hand"] or "", "yes" if row["mirrored"] else "no",
                row["faces"]["front_is"],
                *[(row.get("completeness") or {}).get(key, "") for key in ("thickness", "edges", "machining")],
            ])


def _mm(n):
    return n / 1000


def _dxf_path(space, path, closed, layer):
    """A FormaMill path (three-point arcs) as an LWPOLYLINE with bulges, in millimetres."""
    rows = [(_mm(a[0]), _mm(a[1]), 0, 0, bulge(a, m, b) if m else 0.0)
            for a, m, b in segments(path, closed)]
    if not closed:
        rows.append((_mm(path[-1][0]), _mm(path[-1][1]), 0, 0, 0.0))
    return space.add_lwpolyline(rows, format="xyseb", close=closed, dxfattribs={"layer": layer})


def _dxf_edge_hole(space, op, part, layer):
    """Edge holes are drawn in plan as their bore axis from the edge inward; the height above the back face and
    the diameter travel in XDATA."""
    x, y = part["finished"][:2]
    (u, v), depth = op["at"], op["depth"]
    start, end = {"x_min": ((0, u), (depth, u)), "x_max": ((x, u), (x - depth, u)),
                  "y_min": ((u, 0), (u, depth)), "y_max": ((u, y), (u, y - depth))}[op["face"]]
    entity = space.add_line(tuple(map(_mm, start)), tuple(map(_mm, end)), dxfattribs={"layer": layer})
    return entity, [(1040, _mm(op["size"][0])), (1040, _mm(v))]


def _dxf_kerf_slots(space, op, part, layer):
    x, y = part["finished"][:2]
    first = None
    for i in range(op["count"]):
        low = op["start"] + i * op["pitch"]
        x0, y0, x1, y1 = (0, low, x, low + op["width"]) if op["axis"] == "x" else (low, 0, low + op["width"], y)
        entity = space.add_lwpolyline([(_mm(x0), _mm(y0)), (_mm(x1), _mm(y0)), (_mm(x1), _mm(y1)),
                                       (_mm(x0), _mm(y1))], close=True, dxfattribs={"layer": layer})
        first = first or entity
    return first


def dxf_board(path, part, operations):
    """Write one standalone DXF with the same bytes as the corresponding review job member."""
    data, drawn, flagged = _dxf_board(part, operations)
    Path(path).write_bytes(data)
    return drawn, flagged


def _board_document(part, operations):
    doc = ezdxf.new("R2010", units=4)
    doc.header["$MEASUREMENT"] = 1
    doc.appids.new(APP_ID)
    space = doc.modelspace()
    x, y, t = map(_mm, part["finished"])
    doc.layers.new("FM_FINISHED_OUTLINE", dxfattribs={"color": 7})
    if part.get("outline"):
        outline = _dxf_path(space, part["outline"]["path"], True, "FM_FINISHED_OUTLINE")
        if part["outline"].get("cutouts"):
            doc.layers.new("FM_CUTOUT", dxfattribs={"color": 5})
            for index, cutout in enumerate(part["outline"]["cutouts"], 1):
                _dxf_path(space, cutout, True, "FM_CUTOUT").set_xdata(
                    APP_ID, [(1000, part["part_id"]), (1000, f"cutout_{index}"), (1040, t)])
    else:
        outline = space.add_lwpolyline([(0, 0), (x, 0), (x, y), (0, y)], close=True,
                                       dxfattribs={"layer": "FM_FINISHED_OUTLINE"})
    outline.set_xdata(APP_ID, [(1000, part["part_id"]), (1000, "finished_outline"),
                              (1040, t), (1070, int(part["mirrored"])), (1000, f"hand={part['hand'] or '-'}")])
    # Core (before edge banding) and blank (core plus allowance) in the same finished-outline frame.
    d = {k: _mm(v) for k, v in part["net_edge_deduction"].items()}
    allowance = _mm(part["allowance"])
    for layer, color, inset in (("FM_CORE_OUTLINE", 4, 0), ("FM_BLANK_OUTLINE", 8, -allowance)):
        doc.layers.new(layer, dxfattribs={"color": color})
        x0, y0 = d["x_min"] + inset, d["y_min"] + inset
        x1, y1 = x - d["x_max"] - inset, y - d["y_max"] - inset
        entity = space.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True,
                                      dxfattribs={"layer": layer})
        entity.set_xdata(APP_ID, [(1000, part["part_id"]), (1000, layer.lower()[3:]),
                                  (1040, round(x1 - x0, 3)), (1040, round(y1 - y0, 3))])
    drawn, flagged = [], []
    for op in operations:
        invalid = bool(op["validation_errors"])
        numeric = (isinstance(op.get("at"), list) and len(op["at"]) == 2 and isinstance(op.get("size"), list)
                   and len(op["size"]) in (1, 2) and all(type(v) is int for v in [*op["at"], *op["size"]]))
        face = str(op.get("face") or "noface").upper()
        layer = "FM_REVIEW_INVALID_OPERATION" if invalid else f"FM_{face}_{op['type'].upper()}"
        if layer not in doc.layers:
            doc.layers.new(layer, dxfattribs={"color": 6 if invalid else (3 if op["face"] == "front" else 1)})
        a, b = map(_mm, op["at"]) if numeric else (0.0, 0.0)
        extra = []
        if not invalid and op["face"] in EDGE_FACES:
            entity, extra = _dxf_edge_hole(space, op, part, layer)
        elif not invalid and op["type"] in PATH_OPS:
            entity = _dxf_path(space, op["path"], op["type"] == "pocket" or op["closed"], layer)
            if op["type"] == "mill_path":
                extra = [(1040, _mm(op["tool_diameter"])), (1000, f"side={op.get('side', 'on')}")]
        elif not invalid and op["type"] == "kerf_slots":
            entity = _dxf_kerf_slots(space, op, part, layer)
        elif not numeric:
            entity = space.add_point((a, b), dxfattribs={"layer": layer})
        elif len(op["size"]) == 1:
            entity = space.add_circle((a, b), _mm(op["size"][0]) / 2, dxfattribs={"layer": layer})
        else:
            w, h = map(_mm, op["size"])
            entity = space.add_lwpolyline([(a, b), (a+w, b), (a+w, b+h), (a, b+h)],
                                         close=True, dxfattribs={"layer": layer})
        depth = op.get("depth")
        entity.set_xdata(APP_ID, [(1000, op["operation_id"]), (1000, str(op.get("type"))),
                                  (1000, str(op.get("face"))),
                                  (1040, _mm(depth) if type(depth) is int else 0.0), *extra,
                                  *((1000, "INVALID:" + error) for error in op["validation_errors"])])
        if invalid:
            space.add_text(f"NOT MACHINABLE {op['operation_id']}: {', '.join(op['validation_errors'])}",
                           dxfattribs={"layer": layer, "height": 3.0, "insert": (a, b)})
            flagged.append(op["operation_id"])
        else:
            drawn.append(op["operation_id"])
    return doc, drawn, flagged


@lru_cache(maxsize=64)
def _shared_sections(key):
    """Text before and after ENTITIES, filled in by the first board with this key."""
    return []


def _dxf_text(doc):
    """The text ``doc.write`` produces. Boards share every section but ENTITIES when their layers and handles match,
    so write those tables once instead of once per board."""
    doc.commit_pending_changes()
    doc.update_all()
    key = (doc.entitydb.next_handle(), tuple((x.dxf.handle, x.dxf.name, x.dxf.color) for x in doc.layers))

    def export(*sections):
        stream = StringIO()
        writer = TagWriter(stream, write_handles=True, dxfversion=doc.dxfversion)
        for section in sections:
            section.export_dxf(writer)
        return stream.getvalue()

    shared = _shared_sections(key)
    if not shared:
        shared[:] = export(doc.header, doc.classes, doc.tables, doc.blocks), export(doc.objects) + "  0\nEOF\n"
    return shared[0] + export(doc.entities) + shared[1]


def _dxf_board(part, operations):
    # ezdxf records timestamps at both creation and serialization.
    previous = ezdxf.options.write_fixed_meta_data_for_testing
    ezdxf.options.write_fixed_meta_data_for_testing = True
    try:
        doc, drawn, flagged = _board_document(part, operations)
        text = _dxf_text(doc)
    finally:
        ezdxf.options.write_fixed_meta_data_for_testing = previous
    return doc.encode(text), drawn, flagged


def build(p, output, *, native=None, rates=None, catalog=None, remnants=()):
    """Write the review package. When the project carries a ``router_profile`` the package also holds a router
    layout (``router-nesting.json``, independently verified) and ``cutting-diagrams.pdf``; ``catalog`` and
    ``remnants`` feed its sheet sizes and remnant-first stock."""
    result = compile_project(p)
    output = Path(output)
    if native and output.exists() and output.samefile(native):
        raise ValueError("Choose a job output separate from the native project.")
    parts = make_parts(result)
    if not parts:
        raise ValueError("No draft manufacturing boards are selected.")
    pids = {row["part_id"] for row in parts}
    operations = [op for op in result["operations"] if op["part_id"] in pids]
    ops = {op["operation_id"]: op for op in operations}
    layout = plan(result, p.get("stock_profile"))
    layout["independent_verification"] = verify(result, layout)
    layout["ordered_cuts"] = ordered_cuts(layout)
    quotation = estimate(result, p.get("quote_rates") if rates is None else rates)
    warnings = [*result["issues"], *({"code": "PART_UNPLACED", "subject": row["part_id"]} for row in layout["unplaced"])]
    router = None
    if "router_profile" in p:
        router = plan_router(result, p["router_profile"], catalog, remnants)
        router["independent_verification"] = verify_router(result, router, catalog, remnants)
        warnings += [{"code": "PART_UNPLACED", "subject": row["part_id"], "layout": "router"}
                     for row in router["unplaced"]]
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="formamill-job-", dir=output.parent) as temp:
        base = Path(temp)
        archive = base / "package.tmp"
        files = {}
        with ZipFile(archive, "w") as zf:
            def add_json(name, obj):
                files[name] = _add_bytes(zf, name, (encode(obj) + "\n").encode("utf-8"))

            def generate(name, writer, *args):
                # Only CSV and PDF generators need a filesystem path, one at a time.
                path = base / name
                writer(path, *args)
                files[name] = _add_file(zf, name, path)
                path.unlink()

            if native:
                # FCStd is already a ZIP. Validate the exact snapshot we packed, even if the source is replaced.
                files["project.FCStd"] = _add_file(zf, "project.FCStd", Path(native), compression=ZIP_STORED)
                with zf.open("project.FCStd") as snapshot:
                    if read_native_project(snapshot) != (p, result["revision"]):
                        raise ValueError("Native project revision differs from the requested job.")
            add_json("project.json", p)
            add_json("bom.json", result)
            add_json("operations.json", {"revision": result["revision"], "unit": "um", "operations": operations})
            add_json("purchasing.json", {"revision": result["revision"], "items": result["purchasing"]})
            add_json("nesting.json", layout)
            if router is not None:
                add_json("router-nesting.json", router)
                if router["sheets"]:
                    generate("cutting-diagrams.pdf", cutting_diagrams, result, router)
            add_json("quote.json", quotation)
            add_json("validation-report.json", {
                "revision": result["revision"], "production_eligible": False, "machine_ready": False,
                "issues": warnings, "completeness_summary": result["completeness"],
                "completeness": [{"part_id": r["part_id"], **r["completeness"]} for r in parts if r.get("completeness")],
                "classified_items": result["classified_items"],
            })
            generate("parts.csv", parts_csv, parts)
            generate("drawings.pdf", drawings, {**result, "parts": [r for r in result["parts"] if r["in_draft_scope"]]})
            generate("labels.pdf", labels, result, parts)
            generate("quote.pdf", quote_pdf, result, quotation)
            dxf_rows = []
            for index, row in enumerate(parts, 1):
                name = f"reference-dxf/part-{index:04}.dxf"
                data, drawn, flagged = _dxf_board(row, [ops[oid] for oid in row["operation_ids"]])
                files[name] = _add_bytes(zf, name, data)
                dxf_rows.append({"file": name, "part_id": row["part_id"], "hand": row["hand"],
                                 "mirrored": row["mirrored"], "drawn_operations": drawn,
                                 "flagged_invalid_operations": flagged})
            add_json("reference-dxf/index.json", {
                "revision": result["revision"], "unit": "mm", "version": "AC1024", "reference_only": True,
                "basis": "Finished outline, core outline (before banding) and blank outline; front +Z; every board frame "
                         "is right-handed (mirrored boards are re-expressed, hand column says which); back operations "
                         "displayed from same XY coordinates; invalid operations on FM_REVIEW_INVALID_OPERATION only. "
                         "No controller mapping.",
                "board_files": dxf_rows,
            })
            manifest = {"schema_version": 1, "project_id": result["project_id"], "revision": result["revision"],
                        "rules_version": result["rules_version"], "compiler_version": result["compiler_version"],
                        "manufacturing_digest": result["manufacturing_digest"], "exporter": EXPORTER, "status": "reference",
                        "unit": "um", "production_eligible": False, "machine_ready": False, "machine_profile": None,
                        "part_ids": sorted(pids), "files": files}
            _add_bytes(zf, "manifest.json", (encode(manifest) + "\n").encode("utf-8"))
        os.replace(archive, output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--native", type=Path)
    parser.add_argument("--rates", type=Path)
    parser.add_argument("--catalog", type=Path, help="catalogue JSON for router sheet sizes and grain")
    parser.add_argument("--remnants", type=Path, help="remnant store (SQLite) whose available offcuts are used first")
    args = parser.parse_args()
    cat = None
    if args.catalog:
        from .catalog import load
        doc = json.loads(args.catalog.read_text(encoding="utf-8"))
        doc.pop("digest", None)
        cat = load(doc)
    stock = ()
    if args.remnants:
        from .remnants import available
        stock = available(args.remnants)
    manifest = build(json.loads(args.project.read_text(encoding="utf-8")), args.output, native=args.native,
                     rates=json.loads(args.rates.read_text(encoding="utf-8")) if args.rates else None,
                     catalog=cat, remnants=stock)
    print(f"{args.output}: {len(manifest['part_ids'])} review boards, revision {manifest['revision'][:16]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    main()
