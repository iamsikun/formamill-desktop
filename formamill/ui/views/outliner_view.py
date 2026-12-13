"""The Outliner tab: room › wall runs › cabinets › boards, with linked-copy and issue markers. Selection syncs both
ways with the model through the shared context."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import outliner as model
from . import theme
from .widgets import Segmented, gap_columns, label

ROLE = QtCore.Qt.UserRole


class OutlinerView(Qt.QWidget):
    def __init__(self, shell):
        super().__init__(objectName="FMPanel")
        self.shell = shell
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        self.filter = Segmented([("cabinets", ""), ("boards", "")], shell.context.filter)
        self.filter.setObjectName("FMSelectionFilter")
        self.filter.changed.connect(shell.context.set_filter)
        layout.addWidget(self.filter)
        self.tree = Qt.QTreeWidget(objectName="FMOutliner")
        gap_columns(self.tree)
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(3)
        self.tree.setSelectionMode(Qt.QAbstractItemView.ExtendedSelection)
        self.tree.setIndentation(14)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, Qt.QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, Qt.QHeaderView.ResizeToContents)
        self.tree.itemSelectionChanged.connect(self._picked)
        self.tree.itemDoubleClicked.connect(self._enter)
        layout.addWidget(self.tree, 1)
        self.summary = label("", "hint")
        layout.addWidget(self.summary)
        self._syncing = False
        self.last_key = None
        shell.refresh_hooks.append(self.refresh)

    def refresh(self):
        ctx = self.shell.context
        p = ctx.project()
        compiled = ctx.compiled() if p else None
        lang = language_code()
        key = ((compiled or {}).get("revision"), lang, theme.current_theme())
        self.filter.set_text("cabinets", ui_text("out.filter.cabinets"))
        self.filter.set_text("boards", ui_text("out.filter.boards"))
        self.filter.set_current(ctx.filter)
        if key != self.last_key:
            self.last_key = key
            self._rebuild(p, compiled, lang)
        self._sync_selection()

    def _rebuild(self, p, compiled, lang):
        self._syncing = True
        self.tree.clear()
        if p is None:
            self.summary.setText(ui_text("no.project"))
            self._syncing = False
            return
        data = model.tree(p, compiled, lang)
        room = Qt.QTreeWidgetItem([data["room"], "", ""])
        room.setIcon(0, theme.icon("room", "text2", 14))
        room.setFlags(QtCore.Qt.ItemIsEnabled)
        room.setToolTip(0, data["room"])
        self.tree.addTopLevelItem(room)
        for group in data["groups"]:
            run = Qt.QTreeWidgetItem([group["label"], group["width"], ""])
            run.setIcon(0, theme.icon("run", "text3", 14))
            run.setToolTip(0, group["label"])         # names elide in the narrow panel; the full name is on hover
            run.setData(0, ROLE, ("run", [c["id"] for c in group["cabinets"]]))
            room.addChild(run)
            for cab in group["cabinets"]:
                issues = str(cab["issues"]) if cab["issues"] else ""
                item = Qt.QTreeWidgetItem([f"{cab['id']}  {cab['label']}", cab["width"], issues])
                item.setIcon(0, theme.icon("link" if cab["linked"] else "cabinet", "prop_ink" if cab["linked"] else "text2", 14))
                full = f"{cab['id']}  {cab['label']}"
                item.setToolTip(0, f"{full} · {cab['linked_tip']}" if cab["linked_tip"] else full)
                if cab["issues"]:
                    item.setIcon(2, theme.icon("warn", "warn", 12))
                    item.setForeground(2, theme.color("warn"))
                item.setForeground(1, theme.color("text3"))
                item.setData(0, ROLE, ("cabinet", cab["id"]))
                run.addChild(item)
                for board in cab["boards"]:
                    child = Qt.QTreeWidgetItem([board["label"], board["size"], ""])
                    child.setForeground(0, theme.color("text2"))
                    child.setForeground(1, theme.color("text3"))
                    child.setData(0, ROLE, ("board", board["id"]))
                    child.setToolTip(0, f"{board['label']} · {board['id']}")
                    item.addChild(child)
            run.setExpanded(True)
        if data["references"]:
            refs = Qt.QTreeWidgetItem([ui_text("out.references"), "", ""])
            refs.setFlags(QtCore.Qt.ItemIsEnabled)
            for name in data["references"]:
                ref = Qt.QTreeWidgetItem([name, "", ""])
                ref.setToolTip(0, name)
                refs.addChild(ref)
            self.tree.addTopLevelItem(refs)
        room.setExpanded(True)
        self.summary.setText(data["summary"])
        self._syncing = False

    def _items(self):
        it = Qt.QTreeWidgetItemIterator(self.tree)
        while it.value():
            yield it.value()
            it += 1

    def _sync_selection(self):
        """Model → Outliner."""
        selection = self.shell.context.selection()
        boards, cabinets = set(selection["boards"]), set(selection["instances"])
        self._syncing = True
        self.tree.clearSelection()
        for item in self._items():
            data = item.data(0, ROLE)
            if not data:
                continue
            kind, value = data
            board_mode = kind == "board" and self.shell.context.board_mode(value.split("/", 1)[0])
            if (kind == "cabinet" and value in cabinets and not any(
                    self.shell.context.board_mode(c) for c in cabinets)) or (board_mode and value in boards):
                item.setSelected(True)
                self.tree.scrollToItem(item)
                if kind == "board":
                    item.parent().setExpanded(True)
        self._syncing = False

    def _picked(self):
        """Outliner → model."""
        if self._syncing:
            return
        cabinets, boards = [], []
        for item in self.tree.selectedItems():
            data = item.data(0, ROLE)
            if not data:
                continue
            kind, value = data
            if kind == "cabinet":
                cabinets.append(value)
            elif kind == "run":
                cabinets.extend(value)
            elif kind == "board":
                boards.append(value)
        self.shell.context.select(cabinets, boards=boards)

    def _enter(self, item, _column):
        data = item.data(0, ROLE)
        if data and data[0] == "cabinet":
            self.shell.context.enter(data[1])
