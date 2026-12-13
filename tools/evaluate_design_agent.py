"""Evaluate the new planning loop against independently specified draft and row cases."""
import argparse
import json
from pathlib import Path

from formamill.agent_commands import build_candidate
from formamill.agent_providers import Provider, load_config
from formamill.design_agent import measurements, run_turn
from formamill.domain import add, definition, project
from formamill.fixtures import syn_box


def context_for(p, selection):
    instances = []
    for iid, inst in p["instances"].items():
        shape = p["definitions"][inst["definition"]]
        instances.append({"id": iid, "name": iid, "family": shape["family"], "linked": [],
                          "position_um": inst["origin"],
                          "size_um": {k: shape[k] for k in ("width", "depth", "height", "thickness")}})
    return {"summary": {"instances": instances, "label": p["label"]},
            "selection": {"instances": selection, "boards": []}, "review": {"issues": []}, "neighbors": {}}


def cases():
    box = syn_box()
    yield "A01-en", box, ["box"], ["Make the selected cabinet 5 cm wider."], "en", {"box": 650000}, True
    yield "A01-zh", box, ["box"], ["把选中的柜子加宽 5 厘米"], "zh", {"box": 650000}, True
    row = project("row")
    for iid, width, x in (("left", 600, 0), ("middle", 700, 600), ("right", 800, 1300)):
        add(row, iid, definition("base", width, 560, 720), (x, 0, 0))
    yield ("A04-en", row, ["left", "middle", "right"],
           ["Keep the total width of the row and make the last two cabinets equally wide. Leave the first cabinet unchanged."],
           "en", {"left": 600000, "middle": 750000, "right": 750000}, True)
    yield ("A14-en", project("draft"), [], ["Create a base cabinet named box, width 600 mm, depth 400 mm, height 720 mm."],
           "en", {"box": 600000}, False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--endpoint")
    parser.add_argument("--model")
    args = parser.parse_args()
    provider = Provider(load_config(endpoint=args.endpoint, model=args.model))
    rows = []
    for key, p, selection, turns, language, expected, shortcuts in cases():
        row = {"id": key, "expected_widths_um": expected, "pass": False}
        try:
            plan, runtime = run_turn(provider, context_for(p, selection), turns, language=language, allow_shortcuts=shortcuts)
            row.update(plan=plan, runtime=runtime)
            if plan["status"] == "propose":
                after, _, change = build_candidate(p, plan["commands"], allowed_measurements=measurements(turns))
                actual = {key: after["definitions"][value["definition"]]["width"]
                          for key, value in after["instances"].items()}
                row.update(actual_widths_um=actual, measurements=change["measurements"])
                row["pass"] = actual == expected
        except ValueError as exc:
            row["error"] = str(exc)
        rows.append(row)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({row["id"]: row["pass"] for row in rows}))
    if not all(row["pass"] for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
