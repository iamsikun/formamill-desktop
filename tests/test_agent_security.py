"""Regression tests for the audit's security findings (audit/scripts/security/)."""
from copy import deepcopy
from pathlib import Path

import pytest

from formamill.agent_commands import build_candidate
from formamill.agent_service import LOCAL, ApprovalCards, Journal, Service, ToolError
from formamill.domain import DesignError
from formamill.fixtures import syn_box

from test_agent_service import Doc, Host

ROOT = Path(__file__).resolve().parents[1]
REMOTE_EDIT = [{"action": "SetMaterial", "target": "box", "surface": "front", "material": "REF_BLUE_18", "scope": "instance"}]
WIDEN = [{"action": "AdjustDimension", "target": "box", "field": "width", "value": 5, "unit": "cm", "scope": "instance"}]


@pytest.fixture
def live(tmp_path):
    doc = Doc(syn_box())
    host = Host(doc)
    service = Service(host, Journal(tmp_path / "journal.db"))
    binding = service.bind(doc)
    service.grant("ext", binding["document"])
    return doc, host, service, binding


# --- M1: a pending approval card cannot be replaced before Apply ------------------------------

def test_external_preview_cannot_replace_visible_card(live):
    """proof3 F2: the last on_preview used to become the pending card."""
    doc, host, service, binding = live
    cards = ApprovalCards()
    service.on_preview = lambda owner, public: cards.offer("proposal", owner, public) and None
    local = service.preview_local(binding, WIDEN)
    snapshot = cards.current.snapshot
    assert service.invoke("preview", {**binding, "commands": REMOTE_EDIT}, "ext")["ok"]
    assert cards.current.owner == LOCAL and cards.current.value["proposal"] == local["proposal"]
    assert [card.owner for card in cards.waiting] == ["ext"]
    card = cards.take(snapshot)
    service.approve(card.value["proposal"], expected_digest=card.value["digest"])
    receipt = service.invoke("commit", {"proposal": card.value["proposal"], "idempotency_key": "k"})["data"]
    assert receipt["application"] == "applied"
    assert doc.project["definitions"][doc.project["instances"]["box"]["definition"]]["width"] == 650000
    assert cards.advance().owner == "ext"


def test_card_snapshot_is_immutable(live):
    doc, host, service, binding = live
    cards = ApprovalCards()
    card, shown = cards.offer("proposal", "ext", {"proposal": "a", "commands": WIDEN})
    assert shown
    with pytest.raises(ToolError, match="changed"):
        cards.take("not-the-snapshot")
    card.value["commands"][0]["value"] = 500  # tamper with the shown value in place
    with pytest.raises(ToolError, match="changed"):
        cards.take(card.snapshot)


def test_waiting_cards_keep_newest_per_client_and_are_bounded():
    cards = ApprovalCards(limit=2)
    cards.offer("proposal", LOCAL, {"proposal": "visible"})
    cards.offer("proposal", "ext", {"proposal": "one"})
    cards.offer("proposal", "ext", {"proposal": "two"})
    assert cards.current.value["proposal"] == "visible"
    assert [card.value["proposal"] for card in cards.waiting] == ["two"]
    cards.offer("proposal", "other", {"proposal": "three"})
    with pytest.raises(ToolError):
        cards.offer("proposal", "third", {"proposal": "four"})
    nxt, changed = cards.drop(lambda card: card.owner == LOCAL)
    assert changed and nxt.value["proposal"] == "two"


def test_service_refuses_approval_of_altered_or_other_proposal(live):
    doc, host, service, binding = live
    first = service.invoke("preview", {**binding, "commands": REMOTE_EDIT}, "ext")["data"]
    second = service.invoke("preview", {**binding, "commands": WIDEN}, "ext")["data"]
    with pytest.raises(ToolError, match="current preview"):
        service.approve(second["proposal"], expected_digest=first["digest"])
    service.proposals[first["proposal"]].public["commands"] = deepcopy(WIDEN)
    with pytest.raises(ToolError, match="current preview"):
        service.approve(first["proposal"], expected_digest=first["digest"])
    assert not service.proposals[first["proposal"]].approved and host.calls == 0


# --- M2: no manufacturing scope over MCP, units required ------------------------------------------

def test_manufacturing_scope_is_local_and_needs_a_second_confirmation(live):
    doc, host, service, binding = live
    scope = [{"action": "SetManufacturingScope", "targets": ["box"]}]
    result = service.invoke("preview", {**binding, "commands": scope}, "ext")
    assert result["error"]["code"] == "ACCESS_DENIED"
    proposal = service.preview_local(binding, scope)
    assert proposal["high_risk"] == ["SetManufacturingScope"]
    with pytest.raises(ToolError) as exc:
        service.approve(proposal["proposal"], expected_digest=proposal["digest"])
    assert exc.value.code == "CONFIRMATION_REQUIRED"
    service.approve(proposal["proposal"], expected_digest=proposal["digest"], confirm_high_risk=True)


@pytest.mark.parametrize("command", [
    {"action": "ResizeRun", "targets": ["box"], "locked": [], "allocation": "equal", "value": 900},
    {"action": "SetDimension", "target": "box", "field": "width", "value": 900},
    {"action": "Move", "target": "box", "position": [1, 2, 3]},
])
def test_lengths_without_unit_are_rejected(live, command):
    doc, host, service, binding = live
    with pytest.raises(DesignError):
        build_candidate(doc.project, [command])
    assert service.invoke("preview", {**binding, "commands": [command]}, "ext")["error"]["code"] == "INVALID_INPUT"


# --- Low items ------------------------------------------------------------------------------------

def test_mcp_http_token_needs_entropy():
    """proof2 C0: a 32x'a' token was accepted."""
    from base64 import urlsafe_b64encode
    from random import Random
    pytest.importorskip("mcp")
    from formamill.agent_mcp import loopback_http_app, make_server, strong_token

    server = make_server([], lambda name, args: {"ok": True, "data": {}})
    for weak in ("a" * 32, "T" * 40, "test-token-" * 4, "abcdefghijklmnopqrstuvwxyzABCDEF", "short",
                 "71824139847621617374927728445131"):
        assert not strong_token(weak)
        with pytest.raises(ValueError):
            loopback_http_app(server, port=8771, token=weak)
    # Fixed test data only. A fresh random batch can include a 32-character hex value with too few
    # distinct characters, which the policy must reject even when the generator is secure.
    samples = Random(0)
    for _ in range(200):
        assert strong_token(urlsafe_b64encode(samples.randbytes(32)).decode("ascii").rstrip("="))
        assert strong_token(samples.randbytes(16).hex())


def test_worker_environment_drops_credentials():
    from formamill.environment import secret_names

    names = ["PATH", "HOME", "FORMAMILL_LLM_API_KEY", "FORMAMILL_MCP_HTTP_TOKEN", "OPENAI_API_KEY",
             "ZOTERO_API_KEY", "GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "FORMAMILL_SITE", "TOKENIZERS_PARALLELISM"]
    assert secret_names(names) == sorted(["FORMAMILL_LLM_API_KEY", "FORMAMILL_MCP_HTTP_TOKEN", "OPENAI_API_KEY",
                                          "ZOTERO_API_KEY", "GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY"])


def test_shipped_launchers_do_not_reference_developer_credentials():
    for path in (ROOT / "desktop" / "packaging").iterdir():
        if path.is_file():
            assert "ZOTERO" not in path.read_text(encoding="utf-8", errors="ignore"), path.name
    worker = (ROOT / "desktop" / "packaging" / "macos-worker").read_text(encoding="utf-8")
    assert "unset FORMAMILL_LLM_API_KEY" in worker


def test_formamill_ships_no_model_client():
    """AI comes from the user's own MCP client. FormaMill holds no provider, model key or prompt loop."""
    signs = ("api.openai.com", "api.anthropic.com", "generativelanguage.googleapis", "chat/completions", "11434",
             "find-generic-password", "CredReadW")
    found = [f"{path.relative_to(ROOT)}: {sign}" for path in (ROOT / "formamill").rglob("*.py")
             for sign in signs if sign in path.read_text(encoding="utf-8")]
    assert not found
