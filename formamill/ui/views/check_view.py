"""The Check stage (canvas screen 5): issues grouped by code and kind on the left; the model coloured by completeness
with numbered markers; the selected issue's detail and next actions on the right. Selecting an issue isolates its
subjects (others are ghosted); Frame frames them and Back restores the camera."""
from __future__ import annotations

import time

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import issues as model
from .. import viewport as vm
from . import theme
from .widgets import show_all, Section, Segmented, button, chip, clear, gap_columns, label

ROLE = QtCore.Qt.UserRole


class CheckController(QtCore.QObject):
    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.kind = "all"
        self.selected = None          # issue code
        self.camera = None            # camera before framing, for Back
        self.ghosted = {}
        self.last_refresh_ms = None
        self.left = CheckList(self)
        self.right = CheckDetail(self)
        shell.set_panel("left", "check", self.left)
        shell.set_panel("right", "check", self.right)
        shell.refresh_hooks.append(self.refresh)
        shell.stage_hooks.append(self.stage_changed)
        shell.check = self

    def groups(self):
        compiled = self.shell.context.compiled()
        return model.groups(compiled, language_code(), filter_kind=self.kind)

    def refresh(self):
        if self.shell.stage != "check":
            return
        started = time.perf_counter()
        self.left.refresh()
        self.right.refresh()
        self._markers()
        self.last_refresh_ms = (time.perf_counter() - started) * 1000

    def stage_changed(self, stage):
        if stage == "check":
            self.shell.viewport.set_display("completeness")
        else:
            self.unghost()
            self.shell.overlay.clear("markers")
            if self.shell.viewport.display == "completeness":
                self.shell.viewport.set_display("materials")

    def _markers(self):
        overlay = self.shell.overlay
        overlay.clear("markers")
        compiled = self.shell.context.compiled()
        if not compiled:
            return
        counts = {}
        for row in compiled["issues"]:
            iid = row["subject"].split("/", 1)[0]
            counts[iid] = counts.get(iid, 0) + 1
        for iid, n in counts.items():
            box = vm.cabinet_box(compiled, iid)
            if box is None:
                continue
            top = ((box[0][0] + box[1][0]) / 2000, box[0][1] / 1000, box[1][2] / 1000 + 60)
            overlay.marker(top, str(n), role="warn")

    def pick(self, code):
        self.selected = code
        group = next((g for g in self.groups() if g["code"] == code), None)
        if group is None:
            return
        ids = model.subjects_in(self.shell.context.project(), group)
        self.isolate(ids)
        if ids:
            self.shell.context.select(ids)
        self.refresh()

    def isolate(self, ids):
        """Ghost every board outside the issue's subjects (a view-only transparency change)."""
        self.unghost()
        doc = App.ActiveDocument
        if not ids or doc is None:
            return
        for obj in doc.Objects:
            pid = getattr(obj, "PartID", None)
            if pid and pid.split("/", 1)[0] not in ids and obj.ViewObject is not None:
                self.ghosted[(doc.Name, obj.Name)] = obj.ViewObject.Transparency
                obj.ViewObject.Transparency = 85

    def unghost(self):
        for (docname, name), value in self.ghosted.items():
            try:
                obj = App.getDocument(docname).getObject(name)
                if obj is not None and obj.ViewObject is not None:
                    obj.ViewObject.Transparency = value
            except Exception:
                pass
        self.ghosted = {}

    def frame(self):
        view = Gui.ActiveDocument.activeView()
        self.camera = view.getCamera()
        group = next((g for g in self.groups() if g["code"] == self.selected), None)
        ids = model.subjects_in(self.shell.context.project(), group) if group else []
        if ids:
            self.shell.viewport.frame(ids)

    def back(self):
        if self.camera:
            Gui.ActiveDocument.activeView().setCamera(self.camera)
            self.camera = None

    def open_editor(self, group):
        action = model.next_action(group)
        ids = model.subjects_in(self.shell.context.project(), group)
        self.unghost()
        if action == "scope" or action == "stock" or not ids:
            Gui.Selection.clearSelection()
            self.shell.set_stage("design")
            self.shell.inspector.refresh(force=True)
            return
        self.shell.set_stage("design")
        self.shell.context.select(ids[:1])

    def fix(self, group):
        commands = model.fix_commands(self.shell.context.project(), group)
        if commands:
            self.shell.assistant.add_fix(commands, summary=group["label"])


class CheckList(Qt.QWidget):
    def __init__(self, controller):
        super().__init__(objectName="FMPanel")
        self.c = controller
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        self.title = label("", "title")
        self.sub = label("", "hint")
        layout.addWidget(self.title)
        layout.addWidget(self.sub)
        # Five kinds do not fit a 248 px panel as segments; a compact list keeps every label whole.
        self.kinds = Qt.QComboBox(objectName="FMCheckKinds")
        self.kinds.activated.connect(lambda _i: (setattr(self.c, "kind", self.kinds.currentData()), self.c.refresh()))
        layout.addWidget(self.kinds)
        self.tree = Qt.QTreeWidget(objectName="FMCheckList")
        gap_columns(self.tree)
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.header().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, Qt.QHeaderView.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        # Issue names wrap instead of ending in "…": the name is what the reviewer reads.
        self.tree.setWordWrap(True)
        self.tree.setUniformRowHeights(False)
        self.tree.setTextElideMode(QtCore.Qt.ElideNone)
        # Row heights are measured against the column width; re-measure when the stretched column changes width, or
        # rows keep one line and the delegate cuts the wrapped name.
        self.tree.header().sectionResized.connect(lambda *_: self._fit_rows())
        self.tree.itemClicked.connect(self._clicked)
        self.tree.itemDoubleClicked.connect(self._double)
        layout.addWidget(self.tree, 1)
        self.legend = label("", "hint", wrap=True)
        layout.addWidget(self.legend)

    def refresh(self):
        compiled = self.c.shell.context.compiled()
        counts = model.counts(compiled)
        boards = len((compiled or {}).get("parts", []))
        self.title.setText(ui_text("check.title", n=counts["all"]))
        ms = self.c.shell.context.last_compile_ms or 0
        self.sub.setText(ui_text("check.checked", boards=boards, seconds=f"{ms / 1000:.2f}"))
        with QtCore.QSignalBlocker(self.kinds):
            self.kinds.clear()
            for key in ("all", *model.KINDS):
                self.kinds.addItem(ui_text(f"kind.{key}") + f" · {counts[key]}", key)
            self.kinds.setCurrentIndex(max(0, self.kinds.findData(self.c.kind)))
        self.tree.clear()
        groups = self.c.groups()
        for g in groups:
            item = Qt.QTreeWidgetItem([g["label"], g["summary"]])
            icon = {"err": ("stop", "err"), "warn": ("warn", "warn"), "muted": ("info", "text3")}[g["tone"]]
            item.setIcon(0, theme.icon(icon[0], icon[1], 14))
            item.setForeground(1, theme.color("text3"))
            item.setData(0, ROLE, ("group", g["code"]))
            item.setToolTip(0, f"{g['label']} · {g['code']}")
            self.tree.addTopLevelItem(item)
            for s in g["subjects"][:30]:
                child = Qt.QTreeWidgetItem([s["subject"], ui_text("check.boards", n=len(s["roles"])) if s["roles"] else ""])
                child.setData(0, ROLE, ("subject", g["code"], s["subject"]))
                child.setForeground(0, theme.color("text2"))
                item.addChild(child)
            if g["code"] == self.c.selected:
                item.setSelected(True)
                item.setExpanded(True)
        if not groups:
            self.tree.addTopLevelItem(Qt.QTreeWidgetItem([ui_text("check.empty"), ""]))
        self._fit_rows()
        QtCore.QTimer.singleShot(0, self._fit_rows)       # again once the column has its laid-out width
        self.legend.setText(ui_text("check.legend"))

    def _fit_rows(self):
        """Give each issue row the height of its wrapped name at the current column width (Qt's delegate keeps one
        line and cuts the rest)."""
        width = self.tree.columnWidth(0)
        if width <= 0:                    # before the first layout: the viewport less the count column
            width = self.tree.viewport().width() - max(self.tree.columnWidth(1), 90)
        if width <= 40:
            return
        root = self.tree.invisibleRootItem()
        for i in range(root.childCount()):
            item = root.child(i)
            # The stylesheet's font is the view's font; an item's own font() is the application default.
            fm = QtGui.QFontMetrics(item.font(0) if item.data(0, QtCore.Qt.FontRole) is not None else self.tree.font())
            # iconSize() is (-1, -1) when unset; the style's small icon size is what the delegate draws.
            size = self.tree.iconSize().width()
            if size <= 0:
                size = self.tree.style().pixelMetric(Qt.QStyle.PM_SmallIconSize, None, self.tree)
            icon = 0 if item.icon(0).isNull() else size + 6
            space = max(40, width - self.tree.indentation() - icon - 16)     # the style's text margins
            lines = fm.boundingRect(QtCore.QRect(0, 0, space, 10000), int(QtCore.Qt.TextWordWrap), item.text(0)).height()
            # A QSize with a negative width is invalid and Qt would drop it: give the column's width.
            item.setSizeHint(0, QtCore.QSize(width, max(lines, fm.height()) + 14))

    def showEvent(self, event):
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self._fit_rows)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_rows()

    def _clicked(self, item, _col):
        data = item.data(0, ROLE)
        if data:
            self.c.pick(data[1])

    def _double(self, item, _col):
        data = item.data(0, ROLE)
        if data and data[0] == "subject":
            group = next(g for g in self.c.groups() if g["code"] == data[1])
            self.c.open_editor({**group, "cabinets": [data[2].split("/", 1)[0]]})


class CheckDetail(Qt.QScrollArea):
    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.setObjectName("FMCheckDetail")
        self.setWidgetResizable(True)
        self.body = Qt.QWidget(objectName="FMPanel")
        self.body.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.body.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Preferred)
        self.layout_ = Qt.QVBoxLayout(self.body)
        self.layout_.setContentsMargins(0, 0, 0, 12)
        self.layout_.setSpacing(0)
        self.setWidget(self.body)

    def refresh(self):
        clear(self.layout_)
        group = next((g for g in self.c.groups() if g["code"] == self.c.selected), None)
        if group is None:
            pad = label(ui_text("check.select"), "sub", wrap=True)
            pad.setContentsMargins(14, 14, 14, 14)
            self.layout_.addWidget(pad)
            self.layout_.addStretch(1)
            return
        head = Qt.QWidget()
        box = Qt.QVBoxLayout(head)
        box.setContentsMargins(14, 12, 14, 10)
        box.addWidget(label(group["label"], "title", wrap=True))
        box.addWidget(label(", ".join(group["cabinets"]) + " · " + group["summary"], "sub", wrap=True))
        box.addWidget(chip(ui_text(f"kind.{group['kind']}"), {"err": "e", "warn": "w", "muted": "n"}[group["tone"]]))
        self.layout_.addWidget(head)
        explain = Section()
        explain.title.hide()
        explain.body.addWidget(label(group["explain"], "sub", wrap=True))
        self.layout_.addWidget(explain)
        actions = Section(ui_text("check.affected"))
        line = Qt.QHBoxLayout()
        line.addWidget(button(ui_text("check.isolate"), callback=lambda: self.c.pick(group["code"])))
        frame = button(ui_text("check.frame"), callback=self.c.frame)
        frame.setObjectName("FMCheckFrame")
        back = button(ui_text("check.back"), callback=self.c.back)
        back.setObjectName("FMCheckBack")
        back.setEnabled(self.c.camera is not None)
        line.addWidget(frame)
        line.addWidget(back)
        line.addStretch(1)
        actions.body.addLayout(line)
        nxt = model.next_action(group)
        if nxt:
            key = {"scope": "check.open_scope", "stock": "check.open_stock"}.get(nxt, "check.open_editor")
            open_button = button(ui_text(key), primary=True, callback=lambda: self.c.open_editor(group))
            open_button.setObjectName("FMCheckOpenEditor")
            actions.body.addWidget(open_button)
        if group["fix"]:
            actions.body.addWidget(button(ui_text("check.fix"), callback=lambda: self.c.fix(group)))
        elif group["kind"] == "missing":
            actions.body.addSpacing(6)      # clear of the primary button above (its styled height exceeds its hint)
            actions.body.addWidget(label(ui_text("check.no_fix"), "hint", wrap=True))
        if getattr(self.c.shell, "palette", None) and self.c.shell.assistant.config() is not None:
            actions.body.addWidget(button(ui_text("check.ask"), link=True, tone="prop", callback=lambda: self.c.shell.palette.open(
                ask=True, text=f"{group['label']}: {', '.join(group['cabinets'])}")))
        self.layout_.addWidget(actions)
        engineers = Section(ui_text("check.engineers"))
        engineers.row(ui_text("check.code"), label(group["code"], "mono", selectable=True))
        engineers.row(ui_text("check.rules"), label(self.c.shell.context.project()["rules_version"], "mono"))
        show_all(self.layout_)
        self.layout_.addWidget(engineers)
        self.layout_.addStretch(1)
