"""Run with FreeCAD's shipped Python and library on PYTHONPATH."""
import json
import math
import os
from pathlib import Path
import time

import FreeCAD as App

from formamill.freecad_host import apply_project, new_document, read_project, verify_geometry
from tools.spike_common import run_trial


def parts(doc):
    return {row["part_id"]: row for row in verify_geometry(doc)["parts"]}


def save_reopen(doc, base):
    path = base.with_suffix(".FCStd")
    doc.saveAs(str(path))
    App.closeDocument(doc.Name)
    return App.openDocument(str(path))


def main():
    out = Path(os.environ["FORMAMILL_TRIAL_OUT"])
    start = time.perf_counter()
    result = run_trial(new_document, apply_project, read_project, parts, lambda d: d.undo(),
                       lambda d: d.redo(), save_reopen, out)
    doc = App.openDocument(str(out / "F03.FCStd"))
    board = next(o for o in doc.Objects if getattr(o, "PartID", "") == "vanity/shelf-s1")
    expected = 660 * 516 * 18 - math.pi * 2.5**2 * 8
    assert abs(board.Shape.Volume - expected) < 0.01
    pose = board.Placement
    pose.Base = App.Vector(10, 0, 0)
    board.Placement = pose
    try:
        verify_geometry(doc)
    except ValueError:
        result["derived_geometry_drift_rejected"] = True
    else:
        raise AssertionError("CAD-only changes reached a valid export.")
    App.closeDocument(doc.Name)
    result.update(operation_geometry="Exact BREP blind hole", version=App.Version(), seconds=time.perf_counter() - start, native_geometry="Part::Feature")
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
