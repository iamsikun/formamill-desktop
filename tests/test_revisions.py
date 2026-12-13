from copy import deepcopy

import pytest

from formamill.domain import compile_project
from formamill.fixtures import syn_box
from formamill.review import DEPENDENCIES, binding


@pytest.mark.parametrize("change", ("width", "sku", "scope", "operation", "appearance", "language"))
def test_versioned_output_and_manufacturing_dependency(change):
    p = syn_box()
    baseline = compile_project(p)
    versions = {k: "REF1" for k in DEPENDENCIES}
    evidence = binding(p, versions)
    edited = deepcopy(p)
    d = edited["definitions"]["box"]
    if change == "width":
        d["width"] = 700000
    elif change == "sku":
        d["material"] = "REF_BLUE_18"
    elif change == "scope":
        edited["manufacturing_scope"] = []
    elif change == "operation":
        d["operations"]["top"] = [{"type": "blind_hole", "face": "front", "at": [20000, 40000],
                                   "size": [5000], "depth": 5000, "source": "REF_OP"}]
    elif change == "appearance":
        edited["visual_materials"] = {"REF_WHITE_18": [0.5, 0.5, 0.7]}
    else:
        edited["language"] = "zh"
    after = compile_project(edited)
    assert after["revision"] != baseline["revision"]
    if change in {"appearance", "language"}:
        assert evidence == binding(edited, versions)
        assert baseline["manufacturing_digest"] == after["manufacturing_digest"]
    else:
        assert evidence != binding(edited, versions)
    assert compile_project(p) == baseline
