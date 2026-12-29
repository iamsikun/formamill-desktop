"""UI4: the palette ranks commands first and hands a sentence to the user's own AI client."""
from formamill.domain import compile_project
from formamill.fixtures import syn_f01
from formamill.ui import activity, palette

COMMANDS = [("cmd.save", "Save", "⌘S"), ("tool.move", "Move", "M"), ("stage.check", "Go to Check", ""),
            ("edge", "Edge banding for selected boards…", "B")]


def test_short_query_ranks_commands_then_objects():
    p = syn_f01()
    rows = palette.search("ce", COMMANDS, p, compile_project(p), clients=1)
    assert "cabinet" in [r["kind"] for r in rows] and not {"copy", "connect"} & {r["kind"] for r in rows}
    rows = palette.search("save", COMMANDS, p, compile_project(p), clients=1)
    assert rows[0]["kind"] == "command" and rows[0]["id"] == "cmd.save"


def test_a_sentence_can_be_copied_for_an_ai_client():
    rows = palette.search("make the pantry 5 cm wider", COMMANDS, syn_f01(), None, clients=1)
    assert [r["kind"] for r in rows][-1] == "copy"
    assert palette.is_sentence("把这个柜子加高 0.6")


def test_without_a_client_the_palette_offers_to_connect_one():
    rows = palette.search("make it wider please", COMMANDS, syn_f01(), None)
    assert [r["kind"] for r in rows][-2:] == ["copy", "connect"]
    assert rows[-1]["label"] == "Connect an AI client…"
    assert all(r["kind"] != "connect" for r in palette.search("", COMMANDS))


def test_objects():
    p = syn_f01()
    rows = palette.search("center", [], p, compile_project(p), clients=1)
    assert rows[0]["kind"] == "cabinet" and rows[0]["id"] == "center" and rows[0]["hint"].endswith("issues")


def test_activity_joins_sources():
    log = activity.ActivityLog()
    log.add(activity.Entry("history", "you", "undo"))
    log.edit("center width 1000 → 1100", "r1")
    log.add(activity.Entry("receipt", "client_approved", "box width", client="Claude Desktop"))
    assert [activity.who_label(e) for e in log.entries] == ["You", "You", "Claude Desktop (approved by you)"]
    assert activity.row_text(log.entries[0]) == "Undid the last change"
    assert [e.kind for e in log.visible("edits")] == ["history", "edit", "receipt"]
    assert [e.client for e in log.visible("clients")] == ["Claude Desktop"]
