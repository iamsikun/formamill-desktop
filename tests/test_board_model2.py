"""M1 board model: edge-face holes, shaped outlines, pockets, milled paths and bending kerfs.

Every oracle here is computed by hand or by an independent world-space reflection, never by the code under test."""
import json

import ezdxf
import pytest

from formamill import geometry
from formamill.domain import DesignError, add, compile_project, definition, encode, project
from formamill.job import build

SRC = "M1 synthetic test"


def panel(w=600, d=400, t=18, **kw):
    p = project("SYN_M1")
    add(p, "m", definition("panel", w, d, t, **kw))
    p["manufacturing_scope"] = ["m"]
    return p


def ops_of(c, part_id=None):
    return [op for op in c["operations"] if part_id is None or op["part_id"] == part_id]


def board_ops(p, ops, role="board"):
    p["definitions"]["m"]["operations"][role] = ops
    return compile_project(p)


# ---------- edge holes -------------------------------------------------------------------------------------------

def test_edge_hole_valid_and_bounds():
    hole = {"id": "dw", "face": "y_min", "type": "blind_hole", "at": [32000, 9000], "size": [8000],
            "depth": 30000, "source": SRC}
    c = board_ops(panel(), [hole])
    assert ops_of(c)[0]["validation_errors"] == []
    cases = [
        ({"at": [3000, 9000]}, "OPERATION_OUT_OF_BOUNDS"),        # too close to the end of the edge
        ({"at": [32000, 3000]}, "OPERATION_OUT_OF_BOUNDS"),       # breaks out of the back face
        ({"depth": 400000}, "BLIND_DEPTH_REACHES_OTHER_FACE"),    # bores through the 400 mm width
        ({"type": "through_hole"}, "UNSUPPORTED_OPERATION"),
        ({"size": [8000, 8000]}, "INVALID_OPERATION_NUMBERS"),
        ({"face": "side"}, "UNKNOWN_OR_UNSUPPORTED_FACE"),
    ]
    for change, code in cases:
        c = board_ops(panel(), [{**hole, **change}])
        assert code in ops_of(c)[0]["validation_errors"], (change, code)


def test_edge_hole_on_x_edge_uses_y_as_length():
    hole = {"id": "a", "face": "x_max", "type": "blind_hole", "at": [395000, 9000], "size": [8000],
            "depth": 30000, "source": SRC}
    assert ops_of(board_ops(panel(), [hole]))[0]["validation_errors"] == []
    assert "OPERATION_OUT_OF_BOUNDS" in ops_of(board_ops(panel(), [{**hole, "at": [398000, 9000]}]))[0]["validation_errors"]


def test_edge_hole_conflicts_with_face_hole_in_same_volume():
    edge = {"id": "e", "face": "x_min", "type": "blind_hole", "at": [100000, 9000], "size": [8000],
            "depth": 30000, "source": SRC}
    face = {"id": "f", "face": "front", "type": "blind_hole", "at": [20000, 100000], "size": [15000],
            "depth": 12000, "source": SRC}
    c = board_ops(panel(), [edge, face])
    assert all("OPERATION_CONFLICT" in op["validation_errors"] for op in ops_of(c))
    far = {**face, "at": [200000, 100000]}
    assert all(not op["validation_errors"] for op in ops_of(board_ops(panel(), [edge, far])))


def _world(row, local):
    return tuple(o + sum(c * a[i] for c, a in zip(local, row["axes"])) for i, o in enumerate(row["origin"]))


def _bore(row, op):
    x, y, _ = row["finished"]
    (u, v), d = op["at"], op["depth"]
    entry, tip = {"x_min": ((0, u, v), (d, u, v)), "x_max": ((x, u, v), (x - d, u, v)),
                  "y_min": ((u, 0, v), (u, d, v)), "y_max": ((u, y, v), (u, y - d, v))}[op["face"]]
    return _world(row, entry), _world(row, tip)


@pytest.mark.parametrize("turn", [0, 1, 2, 3])
def test_mirrored_edge_holes_land_at_world_reflection(turn):
    """D01b-style oracle: a mirrored cabinet's edge bores are the world reflection of the unmirrored ones."""
    def build_project(mirror):
        p = project("SYN_M1")
        d = definition("base", 600, 560, 720)
        d["operations"] = {
            "side-L": [{"id": "e1", "face": "y_min", "type": "blind_hole", "at": [100000, 9000], "size": [8000],
                        "depth": 30000, "source": SRC}],
            "bottom": [{"id": "e2", "face": "x_min", "type": "blind_hole", "at": [37000, 9000], "size": [8000],
                        "depth": 30000, "source": SRC},
                       {"id": "e3", "face": "y_max", "type": "blind_hole", "at": [64000, 9000], "size": [5000],
                        "depth": 12000, "source": SRC}],
        }
        add(p, "m", d, (1000, 2000, 0), turn=turn, mirror=mirror)
        p["manufacturing_scope"] = ["m"]
        return compile_project(p)

    plain, mirrored = build_project(False), build_project(True)
    rows = {r["part_id"]: r for r in plain["parts"]}
    mrows = {r["part_id"]: r for r in mirrored["parts"]}
    # The instance mirror reflects module x; under quarter turn q that is world x (q even) or world y (q odd).
    axis = 0 if turn % 2 == 0 else 1
    planes = set()
    for op in ops_of(plain):
        mop = next(o for o in ops_of(mirrored) if o["operation_id"] == op["operation_id"])
        assert not op["validation_errors"] and not mop["validation_errors"]
        assert all(abs(n) in (0, 1) for axis in mrows[mop["part_id"]]["axes"] for n in axis)
        a = _bore(rows[op["part_id"]], op)
        b = _bore(mrows[mop["part_id"]], mop)
        others = [i for i in range(3) if i != axis]
        for p_plain, p_mirror in zip(a, b):            # entry point and tip
            assert [p_plain[i] for i in others] == [p_mirror[i] for i in others]
            planes.add(p_plain[axis] + p_mirror[axis])  # twice the reflection plane coordinate
    assert len(planes) == 1                              # one common plane for every bore of every board


def test_mirror_swaps_x_edges_and_keeps_definition_face():
    p = panel()
    p["instances"]["m"]["mirror"] = True
    c = board_ops(p, [{"id": "e", "face": "x_min", "type": "blind_hole", "at": [50000, 9000], "size": [8000],
                       "depth": 30000, "source": SRC},
                      {"id": "f", "face": "y_max", "type": "blind_hole", "at": [50000, 9000], "size": [8000],
                       "depth": 30000, "source": SRC}])
    e, f = ops_of(c)
    assert (e["face"], e["at"], e["definition_face"]) == ("x_max", [50000, 9000], "x_min")
    assert (f["face"], f["at"], f["definition_at"]) == ("y_max", [550000, 9000], [50000, 9000])


# ---------- shaped outlines --------------------------------------------------------------------------------------

ROUNDED = [[0, 0], [600000, 0], [600000, 300000, 570711, 370711], [500000, 400000], [0, 400000]]
# Arc from (600000, 300000) through (570711, 370711) to (500000, 400000): radius 100 mm about (500000, 300000).


def test_rounded_corner_outline_compiles_and_is_carried_on_the_part():
    p = panel(board_outlines={"board": {"path": ROUNDED}})
    row = compile_project(p)["parts"][0]
    assert row["outline"] == {"path": ROUNDED}
    assert geometry.bbox(ROUNDED, True) == [0, 0, 600000, 400000]
    assert encode(compile_project(p)) == encode(compile_project(json.loads(encode(p))))


@pytest.mark.parametrize("path, message", [
    ([[0, 0], [500000, 0], [500000, 400000], [0, 400000]], "fill its finished"),
    ([[0, 0], [600000, 400000], [600000, 0], [0, 400000]], "crosses itself"),
    ([[0, 0], [600000, 0]], "at least"),
    ([[0, 0], [600000, 0], [600000, 400000], [0, 400000.5]], "integer"),
    ([[0, 0], [300000, 0, 400000, 0], [600000, 0], [600000, 400000], [0, 400000]], "collinear"),
])
def test_bad_outlines_are_refused(path, message):
    with pytest.raises(DesignError, match=message):
        compile_project(panel(board_outlines={"board": {"path": path}}))


def test_cutouts_validate_and_operations_respect_them():
    sink = geometry.rect_path(200000, 100000, 400000, 300000)
    p = panel(board_outlines={"board": {"path": ROUNDED, "cutouts": [sink]}})
    inside_cut = {"id": "a", "face": "front", "type": "blind_hole", "at": [300000, 200000], "size": [8000],
                  "depth": 10000, "source": SRC}
    on_corner_air = {**inside_cut, "id": "b", "at": [590000, 390000]}  # inside the rectangle, outside the arc
    on_material = {**inside_cut, "id": "c", "at": [100000, 200000]}
    c = board_ops(p, [inside_cut, on_corner_air, on_material])
    errors = {op["operation_id"].rsplit("/", 1)[1]: op["validation_errors"] for op in ops_of(c)}
    assert errors == {"a": ["OPERATION_OUT_OF_BOUNDS"], "b": ["OPERATION_OUT_OF_BOUNDS"], "c": []}
    with pytest.raises(DesignError, match="leaves the outline"):
        compile_project(panel(board_outlines={"board": {"path": ROUNDED,
                                                        "cutouts": [geometry.rect_path(550000, 0, 650000, 50000)]}}))
    with pytest.raises(DesignError, match="overlap"):
        compile_project(panel(board_outlines={"board": {"path": ROUNDED, "cutouts": [
            sink, geometry.rect_path(300000, 200000, 350000, 350000)]}}))


def test_mirrored_outline_is_reflected_and_keeps_winding():
    p = panel(board_outlines={"board": {"path": ROUNDED}})
    p["instances"]["m"]["mirror"] = True
    outline = compile_project(p)["parts"][0]["outline"]["path"]
    assert geometry.bbox(outline, True) == [0, 0, 600000, 400000]
    reflected = {(600000 - x, y) for x, y in geometry.tessellate(ROUNDED, True, 10)}
    got = geometry.tessellate(outline, True, 10)
    assert all(min(abs(gx - rx) + abs(gy - ry) for rx, ry in reflected) < 400 for gx, gy in got)
    sign = lambda path: geometry.signed_area(geometry.tessellate(path, True)) > 0
    assert sign(outline) == sign(ROUNDED)
    # The rounded corner is now at the low-x, high-y corner.
    assert not geometry.contains(geometry.tessellate(outline, True), 10000, 390000)


def test_outline_on_missing_role_is_reported():
    c = compile_project(panel(board_outlines={"door-9": {"path": ROUNDED}}))
    assert {"code": "OUTLINE_TARGET_MISSING", "subject": "m/door-9"} in c["issues"]


# ---------- pockets, milled paths, kerfs -------------------------------------------------------------------------

def test_pocket_mill_path_and_kerf_validation():
    pocket = {"id": "p", "face": "front", "type": "pocket", "path": geometry.rect_path(50000, 50000, 150000, 90000),
              "depth": 8000, "source": SRC}
    handle = {"id": "h", "face": "front", "type": "mill_path", "closed": False, "tool_diameter": 6000, "side": "on",
              "path": [[250000, 380000], [350000, 380000]], "depth": 10000, "source": SRC}
    kerfs = {"id": "k", "face": "back", "type": "kerf_slots", "axis": "y", "start": 400000, "pitch": 10000,
             "count": 15, "width": 4000, "depth": 15000, "source": SRC}
    c = board_ops(panel(), [pocket, handle, kerfs])
    assert [op["validation_errors"] for op in ops_of(c)] == [[], [], []]
    bad = [
        ({**pocket, "depth": 18000}, "BLIND_DEPTH_REACHES_OTHER_FACE"),
        ({**pocket, "path": geometry.rect_path(550000, 50000, 650000, 90000)}, "OPERATION_OUT_OF_BOUNDS"),
        ({**handle, "path": [[250000, 398000], [350000, 398000]]}, "OPERATION_OUT_OF_BOUNDS"),  # tool leaves board
        ({**handle, "depth": 19000}, "INVALID_THROUGH_DEPTH"),
        ({**handle, "side": "middle"}, "INVALID_OPERATION_NUMBERS"),
        ({**kerfs, "count": 30}, "OPERATION_OUT_OF_BOUNDS"),
        ({**kerfs, "pitch": 4000}, "INVALID_OPERATION_NUMBERS"),
        ({**kerfs, "depth": 18000}, "BLIND_DEPTH_REACHES_OTHER_FACE"),
    ]
    for op, code in bad:
        assert code in ops_of(board_ops(panel(), [op]))[0]["validation_errors"], (op, code)
    # A through cut along a closed path (a cut-out by milling) is legal at full depth.
    ring = {**handle, "closed": True, "path": geometry.rect_path(100000, 100000, 200000, 200000), "depth": 18000}
    assert ops_of(board_ops(panel(), [ring]))[0]["validation_errors"] == []


def test_kerf_overlap_is_a_conflict_and_mirror_moves_y_kerfs():
    kerfs = {"id": "k", "face": "back", "type": "kerf_slots", "axis": "y", "start": 400000, "pitch": 10000,
             "count": 15, "width": 4000, "depth": 15000, "source": SRC}
    hole = {"id": "h", "face": "back", "type": "blind_hole", "at": [450000, 200000], "size": [8000],
            "depth": 10000, "source": SRC}
    assert all("OPERATION_CONFLICT" in op["validation_errors"] for op in ops_of(board_ops(panel(), [kerfs, hole])))
    p = panel()
    p["instances"]["m"]["mirror"] = True
    k = ops_of(board_ops(p, [kerfs]))[0]
    # Span 400..544 mm becomes 56..200 mm.
    assert (k["start"], k["definition_start"], k["validation_errors"]) == (56000, 400000, [])


def test_edge_class_is_optional_and_checked():
    rule = {"sku": "EB1", "thickness": 1000, "net_deduction": 1000}
    compile_project(panel(edge={"*": {"x_min": {**rule, "class": "thick"}}}))
    with pytest.raises(DesignError, match="thick or thin"):
        compile_project(panel(edge={"*": {"x_min": {**rule, "class": "medium"}}}))


# ---------- export ----------------------------------------------------------------------------------------------

def test_job_exports_new_geometry_to_dxf_and_pdf(tmp_path):
    from zipfile import ZipFile
    p = panel(board_outlines={"board": {"path": ROUNDED, "cutouts": [geometry.rect_path(200000, 100000, 300000, 200000)]}})
    p["definitions"]["m"]["operations"]["board"] = [
        {"id": "e", "face": "y_min", "type": "blind_hole", "at": [32000, 9000], "size": [8000], "depth": 30000,
         "source": SRC},
        {"id": "p", "face": "front", "type": "pocket", "path": geometry.rect_path(50000, 50000, 150000, 90000),
         "depth": 8000, "source": SRC},
        {"id": "k", "face": "back", "type": "kerf_slots", "axis": "x", "start": 250000, "pitch": 10000, "count": 3,
         "width": 4000, "depth": 15000, "source": SRC},
    ]
    out = tmp_path / "job.zip"
    build(p, out)
    with ZipFile(out) as zf:
        (tmp_path / "b.dxf").write_bytes(zf.read("reference-dxf/part-0001.dxf"))
        assert zf.read("drawings.pdf").startswith(b"%PDF")
    doc = ezdxf.readfile(tmp_path / "b.dxf")
    msp = doc.modelspace()
    outline = msp.query('LWPOLYLINE[layer=="FM_FINISHED_OUTLINE"]')[0]
    bulges = [v[4] for v in outline.get_points("xyseb")]
    assert sum(1 for b in bulges if abs(b) > 1e-9) == 1 and outline.closed
    assert abs(next(b for b in bulges if abs(b) > 1e-9) - 0.41421356) < 1e-4   # tan(90 deg / 4), counter-clockwise
    assert len(msp.query('LWPOLYLINE[layer=="FM_CUTOUT"]')) == 1
    line = msp.query('LINE[layer=="FM_Y_MIN_BLIND_HOLE"]')[0]
    assert (tuple(line.dxf.start)[:2], tuple(line.dxf.end)[:2]) == ((32.0, 0.0), (32.0, 30.0))
    xdata = [v for _, v in line.get_xdata("FORMAMILL")]
    assert xdata[:4] == ["m/board/e", "blind_hole", "y_min", 30.0] and xdata[4:6] == [8.0, 9.0]
    assert len(msp.query('LWPOLYLINE[layer=="FM_FRONT_POCKET"]')) == 1
    assert len(msp.query('LWPOLYLINE[layer=="FM_BACK_KERF_SLOTS"]')) == 3


def test_new_model_is_deterministic(tmp_path):
    p = panel(board_outlines={"board": {"path": ROUNDED}})
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    build(p, a)
    build(p, b)
    assert a.read_bytes() == b.read_bytes()
