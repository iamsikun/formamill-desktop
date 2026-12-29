"""Dividers, hanging rails, mixed fronts, corner units, wall fit and the starter catalogue."""
from itertools import combinations

import pytest

from formamill import catalog, geometry, starter
from formamill.agent_commands import MAX_COMMANDS, build_candidate
from formamill.domain import DesignError, _occupied_box, compile_project, digest, project
from formamill.fixtures import syn_box, syn_f01

BASE = {"action": "Insert", "id": "A", "family": "wardrobe", "width": 1200, "depth": 580, "height": 2100, "unit": "mm"}
ON = {"target": "A", "unit": "mm"}


def make(*commands, **insert):
    p = project("job-test")
    return build_candidate(p, [{**BASE, **insert}, *commands])


def boxes(row):
    """The solid as boxes: a shaped board is cut along the lines of its outline."""
    if "outline" not in row:
        return [_occupied_box(row)]
    path = row["outline"]["path"]
    region = geometry.closed_polygon(path)
    xs, ys = (sorted({v[k] for v in path}) for k in (0, 1))
    out = []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            if geometry.contains(region, (x0 + x1) / 2, (y0 + y1) / 2):
                origin = [o + x0 * u + y0 * v for o, u, v in zip(row["origin"], *row["axes"][:2])]
                out.append(_occupied_box({**row, "origin": origin, "finished": [x1 - x0, y1 - y0, row["finished"][2]]}))
    return out


def assert_solid(compiled):
    """No two boards of a design share any space, and no operation is invalid."""
    for a, b in combinations(compiled["parts"], 2):
        for u in boxes(a):
            for v in boxes(b):
                overlap = [min(i[1], j[1]) - max(i[0], j[0]) for i, j in zip(u, v)]
                assert min(overlap) <= 0, (a["part_id"], b["part_id"], overlap)
    assert not [op for op in compiled["operations"] if op["validation_errors"]]


def roles(compiled):
    return {r["role"]: r for r in compiled["parts"]}


def test_new_fields_leave_old_projects_alone():
    for p in (syn_box(), syn_f01()):
        for d in p["definitions"].values():
            assert not {"dividers", "rails", "corner", "drawer_zone", "shelf_bays"} & d.keys()
    before = project("job-test")
    p, _, _ = make()
    q, _, _ = build_candidate(p, [
        {"action": "SetDivider", "divider": "d1", "value": 600, **ON}, {"action": "SetRail", "rail": "r1", "value": 1900, "bay": 2, **ON},
        {"action": "RemoveRail", "target": "A", "rail": "r1"}, {"action": "RemoveDivider", "target": "A", "divider": "d1"},
        {"action": "SetHardware", "target": "A", "kind": "hinges", "model": "BLUM_71B3550"},
        {"action": "SetHardware", "target": "A", "kind": "hinges", "model": "none"}])
    assert digest(q) == digest(p) and digest(before) != digest(p)


@pytest.mark.parametrize("turn,mirror", [(0, False), (1, False), (2, True), (3, True)])
def test_wardrobe_with_bays_rails_and_drawers(turn, mirror):
    p, c, _ = make(
        {"action": "SetFront", "target": "A", "front": "mixed", "count": 2, "drawers": 2, "drawer_height": 400,
         "drawers_at": "bottom", "unit": "mm"},
        {"action": "SetDivider", "divider": "d1", "value": 500, **ON},
        {"action": "AddShelf", "shelf": "s1", "value": 1700, **ON},
        {"action": "AddShelf", "shelf": "s2", "value": 1000, "bay": 1, **ON},
        {"action": "SetRail", "rail": "r1", "value": 1600, "bay": 2, **ON},
        {"action": "SetConstruction", "field": "toe", "value": 80, **ON},
        {"action": "Rotate", "target": "A", "quarter_turns": turn}, {"action": "Mirror", "target": "A", "mirrored": mirror})
    assert_solid(c)
    r = roles(c)
    assert {"mid", "divider-d1", "shelf-s1-1", "shelf-s1-2", "shelf-s2", "rail-r1", "door-1", "door-2",
            "drawer-1-front", "drawer-2-front"} <= r.keys()
    assert r["rail-r1"]["finished"][0] == 1_200_000 - 18_000 - 518_000
    assert r["rail-r1"]["classification"] == "purchased"
    tops = sorted(_occupied_box(r[k])[2] for k in ("drawer-1-front", "drawer-2-front", "door-1"))
    assert [b[0] - a[1] for a, b in zip(tops, tops[1:])] == [2000, 2000]      # one even gap between all fronts
    assert tops[0][0] == 82_000 and tops[-1][1] == 2_098_000
    p["joinery"] = {"rules": "REF_CONNECT_1"}
    drilled = compile_project(p)
    pins = [op for op in drilled["operations"] if op.get("generated") == "shelf-pin"]
    assert len(pins) == 3 * 4 and {op["part_id"].split("/")[1] for op in pins} == {"side-L", "side-R", "divider-d1"}
    assert {op["face"] for op in pins if "divider" in op["part_id"]} == {"front", "back"}
    assert not [op for op in drilled["operations"] if op.get("generated") == "shelf-pin" and op["validation_errors"]]


def test_drawer_over_door_base():
    _, c, _ = make({"action": "SetFront", "target": "A", "front": "mixed", "count": 2}, family="base", width=800, height=720)
    assert_solid(c)
    r = roles(c)
    assert _occupied_box(r["drawer-1-front"])[2][0] > _occupied_box(r["door-1"])[2][1]


@pytest.mark.parametrize("turn,mirror", [(0, False), (1, True), (2, False), (3, True)])
@pytest.mark.parametrize("back", [0, 9])
def test_l_corner(turn, mirror, back):
    p, c, _ = make(
        {"action": "SetConstruction", "field": "back", "value": back, **ON},
        {"action": "SetConstruction", "field": "toe", "value": 100, **ON},
        {"action": "AddShelf", "shelf": "s1", "value": 400, **ON},
        {"action": "Rotate", "target": "A", "quarter_turns": turn}, {"action": "Mirror", "target": "A", "mirrored": mirror},
        family="corner", width=900, depth=900, height=720, doors=2, corner="L")
    assert_solid(c)
    r = roles(c)
    assert len(r["bottom"]["outline"]["path"]) == 6 and "outline" in r["shelf-s1"] and "outline" in r["top"]
    kinds = {row["kind"]: row["quantity"] for row in c["purchasing"]}
    assert kinds["hinges"] == kinds["folding-hinges"] == 2
    p["joinery"] = {"rules": "REF_CONNECT_1"}
    drilled = compile_project(p)
    bad = [(op["operation_id"], op["validation_errors"]) for op in drilled["operations"] if op["validation_errors"]]
    assert not bad
    assert not [i for i in drilled["issues"] if i["code"] == "HINGE_PLATE_TARGET_MISSING"]


def test_blind_corner_has_one_door_hinged_away_from_the_corner():
    _, c, _ = make(family="corner", width=1000, depth=560, height=720, doors=1, corner="blind", corner_size=560)
    assert_solid(c)
    r = roles(c)
    assert r["blind-panel"]["finished"][0] == 556_000 and r["door-1"]["hand"] == "right"
    assert _occupied_box(r["door-1"])[0][0] - _occupied_box(r["blind-panel"])[0][1] == 2000


@pytest.mark.parametrize("command,words", [
    ({"action": "SetDivider", "divider": "d1", "value": 1190, **ON}, "Divider position"),
    ({"action": "SetRail", "rail": "r1", "value": 2090, **ON}, "Hanging rail height"),
    ({"action": "SetRail", "rail": "r1", "value": 1500, "bay": 2, **ON}, "Bay"),
    ({"action": "SetFront", "target": "A", "front": "doors", "count": 2, "drawers": 1}, "mixed"),
    ({"action": "SetHardware", "target": "A", "kind": "hinges", "model": "BLUM_563H"}, "not for hinges"),
    ({"action": "SetDivider", "target": "A", "divider": "d1", "value": 500}, "missing required fields: unit"),
])
def test_impossible_requests_say_why(command, words):
    with pytest.raises(DesignError, match=words) as error:
        make(command)
    assert "commands[1]" in str(error.value) or "Bay" in words or "position" in words or "height" in words


def test_starter_catalogue_is_valid_and_reference_only():
    loaded = catalog.load(starter.CATALOG)
    assert loaded["status"] == "reference" and {row["status"] for row in loaded["materials"] + loaded["hardware"]} == {"reference"}
    from formamill.render.palette import BY_SKU
    from formamill.ui.catalog import MATERIAL
    assert starter.MATERIALS.keys() <= BY_SKU.keys() & MATERIAL.keys()


def test_chosen_slides_size_the_drawer_box():
    def drawer(model):
        _, c, _ = make({"action": "SetHardware", "target": "A", "kind": "slide-pairs", "model": model},
                       family="drawers", width=600, depth=560, height=720, drawers=3)
        assert_solid(c)
        line = next(row for row in c["purchasing"] if row["kind"] == "slide-pairs")
        return roles(c)["drawer-1-bottom"]["finished"][0], line
    width, line = drawer("BLUM_563H")
    assert width - 2 * 12_000 == 564_000 - 42_000 and line["length_um"] == 457_200 and line["sku"] == "BLUM_563H"
    width, line = drawer("ACCURIDE_3832")
    assert width == 564_000 - 2 * 12_700 and line["length_um"] == 400_000


def test_chosen_hinge_sets_its_cup():
    p, _, _ = make({"action": "SetHardware", "target": "A", "kind": "hinges", "model": "BLUM_71B3550"}, doors=2)
    p["joinery"] = {"rules": "REF_CONNECT_1"}
    assert {op["depth"] for op in compile_project(p)["operations"] if op.get("generated") == "hinge-cup"} == {13_000}


def test_real_board_needs_its_own_thickness():
    board = {"action": "SetMaterial", "target": "A", "surface": "body", "material": "EGGER_W1000_ST9_18"}
    _, c, _ = make(board)
    assert roles(c)["side-L"]["material"] == "EGGER_W1000_ST9_18"
    with pytest.raises(DesignError, match="18 mm thick"):
        make({"action": "SetDimension", "field": "thickness", "value": 16, **ON}, board)


def fit(room, **insert):
    _, c, _ = make({"action": "SetRoom", "unit": "mm", **room}, **insert)
    return {i["code"]: i for i in c["issues"] if i["code"].startswith("WALL_")}


def test_wall_fit():
    room = {"width": 3000, "depth": 3000, "height": 2400}
    assert not fit(room)
    assert set(fit({**room, "width": 1100})) == {"WALL_FIT_WIDTH"}
    assert set(fit({**room, "height": 2050})) == {"WALL_FIT_HEIGHT"}
    window = {"wall": "back", "kind": "window", "at": 1000, "size": [900, 1000], "sill": 1000}
    assert fit({**room, "openings": [window]})["WALL_OPENING_BLOCKED"]["subject"] == "A"
    assert not fit({**room, "openings": [window]}, height=900)                       # it ends below the sill
    assert not fit({**room, "openings": [{**window, "at": 2200, "size": [700, 1000]}]})
    door = {"wall": "left", "kind": "door", "at": 100, "size": [800, 2000]}
    assert not fit({**room, "openings": [door]})
    assert fit({**room, "openings": [door], "offset": 2000})["WALL_OPENING_BLOCKED"]["other"] == "opening-1"


def test_wall_fit_never_changes_the_cut_list():
    p, c, _ = make()
    q, d, _ = build_candidate(p, [{"action": "SetRoom", "unit": "mm", "width": 1000, "depth": 3000, "height": 2400}])
    assert d["manufacturing_digest"] == c["manufacturing_digest"] and len(d["issues"]) > len(c["issues"])


def test_a_whole_room_in_one_preview():
    commands = [{**BASE, "id": f"C{n}", "position": [n % 40 * 1200, n // 40 * 3000, 0]} for n in range(120)]
    commands += [{"action": "SetMaterial", "target": f"C{n}", "surface": "front", "material": "REF_OAK_18"} for n in range(120)]
    p, _, _ = build_candidate(project("job-test"), commands)
    assert len(p["instances"]) == 120 and MAX_COMMANDS >= 240
    with pytest.raises(DesignError, match=r"commands\[1\] SetMaterial: An object is missing"):
        build_candidate(project("job-test"), [commands[0], {**commands[-1]}])
    with pytest.raises(DesignError, match="use one of SetDimension"):
        build_candidate(project("job-test"), [{"action": "Explode"}])


def test_inspector_commands_and_summary_text():
    from formamill.ui import inspector as ui
    from formamill.ui.catalog import board_name
    from formamill.ui.library import insert_commands

    p, _, _ = make()

    def step(command):
        nonlocal p
        p, compiled, _ = build_candidate(p, [command])
        return compiled

    step(ui.front_command(p, "A", "mixed", 2))
    step(ui.mixed_command(p, "A", drawers=3, height=600_000, at="bottom"))
    step(ui.add_divider_command(p, "A"))
    step(ui.add_rail_command(p, "A"))
    step(ui.add_rail_command(p, "A"))
    compiled = step(ui.room_command(width=1_000_000))
    d = p["definitions"]["A"]
    assert (d["drawers"], d["drawer_zone"]) == (3, {"height": 600_000, "at": "bottom"})
    assert [r["bay"] for r in d["rails"].values()] == [1, 2] and "WALL_FIT_WIDTH" in {i["code"] for i in compiled["issues"]}
    view = ui.cabinet_view(p, compiled, "A")
    assert view["front"] == "mixed" and [kind for kind, *_ in view["hardware"]] == ["hinges", "slide-pairs"]
    step(ui.remove_interior_command(p, "A", "divider", "d1"))
    assert p["definitions"]["A"]["rails"]["r2"].get("bay", 0) == 0
    step(ui.room_command(remove=True))
    assert "staging" not in p
    assert board_name("shelf-s1-2") == "Shelf 1-2" and board_name("rail-r1", "zh-Hans") == "挂衣杆 1"
    run = build_candidate(p, insert_commands(p, "corner", "C-01"))[0]
    assert run["instances"]["C-01"]["mirror"] and run["instances"]["C-01"]["origin"] == [1_200_000, -340_000, 0]
    alone = build_candidate(project("job-x"), insert_commands(project("job-x"), "corner", "C-01"))[0]
    assert not alone["instances"]["C-01"]["mirror"]


def test_a_new_cabinet_is_not_blocked_by_what_is_still_undecided():
    from formamill.agent_commands import COMMANDS, WARNING_CODES
    from formamill.ui.issues import KIND_OF

    for family in ("base", "wall", "wardrobe", "open", "vanity", "drawers", "corner", "panel", "worktop"):
        _, _, changes = build_candidate(project("job-x"), [
            {"action": "Insert", "id": "N", "family": family, "width": 900, "depth": 560,
             "height": 18 if family in ("panel", "worktop") else 720, "unit": "mm"}])
        assert not [r for key in ("added", "worsened") for r in changes["issues"][key] if r["severity"] == "error"], family
    # A warning is never an invalid design, except the wall checks, which carry their own severity.
    assert not {code for code in WARNING_CODES if KIND_OF[code] == "invalid"} and "Insert" in COMMANDS
    _, _, clash = build_candidate(project("job-x"), [
        {"action": "Insert", "id": n, "family": "base", "width": 600, "depth": 560, "height": 720, "unit": "mm",
         "position": [x, 0, 0]} for n, x in (("A", 0), ("B", 300))])
    assert "DRAFT_INTERFERENCE" in {r["code"] for r in clash["issues"]["added"] if r["severity"] == "error"}


def test_drilling_follows_the_hinge_plate_rule_on_corners():
    from formamill.domain import compile_project

    def insert(corner, width, depth):
        return {"action": "Insert", "id": "C", "family": "corner", "width": width, "depth": depth, "height": 720,
                "doors": 2 if corner == "L" else 1, "corner": corner, "corner_size": 560, "unit": "mm"}
    for corner, width, depth in (("L", 900, 900), ("blind", 1000, 560)):
        for mirrored in (False, True):
            p, _, _ = build_candidate(project("job-x"), [insert(corner, width, depth),
                                                         {"action": "Mirror", "target": "C", "mirrored": mirrored},
                                                         {"action": "SetJoineryPreset", "preset": "cam_dowel"}])
            for plate, setback in (("cross", 37_000), ("inline", 21_000)):
                p["joinery"]["overrides"] = {"hinge_plate": plate, "hinge_plate_setback": setback}
                compiled = compile_project(p)
                rows = [op for op in compiled["operations"] if op["generated"] == "hinge-plate"]
                assert {op["part_id"] for op in rows} == {"C/side-R"} and len(rows) == 4
                fronts, heights = {op["at"][1] for op in rows}, sorted({op["at"][0] for op in rows})
                assert fronts == ({37_000} if plate == "cross" else {21_000, 53_000})
                assert len(heights) == (4 if plate == "cross" else 2)
                if plate == "cross":
                    assert heights[1] - heights[0] == heights[3] - heights[2] == 32_000
                assert not [op for op in compiled["operations"] if op.get("validation_errors")]
                missing = [i["subject"] for i in compiled["issues"] if i["code"] == "HARDWARE_DRILLING_UNDEFINED"]
                assert missing == (["C/folding-hinges"] if corner == "L" else [])


def test_every_board_is_nested_on_its_own_sheet(tmp_path):
    from copy import deepcopy
    import json
    from zipfile import ZipFile

    from formamill import nesting, router_nesting
    from formamill.job import build
    from formamill.production import nesting as report
    from formamill.ui import make as view

    insert = {"action": "Insert", "family": "wardrobe", "width": 900, "depth": 580, "height": 2100, "unit": "mm", "doors": 2}
    p, compiled, _ = build_candidate(project("job-x"), [
        {**insert, "id": "A"}, {**insert, "id": "B", "position": [2000, 0, 0]},
        {"action": "SetMaterial", "target": "A", "surface": "body", "material": "EGGER_H3303_ST10_18"},
        {"action": "SetMaterial", "target": "A", "surface": "front", "material": "EGGER_W1000_ST9_18"}])
    saw = nesting.plan(compiled)
    nesting.verify(compiled, saw)
    router = router_nesting.plan_router(compiled)
    router_nesting.verify_router(compiled, router)
    for layout in (saw, router):
        sheets = {(s["material"], s["thickness"]): (s["width"], s["height"], s["grain"]) for s in layout["sheets"]}
        assert sheets["EGGER_H3303_ST10_18", 18_000] == (2_800_000, 2_070_000, "x")
        assert sheets["EGGER_W1000_ST9_18", 18_000] == (2_800_000, 2_070_000, "none")
        assert sheets["REF_WHITE_18", 18_000] == (2_440_000, 1_220_000, "x")
        assert not layout["unplaced"] and layout["full_stock_area_um2"] == sum(s["width"] * s["height"] for s in layout["sheets"])
    assert {a["material"] for a in router["assumptions"]} == {"REF_WHITE_18"}
    # The project's sheet, kerf and trim: only the size gives way to the maker's.
    small = nesting.plan(compiled, {**nesting.REFERENCE, "width": 700_000, "height": 700_000, "kerf": 4_000, "trim": 8_000})
    nesting.verify(compiled, small)
    assert {row["part_id"].split("/")[0] for row in small["unplaced"]} == {"B"}
    assert {s["trim"] for s in small["sheets"]} == {8_000}
    # Both checks refuse a catalogue board on the wrong sheet or grain.
    for layout, check in ((saw, nesting.verify), (router, router_nesting.verify_router)):
        for key, value in (("width", 2_440_000), ("grain", "y")):
            bad = deepcopy(layout)
            next(s for s in bad["sheets"] if s["material"] == "EGGER_H3303_ST10_18")[key] = value
            with pytest.raises(ValueError):
                check(compiled, bad)
    # What an agent reads, the package holds and the window shows.
    read = report(p, compiled)
    assert {tuple(s["size"]) for s in read["saw"]["layout"]} == {(2_800_000, 2_070_000), (2_440_000, 1_220_000)}
    build(p, tmp_path / "job.zip")
    with ZipFile(tmp_path / "job.zip") as zf:
        assert json.loads(zf.read("nesting.json"))["sheets"] == json.loads(json.dumps(saw["sheets"]))
    counts = dict(view.materials_summary(saw))
    assert counts["EGGER H3303 ST10 Natural Hamilton Oak"].endswith("2800 × 2070 mm")
    assert "EGGER W1000" in view.own_sheets(compiled) and "2440" not in view.own_sheets(compiled)
    assert view.own_sheets(compile_project(syn_box())) == ""


def test_a_thickness_the_catalogue_does_not_list_uses_the_projects_sheet():
    from formamill.nesting import REFERENCE, sheet_for
    assert sheet_for(REFERENCE, "EGGER_W1000_ST9_18", 6_000) == (2_440_000, 1_220_000, "x")
    assert starter.stock("REF_WHITE_18", 18_000) is None
