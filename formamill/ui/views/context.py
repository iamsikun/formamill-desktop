"""The shared context every panel reads: the active FormaMill document, its project and compile result, the selection
(shared by the Outliner, model, Inspector, issue list and cut list) and the edit context inside a cabinet."""
from __future__ import annotations

import time

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore

from ...domain import compile_project, digest
from ...freecad_host import read_project
from ..state import SaveTracker


class Context(QtCore.QObject):
    changed = QtCore.Signal()            # active document or its content changed
    selection_changed = QtCore.Signal()
    context_changed = QtCore.Signal()    # entered or left a cabinet, or changed the selection filter

    def __init__(self, parent=None):
        super().__init__(parent)
        self.saves = SaveTracker()
        self.entered = None              # cabinet ID whose boards are directly selectable
        self.filter = "cabinets"         # or "boards"
        self._cache = (None, None, None)  # (document name, revision, compiled)
        self._busy = False
        self.last_compile_ms = None
        self._changed = QtCore.QTimer(self, singleShot=True, interval=0)
        self._changed.timeout.connect(self._emit_changed)
        self._selected = QtCore.QTimer(self, singleShot=True, interval=0)
        self._selected.timeout.connect(self.selection_changed.emit)
        App.addDocumentObserver(self)
        Gui.Selection.addObserver(self)

    def close(self):
        try:
            App.removeDocumentObserver(self)
            Gui.Selection.removeObserver(self)
        except Exception:
            pass

    # ------------------------------------------------------------------ document
    def doc(self):
        doc = App.ActiveDocument
        if doc is None:
            return None
        try:
            read_project(doc)
        except (ValueError, TypeError, AttributeError):
            return None
        return doc

    def project(self):
        doc = self.doc()
        return read_project(doc) if doc else None

    def compiled(self):
        doc = self.doc()
        if doc is None:
            return None
        p = read_project(doc)
        revision = digest(p)
        name, cached_revision, compiled = self._cache
        if name == doc.Name and cached_revision == revision:
            return compiled
        started = time.perf_counter()
        try:
            compiled = compile_project(p)
        except ValueError:
            compiled = None
        self.last_compile_ms = (time.perf_counter() - started) * 1000
        self._cache = (doc.Name, revision, compiled)
        return compiled

    def revision(self):
        p = self.project()
        return digest(p) if p else None

    def schedule(self):
        self._changed.start()

    def _emit_changed(self):
        doc = self.doc()
        if doc is not None and doc not in self.saves.records:
            self.saves.opened(doc, doc.FileName or None, self.revision())
        if self.entered and (doc is None or self.entered not in (self.project() or {}).get("instances", {})):
            self.entered = None
        self.changed.emit()

    # FreeCAD document observer
    def slotChangedObject(self, obj, prop):
        if prop in ("ProjectJSON", "Revision"):
            self.schedule()

    def slotActivateDocument(self, doc):
        self.entered = None
        self.schedule()

    def slotCreatedDocument(self, doc):
        self.schedule()

    def slotFinishRestoreDocument(self, doc):
        self.saves.forget(doc)
        self.schedule()

    def slotDeletedDocument(self, doc):
        self.saves.forget(doc)
        self.entered = None
        QtCore.QTimer.singleShot(0, self.schedule)

    def slotUndoDocument(self, doc):
        self.schedule()

    def slotRedoDocument(self, doc):
        self.schedule()

    # FreeCAD 1.1 calls slotUndo/slotRedo without a document (slotUndoDocument carries it).
    def slotUndo(self, doc=None):
        self.schedule()

    def slotRedo(self, doc=None):
        self.schedule()

    # ------------------------------------------------------------------ selection
    def selection(self):
        doc = self.doc()
        if doc is None:
            return {"instances": [], "boards": []}
        instances, boards = [], []
        for obj in Gui.Selection.getSelection(doc.Name):
            pid = getattr(obj, "PartID", None)
            iid = getattr(obj, "InstanceID", None) or (pid.split("/", 1)[0] if pid else None)
            if iid and iid not in instances:
                instances.append(iid)
            if pid:
                boards.append(pid)
        return {"instances": instances, "boards": boards}

    def board_mode(self, iid):
        """Whether a click on one of ``iid``'s boards selects that board rather than the whole cabinet."""
        return self.filter == "boards" or self.entered == iid

    def select(self, ids, *, boards=(), add=False):
        """Select cabinets (all their boards are highlighted) and individual boards."""
        doc = self.doc()
        if doc is None:
            return
        self._busy = True
        try:
            if not add:
                Gui.Selection.clearSelection()
            wanted_cabinets, wanted_boards = set(ids), set(boards)
            for obj in doc.Objects:
                pid = getattr(obj, "PartID", None)
                if pid and (pid.split("/", 1)[0] in wanted_cabinets or pid in wanted_boards):
                    Gui.Selection.addSelection(doc.Name, obj.Name)
        finally:
            self._busy = False
        self._selected.start()

    def enter(self, iid):
        self.entered = iid
        self.context_changed.emit()

    def leave(self):
        if self.entered is None:
            return False
        iid, self.entered = self.entered, None
        self.select([iid])
        self.context_changed.emit()
        return True

    def set_filter(self, value):
        self.filter = value
        self.context_changed.emit()

    # FreeCAD selection observer
    def addSelection(self, docname, objname, sub, pnt):
        if self._busy:
            return
        try:
            obj = App.getDocument(docname).getObject(objname)
        except Exception:
            obj = None
        pid = getattr(obj, "PartID", "") if obj is not None else ""
        iid = pid.split("/", 1)[0] if pid else getattr(obj, "InstanceID", None)
        if iid and not (pid and self.board_mode(iid)):
            # A click on a board selects its cabinet: highlight all of the cabinet's boards.
            self._busy = True
            try:
                for other in App.getDocument(docname).Objects:
                    if getattr(other, "PartID", "").startswith(iid + "/") and other.Name != objname:
                        Gui.Selection.addSelection(docname, other.Name)
            finally:
                self._busy = False
        self._selected.start()

    def removeSelection(self, docname, objname, sub):
        if not self._busy:
            self._selected.start()

    def clearSelection(self, docname):
        if not self._busy:
            self._selected.start()

    def setSelection(self, docname):
        if not self._busy:
            self._selected.start()
