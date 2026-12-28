"""Shape recipes, fittings, decor and the saved look: commands, isolation from manufacturing, meshes and import."""
from copy import deepcopy
import json
import struct

import numpy as np
import pytest

from formamill import meshes, models
from formamill.agent_commands import COMMANDS, COMMAND_SCHEMA, build_candidate, check
from formamill.domain import DesignError, add, compile_project, definition, digest, project
from formamill.fixtures import syn_box
from formamill.render import settings


def cabinet(**options):
    p = project("LOOK")
    add(p, "b1", definition("base", 600, 560, 720, **{"doors": 2, "toe": 100_000, "back": 6000, **options}))
    return p


def run(p, *commands, **options):
    return build_candidate(p, list(commands), **options)


def boards(compiled):
    return [r for r in compiled["parts"]]


def test_a_project_without_visuals_keeps_its_revision_and_output():
    compiled = compile_project(syn_box())
    assert "visual" not in compiled and "fittings" not in json.dumps(compiled)
    p, after, _ = run(cabinet(), {"action": "SetFitting", "target": "b1", "part": "handle", "model": "std.bar"})
    back, _, _ = run(p, {"action": "SetFitting", "target": "b1", "part": "handle", "model": "none"})
    assert digest(back) == digest(cabinet())
    p, _, _ = run(cabinet(), {"action": "PlaceItem", "id": "sofa", "model": "std.sofa", "position": [0, -2000, 0], "unit": "mm"},
                  {"action": "SetFinish", "surface": "fronts", "finish": "walnut"})
    back, _, _ = run(p, {"action": "RemoveItem", "id": "sofa"}, {"action": "SetFinish", "surface": "fronts", "finish": "default"})
    assert digest(back) == digest(cabinet())


@pytest.mark.parametrize("key", sorted(models.CATALOG))
def test_every_built_in_model_is_valid_and_solid(key):
    model = models.CATALOG[key]
    models.check_model(key, model)
    built = meshes.build(model)
    low, high = np.asarray(models.bounds(model)) / 1000
    pos = np.vstack([p for _, p, _ in built])
    assert np.all(pos.min(axis=0) >= low - 1.5) and np.all(pos.max(axis=0) <= high + 1.5)
    assert len(pos) // 3 < 25_000
    if model["kind"] in ("decor", "appliance", "leg") and key not in ("std.sink", "std.pendant"):
        assert abs(pos[:, 2].min()) < 15
    if model["kind"] == "handle":
        assert pos[:, 1].max() < 1 and pos[:, 1].min() < -12       # only sticks out towards the person
    for _, p, n in built:
        assert np.allclose(np.linalg.norm(n, axis=1), 1, atol=1e-6)


def test_the_catalogue_is_small():
    assert len(json.dumps(models.guide())) < 9000


def test_handles_sit_on_the_free_edge_of_each_door_including_mirrored_cabinets():
    for mirrored in (False, True):
        for glass in (False, True):
            p = cabinet(glass=glass)
            p["instances"]["b1"]["mirror"] = mirrored
            p, after, _ = run(p, {"action": "SetFitting", "target": "b1", "part": "handle", "model": "std.bar"})
            xs = sorted(r["origin"][0] / 1000 for r in after["visual"]["placements"])
            assert len(xs) == 2 and 230 < xs[0] < 300 < xs[1] < 370, (mirrored, glass, xs)     # both near the middle
            for row in after["visual"]["placements"]:
                axes = np.asarray(row["axes"])
                assert np.linalg.det(axes) == 1 and tuple(axes[1]) == (0, 1, 0)
                assert row["origin"][1] == -18_000 and row["origin"][2] > 500_000
            _, shapes = next(iter(meshes.placed(after["visual"])))
            assert max(s[1][:, 1].max() for s in shapes) < -17.9


def test_fittings_are_bought_and_never_cut():
    before = compile_project(cabinet())
    _, after, change = run(cabinet(), *({"action": "SetFitting", "target": "b1", "part": part, "model": model}
                                        for part, model in (("handle", "std.knob"), ("leg", "std.tapered-leg"), ("trim", "std.crown"))))
    bought = {r["kind"]: r for r in after["purchasing"]}
    assert (bought["handle"]["quantity"], bought["leg"]["quantity"], bought["trim"]["length_um"]) == (2, 4, 600_000)
    assert {r["role"] for r in before["parts"]} - {r["role"] for r in after["parts"]} == {"toe"}
    assert after["operations"] == before["operations"]
    assert not [r for r in change["issues"]["added"] if r["severity"] == "error"]
    legs = [s for row, shapes in meshes.placed(after["visual"]) if row["part"] == "leg" for s in shapes]
    assert abs(max(s[1][:, 2].max() for s in legs) - 100) < .01 and abs(min(s[1][:, 2].min() for s in legs)) < .01
    trim = [s for row, shapes in meshes.placed(after["visual"]) if row["part"] == "trim" for s in shapes][0][1]
    assert np.allclose([trim[:, 0].min(), trim[:, 0].max(), trim[:, 2].min()], [0, 600, 720], atol=.01)


def test_decor_and_looks_leave_manufacturing_untouched():
    before = compile_project(cabinet())
    _, after, change = run(cabinet(), {"action": "PlaceItem", "id": "sofa", "model": "std.sofa", "beside": "b1", "side": "front"},
                           {"action": "SetLook", "light": "evening", "room": "loft"},
                           {"action": "SetFinish", "surface": "fronts", "finish": "navy", "roughness": .3})
    assert after["manufacturing_digest"] == before["manufacturing_digest"] and after["revision"] != before["revision"]
    assert not change["issues"]["added"] and not any(change["parts"].values())


@pytest.mark.parametrize("side", ["left", "right", "front", "top"])
def test_beside_places_clear_of_the_cabinet(side):
    _, after, _ = run(cabinet(), {"action": "PlaceItem", "id": "x", "model": "std.armchair", "beside": "b1", "side": side, "turn": 90})
    _, shapes = next(iter(meshes.placed(after["visual"])))
    pos = np.vstack([s[1] for s in shapes])
    low, high = pos.min(axis=0), pos.max(axis=0)
    assert {"left": high[0] < 0, "right": low[0] > 600, "front": high[1] < -18, "top": abs(low[2] - 720) < 1}[side]


def test_an_agent_designs_a_handle_and_uses_it_in_one_batch():
    example = models.guide()["example"]
    p, after, _ = run(cabinet(), example, {"action": "SetFitting", "target": "b1", "part": "handle", "model": "leaf-pull"},
                      allowed_measurements=set())       # no size in the request, and none is needed for a look
    assert after["visual"]["models"]["leaf-pull"]["shapes"][0]["radius"] == 5000
    with pytest.raises(DesignError, match="still used"):
        run(p, {"action": "RemoveModel", "id": "leaf-pull"})
    with pytest.raises(DesignError, match="Confirm the exact measurement"):
        run(cabinet(), {"action": "SetDimension", "target": "b1", "field": "width", "value": 700, "unit": "mm"}, allowed_measurements=set())


@pytest.mark.parametrize("command", [
    {"action": "PlaceItem", "id": "x", "model": "std.sofa"},
    {"action": "PlaceItem", "id": "x", "model": "std.bar", "position": [0, 0, 0], "unit": "mm"},
    {"action": "PlaceItem", "id": "x", "model": "nope", "position": [0, 0, 0], "unit": "mm"},
    {"action": "PlaceItem", "id": "x", "model": "std.sofa", "position": [0, 0, 0]},
    {"action": "PlaceItem", "id": "x", "model": "std.sofa", "beside": "b1"},
    {"action": "SetFitting", "target": "b1", "part": "handle", "model": "std.sofa"},
    {"action": "SetFinish", "surface": "fronts", "finish": "../secret"},
    {"action": "SetFinish", "surface": "missing", "finish": "oak"},
    {"action": "SetLook"},
    {"action": "RemoveItem", "id": "x"},
    {"action": "DefineModel", "id": "std.bar", "label": "x", "kind": "handle", "unit": "mm", "shapes": [{"shape": "box", "size": [1, 1, 1]}]},
    {"action": "DefineModel", "id": "m", "label": "x", "kind": "handle", "unit": "mm", "shapes": [{"shape": "box"}]},
    {"action": "DefineModel", "id": "m", "label": "x", "kind": "handle", "unit": "mm", "shapes": [{"shape": "box", "size": [1, 1, 1], "file": "/etc/passwd"}]},
    {"action": "DefineModel", "id": "m", "label": "x", "kind": "decor", "unit": "mm", "shapes": [
        {"shape": "box", "size": [10, 10, 10]}, {"shape": "box", "size": [30, 30, 30], "at": [-10, -10, -10], "cut": True}]},
    {"action": "ImportModel", "id": "m", "model": {"kind": "decor", "label": "x", "mesh": {}}},
])
def test_bad_visual_commands_are_refused(command):
    with pytest.raises(DesignError):
        run(cabinet(), command)


def test_legs_need_a_toe_and_handles_need_a_front():
    with pytest.raises(DesignError, match="toe height"):
        run(cabinet(toe=0), {"action": "SetFitting", "target": "b1", "part": "leg", "model": "std.round-leg"})
    with pytest.raises(DesignError, match="doors or drawers"):
        run(cabinet(doors=0), {"action": "SetFitting", "target": "b1", "part": "handle", "model": "std.bar"})


def test_photos_start_from_the_saved_look_and_can_override_it():
    _, after, _ = run(cabinet(), {"action": "SetLook", "light": "night", "room": "boutique", "cabinet_light": 40},
                      {"action": "SetFinish", "surface": "fronts", "finish": "forest"},
                      {"action": "SetFinish", "surface": "body", "finish": "ash", "grain_scale": 2})
    r = settings({}, after)
    assert (r["light"], r["preset"], r["lighting"], r["floor"]) == ("night", "boutique", 40, "parquet")
    assert {f["target"]: f["finish"] for f in r["finishes"]} == {"fronts": "forest", "body": "ash"}
    assert settings(r, after) == r
    r = settings({"light": "noon", "finishes": [{"target": "fronts", "finish": "oak"}]}, after)
    assert r["light"] == "noon" and {f["target"]: f["finish"] for f in r["finishes"]} == {"fronts": "oak", "body": "ash"}


def test_deleting_a_cabinet_drops_its_finishes():
    p, _, _ = run(cabinet(), {"action": "SetFinish", "surface": "b1/door-1", "finish": "oak"})
    p, _, _ = run(p, {"action": "Delete", "target": "b1"})
    assert "look" not in p


def test_import_is_for_the_desktop_only():
    assert "ImportModel" not in COMMANDS
    assert all("ImportModel" not in json.dumps(s) for s in COMMAND_SCHEMA["anyOf"])


# ------------------------------------------------------------------------------------------ files
def sphere(n):
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(0, np.pi, n))
    pts = np.stack([np.cos(u) * np.sin(v), np.sin(u) * np.sin(v), np.cos(v)], axis=2).reshape(-1, 3)
    a = np.arange(n * (n - 1)).reshape(n - 1, n)
    b = np.roll(a, -1, axis=1)
    return pts, np.vstack([np.stack([a, a + n, b], 2).reshape(-1, 3), np.stack([b, a + n, b + n], 2).reshape(-1, 3)])


def write_glb(path, pts, tri, node=None, colour=(1, 0, 0, 1)):
    binary = pts.astype("<f4").tobytes() + tri.astype("<u4").tobytes()
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0, **(node or {})}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
           "materials": [{"pbrMetallicRoughness": {"baseColorFactor": colour}}],
           "buffers": [{"byteLength": len(binary)}],
           "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": pts.size * 4}, {"buffer": 0, "byteOffset": pts.size * 4, "byteLength": tri.size * 4}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(pts), "type": "VEC3"},
                         {"bufferView": 1, "componentType": 5125, "count": tri.size, "type": "SCALAR"}]}
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(binary)) + struct.pack("<II", len(text), 0x4E4F534A)
                     + text + struct.pack("<II", len(binary), 0x004E4942) + binary)


def test_import_glb_turns_metres_and_y_up_into_the_room_frame(tmp_path):
    f = tmp_path / "lamp.glb"
    pts, tri = sphere(24)
    write_glb(f, pts * [.1, .3, .2], tri, {"translation": [5, 0, 0]})
    model = meshes.read_file(f)
    assert np.allclose(np.asarray(model["mesh"]["size"]) / 1000, [200, 400, 600], atol=3)
    assert model["mesh"]["groups"][0][0] == "#ff0000"
    (_, pos, _), = meshes.build(model)
    assert np.allclose(pos.min(axis=0), [-100, -200, 0], atol=2)
    p, after, change = run(cabinet(), {"action": "ImportModel", "id": "lamp", "model": model},
                           {"action": "PlaceItem", "id": "l1", "model": "lamp", "beside": "b1", "side": "top"}, desktop=True)
    assert model["mesh"]["points"] not in json.dumps(change)            # a diff never carries the geometry
    assert model["mesh"]["points"] in json.dumps(p)


def test_detailed_models_are_simplified(tmp_path):
    f = tmp_path / "big.glb"
    pts, tri = sphere(300)
    write_glb(f, pts, tri)
    model = meshes.read_file(f)
    count = sum(n for _, n in model["mesh"]["groups"])
    assert 3000 < count <= meshes.MAX_TRIANGLES < len(tri)
    assert np.allclose(np.asarray(model["mesh"]["size"]) / 1000, 2000, rtol=.02)


def test_import_obj_with_materials_and_stl(tmp_path):
    (tmp_path / "a.mtl").write_text("newmtl red\nKd 0.8 0.1 0.1\n")
    f = tmp_path / "a.obj"
    f.write_text("mtllib ../../a.mtl\nusemtl red\n" + "".join(f"v {x} {y} {z}\n" for x in (0, 10) for y in (0, 20) for z in (0, 30))
                 + "f 1 2 4 3\nf 5 7 8 6\nf 1 5 6 2\nf 3 4 8 7\nf 1 3 7 5\nf -7 -3 -1 -5\n")
    model = meshes.read_file(f, unit="cm")
    assert model["mesh"]["size"] == [100_000, 200_000, 300_000] and model["mesh"]["groups"] == [["#cc1a1a", 12]]
    assert meshes.read_file(f, unit="cm", y_up=True)["mesh"]["size"] == [100_000, 300_000, 200_000]
    f = tmp_path / "b.stl"
    f.write_text("solid\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 50 0 0\nvertex 0 50 20\nendloop\nendfacet\nendsolid")
    assert meshes.read_file(f)["mesh"]["groups"][0][1] == 1


@pytest.mark.parametrize("name,data", [("a.glb", b"glTF"), ("a.glb", b"nope" * 9), ("a.obj", b"f 1 2 9\nv 0 0 0"), ("a.stl", b"x"), ("a.exe", b"MZ")])
def test_bad_files_are_refused(tmp_path, name, data):
    f = tmp_path / name
    f.write_bytes(data)
    with pytest.raises(DesignError):
        meshes.read_file(f)


def test_a_damaged_stored_mesh_is_refused(tmp_path):
    f = tmp_path / "s.glb"
    write_glb(f, *sphere(12))
    model = meshes.read_file(f)
    bad = deepcopy(model)
    bad["mesh"]["points"] = meshes._pack(np.zeros(3_000_000), "<u2")
    models.check_model("x", bad)
    with pytest.raises(DesignError, match="damaged"):
        meshes.build(bad)


def test_the_photo_floor_is_under_the_legs():
    from formamill.render.camera import Layout
    from formamill.render import boards as photo_boards
    plain = compile_project(cabinet())
    _, legged, _ = run(cabinet(), {"action": "SetFitting", "target": "b1", "part": "leg", "model": "std.tapered-leg"})
    legs = [r for r in legged["visual"]["placements"] if r["part"] == "leg"]
    before = Layout(photo_boards(plain))
    after = Layout(photo_boards(legged), legs=legs)
    assert after.origin[2] == before.origin[2] == 0 and after.span[2] == before.span[2]
    assert Layout(photo_boards(legged)).origin[2] == .1      # without them the floor would hide the legs
