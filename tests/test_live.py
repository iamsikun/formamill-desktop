"""The live view and the desktop controls for looks, without the CAD engine."""
import json
import subprocess
import sys

import numpy as np
import pytest

from formamill import live, meshes, models
from formamill.agent_commands import build_candidate
from formamill.domain import compile_project
from formamill.fixtures import syn_box, syn_f01
from formamill.ui import proposals, visuals


def edit(p, *commands):
    return build_candidate(p, list(commands))


def corners(batches):
    return sum(len(b["points"]) for b in batches)


def test_realistic_view_covers_every_board_and_matches_photo_finishes():
    compiled = compile_project(syn_f01())
    shown = live.batches(compiled)
    furniture = np.vstack([b["points"] for b in shown if not b["floor"]])
    low = np.min([np.minimum(r["origin"], np.add(r["origin"], np.asarray(r["finished"]) @ np.asarray(r["axes"])))
                  for r in compiled["parts"]], axis=0) / 1000
    assert np.allclose(furniture.min(axis=0), low, atol=.01)
    assert sum(b["floor"] for b in shown) == 1
    assert all(b["colours"].max() <= 255 and len(b["colours"]) == len(b["points"]) for b in shown)
    assert all((b["uv"] is not None) == (live.texture(b["surface"]) is not None) for b in shown)


def test_plain_display_draws_only_fittings_and_decor():
    p, compiled, _ = edit(syn_f01(), {"action": "PlaceItem", "id": "chair", "model": "std.chair", "beside": "left", "side": "front"})
    batches = live.batches(compiled, realistic=False)
    assert batches and not any(b["floor"] for b in batches)
    assert corners(batches) < corners(live.batches(compiled))
    assert live.batches(compile_project(syn_f01()), realistic=False) == []


def test_evening_and_night_get_darker_and_finishes_change_the_picture():
    p = syn_f01()
    level = {}
    for light in models.LIGHTS:
        _, compiled, _ = edit(p, {"action": "SetLook", "light": light})
        level[light] = np.mean(np.vstack([b["colours"] for b in live.batches(compiled)]))
    assert level["noon"] >= level["morning"] > level["evening"] > level["night"] > 20
    _, compiled, _ = edit(p, {"action": "SetFinish", "surface": "fronts", "finish": "navy"})
    assert "navy" in {b["surface"].name for b in live.batches(compiled)}


def test_an_edit_rebuilds_only_changed_boards(monkeypatch):
    p = syn_f01()
    live.batches(compile_project(p))
    built = []
    original = live.board_mesh
    monkeypatch.setattr(live, "board_mesh", lambda row, *a, **k: built.append(row["module_id"]) or original(row, *a, **k))
    _, compiled, _ = edit(p, {"action": "SetDimension", "target": "left", "field": "depth", "value": 500, "unit": "mm"})
    live.batches(compiled)
    assert set(built) == {"left"}


def test_every_desktop_control_sends_a_command_the_kernel_accepts():
    p = syn_f01()
    p, compiled, _ = edit(p, visuals.look_command(light="evening"), visuals.look_command(cabinet_light=40),
                          visuals.finish_command("fronts", "sage"), visuals.finish_command("left", "oak"))
    for row in visuals.fittings_view(p, "left"):
        if row["usable"]:
            for key, _ in row["choices"]:
                edit(p, visuals.fitting_command(p, "left", row["part"], key))
    for kind in ("decor", "appliance"):
        for key, _ in visuals.choices(p, kind):
            p, compiled, _ = edit(p, visuals.place_command(p, compiled, key))
    rows = visuals.item_rows(p)
    assert len(rows) == sum(m["kind"] in models.ITEM_KINDS for m in models.CATALOG.values())
    p, _, _ = edit(p, visuals.move_item_command(rows[0]["id"], [1000, 2000, 3000]))
    assert p["decor"][rows[0]["id"]]["origin"] == [1000, 2000, 3000]
    view = visuals.look_view(p)
    assert view["light"] == "evening" and dict((s, f) for s, _, f in view["finishes"])["fronts"] == "sage"


def test_new_appliances_do_not_overlap_each_other():
    p = syn_f01()
    compiled = compile_project(p)
    for _ in range(3):
        p, compiled, _ = edit(p, visuals.place_command(p, compiled, "std.fridge"))
    boxes = sorted((min(b["origin"][0], b["origin"][0] + b["finished"][0]), b["finished"][0]) for b in
                   visuals.changed_outlines(None, compiled)[1])
    assert all(a + w <= b for (a, w), (b, _) in zip(boxes, boxes[1:]))


@pytest.mark.parametrize("lang", ["en", "zh-Hans", "zh-Hant"])
def test_proposals_describe_looks_in_words(lang):
    p = syn_f01()
    commands = [{"action": "PlaceItem", "id": "chair", "model": "std.chair", "beside": "left", "side": "front"},
                visuals.finish_command("fronts", "navy"), visuals.look_command(light="night")]
    p2, after, change = edit(p, *commands)
    line = proposals.summarize({"change": change}, lang)
    assert "chair" in line and models.label(p, "std.chair", lang) in line and visuals.term("navy", lang) in line
    assert "{" not in line and "(+" not in line
    assert visuals.effects(change["fields"])["items"] == 1
    old, new = visuals.changed_outlines(compile_project(p), after)
    assert not old and len(new) == 1
    _, _, back = edit(p2, {"action": "RemoveItem", "id": "chair"})
    assert models.label(p, "std.chair", lang) in proposals.summarize({"change": back}, lang)


def test_model_files_are_read_in_a_worker(tmp_path):
    source, target = tmp_path / "tri.obj", tmp_path / "model.json"
    source.write_text("v 0 0 0\nv 100 0 0\nv 0 100 0\nv 0 0 100\nf 1 3 2\nf 1 2 4\nf 2 3 4\nf 1 4 3\n")
    meshes.main([str(source), str(target), "--kind", "decor", "--unit", "mm", "--up", "z"])
    model = json.loads(target.read_text())
    p, _, _ = build_candidate(syn_box(), [{"action": "ImportModel", "id": "tri", "model": model}], desktop=True)
    assert models.size(p["models"]["tri"]) == [100_000] * 3
    source.write_text("not a model")
    with pytest.raises(SystemExit):
        meshes.main([str(source), str(target), "--kind", "decor", "--unit", "mm"])


def test_a_project_without_looks_never_loads_the_model_libraries():
    code = ("import sys\nfrom formamill.fixtures import syn_f01\nfrom formamill.domain import compile_project\n"
            "import formamill.agent_service, formamill.ui.library, formamill.ui.inspector\ncompile_project(syn_f01())\n"
            "sys.exit(any(m in sys.modules for m in ('numpy', 'manifold3d', 'mitsuba', 'formamill.meshes')))")
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_an_open_client_request_is_shown_on_every_page():
    """The client waits for the answer. Receipts and one-click fixes stay with the model."""
    asked = proposals.Record(source="client", action=("create_project", {"label": "Wardrobe"}))
    assert proposals.on_page(asked)
    assert proposals.on_page(proposals.Record(source="client", proposal={"proposal": "a"}))
    assert not proposals.on_page(proposals.Record(source="client", receipt={"application": "applied"}))
    assert not proposals.on_page(proposals.Record(source="fix"))
    assert not proposals.on_page(None)


def test_a_photo_meshes_a_copy_of_each_drilled_board(monkeypatch):
    """FreeCAD keeps a mesh on the shape and measures by it, which made the next check refuse the project."""
    from types import ModuleType, SimpleNamespace
    for name in ("FreeCAD", "Part"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    monkeypatch.delitem(sys.modules, "formamill.freecad_host", raising=False)
    from formamill import freecad_host as host

    class Shape:
        def __init__(self, live):
            self.live = live

        def copy(self):
            return Shape(False)

        def tessellate(self, _tolerance):
            assert not self.live, "the live board was meshed"
            return [(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)]

    drilled = {"part_id": "a", "operation_ids": ["hole"]}
    result = {"parts": [drilled], "operations": [{"operation_id": "hole", "face": "x_min", "type": "hole", "validation_errors": []}]}
    monkeypatch.setattr(host, "verify_geometry", lambda _doc: result)
    board = SimpleNamespace(PartID="a", Shape=Shape(True), PropertiesList=["PartID"])
    row = host.render_input(SimpleNamespace(Objects=[board]))["parts"][0]
    assert row["native_mesh_mm"]["triangles"] == [(0, 1, 2)]
    monkeypatch.delitem(sys.modules, "formamill.freecad_host")
