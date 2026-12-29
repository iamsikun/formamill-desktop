"""Make and Quote stages (canvas screen 6): job scope and stock on the left; the cut list grouped by material and the
sheets at scale in the middle; the reference job panel with its output entries on the right. Quote shows the quote
with its rate table. Outputs run through the service's revision-bound output tasks."""
from __future__ import annotations

from pathlib import Path

import FreeCAD as App
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from ..units import format_length
from ...nesting import REFERENCE
from .. import make as model
from . import production_view, theme
from .widgets import show_all, LengthField, Section, Segmented, button, chip, clear, label

ROLE = QtCore.Qt.UserRole


class SheetView(Qt.QWidget):
    """One sheet drawn at scale with part IDs; the found part is highlighted."""

    def __init__(self, drawing, units="mm", parent=None):
        super().__init__(parent)
        self.drawing = drawing
        self.size_text = " × ".join(format_length(v, units) for v in drawing["size"]) + " " + ui_text(f"unit.{units}")
        self.highlight = None
        self.setMinimumHeight(150)
        self.setAccessibleName(drawing["stock_id"])

    def sizeHint(self):
        return QtCore.QSize(420, 220)

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        w_um, h_um = self.drawing["size"]
        area = self.rect().adjusted(4, 18, -4, -4)
        scale = min(area.width() / w_um, area.height() / h_um)
        origin = QtCore.QPointF(area.left(), area.top())
        p.setPen(theme.color("text2"))
        p.setFont(theme.ui_font(11, 600))
        p.drawText(QtCore.QPointF(area.left(), 13), f"{self.drawing['stock_id']} · {self.size_text} · {self.drawing['usage']}%")
        sheet = QtCore.QRectF(origin, QtCore.QSizeF(w_um * scale, h_um * scale))
        p.fillRect(sheet, theme.color("panel2"))
        p.setPen(QtGui.QPen(theme.color("line2"), 1))
        p.drawRect(sheet)
        p.setFont(theme.ui_font(9))

        def place(x, y, w, h):
            return QtCore.QRectF(origin.x() + x * scale, origin.y() + (h_um - y - h) * scale, w * scale, h * scale)
        p.setPen(QtGui.QPen(theme.color("text3"), 1, QtCore.Qt.DashLine))
        for rect in self.drawing.get("offcuts", []):
            p.drawRect(place(*rect))
        for part in self.drawing["parts"]:
            x, y, w, h = part["rect"]
            rect = place(x, y, w, h)
            found = part["part_id"] == self.highlight
            p.fillRect(rect, theme.color("sel_tint" if found else "field"))
            p.setPen(QtGui.QPen(theme.color("sel" if found else "line2"), 2 if found else 1))
            p.drawRect(rect)
            if rect.width() > 30 and rect.height() > 12:
                p.setPen(theme.color("sel" if found else "text2"))
                p.drawText(rect.adjusted(2, 1, -2, -1), QtCore.Qt.AlignCenter | QtCore.Qt.TextWordWrap,
                           p.fontMetrics().elidedText(part["part_id"], QtCore.Qt.ElideMiddle, int(rect.width() - 4)))
        p.end()


class LayoutTask(QtCore.QThread):
    """The reference nesting of one revision, off the interface thread (it grows faster than linearly with parts)."""
    done = QtCore.Signal(str, object)

    def __init__(self, parent, revision, project, compiled):
        super().__init__(parent)
        self.revision, self.project, self.compiled = revision, project, compiled

    def run(self):
        try:
            layout = model.layout_for(self.project, self.compiled)
        except Exception:
            layout = {"sheets": [], "unplaced": []}
        self.done.emit(self.revision, layout)


class LayoutProcess(QtCore.QObject):
    """The nesting in the worker process: no contention with the interface, and killed cleanly on quit or when the
    revision changes."""
    done = QtCore.Signal(str, object)

    def __init__(self, parent, revision, project, worker):
        super().__init__(parent)
        import os
        from ...domain import encode
        from ...environment import secret_names
        self.revision = revision
        self.request = encode(project).encode("utf-8")
        self.cancelled = False
        self.process = QtCore.QProcess(self)
        root = str(Path(__file__).resolve().parents[3])
        self.process.setWorkingDirectory(root)
        env = QtCore.QProcessEnvironment.systemEnvironment()
        for key in ("PYTHONHOME", "PYTHONPATH", *secret_names(env.keys())):
            env.remove(key)
        site = os.environ.get("FORMAMILL_SITE")
        env.insert("PYTHONPATH", (site + os.pathsep if site else "") + root)
        self.process.setProcessEnvironment(env)
        self.process.started.connect(self._send)
        self.process.errorOccurred.connect(self._error)
        self.process.finished.connect(self._finished)
        self.worker = worker
        Qt.QApplication.instance().aboutToQuit.connect(self.cancel)

    def start(self):
        self.process.start(self.worker, ["-m", "formamill.ui.layout_worker"])

    def _send(self):
        self.process.write(self.request)
        self.request = None
        self.process.closeWriteChannel()

    def _error(self, error):
        if error == QtCore.QProcess.ProcessError.FailedToStart:
            self._finished(1)  # Qt does not emit finished when the executable never started.

    def _finished(self, code, _status=None):
        import json
        layout = None
        try:
            if code == 0 and not self.cancelled:
                layout = json.loads(bytes(self.process.readAllStandardOutput()))
        except ValueError:
            pass
        if not self.cancelled:
            self.done.emit(self.revision, layout)
        self.deleteLater()

    def cancel(self):
        self.cancelled = True
        try:
            if self.process.state() != QtCore.QProcess.NotRunning:
                self.process.kill()
                self.process.waitForFinished(2000)
        except RuntimeError:
            pass


class MakeController(QtCore.QObject):
    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.found = None
        self.left = MakeLeft(self)
        self.page = MakePage(self)
        self.right = JobPanel(self)
        shell.set_panel("left", "make", self.left)
        shell.set_panel("right", "make", self.right)
        shell.add_page("make", self.page, stage="make")
        self.quote = QuotePage(self)
        shell.add_page("quote", self.quote, stage="quote")
        shell.set_panel("right", "quote", self.right)
        shell.set_panel("left", "quote", self.left)
        self.timer = QtCore.QTimer(self, interval=1000)
        self.timer.timeout.connect(self._poll_outputs)
        self._output_states = None
        self.layouts = {}             # revision -> nesting layout
        self.task = None
        shell.refresh_hooks.append(self.refresh)
        shell.make = self

    def layout(self):
        """The current revision's layout, or None while it is being calculated (and start that calculation)."""
        ctx = self.shell.context
        compiled = ctx.compiled()
        if compiled is None:
            return None
        revision = compiled["revision"]
        if revision in self.layouts:
            return self.layouts[revision]
        if self.task is None or self.task.revision != revision:
            self._cancel_task()
            try:
                self.task = LayoutProcess(self, revision, ctx.project(), self.shell.actions._worker())
            except ValueError:            # no worker interpreter (a stock FreeCAD without the venv)
                self._thread_layout(revision, ctx, compiled)
                return None
            self.task.done.connect(self._layout_ready)
            self.task.start()
        return None

    def _thread_layout(self, revision, ctx, compiled):
        self.task = LayoutTask(self, revision, ctx.project(), compiled)
        self.task.finished.connect(self.task.deleteLater)
        self.task.done.connect(self._layout_ready)
        self.task.start()

    def _cancel_task(self):
        task, self.task = self.task, None
        if isinstance(task, LayoutProcess):
            task.cancel()

    def _layout_ready(self, revision, layout):
        if self.task is not self.sender():
            return
        self.task = None
        if layout is None:
            ctx = self.shell.context
            compiled = ctx.compiled()
            if compiled and compiled["revision"] == revision:
                self._thread_layout(revision, ctx, compiled)
            return
        self.layouts[revision] = layout
        if len(self.layouts) > 4:
            del self.layouts[next(iter(self.layouts))]
        self.refresh()

    def cut_list(self):
        ctx = self.shell.context
        from ...desktop_locale import language_code as lang
        layout = self.layout()
        return model.cut_list(ctx.project(), ctx.compiled(), lang(), self.shell.prefs.units, layout=layout, compute=False)

    @property
    def outputs(self):
        dock = self.shell.actions.assistant_dock
        return dock.service.outputs if dock else None

    def refresh(self):
        if self.shell.stage not in ("make", "quote"):
            self.timer.stop()
            return
        if not self.timer.isActive():
            self.timer.start()
        data = self.cut_list() if self.shell.context.compiled() is not None else None
        self.left.refresh(data)
        self.right.refresh()
        if self.shell.stage == "make":
            self.page.refresh(data)
        else:
            self.quote.refresh()

    def _poll_outputs(self):
        if self.outputs is None or self.shell.stage not in ("make", "quote"):
            return
        states = tuple((k, t["state"]) for k, t in self.outputs.tasks.items() if not t.get("temporary"))
        if states != self._output_states:
            self._output_states = states
            self.right.refresh()

    def find(self, part_id):
        """Find a part on its sheet and in the model."""
        self.found = part_id
        self.page.show_sheet_of(part_id)
        iid = part_id.split("/", 1)[0]
        self.shell.context.enter(iid)
        self.shell.context.select([], boards=[part_id])

    def start(self, action, entry=None):
        dock = self.shell.actions.assistant_dock
        service = dock.service
        binding = service.bind(service.host.active())
        if action == "render":
            from .render_view import show_studio
            previous = self.outputs.tasks[entry["operation"]] if entry and entry.get("settings") else None
            return show_studio(self.shell.window, service, binding, previous and previous["settings"], previous=previous)
        result = service.invoke(action, binding)
        if not result["ok"]:
            raise ValueError(result["error"]["message"])
        self.right.refresh()
        return result["data"]

    def retry(self, entry):
        self.start(entry["action"], entry)

    def cancel(self, entry):
        self.shell.actions.assistant_dock.service.invoke("cancel", {"operation": entry["operation"]})

    def open_folder(self, entry):
        path = Path(entry["destination"])
        if entry["action"] == "render":
            path /= "render"
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))


class MakeLeft(Qt.QScrollArea):
    def __init__(self, c):
        super().__init__()
        self.c = c
        self.setWidgetResizable(True)
        self.body = Qt.QWidget(objectName="FMPanel")
        self.body.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.body.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Preferred)
        self.layout_ = Qt.QVBoxLayout(self.body)
        self.layout_.setContentsMargins(0, 0, 0, 10)
        self.layout_.setSpacing(0)
        self.setWidget(self.body)

    def refresh(self, data=None):
        clear(self.layout_)
        shell = self.c.shell
        p = shell.context.project()
        if p is None:
            return
        compiled = shell.context.compiled()
        scope = p.get("manufacturing_scope")
        section = Section(ui_text("make.scope"), ui_text("make.scope.sum", n=len(scope or []), total=len(p["instances"])))
        counts = {}
        for row in compiled["parts"]:
            counts[row["module_id"]] = counts.get(row["module_id"], 0) + row["quantity"]
        checks = {}
        for iid in sorted(p["instances"]):
            check = Qt.QCheckBox(f"{iid}   {counts.get(iid, 0)}")
            check.setObjectName(f"FMJobScope_{iid}")
            check.setChecked(scope is not None and iid in scope)
            checks[iid] = check
            section.body.addWidget(check)
        apply_button = button(ui_text("scope.apply"))
        apply_button.setObjectName("FMJobScopeApply")
        apply_button.clicked.connect(lambda: shell.inspector._scope(p, sorted(i for i, c in checks.items() if c.isChecked())))
        section.body.addWidget(apply_button)
        section.body.addWidget(label(ui_text("scope.cut.hint"), "hint", wrap=True))
        self.layout_.addWidget(section)
        stock = Section(ui_text("make.stock"))
        profile = p.get("stock_profile", REFERENCE)
        grid = Qt.QGridLayout()
        for i, key in enumerate(("width", "height", "kerf", "trim")):
            caption = {"width": "X", "height": "Y", "kerf": ui_text("stock.kerf"), "trim": ui_text("stock.trim")}[key]
            field = LengthField(caption, profile[key], shell.prefs.units, show_unit=False)
            field.committed.connect(lambda v, key=key: shell.inspector._stock(p, key, v))
            grid.addWidget(field, i // 2, i % 2)
        stock.body.addLayout(grid)
        stock.body.addWidget(label(ui_text("make.stock.hint"), "hint", wrap=True))
        if own := model.own_sheets(compiled, language_code(), shell.prefs.units):
            stock.body.addWidget(label(own, "hint", wrap=True))
        self.layout_.addWidget(stock)
        if data is None:
            data = self.c.cut_list()
        for part in production_view.make_sections(self.c, p, compiled, None if data["pending"] else data["layout"]):
            self.layout_.addWidget(part)
        materials = Section(ui_text("make.materials"))
        if data["pending"]:
            materials.body.addWidget(label(ui_text("cut.calculating"), "hint"))
        for name, count in model.materials_summary(data["layout"], language_code(), shell.prefs.units):
            materials.row(name, label(count, "sub"))
        self.layout_.addWidget(materials)
        self.layout_.addStretch(1)
        show_all(self.layout_)


class MakePage(Qt.QWidget):
    def __init__(self, c):
        super().__init__(objectName="FMStage")
        self.c = c
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        top = Qt.QHBoxLayout()
        self.tabs = Segmented([("cut", ""), ("sheets", ""), ("router", "")], "cut")
        self.tabs.setObjectName("FMMakeTabs")
        self.tabs.changed.connect(self._tab)
        top.addWidget(self.tabs)
        top.addStretch(1)
        self.summary = label("", "sub")
        top.addWidget(self.summary)
        layout.addLayout(top)
        self.stack = Qt.QStackedWidget()
        self.table = Qt.QTreeWidget(objectName="FMCutList")
        self.table.setRootIsDecorated(True)
        self.table.setUniformRowHeights(True)
        self.table.setColumnCount(9)
        self.table.itemClicked.connect(self._clicked)
        self.stack.addWidget(self.table)
        self.sheets = Qt.QScrollArea()
        self.sheets.setWidgetResizable(True)
        self.sheets_body = Qt.QWidget(objectName="FMStage")
        self.sheets_grid = Qt.QGridLayout(self.sheets_body)
        self.sheets.setWidget(self.sheets_body)
        self.stack.addWidget(self.sheets)
        self.router = production_view.RouterPage()
        self.stack.addWidget(self.router)
        layout.addWidget(self.stack, 1)
        self.find_hint = label("", "hint")
        layout.addWidget(self.find_hint)
        self.views = []
        self.sheets_built = None
        self.layout_data = None

    def _tab(self, key):
        self.stack.setCurrentIndex(("cut", "sheets", "router").index(key))
        if key == "sheets":
            self._build_sheets()
        elif key == "router":
            self._build_router()

    def _build_router(self):
        p = self.c.shell.context.project()
        self.router.show_layout(self.layout_data, p is not None and "router_profile" in p, self.c.found, self.c.shell.prefs.units)

    def refresh(self, data=None):
        shell = self.c.shell
        p = shell.context.project()
        if p is None:
            return
        lang = language_code()
        for key in self.tabs.buttons:
            self.tabs.set_text(key, ui_text("prod.router.tab" if key == "router" else f"make.tab.{key}"))
        if data is None:
            data = self.c.cut_list()
        self.summary.setText(data["title"])
        self.table.setUpdatesEnabled(False)
        self.table.clear()
        cols = ["part", "board", "length", "width", "qty", "edges", "holes", "sheet", "status"]
        self.table.setHeaderLabels([ui_text(f"cut.col.{c}") for c in cols])
        for group in data["groups"]:
            head = Qt.QTreeWidgetItem([group["label"], group["summary"]] + [""] * 7)
            head.setFont(0, theme.ui_font(12, 600))
            self.table.addTopLevelItem(head)
            for row in group["rows"]:
                item = Qt.QTreeWidgetItem([row["part_id"], row["board"], row["length"], row["width"], str(row["qty"]),
                                           row["edges"], str(row["holes"]), row["sheet"], row["status"]])
                item.setFont(0, theme.ui_font(11.5, mono=True))
                item.setForeground(8, theme.color({"ok": "ok", "warn": "warn", "err": "err", "muted": "text3"}[row["tone"]]))
                item.setData(0, ROLE, row["part_id"])
                for col in (2, 3, 4, 6):
                    item.setTextAlignment(col, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                head.addChild(item)
            head.setExpanded(True)
        # Column widths from the widest text in each column, measured once: resizeColumnToContents scans every row
        # for every column (seconds on 2,200 parts).
        fm = self.table.fontMetrics()
        mono = QtGui.QFontMetrics(theme.ui_font(11.5, mono=True))
        heads = [self.table.headerItem().text(i) for i in range(9)]
        rows = [r for g in data["groups"] for r in g["rows"]]
        keys = ["part_id", "board", "length", "width", "qty", "edges", "holes", "sheet", "status"]
        for i, key in enumerate(keys):
            longest = max((str(r[key]) for r in rows), key=len, default="")
            metrics = mono if key == "part_id" else fm
            width = max(metrics.horizontalAdvance(longest) + 28, fm.horizontalAdvance(heads[i]) + 24)
            if i == 0:
                width += self.table.indentation() * 2      # parts sit two levels deep under their group
            if i in (0, 1):      # group rows put the material in Part and their summary in Board
                bold = QtGui.QFontMetrics(theme.ui_font(12, 600))
                width = max(width, max((bold.horizontalAdvance(g["label" if i == 0 else "summary"]) + 28
                                        for g in data["groups"]), default=0))
            self.table.setColumnWidth(i, width)
        self.table.setUpdatesEnabled(True)
        # Sheets are drawn when the Sheets tab is opened (or a part is found): 216 drawings take seconds.
        self.layout_data = data["layout"]
        if self.stack.currentIndex() == 1:
            self._build_sheets()
        elif self.stack.currentIndex() == 2:
            self._build_router()
        self.find_hint.setText(ui_text("make.find"))

    def _build_sheets(self):
        layout = getattr(self, "layout_data", None)
        units = self.c.shell.prefs.units
        if layout is None or (self.sheets_built is layout and self.sheets_units == units):
            return
        from .widgets import clear as clear_layout
        clear_layout(self.sheets_grid)
        self.views = []
        for i, sheet in enumerate(layout["sheets"]):
            view = SheetView(model.sheet_drawing(sheet), units)
            view.highlight = self.c.found
            self.sheets_grid.addWidget(view, i // 2, i % 2)
            view.show()
            self.views.append(view)
        self.sheets_built, self.sheets_units = layout, units

    def _clicked(self, item, _col):
        part = item.data(0, ROLE)
        if part:
            self.c.find(part)

    def show_sheet_of(self, part_id):
        self._build_sheets()
        for view in [*self.views, *self.router.views]:
            view.highlight = part_id
            view.update()


class JobPanel(Qt.QScrollArea):
    def __init__(self, c):
        super().__init__()
        self.c = c
        self.setObjectName("FMJobPanel")
        self.setWidgetResizable(True)
        self.body = Qt.QWidget(objectName="FMPanel")
        self.body.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.body.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Preferred)
        self.layout_ = Qt.QVBoxLayout(self.body)
        self.layout_.setContentsMargins(0, 0, 0, 10)
        self.layout_.setSpacing(0)
        self.setWidget(self.body)

    def refresh(self):
        clear(self.layout_)
        shell = self.c.shell
        p = shell.context.project()
        if p is None:
            return
        compiled = shell.context.compiled()
        revision = compiled["revision"]
        head = Qt.QWidget()
        box = Qt.QVBoxLayout(head)
        box.setContentsMargins(14, 12, 14, 10)
        box.addWidget(label(ui_text("make.job"), "title"))
        box.addWidget(label(ui_text("make.revision", rev=revision[:6]), "sub"))
        self.layout_.addWidget(head)
        missing = sum(1 for r in compiled["parts"] if (r.get("completeness") or {}).get("edges") == "undefined")
        notice = Section(ui_text("make.reference"))
        notice.title.setProperty("tone", "warn")
        notice.body.addWidget(label(ui_text("make.reference.body", missing=ui_text("make.missing", n=missing) if missing else ""),
                                    "sub", wrap=True))
        self.layout_.addWidget(notice)
        actions = Section()
        actions.title.hide()
        export = button(ui_text("make.export"), primary=True, callback=lambda: shell.guard(lambda: self.c.start("export_job")))
        export.setObjectName("FMExport")
        exchange = button(ui_text("make.dxf"), callback=lambda: shell.guard(shell.actions.exchange_dxf))
        exchange.setObjectName("FMExchangeDXF")
        render = button(ui_text("make.render"), callback=lambda: shell.guard(lambda: self.c.start("render")))
        render.setObjectName("FMRender")
        for b in (export, exchange, render):
            b.setMinimumHeight(b.sizeHint().height())
            actions.body.addWidget(b)
        actions.body.addWidget(label(ui_text("make.stamp", rev=revision[:6]), "hint", wrap=True))
        self.layout_.addWidget(actions)
        outputs = Section(ui_text("make.outputs"))
        tasks = [t for t in (self.c.outputs.tasks.values() if self.c.outputs else [])
                 if t.get("project", p["id"]) == p["id"] and not t.get("temporary")]
        entries = model.output_entries(tasks, revision, language_code())
        if not entries:
            outputs.body.addWidget(label(ui_text("make.no_outputs"), "hint"))
        for entry in entries[:8]:
            row = Qt.QVBoxLayout()
            line = Qt.QHBoxLayout()
            line.addWidget(label(entry["line"], "sub", wrap=True), 1)
            line.addWidget(label(entry["state_label"], None, entry["tone"]))
            row.addLayout(line)
            buttons = Qt.QHBoxLayout()
            if entry["can_open"]:
                if entry.get("settings") and not entry["older"]:
                    buttons.addWidget(button(ui_text("out.view"), link=True,
                                              callback=lambda e=entry: shell.guard(lambda: self.c.start("render", e))))
                buttons.addWidget(button(ui_text("out.open"), link=True, callback=lambda e=entry: self.c.open_folder(e)))
            if entry["can_retry"]:
                buttons.addWidget(button(ui_text("out.retry"), link=True, callback=lambda e=entry: shell.guard(lambda: self.c.retry(e))))
            if entry["can_cancel"]:
                buttons.addWidget(button(ui_text("out.cancel"), link=True, callback=lambda e=entry: self.c.cancel(e)))
            buttons.addStretch(1)
            row.addLayout(buttons)
            outputs.body.addLayout(row)
        self.layout_.addWidget(outputs)
        self.layout_.addStretch(1)
        show_all(self.layout_)


class QuotePage(Qt.QWidget):
    def __init__(self, c):
        super().__init__(objectName="FMStage")
        self.c = c
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        self.title = label("", "title")
        layout.addWidget(self.title)
        row = Qt.QHBoxLayout()
        self.subtotal = label("", "title", wrap=True)
        self.subtotal.setObjectName("FMQuoteSubtotal")
        self.unpriced = label("", None, "warn")
        self.excluded = label("", "sub")
        row.addWidget(self.subtotal)
        row.addSpacing(16)
        row.addWidget(self.unpriced)
        row.addSpacing(16)
        row.addWidget(self.excluded)
        row.addStretch(1)
        layout.addLayout(row)
        self.table = Qt.QTableWidget(objectName="FMRates")
        self.table.setColumnCount(5)
        self.table.verticalHeader().hide()
        self.table.itemChanged.connect(self._edited)
        layout.addWidget(self.table, 1)
        self.hint = label("", "hint", wrap=True)
        layout.addWidget(self.hint)
        self._filling = False
        self.lines = []

    def refresh(self):
        shell = self.c.shell
        p = shell.context.project()
        if p is None:
            return
        view = model.quote_view(p, shell.context.compiled(), language_code())
        self.title.setText(ui_text("quote.title"))
        self.subtotal.setText(f"{ui_text('quote.subtotal')}: {view['currency']} {view['subtotal']}")
        self.unpriced.setText(view["unpriced_text"])
        self.excluded.setText(view["excluded_text"])
        self.hint.setText(ui_text("quote.rates.hint") + " " + ui_text("quote.assumption"))
        self._filling = True
        self.lines = view["lines"]
        self.table.setRowCount(len(view["lines"]))
        self.table.setHorizontalHeaderLabels([ui_text(f"quote.col.{c}") for c in ("item", "qty", "unit", "rate", "amount")])
        for i, line in enumerate(view["lines"]):
            for j, value in enumerate((line["label"], line["quantity"], line["unit"], line["rate"], line["amount"])):
                cell = Qt.QTableWidgetItem(str(value))
                if j != 3:
                    cell.setFlags(cell.flags() & ~QtCore.Qt.ItemIsEditable)
                if j == 4 and not line["priced"]:
                    cell.setForeground(theme.color("warn"))
                if j in (1, 3, 4):
                    cell.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                self.table.setItem(i, j, cell)
        self.table.horizontalHeader().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        self._filling = False

    def _edited(self, item):
        if self._filling or item.column() != 3:
            return
        line = self.lines[item.row()]
        if item.text().strip() == str(line["rate"]):
            return
        shell = self.c.shell
        shell.guard(lambda: shell.apply_commands([model.rates_command(shell.context.project(), line["category"],
                                                                      line["sku"], item.text())],
                                                 "Edit draft PHP rates", desktop=True))
