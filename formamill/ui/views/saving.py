"""One visible Save for the active document's format, plus Save As and Save Portable Copy.

An opened ``.fmill`` saves through its guarded portable path (stale-save protection), an opened ``.FCStd`` saves
natively, and a new project chooses on first save. A failed save is recorded in the SaveTracker and stays visible in the
top bar until a save succeeds; the edit itself stays applied in the open document.
"""
from __future__ import annotations

import os
from pathlib import Path

import FreeCAD as App
from PySide6 import QtWidgets as Qt

from ...domain import digest
from ...freecad_host import read_project
from ...desktop_locale import ui_text
from ..state import save_target



def native_dialogs():
    """Native file dialogs, except under automated probes, which need a scriptable Qt dialog."""
    return not os.environ.get("FORMAMILL_UI_PROBE_OUT") and os.environ.get("FORMAMILL_VERIFY_OFFLINE") != "1"


class Saver:
    def __init__(self, context, actions, window):
        self.context, self.actions, self.window = context, actions, window
        self.ask_path = self._ask_path        # probes replace this to avoid a modal dialog

    def _ask_path(self, title, filters, suggestion):
        options = Qt.QFileDialog.Options()
        if not native_dialogs():
            options |= Qt.QFileDialog.DontUseNativeDialog
        path, _ = Qt.QFileDialog.getSaveFileName(self.window, title, suggestion, filters, options=options)
        return path or None

    def save(self, mode="save"):
        """``mode`` is ``save``, ``as`` or ``copy``. Returns the path written, or None if the user canceled."""
        doc = self.context.doc()
        if doc is None:
            raise ValueError(ui_text("no.project"))
        record = self.context.saves.record(doc)
        p = read_project(doc)
        suggestion = record.path or str(Path.home() / f"{p['label']}.fmill")
        if mode == "copy":
            chosen = self.ask_path(ui_text("save.dialog.copy"), ui_text("save.filter.copy"),
                                   str(Path(suggestion).with_suffix(".fmill")))
            if not chosen:
                return None
            target = (str(Path(chosen).with_suffix(".fmill")), "fmill")
        else:
            target = None if mode == "as" else save_target(record)
            if target is None:
                chosen = self.ask_path(ui_text("save.dialog"), ui_text("save.filter"), suggestion)
                if not chosen:
                    return None
                target = save_target(record, save_as=chosen)
        path, fmt = target
        before = digest(p)
        try:
            if fmt == "fmill":
                self._portable(doc, p, Path(path), copy=mode == "copy")
            else:
                if mode == "save" and doc.FileName and Path(doc.FileName) == Path(path):
                    doc.save()
                else:
                    doc.saveAs(str(path))
            if digest(read_project(doc)) != before:
                raise ValueError(ui_text("save.changed"))
        except Exception as exc:
            if mode != "copy":
                self.context.saves.failed(doc, path, exc)
                self.context.changed.emit()
            raise
        if mode != "copy":
            self.context.saves.saved(doc, path, before)
            try:
                from .start_page import save_thumbnail
                save_thumbnail(path)
            except Exception:
                pass            # a missing preview never fails a save
            from ...shell import remember_project
            remember_project(path)
            self.context.changed.emit()
        return path

    def _portable(self, doc, p, path, *, copy):
        from ...storage import save
        path = path.resolve()
        known = self.actions.portable.get(doc.Name)
        if not copy and known and known[0] == path and known[2] == doc:
            expected = known[1]
        elif path.exists():
            raise ValueError(ui_text("save.exists"))
        else:
            expected = None
        revision = save(path, p, expected_revision=expected)
        if not copy:
            self.actions.portable[doc.Name] = (path, revision, doc)

    def autosave_failed(self, doc, reason):
        record = self.context.saves.record(doc)
        self.context.saves.failed(doc, record.path, reason)
        self.context.changed.emit()
