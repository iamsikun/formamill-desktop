"""UI4: every proposal state of section 5, each with its own actions, and consequences never guessed."""
import pytest

from formamill.agent_commands import build_candidate
from formamill.fixtures import syn_box
from formamill.ui import proposals as pr

PROPOSAL = {"proposal": "p1", "binding": {"revision": "abcdef123"}, "high_risk": [],
            "change": {"fields": [{"field": ["definitions", "box", "width"], "before": 600000, "after": 700000}]}}
EFFECT = {"boards": {"added": 0, "removed": 0, "changed": 3}, "sheets": {"before": 1, "after": 1},
          "quote": {"currency": "PHP", "before": "0.00", "after": "0.00"}, "issues": {"added": 0, "resolved": 0}}


def rec(**kw):
    return pr.Record(source="assistant", pinned_revision="abcdef123", pinned_selection=("box",), **kw)


CASES = [
    ("working", rec(phase="Reading 1 cabinet"), None, ["cancel"]),
    ("needs_detail", rec(question="Which unit is 0.6?", choices=("600 mm", "6 mm")), None,
     ["choose", "choose", "edit_request"]),
    ("ready", rec(proposal=PROPOSAL), {"state": "ready"}, ["apply", "edit_values", "discard"]),
    ("cant_apply", rec(proposal=PROPOSAL), {"state": "cant_apply", "blockers": [{"code": "DRAFT_INTERFERENCE", "subject": "box"}]},
     ["show_it", "edit_values", "discard"]),
    ("out_of_date", rec(proposal=PROPOSAL), {"state": "out_of_date", "current_revision": "999999aaa"}, ["reevaluate", "discard"]),
    ("approved_waiting", pr.Record(source="client", client="Claude Desktop", proposal=PROPOSAL),
     {"state": "approved_waiting"}, ["withdraw"]),
    ("applied", rec(proposal=PROPOSAL, receipt={"application": "applied", "after_revision": "123456x", "autosave": "saved"}),
     None, ["undo"]),
    ("applied_not_saved", rec(proposal=PROPOSAL, receipt={"application": "applied", "autosave": "failed"},
                              save_failure=("Kitchen.fmill", "read-only folder")), None, ["save_again", "save_as", "undo"]),
    ("unknown", rec(proposal=PROPOSAL, receipt={"application": "unknown"}), None, ["history"]),
]


@pytest.mark.parametrize("expected,record,status,actions", CASES, ids=[c[0] for c in CASES])
def test_each_state(expected, record, status, actions):
    assert pr.state(record, status) == expected
    view = pr.card(record, status, EFFECT if expected == "ready" else None, "en")
    assert view["state"] == expected
    assert [key for key, _ in view["actions"]] == actions
    assert view["tag"] and view["body"] is not None
    for lang in ("zh-Hans", "zh-Hant"):
        assert pr.card(record, status, None, lang)["tag"] != view["tag"]


def test_states_cover_section_five():
    assert {c[0] for c in CASES} == set(pr.STATES)


def test_out_of_date_names_both_revisions():
    view = pr.card(rec(proposal=PROPOSAL), {"state": "out_of_date", "current_revision": "999999aaa"})
    assert "999999" in view["body"] and "abcdef" in view["body"]
    assert view["actions"][0] == ("reevaluate", "Re-evaluate on rev 999999")


def test_external_client_is_approved_not_applied():
    view = pr.card(pr.Record(source="client", client="Claude Desktop", proposal=PROPOSAL), {"state": "ready"})
    assert view["tag"] == "Waiting for you"
    assert view["actions"][0] == ("approve", "Approve for Claude Desktop")
    assert ("decline", "Decline") in view["actions"]


def test_consequences_are_never_guessed():
    lines = pr.effect_lines(None)
    assert lines == ["Sheets: not calculated for this preview", "Quote: not calculated for this preview"]
    lines = pr.effect_lines({**EFFECT, "sheets": None})
    assert "Sheets: not calculated for this preview" in lines and lines[0] == "Envelope preview"


def test_summary_from_field_diff():
    p = syn_box()
    _, _, change = build_candidate(p, [{"action": "SetDimension", "target": "box", "field": "width", "value": 700, "unit": "mm"}])
    assert pr.summarize({"change": change}) == "box width 600 → 700"


def test_clarifications_become_choices():
    from formamill.agent_commands import SCOPE_INTENT
    from formamill.design_agent import SCOPE_LINKED, SCOPE_LOCAL
    import re
    linked = pr.clarify_choices("Change this cabinet only, or all linked cabinets?", ["make it 5 cm wider"])
    assert [c[0] for c in linked] == ["Only this one", "All linked cabinets"]
    assert re.search(SCOPE_LOCAL, linked[0][1]) and re.search(SCOPE_LINKED, linked[1][1])
    from formamill.agent_commands import read_only_request
    assert not any(read_only_request(c[1]) for c in linked)       # each answer reads as an edit request
    zh = pr.clarify_choices("只改这一个柜体，还是修改所有联动柜体？", ["加宽5厘米"], "zh-Hans")
    assert re.search(SCOPE_LOCAL, zh[0][1]) and re.search(SCOPE_LINKED, zh[1][1])
    units = pr.clarify_choices("State a unit (mm, cm or in) for every length.", ["make B-02 taller by 0.6"])
    assert [c[1] for c in units] == ["0.6 mm", "0.6 cm", "0.6 in"]
    assert pr.clarify_choices("Which unit?", ["make it 60 cm"]) == []
    assert pr.clarify_choices("请提供单位", ["加高 0.6"], "zh-Hans")[0][0] == "0.6 毫米"
    assert pr.clarify_choices("Select one cabinet in the model.", ["x"]) == []
