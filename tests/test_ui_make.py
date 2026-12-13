"""UI6: cut list by material with edge glyphs, holes, sheet and status; sheets at scale; output entries; quote."""
from formamill.agent_commands import build_candidate
from formamill.domain import compile_project
from formamill.fixtures import syn_box, syn_edge, syn_f01, syn_ops
from formamill.nesting import make_parts, plan
from formamill.quotation import estimate
from formamill.ui import make


def test_cut_list_groups_by_material_and_finds_sheets():
    p = syn_f01()
    c = compile_project(p)
    view = make.cut_list(p, c, "en")
    rows = [r for g in view["groups"] for r in g["rows"]]
    assert sum(r["qty"] for r in rows) == sum(r["quantity"] for r in make_parts(c))
    layout = plan(c)
    assert all(r["sheet"].startswith("REF-") for r in rows)
    assert {r["sheet"] for r in rows} == {s["stock_id"] for s in layout["sheets"]}
    assert all(r["status"] == "Edges not set" and r["tone"] == "warn" for r in rows)
    assert view["groups"][0]["summary"].endswith("% used")


def test_edge_glyph_and_holes():
    p = syn_edge()
    row = make.cut_list(p, compile_project(p))["groups"][0]["rows"][0]
    assert row["edges"] == "▮·▮·"          # Y+ and Y− banded
    ops = make.cut_list(syn_ops(), compile_project(syn_ops()))
    assert max(r["holes"] for g in ops["groups"] for r in g["rows"]) == 3


def test_unplaced_parts_are_named():
    p, _, _ = build_candidate(syn_box(), [{"action": "SetStockProfile", "width": 300, "height": 300, "trim": 5,
                                           "kerf": 3.2, "unit": "mm"}], desktop=True)
    rows = [r for g in make.cut_list(p, compile_project(p))["groups"] for r in g["rows"]]
    assert any(r["status"] == "Does not fit stock" and r["sheet"] == "not placed" for r in rows)


def test_sheet_drawing_is_at_scale():
    c = compile_project(syn_f01())
    sheet = plan(c)["sheets"][0]
    drawing = make.sheet_drawing(sheet)
    assert drawing["size"] == (2_440_000, 1_220_000)
    assert all(0 <= p["rect"][0] and p["rect"][0] + p["rect"][2] <= 2_440_000 for p in drawing["parts"])
    assert 0 < drawing["usage"] <= 100


def test_output_entries():
    tasks = [{"operation": "a", "action": "export_job", "state": "ready", "revision": "r1xxxx", "started_at": 1,
              "scope": ["left", "right"], "destination": "/x"},
             {"operation": "b", "action": "render", "state": "failed", "revision": "r2xxxx", "started_at": 2, "scope": None}]
    entries = make.output_entries(tasks, "r2xxxx")
    assert [e["operation"] for e in entries] == ["b", "a"]
    assert entries[1]["state_label"] == "Older revision" and entries[1]["can_retry"] and entries[1]["can_open"]
    assert entries[0]["state_label"] == "Failed" and entries[0]["can_retry"] and not entries[0]["can_open"]
    assert "2 cabinets" in entries[1]["line"] and "all cabinets" in entries[0]["line"]
    assert make.output_entries([{**tasks[0], "state": "running", "revision": "r2xxxx"}], "r2xxxx")[0]["can_cancel"]


def test_output_entries_canceled_and_unknown():
    task = {"operation": "c", "action": "export_job", "revision": "r3xxxx", "started_at": 3, "scope": None,
            "destination": "/x"}
    canceled = make.output_entries([{**task, "state": "canceled"}], "r3xxxx")[0]
    unknown = make.output_entries([{**task, "state": "unknown"}], "r3xxxx")[0]
    assert canceled["state_label"] == "Canceled" and canceled["can_retry"] and not canceled["can_open"]
    assert unknown["state_label"] == "Result unknown" and unknown["can_retry"] and unknown["tone"] == "err"
    assert not canceled["can_cancel"] and not unknown["can_cancel"] and not unknown["older"]
    hant = make.output_entries([{**task, "state": "canceled"}], "r3xxxx", "zh-Hant")[0]
    assert hant["state_label"] != "Canceled"


def test_quote_units_are_translated():
    assert make.unit_label("m2", "en") == "m²" and make.unit_label("each", "zh-Hans") == "个"
    assert make.unit_label("job", "zh-Hant") == "項" and make.unit_label("sheet") == "sheet"


def test_quote_view_and_rates_command():
    p = syn_box()
    c = compile_project(p)
    view = make.quote_view(p, c)
    q = estimate(c)
    assert view["currency"] == "PHP" and view["subtotal"] == q["priced_subtotal_php"]
    assert view["unpriced"] == q["unpriced_count"] and view["unpriced_text"].endswith("lines unpriced")
    cmd = make.rates_command(p, "material", "REF_WHITE_18", "850")
    priced, after, _ = build_candidate(p, [cmd], desktop=True)
    assert make.quote_view(priced, after)["unpriced"] == view["unpriced"] - 1
    cleared = make.rates_command(priced, "material", "REF_WHITE_18", "")
    assert build_candidate(priced, [cleared], desktop=True)[0]["quote_rates"]["material"] == {}


def test_pending_layout_shows_the_cut_list_without_sheets():
    p = syn_f01()
    view = make.cut_list(p, compile_project(p), "en", compute=False)
    assert view["pending"] and view["title"].endswith("calculating sheets…")
    assert all(r["sheet"] == "Calculating…" for g in view["groups"] for r in g["rows"])
    full = make.cut_list(p, compile_project(p), "en", layout=make.layout_for(p, compile_project(p)))
    assert not full["pending"] and full["groups"][0]["summary"].endswith("% used")
