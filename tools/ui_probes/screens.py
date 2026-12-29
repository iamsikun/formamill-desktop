"""Screens the matrix probe captures. Each entry is (setup, check): setup puts the app in that state, check returns
JSON facts about what is shown. Runs inside the engine (imported by ui_matrix.FCMacro)."""
import re
import tempfile
import time
from pathlib import Path

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtWidgets as Qt

CJK = re.compile(r"[㐀-鿿豈-﫿]")
# File names and paths are the user's data (the probes deliberately save to a Chinese file name), not interface text.
DATA = re.compile(r"[/\\]|\.fmill\b|\.FCStd\b", re.I)


def scoped_fixture():
    """SYN_F01 with edges set on the left cabinet and the right cabinet out of the cut list."""
    from formamill import fixtures
    from formamill.agent_commands import build_candidate
    p = fixtures.syn_f01()
    p["manufacturing_scope"] = ["left", "center"]
    edge = {"sku": "REF_EDGE_1000", "thickness": 1000, "net_deduction": 1000}
    p["definitions"]["left"]["edge"] = {"*": {k: dict(edge) for k in ("x_min", "x_max", "y_min", "y_max")}}
    return p


def linked_fixture():
    from formamill import fixtures
    from formamill.domain import duplicate
    p = fixtures.syn_f01()
    duplicate(p, "left", [0, 1000, 0], new_id="left-copy")
    return p


# Names the probes give to projects and files on purpose (Chinese file names test path handling); they are user data.
USER_DATA = {"Kitchen 厨房"}
# Language names in the language picker are written in their own script, so a reader of that language can find them.
USER_DATA |= {"简体中文", "繁體中文"}


class Probe:
    def __init__(self, shell, out):
        self.shell, self.out = shell, out
        self.doc = None
        self.readonly = None

    def ensure(self, name="SYN_F01"):
        from formamill import fixtures
        from formamill.freecad_host import new_document
        try:
            alive = self.doc is not None and self.doc.Name in App.listDocuments() and self.doc.Label == name
        except Exception:          # a closed document's proxy
            alive = False
        if not alive:
            for doc in list(App.listDocuments()):
                App.closeDocument(doc)
            factory = {"SYN_F01": fixtures.syn_f01, "SYN_BOX": fixtures.syn_box, "SYN_BATCH": fixtures.batch,
                       "SYN_LINKED": linked_fixture, "SYN_SCOPE": scoped_fixture, "SYN_OPS": fixtures.syn_ops}[name]
            p = factory()
            p["label"] = name
            self.doc = new_document(p)
            Gui.activeDocument().activeView().viewAxonometric()
        App.setActiveDocument(self.doc.Name)
        Gui.SendMsgToActiveView("ViewFit")
        self.shell.set_stage("design")
        self.shell.context.schedule()
        return self.doc

    def teardown(self):
        from formamill.shell import engineering_mode
        if engineering_mode():
            self.shell.toggle_engineering()
        Gui.Selection.clearSelection()
        try:
            Gui.Selection.clearPreselection()
        except Exception:
            pass
        self.shell.context.entered = None


def live(root, cls=None, **options):
    """``findChildren`` without dead wrappers: after many documents open and close, PySide can return the stale
    wrapper of a closed document's 3D view (any call raises "already deleted"); those are not on screen."""
    out = []
    for w in root.findChildren(cls or Qt.QWidget, **options):
        try:
            w.isVisible()
        except RuntimeError:
            continue
        out.append(w)
    return out


def texts(widget):
    """Visible text of FormaMill widgets (object names starting with FM, and their children)."""
    found = []
    for w in live(widget):
        if not w.isVisible() or w.property("user_data"):
            continue                   # conversation text is what people and the model wrote, not interface text
        owner, parent = False, w
        while parent is not None:
            if parent.objectName().startswith("FM"):
                owner = True
                break
            parent = parent.parentWidget()
        if not owner:
            continue
        if isinstance(w, (Qt.QLabel, Qt.QAbstractButton)):
            found.append(w.text())
        elif isinstance(w, Qt.QLineEdit):
            found.append(w.text() + " " + w.placeholderText())
        elif isinstance(w, Qt.QTabBar):
            found.extend(w.tabText(i) for i in range(w.count()))
        elif isinstance(w, Qt.QTreeWidget):
            for i in range(w.topLevelItemCount()):
                item = w.topLevelItem(i)
                found.extend(item.text(c) for c in range(w.columnCount()))
            found.extend(w.headerItem().text(c) for c in range(w.columnCount()))
        elif isinstance(w, Qt.QListWidget):
            found.extend(w.item(i).text() for i in range(w.count()))
        elif isinstance(w, Qt.QTableWidget):
            for r in range(min(w.rowCount(), 60)):
                for c in range(w.columnCount()):
                    if w.item(r, c):
                        found.append(w.item(r, c).text())
            found.extend(w.horizontalHeaderItem(c).text() for c in range(w.columnCount()) if w.horizontalHeaderItem(c))
    return [t for t in found if t]


def truncated(widget):
    """FormaMill labels and buttons whose text does not fit (no word wrap) and siblings that overlap."""
    from PySide6 import QtCore, QtGui
    cut, overlaps = [], []
    for w in live(widget):
        if not w.isVisible() or not _owned(w):
            continue
        if isinstance(w, Qt.QLabel) and w.text() and not w.wordWrap() and not w.pixmap():
            need = w.fontMetrics().horizontalAdvance(w.text().split("\n")[0])
            if need > w.contentsRect().width() + 1:
                cut.append([w.objectName() or w.text()[:40], w.text()[:60], need, w.contentsRect().width()])
        if isinstance(w, Qt.QAbstractButton) and w.text():
            # The styled size hint includes padding, icon and indicator; a button narrower than it clips its text.
            need = w.sizeHint().width()
            if need > w.width() + 2:
                cut.append([w.objectName() or w.text()[:40], w.text()[:60], need, w.width()])
        if isinstance(w, Qt.QTreeWidget) and w.isVisible():
            header = w.header()
            it = Qt.QTreeWidgetItemIterator(w)
            while it.value():
                item = it.value()
                spanned = item.isFirstColumnSpanned()
                for col in range(w.columnCount()):
                    if spanned and col > 0:
                        break                      # a spanned first column covers the whole row
                    text = item.text(col)
                    if not text or header.isSectionHidden(col):
                        continue
                    rect = w.visualItemRect(item)
                    if rect.isEmpty():
                        continue
                    indent = w.indentation() * (_depth(item) - (0 if w.rootIsDecorated() else 1)) if col == 0 else 0
                    size = w.iconSize().width()
                    if size <= 0:                  # unset: the style's small icon size is what is drawn
                        size = w.style().pixelMetric(Qt.QStyle.PM_SmallIconSize, None, w)
                    icon = (size + 6) if not item.icon(col).isNull() else 0
                    font = item.font(col) if item.data(col, QtCore.Qt.FontRole) is not None else w.font()
                    need = QtGui.QFontMetrics(font).horizontalAdvance(text)
                    have = (w.viewport().width() if spanned else w.columnWidth(col)) - indent - icon - (16 if icon else 8)
                    if col == w.columnCount() - 1 or header.stretchLastSection() and col == w.columnCount() - 1:
                        have = max(have, w.viewport().width() - header.sectionPosition(col) - indent - icon - 8)
                    if w.wordWrap() and need > have + 1:
                        fm = QtGui.QFontMetrics(font)
                        wrapped = fm.boundingRect(QtCore.QRect(0, 0, max(1, have), 10000),
                                                  int(QtCore.Qt.TextWordWrap), text).height()
                        if rect.height() >= wrapped + 2:
                            continue           # the row is tall enough for the wrapped lines
                    if not w.wordWrap() and need > have + 1 and text in (item.toolTip(col) or ""):
                        continue               # elided in a narrow panel with the full text on hover (Outliner)
                    if need > have + 1:
                        cut.append([w.objectName() or "QTreeWidget", text[:60], need, have])
                it += 1
    for parent in live(widget):
        if not parent.isVisible() or not _owned(parent) or parent.layout() is None:
            continue
        kids = [c for c in live(parent, options=QtCore.Qt.FindDirectChildrenOnly) if c.isVisible()]
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                if a.geometry().intersects(b.geometry()) and not a.geometry().intersected(b.geometry()).isEmpty():
                    inter = a.geometry().intersected(b.geometry())
                    if inter.width() > 2 and inter.height() > 2:
                        overlaps.append([_describe(a), _describe(b)])
    return cut, overlaps


def _depth(item):
    d = 0
    while item.parent() is not None:
        item = item.parent()
        d += 1
    return d + 1


def _describe(w):
    text = w.text()[:30] if hasattr(w, "text") and callable(w.text) else ""
    g = w.geometry()
    return f"{w.objectName() or type(w).__name__} '{text}' {g.x()},{g.y()} {g.width()}x{g.height()} in {w.parentWidget().objectName() or type(w.parentWidget()).__name__}"


def _owned(w):
    parent = w
    while parent is not None:
        if parent.objectName().startswith("FM"):
            return True
        parent = parent.parentWidget()
    return False


def common_facts(shell, code):
    w = shell.window
    shown = texts(w)
    # Project data (labels from the fixture) is not interface text; object IDs are never translated.
    cjk = [t for t in shown if CJK.search(t) and not DATA.search(t) and t not in USER_DATA]
    return {
        "top_project": shell.top.project.text(), "top_revision": shell.top.revision.text(),
        "top_revision_tooltip": shell.top.revision.toolTip(),
        "stages": [b.text() for b in shell.top.stage_buttons.values()],
        "status": [shell.status.hint.text(), shell.status.units.text(), shell.status.issues.text(),
                   shell.status.trust.text(), shell.status.clients.text()],
        "fm_left_visible": shell.left.isVisible(), "fm_right_visible": shell.right.isVisible(),
        "stock_docks_visible": sorted(d.objectName() for d in w.findChildren(Qt.QDockWidget)
                                      if d.isVisible() and not d.objectName().startswith("FM")),
        "stock_toolbars_visible": sorted(b.objectName() for b in w.findChildren(Qt.QToolBar)
                                         if b.isVisible() and not b.objectName().startswith("FM")),
        "mdi_windows": [(sub.windowTitle(), sub.widget().metaObject().className() if sub.widget() else None,
                         sub.isVisible(), sub is w.findChild(Qt.QMdiArea).activeSubWindow(), sub.isMaximized())
                        for sub in w.findChild(Qt.QMdiArea).subWindowList()],
        "mdi_tabs_visible": any(t.isVisible() for t in w.findChild(Qt.QMdiArea).findChildren(Qt.QTabBar)),
        "cjk_in_english": cjk if code == "en" else [],
        "truncated": truncated(w)[0], "overlapping": truncated(w)[1],
        "text_count": len(shown),
    }


# ------------------------------------------------------------------ UI1 screens
def start(ctx):
    for doc in list(App.listDocuments()):
        App.closeDocument(doc)
    ctx.doc = None
    ctx.shell.show_home()


def start_first_run_check(ctx):
    """The first-run card asks only language, units and navigation; a choice is saved at once."""
    card = ctx.shell.page.pages["start"].first_run
    captions = [c.text() for c in card.captions]
    before = ctx.shell.store.get("units")
    card.units.buttons["cm"].click()
    Qt.QApplication.processEvents()
    saved = ctx.shell.store.get("units")
    card.units.buttons["mm"].click()
    Qt.QApplication.processEvents()
    return {"first_run_visible": card.isVisible(), "fields": captions, "units_saved_on_choice": [before, saved]}


def design(ctx):
    ctx.ensure()
    Gui.Selection.clearSelection()


def selected(ctx):
    ctx.ensure()
    ctx.shell.context.select(["center"])


def save_failed(ctx):
    doc = ctx.ensure()
    if ctx.readonly is None:
        ctx.readonly = Path(tempfile.mkdtemp(prefix="fm-readonly-"))
        ctx.readonly.chmod(0o500)
    saver = ctx.shell.saver
    saver.ask_path = lambda *_: str(ctx.readonly / "Kitchen.fmill")
    try:
        saver.save("as")
    except Exception as exc:
        ctx.save_error = str(exc)
    ctx.shell.context.schedule()


def save_failed_check(ctx):
    doc = ctx.shell.context.doc()
    return {"save_state": ctx.shell.context.saves.state(doc, ctx.shell.context.revision()),
            "save_error": getattr(ctx, "save_error", None)}


def engineering(ctx):
    ctx.ensure()
    from formamill.shell import engineering_mode
    if not engineering_mode():
        ctx.shell.toggle_engineering()


def engineering_check(ctx):
    w = ctx.shell.window
    return {"engineering": True, "fm_top_visible": ctx.shell.top.isVisible(),
            "property_view_visible": any(c.isVisible() for c in live(w)
                                         if c.metaObject().className() == "Gui::PropertyView"),
            "tree_visible": any(c.isVisible() for c in live(w)
                                if c.metaObject().className() == "Gui::TreeWidget")}


def saved(ctx):
    """Save As to a new .fmill, Save again to the same file, and Save Portable Copy to another file (the project keeps
    saving to the first one)."""
    doc = ctx.ensure()
    folder = Path(tempfile.mkdtemp(prefix="fm-save-"))
    target = folder / "Kitchen 厨房.fmill"
    saver = ctx.shell.saver
    saver.ask_path = lambda *_: str(target)
    saver.save("as")
    first = target.stat().st_mtime_ns
    again = saver.save("save")
    copy = folder / "Kitchen copy.fmill"
    saver.ask_path = lambda *_: str(copy)
    written = saver.save("copy")
    saver.ask_path = lambda *_: str(target)
    ctx.save_facts = {"save_as": target.is_file(), "save_again_same_file": again == str(target.resolve()) or
                      Path(again).resolve() == target.resolve(),
                      "portable_copy": [Path(written).name, copy.is_file()],
                      "destination_after_copy": Path(ctx.shell.context.saves.record(doc).path).name}
    ctx.shell.context.schedule()


def unsaved(ctx):
    saved(ctx)
    ctx.shell.actions.insert_family("base")
    ctx.shell.context.schedule()


def save_check(ctx):
    doc = ctx.shell.context.doc()
    record = ctx.shell.context.saves.record(doc)
    facts = {"save_state": ctx.shell.context.saves.state(doc, ctx.shell.context.revision()),
             "destination": record.path, "format": record.fmt, "undo_count": doc.UndoCount}
    facts.update(getattr(ctx, "save_facts", {}))
    ctx.save_facts = {}
    return facts


def comfortable(ctx):
    ctx.ensure()
    ctx.shell.set_density("comfortable")


def comfortable_check(ctx):
    facts = {"density": ctx.shell.prefs.density, "left_width": ctx.shell.left.width()}
    ctx.shell.set_density("compact")
    return facts


def icons(ctx):
    """A sheet of every interface icon in the current theme, drawn into the start page area."""
    from PySide6 import QtCore, QtGui
    from formamill.ui.views import theme
    names = sorted(p.stem for p in theme.ICON_DIR.glob("*.svg"))
    sheet = QtGui.QPixmap(10 * 96 * 2, ((len(names) + 9) // 10) * 72 * 2)
    sheet.setDevicePixelRatio(2)
    sheet.fill(theme.color("panel"))
    painter = QtGui.QPainter(sheet)
    painter.setPen(theme.color("text2"))
    painter.setFont(theme.ui_font(10))
    for i, name in enumerate(names):
        x, y = (i % 10) * 96, (i // 10) * 72
        painter.drawPixmap(x + 36, y + 10, theme.pixmap(name, "text", 24, 2.0))
        painter.drawText(QtCore.QRect(x, y + 40, 96, 20), QtCore.Qt.AlignCenter, name)
    painter.end()
    sheet.save(str(ctx.out / f"icons-{theme.current_theme()}.png"))
    start(ctx)


# ------------------------------------------------------------------ UI2 screens
def _inspector(ctx):
    ctx.shell.inspector.refresh(force=True)
    return ctx.shell.inspector


def _left_tab(ctx, key):
    tabs = ctx.shell.left_tabs_widget
    for i, (k, _w, _i) in enumerate(ctx.shell.left_tabs):
        if k == key:
            tabs.setCurrentIndex(i)


def field(ctx, name):
    from formamill.ui.views.widgets import LengthField
    return next(w for w in ctx.shell.inspector.findChildren(LengthField) if w.objectName() == name)


def type_into(widget, value):
    """Type a value into a length field and press Enter, as a user would."""
    from PySide6 import QtCore, QtGui
    widget.edit.setFocus()
    widget.edit.selectAll()
    widget.edit.setText(value)
    widget.edit.textEdited.emit(value)
    Qt.QApplication.sendEvent(widget.edit, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier))


def inspector_project(ctx):
    doc = ctx.ensure()
    _left_tab(ctx, "tab.outliner")
    Gui.Selection.clearSelection()
    _inspector(ctx)


def inspector_cabinet(ctx):
    ctx.ensure()
    _left_tab(ctx, "tab.outliner")
    ctx.shell.context.select(["center"])
    Qt.QApplication.processEvents()
    _inspector(ctx)


def inspector_board(ctx):
    ctx.ensure()
    _left_tab(ctx, "tab.outliner")
    ctx.shell.context.enter("left")
    ctx.shell.context.select([], boards=["left/side-L"])
    Qt.QApplication.processEvents()
    _inspector(ctx)


def inspector_run(ctx):
    ctx.ensure()
    _left_tab(ctx, "tab.outliner")
    ctx.shell.inspector.locks = {"center"}
    ctx.shell.context.select(["left", "center", "right"])
    Qt.QApplication.processEvents()
    _inspector(ctx)


def inspector_linked(ctx):
    doc = ctx.ensure("SYN_LINKED")
    _left_tab(ctx, "tab.outliner")
    ctx.shell.inspector.scopes.pop("left", None)
    ctx.shell.context.select(["left"])
    Qt.QApplication.processEvents()
    _inspector(ctx)


def staged(ctx):
    inspector_cabinet(ctx)
    w = field(ctx, "FMSize_width")
    w.edit.setText("1200")
    w.edit.textEdited.emit("1200")
    Qt.QApplication.processEvents()


def staged_check(ctx):
    from PySide6 import QtCore, QtGui
    facts = {"overlay": ctx.shell.overlay.counts(), "hint": ctx.shell.status.hint.text()}
    w = field(ctx, "FMSize_width")
    Qt.QApplication.sendEvent(w.edit, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))
    facts.update(after_escape_overlay=ctx.shell.overlay.counts(), after_escape_text=w.edit.text(),
                 applied=ctx.shell.context.revision())
    ctx.shell.clear_preview()
    return facts


def edit_undo(ctx):
    """Type a width, Enter applies one transaction; Undo restores the previous revision digest."""
    doc = ctx.ensure()
    inspector_cabinet(ctx)
    before = ctx.shell.context.revision()
    undo_before = doc.UndoCount
    type_into(field(ctx, "FMSize_width"), "1100")
    Qt.QApplication.processEvents()
    after = ctx.shell.context.revision()
    p = ctx.shell.context.project()
    width = p["definitions"][p["instances"]["center"]["definition"]]["width"]
    undo_steps = doc.UndoCount - undo_before
    ctx.shell.history("undo")
    Qt.QApplication.processEvents()
    restored = ctx.shell.context.revision()
    ctx.facts = {"before": before, "after": after, "width_after_um": width, "undo_steps_added": undo_steps,
                 "restored": restored, "undo_restores_digest": restored == before and after != before}
    ctx.shell.history("redo")
    Qt.QApplication.processEvents()
    _inspector(ctx)


def edit_undo_check(ctx):
    facts = dict(getattr(ctx, "facts", {}))
    ctx.shell.history("undo")
    return facts


def linked_edit(ctx):
    """With a linked cabinet, an edit before choosing This one or All is refused; This one changes only one copy."""
    doc = ctx.ensure("SYN_LINKED")
    ctx.shell.inspector.scopes.pop("left", None)
    ctx.shell.context.select(["left"])
    _inspector(ctx)
    type_into(field(ctx, "FMSize_depth"), "500")
    refused = ctx.shell.inspector.error
    ctx.shell.inspector.scopes["left"] = "instance"
    ctx.shell.inspector.error = None
    _inspector(ctx)
    type_into(field(ctx, "FMSize_depth"), "500")
    p = ctx.shell.context.project()
    ctx.facts = {"refused_without_choice": refused,
                 "left_depth": p["definitions"][p["instances"]["left"]["definition"]]["depth"],
                 "copy_depth": p["definitions"][p["instances"]["left-copy"]["definition"]]["depth"],
                 "now_independent": p["instances"]["left"]["definition"] != p["instances"]["left-copy"]["definition"]}
    ctx.shell.history("undo")
    ctx.shell.context.select(["left"])
    _inspector(ctx)


def linked_edit_check(ctx):
    return dict(getattr(ctx, "facts", {}))


def run_resize(ctx):
    """Resize the run with the centre cabinet locked by typing the total width."""
    doc = ctx.ensure()
    inspector_run(ctx)
    type_into(field(ctx, "FMRunTotal"), "3530")
    p = ctx.shell.context.project()
    ctx.facts = {"widths": {i: p["definitions"][p["instances"][i]["definition"]]["width"] for i in ("left", "center", "right")},
                 "error": ctx.shell.inspector.error}
    inspector_run(ctx)             # the screenshot shows the resized run; the check undoes it


def scope_apply(ctx):
    """The cut-list checklist replaces the scope dialog; applying asks for confirmation first."""
    doc = ctx.ensure()
    inspector_project(ctx)
    asked = []
    ctx.shell.confirm_override = lambda title, message: asked.append(message) or True
    box = next(w for w in ctx.shell.inspector.findChildren(Qt.QCheckBox) if w.objectName() == "FMScope_center")
    box.setChecked(False)
    next(w for w in ctx.shell.inspector.findChildren(Qt.QPushButton) if w.objectName() == "FMScopeApply").click()
    Qt.QApplication.processEvents()
    ctx.facts = {"scope": ctx.shell.context.project()["manufacturing_scope"], "confirmation": asked}
    ctx.shell.confirm_override = None
    inspector_project(ctx)         # the screenshot shows the applied scope; the check undoes it


def board_edges(ctx):
    """Click an edge on the board drawing: it is banded 1 mm, as one transaction."""
    doc = ctx.ensure()
    inspector_board(ctx)
    diagram = next(w for w in ctx.shell.inspector.findChildren(Qt.QWidget) if w.objectName() == "FMEdgeDiagram")
    diagram.toggled.emit("y_min", True)
    Qt.QApplication.processEvents()
    p = ctx.shell.context.project()
    d = p["definitions"][p["instances"]["left"]["definition"]]
    ctx.facts = {"edge": d["edge"].get("side-L", {}).get("y_min"), "error": ctx.shell.inspector.error}
    inspector_board(ctx)


def board_ops(ctx):
    ctx.ensure("SYN_OPS")
    ctx.shell.context.enter("left")
    ctx.shell.context.select([], boards=["left/board"])
    Qt.QApplication.processEvents()
    _inspector(ctx)


def board_ops_check(ctx):
    v = __import__("formamill.ui.inspector", fromlist=["x"])
    view = v.board_view(ctx.shell.context.project(), ctx.shell.context.compiled(), "left/board", "en") \
        if hasattr(v, "board_view") else None
    ops = [(o.get("type") or o.get("label"), o.get("source")) for o in (view or {}).get("operations", [])]
    return {"operations": ops, "edges": (view or {}).get("edges")}


# ------------------------------------------------------------------ UI3 screens
def _mouse(port, kind, pos, button, buttons, modifiers=None):
    from PySide6 import QtCore, QtGui
    modifiers = modifiers or QtCore.Qt.NoModifier
    event = QtGui.QMouseEvent(kind, pos, port.mapToGlobal(pos), button, buttons, modifiers)
    Qt.QApplication.sendEvent(port, event)
    Qt.QApplication.processEvents()


def drag(ctx, start, end, steps=8):
    """Drag in the 3D view. Records every proxy the viewport draws while the button is down (layer, colour role),
    and the undo steps added before release, in ``ctx.drag_facts``."""
    from PySide6 import QtCore
    port = ctx.shell.viewport.port
    overlay = ctx.shell.overlay
    drawn = []
    original = overlay.boxes

    def recording(rows, **kw):
        drawn.append((kw.get("layer", "preview"), kw.get("role", "prop")))
        return original(rows, **kw)

    doc = ctx.shell.context.doc()
    undo = doc.UndoCount if doc else 0
    overlay.boxes = recording
    try:
        _mouse(port, QtCore.QEvent.MouseButtonPress, start, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
        for i in range(1, steps + 1):
            t = i / steps
            _mouse(port, QtCore.QEvent.MouseMove, start + (end - start) * t, QtCore.Qt.NoButton, QtCore.Qt.LeftButton)
        during = doc.UndoCount - undo if doc else 0
        proxies = [d for d in drawn if d[0] == "preview"]
    finally:
        overlay.boxes = original
    _mouse(port, QtCore.QEvent.MouseButtonRelease, end, QtCore.Qt.LeftButton, QtCore.Qt.NoButton)
    ctx.drag_facts = {"proxy_frames": len(proxies), "proxy_snapped": any(r == "sel" for _, r in proxies),
                      "commits_while_dragging": during}


def _width(ctx, iid):
    p = ctx.shell.context.project()
    return p["definitions"][p["instances"][iid]["definition"]]["width"]


def selected_bar(ctx):
    ctx.ensure()
    ctx.shell.viewport.set_tool("select")
    ctx.shell.context.select(["center"])
    Qt.QApplication.processEvents()
    ctx.shell.refresh()
    # Hover: the engine preselects what is under the cursor; preselect a board of another cabinet to show it.
    doc = ctx.shell.context.doc()
    target = next((o for o in doc.Objects if getattr(o, "PartID", "") == "right/side-R"), None)
    ctx.hover = False
    if target is not None:
        try:
            Gui.Selection.setPreselection(target)
            ctx.hover = Gui.Selection.getPreselection().Object is target
        except Exception:
            ctx.hover = False
    Qt.QApplication.processEvents()


def selected_bar_check(ctx):
    vp = ctx.shell.viewport
    view_params = App.ParamGet("User parameter:BaseApp/Preferences/View")
    hover = {"preselected": ctx.hover, "enabled": view_params.GetBool("EnablePreselection", True),
             "colour": hex(view_params.GetUnsigned("HighlightColor"))}
    try:
        Gui.Selection.clearPreselection()
    except Exception:
        pass
    view = Gui.ActiveDocument.activeView()
    before = view.getCamera()
    vp.fit_selection()
    Qt.QApplication.processEvents()
    fit_moves = view.getCamera() != before
    view.setCamera(before)
    return {"hover": hover, "fit_selection_moves_camera": fit_moves, "action_bar": vp.bar.isVisible(), "bar_buttons": [b.text() for b in vp.bar_buttons.values() if b.isVisible()],
            "labels": ctx.shell.overlay.counts()["labels"], "label_fields": sorted(vp.label_targets),
            "rail": vp.rail.isVisible(), "header": vp.header.isVisible(),
            "selection_color": hex(App.ParamGet("User parameter:BaseApp/Preferences/View").GetUnsigned("SelectionColor"))}


def context_enter(ctx):
    from PySide6 import QtCore
    ctx.ensure()
    vp = ctx.shell.viewport
    ctx.shell.context.select(["center"])
    ctx.shell.refresh()
    box = __import__("formamill.ui.viewport", fromlist=["x"]).cabinet_box(ctx.shell.context.compiled(), "center")
    centre = vp.project(((box[0][0] + box[1][0]) // 2, box[0][1], (box[0][2] + box[1][2]) // 2))
    _mouse(vp.port, QtCore.QEvent.MouseButtonDblClick, centre, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
    ctx.shell.refresh()
    ctx.facts = {"entered": ctx.shell.context.entered, "breadcrumb": vp.breadcrumb.text(),
                 "selection": ctx.shell.context.selection(), "hint": ctx.shell.status.hint.text()}


def context_check(ctx):
    from PySide6 import QtCore, QtGui
    facts = dict(ctx.facts)
    vp = ctx.shell.viewport
    vp.port.setFocus()
    vp._key(vp.port, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier))
    facts["after_escape_entered"] = ctx.shell.context.entered
    facts["after_escape_selection"] = ctx.shell.context.selection()["instances"]
    return facts


def label_edit(ctx):
    from PySide6 import QtCore
    selected_bar(ctx)
    vp = ctx.shell.viewport
    iid, point = vp.label_targets["width"]
    _mouse(vp.port, QtCore.QEvent.MouseButtonPress, point, QtCore.Qt.LeftButton, QtCore.Qt.LeftButton)
    shown = vp.editor.isVisible()
    vp.editor.setText("1100")
    Qt.QApplication.processEvents()
    ctx.screenshot_editor = shown
    ctx.facts = {"editor_shown": shown}


def label_edit_check(ctx):
    vp = ctx.shell.viewport
    vp.editor.returnPressed.emit()
    Qt.QApplication.processEvents()
    facts = {**ctx.facts, "width_after": _width(ctx, "center")}
    ctx.shell.history("undo")
    facts["after_undo"] = _width(ctx, "center")
    return facts


def measurements(ctx):
    selected_bar(ctx)
    box = ctx.shell.status.measure
    box.setText("1200")
    ctx.shell.measurements_entered()
    Qt.QApplication.processEvents()
    ctx.facts = {"caption": ctx.shell.status.measure_label.text(), "width_after": _width(ctx, "center")}
    ctx.shell.refresh()            # the screenshot shows the new width; the check undoes it


def pushpull(ctx):
    from PySide6 import QtCore
    doc = ctx.ensure()
    vp = ctx.shell.viewport
    ctx.shell.context.select(["right"])
    ctx.shell.refresh()
    vp.set_tool("pushpull")
    vm = __import__("formamill.ui.viewport", fromlist=["x"])
    box = vm.cabinet_box(ctx.shell.context.compiled(), "right")
    face = (box[1][0], (box[0][1] + box[1][1]) // 2, (box[0][2] + box[1][2]) // 2)
    start = vp.project((face[0] - 2000, face[1], face[2]))
    end = vp.project((face[0] + 250_000, face[1], face[2]))
    undo = doc.UndoCount
    drag(ctx, start, end)
    ctx.facts = {"width_after": _width(ctx, "right"), "undo_steps": doc.UndoCount - undo, **ctx.drag_facts}
    vp.set_tool("select")


def move_tool(ctx):
    doc = ctx.ensure()
    vp = ctx.shell.viewport
    vm = __import__("formamill.ui.viewport", fromlist=["x"])
    vp.set_tool("move")
    box = vm.cabinet_box(ctx.shell.context.compiled(), "right")
    centre = ((box[0][0] + box[1][0]) // 2, box[0][1], (box[0][2] + box[1][2]) // 2)
    start = vp.project(centre)
    end = vp.project((centre[0] + 412_000, centre[1], centre[2]))
    undo = doc.UndoCount
    drag(ctx, start, end)
    p = ctx.shell.context.project()
    ctx.facts = {"origin_after": p["instances"]["right"]["origin"], "undo_steps": doc.UndoCount - undo, **ctx.drag_facts}
    vp.set_tool("select")


def undo_after(ctx):
    facts = dict(ctx.facts)
    ctx.shell.history("undo")
    ctx.facts = {}
    return facts


def plan_view(ctx):
    ctx.ensure()
    ctx.shell.viewport.set_view("plan")


def elevation_view(ctx):
    ctx.ensure("SYN_BATCH")
    ctx.shell.confirm_override = lambda *a: True       # pick the first wall without a menu
    ctx.shell.viewport.set_view("elevation")
    ctx.shell.confirm_override = None


def view_reset(ctx):
    vp = ctx.shell.viewport
    view = Gui.ActiveDocument.activeView()
    facts = {"view": vp.view_mode, "switcher": [k for k, b in vp.views.buttons.items() if b.isChecked()],
             "view_direction": [round(v, 3) for v in view.getViewDirection()]}
    if vp.view_mode == "elevation":
        # Framed: every cabinet of the run projects inside the viewer.
        from formamill.ui import viewport as vm
        compiled = ctx.shell.context.compiled()
        from formamill.ui.outliner import runs as _runs
        groups = _runs(ctx.shell.context.project())
        facts["runs"] = len(groups)
        facts["framed_run_cabinets"] = len(groups[0]["members"])
        inside = []
        for iid in groups[0]["members"]:
            box = vm.cabinet_box(compiled, iid)
            for corner in (box[0], box[1]):
                x, y = vp.project(corner).x(), vp.project(corner).y()
                inside.append(0 <= x <= vp.viewer.width() and 0 <= y <= vp.viewer.height())
        facts["run_framed"] = all(inside)          # the first run (the one chosen without a menu) is in view
        win = ctx.shell.window
        tl = vp.viewer.mapTo(win, vp.viewer.rect().topLeft())
        facts["viewer_rect"] = [tl.x(), tl.y(), vp.viewer.width(), vp.viewer.height()]
        facts["right_panel_x"] = ctx.shell.right.mapTo(win, ctx.shell.right.rect().topLeft()).x() if ctx.shell.right.isVisible() else None
        facts["corners_x"] = [round(vp.project(c).x()) for iid in groups[0]["members"][:1] + groups[0]["members"][-1:]
                              for c in vm.cabinet_box(compiled, iid)]
    vp.set_view("3d")
    return facts


def completeness(ctx):
    ctx.ensure("SYN_SCOPE")
    ctx.shell.viewport.set_display("completeness")


def completeness_check(ctx):
    doc = ctx.shell.context.doc()
    coloured = {o.PartID: tuple(round(c, 3) for c in o.ViewObject.ShapeColor[:3]) for o in doc.Objects if getattr(o, "PartID", None)}
    ctx.shell.viewport.set_display("materials")
    restored = {o.PartID: tuple(round(c, 3) for c in o.ViewObject.ShapeColor[:3]) for o in doc.Objects if getattr(o, "PartID", None)}
    return {"distinct_completeness_colours": len(set(coloured.values())), "restored_differs": coloured != restored,
            "switcher_was": "completeness",
            "legend": ctx.shell.viewport.legend.text()}


def nav_presets(ctx):
    ctx.ensure()
    seen = {}
    for preset in ("fusion", "freecad", "trackpad", "sketchup"):
        ctx.shell.set_navigation(preset)
        seen[preset] = Gui.activeDocument().activeView().getNavigationType()
    ctx.facts = {"navigation": seen,
                 "parameter": App.ParamGet("User parameter:BaseApp/Preferences/View").GetString("NavigationStyle")}


# ------------------------------------------------------------------ UI4 screens
def wait_for(predicate, seconds=20):
    import time as _t
    end = _t.time() + seconds
    while _t.time() < end and not predicate():
        Qt.QApplication.processEvents()
        _t.sleep(0.05)
    return predicate()


def reset_assistant(ctx):
    a = ctx.shell.assistant
    if a.current is not None and a.current.proposal and a.current.proposal.get("proposal"):
        try:
            a.act("discard")
        except Exception:
            pass
    a.current = None
    a.clear_markup()
    ctx.shell.palette.hide()


def card_facts(ctx):
    a = ctx.shell.assistant
    rec = a.current
    view = a.card(rec) if rec is not None else None
    facts = {"state": view and view["state"], "tag": view and view["tag"], "actions": view and [k for k, _ in view["actions"]],
             "effects": view and view["effects"], "markup": ctx.shell.overlay.counts(),
             "card_visible": ctx.shell.review.isVisible()}
    return facts


def palette_commands(ctx):
    ctx.ensure()
    reset_assistant(ctx)
    ctx.shell.palette.open()
    ctx.shell.palette.input.setText("save")
    Qt.QApplication.processEvents()


def palette_check(ctx):
    pal = ctx.shell.palette
    facts = {"rows": [(r["kind"], r["label"]) for r in pal.rows][:8], "about": pal.about.text(),
             "open_ms": pal.last_open_ms}
    return facts


def palette_ask(ctx):
    ctx.ensure()
    reset_assistant(ctx)
    ctx.shell.context.select(["center"])
    ctx.shell.palette.open()
    ctx.shell.palette.input.setText("make the selected cabinet 5 cm wider")
    Qt.QApplication.processEvents()


def palette_ask_check(ctx):
    pal = ctx.shell.palette
    facts = {"rows": [(r["kind"], r["label"]) for r in pal.rows][:4], "about": pal.about.text()}
    pal.hide()
    return facts


def _fix(ctx, target="right", value=5):
    """A desktop proposal, as a one-click fix opens it."""
    ctx.ensure()
    reset_assistant(ctx)
    ctx.shell.context.select([target])
    Qt.QApplication.processEvents()
    ctx.shell.assistant.add_fix([{"action": "AdjustDimension", "target": target, "field": "width", "value": value, "unit": "cm"}])
    ctx.shell.refresh()


def proposal_ready(ctx):
    _fix(ctx)


def proposal_check(ctx):
    return card_facts(ctx)


def cant_apply(ctx):
    _fix(ctx, "center", 50)


def out_of_date(ctx):
    _fix(ctx)
    rec = ctx.shell.assistant.current
    ctx.shell.apply_commands([{"action": "SetDimension", "target": "left", "field": "depth", "value": 500, "unit": "mm"}],
                             "Edit FormaMill module")
    ctx.shell.assistant.changed.emit()
    Qt.QApplication.processEvents()


def out_of_date_check(ctx):
    facts = card_facts(ctx)
    ctx.shell.history("undo")
    reset_assistant(ctx)
    return facts


def applied(ctx):
    _fix(ctx)
    doc = ctx.shell.context.doc()
    ctx.before_undo = doc.UndoCount
    ctx.shell.assistant.act("apply")
    ctx.shell.assistant.changed.emit()


def applied_check(ctx):
    facts = card_facts(ctx)
    p = ctx.shell.context.project()
    facts["width_after"] = p["definitions"][p["instances"]["right"]["definition"]]["width"]
    facts["undo_steps"] = ctx.shell.context.doc().UndoCount - ctx.before_undo
    facts["activity"] = [(e.who, e.kind) for e in ctx.shell.assistant.log.entries[-3:]]
    ctx.shell.assistant.act("undo")
    reset_assistant(ctx)
    return facts


def applied_not_saved(ctx):
    import os as _os, stat as _stat
    doc = ctx.ensure()
    reset_assistant(ctx)
    folder = Path(tempfile.mkdtemp(prefix="fm-ro-"))
    target = folder / "Kitchen.fmill"
    ctx.shell.saver.ask_path = lambda *_: str(target)
    ctx.shell.saver.save("as")
    target.chmod(0o444)
    folder.chmod(0o555)                                  # autosave into this file now fails
    _fix(ctx)
    ctx.shell.assistant.act("apply")
    ctx.shell.assistant.changed.emit()
    ctx.cleanup = (folder, target)


def applied_not_saved_check(ctx):
    facts = card_facts(ctx)
    facts["top_state"] = ctx.shell.context.saves.state(ctx.shell.context.doc(), ctx.shell.context.revision())
    folder, target = ctx.cleanup
    folder.chmod(0o755)
    target.chmod(0o644)
    ctx.shell.assistant.act("undo")
    reset_assistant(ctx)
    for doc in list(App.listDocuments()):
        App.closeDocument(doc)
    ctx.doc = None
    return facts


def result_unknown(ctx):
    """Fault injection: the native apply raises after the journal recorded the intent, as when FormaMill loses track
    mid-apply. The service must report an unknown result and never replay it."""
    _fix(ctx)
    host = ctx.shell.assistant.service.host
    original = host.apply

    def failing(*args, **kwargs):
        raise RuntimeError("simulated loss of the engine during apply (probe fault injection)")
    host.apply = failing
    try:
        try:
            ctx.shell.assistant.act("apply")
        except Exception as exc:
            ctx.error = str(exc)
    finally:
        host.apply = original
    ctx.shell.assistant.changed.emit()


def result_unknown_check(ctx):
    facts = card_facts(ctx)
    facts["error"] = getattr(ctx, "error", None)
    reset_assistant(ctx)
    return facts


def external(ctx):
    """An external client (paired through the dock, calling the service exactly as the MCP bridge does) previews a
    change; FormaMill shows it for approval and never applies it itself."""
    doc = ctx.ensure()
    reset_assistant(ctx)
    dock = ctx.shell.actions.assistant_dock
    service = dock.service
    owner = dock.pair(Path(tempfile.mkdtemp()) / "pairing.json")
    dock.client_names = {owner: "Claude Desktop"}
    summary = service.invoke("summary", {"document": service.bind(doc)["document"]}, owner)["data"]
    args = {k: summary[k] for k in ("document", "project", "revision", "sequence")}
    result = service.invoke("preview", {**args, "commands": [{"action": "SetDimension", "target": "right",
                                                              "field": "depth", "value": 500, "unit": "mm"}]}, owner)
    ctx.client = (owner, result["data"])
    ctx.shell.refresh()


def _everyday(ctx, iid, commands):
    """Build one cabinet through the command kernel on a fresh sample and select it."""
    from formamill.agent_commands import build_candidate
    ctx.ensure()
    _left_tab(ctx, "tab.library")
    actions = ctx.shell.actions
    doc, p = actions._active()
    updated, _, _ = build_candidate(p, commands)
    actions._apply(doc, updated, "Probe cabinet")
    ctx.shell.context.select([iid])
    Gui.SendMsgToActiveView("ViewFit")
    Qt.QApplication.processEvents()
    _inspector(ctx)


def _everyday_check(ctx):
    from formamill.freecad_host import verify_geometry
    compiled = verify_geometry(ctx.shell.context.doc())
    names = sorted(w.objectName() for w in ctx.shell.inspector.findChildren(Qt.QWidget)
                   if w.objectName().startswith(("FMAdd", "FMShelfBay", "FMRailBay", "FMHardware", "FMCorner", "FMDrawerCount")))
    ctx.shell.history("undo")
    return {"controls": names, "shaped": sum("outline" in r for r in compiled["parts"]),
            "clashes": [i for i in compiled["issues"] if i["code"] == "DRAFT_INTERFERENCE"]}


def everyday_wardrobe(ctx):
    on = {"target": "T-9", "unit": "mm"}
    _everyday(ctx, "T-9", [
        {"action": "Insert", "id": "T-9", "family": "wardrobe", "width": 1200, "depth": 580, "height": 2100, "unit": "mm",
         "position": [4000, 0, 0]},
        {"action": "SetFront", "target": "T-9", "front": "mixed", "count": 2, "drawers": 2, "drawer_height": 400,
         "drawers_at": "bottom", "unit": "mm"},
        {"action": "SetDivider", "divider": "d1", "value": 500, **on}, {"action": "AddShelf", "shelf": "s1", "value": 1000, "bay": 1, **on},
        {"action": "SetRail", "rail": "r1", "value": 1900, "bay": 2, **on},
        {"action": "SetMaterial", "target": "T-9", "surface": "front", "material": "EGGER_H3303_ST10_18"},
        {"action": "SetHardware", "target": "T-9", "kind": "slide-pairs", "model": "BLUM_563H"}])


def everyday_corner(ctx):
    from formamill.ui.library import insert_commands
    _everyday(ctx, "C-9", insert_commands(ctx.shell.actions._active()[1] if ctx.ensure() else {}, "corner", "C-9"))


def everyday_buttons(ctx):
    """Every new control works through a click: divider, rail, both fronts, and a blind corner from the Library."""
    everyday_wardrobe(ctx)
    doc, p = ctx.shell.actions._active()
    before = p["definitions"]["T-9"]
    for name in ("FMAddDivider", "FMAddRail"):
        next(w for w in ctx.shell.inspector.findChildren(Qt.QAbstractButton) if w.objectName() == name).click()
        Qt.QApplication.processEvents()
        _inspector(ctx)
    after = ctx.shell.actions._active()[1]["definitions"]["T-9"]
    ctx.everyday = {"dividers": [len(before["dividers"]), len(after["dividers"])], "rails": [len(before["rails"]), len(after["rails"])]}
    ctx.everyday["blind"] = ctx.shell.actions.insert_family("corner-blind")
    Qt.QApplication.processEvents()
    _inspector(ctx)


def everyday_buttons_check(ctx):
    from formamill.freecad_host import verify_geometry
    verify_geometry(ctx.shell.context.doc())
    for _ in range(4):
        ctx.shell.history("undo")
    return ctx.everyday


def room_fit(ctx):
    """The room is set from the project panel; a wall that is too short is reported in Check."""
    ctx.ensure()
    Gui.Selection.clearSelection()
    _inspector(ctx)
    next(w for w in ctx.shell.inspector.findChildren(Qt.QAbstractButton) if w.objectName() == "FMAddRoom").click()
    Qt.QApplication.processEvents()
    _inspector(ctx)
    type_into(field(ctx, "FMRoom_width"), "2500")
    Qt.QApplication.processEvents()
    _inspector(ctx)
    ctx.shell.inspector.ensureWidgetVisible(field(ctx, "FMRoom_width"))


def room_fit_check(ctx):
    from formamill.freecad_host import verify_geometry
    codes = [i["code"] for i in verify_geometry(ctx.shell.context.doc())["issues"] if i["code"].startswith("WALL")]
    ctx.shell.history("undo")
    ctx.shell.history("undo")
    return {"codes": codes, "room_after_undo": "staging" in ctx.shell.context.project()}


def client_project(ctx):
    """A paired client asks for a new project; the request waits for a person, then works on the same connection."""
    doc = ctx.ensure()
    reset_assistant(ctx)
    dock = ctx.shell.actions.assistant_dock
    owner = dock.pair(Path(tempfile.mkdtemp()) / "pairing.json")
    dock.client_names = {owner: "Claude Code"}
    args = {"label": "Guest room wardrobe", "template": "blank"}
    first = dock.service.invoke("create_project", args, owner)
    ctx.client = owner, args, first["error"]["code"], doc.Name
    ctx.shell.refresh()


def _on_top(ctx):
    """Is the review card really what a person sees and clicks there?"""
    card = ctx.shell.review
    inside = card.parentWidget().rect().contains(card.geometry())
    top = card.window()                                  # asked of the window: a small desktop may end before it does
    found = [top.childAt(b.mapTo(top, b.rect().center())) for b in card.findChildren(Qt.QPushButton) if b.isVisible()]
    return {"visible": card.isVisible(), "inside": inside,
            "on_top": bool(found) and all(w is not None and card.isAncestorOf(w) for w in found)}


def _request_on(ctx, show):
    client_project(ctx)
    ctx.client += (show,)
    show()
    for _ in range(10):                                  # the layout pass that raises the page comes a moment later
        Qt.QApplication.processEvents()
        time.sleep(.05)


def client_on_projects(ctx):
    _request_on(ctx, ctx.shell.show_home)


def client_on_make(ctx):
    _request_on(ctx, lambda: ctx.shell.set_stage("make"))


def client_on_quote(ctx):
    _request_on(ctx, lambda: ctx.shell.set_stage("quote"))


def client_on_page_check(ctx):
    """The request is seen and answered from a page without the model, and the client goes on."""
    owner, args, _code, name, _show = ctx.client
    shell, dock = ctx.shell, ctx.shell.actions.assistant_dock
    facts = {"stage": shell.stage, **_on_top(ctx)}
    assert facts["visible"] and facts["inside"] and facts["on_top"], facts
    shell.review.findChild(Qt.QPushButton, "FMReview_approve").click()
    Qt.QApplication.processEvents()
    made = dock.service.invoke("create_project", args, owner)
    assert made["ok"], made
    shell.assistant._poll()
    for _ in range(10):
        Qt.QApplication.processEvents()
        time.sleep(.05)
    facts.update(stage_after=shell.stage, hidden_after=not shell.review.isVisible())
    assert facts["hidden_after"], facts
    binding = {k: made["data"][k] for k in ("document", "project", "revision", "sequence")}
    shell.show_home()                                    # the next change must be seen from there too
    dock.service.invoke("preview", {**binding, "commands": [{"action": "Insert", "id": "B-1", "family": "base", "width": 600,
                                                             "depth": 560, "height": 720, "unit": "mm", "position": [0, 0, 0]}]}, owner)
    shell.assistant._poll()
    for _ in range(10):
        Qt.QApplication.processEvents()
        time.sleep(.05)
    facts["change"] = _on_top(ctx)
    assert all(facts["change"].values()), facts
    dock.disconnect_all()
    for other in list(App.listDocuments()):
        if other != name:
            App.closeDocument(other)
    App.setActiveDocument(name)
    reset_assistant(ctx)
    shell.set_stage("design")
    return facts


def client_project_check(ctx):
    owner, args, code, name = ctx.client
    dock, a = ctx.shell.actions.assistant_dock, ctx.shell.assistant
    facts = {"first": code, "card": card_facts(ctx)}
    a.act("approve")
    made = dock.service.invoke("create_project", args, owner)
    facts["created"] = made["data"]["label"] if made["ok"] else made["error"]
    a._poll()
    binding = {k: made["data"][k] for k in ("document", "project", "revision", "sequence")}
    batch = [{"action": "Insert", "id": f"B-{n}", "family": "base", "width": 600, "depth": 560, "height": 720, "unit": "mm",
              "position": [600 * n, 0, 0]} for n in range(40)]
    started = time.monotonic()
    preview = dock.service.invoke("preview", {**binding, "commands": batch}, owner)
    facts["preview"] = preview["data"]["can_apply"] if preview["ok"] else preview["error"]
    facts["preview_seconds"] = round(time.monotonic() - started, 2)
    a._poll()
    a.act("approve")
    receipt = dock.service.invoke("commit", {"proposal": preview["data"]["proposal"], "idempotency_key": f"room-{owner}"}, owner)
    facts["commit"] = receipt["data"]["application"] if receipt["ok"] else receipt["error"]
    facts["commit_seconds"] = round(time.monotonic() - started, 2)
    facts["cabinets"] = len(ctx.shell.context.project()["instances"])
    assert facts["cabinets"] == len(batch), facts
    dock.disconnect_all()
    for other in list(App.listDocuments()):
        if other != name:
            App.closeDocument(other)
    App.setActiveDocument(name)
    reset_assistant(ctx)
    return facts


def external_check(ctx):
    facts = {"waiting": card_facts(ctx)}
    owner, proposal = ctx.client
    a = ctx.shell.assistant
    a.act("approve")
    facts["approved"] = card_facts(ctx)
    p = ctx.shell.context.project()
    facts["depth_before_client_commit"] = p["definitions"][p["instances"]["right"]["definition"]]["depth"]
    receipt = a.service.invoke("commit", {"proposal": proposal["proposal"], "idempotency_key": "probe-client"}, owner)
    a._poll()
    facts["client_commit"] = receipt["data"]["application"] if receipt["ok"] else receipt["error"]
    facts["after_receipt"] = card_facts(ctx)
    facts["activity"] = [(e.who, e.kind, e.client) for e in a.log.entries[-3:]]
    ctx.shell.actions.assistant_dock.disconnect_all()
    ctx.shell.history("undo")
    reset_assistant(ctx)
    return facts


def plan_steps(ctx):
    """A two-step fix opens as a proposal; unticking a step re-previews the rest as a new validated proposal."""
    ctx.ensure()
    reset_assistant(ctx)
    rec = ctx.shell.assistant.add_fix([
        {"action": "SetDimension", "target": "left", "field": "height", "value": 900, "unit": "mm"},
        {"action": "SetDimension", "target": "right", "field": "height", "value": 900, "unit": "mm"}],
        summary="Raise both outer cabinets to 900")
    ctx.first_proposal = rec.proposal["proposal"]
    ctx.shell.refresh()


def plan_steps_check(ctx):
    a = ctx.shell.assistant
    rec = a.current
    facts = {"before": card_facts(ctx)}
    a.toggle_step(rec, 1, False)
    facts["after_untick"] = {"commands": rec.proposal["commands"], "new_proposal": rec.proposal["proposal"] != ctx.first_proposal,
                             "state": card_facts(ctx)["state"]}
    reset_assistant(ctx)
    return facts


def edit_values(ctx):
    from formamill.ui.views.widgets import LengthField
    _fix(ctx)
    ctx.shell.assistant.act("edit_values")
    ctx.shell.inspector.refresh(force=True)
    rec = ctx.shell.assistant.current
    ctx.first_proposal = rec.proposal["proposal"]
    field = next(w for w in ctx.shell.inspector.findChildren(LengthField) if w.objectName() == "FMPending_0")
    type_into(field, "80")         # the screenshot shows the edited value and the new proposal
    Qt.QApplication.processEvents()


def edit_values_check(ctx):
    a = ctx.shell.assistant
    rec = a.current
    facts = {"pending_section": True, "new_proposal": rec.proposal["proposal"] != ctx.first_proposal,
             "commands": rec.proposal["commands"], "state": card_facts(ctx)["state"]}
    reset_assistant(ctx)
    ctx.shell.inspector.pending = None
    return facts


def activity_tab(ctx):
    """Activity after the assistant's change was applied: the request, the proposal and its receipt in one list."""
    applied(ctx)
    _left_tab(ctx, "tab.activity")
    ctx.shell.activity.refresh()
    Qt.QApplication.processEvents()


def activity_check(ctx):
    view = ctx.shell.activity
    texts = [w.text() for w in view.findChildren(Qt.QLabel) if w.isVisible() and w.text()]
    # The newest rows (the list keeps the newest in view at its end).
    facts = {"entries": [(e.who, e.kind) for e in ctx.shell.assistant.log.entries[-4:]], "shown": texts[-16:],
             "scrolled_to_newest": view.scroll.verticalScrollBar().value() == view.scroll.verticalScrollBar().maximum()}
    ctx.shell.assistant.act("undo")
    reset_assistant(ctx)
    return facts


def no_model(ctx):
    ctx.ensure()
    reset_assistant(ctx)
    ctx.shell.context.select(["center"])
    ctx.shell.palette.open()
    ctx.shell.palette.input.setText("make the selected cabinet 5 cm wider")


def no_model_check(ctx):
    pal = ctx.shell.palette
    facts = {"rows": [(r["kind"], r["label"]) for r in pal.rows][:4], "about": pal.about.text(),
             "clients_status": ctx.shell.status.clients.text()}
    pal.hide()
    return facts


# ------------------------------------------------------------------ UI5 screens
def check_stage(ctx):
    ctx.ensure("SYN_SCOPE")      # edges are set on "left", so edge banding concerns only two of the three cabinets
    ctx.shell.set_stage("check")
    ctx.shell.check.kind = "all"
    ctx.shell.check.pick("EDGE_BANDING_UNDEFINED")
    ctx.shell.refresh()


def _tree_rows(tree):
    from PySide6 import QtCore, QtGui
    out = []
    root = tree.invisibleRootItem()
    for i in range(min(3, root.childCount())):
        it = root.child(i)
        out.append({"text": it.text(0), "col0": tree.columnWidth(0), "font_pt": tree.font().pointSizeF(),
                    "font_px": tree.font().pixelSize(), "advance": tree.fontMetrics().horizontalAdvance(it.text(0)),
                    "hint": [it.sizeHint(0).width(), it.sizeHint(0).height()],
                    "rect_h": tree.visualItemRect(it).height(), "uniform": tree.uniformRowHeights(),
                    "wrap": tree.wordWrap()})
    return out


def check_check(ctx):
    ctx.rows_debug = _tree_rows(ctx.shell.check.left.tree)
    c = ctx.shell.check
    doc = ctx.shell.context.doc()
    ghosted = sum(1 for o in doc.Objects if getattr(o, "PartID", None) and o.ViewObject.Transparency == 85)
    groups = c.groups()
    facts = {"groups": [(g["code"], g["kind"], g["count"], g["summary"]) for g in groups],
             "labels": [g["label"] for g in groups], "selected": c.selected, "ghosted_boards": ghosted,
             "selection": ctx.shell.context.selection()["instances"], "markers": ctx.shell.overlay.counts()["markers"],
             "refresh_ms": c.last_refresh_ms, "rows": ctx.rows_debug}
    return facts


def check_frame_back(ctx):
    ctx.ensure("SYN_SCOPE")
    ctx.shell.set_stage("check")
    c = ctx.shell.check
    c.pick("EDGE_BANDING_UNDEFINED")
    view = Gui.ActiveDocument.activeView()
    ctx.camera_before = view.getCamera()
    c.frame()
    wait_for(lambda: False, 1.0)           # let the framing animation finish
    ctx.camera_framed = view.getCamera()


def check_frame_check(ctx):
    view = Gui.ActiveDocument.activeView()
    c = ctx.shell.check
    c.back()
    wait_for(lambda: False, 1.0)
    restored = view.getCamera()
    import re as _re

    def pose(cam):
        """Position, orientation, height and focal distance; near/far clipping is recomputed by the engine."""
        fields = {}
        for key in ("position", "orientation", "height", "heightAngle", "focalDistance"):
            m = _re.search(rf"\b{key}\s+([-\d.e ]+)", cam)
            if m:
                fields[key] = [float(x) for x in m.group(1).split()]
        return fields

    a, b = pose(ctx.camera_before), pose(restored)
    same = a.keys() == b.keys() and all(abs(x - y) < 1e-4 * max(1, abs(x)) for k in a for x, y in zip(a[k], b[k]))
    return {"framed_differs": pose(ctx.camera_framed) != a, "back_restores": same, "pose_before": a, "pose_after_back": b}


def check_open_editor(ctx):
    ctx.ensure()
    ctx.shell.set_stage("check")
    c = ctx.shell.check
    c.pick("THICKNESS_ASSUMED")
    group = next(g for g in c.groups() if g["code"] == "THICKNESS_ASSUMED")
    c.open_editor(group)
    Qt.QApplication.processEvents()


def check_open_check(ctx):
    doc = ctx.shell.context.doc()
    return {"stage": ctx.shell.stage, "selection": ctx.shell.context.selection()["instances"],
            "ghost_cleared": not any(getattr(o, "PartID", None) and o.ViewObject.Transparency == 85 for o in doc.Objects)}


def check_filter(ctx):
    ctx.ensure("SYN_OPS")
    ctx.shell.set_stage("check")
    ctx.shell.check.kind = "invalid"
    ctx.shell.check.selected = None
    ctx.shell.refresh()


def check_filter_check(ctx):
    from formamill.ui import issues as im
    facts = {"kinds": sorted({g["kind"] for g in ctx.shell.check.groups()}),
             "counts": im.counts(ctx.shell.context.compiled()), "filter_text": ctx.shell.check.left.kinds.currentText()}
    ctx.shell.check.kind = "all"
    ctx.shell.set_stage("design")
    return facts


# ------------------------------------------------------------------ UI6 screens
def make_stage(ctx, wait=True):
    ctx.ensure()
    ctx.shell.set_stage("make")
    if wait:          # the layout is calculated off the interface thread
        wait_for(lambda: ctx.shell.make.layout() is not None, 120)
    ctx.shell.make.page.tabs.changed.emit("cut")
    ctx.shell.make.page.tabs.set_current("cut")
    ctx.shell.refresh()


def make_check(ctx):
    page = ctx.shell.make.page
    top = page.table.topLevelItem(0)
    facts = {"summary": page.summary.text(), "groups": [page.table.topLevelItem(i).text(0) for i in range(page.table.topLevelItemCount())],
             "first_rows": [[top.child(i).text(c) for c in range(9)] for i in range(min(3, top.childCount()))],
             "job_panel": [w.text() for w in ctx.shell.make.right.findChildren(Qt.QLabel)][:8]}
    return facts


def make_find(ctx):
    make_stage(ctx)
    page = ctx.shell.make.page
    item = page.table.topLevelItem(0).child(0)
    part = item.data(0, 256)
    page._clicked(item, 0)          # rebuilds the table; read the part ID first
    page.tabs.changed.emit("sheets")
    page.tabs.set_current("sheets")
    Qt.QApplication.processEvents()
    ctx.found = part


def make_find_check(ctx):
    page = ctx.shell.make.page
    return {"found": ctx.found, "highlighted_on_sheets": [v.drawing["stock_id"] for v in page.views
                                                          if any(p["part_id"] == ctx.found for p in v.drawing["parts"])],
            "model_selection": ctx.shell.context.selection()}


def make_own_sheets(ctx):
    """A catalogue board is laid out on the maker's sheet, next to the project's sheet for the other boards."""
    _everyday(ctx, "left", [{"action": "SetMaterial", "target": "left", "surface": "body", "material": "EGGER_H3303_ST10_18",
                             "scope": "instance"}])
    make_stage(ctx)
    page = ctx.shell.make.page
    page.tabs.changed.emit("sheets")
    page.tabs.set_current("sheets")
    Qt.QApplication.processEvents()


def make_own_sheets_check(ctx):
    drawn = sorted({(v.drawing["material"], *v.drawing["size"]) for v in ctx.shell.make.page.views})
    ctx.shell.set_stage("design")
    ctx.shell.history("undo")
    assert ("EGGER_H3303_ST10_18", 2_800_000, 2_070_000) in drawn, drawn
    assert ("REF_WHITE_18", 2_440_000, 1_220_000) in drawn, drawn
    return {"drawn": drawn}


def make_export(ctx):
    make_stage(ctx)
    data = ctx.shell.make.start("export_job")
    ctx.operation = data["operation"]
    outputs = ctx.shell.make.outputs
    wait_for(lambda: outputs.tasks[ctx.operation]["state"] not in ("running", "canceling"), 120)
    ctx.shell.make.right.refresh()


def make_export_check(ctx):
    from formamill.ui import make as model
    outputs = ctx.shell.make.outputs
    task = outputs.tasks[ctx.operation]
    entries = model.output_entries(list(outputs.tasks.values()), ctx.shell.context.revision())
    facts = {"state": task["state"], "entry": entries[0], "artifacts": [a["name"] for a in task["artifacts"]]}
    # An edit marks the output as an older revision.
    ctx.shell.apply_commands([{"action": "SetDimension", "target": "left", "field": "depth", "value": 500, "unit": "mm"}],
                             "Edit FormaMill module")
    entries = model.output_entries(list(outputs.tasks.values()), ctx.shell.context.revision())
    facts["after_edit"] = {"state_label": entries[0]["state_label"], "can_retry": entries[0]["can_retry"]}
    ctx.shell.history("undo")
    return facts


def make_render(ctx):
    make_stage(ctx)
    try:
        data = ctx.shell.make.start("render")
        ctx.operation = data["operation"]
        wait_for(lambda: ctx.shell.make.outputs.tasks[ctx.operation]["state"] not in ("running", "canceling"), 300)
        ctx.render_error = None
    except Exception as exc:
        ctx.render_error = str(exc)
        ctx.operation = None
    ctx.shell.make.right.refresh()


def make_render_check(ctx):
    task = ctx.shell.make.outputs.tasks.get(ctx.operation) if ctx.operation else None
    return {"error": ctx.render_error, "state": task and task["state"], "artifacts": task and [a["name"] for a in task["artifacts"]]}


def quote_stage(ctx):
    ctx.ensure()
    ctx.shell.set_stage("quote")
    ctx.shell.refresh()


def quote_check(ctx):
    q = ctx.shell.make.quote
    facts = {"subtotal": q.subtotal.text(), "unpriced": q.unpriced.text(), "excluded": q.excluded.text(),
             "lines": q.table.rowCount()}
    row = next(i for i, line in enumerate(q.lines) if line["sku"] == "REF_WHITE_18")
    q.table.item(row, 3).setText("850")
    Qt.QApplication.processEvents()
    ctx.shell.refresh()
    facts["after_rate"] = {"subtotal": q.subtotal.text(), "unpriced": q.unpriced.text(),
                           "rates": ctx.shell.context.project().get("quote_rates")}
    ctx.shell.history("undo")
    ctx.shell.set_stage("design")
    return facts


# ------------------------------------------------------------------ UI7 screens
def _seed_projects(ctx):
    """Save three synthetic projects (one native, two portable) so Start has a real list with previews."""
    if getattr(ctx, "seeded", False):
        return
    from formamill import fixtures
    from formamill.freecad_host import new_document
    folder = Path(tempfile.mkdtemp(prefix="fm-projects-"))
    for name, factory, suffix in (("Kitchen 厨房", fixtures.syn_f01, ".fmill"), ("Vanity", fixtures.syn_f03, ".FCStd"),
                                  ("Workshop load", fixtures.batch, ".fmill")):
        for doc in list(App.listDocuments()):
            App.closeDocument(doc)
        p = factory()
        p["label"] = name
        doc = new_document(p)
        Gui.activeDocument().activeView().viewAxonometric()
        Gui.SendMsgToActiveView("ViewFit")
        ctx.shell.context.schedule()
        Qt.QApplication.processEvents()
        ctx.shell.saver.ask_path = lambda *_a, n=name, sfx=suffix: str(folder / (n + sfx))
        ctx.shell.saver.save("as")
    for doc in list(App.listDocuments()):
        App.closeDocument(doc)
    ctx.doc = None
    ctx.seeded = folder


def start_list(ctx):
    _seed_projects(ctx)
    ctx.shell.show_home()
    ctx.shell.refresh()


def start_check(ctx):
    page = ctx.shell.page.pages["start"]
    rows = [(r["label"], r["stage"], r["revision"], r["status"], bool(r["thumbnail"])) for r in page.rows]
    page.search.setText("center")
    found = [page.table.topLevelItem(i).text(1) for i in range(page.table.topLevelItemCount())]
    page.search.setText("")
    return {"rows": rows, "search_center": found, "first_run_visible": page.first_run.isVisible()}


def start_new_menu(ctx):
    start_list(ctx)
    page = ctx.shell.page.pages["start"]
    page._new_menu()
    ctx.menu = [a.text() for a in page.new_menu.actions()]
    # Open the menu under its button for the screenshot.
    page.new_menu.setObjectName("FMNewProjectMenu")
    page.new_menu.aboutToShow.disconnect()
    page.new_menu.popup(page.new_button.mapToGlobal(page.new_button.rect().bottomLeft()))
    Qt.QApplication.processEvents()


def start_new_check(ctx):
    page = ctx.shell.page.pages["start"]
    shown = page.new_menu.isVisible()
    page.new_menu.hide()
    page.new_menu.aboutToShow.connect(page._new_menu)
    return {"new_menu": ctx.menu, "menu_open_in_shot": shown}


def empty_model(ctx):
    for doc in list(App.listDocuments()):
        App.closeDocument(doc)
    ctx.doc = None
    from formamill.domain import project
    from formamill.freecad_host import new_document
    ctx.doc = new_document(project("SYN_EMPTY", "Empty room"))
    ctx.shell.set_stage("design")
    ctx.shell.context.schedule()
    Qt.QApplication.processEvents()
    ctx.shell.refresh()


def empty_check(ctx):
    vp = ctx.shell.viewport
    facts = {"offer_visible": vp.empty.isVisible(), "texts": [vp.empty_text.text(), vp.empty_insert.text(), vp.empty_reference.text()],
             "nav_hint_visible": vp.hint.isVisible()}
    # Got it hides the hint and remembers it in the preferences file.
    vp.hint_close.click()
    Qt.QApplication.processEvents()
    stored = ctx.shell.store.get("nav_hint_dismissed")     # the parameter group the preferences are saved in
    facts["after_got_it"] = {"hint_visible": vp.hint.isVisible(), "pref": ctx.shell.prefs.nav_hint_dismissed,
                             "stored": stored}
    ctx.shell.prefs.nav_hint_dismissed = False
    ctx.shell.prefs.save(ctx.shell.store)
    vp.empty_insert.click()
    facts["insert_opens_library"] = ctx.shell.left.isVisible() and ctx.shell.left_tabs_widget.currentIndex() == 0
    for doc in list(App.listDocuments()):
        App.closeDocument(doc)
    ctx.doc = None
    return facts


# ------------------------------------------------------------------ UI8 worst cases
def _worst(ctx, name):
    import runpy
    w = runpy.run_path(str(Path(_os_root()) / "tools" / "ui_probes" / "worstcase.py"))
    from formamill.freecad_host import new_document
    for doc in list(App.listDocuments()):
        App.closeDocument(doc)
    ctx.doc = new_document(w[name]())
    Gui.activeDocument().activeView().viewAxonometric()
    Gui.SendMsgToActiveView("ViewFit")
    ctx.shell.set_stage("design")
    ctx.shell.context.schedule()
    Qt.QApplication.processEvents()
    return ctx.doc


def _os_root():
    import os
    return os.environ["FORMAMILL_ROOT"]


def worst_long(ctx):
    _worst(ctx, "long_names")
    ctx.shell.context.select(["very-long-cabinet-identifier-01"])
    ctx.shell.refresh()


def worst_long_project(ctx):
    _worst(ctx, "long_names")
    Gui.Selection.clearSelection()
    ctx.shell.refresh()


def worst_many(ctx):
    try:
        alive = getattr(ctx, "many_doc", None) is not None and ctx.many_doc.Name in App.listDocuments()
    except ReferenceError:
        alive = False                    # another screen closed it
    if not alive:
        ctx.many_doc = _worst(ctx, "many")
    App.setActiveDocument(ctx.many_doc.Name)
    ctx.shell.context.select(["c-001", "c-002", "c-003"])
    ctx.shell.refresh()


def worst_many_check(ctx):
    c = ctx.shell.context.compiled()
    from formamill.ui.catalog import MATERIAL
    materials = sorted({r["material"] for r in c["parts"]})
    return {"cabinets": len(ctx.shell.context.project()["instances"]), "boards": len(c["parts"]), "issues": len(c["issues"]),
            "materials": materials, "unknown_materials": [m for m in materials if m not in MATERIAL]}


def worst_check_many(ctx):
    worst_many(ctx)
    ctx.shell.set_stage("check")
    ctx.shell.refresh()


def worst_make_many(ctx):
    """200 cabinets: Make answers at once and shows the cut list while the sheets are calculated in the background."""
    worst_many(ctx)
    import time as _t
    started = _t.perf_counter()
    ctx.shell.set_stage("make")
    ctx.shell.refresh()
    ctx.facts = {"make_shown_ms": round((_t.perf_counter() - started) * 1000, 1),
                 "summary": ctx.shell.make.page.summary.text()}


def worst_empty(ctx):
    _worst(ctx, "empty")
    ctx.shell.refresh()


def worst_mixed(ctx):
    ctx.ensure()
    ctx.shell.context.select(["left"], boards=["center/top"])
    ctx.shell.refresh()


def worst_mixed_check(ctx):
    return {"selection": ctx.shell.context.selection(), "inspector_error": ctx.shell.inspector.error}


def worst_canceled(ctx):
    ctx.ensure()
    ctx.shell.set_stage("make")
    data = ctx.shell.make.start("export_job")
    ctx.shell.make.cancel({"operation": data["operation"]})
    wait_for(lambda: ctx.shell.make.outputs.tasks[data["operation"]]["state"] not in ("running", "canceling"), 60)
    ctx.operation = data["operation"]
    ctx.shell.make.right.refresh()


def worst_canceled_check(ctx):
    task = ctx.shell.make.outputs.tasks[ctx.operation]
    ctx.shell.set_stage("design")
    return {"state": task["state"]}


def worst_offscreen(ctx):
    """Panels saved with absurd widths and the window moved off the screen; Reset workspace brings a usable view."""
    ctx.ensure()
    ctx.shell.prefs.layouts["compact"] = {"left": True, "right": True, "left_width": 5000, "right_width": 5000}
    ctx.shell._apply_panels()
    ctx.shell.window.move(-3000, -3000)
    Qt.QApplication.processEvents()
    ctx.before_reset = [ctx.shell.window.x(), ctx.shell.window.y(), ctx.shell.left.width(), ctx.shell.right.width()]
    ctx.shell.reset_workspace()
    ctx.shell.window.showNormal()
    Qt.QApplication.processEvents()


def worst_offscreen_check(ctx):
    w = ctx.shell.window
    screen = w.screen().availableGeometry()
    return {"saved_widths": [5000, 5000], "screens": [[g.x(), g.y(), g.width(), g.height()] for g in
                                                     (sc.availableGeometry() for sc in Qt.QApplication.screens())],
            "before_reset": ctx.before_reset, "after": [w.x(), w.y(), ctx.shell.left.width(), ctx.shell.right.width()],
            "on_screen": screen.intersects(w.frameGeometry())}


def keys(ctx):
    """Real key presses: M switches to Move; typing M into a field does not; Escape returns to Select."""
    from PySide6 import QtCore, QtTest
    ctx.ensure()
    vp = ctx.shell.viewport
    vp.set_tool("select")
    ctx.shell.window.activateWindow()
    vp.port.setFocus()
    QtTest.QTest.keyClick(vp.port, QtCore.Qt.Key_M)
    Qt.QApplication.processEvents()
    after_m = vp.tool
    QtTest.QTest.keyClick(vp.port, QtCore.Qt.Key_Escape)
    Qt.QApplication.processEvents()
    after_escape = vp.tool
    ctx.shell.context.select(["center"])
    ctx.shell.inspector.refresh(force=True)
    w = field(ctx, "FMSize_width")
    w.edit.setFocus()
    QtTest.QTest.keyClick(w.edit, QtCore.Qt.Key_M)
    Qt.QApplication.processEvents()
    ctx.facts = {"after_M": after_m, "after_Escape": after_escape, "typing_M_in_field_tool": vp.tool,
                 "field_text": w.edit.text()}
    w.set_value(w.value)


def facts_check(ctx):
    facts = dict(getattr(ctx, "facts", {}))
    ctx.facts = {}
    return facts


def undo_check(ctx):
    """Facts recorded by the setup, then undo the edit the screenshot showed."""
    facts = dict(getattr(ctx, "facts", {}))
    ctx.facts = {}
    ctx.shell.history("undo")
    facts["undone"] = True
    ctx.shell.refresh()
    return facts


def outliner_sync(ctx):
    """Selecting in the Outliner selects in the model, and the reverse."""
    ctx.ensure()
    _left_tab(ctx, "tab.outliner")
    view = ctx.shell.outliner
    view.refresh()
    item = next(i for i in view._items() if i.data(0, 256) == ("cabinet", "right"))
    view.tree.clearSelection()
    item.setSelected(True)
    Qt.QApplication.processEvents()
    model_side = ctx.shell.context.selection()["instances"]
    ctx.shell.context.select(["left"])
    Qt.QApplication.processEvents()
    ctx.shell.refresh()
    tree_side = [i.data(0, 256) for i in view.tree.selectedItems()]
    ctx.facts = {"outliner_to_model": model_side, "model_to_outliner": tree_side}


def outliner_sync_check(ctx):
    return dict(getattr(ctx, "facts", {}))



def settings_menu(ctx):
    """Settings in the top bar: theme, density, units, navigation presets, language, the assistant and connections,
    Reset workspace and engineering mode; the Navigation submenu is opened."""
    ctx.ensure()
    top = ctx.shell.top
    menu = top.settings_menu
    ctx.shell.fill_settings_menu()
    from PySide6 import QtCore
    # Right-aligned under the button, inside the window, as Qt places a button menu at the window's right edge.
    menu.popup(top.settings.mapToGlobal(top.settings.rect().bottomRight()) - QtCore.QPoint(menu.sizeHint().width(), 0))
    Qt.QApplication.processEvents()
    sub = next(m for m in menu.findChildren(Qt.QMenu) if m.objectName() == "FMSettings_navigation")
    act = sub.menuAction()
    rect = menu.actionGeometry(act)
    # The settings button sits at the right edge, so the submenu opens to the left of the menu.
    sub.popup(menu.mapToGlobal(rect.topLeft()) - QtCore.QPoint(sub.sizeHint().width() + 2, 0))
    Qt.QApplication.processEvents()
    ctx.facts = {"menu": [a.text() for a in menu.actions() if a.text()],
                 "navigation": [(a.text(), a.isChecked()) for a in sub.actions()],
                 "open": [menu.isVisible(), sub.isVisible()]}


def settings_menu_check(ctx):
    facts = dict(ctx.facts)
    ctx.facts = {}
    for m in ctx.shell.top.settings_menu.findChildren(Qt.QMenu):
        m.hide()
    ctx.shell.top.settings_menu.hide()
    return facts

SCREENS = {
    "start": (start, start_first_run_check),
    "design": (design, None),
    "selected": (selected, None),
    "save-failed": (save_failed, save_failed_check),
    "engineering": (engineering, engineering_check),
    "saved": (saved, save_check),
    "unsaved": (unsaved, save_check),
    "comfortable": (comfortable, comfortable_check),
    "icons": (icons, None),
    "inspector-project": (inspector_project, None),
    "inspector-cabinet": (inspector_cabinet, None),
    "inspector-board": (inspector_board, None),
    "inspector-run": (inspector_run, None),
    "inspector-linked": (inspector_linked, None),
    "staged": (staged, staged_check),
    "edit-undo": (edit_undo, edit_undo_check),
    "linked-edit": (linked_edit, linked_edit_check),
    "outliner": (outliner_sync, outliner_sync_check),
    "run-resize": (run_resize, undo_check),
    "scope": (scope_apply, undo_check),
    "board-edges": (board_edges, facts_check),
    "board-ops": (board_ops, board_ops_check),
    "action-bar": (selected_bar, selected_bar_check),
    "settings": (settings_menu, settings_menu_check),
    "context": (context_enter, context_check),
    "label-edit": (label_edit, label_edit_check),
    "measurements": (measurements, undo_check),
    "pushpull": (pushpull, undo_after),
    "move": (move_tool, undo_after),
    "plan": (plan_view, view_reset),
    "elevation": (elevation_view, view_reset),
    "completeness": (completeness, completeness_check),
    "navigation": (nav_presets, facts_check),
    "palette": (palette_commands, palette_check),
    "palette-ask": (palette_ask, palette_ask_check),
    "proposal": (proposal_ready, proposal_check),
    "cant-apply": (cant_apply, proposal_check),
    "out-of-date": (out_of_date, out_of_date_check),
    "applied": (applied, applied_check),
    "applied-not-saved": (applied_not_saved, applied_not_saved_check),
    "result-unknown": (result_unknown, result_unknown_check),
    "external": (external, external_check),
    "client-project": (client_project, client_project_check),
    "client-on-projects": (client_on_projects, client_on_page_check),
    "client-on-quote": (client_on_quote, client_on_page_check),
    "client-on-make": (client_on_make, client_on_page_check),
    "room-fit": (room_fit, room_fit_check),
    "everyday-wardrobe": (everyday_wardrobe, _everyday_check),
    "everyday-corner": (everyday_corner, _everyday_check),
    "everyday-buttons": (everyday_buttons, everyday_buttons_check),
    "plan-steps": (plan_steps, plan_steps_check),
    "edit-values": (edit_values, edit_values_check),
    "activity": (activity_tab, activity_check),
    "no-model": (no_model, no_model_check),
    "check": (check_stage, check_check),
    "check-frame": (check_frame_back, check_frame_check),
    "check-open": (check_open_editor, check_open_check),
    "check-filter": (check_filter, check_filter_check),
    "make": (make_stage, make_check),
    "make-own-sheets": (make_own_sheets, make_own_sheets_check),
    "make-find": (make_find, make_find_check),
    "make-export": (make_export, make_export_check),
    "make-render": (make_render, make_render_check),
    "quote": (quote_stage, quote_check),
    "start-list": (start_list, start_check),
    "start-new": (start_new_menu, start_new_check),
    "empty-model": (empty_model, empty_check),
    "worst-long": (worst_long, None),
    "worst-long-project": (worst_long_project, None),
    "worst-many": (worst_many, worst_many_check),
    "worst-many-check": (worst_check_many, None),
    "worst-many-make": (worst_make_many, facts_check),
    "worst-empty": (worst_empty, None),
    "worst-mixed": (worst_mixed, worst_mixed_check),
    "worst-canceled": (worst_canceled, worst_canceled_check),
    "worst-offscreen": (worst_offscreen, worst_offscreen_check),
    "keys": (keys, facts_check),
}
