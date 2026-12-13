"""A short path from a design to a saved photo, backed by the full settings controls."""
from __future__ import annotations

from copy import deepcopy

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render import ASPECTS, LONG_EDGE, VIEWS, slot
from . import theme
from .render_widgets import combo, plain, surface_swatches, title, tr


def link(text, icon, action, name):
    button = Qt.QPushButton(text, objectName=name)
    button.setIcon(theme.icon(icon))
    button.setCursor(QtCore.Qt.PointingHandCursor)
    button.clicked.connect(action)
    return button


def heading(text):
    label = plain(text)
    label.setProperty("role", "section")
    return label


class QuickControls(Qt.QWidget):
    """Every change writes to the same Qt controls as the detailed panel."""

    def __init__(self, studio):
        super().__init__(objectName="FMRenderQuick")
        self.studio = studio
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(10)
        # For the supplied example, the timber SKU is used in both doors and the island cladding.
        # Honour a specific finish already in the recipe instead of adding a shadowed slot change.
        opaque = [row for row in studio.rows if row["material"] != "REF_GLASS_6"]
        slots = {slot(r) for r in opaque}
        target = next((s for s in ("fronts", "body", "counter") if s in slots), None)
        self.target = "REF_OAK_18" if "REF_OAK_18" in studio.overrides else target
        self.initial = deepcopy(studio.overrides.get(self.target))
        self.samples = Qt.QButtonGroup(self)
        if self.target:
            head = Qt.QHBoxLayout()
            name = tr("Wood panels", "木饰面", "木飾面") if self.target == "REF_OAK_18" else title(self.target)
            self.material = heading(name)
            head.addWidget(self.material)
            head.addStretch()
            more = link(tr("All finishes", "全部材质", "全部材質"), "paint",
                        lambda: studio.mode(True, 1), "FMMoreMaterials")
            more.setProperty("link", True)
            head.addWidget(more)
            layout.addLayout(head)
            swatches = Qt.QHBoxLayout()
            swatches.setSpacing(6)
            values = ["", "oak", "walnut", "ivory", "sage", "graphite"]
            keys = combo(values, "", "swatchSamples")
            surface_swatches(keys)
            for index, finish in enumerate(values):
                b = Qt.QToolButton(objectName="FMQuickFinish_" + (finish or "reset"))
                b.setProperty("scene", True)
                b.setProperty("finish", finish)
                b.setCheckable(True)
                b.setCursor(QtCore.Qt.PointingHandCursor)
                label = title(finish) if finish else tr("Reset", "初始", "初始")
                short = {"sage": tr("Sage", "灰绿", "灰綠"), "graphite": tr("Dark", "石墨灰", "石墨灰")}
                b.setText(short.get(finish, label))
                b.setToolTip(b.text())
                b.setIcon(keys.itemIcon(index) if finish else theme.icon("undo", "text2", 18))
                b.setIconSize(QtCore.QSize(42, 22))
                b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
                b.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Fixed)
                b.setFixedHeight(55)
                self.samples.addButton(b)
                swatches.addWidget(b)
            self.samples.buttonClicked.connect(self._set_finish)
            layout.addLayout(swatches)
        layout.addSpacing(2)
        row = Qt.QGridLayout()
        self.format = combo(ASPECTS, "", "shortAspect")
        labels = [tr("Wide", "横图", "橫圖"), tr("Classic", "常规", "一般"), tr("Square", "方图", "方圖"),
                  tr("Portrait", "竖图", "直圖"), tr("Phone", "手机", "手機")]
        for i, text in enumerate(labels):
            self.format.setItemText(i, f"{text}  ·  {self.format.itemData(i)}")
        self.size_choice = combo(["standard", "print", "preview"], "standard", "shortSize")
        for i in range(self.size_choice.count()):
            code = self.size_choice.itemData(i)
            label = {"print": "4K", "standard": tr("HD", "高清", "高畫質")}.get(code, title(code))
            self.size_choice.setItemText(i, f"{label}  ·  {LONG_EDGE[code]} px")
        for i, (widget, text, actual) in enumerate(((self.format, tr("Format", "画幅", "畫幅"), studio.aspect),
                                                  (self.size_choice, tr("Resolution", "清晰度"), studio.quality))):
            row.addWidget(heading(text), 0, i)
            widget.setMinimumHeight(34)
            widget.currentIndexChanged.connect(lambda _, a=actual, w=widget: a.setCurrentIndex(a.findData(w.currentData())))
            row.addWidget(widget, 1, i)
            row.setColumnStretch(i, 1)
        layout.addLayout(row)
        layout.addSpacing(4)
        links = Qt.QHBoxLayout()
        for name, text, icon, tab in (("FMQuickLighting", tr("Lighting", "调灯光", "調整燈光"), "settings", 2),
                                      ("FMQuickAI", tr("AI backdrop", "AI 换背景", "AI 換背景"), "ask", 3)):
            b = link(text, icon, lambda _=False, page=tab: studio.mode(True, page), name)
            b.setMinimumHeight(34)
            links.addWidget(b, 1)
        layout.addLayout(links)
        self.only_selected = Qt.QCheckBox(tr("Only selected cabinet", "仅拍选中柜体", "僅拍選取的櫃體"),
                                         objectName="FMQuickSelection")
        self.only_selected.clicked.connect(self._set_selection)
        layout.addWidget(self.only_selected)
        layout.addStretch()
        self.shots = Qt.QWidget()
        row = Qt.QHBoxLayout(self.shots)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(7)
        self.group = Qt.QButtonGroup(self)
        choices = [(key, icon) for key, icon in zip(VIEWS, ("render", "elevation", "zoom", "plan", "eye"))
                   if key in studio.views]
        if studio.canvas_pose:
            choices.append(("canvas", "view3d"))
        for shot, icon in choices:
            text = tr("Front", "正面") if shot == "elevation" else title(shot)
            if shot == "canvas":
                text = tr("Design view", "画布视角", "畫布視角")
            button = link(text, icon, lambda _=False, v=shot: self._set_shot(v), "FMQuick_" + shot)
            if shot == "canvas":
                button.setToolTip(studio.canvas.toolTip())
            if shot == "aisle":
                button.setToolTip(studio.views[shot].toolTip())
            button.setProperty("shot", shot)
            button.setProperty("glyph", icon)
            button.setProperty("fullLabel", text)
            button.setProperty("photoChoice", True)
            button.setCheckable(True)
            button.setMinimumHeight(38)
            self.group.addButton(button)
            row.addWidget(button, 1)
        self.sync()

    def adapt_shots(self, width):
        narrow = width < len(self.group.buttons()) * 122
        small = {"canvas": tr("Canvas", "画布视角", "畫布視角"), "high": tr("High", "俯视", "俯視")}
        if width < len(self.group.buttons()) * 74:
            small["canvas"] = tr("View", "画布", "畫布")
        for button in self.group.buttons():
            label = button.property("fullLabel")
            button.setText(small.get(button.property("shot"), label) if narrow else label)
            button.setIcon(QtGui.QIcon() if narrow else theme.icon(button.property("glyph")))

    def _set_shot(self, shot):
        if shot == "aisle" and self.studio.focus.currentData():
            self._set_selection(False)
        with QtCore.QSignalBlocker(self.studio.canvas):
            self.studio.canvas.setChecked(shot == "canvas")
        if shot == "canvas":
            self.studio.canvas_pose = self.studio._read_canvas() or self.studio.canvas_pose
            shot = "overview"
        self.studio._canvas_controls()
        for key, control in self.studio.views.items():
            with QtCore.QSignalBlocker(control):
                control.setChecked(shot == key)
        self.studio._changed()

    def _set_selection(self, enabled):
        studio = self.studio
        with QtCore.QSignalBlocker(studio.focus), QtCore.QSignalBlocker(studio.isolate):
            studio.focus.setCurrentIndex(studio.focus.findData(studio.selected_module if enabled else ""))
            studio.isolate.setChecked(enabled)
            studio._focus()
        studio._changed()

    def _set_finish(self, button):
        target = self.target
        value = button.property("finish")
        if value:
            self.studio.overrides[target] = {"target": target, "finish": value}
        elif self.initial is not None:
            self.studio.overrides[target] = deepcopy(self.initial)
        else:
            self.studio.overrides.pop(target, None)
        self.studio.target.setCurrentIndex(self.studio.target.findData(target))
        self.studio._target()
        self.studio._changed()

    def sync(self):
        self.only_selected.setVisible(bool(self.studio.selected_module))
        self.only_selected.setToolTip(self.studio.selected_module or "")
        with QtCore.QSignalBlocker(self.only_selected):
            self.only_selected.setChecked(self.studio.isolate.isChecked()
                                          and self.studio.focus.currentData() == self.studio.selected_module)
        for local, full in ((self.format, self.studio.aspect), (self.size_choice, self.studio.quality)):
            with QtCore.QSignalBlocker(local):
                local.setCurrentIndex(local.findData(full.currentData()))
        spec = self.studio.overrides.get(self.target)
        self.samples.setExclusive(False)
        for b in self.samples.buttons():
            finish = b.property("finish")
            b.setChecked((not finish and spec == self.initial) or
                         (bool(finish) and spec != self.initial and spec == {"target": self.target, "finish": finish}))
        self.samples.setExclusive(True)
        views = [key for key, item in self.studio.views.items() if item.isChecked()]
        if self.studio.canvas.isChecked():
            views = ["canvas"]
        self.group.setExclusive(False)
        for button in self.group.buttons():
            button.setChecked(button.property("shot") in views)
        self.group.setExclusive(True)
