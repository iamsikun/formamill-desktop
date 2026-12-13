from copy import deepcopy

import pytest

from formamill.brief import FIELDS, validate
from formamill.domain import DesignError, compile_project
from formamill.fixtures import syn_box


def test_customer_brief_is_draft_and_does_not_change_manufacturing():
    inputs = dict.fromkeys(FIELDS, "")
    inputs.update(space="Kitchen", modules="Base cabinets", measurements="3000 mm", budget_php="30000",
                  site_measurements="Measure plumbing clearances")
    p = syn_box()
    before = compile_project(p)
    changed = deepcopy(p)
    changed["requirements"] = {"status": "draft", "fields": validate(inputs)}
    after = compile_project(changed)
    assert before["manufacturing_digest"] == after["manufacturing_digest"]
    assert before["revision"] != after["revision"]
    with pytest.raises(DesignError):
        validate({**inputs, "budget_php": "NaN"})
