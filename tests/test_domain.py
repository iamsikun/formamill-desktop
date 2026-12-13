"""Independent arithmetic oracles for reference constructions."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import json

import pytest

from formamill.domain import DesignError, EditSession, add, compile_project, definition, duplicate, encode, project, um
from formamill.fixtures import batch, syn_box, syn_edge, syn_ops
from formamill.nesting import plan, verify
from formamill.quotation import estimate


def one(family, w, d, h, **kwargs):
    p = project("GOLDEN")
    add(p, "m", definition(family, w, d, h, **kwargs))
    p["manufacturing_scope"] = ["m"]
    return p


def expect(p, rows, *, default_material="REF_WHITE_18"):
    c = compile_project(p)
    actual = {r["part_id"].split("/", 1)[1]:
              (tuple(v / 1000 for v in r["finished"]), r["material"]) for r in c["parts"]}
    assert actual == {role: (entry, default_material) if isinstance(entry[0], (int, float)) else entry
                      for role, entry in rows.items()}
    assert all(r["quantity"] == 1 and not any(r["edges"].values()) for r in c["parts"])
    assert all(r["core"] == r["blank"] == r["finished"] for r in c["parts"])
    assert encode(c) == encode(compile_project(json.loads(encode(p))))
    return c


def test_syn_box():
    p = syn_box()
    expect(p, {"side-L": (720, 560, 18), "side-R": (720, 560, 18),
               "top": (564, 560, 18), "bottom": (564, 560, 18), "shelf-s1": (560, 520, 18)})
    s = EditSession(p)
    c = s.apply(lambda d: d["definitions"]["box"].update(width=700000))
    assert {r["role"]: r["finished"][0] / 1000 for r in c["parts"]} == {
        "side-L": 720, "side-R": 720, "top": 664, "bottom": 664, "shelf-s1": 660}
    s.undo()
    assert s.current == p
    s.redo()
    assert s.current["definitions"]["box"]["width"] == 700000


def test_edge():
    board, = compile_project(syn_edge())["parts"]
    assert board["finished"] == [800000, 500000, 18000]
    assert board["core"] == [800000, 497000, 18000]
    assert board["blank"] == [806000, 503000, 18000]
    assert board["edges"]["y_min"]["thickness"] == 1000
    assert board["edges"]["y_max"]["thickness"] == 2000


def test_open_high_with_stock_failure():
    p = one("open", 1200, 450, 2650, back=6000, shelves=(650, 1300))
    c = expect(p, {"side-L": (2650, 450, 18), "side-R": (2650, 450, 18),
                   "top": (1164, 444, 18), "bottom": (1164, 444, 18), "back": (1164, 2614, 6),
                   "shelf-s1": (1160, 404, 18), "shelf-s2": (1160, 404, 18)})
    n = plan(c)
    assert verify(c, n)["unplaced"] == 3
    assert {r["part_id"] for r in n["unplaced"]} == {"m/side-L", "m/side-R", "m/back"}


def test_wall_pair():
    p = one("wall", 900, 380, 800, doors=2, back=6000, front_material="REF_DARK_18")
    c = expect(p, {"side-L": (800, 380, 18), "side-R": (800, 380, 18), "top": (864, 374, 18),
                   "bottom": (864, 374, 18), "back": (864, 764, 6),
                   "door-1": ((447, 796, 18), "REF_DARK_18"), "door-2": ((447, 796, 18), "REF_DARK_18")})
    assert c["purchasing"][0]["quantity"] == 4 and c["purchasing"][0]["sku"] is None


def test_drawer_bank():
    p = one("drawers", 600, 550, 400, toe=50000, back=6000, drawers=1)
    c = expect(p, {"side-L": (350, 550, 18), "side-R": (350, 550, 18), "top": (564, 544, 18),
                   "bottom": (564, 544, 18), "back": (564, 314, 6), "toe": (564, 50, 18),
                   "drawer-1-front": (596, 346, 18),
                   "drawer-1-bottom": ((538, 509, 6), "REF_DRAWER_BOTTOM_6"),
                   "drawer-1-left": ((150, 509, 12), "REF_DRAWER_12"),
                   "drawer-1-right": ((150, 509, 12), "REF_DRAWER_12"),
                   "drawer-1-inner-front": ((514, 150, 12), "REF_DRAWER_12"),
                   "drawer-1-inner-back": ((514, 150, 12), "REF_DRAWER_12")})
    assert c["purchasing"][0]["kind"] == "slide-pairs" and c["purchasing"][0]["quantity"] == 1


def test_vanity_rectangular_pipe_opening():
    cut = {"type": "rectangular_opening", "face": "front", "at": [100000, 200000],
           "size": [80000, 100000], "depth": 6000, "source": "REF_PIPE"}
    p = one("vanity", 600, 562, 580, back=6000, toe=90000, doors=2, operations={"back": [cut]})
    c = expect(p, {"side-L": (490, 562, 18), "side-R": (490, 562, 18), "top": (564, 556, 18),
                   "bottom": (564, 556, 18), "back": (564, 454, 6), "toe": (564, 90, 18),
                   "door-1": (297, 486, 18), "door-2": (297, 486, 18)})
    op, = c["operations"]
    assert op == {**cut, "part_id": "m/back", "operation_id": "m/back/op1", "validation_errors": []}


def test_mirror_and_back_groove():
    c = compile_project(syn_ops())
    assert [(r["part_id"], r["finished"], r["axes"][0], r["origin"][0]) for r in c["parts"]] == [
        ("left/board", [240000, 150000, 18000], (1, 0, 0), 0),
        ("right/board", [240000, 150000, 18000], (1, 0, 0), 280000),
        ("unresolved/board", [180000, 140000, 18000], (1, 0, 0), 560000)]
    actual = {(op["part_id"], op["type"]): (op["face"], op["at"], op["size"], op["depth"])
              for op in c["operations"] if not op["validation_errors"]}
    oracle = {"blind_hole": ("front", [35000, 60000], [5000], 11000),
              "through_hole": ("front", [160000, 45000], [8000], 18000),
              "straight_groove": ("back", [40000, 120000], [150000, 6000], 4000)}
    # The mirrored board is re-expressed in a right-handed frame: local x -> X - x (minus width for rectangles).
    mirrored = {"blind_hole": ("front", [205000, 60000], [5000], 11000),
                "through_hole": ("front", [80000, 45000], [8000], 18000),
                "straight_groove": ("back", [50000, 120000], [150000, 6000], 4000)}
    assert actual == {**{("left/board", kind): dims for kind, dims in oracle.items()},
                      **{("right/board", kind): dims for kind, dims in mirrored.items()}}
    bad = [op for op in c["operations"] if op["validation_errors"]]
    assert len(bad) == 1 and bad[0]["operation_id"] == "unresolved/board/op1"
    assert set(bad[0]["validation_errors"]) == {"UNKNOWN_OR_UNSUPPORTED_FACE", "UNSUPPORTED_OPERATION"}


def test_corner_and_filler():
    p = one("corner", 600, 560, 800)
    add(p, "filler", definition("panel", 60, 800, 18, orientation="vertical"), (600, 0, 0))
    add(p, "return", definition("base", 800, 560, 800), (660, 0, 0), turn=3)
    c = compile_project(p)
    assert Counter(tuple(n // 1000 for n in r["finished"]) for r in c["parts"]) == {
        (60, 800, 18): 1, (800, 560, 18): 4, (564, 560, 18): 2, (764, 560, 18): 2}
    assert next(r for r in c["parts"] if r["part_id"] == "return/top")["axes"] == [(0, 1, 0), (1, 0, 0), (0, 0, -1)]


@pytest.mark.parametrize(("kind", "width", "height", "count", "known"), [
    ("exact", 2430, 1210, 1, 1), ("splitX", 1200, 1210, 2, 1), ("splitY", 2430, 600, 2, 1),
    ("grid", 1200, 600, 4, 1), ("threeAcross", 780, 1210, 3, 1), ("quarter", 590, 600, 8, 1),
    ("onePer", 1500, 800, 3, 3), ("twoPer", 1190, 1150, 5, 3),
    ("threePer", 790, 1100, 7, 3), ("rotate", 1000, 2300, 1, 1),
])
def test_independent_stock_baselines(kind, width, height, count, known):
    p = project(f"SYN-{kind}")
    for i in range(count):
        add(p, f"p{i}", definition("panel", width, height, 18))
    c = compile_project(p)
    layout = plan(c)
    report = verify(c, layout)
    assert report["unplaced"] == 0
    assert report["sheets"] <= known


def test_batch_and_independent_nesting_rejection():
    c = compile_project(batch())
    layout = plan(c)
    assert verify(c, layout)["parts"] == 216
    bad = deepcopy(layout)
    bad["sheets"][0]["tree"]["children"][0]["rect"][0] += 1
    with pytest.raises(ValueError, match="outside"):
        verify(c, bad)


def test_quotes_independent_cases():
    box = compile_project(syn_box())
    q = estimate(box, {"material": {"REF_WHITE_18": "1000"}, "service": {"labor": "100", "installation": "200"}})
    # 2*0.720*0.560 + 2*0.564*0.560 + 0.560*0.520 = 1.72928 m2.
    assert q["currency"] == "PHP" and q["priced_subtotal_php"] == "2029.28" and q["unpriced_count"] == 2
    edge = estimate(compile_project(syn_edge()), {
        "material": {"REF_WHITE_18": "500"}, "edging": {"REF_EDGE_1": "12", "REF_EDGE_2": "18"}})
    # 0.806*0.503*500 + 0.8*12 + 0.8*18 = 226.709 PHP.
    assert edge["priced_subtotal_php"] == "226.71"
    p = one("wall", 600, 380, 800, doors=2)
    before = estimate(compile_project(p), {"material": {"REF_WHITE_18": "450"}})
    p["definitions"]["m"]["width"] = 700000
    after = estimate(compile_project(p), {"material": {"REF_WHITE_18": "450"}})
    assert after["revision"] != before["revision"]
    # Width delta affects two 380 mm boards and two door leaves totalling 796 mm tall.
    assert Decimal(after["priced_subtotal_php"]) - Decimal(before["priced_subtotal_php"]) == Decimal("70.02")
    assert any(r["sku"] == "UNCONFIRMED_hinges" and r["amount_php"] is None for r in after["lines"])


@pytest.mark.parametrize("value", [True, "NaN", "Infinity", "0.0001", "abc"])
def test_reject_invalid_length(value):
    with pytest.raises(DesignError):
        um(value)


def test_inch_centimetre_precision():
    assert um(24, "in") == 609600
    assert um(10, "cm") == 100000


def test_purchased_glass_excluded_and_proposed_sku_price():
    p = one("wardrobe", 600, 520, 800, doors=2, glass=True,
            hardware_models={"hinges": {"sku": "REF_HINGE_SAMPLE", "source": "REF_TEST_ONLY"}})
    c = compile_project(p)
    glass = [r for r in c["parts"] if r["material"] == "REF_GLASS_6"]
    assert len(glass) == 2 and all(r["classification"] == "purchased" for r in glass)
    layout = plan(c)
    assert verify(c, layout)["parts"] == len(c["parts"]) - 2
    quote = estimate(c, {"purchase": {"REF_HINGE_SAMPLE": "50"}, "service": {"labor": "100"}, "markup_percent": "5"})
    assert quote["priced_subtotal_php"] == "315.00"
    assert not c["production_eligible"]
