"""Release boundaries and explicit failure fixtures."""
from copy import deepcopy

import pytest

from formamill.agent_commands import build_candidate
from formamill.domain import DesignError, add, compile_project, definition, project
from formamill.fixtures import syn_box, syn_ops
from formamill.nesting import plan, verify
from formamill.review import require_machine_release


@pytest.mark.parametrize(("field", "value"), [
    ("width", -1), ("height", 0), ("depth", "560"), ("thickness", None), ("thickness", 450000),
    ("material", None), ("grain", "z"), ("back", 600000), ("classification", "factory_verified"),
    ("edge", {"top": {"x_min": {"sku": "REF_EDGE_1", "thickness": 1000}}}),
    ("shelves", {"s1": 900000}), ("doors", True),
])
def test_invalid_shape(field, value):
    p = syn_box()
    p["definitions"]["box"][field] = value
    with pytest.raises((DesignError, TypeError)):
        compile_project(p)


@pytest.mark.parametrize(("changes", "issue"), [
    ({"face": ""}, "UNKNOWN_OR_UNSUPPORTED_FACE"),
    ({"at": [0, 0]}, "OPERATION_OUT_OF_BOUNDS"),
    ({"depth": 18000}, "BLIND_DEPTH_REACHES_OTHER_FACE"),
    ({"source": ""}, "MISSING_OPERATION_SOURCE"),
    ({"type": "engraving"}, "UNSUPPORTED_OPERATION"),
])
def test_unusable_operation_is_retained(changes, issue):
    p = syn_ops()
    p["definitions"]["left"]["operations"]["board"][0].update(changes)
    report = compile_project(p)
    op = next(o for o in report["operations"] if o["operation_id"] == "left/board/op1")
    assert issue in op["validation_errors"]
    with pytest.raises(DesignError, match="requires"):
        require_machine_release(p)


def test_cross_face_operation_collision():
    p = syn_ops()
    original = p["definitions"]["left"]["operations"]["board"][0]
    p["definitions"]["left"]["operations"]["board"].append({**original, "face": "back"})
    c = compile_project(p)
    assert sum("OPERATION_CONFLICT" in op["validation_errors"] for op in c["operations"]) == 4


def test_draft_door_and_plumbing_clearance():
    p = project("SYN_VANITY")
    add(p, "v", definition("vanity", 600, 540, 720, back=6000, doors=2,
                           front_clearance=150000, plumbing_clearances={"back": [50000, 60000, 80000, 120000]}))
    reasons = {row["code"] for row in compile_project(p)["issues"]}
    assert {"DOOR_SWING_CLEARANCE", "PLUMBING_CLEARANCE_MISSING",
            "HARDWARE_MODEL_UNCONFIRMED", "MANUFACTURING_SCOPE_UNCONFIRMED"} <= reasons
    with pytest.raises(DesignError, match="requires"):
        require_machine_release(p)


def test_scope_duplicate_and_unknown_module():
    p = syn_box()
    for invalid in (["box", "box"], ["unknown"]):
        p["manufacturing_scope"] = invalid
        with pytest.raises(DesignError, match="scope"):
            compile_project(p)


def test_reference_stock_route_is_fail_closed():
    p = project("SYN_OVERSIZE")
    add(p, "long", definition("panel", 2700, 420, 18, grain="x"))
    c = compile_project(p)
    layout = plan(c)
    assert verify(c, layout)["unplaced"] == 1
    with pytest.raises(ValueError, match="reference nesting"):
        plan(c, {**layout["profile"], "classification": "factory"})
    with pytest.raises(DesignError, match="requires"):
        require_machine_release(p)


def test_a_batch_needs_units_and_known_commands():
    p = syn_box()
    untouched = deepcopy(p)
    op = {"action": "SetDimension", "target": "box", "field": "width", "value": 700}
    with pytest.raises(DesignError):
        build_candidate(p, [op])
    with pytest.raises(DesignError):
        build_candidate(p, [{**op, "unit": "mm"}, {"action": "Release"}])
    assert p == untouched


def test_existing_machining_issue_does_not_hide_a_new_invalid_operation():
    p = syn_ops()
    before = deepcopy(p)
    command = {"action": "SetDimension", "target": "left", "field": "width", "value": 250, "unit": "mm", "scope": "linked"}
    updated, _, change = build_candidate(p, [command])
    assert updated["definitions"]["left"]["width"] == 250000
    assert any(row["code"] == "UNSUPPORTED_OPERATION" for row in change["issues"]["existing"])
    _, _, change = build_candidate(p, [{**command, "value": 150}])
    new = [row for key in ("added", "worsened") for row in change["issues"][key]]
    assert any(row["code"] == "OPERATION_OUT_OF_BOUNDS" and row["subject"] == "left/board/op2" for row in new)
    assert p == before


def test_interfering_modules_report_both_board_ids():
    p = project("SYN_OVERLAP")
    add(p, "first", definition("panel", 600, 500, 18))
    add(p, "second", definition("panel", 600, 500, 18), (550, 0, 0))
    clash, = [r for r in compile_project(p)["issues"] if r["code"] == "DRAFT_INTERFERENCE"]
    assert clash["subject"] == "second/board" and clash["other"] == "first/board"
    assert clash["overlap_um"] == [50000, 500000, 18000]


def test_unsupported_outline_is_never_replaced_with_a_bounding_rectangle():
    p = syn_box()
    p["definitions"]["box"]["contour"] = {"type": "ellipse", "radii": [200000, 300000]}
    with pytest.raises(DesignError, match="rectangular board outlines"):
        compile_project(p)
