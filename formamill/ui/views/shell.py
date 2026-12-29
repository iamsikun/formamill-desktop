"""FormaMill's own window chrome inside the engine's main window (ADR-003).

Simple mode (the default in the packaged app): a top bar with the project, revision and save state, the stage switcher,
undo, redo and settings; a left panel with tabs; a right panel; a status bar; and the model in a tab-less MDI area.
Engineering mode hides all of that and restores the engine's own toolbars, docks, status widgets and tabbed MDI area,
exactly as UI0 proved.
"""
from __future__ import annotations

import json

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import REFRESH_HOOKS, language_code, ui_text
from .. import state as models
from . import theme
from .context import Context
from .saving import Saver
from .widgets import Tabs, key_hint, label, restyle, set_prop

PARAM = "User parameter:BaseApp/Preferences/Mod/FormaMill"
UI_PARAM = PARAM + "/UI"
OWN = "FM"          # object-name prefix of every FormaMill widget



class ParamStore:
    """The preferences dict interface over a FreeCAD parameter group."""

    def __init__(self, path=UI_PARAM):
        self.group = App.ParamGet(path)

    def get(self, key, default=None):
        value = self.group.GetString(key, "")
        return value or default

    def __setitem__(self, key, value):
        self.group.SetString(key, value)


def engineering_mode():
    return App.ParamGet(PARAM).GetBool("EngineeringMode", False)


class TopBar(Qt.QToolBar):
    def __init__(self, shell):
        super().__init__("FormaMill")
        self.shell = shell
        self.setObjectName("FMTopBar")
        self.setMovable(False)
        self.setFloatable(False)
        self.setIconSize(QtCore.QSize(18, 18))
        self.toggleViewAction().setVisible(False)
        self.left_toggle = self._icon_button("library", shell.toggle_left, "panel.left.toggle")
        self.addWidget(self.left_toggle)
        self.project = Qt.QToolButton(objectName="FMProject")
        self.project.setProperty("user_data", True)       # the project's own name
        self.project.setPopupMode(Qt.QToolButton.InstantPopup)
        self.project.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.project.setLayoutDirection(QtCore.Qt.RightToLeft)      # name first, chevron after it
        self.project_menu = Qt.QMenu(self.project)
        self.project_menu.aboutToShow.connect(shell.fill_project_menu)
        self.project.setMenu(self.project_menu)
        self.addWidget(self.project)
        self.revision = label("", None)
        self.revision.setObjectName("FMRevision")
        self.addWidget(self.revision)
        self.addWidget(self._stretch())
        stages = Qt.QWidget(objectName="FMStages")
        stages.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        row = Qt.QHBoxLayout(stages)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.stage_group = Qt.QButtonGroup(self)
        self.stage_buttons = {}
        for stage in models.STAGES:
            b = Qt.QToolButton(objectName="FMStage")
            b.setCheckable(True)
            b.setAccessibleName(stage)
            b.clicked.connect(lambda _=False, s=stage: shell.set_stage(s))
            self.stage_group.addButton(b)
            self.stage_buttons[stage] = b
            row.addWidget(b)
        self.addWidget(stages)
        self.photo = self._icon_button("render", lambda: shell.actions.render(), "make.render")
        self.photo.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.addWidget(self.photo)
        self.addWidget(self._stretch())
        self.extra = Qt.QHBoxLayout()          # the palette field joins here (UI4)
        holder = Qt.QWidget()
        holder.setLayout(self.extra)
        self.extra.setContentsMargins(0, 0, 0, 0)
        self.addWidget(holder)
        self.undo = self._icon_button("undo", lambda: shell.history("undo"), "undo")
        self.redo = self._icon_button("redo", lambda: shell.history("redo"), "redo")
        self.settings = self._icon_button("settings", None, "settings")
        self.settings.setPopupMode(Qt.QToolButton.InstantPopup)
        self.settings_menu = Qt.QMenu(self.settings)
        self.settings_menu.aboutToShow.connect(shell.fill_settings_menu)
        self.settings.setMenu(self.settings_menu)
        for w in (self.undo, self.redo, self.settings):
            self.addWidget(w)
        self.right_toggle = self._icon_button("inspector", shell.toggle_right, "panel.right.toggle")
        self.addWidget(self.right_toggle)

    def _stretch(self):
        spacer = Qt.QWidget()
        spacer.setSizePolicy(Qt.QSizePolicy.Expanding, Qt.QSizePolicy.Preferred)
        return spacer

    def _icon_button(self, name, callback, tip_key):
        b = Qt.QToolButton(objectName="FMIconButton")
        b.setProperty("icon_name", name)
        b.setProperty("tip_key", tip_key)
        b.setIconSize(QtCore.QSize(18, 18))
        if callback:
            b.clicked.connect(lambda _=False: self.shell.guard(callback))
        return b

    def retheme(self):
        for b in self.findChildren(Qt.QToolButton):
            if b.property("icon_name"):
                b.setIcon(theme.icon(b.property("icon_name"), "text2", 18))
        self.project.setIcon(theme.icon("chevron", "text3", 12))

    def retranslate(self):
        self.photo.setText(ui_text("render.short"))
        for b in self.findChildren(Qt.QToolButton):
            if b.property("tip_key"):
                b.setToolTip(ui_text(b.property("tip_key")))
                b.setAccessibleName(ui_text(b.property("tip_key")))


class StatusWidgets:
    """Hint, Measurements box, units, issues, trust state and connected AI clients."""

    def __init__(self, shell, bar):
        self.shell = shell
        self.hint = label("", None)
        self.hint.setObjectName("FMHint")
        self.measure_label = label("", None)
        self.measure_label.setObjectName("FMMeasureLabel")
        self.measure = Qt.QLineEdit(objectName="FMMeasurements")
        self.measure.returnPressed.connect(lambda: shell.guard(shell.measurements_entered))
        self.units = label("", None)
        self.units.setObjectName("FMUnits")
        self.issues = Qt.QPushButton(objectName="FMStatusIssues")
        self.issues.setProperty("link", True)
        self.issues.setProperty("tone", "warn")
        self.issues.setIconSize(QtCore.QSize(14, 14))
        self.issues.clicked.connect(lambda: shell.set_stage("check"))
        self.trust = label("", None, "warn")
        self.trust.setObjectName("FMTrust")
        self.clients = label("", None)
        self.clients.setObjectName("FMClientState")
        self.drafts = Qt.QPushButton(objectName="FMDrafts")
        self.drafts.setProperty("link", True)
        self.drafts.clicked.connect(self._stop_drafts)
        bar.addWidget(self.hint, 1)
        for w in (self.measure_label, self.measure, self.units, self.issues, self.trust, self.clients, self.drafts):
            bar.addPermanentWidget(w)
        self.widgets = [self.hint, self.measure_label, self.measure, self.units, self.issues, self.trust, self.clients, self.drafts]

    def _service(self):
        controller = self.shell.assistant
        return controller.service if controller is not None else None

    def _stop_drafts(self):
        if service := self._service():
            service.stop_drafts()
        self.drafts.hide()

    def update(self, compiled, clients, prefs):
        lang = language_code()
        status = models.status_bar(compiled, clients, lang)
        self.hint.setText(self.shell.hint_text or ui_text("status.hint.default"))
        self.measure_label.setText(ui_text(self.shell.measure_caption or "measurements"))
        self.measure.setToolTip(ui_text("measurements.tip"))
        self.measure.setAccessibleName(ui_text("measurements"))
        self.units.setText(ui_text(f"unit.{prefs.units}"))
        self.issues.setVisible(compiled is not None)
        self.issues.setText(status["issues"] or "")
        self.issues.setIcon(theme.icon("warn", "warn", 14))
        self.trust.setText(status["trust"])
        self.trust.setToolTip(status["trust_tip"])
        self.clients.setText(status["clients"])
        service = self._service()
        left = sum(service.drafts.values()) if service is not None else 0
        self.drafts.setText(ui_text("status.drafts", n=left))
        self.drafts.setVisible(left > 0)
        for widget in (self.units, self.trust, self.clients, self.measure_label):
            widget.setMinimumWidth(widget.sizeHint().width())
        # With no project open (Start), the model hint and the Measurements box have nothing to act on.
        modelling = compiled is not None and self.shell.stage != "start"
        for widget in (self.hint, self.measure_label, self.measure, self.units):
            widget.setVisible(modelling)


class StagePage(Qt.QWidget):
    """The central page for stages that replace the model (Quote, Make) and for Start."""

    def __init__(self):
        super().__init__(objectName="FMStage")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.stack = Qt.QStackedWidget()
        layout.addWidget(self.stack)
        self.pages = {}

    def show_page(self, name):
        self.stack.setCurrentWidget(self.pages[name])


class MainShell(QtCore.QObject):
    def __init__(self, actions):
        window = Gui.getMainWindow()
        super().__init__(window)
        self.window, self.actions = window, actions
        self.context = Context(self)
        from .overlay import Overlay
        self.overlay = Overlay()
        self.inspector = None
        self.viewport = None
        self.palette = None
        self.assistant = None
        self.saver = Saver(self.context, actions, window)
        self.store = ParamStore()
        self.prefs = models.Preferences.load(self.store)
        self.stage = "design"
        self.hint_text = None
        self.measure_caption = None
        self.measure_handler = None
        self.panels = {"left": {}, "right": {}}     # stage -> widget
        self.left_tabs = []                         # (key, widget, icon) in the Design stage
        self.page_for_stage = {}
        self.hidden_stock = {"toolbars": [], "docks": [], "status": []}
        self.shortcut_backup = {}
        self._engineering = None
        self._apply_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._apply_timer.timeout.connect(self.apply)
        self._refresh_timer = QtCore.QTimer(self, singleShot=True, interval=0)
        self._refresh_timer.timeout.connect(self.refresh)
        self._build()
        self.context.changed.connect(self._refresh_timer.start)
        self.context.selection_changed.connect(self._refresh_timer.start)
        REFRESH_HOOKS.append(self.retranslate)
        theme.THEME_HOOKS.append(self.retheme)
        Qt.QApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.apply_theme())
        window.installEventFilter(self)

    # ------------------------------------------------------------------ construction
    def _build(self):
        w = self.window
        self.top = TopBar(self)
        w.addToolBar(QtCore.Qt.TopToolBarArea, self.top)
        self.left = Qt.QDockWidget(w, objectName="FMLeft")
        self.left.setFeatures(Qt.QDockWidget.NoDockWidgetFeatures)
        self.left.setTitleBarWidget(Qt.QWidget())
        self.left_stack = Qt.QStackedWidget(objectName="FMLeftPanel")
        self.left_tabs_widget = Tabs("FMLeftTabs")
        self.left_stack.addWidget(self.left_tabs_widget)
        self.left.setWidget(self.left_stack)
        self.right = Qt.QDockWidget(w, objectName="FMRight")
        self.right.setFeatures(Qt.QDockWidget.NoDockWidgetFeatures)
        self.right.setTitleBarWidget(Qt.QWidget())
        self.right_stack = Qt.QStackedWidget(objectName="FMRightPanel")
        self.right.setWidget(self.right_stack)
        w.addDockWidget(QtCore.Qt.LeftDockWidgetArea, self.left)
        w.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.right)
        self.status = StatusWidgets(self, w.statusBar())
        self.page = StagePage()
        self.page_window = None
        self.actions_save = []
        for key, seq, mode in (("cmd.save", QtGui.QKeySequence.Save, "save"),
                               ("cmd.save_as", QtGui.QKeySequence.SaveAs, "as")):
            action = QtGui.QAction(w)
            action.setObjectName(f"FMAction_{mode}")
            action.setShortcut(seq)
            action.setShortcutContext(QtCore.Qt.ApplicationShortcut)
            action.triggered.connect(lambda _=False, m=mode: self.guard(lambda: self.saver.save(m)))
            w.addAction(action)
            self.actions_save.append(action)

    def add_left_tab(self, key, widget, icon_name):
        self.left_tabs.append((key, widget, icon_name))
        self.left_tabs_widget.addTab(widget, "")
        widget.setProperty("tab_key", key)
        self.retranslate()

    def set_panel(self, side, stage, widget):
        stack = self.left_stack if side == "left" else self.right_stack
        if stack.indexOf(widget) < 0:
            stack.addWidget(widget)
        self.panels[side][stage] = widget

    def add_page(self, name, widget, stage=None):
        self.page.pages[name] = widget
        self.page.stack.addWidget(widget)
        if stage:
            self.page_for_stage[stage] = name

    # ------------------------------------------------------------------ mode
    def schedule(self):
        self._apply_timer.start()

    def apply(self):
        engineering = engineering_mode()
        w = self.window
        mdi = w.findChild(Qt.QMdiArea)
        if engineering:
            self._restore_stock(mdi)
            # FormaMill's floating view controls and overlay labels belong to the FormaMill window, not the stock one.
            for widget in getattr(self.viewport, "floating", ()):
                widget.hide()
            if self.page_window is not None:
                self.page_window.hide()            # Start, Check, Quote and Make pages are FormaMill pages
            overlay = getattr(self, "overlay", None)
            if overlay is not None:
                overlay.clear("labels", "selection")
        else:
            self._hide_stock(mdi)
        for widget in (self.top, self.left, self.right, *self.status.widgets):
            widget.setVisible(not engineering)
        if not engineering:
            self._apply_panels()
        if self._engineering != engineering:
            self._engineering = engineering
            self.apply_theme()
            self._shortcuts(engineering)
            locale = getattr(self.actions, "locale", None)
            if locale is not None:
                locale.watch_application(engineering)
        if mdi is not None and not getattr(self, "_watching", False):
            mdi.subWindowActivated.connect(lambda *_: self.schedule())
            self._watching = True
        self.refresh()

    def _hide_stock(self, mdi):
        w = self.window
        for bar in w.findChildren(Qt.QToolBar):
            if bar is not self.top and bar.isVisible() and not bar.objectName().startswith(OWN):
                bar.hide()
        for dock in w.findChildren(Qt.QDockWidget):
            if dock in (self.left, self.right):
                continue
            if not dock.property("fm_kept_hidden"):
                # A stock dock (model tree, properties, the engineering AI clients panel) that shows itself later, e.g. when
                # a request arrives, is hidden again outside engineering mode.
                dock.setProperty("fm_kept_hidden", True)
                dock.visibilityChanged.connect(
                    lambda visible, d=dock: visible and not engineering_mode() and QtCore.QTimer.singleShot(0, d.hide))
            if dock.isVisible():
                dock.hide()
        sb = w.statusBar()
        for child in sb.findChildren(Qt.QWidget, options=QtCore.Qt.FindDirectChildrenOnly):
            if child not in self.status.widgets and child.isVisible() and child.metaObject().className() != "QSizeGrip":
                child.hide()
                if child not in self.hidden_stock["status"]:
                    self.hidden_stock["status"].append(child)
        if mdi is not None:
            if mdi.viewMode() != Qt.QMdiArea.SubWindowView:
                mdi.setViewMode(Qt.QMdiArea.SubWindowView)
            active = mdi.activeSubWindow()
            wanted = self.page_window if (self.stage in self.page_for_stage or self.stage == "start") else None
            target = wanted if wanted is not None and wanted in mdi.subWindowList() else active
            for sub in mdi.subWindowList():
                if sub is self.page_window and wanted is None and not sub.isVisible():
                    continue           # the stage page stays hidden while the stage shows the model
                if not sub.windowFlags() & QtCore.Qt.FramelessWindowHint:
                    sub.setWindowFlags(QtCore.Qt.FramelessWindowHint)
            if target is not None:
                # Only the window on show is maximized, as the area restores the others. Maximizing them all in turn
                # activated each one, which scheduled the next layout pass: with two windows it never ended.
                if mdi.activeSubWindow() is not target:
                    mdi.setActiveSubWindow(target)
                if not target.isMaximized():
                    target.showMaximized()
                target.raise_()
        for action in w.menuBar().actions():
            menu = action.menu()
            names = {action.text().replace("&", ""), (menu.objectName() if menu else "").replace("&", "")}
            if not action.text().strip() or names & {"Macro", "Tools", "宏", "工具", "巨集"}:
                action.setVisible(False)

    def _restore_stock(self, mdi):
        w = self.window
        for name in ("File", "Edit", "Workbench", "View", "Structure", "FormaMill"):
            for bar in w.findChildren(Qt.QToolBar, name):
                bar.show()
        for dock in w.findChildren(Qt.QDockWidget):
            if dock.objectName() in ("Model", "Report view", "FormaMillDesignAssistant"):
                dock.show()
            if dock.objectName() == "Model":
                for child in dock.findChildren(Qt.QWidget):
                    if child.metaObject().className() == "Gui::PropertyView":
                        child.setVisible(True)
        for child in self.hidden_stock["status"]:
            child.show()
        self.hidden_stock["status"] = []
        if mdi is not None and mdi.viewMode() != Qt.QMdiArea.TabbedView:
            for sub in mdi.subWindowList():
                sub.setWindowFlags(QtCore.Qt.SubWindow)
                sub.showMaximized()
            mdi.setViewMode(Qt.QMdiArea.TabbedView)
        for action in w.menuBar().actions():
            action.setVisible(True)

    def _shortcuts(self, engineering):
        """FormaMill's Save owns Cmd/Ctrl+S in simple mode; the engine's commands get them back otherwise."""
        for name in ("Std_Save", "Std_SaveAs"):
            command = Gui.Command.get(name)
            for action in (command.getAction() if command else ()):
                if engineering:
                    if name in self.shortcut_backup:
                        action.setShortcut(self.shortcut_backup[name])
                else:
                    self.shortcut_backup.setdefault(name, action.shortcut())
                    action.setShortcut(QtGui.QKeySequence())
        for action in self.actions_save:
            action.setEnabled(not engineering)
        for shortcut in getattr(self.viewport, "shortcut_objects", ()):
            shortcut.setEnabled(not engineering)    # the engine's own keys work in engineering mode

    def toggle_engineering(self):
        params = App.ParamGet(PARAM)
        params.SetBool("EngineeringMode", not params.GetBool("EngineeringMode", False))
        self.apply()

    # ------------------------------------------------------------------ theme, density, layout
    def apply_theme(self):
        if engineering_mode():
            theme.restore(self.window)
            self._set_view_background(None)
            return
        resolved = self.prefs.resolved_theme(theme.system_dark())
        theme.apply(self.window, resolved, self.prefs.density)
        self._set_view_background(resolved)
        self._set_view_selection(resolved)

    def _set_view_background(self, resolved):
        view = App.ParamGet("User parameter:BaseApp/Preferences/View")
        if resolved is None:
            return
        from .. import tokens
        colour = tokens.view_background(resolved)
        view.SetBool("Simple", True)
        view.SetBool("Gradient", False)
        view.SetBool("RadialGradient", False)
        # Open 3D views observe this parameter group and repaint with the new flat colour.
        view.SetUnsigned("BackgroundColor", colour)

    def _set_view_selection(self, resolved):
        """Selection in the model uses the selection token (blue, as SketchUp users expect); preselection a lighter
        tint of it. The engine's defaults are green and yellow."""
        from .. import tokens
        view = App.ParamGet("User parameter:BaseApp/Preferences/View")
        view.SetUnsigned("SelectionColor", tokens.view_background_role(resolved, "sel"))
        view.SetUnsigned("HighlightColor", tokens.view_background_role(resolved, "sel_hover"))

    def set_theme(self, value):
        self.prefs.theme = value
        self.prefs.save(self.store)
        self.apply_theme()

    def set_density(self, value):
        self.prefs.density = value
        self.prefs.save(self.store)
        self.apply_theme()
        self._apply_panels()

    def retheme(self):
        self.top.retheme()
        for i, (_key, _widget, icon_name) in enumerate(self.left_tabs):
            self.left_tabs_widget.setTabIcon(i, theme.icon(icon_name, "text2", 14))
        self.refresh()

    def _tier(self):
        size = self.window.size()
        return models.window_tier(size.width(), size.height())

    def _apply_panels(self):
        from .. import tokens
        d = tokens.DENSITY[self.prefs.density]
        layout = self.prefs.layouts.get(self._tier(), {})
        left_on = layout.get("left", self._tier() != "reduced")
        right_on = layout.get("right", True)
        if self.stage == "start":
            left_on = right_on = False    # Start has its own layout (canvas screen 7)
        if self._tier() == "reduced" and left_on and right_on:
            left_on = False     # one side panel at a time below 1280 x 720
        self.left.setVisible(left_on and not engineering_mode())
        self.right.setVisible(right_on and not engineering_mode())
        self.window.resizeDocks([self.left, self.right], [layout.get("left_width", d["left"]),
                                                          layout.get("right_width", d["right"])], QtCore.Qt.Horizontal)

    def _remember_layout(self):
        tier = self._tier()
        self.prefs.layouts[tier] = {"left": self.left.isVisible(), "right": self.right.isVisible(),
                                    "left_width": self.left.width(), "right_width": self.right.width()}
        self.prefs.save(self.store)

    def toggle_left(self):
        self.left.setVisible(not self.left.isVisible())
        if self._tier() == "reduced" and self.left.isVisible():
            self.right.hide()
        self._remember_layout()

    def toggle_right(self):
        self.right.setVisible(not self.right.isVisible())
        if self._tier() == "reduced" and self.right.isVisible():
            self.left.hide()
        self._remember_layout()

    def reset_workspace(self):
        """Restore a usable layout without touching the document."""
        self.prefs.layouts = {}
        self.prefs.save(self.store)
        if self.window.isMaximized() or self.window.isFullScreen():
            pass
        else:
            screen = self.window.screen().availableGeometry()
            self.window.setGeometry(screen.adjusted(20, 20, -20, -20))
        self.left_tabs_widget.setCurrentIndex(0)
        self.set_stage("design")
        self._apply_panels()

    def eventFilter(self, obj, event):
        if obj is self.window and event.type() == QtCore.QEvent.Resize and not engineering_mode():
            QtCore.QTimer.singleShot(0, self._apply_panels)
        return False

    # ------------------------------------------------------------------ stages
    stage_hooks = []

    def set_stage(self, stage):
        if stage not in models.STAGES:
            return
        changed = stage != self.stage
        leaving_start = self.stage == "start"
        self.stage = stage
        self._remember_stage(stage)
        if leaving_start:
            self._apply_panels()
        if changed:
            for hook in list(self.stage_hooks):
                hook(stage)
        self._show_central(self.page_for_stage.get(stage))
        self.refresh()

    def _remember_stage(self, stage):
        """The Start list shows each project's last stage."""
        doc = self.context.doc()
        record = self.context.saves.records.get(doc) if doc else None
        if record is not None and record.path:
            stages = self.prefs.layouts.setdefault("project_stages", {})
            if stages.get(record.path) != stage:
                stages[record.path] = stage
                self.prefs.save(self.store)

    def _show_central(self, page):
        mdi = self.window.findChild(Qt.QMdiArea)
        if mdi is None:
            return
        if page is None:
            target = next((s for s in mdi.subWindowList() if s is not self.page_window
                           and s.widget() is not None), None)
            if target is not None:
                mdi.setActiveSubWindow(target)
                target.showMaximized()
                if self.page_window is not None and self.page_window in mdi.subWindowList():
                    # Hide the stage page instead of leaving it maximized (and painted, in its last language) behind
                    # the model.
                    self.page_window.hide()
            return
        if self.page_window is None or self.page_window not in mdi.subWindowList():
            self.page_window = mdi.addSubWindow(self.page)
            self.page_window.setWindowFlags(QtCore.Qt.FramelessWindowHint)
            self.page_window.setAttribute(QtCore.Qt.WA_DeleteOnClose, False)
        self.page.show_page(page)
        self.page_window.setWindowTitle(ui_text(f"stage.{self.stage}") if self.stage in models.STAGES
                                        else ui_text("start.page"))
        self.page_window.showMaximized()
        mdi.setActiveSubWindow(self.page_window)

    def show_home(self):
        if "start" in self.page.pages:
            self.stage = "start"
            self._show_central("start")
            self._apply_panels()
            self.refresh()

    # ------------------------------------------------------------------ refresh
    def refresh(self):
        if engineering_mode():
            return
        lang = language_code()
        doc = self.context.doc()
        compiled = self.context.compiled() if doc else None
        p = self.context.project() if doc else None
        name = p["label"] if p else ui_text("no.project")
        # A long project name is elided (full name on hover) so it never pushes Undo, Redo and Settings off the bar.
        limit = max(160, self.window.width() // 4)
        self.top.project.setText(self.top.project.fontMetrics().elidedText(name, QtCore.Qt.ElideRight, limit))
        self.top.project.setToolTip(name)
        if doc is not None:
            revision = compiled["revision"] if compiled else self.context.revision()
            info = self.context.saves.describe(doc, revision, lang)
            self.top.revision.setText(f"{ui_text('rev', rev=models.revision_label(revision))} · {info['label']}")
            self.top.revision.setToolTip(info["tooltip"])
            set_prop(self.top.revision, "state", info["state"])
        else:
            self.top.revision.setText("")
            self.top.revision.setToolTip("")
        for pill in models.stage_pills(compiled, lang):
            b = self.top.stage_buttons[pill["stage"]]
            b.setText(pill["label"] + (f"  {pill['badge']}" if pill["badge"] and pill["stage"] == "check" else ""))
            b.setToolTip(pill["label"] + (f" · {pill['badge']}" if pill["badge"] else ""))
            b.setChecked(pill["stage"] == self.stage)
            if self.stage == "start":
                self.top.stage_group.setExclusive(False)
                b.setChecked(False)
                self.top.stage_group.setExclusive(True)
            b.setEnabled(doc is not None)
        self.top.undo.setEnabled(bool(doc and doc.UndoCount))
        self.top.photo.setEnabled(bool(doc and compiled))
        self.top.redo.setEnabled(bool(doc and doc.RedoCount))
        stage = self.stage if self.stage in models.STAGES else "design"
        left = self.panels["left"].get(stage)
        self.left_stack.setCurrentWidget(left or self.left_tabs_widget)
        right = self.panels["right"].get(stage)
        if right is not None:
            self.right_stack.setCurrentWidget(right)
        self.status.update(compiled, self.connected_clients(), self.prefs)
        for hook in list(self.refresh_hooks):
            hook()

    refresh_hooks = []

    def connected_clients(self):
        dock = self.actions.assistant_dock
        return len(dock.pairings) if dock else 0

    def copy_request(self, words):
        """Put a request on the clipboard for the user's own AI client, with the project, revision and selection."""
        p = self.context.project()
        if p is not None:
            chosen = self.context.selection()
            ids = ", ".join(chosen["instances"] or chosen["boards"]) or "—"
            words = (words.strip() + "\n\n" if words.strip() else "") + ui_text(
                "clients.request", project=p["label"], rev=self.context.revision()[:6], ids=ids)
        Qt.QApplication.clipboard().setText(words)
        self.window.statusBar().showMessage(ui_text("clients.copied"), 6000)

    def install_palette_field(self):
        field = Qt.QPushButton(objectName="FMPaletteField")
        field.setIcon(theme.icon("search", "text3", 14))
        field.clicked.connect(lambda: self.guard(self.palette.open))
        self.top.extra.addWidget(field)
        self.palette_field = field

        def text():
            field.setText(ui_text("palette.field") + "    " + key_hint("Ctrl+K"))
            field.setAccessibleName(ui_text("palette.field"))
        self.refresh_hooks.append(text)
        self.settings_hooks.append(lambda menu: menu.addAction(ui_text("cmd.ai_clients")).triggered.connect(
            lambda: self.guard(self.client_settings)))

    def show_activity(self):
        for i, (key, _w, _icon) in enumerate(self.left_tabs):
            if key == "tab.activity":
                self.left.show()
                self.left_tabs_widget.setCurrentIndex(i)

    def client_settings(self):
        """Settings › AI clients: pairing and disconnecting live here, not in the model view."""
        dock = self.actions.assistant_dock
        if dock is None:
            return
        menu = Qt.QMenu(self.window)
        menu.addAction(ui_text("assist.connect")).triggered.connect(lambda: self.guard(dock.connect_dialog))
        disconnect = menu.addAction(ui_text("assist.disconnect"))
        disconnect.setEnabled(bool(dock.pairings))
        disconnect.triggered.connect(lambda: self.guard(dock.disconnect_all))
        menu.exec(QtGui.QCursor.pos())
        self.refresh()

    def retranslate(self):
        self.top.retranslate()
        for i, (key, _widget, _icon) in enumerate(self.left_tabs):
            self.left_tabs_widget.setTabText(i, ui_text(key))
        if self.page_window is not None:
            # Start included: a hidden page keeps its title, and it must follow the language too.
            self.page_window.setWindowTitle(ui_text(f"stage.{self.stage}") if self.stage in models.STAGES
                                            else ui_text("start.page"))
        self.refresh()

    # ------------------------------------------------------------------ menus and commands
    def fill_project_menu(self):
        menu = self.top.project_menu
        menu.clear()
        docs = [App.getDocument(n) for n in App.listDocuments()]
        if docs:
            header = menu.addAction(ui_text("open.documents"))
            header.setEnabled(False)
            for doc in docs:
                act = menu.addAction(doc.Label)
                act.setCheckable(True)
                act.setChecked(doc is App.ActiveDocument)
                act.triggered.connect(lambda _=False, name=doc.Name: self._activate(name))
            menu.addSeparator()
        for key, callback in (("start.page", self.show_home), ("cmd.new", lambda: self.actions.new()),
                              ("cmd.open", lambda: self.actions.open_project()), (None, None),
                              ("cmd.save", lambda: self.saver.save("save")), ("cmd.save_as", lambda: self.saver.save("as")),
                              ("cmd.save_copy", lambda: self.saver.save("copy"))):
            if key is None:
                menu.addSeparator()
                continue
            act = menu.addAction(ui_text(key))
            act.triggered.connect(lambda _=False, cb=callback: self.guard(cb))
            if key.startswith("cmd.save"):
                act.setEnabled(self.context.doc() is not None)

    def _activate(self, name):
        gui = Gui.getDocument(name)
        if gui is not None:
            Gui.ActiveDocument = gui
            views = gui.mdiViewsOfType("Gui::View3DInventor")
            mdi = self.window.findChild(Qt.QMdiArea)
            for sub in mdi.subWindowList():
                if views and sub.widget() is not None and sub.windowTitle().startswith(App.getDocument(name).Label):
                    mdi.setActiveSubWindow(sub)
        self.set_stage("design")

    def fill_settings_menu(self):
        menu = self.top.settings_menu
        menu.clear()
        menu.setObjectName("FMSettingsMenu")

        def choice(title_key, options, current, setter):
            sub = menu.addMenu(ui_text(title_key))
            sub.setObjectName(f"FMSettings_{title_key.split('.')[-1]}")
            group = QtGui.QActionGroup(sub)
            for value, key in options:
                act = sub.addAction(ui_text(key))
                act.setCheckable(True)
                act.setChecked(value == current)
                group.addAction(act)
                act.triggered.connect(lambda _=False, v=value: self.guard(lambda: setter(v)))

        choice("cmd.theme", (("light", "theme.light"), ("dark", "theme.dark"), ("system", "theme.system")),
               self.prefs.theme, self.set_theme)
        choice("cmd.density", (("compact", "density.compact"), ("comfortable", "density.comfortable")),
               self.prefs.density, self.set_density)
        choice("cmd.units", tuple((u, f"unit.{u}") for u in models.UNITS), self.prefs.units, self.set_units)
        choice("cmd.navigation", tuple((n, f"nav.{n}") for n in models.NAVIGATION), self.prefs.navigation,
               self.set_navigation)
        act = menu.addAction(ui_text("cmd.language") + "…")
        act.triggered.connect(lambda: self.guard(self.actions.language))
        for hook in self.settings_hooks:
            hook(menu)
        menu.addSeparator()
        act = menu.addAction(ui_text("cmd.reset_workspace"))
        act.triggered.connect(lambda: self.guard(self.reset_workspace))
        act = menu.addAction(ui_text("cmd.engineering.off" if engineering_mode() else "cmd.engineering"))
        act.triggered.connect(lambda: self.guard(self.toggle_engineering))

    settings_hooks = []

    def set_units(self, value):
        self.prefs.units = value
        self.prefs.save(self.store)
        self.context.changed.emit()

    def set_navigation(self, value):
        self.prefs.navigation = value
        self.prefs.save(self.store)
        self.apply_navigation()

    def apply_navigation(self):
        style = models.NAVIGATION[self.prefs.navigation]
        App.ParamGet("User parameter:BaseApp/Preferences/View").SetString("NavigationStyle", style)
        for name in App.listDocuments():
            gui = Gui.getDocument(name)
            for view in (gui.mdiViewsOfType("Gui::View3DInventor") if gui else ()):
                try:
                    view.setNavigationType(style)
                except Exception:
                    pass

    def history(self, action):
        doc = self.context.doc()
        if doc is None:
            return
        Gui.runCommand("Std_Undo" if action == "undo" else "Std_Redo")
        if self.assistant is not None:
            from ..activity import Entry
            self.assistant.log.add(Entry("history", "you", action))
            self.assistant.changed.emit()
        self.context.schedule()

    def measurements_entered(self):
        if self.measure_handler is not None:
            self.measure_handler(self.status.measure.text())
            self.status.measure.clear()

    # ------------------------------------------------------------------ edits
    def apply_commands(self, commands, label_text, *, desktop=False):
        """Apply typed commands as one native transaction (build_candidate, then Service.apply_manual)."""
        from ...agent_commands import build_candidate
        doc, p = self.actions._active()
        updated, after, change = build_candidate(p, commands, desktop=desktop)
        result = self.actions._apply(doc, updated, label_text)
        if self.assistant is not None:
            from ..proposals import summarize
            self.assistant.log.edit(summarize({"change": change}) or label_text, after["revision"])
            self.assistant.changed.emit()
        self.context.schedule()
        return result

    def preview_commands(self, commands, *, desktop=False):
        """Stage commands without applying them: draw the changed cabinets' envelope in the proposal colour."""
        from ...agent_commands import build_candidate
        p = self.context.project()
        _, after, change = build_candidate(p, commands, desktop=desktop)
        from ..visuals import changed_outlines
        rows = [r for r in after["parts"] if r["module_id"] in change["instances"]]
        rows += changed_outlines(self.context.compiled(), after)[1]
        self.overlay.boxes(rows, layer="preview", role="prop", dashed=True)
        self.set_hint(ui_text("hint.staged"))
        return rows

    def clear_preview(self):
        self.overlay.clear("preview", "old")
        self.set_hint(None)

    def set_hint(self, text_value):
        self.hint_text = text_value
        self.status.hint.setText(text_value or ui_text("status.hint.default"))

    def confirm(self, title, message):
        box = Qt.QMessageBox(Qt.QMessageBox.Question, title, message,
                             Qt.QMessageBox.Yes | Qt.QMessageBox.Cancel, self.window)
        box.setDefaultButton(Qt.QMessageBox.Cancel)
        if self.confirm_override is not None:
            return self.confirm_override(title, message)
        return box.exec() == Qt.QMessageBox.Yes

    confirm_override = None     # probes answer confirmations without a modal dialog

    def guard(self, callback):
        try:
            return callback()
        except Exception as exc:
            Qt.QMessageBox.warning(self.window, "FormaMill", str(exc))
            return None
