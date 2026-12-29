"""Materials made from recipes: patterns, the library, the commands an assistant uses, and what a photo job accepts."""
from copy import deepcopy
import json

import numpy as np
from PIL import Image
import pytest

from formamill import models
from formamill.agent_commands import COMMANDS, build_candidate
from formamill.domain import DesignError, add, compile_project, definition, digest, project
from formamill.recipe import BASES, check
from formamill.render import guess, library, recipes, settings, surfaces
from formamill.render.photograph import job, samples, targets

GOLD = {"action": "DefineMaterial", "id": "warm-gold", "label": "Warm gold marble", "base": "marble", "color": "#efe8dc",
        "second": "#b08a4e", "gloss": .4}


def cabinet():
    p = project("MATERIAL")
    add(p, "b1", definition("base", 600, 560, 720, doors=2, toe=100_000, back=6000))
    return p


def run(p, *commands, **options):
    return build_candidate(p, list(commands), **options)


@pytest.mark.parametrize("base", BASES)
def test_every_pattern_repeats_without_a_seam_and_is_always_the_same(base):
    made = recipes.pictures({"base": base}, 128)
    assert made.color.shape == (128, 128, 3) and 0 <= made.color.min() and made.color.max() <= .92
    assert .05 <= made.rough.min() and made.rough.max() <= 1 and np.isfinite(made.height).all()
    for picture in (made.color.mean(axis=2), made.rough):
        for axis in (0, 1):
            inside = np.abs(np.diff(picture, axis=axis)).mean(axis=1 - axis)
            seam = np.abs(np.take(picture, 0, axis) - np.take(picture, -1, axis)).mean()
            assert seam <= inside.max() * 1.6 + .02
    recipes._pictures.cache_clear()
    assert np.array_equal(recipes.pictures({"base": base}, 128).color, made.color)


def test_the_built_in_library_is_valid_named_and_small():
    for key, material in library.BUILTIN.items():
        check(material["recipe"])
        assert library.ID.match(key) and len(material["label"]) == 3 and all(material["label"]) and material["group"] in library.GROUPS
        assert material["status"] == "idea"                     # we cannot promise that anybody sells it
    assert set(library.FOR_KIND.values()) <= set(library.BUILTIN) and set(library.FOR_KIND) <= set(guess.KINDS)
    assert len(json.dumps(library.BUILTIN)) < 12_000


@pytest.mark.parametrize("change", [{"base": "cheese"}, {"color": "red"}, {"size_mm": 1e9}, {"gloss": True}, {"file": "/etc/passwd"},
                                    {"wood": "oak"}, {"contrast": float("nan")}])
def test_a_recipe_holds_only_checked_numbers(change):
    with pytest.raises(DesignError):
        check({"base": "marble", **change})


def test_an_assistant_makes_a_material_and_undo_leaves_no_trace():
    p, after, _ = run(cabinet(), GOLD, {"action": "SetFinish", "surface": "fronts", "finish": "warm-gold"})
    assert p["materials"]["warm-gold"]["status"] == "idea" and after["visual"]["materials"]["warm-gold"]["recipe"]["base"] == "marble"
    assert after["parts"] == compile_project(cabinet())["parts"]                    # looks never change a board
    back, _, _ = run(p, {"action": "SetFinish", "surface": "fronts", "finish": "default"}, {"action": "RemoveMaterial", "id": "warm-gold"})
    assert digest(back) == digest(cabinet())
    with pytest.raises(DesignError, match="still used"):
        run(p, {"action": "RemoveMaterial", "id": "warm-gold"})
    p, _, _ = run(p, {"action": "PlaceItem", "id": "sofa", "model": "std.sofa", "position": [0, -2000, 0], "unit": "mm", "finish": "warm-gold"})
    assert settings({"finishes": [{"target": "body", "finish": "warm-gold"}]}, compile_project(p))["finishes"]


@pytest.mark.parametrize("command", [
    {**GOLD, "id": "../secret"}, {**GOLD, "id": "walnut"}, {**GOLD, "id": "marble-white"}, {**GOLD, "size_mm": 1}, {**GOLD, "picture": "x.jpg"},
    {**GOLD, "product": "Stoneco 12"}, {**GOLD, "status": "order"}, {"action": "SetFinish", "surface": "fronts", "finish": "unknown"},
    {"action": "ImportMaterial", "id": "x", "material": {"label": "x", "recipe": {"base": "marble"}}}])
def test_an_assistant_cannot_reach_files_or_claim_a_product(command):
    with pytest.raises(DesignError):
        run(cabinet(), command)
    assert "ImportMaterial" not in COMMANDS


def test_only_a_person_brings_a_material_that_can_be_ordered():
    material = library.check_material("board", {"label": "Board", "status": "order", "product": "Stoneco 12", "recipe": {"base": "marble"}})
    p, _, _ = run(cabinet(), {"action": "ImportMaterial", "id": "board", "material": material}, desktop=True)
    assert p["materials"]["board"]["product"] == "Stoneco 12"
    broken = deepcopy(p)
    broken["materials"]["board"]["recipe"]["file"] = "x"
    with pytest.raises(DesignError):
        compile_project(broken)
    with pytest.raises(DesignError):
        library.check_material("board", {"label": "Board", "status": "order", "recipe": {"base": "marble"}})


def test_a_photo_and_the_live_view_show_the_same_material():
    from formamill.live import batches, texture
    p, after, _ = run(cabinet(), GOLD, {"action": "SetFinish", "surface": "fronts", "finish": "warm-gold", "color": "#28443a", "grain_scale": 2})
    row = next(r for r in after["parts"] if r["role"].startswith("door-"))
    surface = surfaces.finish(row, {}, after["visual"]["look"]["finishes"], after["visual"]["materials"])
    recipe = json.loads(surface.recipe)
    assert recipe["color"] == "#28443a" and recipe["size_mm"] == 4800 and recipe["gloss"] == .4
    shown = next(b for b in batches(after) if b["surface"] == surface)
    assert shown["uv"] is not None and len(texture(surface, 64)[2]) == 64 * 64 * 3
    assert surfaces.finish(row, {}, {"fronts": {"finish": "oak"}}) == surfaces.Surface("oak")           # listed finishes stay as they were


def test_the_library_keeps_own_materials_pictures_and_corrections(tmp_path):
    path = tmp_path / "materials.json"
    mine = library.Library(path)
    mine.add("honed", {"label": "Honed", "recipe": {"base": "marble", "gloss": .3}})
    Image.new("RGB", (40, 30), "#aa8855").save(tmp_path / "board.png")
    key = mine.add_picture("Supplier oak", tmp_path / "board.png", 900, product="Oak 12")
    (tmp_path / "board.png").unlink()
    mine.remember("OAK BOARD", key)
    again = library.Library(path)
    assert again.known == {"OAK BOARD": key} and again.all()[key]["status"] == "order" and again.all()["honed"]["status"] == "idea"
    needs = again.job([key, "honed", "oak-natural", None])
    assert set(needs["own"]) == {"honed"} and needs["pictures"][key]["size_mm"] == 900
    spec = job({"mode": "photos", "materials": {"OAK BOARD": key, "x": "honed", "y": "marble"}, **needs})
    assert spec["materials"]["OAK BOARD"] == key
    assert again.free("Honed") == "honed-2" and again.free("walnut") == "walnut-2" and again.free("大理石") == "material"
    again.remove(key)
    assert not list((tmp_path / "material-pictures").iterdir()) and library.Library(path).known == {}
    path.write_text("not json")
    assert library.Library(path).all().keys() == library.BUILTIN.keys()
    path.write_text(json.dumps({"materials": {"bad": {"label": 3}, "honed": {"label": "Honed", "recipe": {"base": "marble"}}},
                                "pictures": {"x": {"label": "x", "file": "../../secret.png", "size_mm": 100, "gloss": .5, "kind": "wood", "product": ""}}}))
    assert set(library.Library(path).own) == {"honed"} and not library.Library(path).pictures


def test_a_photo_job_refuses_unknown_materials():
    for bad in ({"materials": {"a": "cheese"}}, {"floor": "cheese"}, {"own": {"x": {"base": "cheese"}}}, {"pictures": {"x": {"file": "a.png", "size_mm": 1}}}):
        with pytest.raises(DesignError):
            job({"mode": "photos", **bad})


def test_surfaces_are_recognised_by_name_then_look_then_place():
    top = {"area": 1.5, "flat": .5, "height": .9, "thick": .04}
    assert guess.recognise("Walnut veneer", (.9, .9, .9), None, top) == ("wood", "name")
    assert guess.recognise("*29", (.86, .86, .87), None, top) == ("marble", "place")
    assert guess.recognise("*29", (.86, .86, .87), None, {**top, "height": .2}) == (None, "")
    assert guess.recognise("*29", (.5, .3, .8), None, top)[0] is None


def test_a_customer_reads_which_materials_can_be_bought():
    mine = [{"key": "board", "name": "Board", "group": "stone", "order": "Stoneco 12", "swatch": "#ffffff"}]
    rows = samples("marble", "en", mine)
    assert rows[0]["name"] == "Board" and rows[0]["order"] == "Stoneco 12" and all(r["order"] == "" for r in rows[1:])
    row = targets([{"name": "top", "kind": "marble", "color": "#ffffff", "picture": False, "glass": False}], ["top"], "en", library=True, mine=mine)[0]
    names = [c["name"] for c in row["choices"]]
    assert len(names) == len(set(names)) and names[0] == "Board"


def test_the_guide_tells_an_assistant_about_materials():
    guide = models.guide(run(cabinet(), GOLD)[0])
    assert "warm-gold" in guide["materials"] and "marble-white" in guide["materials"]
    run(cabinet(), guide["material_example"])


def test_a_close_up_gets_no_more_blur_than_a_wide_view():
    from formamill.render.lens import positions
    page = {"eye": [0, 0, 1.5], "target": [0, 4, 1.5], "up": [0, 0, 1], "fov": 60.}
    reach = lambda fov: max(float(np.linalg.norm(np.subtract(p["eye"], page["eye"]))) for p in positions({**page, "fov": fov}, 1, 3.))
    assert reach(25.) * .47 == pytest.approx(reach(60.) * np.tan(np.radians(12.5)))
    assert all(p["target"] == pytest.approx([0, 3, 1.5]) for p in positions(page, 1, 3.))       # everything aims at the sharp distance
    assert positions(page, 0, 3.) == [page]


def test_small_graphics_cards_keep_small_steps(monkeypatch):
    from formamill.render import device
    monkeypatch.setattr(device, "wants_colours", lambda: False)
    for gigabytes, times in ((0, 1), (6, 1), (8, 2), (12, 4), (24, 4)):
        monkeypatch.setattr(device, "_card_memory", lambda size=gigabytes: size * 2**30 - (size > 0) * 2**28)
        assert device._batch() == times * device.BATCH
