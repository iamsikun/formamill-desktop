"""Start (canvas screen 7): the project list with previews, stage, revision, edit time and status; search across
projects and cabinet IDs; New project (empty room, draft from notes or photos, Open SketchUp reference) and a sample
project; details of the selected project; and the first-run card."""
from __future__ import annotations

from pathlib import Path

import FreeCAD as App
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import projects as model
from . import theme
from .start_view import FirstRun
from .widgets import button, clear, gap_columns, label

ROLE = QtCore.Qt.UserRole


def thumbnails_dir():
    import os
    base = os.environ.get("FORMAMILL_PREFERENCES_DIR")
    folder = Path(base) / "thumbnails" if base else Path(App.getUserAppDataDir()) / "FormaMill" / "thumbnails"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save_thumbnail(path):
    """Render the open model into the project's preview (called after a successful save)."""
    import FreeCADGui as Gui
    gui = Gui.ActiveDocument
    view = gui.activeView() if gui else None
    if view is not None and hasattr(view, "saveImage"):
        view.saveImage(str(thumbnails_dir() / model.thumbnail_name(path)), 320, 200, "Current")


class StartPage(Qt.QWidget):
    def __init__(self, shell):
        super().__init__(objectName="FMStart")
        self.shell = shell
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer = Qt.QHBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(20)
        main = Qt.QVBoxLayout()
        main.setSpacing(12)
        head = Qt.QHBoxLayout()
        self.title = label("", "title")
        head.addWidget(self.title)
        head.addStretch(1)
        self.search = Qt.QLineEdit(objectName="FMStartSearch")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(240)
        self.search.textChanged.connect(lambda _t: self._fill())
        head.addWidget(self.search)
        self.open_button = button("", callback=lambda: shell.guard(shell.actions.open_project))
        head.addWidget(self.open_button)
        self.new_button = Qt.QPushButton(objectName="FMNewProject")
        self.new_button.setProperty("primary", True)
        self.new_menu = Qt.QMenu(self.new_button)
        self.new_menu.aboutToShow.connect(self._new_menu)
        self.new_button.setMenu(self.new_menu)
        head.addWidget(self.new_button)
        main.addLayout(head)
        self.first_run = FirstRun(shell)
        main.addWidget(self.first_run)
        self.table = Qt.QTreeWidget(objectName="FMProjects")
        gap_columns(self.table)
        self.table.setRootIsDecorated(False)
        self.table.setColumnCount(6)
        self.table.setIconSize(QtCore.QSize(64, 40))
        self.table.itemActivated.connect(self._open)
        self.table.itemSelectionChanged.connect(self._details)
        main.addWidget(self.table, 1)
        self.example = Qt.QFrame(objectName="FMCard")
        self.example.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        row = Qt.QHBoxLayout(self.example)
        row.setContentsMargins(16, 16, 20, 16)
        row.setSpacing(24)
        image = Qt.QLabel()
        thumb = Path(__file__).parents[2] / "render" / "assets" / "daylight.jpg"
        image.setPixmap(QtGui.QPixmap(str(thumb)).scaledToWidth(320, QtCore.Qt.SmoothTransformation))
        row.addWidget(image)
        copy = Qt.QVBoxLayout()
        self.photo_title = label("", "title")
        self.photo_hint = label("", "sub", wrap=True)
        self.photo_hint.setMaximumWidth(420)
        self.photo_button = button("", primary=True, callback=lambda: shell.guard(shell.actions.render_example))
        self.photo_button.setObjectName("FMRenderExample")
        copy.addStretch()
        copy.addWidget(self.photo_title)
        copy.addWidget(self.photo_hint)
        copy.addSpacing(10)
        copy.addWidget(self.photo_button, 0, QtCore.Qt.AlignLeft)
        copy.addStretch()
        row.addLayout(copy)
        row.addStretch()
        main.addWidget(self.example)
        self.empty = label("", "hint", wrap=True)
        main.addWidget(self.empty, 1, QtCore.Qt.AlignTop)
        sample = Qt.QHBoxLayout()
        self.sample_button = button("", link=True, callback=lambda: shell.guard(lambda: shell.actions.new("sample")))
        self.sample_hint = label("", "hint")
        sample.addWidget(self.sample_button)
        sample.addWidget(self.sample_hint)
        sample.addStretch(1)
        self.photo_link = button("", link=True, callback=lambda: shell.guard(shell.actions.render_example))
        sample.addWidget(self.photo_link)
        main.addLayout(sample)
        outer.addLayout(main, 3)
        self.side = Qt.QFrame(objectName="FMCard")
        self.side.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.side.setFixedWidth(280)
        self.side_layout = Qt.QVBoxLayout(self.side)
        self.side_layout.setContentsMargins(16, 14, 16, 14)
        outer.addWidget(self.side, 0, QtCore.Qt.AlignTop)
        self.rows = []
        shell.refresh_hooks.append(self.refresh)

    def refresh(self):
        if self.shell.stage != "start":
            return
        from ...shell import recent_projects
        self.title.setText(ui_text("start.title"))
        self.search.setPlaceholderText(ui_text("start.search"))
        self.open_button.setText(ui_text("start.open"))
        self.new_button.setText(ui_text("start.new.title"))
        self.sample_button.setText(ui_text("start.sample"))
        self.sample_hint.setText(ui_text("start.sample.hint"))
        self.photo_button.setText(ui_text("start.photo"))
        self.photo_link.setText(ui_text("start.photo"))
        self.photo_title.setText(ui_text("start.photo.title"))
        self.photo_hint.setText(ui_text("start.photo.hint"))
        self.empty.setText(ui_text("start.empty"))
        self.first_run.refresh()
        stages = self.shell.prefs.layouts.get("project_stages", {})
        self.rows = model.rows(recent_projects(), language_code(), stages=stages, thumbnails=thumbnails_dir())
        self._fill()

    def _fill(self):
        show_example = not self.rows and not self.search.text()
        self.example.setVisible(show_example)
        self.empty.setVisible(show_example)
        self.photo_link.setVisible(not show_example)
        self.table.setVisible(not show_example)
        self.table.clear()
        self.table.setHeaderLabels([""] + [ui_text(k) for k in ("start.col.project", "start.col.stage",
                                                                "start.col.revision", "start.col.edited", "start.col.status")])
        rows = model.search(self.rows, self.search.text())
        for row in rows:
            item = Qt.QTreeWidgetItem(["", row["label"], row["stage"], row["revision"], row["edited"], row["status"]])
            item.setToolTip(1, row["path"])
            if row["thumbnail"]:
                item.setIcon(0, QtGui.QIcon(row["thumbnail"]))
            else:
                item.setIcon(0, theme.icon("view3d", "text3", 40))
            item.setForeground(5, theme.color({"warn": "warn", "err": "err", "ok": "ok"}[row["tone"]]))
            item.setFont(1, theme.ui_font(13, 600))
            item.setData(0, ROLE, row)
            item.setSizeHint(0, QtCore.QSize(0, 48))
            self.table.addTopLevelItem(item)
        if not rows:
            self.table.addTopLevelItem(Qt.QTreeWidgetItem(["", ui_text("start.empty"), "", "", "", ""]))
        self.table.setColumnWidth(0, 76)
        for column in range(1, 6):
            self.table.resizeColumnToContents(column)
        if rows:
            self.table.setCurrentItem(self.table.topLevelItem(0))
        self._details()

    def _details(self):
        clear(self.side_layout)
        item = self.table.currentItem()
        row = item.data(0, ROLE) if item else None
        if not row:
            self.side.hide()
            return
        self.side.show()
        if row["thumbnail"]:
            preview = Qt.QLabel()
            preview.setPixmap(QtGui.QPixmap(row["thumbnail"]).scaledToWidth(268, QtCore.Qt.SmoothTransformation))
            self.side_layout.addWidget(preview)
        self.side_layout.addWidget(label(row["label"], "title", wrap=True))
        if row.get("room"):
            self.side_layout.addWidget(label(row["room"], "sub"))
        if row.get("cabinets") is not None:
            self.side_layout.addWidget(label(ui_text("start.details.cabinets", n=len(row["cabinets"]),
                                                     boards=row.get("boards", 0)), "sub"))
        self.side_layout.addWidget(label(f"{ui_text('start.col.revision')} {row['revision']} · {row['edited']}", "sub"))
        self.side_layout.addWidget(label(row["status"], None, {"warn": "warn", "err": "err", "ok": "ok"}[row["tone"]]))
        self.side_layout.addWidget(label(ui_text("start.details.file"), "section"))
        self.side_layout.addWidget(label(row["path"], "mono", wrap=True, selectable=True))
        line = Qt.QHBoxLayout()
        open_button = button(ui_text("start.open_selected"), primary=True, callback=lambda: self._open(item))
        open_button.setObjectName("FMStartOpen")
        show = button(ui_text("start.show_file"), callback=lambda: QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(str(Path(row["path"]).parent))))
        line.addWidget(open_button)
        line.addWidget(show)
        line.addStretch(1)
        self.side_layout.addLayout(line)
        self.side_layout.addStretch(1)

    def _new_menu(self):
        menu = self.new_menu
        menu.clear()
        s = self.shell
        menu.addAction(ui_text("start.new.empty")).triggered.connect(lambda: s.guard(lambda: s.actions.new("blank")))
        if s._assistant_config() is not None:
            menu.addAction(ui_text("start.new.draft")).triggered.connect(lambda: s.guard(self.draft))
        menu.addAction(ui_text("start.new.skp")).triggered.connect(lambda: s.guard(s.actions.import_reference))
        menu.addAction(ui_text("start.new.skp_photos")).triggered.connect(lambda: s.guard(s.actions.skp_photos))
        menu.addAction(ui_text("start.new.dxf")).triggered.connect(lambda: s.guard(s.actions.import_dxf))
        menu.addAction(ui_text("start.new.skp_panels")).triggered.connect(lambda: s.guard(s.actions.skp_panels))
        # Room templates need the catalogue of W9; the entry stays hidden until it exists (no disabled promises).

    def draft(self):
        """Draft from notes: a new empty project, then the brief drafted by the configured model (fields stay
        editable in the Inspector; nothing is applied to the furniture)."""
        s = self.shell
        text_value, ok = Qt.QInputDialog.getMultiLineText(s.window, ui_text("start.new.draft"), ui_text("brief.notes"))
        if not ok or not text_value.strip():
            return
        s.actions.new("blank")
        s.palette.open(ask=True, text=text_value)

    def _open(self, item):
        row = item.data(0, ROLE) if item else None
        if not row:
            return
        path = Path(row["path"])
        if path.suffix.lower() in (".fmill", ".json"):
            self.shell.guard(lambda: self.shell.actions.open_project(path))
        else:
            self.shell.guard(lambda: App.openDocument(str(path)))
        self.shell.set_stage("design")
