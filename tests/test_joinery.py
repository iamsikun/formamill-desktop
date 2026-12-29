"""M3: contact-driven joinery. Golden values are worked by hand from the reference rules (REF_CONNECT_1)."""
from collections import Counter
import json
from zipfile import ZipFile

import ezdxf
import pytest

from formamill.domain import DesignError, add, compile_project, definition, encode, project
from formamill.job import build


def cabinet(family="base", w=600, d=560, h=720, *, joinery=True, mirror=False, turn=0, origin=(0, 0, 0), **kw):
    p = project("SYN_JOIN")
    add(p, "m", definition(family, w, d, h, **kw), origin, turn=turn, mirror=mirror)
    p["manufacturing_scope"] = ["m"]
    if joinery:
        p["joinery"] = {"rules": "REF_CONNECT_1"}
    return p


def ops_on(c, role):
    return {(o["generated"], o["face"], o["type"], tuple(o["at"]), tuple(o["size"]), o["depth"])
            for o in c["operations"] if o["part_id"] == f"m/{role}" and o.get("generated")}


def test_bottom_to_side_joint_matches_hand_calculation():
    """600 x 560 x 720 base, 18 mm boards, no toe or back. Joint length 560: connectors at 50 and 510 from the
    front, dowels 32 inwards at 82 and 478. The side is anchored at the top with local x running down, so the
    bottom's mid-thickness (z = 9) is side local x = 720 - 9 = 711."""
    c = compile_project(cabinet())
    assert not [o for o in c["operations"] if o["validation_errors"]]
    bottom = ops_on(c, "bottom")
    expected_bottom = {
        ("bolt", "x_min", "blind_hole", (50000, 9000), (8000,), 34000),
        ("bolt", "x_min", "blind_hole", (510000, 9000), (8000,), 34000),
        ("dowel", "x_min", "blind_hole", (82000, 9000), (8000,), 30000),
        ("dowel", "x_min", "blind_hole", (478000, 9000), (8000,), 30000),
        ("cam", "front", "blind_hole", (34000, 50000), (15000,), 12500),
        ("cam", "front", "blind_hole", (34000, 510000), (15000,), 12500),
        # the same joint mirrored at the right side (bottom width 564)
        ("cam", "front", "blind_hole", (530000, 50000), (15000,), 12500),
        ("bolt", "x_max", "blind_hole", (50000, 9000), (8000,), 34000),
    }
    assert expected_bottom <= bottom
    side = ops_on(c, "side-L")
    assert {("bolt", "front", "blind_hole", (711000, 50000), (5000,), 12000),
            ("bolt", "front", "blind_hole", (711000, 510000), (5000,), 12000),
            ("dowel", "front", "blind_hole", (711000, 82000), (8000,), 12000),
            ("bolt", "front", "blind_hole", (9000, 50000), (5000,), 12000)} <= side   # top joint at z = 711
    assert all(o["source"].startswith("rule:REF_CONNECT_1@") for o in c["operations"] if o.get("generated"))


def test_joinery_clears_undefined_codes_only_when_enabled():
    plain = Counter(i["code"] for i in compile_project(cabinet(joinery=False, doors=2, drawers=0))["issues"])
    joined = Counter(i["code"] for i in compile_project(cabinet(doors=2))["issues"])
    assert plain["JOINERY_UNDEFINED"] == 1 and plain["HARDWARE_DRILLING_UNDEFINED"] == 1
    assert joined["JOINERY_UNDEFINED"] == 0 and joined["HARDWARE_DRILLING_UNDEFINED"] == 0
    assert "joints" not in compile_project(cabinet(joinery=False))


def _world(row, local):
    return tuple(o + sum(c * a[i] for c, a in zip(local, row["axes"])) for i, o in enumerate(row["origin"]))


def _op_point(row, op):
    x, y, t = row["finished"]
    if op["face"] in ("front", "back"):
        return _world(row, (op["at"][0], op["at"][1], t if op["face"] == "front" else 0))
    u, v = op["at"]
    return _world(row, {"x_min": (0, u, v), "x_max": (x, u, v), "y_min": (u, 0, v), "y_max": (u, y, v)}[op["face"]])


def _signature(c):
    rows = {r["part_id"]: r for r in c["parts"]}
    return Counter((o["generated"], o["size"][0], o["depth"], _op_point(rows[o["part_id"]], o))
                   for o in c["operations"] if o.get("generated"))


@pytest.mark.parametrize("family, kw", [
    ("base", dict(toe=100_000, back=6_000, shelves=(360,), doors=2)),
    ("drawers", dict(toe=100_000, drawers=3)),
    ("wall", dict(doors=2, glass=True)),
    ("wardrobe", dict(back=6_000, doors=2, internal_drawers=2, shelves=(1800,))),
])
@pytest.mark.parametrize("turn", [0, 1, 2, 3])
def test_mirrored_cabinet_drilling_is_the_world_reflection(family, kw, turn):
    h = 2200 if family == "wardrobe" else 720
    plain = compile_project(cabinet(family, h=h, turn=turn, origin=(1000, 2000, 0), **kw))
    mirrored = compile_project(cabinet(family, h=h, turn=turn, origin=(1000, 2000, 0), mirror=True, **kw))
    for c in (plain, mirrored):
        assert not [o["operation_id"] for o in c["operations"] if o["validation_errors"]]
    axis = 0 if turn % 2 == 0 else 1
    lo = min(min(_world(r, (0, 0, 0))[axis], _world(r, r["finished"])[axis]) for r in plain["parts"])
    hi = max(max(_world(r, (0, 0, 0))[axis], _world(r, r["finished"])[axis]) for r in plain["parts"])

    def reflect(key):
        kind, size, depth, point = key
        p = list(point)
        p[axis] = lo + hi - p[axis]
        return kind, size, depth, tuple(p)

    expected = Counter({reflect(k): n for k, n in _signature(plain).items()})
    assert expected == _signature(mirrored)


def test_hinges_cups_and_plates():
    """Wall cabinet, 2 doors, 720 high, 2 mm gaps: door height 716 takes 2 hinges (table: <= 900 mm). Cups 22.5 mm
    from the hinge edge on the inside (back) face, 100 mm from each end; cross plates on the side panel, both holes
    37 mm from the front and 16 mm above and below the cup height."""
    c = compile_project(cabinet("wall", 800, 320, 720, doors=2))
    door1 = {(o["at"][0], o["at"][1]) for o in c["operations"]
             if o["part_id"] == "m/door-1" and o.get("generated") == "hinge-cup"}
    assert door1 == {(22500, 100000), (22500, 616000)}
    door2 = {(o["at"][0], o["at"][1]) for o in c["operations"]
             if o["part_id"] == "m/door-2" and o.get("generated") == "hinge-cup"}
    width = next(r for r in c["parts"] if r["role"] == "door-2")["finished"][0]
    assert door2 == {(width - 22500, 100000), (width - 22500, 616000)}
    assert all(o["face"] == "back" for o in c["operations"] if o.get("generated") == "hinge-cup")
    plates = {(o["at"][0], o["at"][1]) for o in c["operations"]
              if o["part_id"] == "m/side-L" and o.get("generated") == "hinge-plate"}
    # cup world z = gap 2 + 100 = 102 and 2 + 616 = 618; side-L local x = 720 - z
    assert plates == {(618000 - 16000, 37000), (618000 + 16000, 37000), (102000 - 16000, 37000), (102000 + 16000, 37000)}
    tall = compile_project(cabinet("wardrobe", 900, 600, 2200, doors=2))
    assert sum(1 for o in tall["operations"] if o["part_id"] == "m/door-1" and o.get("generated") == "hinge-cup") == 4


@pytest.mark.parametrize("plate, setback", [("cross", 37_000), ("inline", 21_000)])
@pytest.mark.parametrize("mirror", [False, True])
@pytest.mark.parametrize("family, h", [("wall", 720), ("wardrobe", 2200)])
def test_hinge_plate_holes_follow_the_plate_and_stay_on_the_hinge(plate, setback, mirror, family, h):
    """A cross plate has its holes one above the other, centred on the cup; an inline plate has them one behind the
    other at the cup height."""
    p = cabinet(family, 900, 600, h, doors=2, mirror=mirror)
    p["joinery"]["overrides"] = {"hinge_plate": plate, "hinge_plate_setback": setback}
    c = compile_project(p)
    rows = {r["part_id"]: r for r in c["parts"]}
    cups = sorted({_op_point(rows[o["part_id"]], o)[2] for o in c["operations"] if o.get("generated") == "hinge-cup"})
    for side in ("m/side-L", "m/side-R"):
        holes = {_op_point(rows[side], o)[1:] for o in c["operations"]
                 if o["part_id"] == side and o.get("generated") == "hinge-plate"}
        expected = ({(37_000, z + dz) for z in cups for dz in (-16_000, 16_000)} if plate == "cross"
                    else {(y, z) for z in cups for y in (21_000, 53_000)})
        assert holes == expected
    assert not [o for o in c["operations"] if o["validation_errors"]]


def test_slides_pair_side_and_box_holes():
    c = compile_project(cabinet("drawers", toe=100_000, drawers=3))
    side = [o for o in c["operations"] if o["part_id"] in ("m/side-L", "m/side-R") and o.get("generated") == "slide"]
    box = [o for o in c["operations"] if "/drawer-" in o["part_id"] and o.get("generated") == "slide"]
    assert len(side) == len(box) > 0 and len(side) % 6 == 0       # 3 drawers x 2 sides x equal positions
    assert all(o["face"] == "back" for o in box) and all(o["face"] == "front" for o in side)
    rows = {r["part_id"]: r for r in c["parts"]}
    for s in side:
        # every side hole faces a box hole at the same world height and depth position
        sp = _op_point(rows[s["part_id"]], s)
        assert any(_op_point(rows[b["part_id"]], b)[1:] == sp[1:] for b in box)


def test_shelf_pins_under_every_shelf():
    c = compile_project(cabinet("open", 800, 300, 1800, shelves=(400, 800, 1200)))
    pins = [o for o in c["operations"] if o.get("generated") == "shelf-pin"]
    assert len(pins) == 3 * 2 * 2
    shelf = next(r for r in c["parts"] if r["role"] == "shelf-s1")
    rows = {r["part_id"]: r for r in c["parts"]}
    heights = {_op_point(rows[o["part_id"]], o)[2] for o in pins}
    assert heights == {400000 - 6000, 800000 - 6000, 1200000 - 6000}
    assert shelf["origin"][1] == 40000   # shelf front clearance: pins at 40 + 37 = 77 from the front
    assert {o["at"][1] for o in pins} == {77000, 300000 - 37000}


def test_override_suppresses_overlapping_generated_hole_only():
    p = cabinet()
    p["definitions"]["m"]["operations"] = {"side-L": [
        {"id": "own", "face": "front", "type": "blind_hole", "at": [711000, 50000], "size": [10000], "depth": 12000,
         "source": "factory decision", "override": True}]}
    c = compile_project(p)
    side = [o for o in c["operations"] if o["part_id"] == "m/side-L"]
    assert not [o for o in side if o.get("generated") and o["at"] == [711000, 50000]]
    assert any(o["operation_id"] == "m/side-L/own" and not o["validation_errors"] for o in side)
    assert any(o.get("generated") == "dowel" and o["at"] == [711000, 82000] for o in side)
    p["definitions"]["m"]["operations"]["side-L"][0]["override"] = False
    clash = compile_project(p)
    assert "OPERATION_CONFLICT" in next(o for o in clash["operations"] if o["operation_id"] == "m/side-L/own")["validation_errors"]


def test_joints_and_purchasing_lines():
    c = compile_project(cabinet(toe=100_000, back=6_000, doors=2))
    methods = Counter(j["method"] for j in c["joints"])
    assert methods["fixing_without_machining"] == 2           # the 6 mm back against both sides
    lines = {row["kind"]: row["quantity"] for row in c["purchasing"] if row["item_id"].startswith("m/joinery-")}
    assert lines["cam-connectors"] == sum(j["connectors"] for j in c["joints"] if j["method"] == "cam_dowel")
    assert lines["dowels"] == sum(j["dowels"] for j in c["joints"])
    assert {"code": "HARDWARE_MODEL_UNCONFIRMED", "subject": "m/joinery-dowels"} in c["issues"]


@pytest.mark.parametrize("spec, message", [
    ({"rules": "NOPE"}, "joinery is"),
    ({"rules": "REF_CONNECT_1", "extra": 1}, "joinery is"),
    ({"rules": "REF_CONNECT_1", "overrides": {"cam_depth": -1}}, "positive"),
    ({"rules": "REF_CONNECT_1", "overrides": {"glue": 1}}, "Unknown joinery override"),
    ({"rules": "REF_CONNECT_1", "overrides": {"connector": "nail"}}, "Connector"),
    ({"rules": "REF_CONNECT_1", "overrides": {"hinge_plate": "wing"}}, "Hinge plate"),
])
def test_bad_joinery_specs(spec, message):
    p = cabinet()
    p["joinery"] = spec
    with pytest.raises(DesignError, match=message):
        compile_project(p)


def test_dowel_only_and_screw_overrides():
    dowel = cabinet()
    dowel["joinery"]["overrides"] = {"connector": "dowel"}
    c = compile_project(dowel)
    assert {j["method"] for j in c["joints"]} == {"dowel"} and not any(o.get("generated") == "cam" for o in c["operations"])
    screw = cabinet()
    screw["joinery"]["overrides"] = {"connector": "screw"}
    c = compile_project(screw)
    assert {j["method"] for j in c["joints"]} == {"screw"}
    assert all(o["type"] == "through_hole" for o in c["operations"] if o.get("generated") == "screw")
    assert not [o for o in c["operations"] if o["validation_errors"]]


def test_digest_and_package_include_generated_drilling(tmp_path):
    p = cabinet(doors=2)
    a, b = compile_project(p), compile_project(json.loads(encode(p)))
    assert encode(a) == encode(b)
    assert compile_project(cabinet(joinery=False, doors=2))["manufacturing_digest"] != a["manufacturing_digest"]
    build(p, tmp_path / "job.zip")
    with ZipFile(tmp_path / "job.zip") as zf:
        index = json.loads(zf.read("reference-dxf/index.json"))
        bottom = next(row["file"] for row in index["board_files"] if row["part_id"] == "m/bottom")
        (tmp_path / "bottom.dxf").write_bytes(zf.read(bottom))
    msp = ezdxf.readfile(tmp_path / "bottom.dxf").modelspace()
    assert len(msp.query('LINE[layer=="FM_X_MIN_BLIND_HOLE"]')) == 4
    assert len(msp.query('CIRCLE[layer=="FM_FRONT_BLIND_HOLE"]')) == 4      # cams, two per side
