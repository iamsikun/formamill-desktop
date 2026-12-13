"""Save semantics, stage pills, status bar and preferences of the window chrome (UI1)."""
from types import SimpleNamespace

from formamill.domain import compile_project
from formamill.fixtures import syn_f01
from formamill.ui import state


def test_save_states_are_distinct():
    t = state.SaveTracker()
    doc = object()
    assert t.state(doc, "r1") == "new"
    t.opened(doc, "/p/Kitchen.fmill", "r1")
    assert t.state(doc, "r1") == "saved"
    assert t.state(doc, "r2") == "unsaved"             # applied, not saved
    t.failed(doc, "/p/Kitchen.fmill", "read-only folder")
    assert t.state(doc, "r2") == "failed"
    assert t.state(doc, "r1") == "failed"              # stays visible until a save succeeds
    info = t.describe(doc, "r2")
    assert info["label"] == "Save failed" and "read-only folder" in info["tooltip"]
    t.saved(doc, "/p/Kitchen.fmill", "r2")
    assert t.state(doc, "r2") == "saved"
    assert "portable project" in t.describe(doc, "r2")["tooltip"]


def test_native_and_unknown_files():
    t = state.SaveTracker()
    doc = object()
    t.opened(doc, "/p/Kitchen.FCStd", "r1")
    assert t.records[doc].fmt == "fcstd"
    other = object()
    t.opened(other, None, "r1")
    assert t.state(other, "r1") == "new"
    assert "Not saved yet" in t.describe(other, "r1")["tooltip"]


def test_save_target_follows_active_format():
    rec = state.SaveRecord("/p/a.fmill", "fmill", "r1")
    assert state.save_target(rec) == ("/p/a.fmill", "fmill")
    assert state.save_target(state.SaveRecord()) is None             # new project chooses on first save
    assert state.save_target(rec, save_as="/p/b.FCStd") == ("/p/b.FCStd", "fcstd")
    assert state.save_target(rec, save_as="/p/b") == ("/p/b.fmill", "fmill")


def test_stage_pills_and_status():
    compiled = compile_project(syn_f01())
    pills = {p["stage"]: p for p in state.stage_pills(compiled, "en")}
    assert pills["check"]["badge"] == str(len(compiled["issues"]))
    assert pills["make"]["badge"] == "Reference"                     # G2: never approved in this build
    assert state.stage_pills(compiled, "zh-Hant")[1]["label"] == "檢查"
    status = state.status_bar(compiled, None, "en")
    assert status["assistant_kind"] == "off" and status["trust"] == "Reference only"
    cloud = state.status_bar(compiled, SimpleNamespace(cloud=True, kind="anthropic", model="x"), "en")
    assert cloud["assistant"] == "Assistant · anthropic"
    assert state.status_bar(None, None)["issues"] is None


def test_preferences_round_trip_and_validation():
    store = {}
    prefs = state.Preferences(theme="dark", density="comfortable", units="cm", navigation="fusion")
    prefs.layouts["compact"] = {"left": False}
    prefs.save(store)
    again = state.Preferences.load(store)
    assert (again.theme, again.density, again.units, again.navigation) == ("dark", "comfortable", "cm", "fusion")
    assert again.layouts == {"compact": {"left": False}}
    bad = state.Preferences.load({"theme": '"purple"', "units": '"furlong"', "navigation": "{oops"})
    assert (bad.theme, bad.units, bad.navigation) == ("system", "mm", "sketchup")
    assert state.Preferences(theme="system").resolved_theme(True) == "dark"
    assert state.NAVIGATION["sketchup"] == "Gui::BlenderNavigationStyle"


def test_window_tiers():
    assert state.window_tier(1440, 900) == "full"
    assert state.window_tier(1280, 720) == "compact"
    assert state.window_tier(1024, 640) == "reduced"


def test_revision_label():
    assert state.revision_label("368e92abc") == "368e92"
