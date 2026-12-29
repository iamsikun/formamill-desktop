"""Controls for drilling, construction rules and router nesting, shared by the Inspector's project settings and the
Make stage, and the drawings of their results."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import production as model
from ..units import format_length
from . import theme
from .widgets import LengthField, Section, Segmented, button, clear, label

DRILLING, RULES, ROUTER = "SetJoineryRules", "SetConstructionRules", "SetRouterProfile"


def _size(section, action, key, value, apply, unit, *, minimum=1):
    field = LengthField("", value, unit, minimum=minimum)
    field.setObjectName(f"FMProd_{key}")
    field.edit.setAccessibleName(ui_text(f"prod.size.{key}"))
    field.committed.connect(lambda v: apply([model.size_command(action, key, v)], "Edit shop rules"))
    section.row(ui_text(f"prod.size.{key}"), field)


def _reset(section, action, apply, name):
    b = button(ui_text("prod.reset"), link=True,
               callback=lambda: apply([model.reset_command(action)], "Reset shop rules"))
    b.setObjectName(name)
    section.body.addWidget(b)


def drilling_section(p, compiled, apply):
    """Joint type and hinge plate, with what they drill."""
    v = model.drilling_view(p, compiled, language_code())
    section = Section(ui_text("prod.drilling"))
    combo = Qt.QComboBox()
    combo.setObjectName("FMDrilling")
    combo.setSizeAdjustPolicy(Qt.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(8)
    combo.setAccessibleName(ui_text("prod.connector"))
    for key, caption in v["options"]:
        combo.addItem(caption, key)
    combo.setCurrentIndex(combo.findData(v["preset"]))
    combo.activated.connect(lambda _i: combo.currentData() != v["preset"] and apply(
        [model.preset_command(combo.currentData())], "Set drilling"))
    section.stack(ui_text("prod.connector"), combo)
    if v["preset"] != "off":
        plate = Segmented(v["plates"], v["plate"])
        plate.setObjectName("FMHingePlate")
        plate.changed.connect(lambda k: k != v["plate"] and apply([model.plate_command(k)], "Set hinge plate"))
        section.row(ui_text("prod.plate"), plate)
        section.body.addWidget(label(v["plate_hint"], "hint", wrap=True))
    note = label(v["note"], "hint", wrap=True)
    note.setObjectName("FMDrillingNote")
    section.body.addWidget(note)
    if v["problem"]:
        section.body.addWidget(label(v["problem"], None, "warn", wrap=True))
    return section


def router_section(p, apply, unit, *, more=False, result=None):
    section = Section(ui_text("prod.router"))
    on = "router_profile" in p
    use = Qt.QCheckBox(ui_text("prod.router.use"))
    use.setObjectName("FMRouter")
    use.setChecked(on)
    use.toggled.connect(lambda checked: apply([model.router_command(p, checked)], "Set router nesting"))
    section.body.addWidget(use)
    if on:
        profile = {**model.ROUTER, **p["router_profile"]}
        for key in model.ROUTER_FIELDS:
            _size(section, ROUTER, key, profile[key], apply, unit, minimum=1 if key.startswith("sheet") else 0)
        grain = Segmented([(k, ui_text(f"prod.router.grain.{k}")) for k in ("x", "y", "none")], profile["grain_axis"])
        grain.setObjectName("FMRouterGrain")
        grain.changed.connect(lambda k: apply([{"action": ROUTER, "grain_axis": k}], "Set router grain"))
        section.stack(ui_text("prod.router.grain"), grain)
        if more:
            section.body.addWidget(label(ui_text("prod.router.more"), "sub"))
            for key in model.ROUTER_MORE:
                _size(section, ROUTER, key, profile[key], apply, unit, minimum=0)
        if result:
            line = label(result["text"], "sub", wrap=True)
            line.setObjectName("FMRouterResult")
            section.body.addWidget(line)
    section.body.addWidget(label(ui_text("prod.router.hint"), "hint", wrap=True))
    return section


def project_sections(inspector, p, compiled):
    """Everything a shop can set for this project, in the Inspector with nothing selected."""
    lang, unit = language_code(), inspector.shell.prefs.units

    def apply(commands, text):
        inspector.apply(commands, text, desktop=True)

    inspector.layout_.addWidget(drilling_section(p, compiled, apply))
    v = model.drilling_view(p, compiled, lang)
    if v["preset"] != "off":
        def sizes(section):
            for group, keys in model.GROUPS.items():
                section.body.addWidget(label(ui_text(f"prod.group.{group}"), "section"))
                for key in keys:
                    _size(section, DRILLING, key, v["rules"][key], apply, unit)
                if group == "slides":
                    shown = ", ".join(format_length(n, unit) for n in v["rules"]["slide_positions"])
                    edit = Qt.QLineEdit(shown)
                    edit.setObjectName("FMProd_slide_positions")
                    edit.setToolTip(ui_text("prod.slide_positions.tip"))

                    def commit():
                        if edit.text() != shown:
                            try:
                                apply([model.slide_positions_command(edit.text(), unit)], "Edit shop rules")
                            except ValueError as exc:
                                inspector.error = str(exc)
                                inspector.refresh(force=True)
                    edit.returnPressed.connect(commit)
                    section.row(ui_text("prod.slide_positions"), edit)
            _reset(section, DRILLING, apply, "FMDrillingReset")
        inspector._collapsible("drilling", ui_text("prod.sizes"), v["summary"], sizes)
    r = model.rules_view(p, compiled, lang)

    def rules(section):
        for key in r["sizes"]:
            _size(section, RULES, key, r["rules"][key], apply, unit)
        section.body.addWidget(label(ui_text("prod.rules.hinges"), "section"))
        for i, (limit, count) in enumerate(r["hinges"]):
            line = Qt.QWidget()
            row = Qt.QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            if limit is not None:
                field = LengthField("", limit, unit)
                field.setObjectName(f"FMHingeLimit_{i}")
                field.committed.connect(lambda n, i=i: apply([model.hinges_command(r["hinges"], i, up_to=n)], "Edit shop rules"))
                row.addWidget(field, 1)
            else:
                row.addStretch(1)
            spin = Qt.QSpinBox()
            spin.setObjectName(f"FMHingeCount_{i}")
            spin.setRange(1, 12)
            spin.setValue(count)
            spin.setAccessibleName(ui_text("prod.rules.hinges"))
            spin.editingFinished.connect(lambda i=i, spin=spin, count=count: spin.value() != count and apply(
                [model.hinges_command(r["hinges"], i, count=spin.value())], "Edit shop rules"))
            row.addWidget(spin)
            section.row(ui_text("prod.rules.upto" if limit is not None else "prod.rules.taller"), line)
        _reset(section, RULES, apply, "FMRulesReset")
    inspector._collapsible("rules", ui_text("prod.rules"), r["summary"], rules)
    inspector.layout_.addWidget(router_section(p, apply, unit, more=True))


def make_sections(controller, p, compiled, layout):
    """The same main switches in the Make stage. An edit it cannot apply is explained in a message."""
    shell = controller.shell

    def apply(commands, text):
        shell.guard(lambda: shell.apply_commands(commands, text, desktop=True))
        # Rebuild after the control's own signal has returned: it is one of the widgets being replaced.
        QtCore.QTimer.singleShot(0, controller.refresh)

    return [drilling_section(p, compiled, apply),
            router_section(p, apply, shell.prefs.units, result=model.router_result(layout, language_code()))]


class BoardHoles(Qt.QWidget):
    """A board face with its holes at scale: solid circles on the front, dashed on the back, bars for edge holes."""

    def __init__(self, length_um, width_um, marks, parent=None):
        super().__init__(parent)
        self.length_um, self.width_um, self.marks = length_um, width_um, marks
        self.setMinimumHeight(150)
        self.setObjectName("FMBoardHoles")
        self.setAccessibleName(ui_text("ins.ops"))
        self.setAccessibleDescription(ui_text("ins.ops.sum", n=len(marks)))

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        area = QtCore.QRectF(self.rect().adjusted(6, 6, -6, -6))
        scale = min(area.width() / self.length_um, area.height() / self.width_um)
        w, h = self.length_um * scale, self.width_um * scale
        left, bottom = area.center().x() - w / 2, area.center().y() + h / 2
        p.fillRect(QtCore.QRectF(left, bottom - h, w, h), theme.color("field"))
        p.setPen(QtGui.QPen(theme.color("line2"), 1.2))
        p.drawRect(QtCore.QRectF(left, bottom - h, w, h))
        for m in self.marks:
            color = theme.color("err" if m["bad"] else "sel")
            pen = QtGui.QPen(color, 1.3)
            if m["face"] == "back":
                pen.setStyle(QtCore.Qt.DashLine)
            p.setPen(pen)
            if "x" in m:
                r = max(m["diameter"] * scale / 2, 1.8)
                p.drawEllipse(QtCore.QPointF(left + m["x"] * scale, bottom - m["y"] * scale), r, r)
                continue
            p.setPen(QtGui.QPen(color, max(m["diameter"] * scale, 2.0), QtCore.Qt.SolidLine, QtCore.Qt.FlatCap))
            reach, along = max(m["depth"] * scale, 3.0), m["along"] * scale
            if m["face"] in ("x_min", "x_max"):
                x = left if m["face"] == "x_min" else left + w
                end = x + (reach if m["face"] == "x_min" else -reach)
                p.drawLine(QtCore.QPointF(x, bottom - along), QtCore.QPointF(end, bottom - along))
            else:
                y = bottom if m["face"] == "y_min" else bottom - h
                end = y + (-reach if m["face"] == "y_min" else reach)
                p.drawLine(QtCore.QPointF(left + along, y), QtCore.QPointF(left + along, end))
        p.end()


class RouterPage(Qt.QWidget):
    """The router layout: its yield, what did not fit, and every sheet at scale."""

    def __init__(self):
        super().__init__(objectName="FMStage")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        box = Qt.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.result = label("", "title", wrap=True)
        self.result.setObjectName("FMRouterYield")
        self.saw = label("", "sub", wrap=True)
        self.problem = label("", None, "err", wrap=True)
        for w in (self.result, self.saw, self.problem):
            box.addWidget(w)
        scroll = Qt.QScrollArea()
        scroll.setWidgetResizable(True)
        body = Qt.QWidget(objectName="FMStage")
        self.grid = Qt.QGridLayout(body)
        scroll.setWidget(body)
        box.addWidget(scroll, 1)
        self.views, self.shown = [], None

    def show_layout(self, layout, on, found=None, units="mm"):
        from .make_view import SheetView
        lang = language_code()
        key = id(layout), on, lang, units
        if key == self.shown:
            return
        self.shown, self.kept = key, layout          # keeping the layout keeps its id from being used again
        clear(self.grid)
        self.views = []
        view = model.router_result(layout, lang) if on else None
        if view is None:
            self.result.setText(ui_text("cut.calculating" if on else "prod.router.off"))
            self.saw.setText("")
            self.problem.setText("")
            return
        self.result.setText(view["text"])
        self.saw.setText(f"{view['saw']} · {ui_text('prod.router.package')}" if "saw" in view else "")
        self.problem.setText(view["problem"] or "")
        for i, drawing in enumerate(view["sheets"]):
            sheet = SheetView(drawing, units)
            sheet.highlight = found
            self.grid.addWidget(sheet, i // 2, i % 2)
            sheet.show()
            self.views.append(sheet)
