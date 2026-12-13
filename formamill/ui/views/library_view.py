"""The Library tab: cabinet templates; a click places one at the end of the run as one undoable insert."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from ..library import TEMPLATES
from ..strings import text
from . import theme
from .widgets import label


class LibraryView(Qt.QWidget):
    def __init__(self, shell):
        super().__init__(objectName="FMPanel")
        self.shell = shell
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
        self.list.clear()
        enabled = self.shell.context.doc() is not None
        for family, (_, w, d, h, *_rest) in TEMPLATES.items():
            item = Qt.QListWidgetItem(theme.icon("board" if family in ("panel", "worktop") else "cabinet", "text2", 20),
                                      f"{text('family.' + family, lang)}\n{text('library.size', lang, w=w, d=d, h=h)}")
            item.setData(QtCore.Qt.UserRole, family)
            item.setSizeHint(QtCore.QSize(0, 44))
            if not enabled:
                item.setFlags(QtCore.Qt.NoItemFlags)
            self.list.addItem(item)
        self.hint.setText(ui_text("library.hint") if enabled else ui_text("library.empty"))

    def _place(self, item):
        family = item.data(QtCore.Qt.UserRole)
        if family:
            self.shell.guard(lambda: self.shell.actions.insert_family(family))
