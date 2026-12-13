"""UI4: the palette ranks commands first, never sends a command to a model, and names where a question goes."""
from formamill.domain import compile_project
from formamill.fixtures import syn_f01
from formamill.ui import activity, palette

COMMANDS = [("cmd.save", "Save", "⌘S"), ("tool.move", "Move", "M"), ("stage.check", "Go to Check", ""),
            ("edge", "Edge banding for selected boards…", "B")]


def test_short_query_ranks_commands_then_objects_then_ask():
    p = syn_f01()
    rows = palette.search("ce", COMMANDS, p, compile_project(p), assistant="local")
    kinds = [r["kind"] for r in rows]
    assert kinds[-1] == "ask" and "cabinet" in kinds
    assert rows[-1]["label"] == "Ask the assistant about “ce”"
    rows = palette.search("save", COMMANDS, p, compile_project(p), assistant="local")
    assert rows[0]["kind"] == "command" and rows[0]["id"] == "cmd.save"


def test_sentence_puts_explicit_ask_row_first_with_matching_commands_after():
    rows = palette.search("make the pantry 5 cm wider", COMMANDS, syn_f01(), None, assistant="local")
    assert rows[0]["kind"] == "ask" and rows[0]["label"] == "Ask the assistant to propose this change"
    assert palette.is_sentence("把这个柜子加高 0.6")


def test_no_model_means_commands_only():
    rows = palette.search("make it wider please", COMMANDS, syn_f01(), None, assistant="off")
    assert all(r["kind"] != "ask" for r in rows)
    assert rows[-1]["kind"] == "setup" and rows[-1]["label"] == "Set up the assistant…"
    assert palette.destination("off") == "No model set up · commands only"
    assert "Anthropic" in palette.destination("cloud", "Anthropic")
    assert palette.destination("local") == "Local model · nothing leaves this computer"


def test_objects_and_chips():
    p = syn_f01()
    rows = palette.search("center", [], p, compile_project(p), assistant="off")
    assert rows[0]["kind"] == "cabinet" and rows[0]["id"] == "center" and rows[0]["hint"].endswith("issues")
    chips = palette.context_chips(["center"], "Wall A · base row", "368e92abc", "en")
    assert chips == [("selection", "Selection: center"), ("run", "Wall A · base row"), ("revision", "rev 368e92")]


def test_activity_joins_sources():
    log = activity.ActivityLog()
    log.load_conversation([{"kind": "user", "text": "make it wider"}, {"kind": "propose", "text": "Review"},
                           {"kind": "receipt", "data": {"application": "applied", "after_revision": "abcdef12"}},
                           {"kind": "history", "data": {"history": "undo"}}])
    log.edit("center width 1000 → 1100", "r1")
    log.add(activity.Entry("receipt", "client_approved", "box width", client="Claude Desktop"))
    whos = [activity.who_label(e) for e in log.entries]
    assert whos == ["You", "Assistant", "Assistant (approved by you)", "You", "You", "Claude Desktop (approved by you)"]
    assert activity.row_text(log.entries[3]) == "Undid the last change"
    assert [e.kind for e in log.visible("edits")] == ["receipt", "history", "edit", "receipt"]
    assert all(e.who != "you" or e.kind == "ask" for e in log.visible("assistant"))
