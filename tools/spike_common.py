"""Identical scenario, inputs and assertions for both native editor spikes."""
import csv
from copy import deepcopy
import json
from pathlib import Path

from formamill.domain import compile_project, duplicate, um
from formamill.fixtures import syn_f01, syn_f03


def run_trial(create, update, read, native_parts, undo, redo, save_reopen, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    p = syn_f03()
    doc = create(p)
    assert len(native_parts(doc)) == 8
    initial = compile_project(p)
    p["definitions"]["vanity"]["shelves"]["s1"] = um(270)
    p["definitions"]["vanity"]["operations"]["shelf-s1"] = [
        {"type": "blind_hole", "face": "front", "at": [um(50), um(60)], "size": [um(5)],
         "depth": um(8), "source": "REF_SPIKE"}]
    update(doc, p)
    old = compile_project(p)
    p["definitions"]["vanity"]["width"] = um(700)
    new = update(doc, p)
    before, after = [{row["part_id"]: row for row in c["parts"]} for c in (old, new)]
    assert before.keys() == after.keys()
    assert all(before[k]["edges"] == after[k]["edges"] and before[k]["material"] == after[k]["material"]
               for k in before)
    assert before["vanity/shelf-s1"]["finished"] == [560000, 516000, 18000]
    assert after["vanity/shelf-s1"]["finished"] == [660000, 516000, 18000]
    assert before["vanity/side-L"] == after["vanity/side-L"]
    assert len(native_parts(doc)) == len(new["parts"]) == 9
    single = deepcopy(p)
    duplicate(p, "vanity", (1100, 0, 0), independent=True, mirrored=True, new_id="mirror")
    p["definitions"][p["instances"]["mirror"]["definition"]]["width"] = um(620)
    p["manufacturing_scope"].append("mirror")
    mirrored = update(doc, p)
    assert len(native_parts(doc)) == 18
    assert next(r for r in mirrored["parts"] if r["part_id"] == "mirror/door-1")["hand"] == "right"
    assert next(r for r in mirrored["parts"] if r["part_id"] == "mirror/shelf-s1")["finished"][0] == 580000
    undo(doc)
    assert read(doc) == single and len(native_parts(doc)) == 9
    redo(doc)
    assert read(doc) == p and len(native_parts(doc)) == 18
    doc = save_reopen(doc, out / "F03")
    assert read(doc) == p and len(native_parts(doc)) == 18
    layout = syn_f01()
    room = create(layout)
    layout_c = compile_project(read(room))
    assert len(layout["instances"]) == 3 and len(native_parts(room)) == len(layout_c["parts"]) == 34
    assert "center/drawer-1-bottom" in native_parts(room)
    room = save_reopen(room, out / "F01")
    assert read(room) == layout and len(native_parts(room)) == 34
    for name, obj in (("project", p), ("bom", mirrored), ("operations", mirrored["operations"]),
                      ("F01-project", layout), ("F01-bom", layout_c)):
        (out / f"{name}.json").write_text(json.dumps(obj, indent=2) + "\n")
    with (out / "parts.csv").open("w", newline="", encoding="utf-8") as stream:
        csv_rows = csv.writer(stream)
        csv_rows.writerow(["part_id", "length_mm", "width_mm", "thickness_mm", "material"])
        for row in mirrored["parts"]:
            csv_rows.writerow([row["part_id"], *[n / 1000 for n in row["finished"]], row["material"]])
    return {"F03_initial_parts": len(initial["parts"]), "F03_with_shelf": len(before),
            "F03_mirror_parts": len(mirrored["parts"]), "F03_width_change_mm": [600, 700],
            "F01_modules": len(layout["instances"]), "F01_parts": len(layout_c["parts"]),
            "native_undo_redo": True, "native_save_reopen": True,
            "revision": mirrored["revision"], "operation_rows": len(mirrored["operations"]),
            "production_eligible": False}
