"""Service capabilities the review interface needs: consequences matching a direct recompute, proposal status,
per-step and edited re-previews, and receipts for external clients (UI4)."""
from formamill.agent_commands import build_candidate
from formamill.agent_service import Journal, LOCAL, Service
from formamill.domain import compile_project
from formamill.fixtures import syn_box
from formamill.nesting import plan
from formamill.quotation import estimate
from tests.test_agent_service import Doc, Host

import pytest

WIDER = {"action": "SetDimension", "target": "box", "field": "width", "value": 700, "unit": "mm"}
TALLER = {"action": "SetDimension", "target": "box", "field": "height", "value": 800, "unit": "mm"}


@pytest.fixture
def live(tmp_path):
    doc = Doc(syn_box())
    host = Host(doc)
    service = Service(host, Journal(tmp_path / "journal.db"))
    service.grant("client-a", service.bind(doc)["document"])
    return doc, host, service


def test_consequences_match_a_direct_recompute(live):
    doc, host, service = live
    proposal = service.preview_local(service.bind(doc), [WIDER, TALLER])
    effect = service.consequences(proposal["proposal"])
    candidate = build_candidate(syn_box(), [WIDER, TALLER])[0]
    before, after = compile_project(syn_box()), compile_project(candidate)
    assert effect["sheets"] == {"before": len(plan(before)["sheets"]), "after": len(plan(after)["sheets"])}
    assert effect["quote"]["after"] == estimate(after)["priced_subtotal_php"]
    assert effect["quote"]["unpriced_after"] == estimate(after)["unpriced_count"]
    assert effect["boards"]["changed"] == len(proposal["change"]["parts"]["changed"]) > 0
    assert effect["after_revision"] == after["revision"]


def test_status_detects_out_of_date_and_cant_apply(live):
    doc, host, service = live
    proposal = service.preview_local(service.bind(doc), [WIDER])
    assert service.status(proposal["proposal"])["state"] == "ready"
    other = service.preview_local(service.bind(doc), [TALLER])
    host.apply(doc, build_candidate(doc.project, [TALLER])[0], "elsewhere")
    service.event(doc)
    status = service.status(proposal["proposal"])
    assert status["state"] == "out_of_date" and status["based_on"] == proposal["binding"]["revision"]
    assert service.status("missing")["state"] == "expired"
    clash = service.preview_local(service.bind(doc), [{"action": "Insert", "id": "clash", "family": "base", "width": 600,
                                                       "depth": 560, "height": 720, "unit": "mm", "position": [100, 0, 0]}])
    status = service.status(clash["proposal"])
    assert not clash["can_apply"] and status["state"] == "cant_apply"
    assert {row["code"] for row in status["blockers"]} >= {"DRAFT_INTERFERENCE"}


def test_repreview_subset_and_edited_values(live):
    doc, host, service = live
    plan_ = service.preview_local(service.bind(doc), [WIDER, TALLER])
    subset = service.repreview(plan_["proposal"], [WIDER])
    assert subset["commands"] == [WIDER] and plan_["proposal"] not in service.proposals
    edited = service.repreview(subset["proposal"], [{**WIDER, "value": 650}], edited=True)
    assert edited["change"]["measurements"][0]["result_um"] == 650_000
    with pytest.raises(Exception):
        service.repreview(edited["proposal"], [])


def test_model_subset_keeps_the_user_words_check(live):
    doc, host, service = live
    turns = ["Make the box 70 cm wide and 80 cm tall."]
    plan_ = service.preview_local(service.bind(doc), [{**WIDER, "value": 70, "unit": "cm"}, {**TALLER, "value": 80, "unit": "cm"}],
                                  measurements={700_000, 800_000}, turns=turns)
    subset = service.repreview(plan_["proposal"], [{**WIDER, "value": 70, "unit": "cm"}])
    assert subset["can_apply"]
    with pytest.raises(Exception):    # a value the user never stated is not accepted from the model plan
        service.repreview(subset["proposal"], [{**WIDER, "value": 75, "unit": "cm"}])


def test_external_receipt_after_approval(live):
    doc, host, service = live
    binding = service.invoke("summary", {"document": service.bind(doc)["document"]}, "client-a")["data"]
    args = {k: binding[k] for k in ("document", "project", "revision", "sequence")}
    proposal = service.invoke("preview", {**args, "commands": [WIDER]}, "client-a")["data"]
    service.approve(proposal["proposal"], expected_digest=proposal["digest"])
    assert service.status(proposal["proposal"])["state"] == "approved_waiting"
    assert service.receipt("client-a", proposal["proposal"]) is None
    receipt = service.invoke("commit", {"proposal": proposal["proposal"], "idempotency_key": "k1"}, "client-a")["data"]
    assert receipt["application"] == "applied"
    assert service.receipt("client-a", proposal["proposal"])["operation"] == "k1"
    assert service.receipt(LOCAL, proposal["proposal"]) is None


def test_withdraw_approval_before_use(live):
    doc, host, service = live
    binding = service.invoke("summary", {"document": service.bind(doc)["document"]}, "client-a")["data"]
    args = {k: binding[k] for k in ("document", "project", "revision", "sequence")}
    proposal = service.invoke("preview", {**args, "commands": [WIDER]}, "client-a")["data"]
    service.approve(proposal["proposal"], expected_digest=proposal["digest"])
    service.withdraw_approval(proposal["proposal"])
    result = service.invoke("commit", {"proposal": proposal["proposal"], "idempotency_key": "k2"}, "client-a")
    assert not result["ok"] and result["error"]["code"] == "APPROVAL_REQUIRED"
    service.authorize_action("client-a", "save", args)
    service.withdraw_approval(owner="client-a", action="save", args=args)
    assert not service.action_grants
