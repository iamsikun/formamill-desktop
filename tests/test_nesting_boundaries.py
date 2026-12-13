from copy import deepcopy

import pytest

from formamill.domain import add, compile_project, definition, project
from formamill.nesting import plan, verify


def _panel(p, pid, x, y, t=18, **kwargs):
    add(p, pid, definition("panel", x, y, t, thickness=t, **kwargs))


@pytest.mark.parametrize(("case", "sheets", "unplaced"), [
    ("empty", 0, 0), ("exact-trim", 1, 0), ("sliver", 0, 1), ("grain-rotation", 0, 1),
    ("over-length", 0, 1), ("rotate-free", 1, 0), ("material", 2, 0),
    ("thickness", 2, 0), ("batch", 2, 0), ("grain-group", 1, 0),
])
def test_independent_boundary_outcomes(case, sheets, unplaced):
    p = project("SYN_NEST")
    if case == "exact-trim":
        _panel(p, "a", 2430, 1210)
    elif case == "sliver":
        _panel(p, "a", 2429, 1210)
    elif case == "grain-rotation":
        _panel(p, "a", 1000, 2000, grain="x")
    elif case == "over-length":
        _panel(p, "a", 2700, 465)
    elif case == "rotate-free":
        _panel(p, "a", 1000, 2000)
    elif case in {"material", "thickness", "batch", "grain-group"}:
        _panel(p, "a", 600, 400)
        options = {
            "material": {"material": "REF_DARK_18"}, "thickness": {"t": 12},
            "batch": {"stock_batch": "REF_BATCH_OTHER"}, "grain-group": {"grain": "y"},
        }[case]
        _panel(p, "b", 600, 400, **options)
    c = compile_project(p)
    n = plan(c)
    r = verify(c, n)
    assert (r["sheets"], r["unplaced"]) == (sheets, unplaced)
    if r["unplaced"]:
        assert all(item["reason"] == "EXCEEDS_AVAILABLE_STOCK_OR_KERF" for item in n["unplaced"])


def test_independent_duplicate_and_missing_check():
    p = project("SYN_NEST")
    _panel(p, "a", 2400, 1100)
    c = compile_project(p)
    n = plan(c)
    wrong = deepcopy(n)
    wrong["sheets"] = []
    with pytest.raises(ValueError, match="lost"):
        verify(c, wrong)
    wrong = deepcopy(n)
    wrong["sheets"].append(deepcopy(wrong["sheets"][0]))
    with pytest.raises(ValueError, match="Duplicate stock"):
        verify(c, wrong)
