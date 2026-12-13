"""Frozen edit table for S-04. Numeric targets use micrometres."""
from copy import deepcopy

import pytest

from formamill.domain import DesignError, EditSession, add, compile_project, definition, detach, duplicate, resize_run
from formamill.fixtures import syn_box, syn_f01


@pytest.mark.parametrize(("edit", "target", "expected"), [
    ({"width": 700000}, "top", (664000, 560000, 18000)),
    ({"depth": 600000}, "side-L", (720000, 600000, 18000)),
    ({"height": 760000}, "side-R", (760000, 560000, 18000)),
    ({"thickness": 19000}, "top", (562000, 560000, 19000)),
    ({"shelves": {"s1": 360000, "s2": 530000}}, "shelf-s2", (560000, 520000, 18000)),
    ({"shelves": {"s1": 400000}}, "shelf-s1", (560000, 520000, 18000)),
    ({"shelves": {}}, "shelf-s1", None),
    ({"doors": 2}, "door-2", (297000, 716000, 18000)),
    ({"drawers": 2, "shelves": {}}, "drawer-2-front", (596000, 357000, 18000)),
    ({"back": 6000}, "back", (564000, 684000, 6000)),
    ({"toe": 70000}, "toe", (564000, 70000, 18000)),
])
def test_frozen_structural_edit(edit, target, expected):
    p = syn_box()
    session = EditSession(p)
    prior = compile_project(p)
    new = session.apply(lambda doc: doc["definitions"]["box"].update(edit))
    role = next((row for row in new["parts"] if row["role"] == target), None)
    assert (tuple(role["finished"]) if role else None) == expected
    if edit == {"shelves": {"s1": 400000}}:
        assert role["origin"][2] == 400000
    if target != "side-R" and not any(k in edit for k in ("width", "depth", "height", "thickness", "toe")):
        assert next(r for r in prior["parts"] if r["role"] == "side-R") == next(
            r for r in new["parts"] if r["role"] == "side-R")


def test_12_corner_filler():
    p = syn_box()
    add(p, "filler", definition("panel", 40, 720, 18, orientation="vertical"), (600, 0, 0))
    p["definitions"]["filler"]["width"] = 55000
    assert next(r for r in compile_project(p)["parts"] if r["part_id"] == "filler/board")["finished"] == [55000, 720000, 18000]


def test_13_move():
    p = syn_box()
    p["instances"]["box"]["origin"] = [123000, 33000, 1000]
    assert next(r for r in compile_project(p)["parts"] if r["role"] == "bottom")["origin"] == (141000, 33000, 1000)


def test_14_orthogonal_rotation():
    p = syn_box()
    p["instances"]["box"]["turn"] = 1
    assert next(r for r in compile_project(p)["parts"] if r["role"] == "bottom")["axes"] == [(0, 1, 0), (-1, 0, 0), (0, 0, 1)]


def test_15_mirror_changes_handedness():
    p = syn_box()
    p["instances"]["box"]["mirror"] = True
    r = next(r for r in compile_project(p)["parts"] if r["role"] == "side-L")
    # Mirrored side-L becomes a right-hand side in the same right-handed frame as a native side-R.
    native = next(r for r in compile_project(syn_box())["parts"] if r["role"] == "side-R")
    assert r["hand"] == "right" and r["origin"][0] == 600000
    assert r["axes"] == native["axes"] and r["axes"][2] == (-1, 0, 0)


def test_16_linked_instances_change_together():
    p = syn_box()
    duplicate(p, "box", (650, 0, 0), new_id="linked")
    p["definitions"]["box"]["width"] = 700000
    assert {r["part_id"]: r["finished"][0] for r in compile_project(p)["parts"] if r["role"] == "top"} == {
        "box/top": 664000, "linked/top": 664000}


def test_17_detach_instance():
    p = syn_box()
    duplicate(p, "box", (650, 0, 0), new_id="copy")
    detach(p, "copy")
    p["definitions"]["box"]["width"] = 700000
    assert {r["part_id"]: r["finished"][0] for r in compile_project(p)["parts"] if r["role"] == "top"} == {
        "box/top": 664000, "copy/top": 564000}


def test_18_delete():
    p = syn_box()
    duplicate(p, "box", (650, 0, 0), independent=True, new_id="delete-me")
    del p["instances"]["delete-me"]
    assert {r["module_id"] for r in compile_project(p)["parts"]} == {"box"}


def test_19_undo_redo_atomic():
    p = syn_box()
    s = EditSession(p)
    s.apply(lambda x: x["definitions"]["box"].update(width=650000, height=750000))
    after = deepcopy(s.current)
    s.undo()
    assert s.current == p
    s.redo()
    assert s.current == after


def test_20_locked_row_allocation():
    p = syn_f01()
    with pytest.raises(DesignError, match="allocation"):
        resize_run(p, ["left", "center", "right"], 3200, locked=["center"])
    resize_run(p, ["left", "center", "right"], 3200, locked=["center"], allocation="equal")
    assert [p["definitions"][k]["width"] for k in ("left", "center", "right")] == [1100000, 1000000, 1100000]
    assert p["instances"]["right"]["origin"] == [2100000, 0, 0]
