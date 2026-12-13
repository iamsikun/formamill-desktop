"""Geometry-only DXF exchange for visual review. Never a CAM or controller program."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import ezdxf

from .domain import DesignError, POINT_OPS, RECT_OPS, compile_project, encode
from .dxf_import import panel_project
from .geometry import rect_path
from .job import _dxf_path
from .storage import load


def write_panel(target, row, operations):
    """One red outer loop. Signed group 39 follows the selected review convention."""
    x, y, t = row["finished"]
    doc = ezdxf.new("R2010", units=4)
    space = doc.modelspace()
    shape = row.get("outline") or {}

    def contour(path, depth, color):
        entity = _dxf_path(space, path, True, "0")
        entity.dxf.color = color
        entity.dxf.thickness = depth / 1000

    contour(shape.get("path", rect_path(0, 0, x, y)), -t, 1)
    for path in shape.get("cutouts", []):
        contour(path, -t, 5)
    for op in operations:
        if op["validation_errors"] or op["face"] not in ("front", "back"):
            raise DesignError(f"{op['operation_id']}: invalid or edge operations cannot be exchanged.")
        depth = op["depth"] * (-1 if op["face"] == "front" else 1)
        color = 3 if depth < 0 else 6
        if op["type"] == "pocket":
            contour(op["path"], depth, color)
        elif op["type"] in POINT_OPS:
            space.add_circle(tuple(n/1000 for n in op["at"]), op["size"][0]/2000,
                             dxfattribs={"color": color, "thickness": depth/1000})
        elif op["type"] in RECT_OPS:
            a, b = op["at"]
            w, h = op["size"]
            contour(rect_path(a, b, a+w, b+h), depth, color)
        else:
            raise DesignError(f"{op['operation_id']}: unsupported exchange operation.")
    doc.saveas(target)
    # Re-read every file before publishing. Keep exact operation semantics in the index.
    check = panel_project(target, t/1000, signed=True)["definitions"]["panel"]
    if (check["width"], check["depth"], check["height"]) != (x, y, t):
        raise DesignError("Exchange envelope changed during DXF readback.")
    pockets = check["operations"]["board"]
    cuts = check["board_outlines"]["board"]["cutouts"]
    expected = sorted((op["depth"], op["face"]) for op in operations if op["depth"] < t)
    if (sorted((op["depth"], op["face"]) for op in pockets) != expected or
            len(cuts) + len(pockets) != len(shape.get("cutouts", [])) + len(operations)):
        raise DesignError("Exchange depths or contour counts changed during DXF readback.")


def export(p, output):
    result = compile_project(p)
    ops = {o["operation_id"]: o for o in result["operations"]}
    parts = [r for r in result["parts"] if r["classification"] == "make" and r["in_draft_scope"]]
    if not parts:
        raise DesignError("Select a draft cut scope before exporting.")
    index = {"status": "reference", "machine_ready": False, "production_eligible": False,
             "revision": result["revision"], "project_id": p["id"],
             "basis": "Finished XY only, mm. Negative thickness front, positive back. "
                      "Verify face, depth, material and edging in CAM. Not a toolpath.",
             "boards": []}
    output = Path(output)
    if output.suffix.lower() != ".zip":
        raise DesignError("Choose a ZIP destination.")
    with TemporaryDirectory(dir=output.parent, prefix="fm-exchange-") as tmp:
        bundle = Path(tmp) / "review.zip"
        with ZipFile(bundle, "w") as z:
            for i, row in enumerate(parts, 1):
                target = Path(tmp) / f"review-{i:04}.dxf"
                operations = [ops[key] for key in row["operation_ids"]]
                write_panel(target, row, operations)
                data = target.read_bytes()
                z.writestr(ZipInfo(target.name), data, compress_type=ZIP_DEFLATED)
                index["boards"].append({"file": target.name, "sha256": sha256(data).hexdigest(),
                                        "board_um": row, "operations_um": operations})
            z.writestr(ZipInfo("review-index.json"), encode(index), compress_type=ZIP_DEFLATED)
        os.replace(bundle, output)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve() == args.project.resolve():
        parser.error("Choose a separate destination.")
    p = load(args.project)[0] if args.project.suffix.lower() == ".fmill" else json.loads(
        args.project.read_text(encoding="utf-8"))
    export(p, args.output)


if __name__ == "__main__":
    main()
