"""Direct manipulation in the 3D view: the tool rail, view header (3D, Plan, Elevation; Materials, Completeness; Fit
selection), the edit-context breadcrumb, the selection action bar, editable dimension labels, the Measurements box,
and the Move, Push/Pull, Rotate, Tape, Erase, Orbit, Pan and Zoom tools with SketchUp's keys.

Gestures draw box proxies in the overlay while dragging and commit one native transaction on release.
"""
from __future__ import annotations

import weakref

import math

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import tokens
from .. import viewport as vm
from ..outliner import runs
from ..units import format_length, parse
from . import theme
from .widgets import Segmented, label

TEXT_INPUTS = (Qt.QLineEdit, Qt.QPlainTextEdit, Qt.QTextEdit, Qt.QAbstractSpinBox, Qt.QComboBox)


def _view():
    gui = Gui.ActiveDocument
    view = gui.activeView() if gui else None
    return view if view is not None and hasattr(view, "graphicsView") else None


class ViewportController(QtCore.QObject):
    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.tool = "select"
        self._viewer = None          # weak references: see the viewer property
        self._port = None
        self.drag = None
        self.tape_start = None
        self.display = "materials"
        self.saved_colors = {}
        self.label_targets = {}      # field -> screen point (logical) of its dimension label
        self.view_mode = "3d"
        self._build()
        self._shortcuts()
        shell.refresh_hooks.append(self.refresh)
        shell.viewport = self

    # ------------------------------------------------------------------ widgets
    def _build(self):
        self.header = Qt.QFrame(objectName="FMActionBar")
        self.header.setObjectName("FMViewHeader")
        row = Qt.QHBoxLayout(self.header)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(8)
        self.views = Segmented([("3d", ""), ("plan", ""), ("elevation", "")], "3d")
        self.views.changed.connect(lambda v: self.shell.guard(lambda: self.set_view(v)))
        self.display_seg = Segmented([("materials", ""), ("realistic", ""), ("completeness", "")], "materials")
        self.display_seg.changed.connect(lambda d: self.shell.guard(lambda: self.set_display(d)))
        self.breadcrumb = label("", None)
        self.breadcrumb.setProperty("user_data", True)    # room and cabinet names
        self.breadcrumb.setObjectName("FMBreadcrumb")
        self.fit = Qt.QToolButton(objectName="FMIconButton")
        self.fit.clicked.connect(lambda: self.shell.guard(self.fit_selection))
        for w in (self.views, self.display_seg, self.breadcrumb):
            row.addWidget(w)
        row.addWidget(self.fit)
        self.legend = label("", "hint")
        self.legend.setObjectName("FMLegend")
        self.rail = Qt.QFrame(objectName="FMActionBar")
        self.rail.setObjectName("FMToolRail")
        col = Qt.QVBoxLayout(self.rail)
        col.setContentsMargins(4, 4, 4, 4)
        col.setSpacing(2)
        self.tool_buttons = {}
        group = Qt.QButtonGroup(self.rail)
        for key, shortcut, icon_name in vm.TOOLS:
            b = Qt.QToolButton(objectName="FMIconButton")
            b.setCheckable(key not in ("zoom_extents", "library"))
            b.setProperty("icon_name", icon_name)
            b.clicked.connect(lambda _=False, k=key: self.shell.guard(lambda: self.set_tool(k)))
            if b.isCheckable():
                group.addButton(b)
            col.addWidget(b)
            self.tool_buttons[key] = (b, shortcut)
        self.bar = Qt.QFrame(objectName="FMActionBar")
        bar = Qt.QHBoxLayout(self.bar)
        bar.setContentsMargins(6, 3, 6, 3)
        bar.setSpacing(4)
        self.bar_id = label("", None)
        self.bar_id.setObjectName("FMBarId")
        bar.addWidget(self.bar_id)
        self.bar_buttons = {}
        for key in ("resize", "duplicate", "mirror", "ask"):
            b = Qt.QPushButton()
            b.setProperty("link", True)
            b.setObjectName(f"FMBar_{key}")
            b.clicked.connect(lambda _=False, k=key: self.shell.guard(lambda: self.bar_action(k)))
            bar.addWidget(b)
            self.bar_buttons[key] = b
        self.editor = Qt.QLineEdit(objectName="FMDimEdit")
        self.editor.setFixedWidth(84)
        self.editor.returnPressed.connect(lambda: self.shell.guard(self._label_commit))
        self.editor.installEventFilter(self)
        self.hint = Qt.QFrame(objectName="FMActionBar")
        self.hint.setObjectName("FMNavHint")
        h = Qt.QHBoxLayout(self.hint)
        h.setContentsMargins(10, 4, 6, 4)
        self.hint_text = label("", "hint")
        self.hint_close = Qt.QPushButton()
        self.hint_close.setProperty("link", True)
        self.hint_close.clicked.connect(self.dismiss_hint)
        h.addWidget(self.hint_text)
        h.addWidget(self.hint_close)
        self.empty = Qt.QFrame(objectName="FMCard")
        self.empty.setObjectName("FMEmptyModel")
        e = Qt.QVBoxLayout(self.empty)
        e.setContentsMargins(18, 14, 18, 14)
        self.empty_text = label("", "sub")
        e.addWidget(self.empty_text)
        row = Qt.QHBoxLayout()
        self.empty_insert = Qt.QPushButton(objectName="FMEmptyInsert")
        self.empty_insert.setProperty("primary", True)
        self.empty_insert.clicked.connect(lambda: self.shell.guard(lambda: self.set_tool("library")))
        self.empty_reference = Qt.QPushButton(objectName="FMEmptyReference")
        self.empty_reference.clicked.connect(lambda: self.shell.guard(self.shell.actions.import_reference))
        row.addWidget(self.empty_insert)
        row.addWidget(self.empty_reference)
        e.addLayout(row)
        self.floating = (self.header, self.legend, self.rail, self.bar, self.editor, self.hint, self.empty)
        for w in self.floating:
            w.setAttribute(QtCore.Qt.WA_StyledBackground, True)
            w.hide()
        theme.THEME_HOOKS.append(self._repolish)

    # The 3D viewer belongs to its document and is destroyed with it. Holding a Python reference to it keeps PySide's
    # wrapper registered after the C++ object is gone, and a new viewer created at the same address is then handed
    # out everywhere (findChildren, parentWidget, graphicsView) as that dead wrapper. Only weak references are kept.
    @property
    def viewer(self):
        return self._viewer() if self._viewer is not None else None

    @viewer.setter
    def viewer(self, value):
        self._viewer = weakref.ref(value) if value is not None else None

    @property
    def port(self):
        return self._port() if self._port is not None else None

    @port.setter
    def port(self, value):
        self._port = weakref.ref(value) if value is not None else None

    def _attach(self):
        import shiboken6
        if self.viewer is not None and not shiboken6.isValid(self.viewer):
            # The document closed and took its viewer; a new view can reuse the address, so forget the old one.
            self.viewer, self.port = None, None
        from .qtsafe import viewer_of
        view = _view()
        viewer = viewer_of(view)
        if viewer is not None and not shiboken6.isValid(viewer):
            view, viewer = None, None          # the active view is being destroyed with its document
        if viewer is not None and viewer is self.viewer and self.port is not None and shiboken6.isValid(self.port):
            return view
        if self.port is not None:
            try:
                self.port.removeEventFilter(self)
            except RuntimeError:
                pass
        try:
            port = viewer.viewport() if viewer else None
        except RuntimeError:
            # shiboken can still call the wrapper valid while its document is closing; treat it as no view.
            view, viewer, port = None, None, None
        self.viewer = viewer
        self.port = port
        # Floating widgets live on the MDI area's viewport, which outlives every document's 3D view (a view and its
        # children are destroyed when its document closes). Positions are mapped from viewer coordinates.
        container = self.container()
        for w in self.floating:
            if w.parentWidget() is not container:
                w.setParent(container)
                self._repolish(w)
            w.hide()
        if self.port is not None:
            self.port.installEventFilter(self)
            self.port.setMouseTracking(True)
        return view

    def _repolish(self, widget=None):
        """Re-apply the window stylesheet to the floating widgets (after reparenting and on theme changes); left alone
        they keep the polish they got before, and paint in the engine's colours instead of the theme's."""
        for top in ([widget] if widget is not None else self.floating):
            try:
                for w in [top, *top.findChildren(Qt.QWidget)]:
                    w.style().unpolish(w)
                    w.style().polish(w)
                top.update()
            except RuntimeError:
                pass

    def container(self):
        mdi = self.shell.window.findChild(Qt.QMdiArea)
        return mdi.viewport() if mdi is not None else self.shell.window

    def at(self, x, y):
        """A point in viewer coordinates, in the floating widgets' container."""
        if self.viewer is None:
            return QtCore.QPoint(int(x), int(y))
        return self.viewer.mapTo(self.container(), QtCore.QPoint(int(x), int(y)))

    def _place(self):
        if self.viewer is None:
            return
        w, h = self.viewer.width(), self.viewer.height()
        self.header.adjustSize()
        self.header.move(self.at(max(8, (w - self.header.width()) // 2), 8))
        self.legend.adjustSize()
        self.legend.move(self.at(max(8, (w - self.legend.width()) // 2), 8 + self.header.height() + 4))
        self.rail.adjustSize()
        self.rail.move(self.at(8, max(48, (h - self.rail.height()) // 2)))
        self.hint_text.setWordWrap(True)
        self.hint.setMaximumWidth(max(200, w - 120))
        self.hint.adjustSize()
        self.hint.move(self.at(max(8, (w - self.hint.width()) // 2), h - self.hint.height() - 10))

    # ------------------------------------------------------------------ refresh
    def refresh(self):
        from .shell import engineering_mode
        view = self._attach()
        ctx = self.shell.context
        p = ctx.project()
        show = view is not None and p is not None and not engineering_mode() and self.shell.stage in ("design", "check")
        for w in (self.header, self.rail):
            w.setVisible(show)
            if show:
                w.raise_()               # a document opened later puts its view on top of them
        if not show:
            self.empty.hide()
        self.hint.setVisible(show and not self.shell.prefs.nav_hint_dismissed)
        self.legend.setVisible(show and self.display == "completeness")
        if not show:
            self.bar.hide()
            self.editor.hide()
            self.shell.overlay.clear("labels", "selection")
            return
        ctx_name = ctx.entered
        # The breadcrumb's length changes the header's size: set it before the header is placed.
        self.breadcrumb.setText(f"{p.get('room', '')} › {ctx_name}" if ctx_name else p.get("room", ""))
        self._texts()
        self._place()
        empty = not p["instances"]
        self.empty.setVisible(empty)
        if empty:
            self.empty_text.setText(ui_text("start.empty.model"))
            self.empty_insert.setText(ui_text("start.empty.insert"))
            self.empty_reference.setText(ui_text("start.empty.reference"))
            self.empty.adjustSize()
            self.empty.move(self.at((self.viewer.width() - self.empty.width()) // 2, (self.viewer.height() - self.empty.height()) // 2))
            self.empty.raise_()
        compiled = ctx.compiled()
        sel = ctx.selection()
        self._model(compiled)
        self._selection(compiled, sel)
        self._labels(p, compiled, sel)
        self._action_bar(p, compiled, sel)
        if self.display == "completeness":
            self._colour_completeness(compiled)
        # A string key, rendered by the status bar in the current language.
        self.shell.measure_caption = "measure.width" if len(sel["instances"]) == 1 else "measure.distance"
        self.shell.measure_handler = self._measurements
        if self.shell.hint_text is None:      # a staged edit or an error keeps its own hint
            tool_hint = ui_text(f"hint.{self.tool}") if self.tool != "select" else ui_text("hint.select")
            self.shell.status.hint.setText(ui_text("hint.context", iid=ctx.entered) if ctx.entered else tool_hint)

    def _texts(self):
        for key in self.views.buttons:
            self.views.set_text(key, ui_text(f"view.{key}"))
        for key in self.display_seg.buttons:
            self.display_seg.set_text(key, ui_text(f"display.{key}"))
        self.fit.setIcon(theme.icon("fit", "text2", 16))
        self.fit.setToolTip(ui_text("view.fit"))
        self.fit.setAccessibleName(ui_text("view.fit"))
        for key, (b, shortcut) in self.tool_buttons.items():
            b.setIcon(theme.icon(b.property("icon_name"), "sel" if key == self.tool else "text2", 18))
            b.setIconSize(QtCore.QSize(18, 18))
            b.setChecked(key == self.tool)
            b.setToolTip(f"{ui_text('tool.' + key)}  ({shortcut})")
            b.setAccessibleName(ui_text("tool." + key))
        for key, b in self.bar_buttons.items():
            b.setText(ui_text(f"bar.{key}", iid=self.bar_id.text()) if key == "ask" else ui_text(f"bar.{key}"))
        self.bar_buttons["ask"].setVisible(getattr(self.shell, "palette", None) is not None)
        self.hint_text.setText(ui_text("nav.hint"))
        self.hint_close.setText(ui_text("nav.hint.dismiss"))
        self.legend.setText(ui_text("legend.completeness"))

    # ------------------------------------------------------------------ coordinates
    def to_device(self, point):
        """Qt logical position on the viewer → the engine's viewport coordinates (device pixels, bottom-left)."""
        ratio = self.port.devicePixelRatioF()
        return int(point.x() * ratio), int((self.port.height() - point.y()) * ratio)

    def to_logical(self, device):
        ratio = self.port.devicePixelRatioF()
        return QtCore.QPointF(device[0] / ratio, self.port.height() - device[1] / ratio)

    def project(self, point_um):
        view = _view()
        x, y, z = (v / 1000 for v in point_um)
        return self.to_logical(view.getPointOnViewport(App.Vector(x, y, z)))

    def pick(self, pos):
        view = _view()
        info = view.getObjectInfo(self.to_device(pos)) if view else None
        if not info:
            return None, None
        obj = App.ActiveDocument.getObject(info["Object"])
        pid = getattr(obj, "PartID", None)
        point = tuple(int(round(info[k] * 1000)) for k in ("x", "y", "z")) if "x" in info else None
        return pid, point

    def screen_per_um(self, point_um, axis):
        """Screen vector (logical px) per micrometre along a world axis at a point."""
        step = [0, 0, 0]
        step[axis] = 100_000
        a = self.project(point_um)
        b = self.project([p + s for p, s in zip(point_um, step)])
        return (b.x() - a.x()) / 100_000, (b.y() - a.y()) / 100_000

    # ------------------------------------------------------------------ labels, action bar
    def _selection(self, compiled, sel):
        """A solid selection-blue box around each selected cabinet (the engine's own highlight adds its colour to
        the face colour, which washes out to a pale cyan on light boards)."""
        rows = []
        for iid in sel["instances"]:
            if self.shell.context.board_mode(iid):
                continue
            box = vm.cabinet_box(compiled, iid)
            if box is not None:
                rows += vm.box_rows(box)
        if rows:
            self.shell.overlay.boxes(rows, layer="selection", role="sel", dashed=False)
        else:
            self.shell.overlay.clear("selection")

    def _labels(self, p, compiled, sel):
        overlay = self.shell.overlay
        overlay.clear("labels")
        self.label_targets = {}
        if len(sel["instances"]) != 1 or self.shell.context.entered or compiled is None:
            return
        iid = sel["instances"][0]
        box = vm.cabinet_box(compiled, iid)
        if box is None:
            return
        unit = self.shell.prefs.units
        for field, (a, b) in vm.dimension_anchors(box).items():
            length = math.dist(a, b)
            kind = {"width": "x", "height": "dist", "depth": "dist"}[field]
            overlay.dimension([v / 1000 for v in a], [v / 1000 for v in b], format_length(int(length), unit),
                              offset=30, role="text", size=17, kind=kind)
            mid = [(x + y) / 2 for x, y in zip(a, b)]
            self.label_targets[field] = (iid, self.project(mid))

    def _action_bar(self, p, compiled, sel):
        if len(sel["instances"]) != 1 or self.shell.context.entered or compiled is None or self.drag:
            self.bar.hide()
            return
        iid = sel["instances"][0]
        box = vm.cabinet_box(compiled, iid)
        pts = [self.project((x, y, z)) for x in (box[0][0], box[1][0]) for y in (box[0][1], box[1][1])
               for z in (box[0][2], box[1][2])]
        top = min(pt.y() for pt in pts)
        cx = sum(pt.x() for pt in pts) / len(pts)
        self.bar_id.setText(iid)
        self._texts()
        self.bar.adjustSize()
        x = int(min(max(8, cx - self.bar.width() / 2), self.viewer.width() - self.bar.width() - 8))
        y = int(max(52, top - self.bar.height() - 36))
        self.bar.move(self.at(x, y))
        self.bar.show()
        self.bar.raise_()

    def bar_action(self, key):
        ctx = self.shell.context
        sel = ctx.selection()["instances"]
        if not sel:
            return
        iid = sel[0]
        p = ctx.project()
        if key == "resize":
            self.shell.right.show()
            self.shell.inspector.refresh(force=True)
            from .widgets import LengthField
            field = next((w for w in self.shell.inspector.findChildren(LengthField) if w.objectName() == "FMSize_width"), None)
            if field:
                field.edit.setFocus()
                field.edit.selectAll()
        elif key == "duplicate":
            from ..library import next_id
            new = next_id(p, p["definitions"][p["instances"][iid]["definition"]]["family"]
                          if p["definitions"][p["instances"][iid]["definition"]]["family"] in
                          ("base", "drawers", "wall", "wardrobe", "open", "vanity", "corner", "panel", "worktop") else "base")
            self.shell.apply_commands([vm.duplicate(p, iid, new)], "Duplicate FormaMill module")
            ctx.select([new])
        elif key == "mirror":
            item = p["instances"][iid]
            self.shell.apply_commands([{"action": "Mirror", "target": iid, "mirrored": not item["mirror"]}],
                                      "Mirror FormaMill module")
        elif key == "ask" and getattr(self.shell, "palette", None):
            self.shell.palette.open(ask=True)

    def _label_hit(self, pos):
        for field, (iid, point) in self.label_targets.items():
            if (point - QtCore.QPointF(pos)).manhattanLength() < 36:
                return field, iid, point
        return None

    def _label_edit(self, field, iid, point):
        p = self.shell.context.project()
        self.editor.setProperty("field", field)
        self.editor.setProperty("iid", iid)
        shape = p["definitions"][p["instances"][iid]["definition"]]
        self.editor.setText(format_length(shape[field], self.shell.prefs.units))
        self.editor.setAccessibleName(ui_text(f"measure.{field}"))
        self.editor.move(self.at(point.x() - 42, point.y() - 14))
        self.editor.show()
        self.editor.raise_()
        self.editor.setFocus()
        self.editor.selectAll()

    def _label_commit(self):
        field, iid = self.editor.property("field"), self.editor.property("iid")
        p = self.shell.context.project()
        shape = p["definitions"][p["instances"][iid]["definition"]]
        value = parse(self.editor.text(), self.shell.prefs.units, current=shape[field], minimum=1)
        self.editor.hide()
        self._apply_dimension(iid, field, value)

    def _apply_dimension(self, iid, field, value):
        from .. import inspector as model
        p = self.shell.context.project()
        scope = self.shell.inspector.scopes.get(iid) if model.linked_with(p, iid) else None
        if model.linked_with(p, iid) and scope is None:
            self.shell.set_hint(ui_text("scope.choose"))
            self.shell.right.show()
            return
        self.shell.apply_commands([model.dimension_command(p, iid, field, value, scope)], "Edit FormaMill module")

    def _measurements(self, typed):
        sel = self.shell.context.selection()["instances"]
        if len(sel) != 1:
            return
        iid = sel[0]
        p = self.shell.context.project()
        shape = p["definitions"][p["instances"][iid]["definition"]]
        value = parse(typed, self.shell.prefs.units, current=shape["width"], minimum=1)
        self._apply_dimension(iid, "width", value)

    # ------------------------------------------------------------------ tools and views
    def set_tool(self, key):
        if key == "zoom_extents":
            Gui.SendMsgToActiveView("ViewFit")
            return
        if key == "library":
            self.shell.left.show()
            self.shell.left_tabs_widget.setCurrentIndex(0)
            return
        self.tool = key
        self.drag = None
        self.tape_start = None
        self.shell.set_hint(None)
        self.refresh()

    def set_view(self, mode):
        view = _view()
        if view is None:
            return
        self.view_mode = mode
        self.views.set_current(mode)          # the switcher shows the view, however it was chosen
        if mode == "3d":
            view.viewAxonometric()
        elif mode == "plan":
            view.viewTop()
        else:
            p = self.shell.context.project()
            groups = runs(p)
            if not groups:
                view.viewFront()
                return
            run = groups[0]
            menu = Qt.QMenu(self.viewer)
            chosen = {}
            from ..outliner import tree
            labels = [g["label"] for g in tree(p, self.shell.context.compiled(), language_code())["groups"]]
            if len(groups) > 1 and not self.shell.confirm_override:
                for g, text_value in zip(groups, labels):
                    act = menu.addAction(text_value)
                    chosen[act] = g
                picked = menu.exec(QtGui.QCursor.pos())
                run = chosen.get(picked, run)
            # Turn and frame without the engine's camera animation: an animated turn still running when the framing
            # starts leaves the run off-centre.
            params = App.ParamGet("User parameter:BaseApp/Preferences/View")
            animated = params.GetBool("UseNavigationAnimations", True)
            params.SetBool("UseNavigationAnimations", False)
            try:
                view.viewFront() if run["wall"] == "A" else view.viewRight()
                Gui.updateGui()
                self.frame(run["members"])
                Gui.updateGui()
            finally:
                params.SetBool("UseNavigationAnimations", animated)
            return
        view.fitAll()

    def frame(self, ids):
        """Frame cabinets without changing the selection the user sees afterwards."""
        ctx = self.shell.context
        before = ctx.selection()
        params = App.ParamGet("User parameter:BaseApp/Preferences/View")
        animated = params.GetBool("UseNavigationAnimations", True)
        params.SetBool("UseNavigationAnimations", False)      # an animated fit can end off-centre (see set_view)
        try:
            ctx.select(ids)
            Gui.SendMsgToActiveView("ViewSelection")
            Gui.updateGui()
        finally:
            params.SetBool("UseNavigationAnimations", animated)
        ctx.select(before["instances"], boards=before["boards"] if any(ctx.board_mode(i) for i in before["instances"]) else ())

    def fit_selection(self):
        Gui.SendMsgToActiveView("ViewSelection" if Gui.Selection.getSelection() else "ViewFit")

    def set_display(self, mode):
        self.display = mode
        self.display_seg.set_current(mode)
        if mode != "completeness":
            self._restore_colours()
        self.refresh()

    def _model(self, compiled):
        """Finishes, light and decor over the engine's boards. Rebuilt only when the design or the display changes; a
        project without decor in the plain display never loads any of it."""
        overlay = self.shell.overlay
        show = self.display == "realistic" or self.display == "materials" and bool(
            (compiled or {}).get("visual", {}).get("placements"))
        if compiled is None or not show:
            if overlay.model_key is not None:
                overlay.clear("model")
                overlay.model_key = None
            return
        key = (compiled["revision"], self.display)
        if overlay.holds(key):
            return
        from ...live import batches
        overlay.model(batches(compiled, realistic=self.display == "realistic"))
        overlay.model_key = key

    def _colour_completeness(self, compiled):
        doc = App.ActiveDocument
        rows = {r["part_id"]: r for r in compiled["parts"]}
        scope = self.shell.context.project().get("manufacturing_scope")
        current = theme.current_theme()
        for obj in doc.Objects:
            pid = getattr(obj, "PartID", None)
            if not pid or obj.ViewObject is None or pid not in rows:
                continue
            key = (doc.Name, obj.Name)
            if key not in self.saved_colors:
                self.saved_colors[key] = obj.ViewObject.ShapeColor
            role = vm.completeness_role(rows[pid], scope is None or pid.split("/")[0] in scope)
            colour = tokens.coin_rgb(current, role)
            if tuple(round(c, 3) for c in obj.ViewObject.ShapeColor[:3]) != tuple(round(c, 3) for c in colour):
                obj.ViewObject.ShapeColor = colour

    def _restore_colours(self):
        for (docname, name), colour in self.saved_colors.items():
            try:
                obj = App.getDocument(docname).getObject(name)
                if obj is not None and obj.ViewObject is not None:
                    obj.ViewObject.ShapeColor = colour
            except Exception:
                pass
        self.saved_colors = {}

    def dismiss_hint(self):
        self.shell.prefs.nav_hint_dismissed = True
        self.shell.prefs.save(self.shell.store)
        self.hint.hide()

    # ------------------------------------------------------------------ events
    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QtCore.QEvent.KeyPress:
            return self._key(obj, event)
        if obj is self.port:
            if kind == QtCore.QEvent.MouseButtonDblClick and event.button() == QtCore.Qt.LeftButton:
                return self._double_click(event)
            if kind == QtCore.QEvent.MouseButtonPress:
                return self._press(event)
            if kind == QtCore.QEvent.MouseMove:
                return self._move(event)
            if kind == QtCore.QEvent.MouseButtonRelease:
                return self._release(event)
        return False

    def _shortcuts(self):
        """SketchUp's keys as window shortcuts. A text field takes printable keys first (Qt's shortcut override), so
        typing never switches tools; an application-wide key filter would cost a Python call on every event."""
        keys = {"Space": QtCore.Qt.Key_Space, "Escape": QtCore.Qt.Key_Escape}
        for key in ("M", "Q", "P", "T", "E", "O", "H", "Z", "L"):
            keys[key] = getattr(QtCore.Qt, f"Key_{key}")
        self.shortcut_objects = []
        for name, code in keys.items():
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(code), self.shell.window)
            shortcut.setContext(QtCore.Qt.WindowShortcut)
            shortcut.activated.connect(lambda code=code, name=name: self._shortcut(code, name, QtCore.Qt.NoModifier))
            self.shortcut_objects.append(shortcut)
        extents = QtGui.QShortcut(QtGui.QKeySequence("Shift+Z"), self.shell.window)
        extents.setContext(QtCore.Qt.WindowShortcut)
        extents.activated.connect(lambda: self._shortcut(QtCore.Qt.Key_Z, "Z", QtCore.Qt.ShiftModifier))
        self.shortcut_objects.append(extents)

    def _shortcut(self, code, name, modifiers):
        focus = Qt.QApplication.focusWidget()
        if code == QtCore.Qt.Key_Escape and isinstance(focus, Qt.QLineEdit):
            # Escape in a field cancels the field: hand it to the field's own handler.
            if focus is self.editor:
                self.editor.hide()
                return
            Qt.QApplication.sendEvent(focus, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, code, modifiers))
            return
        text = name if len(name) == 1 else (" " if code == QtCore.Qt.Key_Space else "")
        self._key(self.port, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, code, modifiers, text))

    def _typing(self):
        focus = Qt.QApplication.focusWidget()
        method = Qt.QApplication.inputMethod()
        return isinstance(focus, TEXT_INPUTS) or (method is not None and method.isVisible())

    def _key(self, obj, event):
        from .shell import engineering_mode
        if engineering_mode() or self.shell.context.doc() is None:
            return False
        active = Qt.QApplication.activeWindow()
        if Qt.QApplication.activeModalWidget() is not None or (active is not None and active is not self.shell.window):
            return False
        if obj is self.editor and event.key() == QtCore.Qt.Key_Escape:
            self.editor.hide()
            return True
        if event.key() == QtCore.Qt.Key_Escape and not self._typing():
            # Escape first cancels the tool or preview, then steps out of the edit context.
            if self.drag or self.tape_start or self.tool != "select":
                self.drag, self.tape_start = None, None
                self.shell.overlay.clear("preview")
                self.set_tool("select")
                return True
            if self.shell.context.leave():
                return True
            return False
        if self._typing() or event.modifiers() & (QtCore.Qt.ControlModifier | QtCore.Qt.MetaModifier | QtCore.Qt.AltModifier):
            return False
        text = event.text().upper()
        if event.key() == QtCore.Qt.Key_Space:
            self.set_tool("select")
            return True
        for key, (_b, shortcut) in self.tool_buttons.items():
            if shortcut == "Shift+Z" and text == "Z" and event.modifiers() & QtCore.Qt.ShiftModifier:
                self.set_tool("zoom_extents")
                return True
            if shortcut == text and not event.modifiers() & QtCore.Qt.ShiftModifier:
                self.set_tool(key)
                return True
        return False

    def _double_click(self, event):
        pid, _ = self.pick(event.position())
        if pid:
            iid = pid.split("/", 1)[0]
            self.shell.context.enter(iid)
            self.shell.context.select([], boards=[pid])
            return True
        return False

    def _press(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return False
        pos = event.position()
        if self.tool == "select":
            hit = self._label_hit(pos)
            if hit:
                self._label_edit(*hit)
                return True
            return False
        if self.tool in ("orbit", "pan"):
            return self._forward(event, QtCore.QEvent.MouseButtonPress)
        if self.tool == "zoom":
            self.drag = {"zoom": pos.y()}
            return True
        pid, point = self.pick(pos)
        ctx = self.shell.context
        compiled = ctx.compiled()
        if self.tool == "tape":
            if point is None:
                return True
            if self.tape_start is None:
                self.tape_start = point
            else:
                distance = int(math.dist(self.tape_start, point))
                self.shell.status.measure.setText(format_length(distance, self.shell.prefs.units))
                self.shell.measure_caption = "measure.distance"
                self.shell.status.measure_label.setText(ui_text("measure.distance"))
                self.tape_start = None
            return True
        if not pid:
            return True
        iid = pid.split("/", 1)[0]
        if self.tool == "erase":
            self.shell.apply_commands([{"action": "Delete", "target": iid}], "Delete FormaMill module")
            return True
        if self.tool == "rotate":
            self.shell.apply_commands([vm.rotate_quarter(ctx.project(), iid)], "Rotate FormaMill module")
            return True
        ctx.select([iid])
        box = vm.cabinet_box(compiled, iid)
        if self.tool == "pushpull":
            axis, side = vm.nearest_face(box, point)
            self.drag = {"tool": "pushpull", "iid": iid, "axis": axis, "side": side, "start": pos, "point": point,
                         "commands": None}
        elif self.tool == "move":
            self.drag = {"tool": "move", "iid": iid, "start": pos, "point": point, "command": None,
                         "copy": bool(event.modifiers() & (QtCore.Qt.AltModifier | QtCore.Qt.ControlModifier))}
        self.bar.hide()
        return True

    def _forward(self, event, kind):
        """Orbit and Pan with the left button: replay the event as the navigation style's middle-button drag."""
        modifiers = event.modifiers() | (QtCore.Qt.ShiftModifier if self.tool == "pan" else QtCore.Qt.NoModifier)
        button = QtCore.Qt.MiddleButton if kind != QtCore.QEvent.MouseMove else QtCore.Qt.NoButton
        buttons = QtCore.Qt.MiddleButton if kind != QtCore.QEvent.MouseButtonRelease else QtCore.Qt.NoButton
        clone = QtGui.QMouseEvent(kind, event.position(), event.globalPosition(), button, buttons, modifiers)
        self.port.removeEventFilter(self)
        try:
            Qt.QApplication.sendEvent(self.port, clone)
        finally:
            self.port.installEventFilter(self)
        return True

    def _move(self, event):
        if self.tool in ("orbit", "pan") and event.buttons() & QtCore.Qt.LeftButton:
            return self._forward(event, QtCore.QEvent.MouseMove)
        if not self.drag:
            return False
        if "zoom" in self.drag:
            dy = event.position().y() - self.drag["zoom"]
            self.drag["zoom"] = event.position().y()
            wheel = QtGui.QWheelEvent(event.position(), event.globalPosition(), QtCore.QPoint(),
                                      QtCore.QPoint(0, int(-dy * 4)), QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
                                      QtCore.Qt.ScrollUpdate, False)
            Qt.QApplication.sendEvent(self.viewer, wheel)
            return True
        ctx = self.shell.context
        p, compiled = ctx.project(), ctx.compiled()
        d = self.drag
        delta = event.position() - d["start"]
        if d["tool"] == "pushpull":
            vx, vy = self.screen_per_um(d["point"], d["axis"])
            norm = vx * vx + vy * vy
            amount = (delta.x() * vx + delta.y() * vy) / norm if norm else 0
            box, commands, snapped = vm.push_pull(p, compiled, d["iid"], d["axis"], d["side"], int(amount))
            d["commands"] = commands
            size = box[1][d["axis"]] - box[0][d["axis"]]
            self.shell.status.measure.setText(format_length(size, self.shell.prefs.units))
            self.shell.status.measure_label.setText(ui_text(f"measure.{vm.FIELD_OF_AXIS[d['axis']]}"))
        else:
            ax, ay = self.screen_per_um(d["point"], 0)
            bx, by = self.screen_per_um(d["point"], 1)
            det = ax * by - ay * bx
            if not det:
                return True
            dx = (delta.x() * by - delta.y() * bx) / det
            dy = (ax * delta.y() - ay * delta.x()) / det
            box, command, snapped = vm.move(p, compiled, d["iid"], int(dx), int(dy))
            d["command"] = command
            self.shell.status.measure.setText(format_length(int(math.hypot(*command["position"][:2]) * 1000),
                                                            self.shell.prefs.units))
            self.shell.status.measure_label.setText(ui_text("measure.offset"))
        self.shell.overlay.boxes(vm.box_rows(box), layer="preview", role="sel" if snapped else "prop", dashed=True)
        return True

    def _release(self, event):
        if self.tool in ("orbit", "pan") and event.button() == QtCore.Qt.LeftButton:
            return self._forward(event, QtCore.QEvent.MouseButtonRelease)
        if not self.drag:
            return False
        d, self.drag = self.drag, None
        self.shell.overlay.clear("preview")
        if "zoom" in d:
            return True
        ctx = self.shell.context
        if d["tool"] == "pushpull" and d["commands"]:
            self.shell.apply_commands(d["commands"], "Push/Pull FormaMill module")
        elif d["tool"] == "move" and d["command"] and any(d["command"]["position"]):
            if d["copy"]:
                from ..library import next_id
                p = ctx.project()
                new = next_id(p, "base")
                origin = [v / 1000 + o for v, o in zip(p["instances"][d["iid"]]["origin"], d["command"]["position"])]
                self.shell.apply_commands([{"action": "Copy", "target": d["iid"], "mode": "independent",
                                            "new_id": new, "position": origin, "unit": "mm"}], "Duplicate FormaMill module")
            else:
                self.shell.apply_commands([d["command"]], "Move FormaMill module")
        self.refresh()
        return True
