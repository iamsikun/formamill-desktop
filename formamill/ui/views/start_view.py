"""Start: the project list and the ways to begin. (UI1 builds the frame; UI7 completes it.)"""
from __future__ import annotations

from pathlib import Path

import FreeCAD as App
from PySide6 import QtCore, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from . import theme
from .widgets import button, gap_columns, label



class StartView(Qt.QWidget):
    def __init__(self, shell):
        super().__init__(objectName="FMStart")
        self.shell = shell
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer = Qt.QVBoxLayout(self)
        outer.setContentsMargins(32, 28, 32, 28)
        outer.setSpacing(14)
        head = Qt.QHBoxLayout()
        self.title = label("", "title")
        head.addWidget(self.title)
        head.addStretch(1)
        self.open_button = button("", callback=lambda: shell.actions.open_project())
        self.sample_button = button("", callback=lambda: shell.actions.new("sample"))
        self.new_button = button("", primary=True, callback=lambda: shell.actions.new("blank"))
        for b in (self.open_button, self.sample_button, self.new_button):
            head.addWidget(b)
        outer.addLayout(head)
        self.first_run = FirstRun(shell)
        outer.addWidget(self.first_run)
        self.table = Qt.QTreeWidget(objectName="FMProjects")
        gap_columns(self.table)
        self.table.setRootIsDecorated(False)
        self.table.setColumnCount(2)
        self.table.itemActivated.connect(self._open)
        outer.addWidget(self.table, 1)
        shell.refresh_hooks.append(self.refresh)

    def refresh(self):
        from ...shell import recent_projects
        self.first_run.refresh()
        self.title.setText(ui_text("start.title"))
        self.open_button.setText(ui_text("start.open"))
        self.sample_button.setText(ui_text("start.sample"))
        self.new_button.setText(ui_text("cmd.new"))
        self.table.setHeaderLabels([ui_text("start.col.project"), ui_text("start.col.folder")])
        self.table.clear()
        paths = recent_projects()
        for path in paths:
            item = Qt.QTreeWidgetItem([path.stem, str(path.parent)])
            item.setIcon(0, theme.icon("folder", "text2", 16))
            item.setData(0, QtCore.Qt.UserRole, str(path))
            self.table.addTopLevelItem(item)
        if not paths:
            self.table.addTopLevelItem(Qt.QTreeWidgetItem([ui_text("start.empty"), ""]))
        self.table.resizeColumnToContents(0)

    def _open(self, item):
        path = item.data(0, QtCore.Qt.UserRole)
        if not path:
            return
        path = Path(path)
        if path.suffix.lower() in (".fmill", ".json"):
            self.shell.guard(lambda: self.shell.actions.open_project(path))
        else:
            self.shell.guard(lambda: App.openDocument(str(path)))
        self.shell.set_stage("design")


class FirstRun(Qt.QFrame):
    """First run asks only for language, units and navigation, in place on the Start page (no modal dialog)."""

    def __init__(self, shell):
        super().__init__(objectName="FMCard")
        self.shell = shell
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(10)
        self.title = label("", "title")
        self.body = label("", "sub", wrap=True)
        layout.addWidget(self.title)
        layout.addWidget(self.body)
        from .widgets import Segmented
        from ...desktop_locale import LANGUAGES
        self.language = Segmented([(code, name) for code, name in LANGUAGES.items()], None)
        self.language.setObjectName("FMFirstRunLanguage")
        self.language.changed.connect(self._language)
        self.units = Segmented([(u, u) for u in ("mm", "cm", "in")], shell.prefs.units)
        self.units.setObjectName("FMFirstRunUnits")
        self.units.changed.connect(lambda u: shell.set_units(u))
        from ..state import NAVIGATION
        self.navigation = Segmented([(n, "") for n in NAVIGATION], shell.prefs.navigation)
        self.navigation.setObjectName("FMFirstRunNavigation")
        self.navigation.changed.connect(lambda n: shell.set_navigation(n))
        grid = Qt.QGridLayout()
        grid.setHorizontalSpacing(12)
        self.captions = [label("", "sub") for _ in range(3)]
        for row, (caption, widget) in enumerate(zip(self.captions, (self.language, self.units, self.navigation))):
            grid.addWidget(caption, row, 0)
            grid.addWidget(widget, row, 1)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)
        self.done = button("", primary=True, callback=self._finish)
        self.done.setObjectName("FMFirstRunDone")
        row = Qt.QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.done)
        layout.addLayout(row)

    def refresh(self):
        import FreeCADGui as Gui
        prefs = self.shell.prefs
        self.setVisible(not prefs.first_run_done)
        self.title.setText(ui_text("first.title"))
        self.body.setText(ui_text("first.body"))
        for caption, key in zip(self.captions, ("cmd.language", "cmd.units", "cmd.navigation")):
            caption.setText(ui_text(key))
        self.language.set_current(Gui.getLocale())
        self.units.set_current(prefs.units)
        self.navigation.set_current(prefs.navigation)
        for key in self.navigation.buttons:
            self.navigation.set_text(key, ui_text(f"nav.{key}"))
        self.done.setText(ui_text("first.done"))

    def _language(self, code):
        from ...desktop_locale import set_language
        set_language(code)
        self.shell.actions.locale.refresh()

    def _finish(self):
        self.shell.prefs.first_run_done = True
        self.shell.prefs.save(self.shell.store)
        self.hide()
