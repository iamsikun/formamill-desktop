"""UI2: Inspector and Outliner view models; every edit is a typed command the kernel accepts."""
import pytest

from formamill.agent_commands import build_candidate
from formamill.domain import compile_project, duplicate
from formamill.fixtures import batch, syn_box, syn_f01
from formamill.ui import inspector as ins
from formamill.ui import outliner


def apply(p, commands):
    return build_candidate(p, commands)[0]


def linked_f01():
    p = syn_f01()
    duplicate(p, "left", [0, 1000, 0], new_id="left-copy")      # a linked copy of "left"
    return p


def test_project_view_lists_brief_with_provenance():
    p = syn_f01()
    p["requirements"] = {"status": "draft", "fields": {"space": "Kitchen", "site_measurements": "pipe at 450"}}
    view = ins.project_view(p, compile_project(p), "en", unpriced=3)
    assert [row["key"] for row in view["brief"]] == ["space", "site_measurements"]
    assert view["brief"][1]["tone"] == "warn" and view["brief"][1]["provenance"] == "to confirm on site"
    assert view["stock"] == "2440 × 1220 · kerf 3.2" and view["rates"] == "3 lines unpriced"
    assert ins.project_view(p, compile_project(p), "zh-Hans")["brief"][0]["label"] == "空间"


def test_cabinet_view():
    p = linked_f01()
    view = ins.cabinet_view(p, compile_project(p), "left", "en")
    assert view["linked"] == ["left-copy"] and view["link_chip"] == "Shared design · 2 cabinets"
    assert view["size"] == {"width": 1_000_000, "depth": 560_000, "height": 820_000}
    assert view["front"] == "doors" and view["count"] == 2
    assert view["markers"]["toe"] == "●" and view["markers"]["thickness"] == "○"
    assert view["issues"] > 0 and view["completeness"]
    alone = ins.cabinet_view(syn_box(), compile_project(syn_box()), "box", "en")
    assert alone["link_chip"] == "Unique · not linked" and alone["shelves"] == [("s1", 360_000)]


def test_linked_edits_need_a_scope():
    p = linked_f01()
    with pytest.raises(ValueError):
        ins.dimension_command(p, "left", "depth", 500_000)
    only = apply(p, [ins.dimension_command(p, "left", "depth", 500_000, "instance")])
    assert only["definitions"][only["instances"]["left"]["definition"]]["depth"] == 500_000
    assert only["definitions"][only["instances"]["left-copy"]["definition"]]["depth"] == 560_000
    both = apply(p, [ins.dimension_command(p, "left", "depth", 500_000, "linked")])
    assert both["definitions"][both["instances"]["left-copy"]["definition"]]["depth"] == 500_000
    independent = apply(p, [ins.detach_command("left")])
    assert ins.linked_with(independent, "left") == []


def test_every_cabinet_command_goes_through_the_kernel():
    p = syn_box()
    cases = [
        ins.dimension_command(p, "box", "width", 650_000),
        ins.dimension_command(p, "box", "toe", 100_000),
        ins.shelf_command(p, "box", "s1", 300_000),
        ins.add_shelf_command(p, "box"),
        ins.remove_shelf_command(p, "box", "s1"),
        ins.front_command(p, "box", "doors", 2),
        ins.material_command(p, "box", "front", "REF_OAK_18"),
        ins.grain_command(p, "box", "vertical"),
        ins.move_command("box", [100_000, 0, 0]),
        ins.rotate_command("box", 1),
        ins.mirror_command("box", True),
        ins.edge_command(p, "box/top", "x_min", 1_000),
    ]
    for command in cases:
        updated, _, change = build_candidate(p, [command])
        assert change["fields"], command
    added = apply(p, [ins.add_shelf_command(p, "box")])
    assert len(added["definitions"]["box"]["shelves"]) == 2
    front = apply(p, [ins.front_command(p, "box", "drawers", 3)])
    assert front["definitions"]["box"]["drawers"] == 3 and front["definitions"]["box"]["shelves"] == {}


def test_board_view_and_edges():
    p = apply(syn_box(), [ins.edge_command(syn_box(), "box/top", "y_min", 1_000)])
    view = ins.board_view(p, compile_project(p), "box/top", "en")
    assert view["title"] == "Top" and view["cabinet"] == "box"
    assert view["edges"]["y_min"] == 1_000 and view["edge_count"] == 1
    assert ins.board_view(p, compile_project(p), "box/top", "zh-Hans")["title"] == "顶板"


def test_run_strip_follows_kernel_rules():
    p = syn_f01()
    view = ins.cabinets_view(p, compile_project(p), ["right", "left", "center"], "en", locked={"center"})
    assert view["ids"] == ["left", "center", "right"] and view["total"] == 3_000_000
    assert view["run_problem"] is None and view["shared"]["width"] == 1_000_000
    resized = apply(p, [ins.run_command(view["ids"], {"center"}, 3_530_000, "equal")])
    widths = [resized["definitions"][resized["instances"][i]["definition"]]["width"] for i in view["ids"]]
    assert widths == [1_265_000, 1_000_000, 1_265_000]
    crooked = linked_f01()
    problem = ins.cabinets_view(crooked, compile_project(crooked), ["left", "left-copy"], "en")["run_problem"]
    assert problem and "straight" in problem
    shared = apply(p, ins.shared_dimension_commands(p, ["left", "right"], "height", 900_000))
    assert {shared["definitions"][i]["height"] for i in ("left", "right")} == {900_000}
    aligned = apply(p, [ins.align_command(["left", "right"], "z")])
    assert aligned["instances"]["right"]["origin"][2] == aligned["instances"]["left"]["origin"][2]


def test_scope_toggle_is_explicit():
    p = syn_f01()
    command = ins.scope_toggle(p, "center", False)
    assert command == {"action": "SetManufacturingScope", "targets": ["left", "right"]}
    assert apply(p, [command])["manufacturing_scope"] == ["left", "right"]


def test_outliner_derives_walls_and_rows():
    p = batch()
    t = outliner.tree(p, compile_project(p), "en")
    assert len(t["groups"]) == 3 and t["groups"][0]["label"] == "Wall A · base row"
    assert [c["id"] for c in t["groups"][0]["cabinets"]] == [f"bay-{i:02}" for i in range(1, 9)]
    assert t["groups"][0]["width"] == "4800" and t["summary"].startswith("24 cabinets · 216 boards")
    linked = linked_f01()
    cab = next(c for g in outliner.tree(linked, compile_project(linked))["groups"] for c in g["cabinets"] if c["id"] == "left")
    assert cab["linked"] == ["left-copy"] and cab["boards"] and cab["issues"] > 0
    p = syn_box()
    p["instances"]["box"]["origin"][2] = 1_500_000
    assert outliner.tree(p, compile_project(p), "zh-Hant")["groups"][0]["label"] == "A 牆 · 吊櫃排"
