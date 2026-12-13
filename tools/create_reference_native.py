"""Create verified native snapshots for the synthetic acceptance fixtures."""
import json
from pathlib import Path
import sys

import FreeCAD as App

from formamill.fixtures import batch, syn_box, syn_edge, syn_ops
from formamill.freecad_host import new_document, verify_geometry


def main():
    base = Path(sys.argv[1])
    base.mkdir(parents=True, exist_ok=True)
    op_observations = []
    for create in (syn_box, syn_edge, syn_ops, batch):
        p = create()
        folder = base / p["id"]
        folder.mkdir(exist_ok=True)
        doc = new_document(p)
        expected = verify_geometry(doc)
        file = folder / "project.FCStd"
        doc.saveAs(str(file))
        App.closeDocument(doc.Name)
        doc = App.openDocument(str(file))
        assert verify_geometry(doc) == expected
        if p["id"] == "SYN_OPS":
            for name, to_world in (("left", lambda x: x), ("right", lambda x: 520-x)):
                board = next(obj for obj in doc.Objects if getattr(obj, "PartID", None) == f"{name}/board")
                for label, x, y, z, present in (
                    ("blind-hole opening", 35, 60, 14, False),
                    ("blind-hole floor", 35, 60, 3, True),
                    ("through-hole at midplane", 160, 45, 9, False),
                    ("back-groove void", 100, 123, 2, False),
                    ("back-groove intact face", 100, 123, 6, True),
                ):
                    point = [to_world(x), y, z]
                    actual = board.Shape.isInside(App.Vector(*point), 1e-6, False)
                    assert actual == present, (name, label, point)
                    op_observations.append({"board": name, "check": label, "point_mm": point,
                                            "expected_material": present, "actual_material": actual})
        App.closeDocument(doc.Name)
        for name, value in (("project", p), ("bom", expected)):
            (folder / f"{name}.json").write_text(json.dumps(value, indent=2)+"\n")
        print(p["id"], len(expected["parts"]), len(expected["operations"]))
    (base / "native-operation-checks.json").write_text(json.dumps(op_observations, indent=2)+"\n")


if __name__ == "__main__":
    main()
