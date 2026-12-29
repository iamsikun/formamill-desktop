from copy import deepcopy
import json
from pathlib import Path

import pytest

from formamill.agent_commands import build_candidate
from formamill.agent_service import Journal, LOCAL, Service
from formamill.domain import add, compile_project, definition, placement
from formamill.fixtures import syn_box, syn_ops


class Doc:
    def __init__(self, p, name="doc"):
        self.name, self.project = name, p
        self.mark = None
        self.undo, self.redo = [], []
        self.diverged = False


class Host:
    def __init__(self, doc):
        self.open = [doc]
        self.current = doc
        self.autosave_fails = False
        self.calls = 0

    def active(self):
        return self.current

    def documents(self):
        return self.open

    def name(self, doc):
        return doc.name

    def read(self, doc):
        return deepcopy(doc.project)

    def verify(self, doc):
        if doc.diverged:
            raise ValueError("Changed native board.")
        return compile_project(doc.project)

    def marker(self, doc):
        return doc.mark

    def apply(self, doc, project, label, *, marker=None):
        doc.undo.append((doc.project, doc.mark))
        doc.redo.clear()
        doc.project, doc.mark = deepcopy(project), marker
        self.calls += 1

    def autosave(self, doc, project):
        if self.autosave_fails:
            raise OSError
        return "saved"

    def selection(self, doc):
        return {"instances": ["box"], "boards": []}

    def highlight(self, doc, ids):
        self.highlighted = ids

    def history(self, doc, name):
        src, dest = (doc.undo, doc.redo) if name == "undo" else (doc.redo, doc.undo)
        dest.append((doc.project, doc.mark))
        doc.project, doc.mark = src.pop()


@pytest.fixture
def live(tmp_path):
    doc = Doc(syn_box())
    host = Host(doc)
    service = Service(host, Journal(tmp_path / "journal.db"))
    service.grant("client-a", service.bind(doc)["document"])
    return doc, host, service


def result(response):
    assert response["ok"], response
    return response["data"]


def error(response, code):
    assert not response["ok"] and response["error"]["code"] == code, response


def adjustment(scope=None):
    return {"action": "AdjustDimension", "target": "box", "field": "width",
            "value": 5, "unit": "cm", **({"scope": scope} if scope else {})}


def preview(doc, service, who="client-a"):
    return result(service.invoke("preview", {**service.bind(doc), "commands": [adjustment()]}, who))


def test_a01_language_units_and_idempotency(live):
    doc, host, service = live
    cases = json.loads((Path(__file__).parents[1] / "fixtures/agent/acceptance.json").read_text(encoding="utf-8"))["cases"]
    case = next(case for case in cases if case["id"] == "A01")
    expected = case["expect"]
    proposal = preview(doc, service)
    assert proposal["change"]["measurements"][0]["result_um"] == expected["preview_width"]
    assert doc.project["definitions"]["box"]["width"] == expected["before_commit"]
    args = {"proposal": proposal["proposal"], "idempotency_key": "once"}
    error(service.invoke("commit", args, "client-a"), "APPROVAL_REQUIRED")
    service.approve(proposal["proposal"], expected_digest=proposal["digest"])
    receipt = result(service.invoke("commit", args, "client-a"))
    assert doc.project["definitions"]["box"]["width"] == expected["after_commit"]
    assert host.calls == expected["native_transactions"]
    result(service.invoke("undo", service.bind(doc)))
    assert doc.project["definitions"]["box"]["width"] == expected["after_undo"]
    assert result(service.invoke("commit", args, "client-a")) == receipt
    assert result(service.invoke("operation_status", {"operation": "once"}, "client-a")) == receipt
    error(service.invoke("commit", {**args, "proposal": "different"}, "client-a"), "IDEMPOTENCY_CONFLICT")
    result(service.invoke("redo", service.bind(doc)))
    assert doc.project["definitions"]["box"]["width"] == expected["after_redo"]


def test_a02_scope(live):
    doc, host, service = live
    doc.project["instances"]["copy"] = placement("box", (1000, 0, 0))
    doc.project["manufacturing_scope"].append("copy")
    with pytest.raises(ValueError, match="linked"):
        build_candidate(doc.project, [adjustment()])
    after, _, diff = build_candidate(doc.project, [adjustment("instance")])
    assert after["definitions"][after["instances"]["box"]["definition"]]["width"] == 650000
    assert after["definitions"][after["instances"]["copy"]["definition"]]["width"] == 600000
    assert diff["instances"] == ["box"]
    assert after["manufacturing_scope"] == doc.project["manufacturing_scope"]


def test_a03_neighbors_and_a04_run(live):
    doc, host, service = live
    add(doc.project, "nearest", definition("base", 700, 560, 780), (-700, 0, 0))
    add(doc.project, "farther", definition("base", 800, 560, 900), (-1500, 0, 0))
    result_data = result(service.invoke("resolve", {"document": service.bind(doc)["document"], "description": "左边"}))
    assert [c["id"] for c in result_data["candidates"]] == ["nearest"]
    assert host.highlighted == ["nearest"]
    draft, _, _ = build_candidate(doc.project, [{"action": "MatchDimension", "field": "height",
                                                 "target": "box", "reference": "nearest"}])
    assert draft["definitions"]["box"]["height"] == 780000
    updated, _, change = build_candidate(doc.project, [{"action": "ResizeRun", "targets": ["farther", "nearest", "box"],
        "locked": ["box"], "allocation": "equal", "keep_total": True}])
    assert [updated["definitions"][k]["width"] for k in ("box", "nearest", "farther")] == [600000, 750000, 750000]
    assert change["measurements"][0]["result_um"] == 2100000


def test_a05_front(live):
    doc, host, service = live
    doc.project["definitions"]["box"]["doors"] = 2
    updated, _, _ = build_candidate(doc.project, [{"action": "SetFront", "target": "box", "front": "drawers", "count": 2}])
    d = updated["definitions"]["box"]
    assert (d["doors"], d["drawers"], d["shelves"]) == (0, 2, {})


def test_a06_stale_and_a07_geometry(live):
    doc, host, service = live
    first = preview(doc, service)
    service.approve(first["proposal"])
    service.event(doc)
    error(service.invoke("commit", {"proposal": first["proposal"], "idempotency_key": "stale"}, "client-a"), "STALE_DOCUMENT")
    second = preview(doc, service)
    service.approve(second["proposal"])
    doc.diverged = True
    error(service.invoke("commit", {"proposal": second["proposal"], "idempotency_key": "drift"}, "client-a"), "GEOMETRY_DIVERGED")
    assert host.calls == 0


def test_a09_autosave_retry_does_not_reapply(live):
    doc, host, service = live
    proposal = preview(doc, service)
    service.approve(proposal["proposal"])
    host.autosave_fails = True
    receipt = result(service.invoke("commit", {"proposal": proposal["proposal"], "idempotency_key": "key"}, "client-a"))
    assert receipt["application"] == "applied" and receipt["autosave"] == "failed"
    host.autosave_fails = False
    assert result(service.invoke("retry_save", service.bind(doc), "client-a"))["autosave"] == "saved"
    assert host.calls == 1


def test_a10_existing_issue_does_not_mask_new_issue(live):
    _, host, service = live
    doc = host.current = Doc(syn_ops(), "ops")
    host.open.append(doc)
    proposal = result(service.invoke("preview", {**service.bind(doc), "commands": [
        {"action": "SetMachining", "target": "left", "board": "board", "scope": "instance", "unit": "mm", "operations": [
            {"type": "blind_hole", "face": "front", "at": [500, 500], "size": [5], "depth": 5}
        ]}]}))
    assert not proposal["can_apply"]
    assert "UNSUPPORTED_OPERATION" in [r["code"] for r in proposal["change"]["issues"]["existing"]]
    assert "OPERATION_OUT_OF_BOUNDS" in [r["code"] for r in proposal["blockers"]]


def test_a11_same_name_and_session_isolation(live):
    doc, host, service = live
    second = Doc(syn_box(), "second")
    host.open.append(second)
    second_binding = service.bind(second)
    service.grant("client-b", second_binding["document"])
    error(service.invoke("summary", {"document": second_binding["document"]}, "client-a"), "ACCESS_DENIED")
    p = preview(doc, service)
    error(service.invoke("discard", {"proposal": p["proposal"]}, "client-b"), "PROPOSAL_NOT_FOUND")
    service.closed(doc)
    host.open.remove(doc)
    reopened = Doc(syn_box(), "doc")
    host.open.append(reopened)
    assert service.bind(reopened)["document"] != p["binding"]["document"]
    error(service.invoke("documents", {}, "client-a"), "ACCESS_DENIED")


def test_durable_receipt_after_new_service_instance(live):
    doc, host, service = live
    proposal = preview(doc, service)
    service.approve(proposal["proposal"])
    args = {"proposal": proposal["proposal"], "idempotency_key": "lost-response"}
    first = result(service.invoke("commit", args, "client-a"))
    restarted = Service(host, Journal(service.journal.path))
    restarted.grant("client-a", restarted.bind(doc)["document"])
    assert result(restarted.invoke("operation_status", {"operation": "lost-response"}, "client-a")) == first
    assert result(restarted.invoke("commit", args, "client-a")) == first
    assert host.calls == 1


def test_pairing_blocks_semantic_project_change(live):
    doc, host, service = live
    binding = service.bind(doc)
    doc.project["id"] = "other-project"
    error(service.invoke("summary", {"document": binding["document"]}, "client-a"), "ACCESS_DENIED")


def test_render_approval_is_for_the_exact_recipe_once(live):
    from formamill.agent_service import tool_catalog
    from formamill.render import settings
    from formamill.ui.proposals import Record, card

    doc, host, service = live
    requests, jobs = [], []

    class Outputs:
        def start(self, action, owner, native, p, binding, compiled, *, recipe):
            jobs.append((owner, binding, recipe))
            assert action == "render" and compiled["revision"] == binding["revision"]
            return {"operation": "test-photo"}

    service.outputs = Outputs()
    service.on_authorize = lambda owner, name, args: requests.append((owner, name, args))
    tool = next(t for t in tool_catalog() if t["name"] == "render")
    assert "settings" in tool["inputSchema"]["properties"]
    original = deepcopy(doc.project)
    binding = service.bind(doc)
    options = {"views": ["high"], "preset": "boutique", "finishes": [{"target": "body", "finish": "walnut"}]}
    args = {**binding, "settings": options}
    error(service.invoke("render", {**binding, "settings": {"artwork": "foo.jpg"}}, "client-a"), "INVALID_INPUT")
    assert not requests
    error(service.invoke("render", args, "client-a"), "APPROVAL_REQUIRED")
    assert requests == [("client-a", "render", args)] and not jobs
    rec = Record("client", owner="client-a", client="ChatGPT", action=("render", args))
    review = card(rec, None, None, "zh-Hans")
    assert review["state"] == "ready" and "读取图片" in review["body"]
    assert [a[0] for a in review["actions"]] == ["approve", "decline"]
    service.authorize_action(*requests[0])
    changed = deepcopy(args)
    changed["settings"]["finishes"][0]["finish"] = "ivory"
    error(service.invoke("render", changed, "client-a"), "APPROVAL_REQUIRED")
    error(service.invoke("render", binding, "client-a"), "APPROVAL_REQUIRED")
    assert result(service.invoke("render", args, "client-a")) == {"operation": "test-photo"}
    error(service.invoke("render", args, "client-a"), "APPROVAL_REQUIRED")
    assert jobs == [("client-a", binding, settings(options))]
    service.authorize_action(*requests[0])
    doc.diverged = True
    error(service.invoke("render", args, "client-a"), "GEOMETRY_DIVERGED")
    assert doc.project == original and host.calls == 0 and len(jobs) == 1
    doc.diverged = False
    doc.project["definitions"]["box"]["width"] += 1000
    error(service.invoke("render", args, "client-a"), "STALE_DOCUMENT")


def test_client_creates_a_project_after_approval_and_goes_on_in_it(live):
    doc, host, service = live
    asked = []
    service.on_authorize = lambda *a: asked.append(a)

    def create(draft):
        new = Doc(draft, "created")
        host.open.append(new)
        host.current = new
        return new

    host.create = create
    args = {"label": "Guest wardrobe", "template": "blank"}
    error(service.invoke("create_project", args, "client-a"), "APPROVAL_REQUIRED")
    assert len(host.open) == 1 and asked == [("client-a", "create_project", args)]
    service.authorize_action(*asked[0])
    error(service.invoke("create_project", {**args, "label": "Other"}, "client-a"), "APPROVAL_REQUIRED")
    made = result(service.invoke("create_project", args, "client-a"))
    assert made["label"] == "Guest wardrobe" and host.read(host.current)["label"] == "Guest wardrobe"
    error(service.invoke("create_project", args, "client-a"), "APPROVAL_REQUIRED")        # one approval, one project
    assert len(result(service.invoke("documents", {}, "client-a"))["documents"]) == 2
    binding = {k: made[k] for k in ("document", "project", "revision", "sequence")}
    result(service.invoke("preview", {**binding, "commands": [
        {"action": "Insert", "id": "A", "family": "base", "width": 600, "depth": 560, "height": 720, "unit": "mm"}]}, "client-a"))
    service.closed(doc)
    assert result(service.invoke("summary", {"document": made["document"]}, "client-a"))["label"] == "Guest wardrobe"
    service.closed(host.current)
    error(service.invoke("documents", {}, "client-a"), "ACCESS_DENIED")


def test_read_only_client_cannot_ask_for_a_project(live):
    _, _, service = live
    service.grant("reader", write=False)
    error(service.invoke("create_project", {"label": "X", "template": "blank"}, "reader"), "ACCESS_DENIED")
    assert result(service.invoke("documents", {}, "reader")) == {"documents": []}
