"""⌘K / Ctrl+K: one box for commands, objects and asking (canvas screen 3). A command always ranks first and Enter on
a command never sends anything to a model."""
from __future__ import annotations

import time

import FreeCADGui as Gui
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import palette as model
from ..outliner import runs
from ..state import assistant_state
from . import theme
from .widgets import key_hint, label

ROLE = QtCore.Qt.UserRole


class Palette(Qt.QDialog):
    def __init__(self, shell):
        super().__init__(shell.window, QtCore.Qt.FramelessWindowHint | QtCore.Qt.Popup)
        self.shell = shell
        self.setObjectName("FMPalette")
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground, False)
        outer = Qt.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Qt.QFrame(objectName="FMPaletteCard")
        card.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer.addWidget(card)
        layout = Qt.QVBoxLayout(card)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.input = Qt.QLineEdit(objectName="FMPaletteInput")
        self.input.textChanged.connect(self._search)
        self.input.installEventFilter(self)
        layout.addWidget(self.input)
        self.chips_row = Qt.QHBoxLayout()
        self.chips_row.setContentsMargins(14, 8, 14, 0)
        self.chips_row.setSpacing(6)
        layout.addLayout(self.chips_row)
        self.list = Qt.QListWidget(objectName="FMPaletteList")
        self.list.itemActivated.connect(self._run)
        self.list.setUniformItemSizes(False)
        layout.addWidget(self.list, 1)
        # The destination (where an ask goes) and the key hints each get a line: side by side they collide.
        foot = Qt.QVBoxLayout()
        foot.setContentsMargins(14, 6, 14, 8)
        foot.setSpacing(2)
        self.destination = label("", "hint", wrap=True)
        self.destination.setObjectName("FMPaletteDestination")
        self.keys = label("", "hint", wrap=True)
        foot.addWidget(self.destination)
        foot.addWidget(self.keys)
        layout.addLayout(foot)
        self.chips = []
        self.removed = set()
        self.rows = []
        self.last_open_ms = None
        self.resize(520, 420)
        action = QtGui.QAction(shell.window)
        action.setObjectName("FMAction_palette")
        action.setShortcut(QtGui.QKeySequence("Ctrl+K"))     # Cmd+K on macOS; UI0 found no conflict
        action.setShortcutContext(QtCore.Qt.ApplicationShortcut)
        action.triggered.connect(lambda: shell.guard(self.open))
        shell.window.addAction(action)
        self.action = action
        shell.palette = self

    # ------------------------------------------------------------------ commands
    def commands(self):
        """(id, label, key hint) for everything the palette can run."""
        s = self.shell
        rows = [(f"stage.{k}", ui_text("pal.go", stage=ui_text(f"stage.{k}")), "") for k in ("design", "check", "quote", "make")]
        keys = QtGui.QKeySequence
        rows += [("cmd.save", ui_text("cmd.save"), key_hint(keys.Save)),
                 ("cmd.save_as", ui_text("cmd.save_as"), key_hint(keys.SaveAs)),
                 ("cmd.save_copy", ui_text("cmd.save_copy"), ""), ("cmd.new", ui_text("cmd.new"), ""),
                 ("cmd.open", ui_text("cmd.open"), ""), ("undo", ui_text("undo"), key_hint(keys.Undo)),
                 ("redo", ui_text("redo"), key_hint(keys.Redo)),
                 ("cmd.reset_workspace", ui_text("cmd.reset_workspace"), ""),
                 ("cmd.engineering", ui_text("cmd.engineering"), ""), ("view.fit", ui_text("view.fit"), "")]
        if getattr(s, "viewport", None):
            from ..viewport import TOOLS
            rows += [(f"tool.{k}", ui_text(f"tool.{k}"), key) for k, key, _ in TOOLS]
            rows += [(f"view.{k}", ui_text(f"view.{k}"), "") for k in ("plan", "elevation", "3d")]
            rows += [(f"display.{k}", ui_text(f"display.{k}"), "") for k in ("materials", "realistic", "completeness")]
        from ..library import TEMPLATES
        rows += [(f"insert.{f}", ui_text("pal.insert", family=ui_text(f"family.{f}")), "") for f in TEMPLATES]
        if (p := s.context.project()) is not None:
            from .. import visuals
            lang = language_code()
            rows += [(f"light.{k}", ui_text("vis.set_light", name=visuals.term(k, lang)), "") for k in visuals.models.LIGHTS]
            rows += [(f"place.{k}", ui_text("vis.place", name=name), "")
                     for kind in ("decor", "appliance") for k, name in visuals.choices(p, kind, lang)]
            rows.append(("cmd.import_model", ui_text("vis.import"), ""))
        for extra in self.extra_commands:
            rows.append(extra())
        return rows

    extra_commands = []

    def run_command(self, cid):
        s = self.shell
        if cid.startswith("stage."):
            s.set_stage(cid.split(".", 1)[1])
        elif cid.startswith("cmd.save"):
            s.saver.save({"cmd.save": "save", "cmd.save_as": "as", "cmd.save_copy": "copy"}[cid])
        elif cid == "cmd.new":
            s.actions.new()
        elif cid == "cmd.open":
            s.actions.open_project()
        elif cid in ("undo", "redo"):
            s.history(cid)
        elif cid == "cmd.reset_workspace":
            s.reset_workspace()
        elif cid == "cmd.engineering":
            s.toggle_engineering()
        elif cid == "view.fit":
            s.viewport.fit_selection()
        elif cid.startswith("tool."):
            s.viewport.set_tool(cid.split(".", 1)[1])
        elif cid.startswith("view."):
            s.viewport.set_view(cid.split(".", 1)[1])
        elif cid.startswith("display."):
            s.viewport.set_display(cid.split(".", 1)[1])
        elif cid.startswith("light."):
            from ..visuals import look_command
            s.apply_commands([look_command(light=cid.split(".", 1)[1])], "Change light")
        elif cid.startswith("place."):
            s.actions.place_item(cid.split(".", 1)[1])
        elif cid == "cmd.import_model":
            s.actions.import_model()
        elif cid.startswith("insert."):
            s.actions.insert_family(cid.split(".", 1)[1])
        else:
            for handler in self.extra_handlers:
                if handler(cid):
                    return

    extra_handlers = []

    # ------------------------------------------------------------------ open and search
    def open(self, *, ask=False, text=""):
        started = time.perf_counter()
        self.removed = set()
        self.input.setPlaceholderText(ui_text("pal.placeholder"))
        self.keys.setText(ui_text("pal.foot"))
        geometry = self.shell.window.geometry()
        self.move(geometry.x() + (geometry.width() - self.width()) // 2, geometry.y() + 72)
        self.input.setText(text)
        self._chips()
        self._search(text)
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()
        self.last_open_ms = (time.perf_counter() - started) * 1000
        if ask and text:
            self.list.setCurrentRow(next((i for i, r in enumerate(self.rows) if r["kind"] == "ask"), 0))

    def _chips(self):
        from .widgets import clear
        clear(self.chips_row)
        ctx = self.shell.context
        p = ctx.project()
        if p is None:
            self.chips = []
            return
        sel = ctx.selection()["instances"]
        run_label = None
        if sel:
            for run in runs(p):
                if sel[0] in run["members"]:
                    from ..outliner import tree
                    labels = [g["label"] for g in tree(p, ctx.compiled(), language_code())["groups"]]
                    run_label = labels[runs(p).index(run)]
        self.chips = model.context_chips(sel, run_label, ctx.revision(), language_code())
        for key, text_value in self.chips:
            if key in self.removed:
                continue
            chip = Qt.QToolButton(objectName="FMIconButton")
            chip.setText(text_value + "  ×")
            chip.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
            chip.setAccessibleName(ui_text("chip.remove", what=text_value))
            chip.clicked.connect(lambda _=False, k=key: (self.removed.add(k), self._chips()))
            self.chips_row.addWidget(chip)
        self.chips_row.addStretch(1)

    def _search(self, query):
        ctx = self.shell.context
        p = ctx.project()
        kind, provider = assistant_state(self.shell._assistant_config())
        self.rows = model.search(query, self.commands(), p, ctx.compiled() if p else None, language_code(),
                                 assistant=kind if p is not None else "off", provider=provider)
        self.list.clear()
        group = None
        for row in self.rows:
            if row["group"] and row["group"] != group:
                group = row["group"]
                header = Qt.QListWidgetItem(group)
                header.setFlags(QtCore.Qt.NoItemFlags)
                header.setForeground(theme.color("text3"))
                header.setFont(theme.ui_font(11.5, 600))
                self.list.addItem(header)
            item = Qt.QListWidgetItem(row["label"] + (f"    {row['hint']}" if row["hint"] else ""))
            item.setData(ROLE, row)
            icon = {"ask": ("ask", "prop_ink"), "setup": ("settings", "text2"), "cabinet": ("cabinet", "text2"),
                    "board": ("board", "text2")}.get(row["kind"], ("search", "text3"))
            item.setIcon(theme.icon(icon[0], icon[1], 16))
            if row["kind"] == "ask":
                item.setForeground(theme.color("prop_ink"))
            self.list.addItem(item)
        first = next((i for i in range(self.list.count()) if self.list.item(i).data(ROLE)), -1)
        self.list.setCurrentRow(first)
        self.destination.setText(model.destination(kind, provider, language_code()) + " · " + ui_text("pal.approval"))
        n = len(self.commands())
        self.keys.setText(ui_text("pal.foot") + "  ·  " + ui_text("pal.count", n=n))

    def eventFilter(self, obj, event):
        if obj is self.input and event.type() == QtCore.QEvent.KeyPress:
            key = event.key()
            if key in (QtCore.Qt.Key_Down, QtCore.Qt.Key_Up):
                step = 1 if key == QtCore.Qt.Key_Down else -1
                row = self.list.currentRow()
                for _ in range(self.list.count()):
                    row = (row + step) % max(1, self.list.count())
                    if self.list.item(row) and self.list.item(row).data(ROLE):
                        self.list.setCurrentRow(row)
                        break
                return True
            if key in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                item = self.list.currentItem()
                if item is not None:
                    self._run(item)
                return True
            if key == QtCore.Qt.Key_Tab:
                ask = next((self.list.item(i) for i in range(self.list.count())
                            if (self.list.item(i).data(ROLE) or {}).get("kind") in ("ask", "setup")), None)
                if ask is not None:
                    self._run(ask)
                return True
            if key == QtCore.Qt.Key_Escape:
                self.hide()
                return True
        return False

    def _run(self, item):
        row = item.data(ROLE)
        if not row:
            return
        self.hide()
        kind = row["kind"]
        if kind == "command":
            self.shell.guard(lambda: self.run_command(row["id"]))
        elif kind == "cabinet":
            self.shell.set_stage("design")
            self.shell.context.select([row["id"]])
        elif kind == "board":
            iid = row["id"].split("/", 1)[0]
            self.shell.set_stage("design")
            self.shell.context.enter(iid)
            self.shell.context.select([], boards=[row["id"]])
        elif kind == "setup":
            self.shell.guard(self.shell.assistant_settings)
        elif kind == "ask":
            chips = [k for k, _ in self.chips if k not in self.removed]
            text_value = self.input.text()
            self.shell.guard(lambda: self.shell.assistant.ask(text_value, chips=chips))
