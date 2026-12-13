"""Independent synthetic fixtures for single-panel DXF exchange and job readback."""
from pathlib import Path
from zipfile import ZipFile

import ezdxf
import pytest

from formamill import geometry
from formamill.domain import DesignError, compile_project
from formamill.dxf_import import panel_project
from formamill.job import build
from formamill.storage import load, save
from tools.verify_job import compare_geometry, read_dxf


def drawing(tmp_path, *, units=4, depth=0, inner=None):
    doc = ezdxf.new("R2010", units=units)
    space = doc.modelspace()
    space.add_lwpolyline([(-10, 5), (190, 5), (190, 205), (-10, 205)], close=True,
                         dxfattribs={"thickness": depth})
    if inner is not None:
        space.add_circle((40, 65), 10, dxfattribs={"thickness": inner})
    source = tmp_path / "柜 门.dxf"
    doc.saveas(source)
    return source


@pytest.mark.parametrize("units,side", [(1, 5080000), (4, 200000), (5, 2000000)])
def test_units_and_origin(tmp_path, units, side):
    p = panel_project(drawing(tmp_path, units=units), 20)
    c = compile_project(p)
    assert c["parts"][0]["finished"] == [side, side, 20000]
    assert not c["parts"][0]["in_draft_scope"]
    assert p["source_refs"][0]["origin_um"] == [-side//20, side//40]
    file = tmp_path / "板.fmill"
    save(file, p, expected_revision=None)
    assert load(file)[0] == p


def test_units_and_cutouts_require_confirmation(tmp_path):
    source = drawing(tmp_path, units=0, inner=0)
    with pytest.raises(DesignError, match="units"):
        panel_project(source, 18)
    with pytest.raises(DesignError, match="through"):
        panel_project(source, 18, unitless_mm=True)
    p = panel_project(source, 18, unitless_mm=True, through=True)
    hole, = compile_project(p)["parts"][0]["outline"]["cutouts"]
    assert geometry.bbox(hole, True) == [40000, 50000, 60000, 70000]


@pytest.mark.parametrize("depth,face", [(-5, "front"), (8, "back")])
def test_signed_pocket_and_readback(tmp_path, depth, face):
    source = drawing(tmp_path, depth=-20, inner=depth)
    with pytest.raises(DesignError, match="signed"):
        panel_project(source, 20, through=True)
    with pytest.raises(DesignError, match="match"):
        panel_project(source, 18, signed=True)
    p = panel_project(source, 20, signed=True)
    p["manufacturing_scope"] = ["panel"]
    c = compile_project(p)
    op, = c["operations"]
    assert (op["type"], op["face"], op["depth"]) == ("pocket", face, abs(depth)*1000)
    out = tmp_path / "review.zip"
    m = build(p, out)
    assert not m["production_eligible"] and not m["machine_ready"]
    with ZipFile(out) as archive:
        entities = read_dxf(archive.read("reference-dxf/part-0001.dxf"))
    compare_geometry(entities, c["parts"][0], [op])
    entities[-1][1]["bulges"][0] = 0
    with pytest.raises(AssertionError):
        compare_geometry(entities, c["parts"][0], [op])


def test_mixed_depth_open_branch_or_text_fails(tmp_path):
    for mode in ("open", "branch", "annotation", "mixed"):
        doc = ezdxf.new("R2010", units=4)
        m = doc.modelspace()
        pts = [(100,0), (100,100), (0,100), (0,0)]
        for i, point in enumerate(pts):
            if mode != "open" or i:
                m.add_line(pts[i-1], point, dxfattribs={"thickness": 5 if mode == "mixed" and i else 0})
        if mode == "branch":
            m.add_line((0,0), (100,100))
        if mode == "annotation":
            m.add_text("Do not cut")
        file = tmp_path / "invalid.dxf"
        doc.saveas(file)
        with pytest.raises(DesignError):
            panel_project(file, 18)


def test_crossings_and_touching_are_not_contained():
    a = geometry.rect_path(0, 40, 100, 60)
    b = geometry.rect_path(40, 0, 60, 100)
    assert geometry.overlap(a, b)
    assert not geometry.strictly_inside(geometry.rect_path(0, 41, 10, 50), a)
    concave = [[0,0], [100,0], [100,100], [60,100], [60,30], [40,30], [40,100], [0,100]]
    assert not geometry.strictly_inside(geometry.rect_path(20,40,80,60), concave)

def test_factory_readback_requires_every_vertex(tmp_path):
    from tools.factory_reconcile import reconcile

    p = panel_project(drawing(tmp_path, depth=-20, inner=-5), 20, signed=True)
    p["manufacturing_scope"] = ["panel"]
    out = tmp_path / "shape.zip"
    build(p, out)
    parts = [{"part_id": "panel/board", "finished_x_mm": "200", "finished_y_mm": "200",
              "thickness_mm": "20", "material": "DXF_UNCONFIRMED"}]
    ops = [{"part_id": "panel/board", "operation_id": "panel/board/p1", "type": "pocket",
            "face": "front", "depth_mm": "5"}]
    missing = reconcile(out, parts, ops)
    assert not missing["numerical_reconciliation_pass"] and missing["expected_vertices"] == 8
    actual = []
    for path, points in [
        ("outline", [(0,0), (200,0), (200,200), (0,200)]),
        ("p1/path", [(60,60,57.071,67.071), (50,70,42.929,67.071),
                     (40,60,42.929,52.929), (50,50,57.071,52.929)]),
    ]:
        for i, point in enumerate(points, 1):
            actual.append({"vertex_id": f"panel/board/{path}/{i}",
                           **dict(zip(("x_mm","y_mm","arc_x_mm","arc_y_mm"), map(str,point)))})
    result = reconcile(out, parts, ops, actual)
    assert result["numerical_reconciliation_pass"], result["differences"]
    assert not result["factory_approval"]
    actual[-1]["arc_x_mm"] = "57.3"
    assert not reconcile(out, parts, ops, actual)["numerical_reconciliation_pass"]

def test_signed_review_export_round_trip_and_no_overwrite_on_failure(tmp_path):
    from formamill.dxf_exchange import export
    from formamill.fixtures import syn_ops

    p = panel_project(drawing(tmp_path, depth=-20, inner=8), 20, signed=True)
    out = tmp_path / "复核.zip"
    with pytest.raises(DesignError, match="scope"):
        export(p, out)
    p["manufacturing_scope"] = ["panel"]
    index = export(p, out)
    assert not index["machine_ready"] and not index["production_eligible"]
    with ZipFile(out) as z:
        assert set(z.namelist()) == {"review-0001.dxf", "review-index.json"}
        path = Path(z.extract("review-0001.dxf", tmp_path))
    d = ezdxf.readfile(path)
    outer, inner = list(d.modelspace())
    assert outer.dxf.color == 1 and outer.dxf.thickness == -20
    assert inner.dxf.thickness == 8
    q = panel_project(path, 20, signed=True)
    for key in ("board_outlines", "operations"):
        assert p["definitions"]["panel"][key] == q["definitions"]["panel"][key]
    before = out.read_bytes()
    with pytest.raises(DesignError):
        export(syn_ops(), out)
    assert out.read_bytes() == before
    assert not list(tmp_path.glob("fm-exchange-*"))
