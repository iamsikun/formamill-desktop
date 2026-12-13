"""M4: router nesting with MaxRects, catalogue sheet sizes, remnants first and an independent verifier."""
from copy import deepcopy
import random
import time

import pytest

from formamill import catalog
from formamill.domain import compile_project
from formamill.fixtures import batch
from formamill.router_nesting import plan_router, verify_router


def fake(parts, material="SYN_WHITE_18", thickness=18000):
    rows = [{"part_id": pid, "blank": [w, h, thickness], "material": material, "stock_batch": "B", "grain": grain,
             "in_draft_scope": True, "classification": "make"} for pid, w, h, grain in parts]
    return {"project_id": "SYN_ROUTER", "revision": "r1", "parts": rows}


def cat(*sheets, grain="none"):
    c = catalog.empty("SYN_CAT")
    c["materials"] = [{"id": "SYN_WHITE_18", "name": "white", "thickness": 18000, "grain_axis": grain,
                       "sheets": [{"width": w, "height": h} for w, h in sheets], "status": "reference"}]
    return catalog.load(c)


def test_spacing_is_what_decides_four_or_two_per_sheet():
    parts = [(f"p{i}", 1_200_000, 600_000, "none") for i in range(4)]
    tight = plan_router(fake(parts), {"spacing": 0})
    assert len(tight["sheets"]) == 1 and not tight["unplaced"]
    spaced = plan_router(fake(parts), {"spacing": 12_000})   # 600 + 12 + 600 > 1210 usable
    assert len(spaced["sheets"]) == 2
    for layout in (tight, spaced):
        verify_router(fake(parts), layout)


def test_grain_parts_follow_the_sheet_grain():
    # Sheet grain runs along x. A part whose grain is local y must turn 90 degrees; 2000 mm cannot stand in the
    # 1210 mm usable height, so it stays unplaced rather than being laid against the grain.
    parts = [("against", 2_000_000, 300_000, "y"), ("along", 2_000_000, 300_000, "x"), ("free", 500_000, 400_000, "none")]
    layout = plan_router(fake(parts), {"spacing": 10_000})
    placed = {q["part_id"]: q for s in layout["sheets"] for q in s["placements"]}
    assert [u["part_id"] for u in layout["unplaced"]] == ["against"]
    assert (placed["along"]["rotated_90"], placed["along"]["w"], placed["along"]["h"]) == (False, 2_000_000, 300_000)
    verify_router(fake(parts), layout)


def test_catalogue_sizes_open_the_smallest_sheet_that_fits():
    c = cat((2_440_000, 1_220_000), (2_745_000, 1_220_000))
    parts = [("tall", 2_600_000, 500_000, "none"), ("a", 800_000, 500_000, "none"), ("b", 800_000, 500_000, "none")]
    layout = plan_router(fake(parts), {"spacing": 12_000}, c)
    sizes = sorted((s["width"], s["height"]) for s in layout["sheets"])
    assert (2_745_000, 1_220_000) in sizes and not layout["unplaced"]
    assert layout["catalog_digest"] == c["digest"] and layout["assumptions"] == []
    verify_router(fake(parts), layout, c)
    uncatalogued = plan_router(fake(parts, material="OTHER"), {"spacing": 12_000}, c)
    assert uncatalogued["assumptions"][0]["assumption"] == "SHEET_SIZE_FROM_PROFILE_DEFAULT"


def test_remnants_are_used_before_new_sheets_and_offcuts_are_proposed():
    remnant = {"remnant_id": "R1", "material": "SYN_WHITE_18", "thickness": 18000, "width": 1_200_000,
               "height": 600_000, "grain_axis": "none"}
    parts = [("p", 1_000_000, 500_000, "none")]
    layout = plan_router(fake(parts), {"spacing": 12_000}, remnants=[remnant])
    assert [(s["source"], s.get("remnant_id")) for s in layout["sheets"]] == [("remnant", "R1")]
    assert layout["remnants_used"] == ["R1"]
    verify_router(fake(parts), layout, remnants=[remnant])
    with pytest.raises(ValueError, match="remnant store"):
        verify_router(fake(parts), layout, remnants=[{**remnant, "width": 1_100_000}])
    full = plan_router(fake(parts), {"spacing": 12_000})
    offcuts = full["sheets"][0]["offcuts"]
    assert offcuts and max(o["w"] * o["h"] for o in offcuts) >= 1_400_000 * 1_190_000
    verify_router(fake(parts), full)


@pytest.mark.parametrize("seed", range(120))
def test_random_layouts_pass_the_independent_verifier(seed):
    rng = random.Random(seed)
    parts = [(f"p{i:03}", rng.randrange(50_000, 2_300_000), rng.randrange(50_000, 1_150_000),
              rng.choice(["none", "none", "x", "y"])) for i in range(rng.randrange(1, 40))]
    profile = {"spacing": rng.choice([0, 6_000, 12_000]), "trim": rng.choice([0, 5_000, 10_000])}
    layout = plan_router(fake(parts), profile)
    report = verify_router(fake(parts), layout)
    assert report["parts"] == len(parts)
    # Anything that could fit alone on a sheet in an allowed orientation must be placed.
    usable = (2_440_000 - 2 * profile["trim"], 1_220_000 - 2 * profile["trim"])
    for row in layout["unplaced"]:
        w, h = row["blank"][:2]
        grain = next(g for pid, *_, g in parts if pid == row["part_id"])
        options = [(w, h)] if grain == "x" else [(h, w)] if grain == "y" else [(w, h), (h, w)]
        assert not any(a <= usable[0] and b <= usable[1] for a, b in options)


def _tamper(layout, fn):
    bad = deepcopy(layout)
    fn(bad)
    return bad


def test_verifier_catches_tampering():
    parts = [(f"p{i}", 500_000, 400_000, "x") for i in range(6)]
    c = fake(parts)
    layout = plan_router(c, {"spacing": 12_000})
    verify_router(c, layout)
    cases = {
        "closer than": lambda l: l["sheets"][0]["placements"][1].update(x=l["sheets"][0]["placements"][0]["x"] + 505_000),
        "Grain": lambda l: l["sheets"][0]["placements"][0].update(rotated_90=True, w=400_000, h=500_000),
        "leaves": lambda l: l["sheets"][0]["placements"][0].update(x=0),
        "lost or duplicated": lambda l: l["sheets"][0]["placements"].pop(),
        "stock size": lambda l: l["sheets"][0].update(width=3_000_000),
        "revision": lambda l: l.update(revision="other"),
    }
    for message, fn in cases.items():
        with pytest.raises(ValueError, match=message):
            verify_router(c, _tamper(layout, fn))


def test_real_compiled_batch_and_determinism():
    compiled = compile_project(batch())
    a = plan_router(compiled, {"spacing": 12_000})
    b = plan_router(compiled, {"spacing": 12_000})
    assert a == b and a["machine_ready"] is False
    report = verify_router(compiled, a)
    assert report["parts"] > 0 and report["unplaced"] == len(a["unplaced"])


def test_five_hundred_parts_plan_in_under_ten_seconds():
    rng = random.Random(7)
    parts = [(f"p{i:03}", rng.randrange(100_000, 900_000), rng.randrange(60_000, 600_000), rng.choice(["none", "x"]))
             for i in range(500)]
    start = time.perf_counter()
    layout = plan_router(fake(parts), {"spacing": 12_000})
    elapsed = time.perf_counter() - start
    verify_router(fake(parts), layout)
    assert not layout["unplaced"] and elapsed < 10, elapsed
    assert layout["utilization"] > 0.75


@pytest.mark.parametrize("bad, message", [({"spacing": -1}, "non-negative"), ({"classification": "approved"}, "reference"),
                                          ({"trim": 700_000}, "trim"), ({"grain_axis": "z"}, "grain"),
                                          ({"kerf": 3_200}, "Unknown")])
def test_profile_validation(bad, message):
    with pytest.raises(ValueError, match=message):
        plan_router(fake([("p", 100_000, 100_000, "none")]), bad)


def test_job_package_carries_verified_router_layout_and_diagrams(tmp_path):
    from zipfile import ZipFile
    import json as _json
    from formamill.job import build
    p = batch()
    p["router_profile"] = {"spacing": 12_000}
    build(p, tmp_path / "job.zip")
    with ZipFile(tmp_path / "job.zip") as zf:
        names = set(zf.namelist())
        router = _json.loads(zf.read("router-nesting.json"))
        manifest = _json.loads(zf.read("manifest.json"))
        assert zf.read("cutting-diagrams.pdf").startswith(b"%PDF")
    assert router["independent_verification"]["parts"] > 0 and router["machine_ready"] is False
    assert {"router-nesting.json", "cutting-diagrams.pdf"} <= names and manifest["machine_ready"] is False
    build(p, tmp_path / "again.zip")
    assert (tmp_path / "job.zip").read_bytes() == (tmp_path / "again.zip").read_bytes()
    del p["router_profile"]
    build(p, tmp_path / "plain.zip")
    with ZipFile(tmp_path / "plain.zip") as zf:
        assert "router-nesting.json" not in zf.namelist()
