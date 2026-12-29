"""Interactive photos, SketchUp photos, rooms, customer offers and drafts. Every input here is made up."""
from copy import deepcopy
import json
import re

import numpy as np
from PIL import Image
import pytest

from formamill import staging
from formamill.agent_commands import build_candidate
from formamill.agent_service import DRAFT_LIMIT, Journal, LOCAL, Service
from formamill.domain import DesignError, compile_project, digest
from formamill.fixtures import syn_box, syn_f03
from formamill.render import ideas, living, match, offer, photograph, settings, tone
from formamill.render.checks import passes
from formamill.render.layers import WHITE, mix, pick, unpack
from formamill.render.surfaces import linear
from test_agent_service import Host, Doc, error, result


# ------------------------------------------------------------------------------------------ layers
def scene(albedo, light=.6, rest=.1):
    """A made-up picture whose light bounces off one painted part exactly once."""
    return np.asarray(albedo, dtype=float) * light + rest


def test_any_paint_is_a_blend_of_the_black_and_white_pass():
    layers = [{"kind": k, "group": "daylight", **({"target": 0} if k != "base" else {})} for k in ("base", "black", "white")]
    pictures = [np.broadcast_to(scene(a), (4, 4, 3)).astype(np.float32) for a in ((.5, .3, .2), (0, 0, 0), (WHITE,) * 3)]
    for colour in ("#efede6", "#34473a", "#000000"):
        _, value = pick({"paint": colour}, 0)
        want = tone.to_bytes(np.broadcast_to(scene(value), (4, 4, 3)).astype(np.float32))
        got = mix(pictures, layers, {"daylight": 1}, {0: ("paint", value)})
        assert abs(want.astype(int) - got).max() <= 1
    # A stain multiplies the colour that is already there.
    got = mix(pictures, layers, {"daylight": 1}, {0: ("stain", (.5, .4, .3))})
    want = tone.to_bytes(np.broadcast_to(scene(np.multiply((.5, .3, .2), (.5, .4, .3))), (4, 4, 3)).astype(np.float32))
    assert abs(want.astype(int) - got).max() <= 1


def test_light_groups_add_and_an_exact_finish_replaces_the_picture():
    layers = [{"kind": "base", "group": "daylight"}, {"kind": "base", "group": "lamps"},
              {"kind": "swap", "group": "daylight", "target": 0, "option": 0}, {"kind": "swap", "group": "lamps", "target": 0, "option": 0},
              {"kind": "xray", "group": "daylight"}, {"kind": "xray", "group": "lamps"}]
    a, b, c, d, e, f = (np.full((2, 2, 3), v, dtype=np.float32) for v in (.3, .2, .1, .05, .5, .1))
    show = lambda data: tone.to_bytes(data)                                                      # noqa: E731
    pictures = [a, b, c, d, e, f]
    assert (mix(pictures, layers, {"daylight": 1, "lamps": .5}) == show(a + .5 * b)).all()
    assert (mix(pictures, layers, {"daylight": 1, "lamps": 1}, {0: ("swap", 0)}) == show(c + d)).all()
    assert (mix(pictures, layers, {"daylight": 1, "lamps": 1}, xray=1.) == show(e + f)).all()


def baked():
    rng = np.random.default_rng(3)
    ids = np.zeros((20, 32), dtype=np.uint16)
    ids[5:15, 4:20], ids[5:15, 20:28] = 1, 2
    table = {1: {"label": "</script><script>alert(1)", "target": "fronts", "part": "a/door-1", "finish": "oak", "size": "600 × 700 mm"},
             2: {"label": "Side", "target": None, "part": "a/side-L", "finish": "oak", "size": ""}}
    light = [np.clip(rng.random((40, 64, 3)) * v, 0, 1).astype(np.float32) for v in (.8, .2, .02, .7)]
    layers = [{"group": "daylight", "kind": "base"}, {"group": "lamps", "kind": "base"},
              {"group": "daylight", "kind": "black", "target": "fronts"}, {"group": "daylight", "kind": "white", "target": "fronts"}]
    return [{"page": {"name": "主图", "eye": [0, 0, 0], "target": [0, 1, 0]}, "layers": layers, "pictures": light, "ids": ids, "table": table}]


TARGETS = [{"id": "fronts", "label": "Doors", "swatch": "#aa8866", "choices": [{"name": "Navy", "paint": "#2b3a52"}]}]


def test_a_shared_file_hides_names_until_asked_and_cannot_reach_the_network(tmp_path):
    rows = baked()
    data = living.write(rows, tmp_path / "a.html", title="</script>x", groups=["daylight", "lamps"], targets=TARGETS)
    text = (tmp_path / "a.html").read_text(encoding="utf-8")
    assert "a/door-1" not in text and "Side" not in text and "alert(1)" not in text and "600 × 700" not in text
    assert text.count("</script>") == 1 and "connect-src 'none'" in text and "default-src 'none'" in text
    assert not re.search(r"""(?:src|href)\s*=\s*["']https?:""", text)
    found = living.contents(data)
    assert found["part_names"] == [] and not found["sizes"] and found["note"] == "" and found["customer_choices"] == ["Doors"]
    named = living.write(baked(), tmp_path / "b.html", title="x", groups=["daylight", "lamps"], targets=TARGETS, names=True, note="PHP 10")
    found = living.contents(named)
    assert "Side" in found["part_names"] and found["sizes"] and found["note"] == "PHP 10"
    assert (tmp_path / "b.html").read_text(encoding="utf-8").count("</script>") == 1


def test_default_sliders_match_the_photo_and_the_desktop_copy_can_be_clicked(tmp_path):
    rows = baked()
    data = living.write(rows, tmp_path / "a.html", title="x", groups=["daylight", "lamps"], targets=TARGETS)
    photo = tone.to_bytes(sum(rows[0]["pictures"][:2]))
    shown = mix(rows[0]["packed"], rows[0]["layers"], {"daylight": 1, "lamps": 1})
    assert abs(photo.astype(int) - shown).mean() <= 2
    living.desktop_copy(data, rows, tmp_path / "desktop")
    view = json.loads((tmp_path / "desktop/view.json").read_text(encoding="utf-8"))
    page = view["pages"][0]
    with Image.open(tmp_path / "desktop" / page["ids"]) as image:
        code = np.asarray(image)[10, [10, 22]].astype(int) @ [1, 256, 0]
    assert [page["links"][str(c)] for c in code] == ["a/door-1", "a/side-L"]   # every board, also those a customer cannot change
    with Image.open(tmp_path / "desktop" / page["layers"][0]["file"]) as image:
        assert unpack(np.asarray(image), page["layers"][0]["scale"]).shape == (40, 64, 3)


def test_lamps_that_never_show_get_no_slider(tmp_path):
    data = living.write(baked(), tmp_path / "a.html", title="x", groups=["daylight", "lamps", "file"], targets=TARGETS)
    assert [g["id"] for g in data["groups"]] == ["daylight", "lamps"]


def test_true_colour_keeps_a_paint_chip():
    for chip in ("#d3bd9d", "#8b9a83", "#34473a", "#6f4d38"):
        value = linear(np.array(list(bytes.fromhex(chip[1:]))) / 255)
        shown = tone.to_bytes(np.broadcast_to(value + .04, (1, 1, 3)).astype(np.float32), 0, "true")[0, 0]   # .04 is the sheen
        gap = match.lab(linear(shown / 255.)) - match.lab(value)
        assert np.linalg.norm(gap) < 3, chip


# ------------------------------------------------------------------------------------------ customer offers
def test_a_customer_choice_returns_as_commands_and_a_changed_file_is_refused(tmp_path):
    p = syn_f03()
    compiled = compile_project(p)
    recipe = settings({"views": ["overview"], "finishes": [{"target": "fronts", "finish": "walnut"}]}, compiled, local=True)
    rows = offer.targets(compiled, recipe, ("fronts", "body"), "en")
    assert [r["id"] for r in rows] == ["fronts", "body"] and rows[0]["swatch"] == offer.PICTURED["walnut"]
    assert "walnut" not in [c["finish"] for c in rows[0]["choices"]]
    secret = offer.key(tmp_path)
    assert offer.key(tmp_path) == secret and (tmp_path / "offers.key").stat().st_size == 32
    deal = offer.make({"project": p["id"], "revision": "r1"}, rows, secret)
    assert p["id"] not in json.dumps(deal)

    def answer(finishes=(1, -1), deal=deal, **extra):
        return json.dumps({"format": offer.FORMAT, "version": 1, "offer": deal, "choices": {"finishes": list(finishes), "lights": {}}, **extra}).encode()

    found = offer.read(answer(notes=[{"at": [1, 2.5, 1], "text": " A\nlower\x07 shelf  here "}, {"at": [0, 0, 0], "text": " "}]), p["id"], secret)
    commands = found["commands"]
    assert found["notes"] == [{"at": [1.0, 2.5, 1.0], "text": "A lower shelf here"}]
    assert offer.read(answer((-1, -1), notes=[{"at": [0, 0, 0], "text": "Good"}]), p["id"], secret)["commands"] == []
    assert found["revision"] == "r1" and commands == [{"action": "SetFinish", "surface": "fronts", "finish": rows[0]["choices"][1]["finish"]}]
    after = build_candidate(p, commands)[1]
    assert after["manufacturing_digest"] == compiled["manufacturing_digest"]
    changed = deepcopy(deal)
    changed["surfaces"][0][1][1] = "marble"
    for data, words in ((answer(deal=changed), "changed"), (answer(deal={**deal, "seal": "é"}), "changed"), (answer((99, -1)), "changed"),
                        (answer((True, -1)), "changed"), (answer((1,)), "changed"), (answer((-1, -1)), "kept"),
                        (answer(version=2), "not a FormaMill"), (answer(notes=[{"at": [0, 0, float("nan")], "text": "x"}]), "not a FormaMill"),
                        (answer(notes=[{"at": [0, 0, 0], "text": "x"}] * 21), "not a FormaMill"), (answer(notes=["x"]), "not a FormaMill"), (b"{", "not a FormaMill"), (b"[]", "not a FormaMill"),
                        (b"[" * 200_000, "not a FormaMill"), (b" " * (offer.LIMIT + 1), "not a FormaMill")):
        with pytest.raises(DesignError, match=words):
            offer.read(data, p["id"], secret)
    with pytest.raises(DesignError, match="another project"):
        offer.read(answer(), "someone-else", secret)
    with pytest.raises(DesignError, match="another computer"):
        offer.read(answer(), p["id"], b"x" * 32)


def test_a_reply_about_a_sketchup_file_is_a_list_to_read(tmp_path):
    secret = offer.key(tmp_path)
    rows = photograph.targets([{"name": "Oak veneer 3", "color": "#aa8866", "picture": True, "glass": False}], ["Oak veneer 3", "floor"], "en")
    deal = offer.make_file("ab" * 32, rows, secret)
    assert "Oak veneer 3" not in json.dumps(deal)
    data = json.dumps({"format": offer.FORMAT, "version": 1, "offer": deal, "choices": {"finishes": [0, -1]}}).encode()
    found = offer.read(data, "skp:" + "ab" * 32, secret)
    assert found["commands"] == [] and found["picks"] == [(rows[0]["label"], rows[0]["choices"][0]["name"])]
    with pytest.raises(DesignError, match="another project"):
        offer.read(data, "skp:" + "cd" * 32, secret)


# ------------------------------------------------------------------------------------------ rooms, looks, checks
ROOM = [{"action": "SetRoom", "unit": "mm", "width": 5200, "depth": 4200, "height": 2700, "floor": "parquet",
         "openings": [{"wall": "left", "kind": "window", "at": 900, "size": [1800, 1500], "sill": 700}],
         "sun": {"latitude": 14.6, "month": 3, "day": 21, "hour": 9, "facing": 0}},
        {"action": "SetLight", "id": "pendants", "kind": "pendant", "over": "vanity", "count": 3, "kelvin": 3000},
        {"action": "SetCamera", "id": "hero", "look_at": "vanity", "height": 1350, "unit": "mm", "lens_mm": 28}]


def test_a_room_never_changes_the_cut_list_and_reads_well():
    from formamill.ui.visuals import effects, summary_parts
    p = syn_f03()
    before = compile_project(p)
    candidate, after, change = build_candidate(p, ROOM)
    assert after["manufacturing_digest"] == before["manufacturing_digest"] and after["revision"] != before["revision"]
    assert candidate["staging"]["lights"]["pendants"]["count"] == 3
    parts, used = summary_parts(change["fields"], "zh-Hans")
    assert "拍摄房间已更新" in parts and "拍摄灯具 pendants" in parts and used == len(change["fields"])
    assert effects(change["fields"])["look"] and "camera" in settings({"camera": "hero", "views": ["overview"]}, after, local=True)
    back, _, _ = build_candidate(candidate, [{"action": "SetRoom", "remove": True}, {"action": "RemoveStaging", "id": "hero", "kind": "camera"},
                                             {"action": "RemoveStaging", "id": "pendants", "kind": "light"}])
    assert digest(back) == digest(p)


def test_the_ceiling_ends_at_the_wall_so_the_sun_gets_in():
    from formamill.render.device import choose
    choose("cpu")
    from formamill.render.board_stage import BoardStage
    from formamill.render.room import THICK, size
    _, compiled, _ = build_candidate(syn_f03(), ROOM)
    source = BoardStage(compiled, {"views": ["overview"], "quality": "preview"}).source
    left, right, _, back, _ = size(source, compiled["staging"]["room"] if "staging" in compiled else source.visual["staging"]["room"])
    for name in ("floor", "ceiling"):
        x, y = source.planes[name][1][0][:, 0], source.planes[name][1][0][:, 1]
        assert x.min() >= left - THICK - 1e-6 and x.max() <= right + THICK + 1e-6 and y.max() <= back + THICK + 1e-6


@pytest.mark.parametrize("change", [{"width": 200}, {"openings": [{"wall": "left", "kind": "door", "at": 4000, "size": [900, 2100]}]},
                                    {"openings": [{"wall": "back", "kind": "window", "at": 0, "size": [900, 2900]}]}])
def test_impossible_rooms_are_refused(change):
    with pytest.raises(DesignError):
        build_candidate(syn_f03(), [{**ROOM[0], **change}])


def test_project_rules_are_reported_and_kept_out_of_the_cut_list():
    p = syn_box()
    before = compile_project(p)
    _, after, change = build_candidate(p, [{"action": "SetRule", "id": "narrow", "rule": "max_width", "target": "box", "value": 500, "unit": "mm"}])
    assert [i["code"] for i in after["issues"] if i["code"] == "PROJECT_RULE_BROKEN"] and after["manufacturing_digest"] == before["manufacturing_digest"]
    assert any(r["code"] == "PROJECT_RULE_BROKEN" for r in change["issues"]["added"])


def test_the_sun_is_where_it_should_be():
    east = staging.sun_direction({"latitude": 0, "month": 3, "day": 21, "hour": 9, "facing": 0})
    assert east[0] > .6 and east[2] > .6 and abs(east[1]) < .1                 # facing north, the morning sun is on the right
    assert staging.sun_direction({"latitude": 14, "month": 6, "day": 1, "hour": 1, "facing": 0}) is None


def test_looks_differ_repeat_and_combine():
    rows = ideas.propose(9, 4)
    assert rows == ideas.propose(9, 4) and len({json.dumps(r) for r in rows}) == 9
    rows = ideas.propose(9, 4, slots=("fronts", "body"))                       # the made-up cabinet has no counter
    one = ideas.combine(rows, 0, 1, 2)
    assert (one["room"], one["light"], one["finishes"]) == (rows[0]["room"], rows[1]["light"], rows[2]["finishes"])
    p = syn_f03()
    assert build_candidate(p, ideas.commands(one))[1]["manufacturing_digest"] == compile_project(p)["manufacturing_digest"]
    assert ideas.settings(one, {"aspect": "4:3", "quality": "print"})["quality"] == "preview"


def test_a_reference_photo_gives_settings_not_pixels():
    photo = np.zeros((120, 160, 3), dtype=np.uint8) + np.array([226, 222, 214], dtype=np.uint8)
    photo[40:, 20:140] = 111, 77, 56
    found = match.read(photo)
    assert found["finishes"]["fronts"] == "walnut" and found == match.read(photo)
    dark = match.read(np.zeros((50, 50, 3), dtype=np.uint8) + np.array([30, 24, 20], dtype=np.uint8))
    assert dark["light"] == "night"


def test_measured_checks():
    good = {"burnt": 0, "black": 0, "product": .4, "through_cabinets": [], "blocked_doors": [], "camera_inside": []}
    assert passes(good)
    for bad in ({"burnt": .3}, {"black": .4}, {"product": .01}, {"blocked_doors": ["x"]}, {"camera_inside": ["x"]}):
        assert not passes({**good, **bad})


# ------------------------------------------------------------------------------------------ drafts for an assistant
class Drafts:
    def __init__(self):
        self.started = []

    def start(self, action, owner, doc, project, binding, compiled, *, recipe=None, temporary=False, **_):
        self.started.append((action, owner, compiled, recipe, temporary))
        return {"operation": f"op{len(self.started)}", "state": "running"}


@pytest.fixture
def drafting(tmp_path):
    doc = Doc(syn_f03())
    service = Service(Host(doc), Journal(tmp_path / "journal.db"), outputs=Drafts())
    service.grant("client-a", service.bind(doc)["document"])
    return doc, service


def test_one_approval_allows_a_limited_number_of_drafts(drafting):
    doc, service = drafting
    asked = []
    service.on_authorize = lambda *a: asked.append(a)
    args = {**service.bind(doc), "drafts": 2, "commands": [{"action": "SetFinish", "surface": "fronts", "finish": "navy"}]}
    error(service.invoke("look", args, "client-a"), "APPROVAL_REQUIRED")
    assert asked[0][1] == "look" and not service.outputs.started
    service.authorize_action("client-a", "look", args)
    assert result(service.invoke("look", args, "client-a"))["drafts_left"] == 1
    other = {**args, "commands": [{"action": "SetLook", "light": "evening"}]}      # a different idea needs no new approval
    assert result(service.invoke("look", other, "client-a"))["drafts_left"] == 0
    error(service.invoke("look", args, "client-a"), "APPROVAL_REQUIRED")
    action, _, compiled, recipe, temporary = service.outputs.started[0]
    assert (action, temporary, recipe["quality"], recipe["facts"], len(recipe["views"])) == ("look", True, "preview", True, 1)
    assert compiled["revision"] != service.bind(doc)["revision"] and doc.project == syn_f03()
    # Drafts give no other right, and stopping or disconnecting takes them back.
    service.authorize_action("client-a", "look", args)
    error(service.invoke("render", service.bind(doc), "client-a"), "APPROVAL_REQUIRED")
    error(service.invoke("save", service.bind(doc), "client-a"), "APPROVAL_REQUIRED")
    service.stop_drafts()
    error(service.invoke("look", args, "client-a"), "APPROVAL_REQUIRED")
    service.authorize_action("client-a", "look", args)
    service.revoke("client-a")
    assert not service.drafts


def test_a_draft_request_cannot_exceed_the_limit_or_reach_the_cut_scope(drafting):
    doc, service = drafting
    error(service.invoke("look", {**service.bind(doc), "drafts": DRAFT_LIMIT + 1}, "client-a"), "INVALID_INPUT")
    error(service.invoke("look", {**service.bind(doc), "commands": [{"action": "SetManufacturingScope", "targets": ["vanity"]}]}, LOCAL),
          "ACCESS_DENIED")
    error(service.invoke("look", {**service.bind(doc), "commands": [{"action": "Nonsense"}]}, LOCAL), "INVALID_INPUT")
    assert not service.outputs.started


# ------------------------------------------------------------------------------------------ SketchUp files
@pytest.fixture(scope="module")
def sketch(tmp_path_factory):
    from openskp.create import create
    b = create()
    red, clear = b.add_material("Red gloss", (200, 40, 30)), b.add_material("Glass", (200, 220, 220), .3)
    hidden = b.add_layer("Notes")
    square = [(0, 0, 0), (40, 0, 0), (40, 0, 40), (0, 0, 40)]
    with b.add_component_definition("Panel") as panel:
        panel.add_face(square)
    b.add_instance(panel, name="Painted", material=red, translation=(0, 60, 0))
    b.add_instance(panel, name="Plain", translation=(50, 60, 0))
    b.add_instance(panel, name="Gone", translation=(100, 60, 0), hidden=True)
    b.add_instance(panel, name="Memo", translation=(0, 20, 0), layer=hidden)
    b.add_instance(panel, name="Window", material=clear, translation=(0, 50, 0))
    b.add_face([(-60, -60, 0), (120, -60, 0), (120, 80, 0), (-60, 80, 0)])
    b.add_scene("Front", (45, -50, 30), (45, 60, 20))
    path = tmp_path_factory.mktemp("skp") / "made-up.skp"
    b.save(str(path))
    return path


def test_a_sketchup_file_becomes_a_scene_in_metres(sketch, tmp_path):
    from formamill.skp_scene import load
    scene = load(sketch, tmp_path / "cache")
    names = [m["name"] for m in scene.info["materials"]]
    painted = [i for i, m in enumerate(scene.meshes) if m[4] >= 0 and names[m[4]] == "Red gloss"]
    assert [scene.label(scene.meshes[i][7]) for i in painted] == ["Painted"]          # paint on a component reaches its bare faces
    assert "Gone" not in [scene.label(m[7]) for m in scene.meshes] and scene.info["report"]["hidden parts left out"] == 1
    start, _, count = scene.meshes[painted[0]][:3]
    assert np.ptp(scene.pos[start:start + count], axis=0) == pytest.approx([1.016, 0, 1.016], abs=1e-5)
    assert len(scene.visible(["Notes"])) == len(scene.meshes) - 1
    assert scene.info["pages"][0]["name"] == "Front" and scene.info["pages"][0]["eye"][1] == pytest.approx(-1.27)
    before = (scene.folder / "pos.npy").stat().st_mtime_ns
    assert (load(sketch, tmp_path / "cache").folder / "pos.npy").stat().st_mtime_ns == before


def test_a_sketchup_file_can_be_photographed_and_shared(sketch, tmp_path):
    from formamill.render import photograph
    small = photograph.run(sketch, tmp_path / "small", photograph.job({"mode": "thumbnails"}), tmp_path / "cache", device="cpu")
    assert small["files"][0]["name"] == "0.jpg" and not small["scenes"][0].get("blocked")
    assert "daylight" in [g["id"] for g in small["guesses"]]
    spec = photograph.job({"mode": "living", "scenes": [0], "quality": "draft", "repaint": ["Red gloss"], "language": "en"})
    made = photograph.run(sketch, tmp_path / "file", spec, tmp_path / "cache", device="cpu")
    text = (tmp_path / "file/living.html").read_text(encoding="utf-8")
    assert made["contents"]["customer_choices"] == ["Finish 1"] and "Red gloss" not in text and "Painted" not in text
    with pytest.raises(DesignError, match="no surface called"):
        photograph.run(sketch, tmp_path / "no", {**spec, "repaint": ["Nope"]}, tmp_path / "cache", device="cpu")


def test_windows_build_ships_every_plugin_the_photos_name():
    from pathlib import Path
    from tools.stage_render_runtime import PLUGINS
    import formamill.render as package
    named = set()
    for path in Path(package.__file__).parent.rglob("*.py"):
        named |= set(re.findall(r'"type": "([a-z_]+)"', path.read_text(encoding="utf-8")))
    assert named - {"object", "string", "array", "scene", "rgb"} <= PLUGINS
    assert "regular" in PLUGINS          # Mitsuba makes one for every sky. Only a real Windows run showed it
