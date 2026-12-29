"""Drilling, construction rules and router nesting reached through typed commands: shop settings from the window only,
named presets from a client, undo, unchanged digests, and what a client can read back."""
import json
from copy import deepcopy
from zipfile import ZipFile

import pytest

from formamill import production
from formamill.agent_commands import COMMANDS, COMMAND_SCHEMA, DESKTOP_ONLY, build_candidate
from formamill.agent_service import Journal, Service
from formamill.domain import DesignError, EditSession, add, compile_project, definition, project
from formamill.fixtures import batch, syn_box, syn_edge, syn_f01, syn_ops
from formamill.job import build
from formamill.joinery import REFERENCE
from formamill.nesting import REFERENCE as STOCK, plan
from formamill.router_nesting import DEFAULT, plan_router
from formamill.ui import make, production as view
from formamill.ui.inspector import board_view
from formamill.ui.proposals import summarize
from tests.test_agent_service import Doc, Host

PRESET = {"action": "SetJoineryPreset", "preset": "cam_dowel"}
ROUTER = {"action": "SetRouterProfile", "unit": "mm", "sizes": {"spacing": 10}}
RULES = {"action": "SetConstructionRules", "unit": "mm", "sizes": {"toe_setback": 60}}
DRILL = {"action": "SetJoineryRules", "unit": "mm", "sizes": {"cam_setback": 24}}
# Taken from the revision before these commands existed: a project without the keys must keep both digests.
UNCHANGED = {
    syn_box: ("ce5cecd0dcd369ce", "9511f940e2daef05"), syn_edge: ("54a65b4a0c2d63fb", "ba8f9023c67aec23"),
    syn_f01: ("1e0bc16c4eacfe3f", "d33e428d7dea8bdb"), syn_ops: ("ea73b1af712bd1aa", "3d6d464e880ef2b8"),
    batch: ("22819eab3b3f2a8a", "15f2a5b07e58367c"),
}


def cabinet():
    p = project("SYN_MAKE")
    add(p, "base", definition("base", 800, 560, 720, doors=2, toe=100_000, back=6_000, shelves=(350,)))
    p["manufacturing_scope"] = ["base"]
    return p


def edit(p, *commands):
    return build_candidate(p, list(commands), desktop=True)[0]


@pytest.mark.parametrize("fixture", UNCHANGED, ids=lambda f: f.__name__)
def test_projects_without_the_keys_keep_their_digests(fixture):
    c = compile_project(fixture())
    assert (c["revision"][:16], c["manufacturing_digest"][:16]) == UNCHANGED[fixture]


def test_only_the_named_preset_is_public():
    assert "SetJoineryPreset" in COMMANDS
    assert {"SetJoineryRules", "SetConstructionRules", "SetRouterProfile"} <= DESKTOP_ONLY
    assert not DESKTOP_ONLY & {row["properties"]["action"]["enum"][0] for row in COMMAND_SCHEMA["anyOf"]}
    for command in (DRILL, RULES, ROUTER, {"action": "SetJoineryRules", "remove": True}):
        with pytest.raises(DesignError):
            build_candidate(edit(cabinet(), PRESET), [command])
    for bad in ({"preset": "nails"}, {"preset": "dowel", "sizes": {"cam_depth": 1}}, {}):
        with pytest.raises(DesignError):
            build_candidate(cabinet(), [{"action": "SetJoineryPreset", **bad}])


@pytest.mark.parametrize("command, key", [(PRESET, "joinery"), (ROUTER, "router_profile"), (RULES, "rule_overrides")])
def test_each_setting_is_one_undoable_step(command, key):
    session = EditSession(cabinet())
    before = compile_project(session.current)["revision"]
    after = edit(session.current, command)

    def change(draft):
        draft.clear()
        draft.update(after)
    session.apply(change)
    assert key in session.current and len(session.past) == 1
    session.undo()
    assert key not in session.current and compile_project(session.current)["revision"] == before
    session.redo()
    assert session.current == after


def test_turning_a_setting_off_restores_the_revision():
    p = cabinet()
    for on, off in ((PRESET, {"action": "SetJoineryRules", "remove": True}),
                    (ROUTER, {"action": "SetRouterProfile", "remove": True}),
                    (RULES, {"action": "SetConstructionRules", "reset": True}),
                    (RULES, {**RULES, "sizes": {"toe_setback": 55}})):
        assert edit(p, on) != p and edit(p, on, off) == p


def test_a_preset_keeps_the_shops_own_sizes():
    p = edit(cabinet(), PRESET, DRILL, {"action": "SetJoineryPreset", "preset": "dowel"})
    assert p["joinery"] == {"rules": "REF_CONNECT_1", "overrides": {"cam_setback": 24_000, "connector": "dowel"}}
    assert edit(p, {"action": "SetJoineryRules", "reset": True})["joinery"]["overrides"] == {"connector": "dowel"}
    assert edit(p, PRESET)["joinery"]["overrides"] == {"cam_setback": 24_000}


def test_choosing_a_hinge_plate_moves_its_holes():
    p = edit(cabinet(), PRESET, view.plate_command("inline"))
    assert p["joinery"]["overrides"] == {"hinge_plate": "inline", "hinge_plate_setback": 21_000}
    assert edit(p, view.plate_command("cross")) == edit(cabinet(), PRESET)
    own = edit(cabinet(), PRESET, {**view.plate_command("inline"), "unit": "mm", "sizes": {"hinge_plate_setback": 28}})
    assert own["joinery"]["overrides"]["hinge_plate_setback"] == 28_000


def test_rules_change_the_boards_and_the_hinges():
    p = cabinet()
    table = compile_project(p)["rules"]["hinges_by_door_height"]
    three = edit(p, PRESET, view.hinges_command(table, 0, count=3))
    cups = [o for o in compile_project(three)["operations"]
            if o.get("generated") == "hinge-cup" and o["part_id"] == "base/door-1"]
    assert len(cups) == 3
    toe = next(r for r in compile_project(edit(p, RULES))["parts"] if r["role"] == "toe")
    assert toe["origin"][1] == 60_000
    lower = edit(p, view.hinges_command(table, 0, up_to=600_000))
    assert lower["rule_overrides"]["hinges_by_door_height"][0] == [600_000, 2]
    assert view.rules_view(lower, compile_project(lower))["summary"] == "1 changed from the reference"


@pytest.mark.parametrize("command", [
    {"action": "SetJoineryRules", "sizes": {"cam_depth": 12}},                               # no unit
    {"action": "SetJoineryRules", "unit": "mm"},                                             # nothing to change
    {"action": "SetJoineryRules", "unit": "mm", "sizes": {"cam_depth": 0}},
    {"action": "SetJoineryRules", "unit": "mm", "sizes": {"glue": 1}},
    {"action": "SetJoineryRules", "unit": "mm", "slide_positions": [165, 37]},
    {"action": "SetJoineryRules", "reset": True, "hinge_plate": "inline"},
    {"action": "SetConstructionRules", "unit": "mm", "sizes": {"drawer_top_margin": 5}},     # the kernel ignores it
    {"action": "SetConstructionRules", "unit": "mm", "hinges": [{"count": 2, "up_to": 900}]},
    {"action": "SetConstructionRules", "unit": "mm", "hinges": [{"count": 2, "up_to": 900}, {"count": 3, "up_to": 800}, {"count": 4}]},
    {"action": "SetRouterProfile", "unit": "mm", "sizes": {"spacing": -1}},
    {"action": "SetRouterProfile", "unit": "mm", "sizes": {"sheet_width": 8, "trim": 5}},
    {"action": "SetRouterProfile", "remove": True},                                          # already off
])
def test_bad_settings_are_refused(command):
    with pytest.raises(DesignError):
        edit(edit(cabinet(), PRESET), command)


def test_joinery_rules_need_drilling_on():
    with pytest.raises(DesignError, match="Turn on drilling"):
        edit(cabinet(), DRILL)


def test_router_starts_from_the_projects_sheet():
    p = edit(cabinet(), {"action": "SetStockProfile", "width": 2800, "height": 2070, "trim": 8, "kerf": 4, "unit": "mm"})
    p = edit(p, view.router_command(p, True))
    assert p["router_profile"] == {**DEFAULT, "sheet_width": 2_800_000, "sheet_height": 2_070_000, "trim": 8_000}
    assert compile_project(p)["manufacturing_digest"] != compile_project(edit(p, ROUTER))["manufacturing_digest"]
    assert "router_profile" not in edit(p, view.router_command(p, False))


@pytest.mark.parametrize("family, kw", [
    ("base", dict(doors=2, toe=100_000, back=6_000, shelves=(350,))), ("wall", dict(doors=2, back=6_000, shelves=(350,))),
    ("drawers", dict(drawers=3, toe=100_000, back=6_000)), ("open", dict(shelves=(300,), back=6_000)),
])
@pytest.mark.parametrize("preset", production.PRESETS)
@pytest.mark.parametrize("plate", ["cross", "inline"])
def test_ordinary_cabinets_drill_without_clashes(family, kw, preset, plate):
    p = project("SYN_DRILL")
    add(p, "c", definition(family, 800, 330 if family == "wall" else 560, 720, **kw))
    c = compile_project(edit(p, {"action": "SetJoineryPreset", "preset": preset}, view.plate_command(plate)))
    assert [o for o in c["operations"] if o.get("generated")]
    assert not [(o["operation_id"], o["validation_errors"]) for o in c["operations"] if o["validation_errors"]]


# ---------------------------------------------------------------------------------------------- MCP client

@pytest.fixture
def client(tmp_path):
    doc = Doc(cabinet())
    service = Service(Host(doc), Journal(tmp_path / "journal.sqlite"))
    binding = service.bind(doc)
    service.grant("client", binding["document"])
    return service, doc, binding


def test_client_proposes_a_preset_and_a_person_approves(client):
    service, doc, binding = client
    for command in (DRILL, RULES, ROUTER):
        assert not service.invoke("preview", {**binding, "commands": [command]}, "client")["ok"]
    preview = service.invoke("preview", {**binding, "commands": [PRESET]}, "client")["data"]
    assert preview["can_apply"] and "joinery" not in doc.project
    assert summarize(preview) == "Drilling: Off → Cams and dowels"
    commit = {"proposal": preview["proposal"], "idempotency_key": "k1"}
    assert service.invoke("commit", commit, "client")["error"]["code"] == "APPROVAL_REQUIRED"
    service.approve(preview["proposal"])
    assert service.invoke("commit", commit, "client")["ok"]
    assert doc.project["joinery"] == {"rules": "REF_CONNECT_1"}
    service.host.history(doc, "undo")
    assert doc.project == cabinet()


def test_client_reads_drilling_and_yield(client):
    service, doc, binding = client
    ask = {"document": binding["document"], "include": ["drilling", "nesting"]}
    plain = service.invoke("bill", {"document": binding["document"]}, "client")["data"]
    assert not {"drilling", "nesting"} & plain.keys()
    off = service.invoke("bill", ask, "client")["data"]
    assert off["drilling"]["preset"] is None and off["drilling"]["operations"] == []
    assert off["nesting"]["router"]["enabled"] is False and off["nesting"]["saw"]["sheets"] >= 1
    doc.project = edit(doc.project, PRESET, ROUTER)
    data = service.invoke("bill", ask, "client")["data"]
    compiled = compile_project(doc.project)
    assert len(data["drilling"]["operations"]) == len(compiled["operations"]) == sum(data["drilling"]["counts"].values())
    assert data["drilling"]["rules"]["hinge_plate"] == "cross" and data["drilling"]["joints"]
    expected = plan_router(compiled, doc.project["router_profile"])
    assert data["nesting"]["router"]["yield"] == expected["utilization"] > 0
    assert data["nesting"]["router"]["enabled"] is True
    saw = plan(compiled, None)
    assert data["nesting"]["saw"]["yield"] == saw["utilization"]
    blanks = {r["part_id"]: sorted(r["blank"][:2]) for r in data["parts"]}
    for kind in ("saw", "router"):
        read = data["nesting"][kind]
        parts = [q for s in read["layout"] for q in s["parts"]]
        assert {q["part_id"]: sorted((q["w"], q["h"])) for q in parts} == blanks and len(parts) == len(blanks)
        for s in read["layout"]:
            assert all(0 <= q["x"] and q["x"] + q["w"] <= s["size"][0] and 0 <= q["y"] and q["y"] + q["h"] <= s["size"][1]
                       for q in s["parts"] + s["offcuts"])
            for i, a in enumerate(s["parts"] + s["offcuts"]):
                for b in (s["parts"] + s["offcuts"])[:i]:
                    assert (a["x"] >= b["x"] + b["w"] or b["x"] >= a["x"] + a["w"]
                            or a["y"] >= b["y"] + b["h"] or b["y"] >= a["y"] + a["h"])
        area = sum(s["yield"] * s["size"][0] * s["size"][1] for s in read["layout"])
        assert area == pytest.approx(read["placed_area_um2"])
        assert sum(m["sheets"] for m in read["materials"]) == read["sheets"] == len(read["layout"])
    assert data["nesting"]["machine_ready"] is False and data["drilling"]["machine_ready"] is False
    json.dumps(data)


def test_client_compares_the_yield_of_its_own_proposal(client):
    service, doc, binding = client
    before = deepcopy(doc.project)
    change = {"action": "AdjustDimension", "target": next(iter(before["instances"])), "field": "width", "value": 200,
              "unit": "mm"}
    preview = service.invoke("preview", {**binding, "commands": [change]}, "client")["data"]
    ask = {"document": binding["document"], "include": ["nesting"]}
    now = service.invoke("bill", ask, "client")["data"]
    then = service.invoke("bill", {**ask, "proposal": preview["proposal"]}, "client")["data"]
    assert then["revision"] == now["revision"] and then["after_revision"] == preview["after_revision"]
    assert then["nesting"]["saw"]["placed_area_um2"] > now["nesting"]["saw"]["placed_area_um2"]
    assert doc.project == before
    service.grant("other", binding["document"])
    for owner, proposal in (("other", preview["proposal"]), ("client", "missing")):
        assert service.invoke("bill", {**ask, "proposal": proposal}, owner)["error"]["code"] == "PROPOSAL_NOT_FOUND"


def test_router_starts_from_the_grain_of_the_project_sheet():
    p = cabinet()
    p["stock_profile"] = {**STOCK, "grain_axis": "y"}
    assert edit(p, view.router_command(p, True))["router_profile"]["grain_axis"] == "y"
    estimate = production.nesting(p, compile_project(p))["router"]
    q = edit(p, view.router_command(p, True))
    assert estimate["yield"] == production.nesting(q, compile_project(q))["router"]["yield"]


# ---------------------------------------------------------------------------------------------- window and package

def test_window_shows_holes_and_the_router_result():
    p = cabinet()
    c = compile_project(p)
    assert view.drilling_view(p, c)["preset"] == "off"
    assert view.router_result(make.layout_for(p, c)) is None
    p = edit(p, PRESET, ROUTER)
    c = compile_project(p)
    shown = view.drilling_view(p, c)
    assert shown["preset"] == "cam_dowel" and shown["problem"] is None and shown["summary"] == "Reference values"
    side = board_view(p, c, "base/side-L")
    assert len(side["hole_marks"]) == len(side["operations"]) == sum(g["count"] for g in side["hole_groups"]) > 0
    assert any(g["text"] == "4 × Hinge plate · ⌀5 × 12 · Front" and g["generated"] for g in side["hole_groups"])
    assert any("along" in m for m in board_view(p, c, "base/bottom")["hole_marks"])
    result = view.router_result(make.layout_for(p, c))
    assert "% used" in result["text"] and result["problem"] is None
    assert sum(len(s["parts"]) for s in result["sheets"]) == len(c["parts"])
    small = edit(p, {"action": "SetRouterProfile", "unit": "mm", "sizes": {"sheet_width": 700, "sheet_height": 700}})
    assert "do not fit" in view.router_result(make.layout_for(small, compile_project(small)))["problem"]


def test_slide_positions_are_typed_as_a_list():
    assert view.slide_positions_command("37, 165，293")["slide_positions"] == [37, 165, 293]
    assert view.slide_positions_command("2", "in")["slide_positions"] == [50.8]
    with pytest.raises(ValueError):
        view.slide_positions_command("37, x")


def test_change_summaries():
    p = edit(cabinet(), PRESET)

    def said(before, *commands):
        return summarize({"change": build_candidate(before, list(commands), desktop=True)[2]})
    assert said(p, {"action": "SetJoineryPreset", "preset": "screw"}) == "Drilling: Cams and dowels → Screws"
    assert said(p, {"action": "SetJoineryRules", "remove": True}) == "Drilling: Cams and dowels → Off"
    assert said(p, DRILL) == "Drilling sizes changed"
    assert said(p, ROUTER) == "Router nesting changed" and said(p, RULES) == "Construction rules changed"


def test_reference_package_holds_the_drilled_nested_cabinet(tmp_path):
    p = cabinet()
    build(p, tmp_path / "before.zip")
    build(edit(p, PRESET, ROUTER), tmp_path / "after.zip")
    with ZipFile(tmp_path / "before.zip") as zf:
        assert json.loads(zf.read("operations.json"))["operations"] == [] and "router-nesting.json" not in zf.namelist()
    with ZipFile(tmp_path / "after.zip") as zf:
        assert len(json.loads(zf.read("operations.json"))["operations"]) > 20
        assert json.loads(zf.read("router-nesting.json"))["utilization"] > 0
        assert zf.read("cutting-diagrams.pdf").startswith(b"%PDF")
        manifest = json.loads(zf.read("manifest.json"))
    assert manifest["production_eligible"] is False and manifest["machine_ready"] is False


def test_every_reference_size_can_be_set():
    assert set(production.JOINERY_SIZES) == {k for k, v in REFERENCE["REF_CONNECT_1"].items() if type(v) is int}
    p = edit(cabinet(), PRESET)
    for key in production.JOINERY_SIZES:
        command = view.size_command("SetJoineryRules", key, REFERENCE["REF_CONNECT_1"][key] + 1_000)
        assert edit(p, command)["joinery"]["overrides"] == {key: REFERENCE["REF_CONNECT_1"][key] + 1_000}
