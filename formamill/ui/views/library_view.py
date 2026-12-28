"""The Library tab: cabinet templates; a click places one at the end of the run as one undoable insert."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from ..library import TEMPLATES
from ..strings import text
from . import theme
from .widgets import label
from .. import visuals


class LibraryView(Qt.QWidget):
    def __init__(self, shell):
        super().__init__(objectName="FMPanel")
        self.shell = shell
        self.shown = None
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self.list = Qt.QListWidget(objectName="FMLibraryList")
        self.list.setIconSize(QtCore.QSize(20, 20))
        self.list.itemActivated.connect(self._place)
        self.list.itemClicked.connect(self._place)
        layout.addWidget(self.list, 1)
        self.hint = label("", "hint", wrap=True)
        layout.addWidget(self.hint)
        shell.refresh_hooks.append(self.refresh)

    def refresh(self):
        lang = language_code()
        enabled = self.shell.context.doc() is not None
        own = (self.shell.context.project() or {}).get("models", {}) if enabled else {}
        # The list changes with the language, the theme and the project's own models, not with every selection.
        key = lang, theme.current_theme(), enabled, tuple((k, m["label"]) for k, m in own.items())
        if key == self.shown:
            return
        self.shown = key
        self.list.clear()
        for family, (_, w, d, h, *_rest) in TEMPLATES.items():
            item = Qt.QListWidgetItem(theme.icon("board" if family in ("panel", "worktop") else "cabinet", "text2", 20),
                                      f"{text('family.' + family, lang)}\n{text('library.size', lang, w=w, d=d, h=h)}")
            item.setData(QtCore.Qt.UserRole, family)
            item.setSizeHint(QtCore.QSize(0, 44))
            if not enabled:
                item.setFlags(QtCore.Qt.NoItemFlags)
            self.list.addItem(item)
        p = self.shell.context.project() if enabled else None
        for kind in ("decor", "appliance"):
            header = Qt.QListWidgetItem(text("vis." + kind, lang))
            header.setFlags(QtCore.Qt.NoItemFlags)
            header.setForeground(theme.color("text3"))
            self.list.addItem(header)
            for key, name in visuals.choices(p or {}, kind, lang):
                size = visuals.models.size(visuals.models.lookup(p or {}, key))
                w, d, h = (round(v / 1000) for v in size)
                item = Qt.QListWidgetItem(theme.icon("room", "text2", 20),
                                          f"{name}\n{text('library.size', lang, w=w, d=d, h=h)}")
                item.setData(QtCore.Qt.UserRole, "place:" + key)
                item.setSizeHint(QtCore.QSize(0, 44))
                if not enabled:
                    item.setFlags(QtCore.Qt.NoItemFlags)
                self.list.addItem(item)
        if enabled:
            item = Qt.QListWidgetItem(theme.icon("plus", "text2", 20), text("vis.import", lang))
            item.setData(QtCore.Qt.UserRole, "import")
            self.list.addItem(item)
        self.hint.setText(ui_text("library.hint") if enabled else ui_text("library.empty"))

    def _place(self, item):
        family = item.data(QtCore.Qt.UserRole)
        if family == "import":
            self.shell.guard(self.shell.actions.import_model)
        elif family and family.startswith("place:"):
            self.shell.guard(lambda: self.shell.actions.place_item(family.split(":", 1)[1]))
        elif family:
            self.shell.guard(lambda: self.shell.actions.insert_family(family))
