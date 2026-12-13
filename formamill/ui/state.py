"""Qt-free view models for the window chrome: save state, the stage switcher, the status bar and preferences.

Nothing here imports Qt or FreeCAD. The shell feeds plain values in (project dicts, compile results, file paths,
parameter stores) and renders what comes out.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path

from .strings import text

STAGES = ("design", "check", "quote", "make")
FORMATS = {".fmill": "fmill", ".fcstd": "fcstd"}
# Navigation presets map to the engine's navigation styles (UI0 confirmed the SketchUp mapping).
NAVIGATION = {
    "sketchup": "Gui::BlenderNavigationStyle",   # middle-drag orbit, Shift+middle pan, wheel zoom at cursor
    "fusion": "Gui::RevitNavigationStyle",       # middle-drag pan, Shift+middle orbit
    "freecad": "Gui::CADNavigationStyle",
    "trackpad": "Gui::TouchpadNavigationStyle",
}
UNITS = {"mm": 1000, "cm": 10_000, "in": 25_400}


def revision_label(revision):
    """Projects carry a content digest, not a counter; show its first six characters."""
    return (revision or "")[:6]


# ----------------------------------------------------------------------------------------------- saving
@dataclass
class SaveRecord:
    path: str | None = None          # destination of the one visible Save
    fmt: str | None = None           # "fmill" or "fcstd"
    saved_revision: str | None = None
    failure: str | None = None       # reason of the last failed save, kept until a save succeeds
    failed_path: str | None = None


class SaveTracker:
    """Applied, saved and failed are separate states, and a failed save stays visible until a save succeeds."""

    def __init__(self):
        self.records = {}

    def record(self, doc):
        return self.records.setdefault(doc, SaveRecord())

    def opened(self, doc, path, revision):
        fmt = FORMATS.get(Path(path).suffix.lower()) if path else None
        self.records[doc] = SaveRecord(str(path) if fmt else None, fmt, revision if fmt else None)

    def saved(self, doc, path, revision):
        rec = self.record(doc)
        rec.path, rec.fmt = str(path), FORMATS[Path(path).suffix.lower()]
        rec.saved_revision, rec.failure, rec.failed_path = revision, None, None

    def failed(self, doc, path, reason):
        rec = self.record(doc)
        rec.failure, rec.failed_path = str(reason) or "unknown error", str(path) if path else rec.path

    def forget(self, doc):
        self.records.pop(doc, None)

    def state(self, doc, revision):
        """One of ``new``, ``saved``, ``unsaved`` or ``failed``."""
        rec = self.records.get(doc) or SaveRecord()
        if rec.failure:
            return "failed"
        if rec.path is None:
            return "new"
        return "saved" if rec.saved_revision == revision else "unsaved"

    def describe(self, doc, revision, lang="en"):
        rec = self.records.get(doc) or SaveRecord()
        state = self.state(doc, revision)
        label = text({"failed": "save.failed", "new": "save.new", "saved": "save.saved",
                      "unsaved": "save.unsaved"}[state], lang)
        if state == "failed":
            tip = text("save.failed.detail", lang, path=rec.failed_path or "", reason=rec.failure)
        elif rec.path:
            tip = text("save.dest", lang, path=rec.path, format=text(f"format.{rec.fmt}", lang))
        else:
            tip = text("save.dest.none", lang)
        return {"state": state, "label": label, "tooltip": tip, "path": rec.path, "format": rec.fmt}


def save_target(record, *, save_as=None):
    """Where the visible Save writes. ``None`` means ask for a file first (a new project, or Save As)."""
    if save_as is not None:
        suffix = Path(save_as).suffix.lower()
        if suffix not in FORMATS:
            # Keep the caller's spelling of the path (Qt dialogs give forward slashes on Windows too); Path() would
            # rewrite the separators, so the same file could appear under two spellings in the recent list.
            save_as = os.path.splitext(str(save_as))[0] + ".fmill"
        return str(save_as), FORMATS[Path(save_as).suffix.lower()]
    if record is None or record.path is None:
        return None
    return record.path, record.fmt


# ----------------------------------------------------------------------------------------------- stages and status
def issue_count(compiled):
    return len(compiled["issues"]) if compiled else 0


def stage_pills(compiled, lang="en", *, quote_state="draft"):
    """Stage labels with their pipeline status. Make is always reference until factory approval (G2)."""
    pills = []
    for stage in STAGES:
        badge = None
        if stage == "check" and compiled:
            badge = str(issue_count(compiled))
        elif stage == "quote" and compiled:
            badge = text("stage.quote.draft", lang) if quote_state == "draft" else None
        elif stage == "make" and compiled:
            badge = text("stage.make.reference", lang)
        pills.append({"stage": stage, "label": text(f"stage.{stage}", lang), "badge": badge})
    return pills


def assistant_state(config):
    """``off`` without a configured model, ``local`` for a local endpoint, else the cloud provider's name."""
    if config is None:
        return "off", None
    if getattr(config, "cloud", False):
        return "cloud", getattr(config, "kind", "cloud")
    return "local", getattr(config, "model", None)


def status_bar(compiled, config, lang="en"):
    count = issue_count(compiled)
    kind, provider = assistant_state(config)
    assistant = {"off": text("status.assistant.off", lang), "local": text("status.assistant.local", lang),
                 "cloud": text("status.assistant.cloud", lang, provider=provider or "")}[kind]
    return {
        "issues": None if compiled is None else (text("status.issues.one", lang) if count == 1
                                                 else text("status.issues", lang, n=count)),
        "issue_count": count,
        # Production is never eligible in this build (G2): every output is reference.
        "trust": text("status.reference", lang), "trust_tip": text("status.reference.tip", lang),
        "assistant": assistant, "assistant_kind": kind,
    }


# ----------------------------------------------------------------------------------------------- preferences
@dataclass
class Preferences:
    theme: str = "system"            # light, dark or system
    density: str = "compact"
    units: str = "mm"
    navigation: str = "sketchup"
    first_run_done: bool = False
    nav_hint_dismissed: bool = False
    layouts: dict = field(default_factory=dict)

    KEYS = ("theme", "density", "units", "navigation", "first_run_done", "nav_hint_dismissed", "layouts")

    def validate(self):
        if self.theme not in ("light", "dark", "system"):
            self.theme = "system"
        if self.density not in ("compact", "comfortable"):
            self.density = "compact"
        if self.units not in UNITS:
            self.units = "mm"
        if self.navigation not in NAVIGATION:
            self.navigation = "sketchup"
        return self

    @classmethod
    def load(cls, store):
        """``store`` maps keys to JSON text (a FreeCAD parameter group in the app, a dict in tests)."""
        values = {}
        for key in cls.KEYS:
            raw = store.get(key)
            if raw:
                try:
                    values[key] = json.loads(raw)
                except ValueError:
                    pass
        return cls(**values).validate()

    def save(self, store):
        for key in self.KEYS:
            store[key] = json.dumps(getattr(self, key))

    def resolved_theme(self, system_dark):
        return ("dark" if system_dark else "light") if self.theme == "system" else self.theme


def window_tier(width, height):
    """Layout tier from section 7: full at 1440x900, compact at 1280x720, reduced (one side panel) below."""
    if width >= 1440 and height >= 860:
        return "full"
    if width >= 1200 and height >= 700:
        return "compact"
    return "reduced"
