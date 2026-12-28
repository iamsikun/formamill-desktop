"""The offline photography contract, physical geometry and actual native CPU renderer."""
from copy import deepcopy
from hashlib import sha256
import json
from math import pi, radians, tan
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

from formamill import geometry
from formamill.domain import DesignError, add, compile_project, definition, digest, encode, project
from formamill.fixtures import syn_box, syn_f01, syn_f03, syn_ops
from formamill.render import ASPECTS, DEFAULTS, boards, describe, dimensions, settings, slot
from formamill.render.aisle import find_aisle
from formamill.render.camera import Layout, camera
from formamill.render.examples import walk_in
from formamill.render.materials import finish, texture_uv
from formamill.render.solids import board_mesh, board_solid
from tools.render_examples import island, kitchen
from tools.verify_render import check as check_images


def test_settings_resolved_once_and_do_not_mutate_project():
    p = kitchen()
    compiled = compile_project(p)
    before = digest(compiled)
    spec = {"preset": "boutique", "focus": "base-1", "aspect": "4:5", "quality": "print",
            "product_mask": True, "isolate": True, "views": ["detail"],
            "finishes": [{"target": "fronts", "finish": "sage", "color": "#908070", "roughness": .38}]}
    r = settings(spec, compiled)
    assert r["decor"] and r["lighting"] == 100 and r["floor"] == "parquet"
    assert settings(r, compiled) == r
    assert dimensions(r) == (3072, 3840)
    summary = describe(r, zh=True)
    assert all(v in summary for v in ("暖光展厅", "特写", "蒙版", "base-1", "#908070", "0.38"))
    r["views"].append("high")
    r["finishes"][0]["color"] = "#000000"
    assert spec["views"] == ["detail"] and spec["finishes"][0]["color"] == "#908070"
    assert digest(compiled) == before == digest(compile_project(p))
    assert len(DEFAULTS["views"]) == 3 and dimensions(settings()) == (1920, 1080)


@pytest.mark.parametrize("spec", [
    {"quality": "raw"}, {"product_mask": 1}, {"views": []}, {"views": ["high", "high"]},
    {"views": ["../other"]}, {"preset": "studio", "decor": True}, {"settings": {}},
    {"artwork": "c:/private.png"}, {"device": "cuda"}, {"output": "/tmp"}, {"url": "example.org"},
    {"exposure": float("nan")}, {"exposure": float("inf")}, {"lighting": True},
    {"lighting": 151}, {"lens_mm": 0}, {"zoom": 999}, {"angle": -90}, {"aspect": "16x9"},
    {"isolate": True}, {"focus": "not-a-part"},
    {"finishes": [{"target": "not-a-material", "finish": "ivory"}]},
    {"finishes": [{"target": "pantry/door-1-glass", "finish": "oak"}]},
    {"finishes": [{"target": "fronts", "finish": "walnut", "color": "#GGLLFF"}]},
    {"finishes": [{"target": "body", "finish": "oak", "texture": "D:/timber.jpg"}]},
    {"finishes": [{"target": "fronts", "finish": "walnut", "roughness": 0.01}]},
    {"finishes": [{"target": "fronts", "finish": "walnut"}] * 2},
])
def test_recipe_is_bounded_and_cannot_select_files(spec):
    with pytest.raises(DesignError):
        settings(spec, compile_project(kitchen()))


def test_finish_precedence_and_glazing():
    c = compile_project(kitchen())
    by_id = {r["part_id"]: r for r in boards(c)}
    spec = {name: {"finish": f} for name, f in zip(
        ["fronts", "REF_OAK_18", "base-1", "base-1/door-2", "pantry"],
        ["sage", "walnut", "blue", "brass", "marble"])}
    for key, f in {"base-1/door-2": "brass", "base-1/door-1": "blue", "base-3/door-1": "walnut",
                   "upper-1/door-1": "sage", "pantry/door-1-glass": "glass"}.items():
        assert finish(by_id[key], {}, spec).name == f
    assert slot(by_id["base-2/drawer-1-inner-front"]) == "body"
    assert slot(by_id["base-2/drawer-1-front"]) == "fronts"
    oak = finish(by_id["base-1/door-1"], {}, {})
    uv = np.asarray([[0., 0.], [1.83, 0.]])
    mapped = texture_uv(oak, uv, "left")
    np.testing.assert_allclose(mapped[1] - mapped[0], [1., 0.])
    assert np.array_equal(mapped, texture_uv(oak, uv, "left"))
    assert not np.array_equal(mapped, texture_uv(oak, uv, "other"))


def test_unresolved_operation_blocks_photography():
    with pytest.raises(DesignError, match="unvalidated operation"):
        settings({}, compile_project(syn_ops()))


def test_hole_groove_and_mirror_are_in_the_mesh():
    c = compile_project(syn_ops())
    ops = {o["operation_id"]: o for o in c["operations"]}
    for row in (r for r in boards(c) if r["module_id"] != "unresolved"):
        solid, _ = board_solid(row, ops, bevel=False)
        removed = pi * (2.5**2 * 11 + 4**2 * 18) + 150 * 6 * 4
        assert 240 * 150 * 18 - solid.volume() == pytest.approx(removed, rel=.001)
        pos, normals, uv = board_mesh(row, ops)
        assert np.isfinite(uv).all()
        tri = pos.reshape(-1, 3, 3)
        geometric = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        assert (np.sum(geometric * normals[::3], axis=1) > 0).all()
        assert np.ptp(pos[:, 0]) == pytest.approx(.24)


def test_complex_milling_and_native_coordinates():
    p = project("SHAPED")
    path = geometry.rect_path
    ops = [
        {"type": "mill_path", "depth": 10000, "face": "front", "path": [[250000, 380000], [350000, 380000]],
         "side": "on", "closed": False, "tool_diameter": 6000},
        {"type": "pocket", "depth": 8000, "face": "front", "path": path(50000, 50000, 150000, 90000)},
        {"type": "kerf_slots", "depth": 15000, "face": "back", "axis": "y", "count": 15,
         "start": 400000, "pitch": 10000, "width": 4000},
        {"type": "blind_hole", "face": "y_min", "at": [32000, 9000], "size": [8000], "depth": 30000},
    ]
    outline = {"path": path(0, 0, 600000, 400000), "cutouts": [path(200000, 100000, 250000, 300000)]}
    add(p, "m", definition("panel", 600, 400, 18, board_outlines={"board": outline},
                           operations={"board": [{**op, "id": f"op{i}", "source": "sample"} for i, op in enumerate(ops)]}),
        (700, 240, 350), mirror=True, turn=1)
    c = compile_project(p)
    settings({}, c)
    row = boards(c)[0]
    by_id = {o["operation_id"]: o for o in c["operations"]}
    solid, _ = board_solid(row, by_id)
    removed = 50 * 200 * 18 + 15 * 4 * 400 * 15 + 100 * 40 * 8 + (100 * 6 + pi * 9) * 10 + pi * 16 * 30
    assert solid.volume() == pytest.approx(600 * 400 * 18 - removed, abs=8)
    pos, normal, uv = board_mesh(row, by_id)
    row_copy = deepcopy(row)
    row_copy["native_mesh_mm"] = {"points": (pos * 1000).tolist(),
                                  "triangles": np.arange(len(pos)).reshape(-1, 3).tolist()}
    native, n, uv2 = board_mesh(row_copy, {})  # no second milling pass
    np.testing.assert_allclose(native, pos, atol=1e-8)
    np.testing.assert_allclose(n, normal, atol=1e-5)
    np.testing.assert_allclose(uv2, uv, atol=1e-6)


@pytest.mark.parametrize("factory", [syn_box, syn_f01, island])
@pytest.mark.parametrize("view", ["overview", "elevation", "high"])
def test_parallel_verticals_and_default_framing(factory, view):
    layout = Layout(boards(compile_project(factory())))
    if factory is island:
        assert layout.axes[1].tolist() == [0, 1, 0]
    points = np.vstack(list(layout.points.values()))
    for aspect in ASPECTS:
        for angle in [-65, 0, 65]:
            recipe = settings({"angle": angle, "aspect": aspect, "lens_mm": 24})
            w, h = dimensions(recipe)
            cam = camera(layout, recipe, view, w / h)
            eye = np.asarray(cam["eye"])
            up = np.asarray(cam["up"])
            back = eye - cam["look"]
            right = np.cross(up, back)
            if view != "high":
                np.testing.assert_allclose(up, [0, 0, 1], atol=1e-7)
            if view == "elevation":
                scale = cam["scale"]
            else:
                z = (eye - points) @ back
                assert np.all(z > 0)
                scale = z * tan(radians(cam["fov"]) / 2)
            x = ((points - eye) @ right) / scale
            y = ((points - eye) @ up) / scale * w / h + cam["shift"] * 2
            assert np.max(abs(x)) <= .801 and np.max(abs(y)) <= .801


@pytest.mark.parametrize("back,up", [
    ([0, -1, 0], [0, 0, 1]), ([1, 0, 0], [0, 0, 1]), ([0, 1, 0], [0, 0, 1]),
    ([0, 0, 1], [0, 1, 0]), ([0, 0, -1], [-1, 0, 0]),
    ([.6, -.8, 0], [.64, .48, .6]),  # a rolled view
    ([1 / 3, -2 / 3, 2 / 3], [-2 / 3, 1 / 3, 2 / 3]),
])
@pytest.mark.parametrize("ortho", [True, False])
def test_canvas_reuses_world_axes_and_fits_photo(back, up, ortho):
    pose = {"back": back, "up": up, "orthographic": ortho}
    recipe = settings({"canvas_view": pose, "views": ["overview"]}, local=True)
    layout = Layout(boards(compile_project(island())), canvas=pose)
    points = np.vstack(list(layout.points.values()))
    for aspect in (16 / 9, 1., 9 / 16):
        cam = camera(layout, recipe, "overview", aspect)
        eye = np.asarray(cam["eye"])
        look = eye - cam["look"]
        right = np.cross(cam["up"], look)
        np.testing.assert_allclose(look @ layout.axes, back, atol=1e-7)
        np.testing.assert_allclose(cam["up"] @ layout.axes, up, atol=1e-7)
        assert cam["type"] == ("orthographic" if ortho else "perspective")
        assert cam["shift"] == 0
        depth = (eye - points) @ look
        assert np.all(depth > 0)
        half = cam["scale"] if ortho else depth * tan(radians(cam["fov"]) / 2)
        assert np.max(abs((points - eye) @ right / half)) <= .761
        assert np.max(abs((points - eye) @ cam["up"] / half * aspect)) <= .761


def test_canvas_basis_checked_and_local_only():
    pose = {"back": [0, -1, 0], "up": [0, 0, 1], "orthographic": True}
    spec = {"views": ["overview"], "canvas_view": pose}
    with pytest.raises(DesignError):
        settings(spec)
    for extra in ({"angle": 20}, {"views": ["high"]}, {"views": ["overview", "elevation"]},
                  {"canvas_view": dict(pose, back=[0, 0, 0])}, {"canvas_view": dict(pose, up=[0, 1, 0])}):
        with pytest.raises(DesignError):
            settings({**spec, **extra}, local=True)


def test_isolation_and_focus_follow_module_orientation():
    p = syn_f03()
    p["instances"]["vanity"]["turn"] = 1
    add(p, "other", definition("base", 560, 560, 900), (800, 0, 0))
    rows = boards(compile_project(p))
    a = Layout(rows, "vanity/door-1", True)
    assert a.axes[1].tolist() == [-1, 0, 0]
    assert len(a.rows) == 1 and a.rows == a.framed and a.span[1] == pytest.approx(.018)
    b = Layout(rows, "vanity/door-1")
    assert len(b.rows) == len(rows) and len(b.framed) == 1


@pytest.mark.parametrize("turn", range(4))
def test_aisle_opens_from_the_clear_end_and_rotates_with_the_cabinets(turn):
    model = walk_in()
    for item in model["instances"].values():
        for _ in range(turn):
            x, y, z = item["origin"]
            item.update(origin=[-y, x, z], turn=(item["turn"] + 1) % 4)
    compiled = compile_project(model)
    rows = boards(compiled)
    aisle = find_aisle(rows)
    assert aisle.direction == [(0, 1), (-1, 0), (0, -1), (1, 0)][turn]
    assert aisle.width == pytest.approx(1.98)
    assert aisle.length == pytest.approx(2.82)
    scene = Layout(rows, aisle=aisle)
    r = settings({"views": ["aisle", "detail"]}, compiled)
    for aspect in (16 / 9, 1, 4 / 5):
        cam = camera(scene, r, "aisle", aspect)
        np.testing.assert_allclose(cam["eye"][:2], [0, -.14], atol=1e-8)
        np.testing.assert_allclose(cam["up"], [0, 0, 1])
        assert 40 < cam["fov"] <= 100
        close = camera(scene, r, "detail", aspect)
        assert abs(close["eye"][0]) < .99
        assert abs(close["target"][0]) > .99


def test_aisle_requires_two_facing_tall_runs_and_a_clear_path():
    model = walk_in()
    with pytest.raises(DesignError):
        settings({"views": ["aisle"], "focus": "rear-0"}, compile_project(model))
    for factory in (island, kitchen, syn_box):
        with pytest.raises(DesignError):
            settings({"views": ["aisle"]}, compile_project(factory()))
    add(model, "obstacle", definition("wardrobe", 680, 510, 2200, doors=1), (-340, 1100, 0))
    assert find_aisle(boards(compile_project(model))) is None


@pytest.mark.parametrize("fixed", [True, False])
def test_detail_lens_does_not_land_inside_facing_cabinet(fixed):
    model = project("PASSAGE", "Passage")
    add(model, "near", definition("wardrobe", 1100, 510, 2200, doors=2), (520, 1420, 0), turn=3)
    add(model, "far", definition("wardrobe", 1100, 510, 2200, doors=2), (-520, 320, 0), turn=1)
    add(model, "desk", definition("worktop", 1040, 550, 30, thickness=30,
                                 material="REF_STONE_20"), (-520, 1900, 750))
    c = compile_project(model)
    layout = Layout(boards(c), aisle=find_aisle(boards(c)))
    r = settings({"views": ["detail"], **({"angle": 32} if fixed else {})}, c)
    cam = camera(layout, r, "detail", 16 / 9)
    assert abs(cam["position_m"][0]) < .52
    if fixed:
        eye, look = np.array(cam["eye"]), np.array(cam["look"])
        assert (eye[0] - look[0]) / (look[1] - eye[1]) == pytest.approx(tan(radians(32)))
    else:
        assert cam["position_m"][1] < .5


@pytest.mark.parametrize("factory", [island, kitchen, walk_in])
def test_framing_one_cabinet_keeps_the_camera_out_of_the_others(factory):
    compiled = compile_project(factory())
    rows = boards(compiled)
    adjusted = 0
    for module in sorted({r["module_id"] for r in rows}):
        layout = Layout(rows, module)
        r = settings({"focus": module}, compiled)
        groups = [layout.bounds(parts) for parts in layout.modules.values()]
        for aspect in (16 / 9, 4 / 5):
            for view in ("overview", "detail", "high"):
                camera_data = camera(layout, r, view, aspect)
                adjusted += camera_data["clearance_refit"]
                eye = np.asarray(camera_data["eye"])
                assert np.isfinite(eye).all()
                assert not any(np.all(eye > lo) and np.all(eye < hi) for lo, hi in groups), (module, view)
    if factory in (island, walk_in):
        assert adjusted > 0


def test_cli_cpu_output_is_offline_checked_and_replayable(tmp_path):
    source = tmp_path / "工程.json"
    source.write_text(encode(syn_f03()), encoding="utf-8")
    inp = sha256(source.read_bytes()).hexdigest()
    recipe = tmp_path / "settings.json"
    recipe.write_text(json.dumps({"views": ["overview"], "preset": "studio", "quality": "preview",
                                 "product_mask": True, "aspect": "4:3", "focus": "vanity/door-1", "isolate": True,
                                 "finishes": [{"target": "fronts", "finish": "walnut"}]}))
    out = tmp_path / "输出"
    args = [sys.executable, "-m", "formamill.render", str(source), str(out), "--settings", str(recipe), "--device", "cpu"]
    subprocess.run(args, check=True, timeout=120)
    result = check_images(source, out, ["overview"], allow_preview=True)
    assert result["part_ids"] == ["vanity/door-1"]
    assert result["variant"] == "scalar_rgb" and result["dimensions"] == [768, 576]
    assert result["input_sha256"] == inp == sha256(source.read_bytes()).hexdigest()
    assert result["resolved_finishes"]["vanity/door-1"] == "walnut"
    with Image.open(out / "overview-mask.png") as mask:
        x, y, right, bottom = mask.getbbox()
        assert mask.getpixel((384, 288)) == 255 and min(x, y, 768 - right, 576 - bottom) > 8
    another = subprocess.run(args, capture_output=True, timeout=20)
    assert another.returncode != 0 and b"empty output folder" in another.stderr
    (out / "overview-preview.jpg").write_bytes(b"changed")
    with pytest.raises(AssertionError):
        check_images(source, out, ["overview"], allow_preview=True)


def test_home_example_and_ai_mattes_round_trip(tmp_path):
    from formamill.render.examples import island, island_settings
    from formamill.storage import load, save

    model = island()
    portable = tmp_path / "中岛.fmill"
    save(portable, model, expected_revision=None)
    compiled = compile_project(model)
    recipe = {**island_settings(), "product_mask": True, "quality": "preview"}
    config = tmp_path / "recipe.json"
    config.write_text(encode(recipe), encoding="utf-8")
    output = tmp_path / "render"
    subprocess.run([sys.executable, "-m", "formamill.render", str(portable), str(output),
                    "--settings", str(config), "--device", "cpu", "--preset", "loft"], check=True, timeout=120)
    report = check_images(portable, output, ["overview"], allow_preview=True)
    assert report["settings"]["lighting"] == 105
    assert "exposed timber trusses" in report["staging"]
    assert report["manufacturing_digest"] == compiled["manufacturing_digest"]
    assert report["revision"] == digest(load(portable)[0]) == digest(model)
    assert len(report["part_ids"]) == 149
    with Image.open(output / "overview-foreground.png") as fore, Image.open(output / "overview-mask.png") as mask:
        assert np.all(np.array(fore) >= np.array(mask))
        assert fore.getbbox()[3] > mask.getbbox()[3]  # feet of the two stools


def test_native_renderer_selection_is_the_same_on_both_platforms():
    from tools.stage_render_runtime import keep

    for name in ("merge", "path", "aov", "bitmap", "independent", "rectangle", "disk", "thindielectric"):
        assert keep("mitsuba/plugins/" + name + ".dll")
    for name in ("scalar_rgb", "cuda_ad_rgb", "mitsuba_ext", "mitsuba_alias"):
        assert keep("mitsuba/" + name + ".cp311-win_amd64.pyd")
    assert keep("mitsuba/LICENSE.md")
    assert keep("pyoidn/oidn/bin/OpenImageDenoise_device_cpu.dll")
    assert not keep("pyoidn/oidn/bin/OpenImageDenoise_device_cuda.dll")
    assert not keep("mitsuba/llvm_ad_spectral.cp311-win_amd64.pyd")
    assert not keep("mitsuba/plugins/sunsky.dll")
    from tools.stage_render_runtime import OIDN, PLUGINS
    for name in PLUGINS:
        assert keep(f"mitsuba/plugins/{name}.dll") and keep(f"mitsuba/plugins/{name}.dylib")
    for name in ("scalar_rgb", "metal_ad_rgb", "mitsuba_ext", "mitsuba_alias"):
        assert keep(f"mitsuba/{name}.cpython-311-darwin.so")
    assert keep("mitsuba/libmitsuba.dylib") and keep("pyoidn/oidn/lib/libOpenImageDenoise.dylib")
    for name in ("mitsuba/plugins/sunsky.dylib", "mitsuba/llvm_ad_rgb.cpython-311-darwin.so", "mitsuba/mitsuba",
                 "pyoidn/oidn/lib/libOpenImageDenoise.2.dylib", "pyoidn/oidn/bin/oidnTest"):
        assert not keep(name)
    assert {"libOpenImageDenoise_device_cpu.2.5.1.dylib", "OpenImageDenoise_device_cpu.dll"} <= OIDN


def test_short_photo_requests_do_not_silently_ignore_other_instructions():
    from formamill.design_agent import quick_plan

    def shortcut(text):
        return quick_plan({"selection": {"instances": []}}, [text], "zh")

    result = shortcut("给这个工程渲染一张暖光展厅主图，把门板换成胡桃木，画幅 4:5，附上产品蒙版。只改效果图。")
    assert result["status"] == "render" and result["commands"] == []
    assert result["settings"] == {"views": ["overview"], "preset": "boutique", "aspect": "4:5",
                                  "product_mask": True, "finishes": [{"target": "fronts", "finish": "walnut"}]}
    assert shortcut("渲染一张4K木梁阁楼主图和特写")["settings"]["views"] == ["overview", "detail"]
    assert shortcut("渲染一张暖光展厅柜间视角")["settings"] == {"views": ["aisle"], "preset": "boutique"}
    assert shortcut("Render studio hero with walnut doors")["settings"]["preset"] == "studio"
    for text in ("请不要渲染", "渲染主图，把柜子加宽十公分", "渲染4:5和16:9", "渲染日光和暖光",
                 "渲染门板换成胡桃木，再换成其他颜色", "渲染一张上传到展厅"):
        assert shortcut(text) is None


def test_mac_scalar_uses_raw_film_and_normalizes_nonuniform_weights(monkeypatch):
    from formamill.render import engine

    class Film:
        def develop(self, *, raw):
            assert raw
            return np.array([[[2, 4, 6, 2], [0, 0, 0, 0], [1, 2, 3, 0.5]]], dtype=np.float32)

    class Sensor:
        def film(self):
            return Film()

    class Integrator:
        def render(self, scene, *, sensor, spp, seed, develop):
            assert not develop and scene is sample and sensor is eye and (spp, seed) == (5, 197)

    sample, eye = object(), Sensor()
    monkeypatch.setattr(engine.sys, "platform", "darwin")
    monkeypatch.setattr(engine.mi, "variant", lambda: "scalar_rgb")
    result = engine.render_rgb(sample, eye, Integrator(), 5, 197)
    np.testing.assert_array_equal(result, [[[1, 2, 3], [0, 0, 0], [2, 4, 6]]])
