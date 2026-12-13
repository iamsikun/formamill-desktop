import pytest

from formamill.domain import compile_project
from formamill.nc_review import parse, summary
from tools.nc_coupon import EXPECTED, order, trace, verify_trace


def test_modal_lines_retain_axes_and_comments_are_inert():
    text = "G21 G90\nG0Z10\nG00X12.5Y8\nG1Z-5F400\nX11 (Y34)\n Y4 ;X77\nM30"
    moves = parse(text)
    assert moves[0].xyz == (None, None, 10000)
    assert moves[-1].xyz == (11000, 4000, -5000)
    assert summary(moves)["inherited_motion"] == 2
    assert summary(moves)["xyz_bounds_mm"] == [[11,12.5],[4,8],[-5,10]]
    assert not summary(moves)["machine_ready"]


@pytest.mark.parametrize("line", ["G20","G91","G02X1I5","G00X2X4","G01X0.0001","G53G0Z0",
                                  "G0G1X0","G81Z1","X#1","G1X1(", "M30\nG0 X1","M98P1"])
def test_outside_linear_subset_stops(line):
    with pytest.raises(ValueError):
        parse("G21 G90\nG0X0Y0Z0\n" + line)


def test_public_assumption_is_explicit():
    with pytest.raises(ValueError):
        parse("G21\nG0 X1")
    assert parse("G21\nG0 X1", assume_absolute=True)[0].xyz == (1000,None,None)


@pytest.mark.parametrize("key", EXPECTED)
def test_face_and_mirror(key):
    bom = compile_project(order())
    part, = [p for p in bom["parts"] if key.startswith(p["module_id"])]
    text = trace(bom, part, key.split("-")[1])
    assert verify_trace(key,text)["moves"] == 7
    for change in (text.replace("G01", "G00", 1), text.replace("M30","M3\nM30"),
                   text.replace("Z10.000","Z9.000",1),text.replace("G21","G20")):
        with pytest.raises(ValueError):
            verify_trace(key, change)
    with pytest.raises(ValueError):
        verify_trace(key.replace("left","right") if "left" in key else key.replace("right","left"),text)


def test_back_flip_is_checked_separately_from_mirroring():
    bom=compile_project(order())
    text=trace(bom,bom["parts"][0],"back")
    with pytest.raises(ValueError, match="mismatch"):
        verify_trace("left-back",text.replace("X188.000","X52.000"))
    with pytest.raises(ValueError, match="mismatch"):
        verify_trace("left-back",text.replace("Z-6.000","Z-6.100"))
