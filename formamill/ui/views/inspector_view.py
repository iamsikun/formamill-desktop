"""The Inspector: replaces every modal editor. It renders ``formamill.ui.inspector`` view models and applies each edit
as typed commands through the shell (build_candidate, then Service.apply_manual: one undoable transaction)."""
from __future__ import annotations

from functools import lru_cache

from PySide6 import QtCore, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from ...freecad_host import COLORS as MATERIAL_COLORS
from .. import inspector as model, visuals
from ..units import format_length
from . import production_view, theme
from .diagrams import EdgeDiagram, RunStrip, ShelfDiagram
from .widgets import show_all, LengthField, Section, Segmented, button, chip, clear, label, set_prop


@lru_cache(maxsize=64)
def _swatch(material):
    rgb = MATERIAL_COLORS.get(material)
    pix = theme.pixmap("board", "text3", 14)
    if rgb:
        from PySide6 import QtGui
        image = QtGui.QPixmap(28, 28)
        image.setDevicePixelRatio(2)
        image.fill(QtGui.QColor.fromRgbF(*rgb))
        return QtGui.QIcon(image)
    from PySide6 import QtGui
    return QtGui.QIcon(pix)


class InspectorView(Qt.QScrollArea):
    def __init__(self, shell):
        super().__init__()
        self.shell = shell
        self.setObjectName("FMInspector")
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        self._new_body()
        self.setWidget(self.body)
        self.scopes = {}             # cabinet ID -> "instance" | "linked", chosen by the user
        self.locks = set()           # run strip locks
        self.allocation = "equal"
        self.error = None
        self.pending = None          # a proposal record whose values are being edited (UI4)
        self.expanded = set()        # collapsible sections the user opened
        self.last_key = None
        self.last_ms = None
        shell.refresh_hooks.append(self.refresh)
        shell.inspector = self

    # ------------------------------------------------------------------ plumbing
    def _new_body(self):
        """Each rebuild fills a fresh, not yet shown page and swaps it in whole: showing or detaching dozens of widgets
        one by one on a visible panel costs several milliseconds each (UI8 budget)."""
        self.body = Qt.QWidget(objectName="FMPanel")
        self.body.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Preferred)
        self.body.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.layout_ = Qt.QVBoxLayout(self.body)
        self.layout_.setContentsMargins(0, 0, 0, 12)
        self.layout_.setSpacing(0)

    def refresh(self, force=False):
        import time
        started = time.perf_counter()
        ctx = self.shell.context
        p = ctx.project()
        compiled = ctx.compiled() if p else None
        selection = ctx.selection() if p else {"instances": [], "boards": []}
        key = (compiled or {}).get("revision"), tuple(selection["instances"]), tuple(selection["boards"]), \
            language_code(), theme.current_theme(), self.shell.prefs.units, tuple(sorted(self.scopes.items())), \
            tuple(sorted(self.locks)), self.allocation, self.error, ctx.entered, tuple(sorted(self.expanded))
        if key == self.last_key and not force:
            return
        self.last_key = key
        scroll = self.verticalScrollBar().value()
        self._new_body()
        lang = language_code()
        if self.error:
            notice = label(self.error, None, "err", wrap=True)
            notice.setObjectName("FMInspectorError")
            notice.setContentsMargins(14, 10, 14, 0)
            self.layout_.addWidget(notice)
        if p is not None and self._pending_section():
            pass
        if p is None:
            self.layout_.addWidget(self._pad(label(ui_text("no.project"), "sub")))
        elif len(selection["instances"]) > 1:
            self._cabinets(model.cabinets_view(p, compiled, selection["instances"], lang, locked=self.locks), p)
        elif selection["boards"] and len(selection["boards"]) == 1 and (
                ctx.board_mode(selection["instances"][0]) or len(selection["instances"]) == 1 and
                len([r for r in compiled["parts"] if r["module_id"] == selection["instances"][0]]) == 1):
            self._board(model.board_view(p, compiled, selection["boards"][0], lang), p)
        elif selection["instances"]:
            self._cabinet(model.cabinet_view(p, compiled, selection["instances"][0], lang), p)
        else:
            self._project(p, compiled, lang)
        self.layout_.addStretch(1)
        current = self.widget()
        focused = Qt.QApplication.focusWidget()
        try:
            inside = current is not None and focused is not None and current.isAncestorOf(focused)
        except RuntimeError:
            # A 3D view has focus and PySide returned the stale wrapper of a closed document's view: not ours.
            inside = False
        if inside:
            # Hiding the old body with focus inside makes Qt move focus and scroll to it inside the page being
            # swapped out (a crash when a field's Enter triggers this rebuild); let go of focus first.
            focused.clearFocus()
        old = self.takeWidget()
        self.setWidget(self.body)          # shows the whole page at once
        if old is not None:
            old.deleteLater()
        self.verticalScrollBar().setValue(scroll)
        self.last_ms = (time.perf_counter() - started) * 1000

    def _pending_section(self):
        """The change under review as editable fields (section 4, "A pending change"): editing a value or the
        linked-copy choice produces a new validated proposal; nothing is applied from here."""
        controller = getattr(self.shell, "assistant", None)
        rec = self.pending
        if controller is None or rec is None or rec is not controller.current or not rec.proposal:
            self.pending = None
            return False
        view = controller.card(rec)
        if view is None or view["state"] not in ("ready", "cant_apply"):
            return False
        n = len(rec.proposal["change"]["instances"])
        section = Section(ui_text("pending.title.one") if n == 1 else ui_text("pending.title", n=n))
        section.title.setProperty("tone", "prop")
        section.body.addWidget(label(ui_text("pending.sub", source=view["source"]), "hint", wrap=True))
        commands = [s["command"] for s in rec.steps if s["included"]]
        before = {tuple(row["field"]): row["before"] for row in rec.proposal["change"]["fields"]}
        project = self.shell.context.project()
        for i, command in enumerate(commands):
            line = Qt.QVBoxLayout()
            target = command.get("target") or ", ".join(command.get("targets", []))
            line.addWidget(label(f"{target} · {command['action']}", "section"))
            if "value" in command and command.get("unit") in ("mm", "cm", "in"):
                from ..units import parse
                current = parse(f"{command['value']}{command['unit']}", "mm")
                field = LengthField(command.get("field", ""), current if command["action"] != "AdjustDimension" else current,
                                    self.shell.prefs.units, minimum=None)
                field.setObjectName(f"FMPending_{i}")
                field.edit.setProperty("staged", True)

                def commit(value, i=i):
                    edited = [dict(c) for c in commands]
                    edited[i]["value"], edited[i]["unit"] = value / 1000, "mm"
                    self.shell.guard(lambda: controller.revise(rec, edited, edited=True))
                field.committed.connect(commit)
                line.addWidget(field)
                shape_field = command.get("field")
                if shape_field and command.get("target") in (project or {}).get("instances", {}):
                    definition = project["instances"][command["target"]]["definition"]
                    old = before.get(("definitions", definition, shape_field))
                    if old is not None:
                        from ..units import format_length
                        line.addWidget(label(ui_text("pending.was", value=format_length(old, self.shell.prefs.units)), "hint"))
            if command.get("scope") and command.get("target") in (project or {}).get("instances", {}):
                from .. import inspector as model
                others = model.linked_with(project, command["target"])
                seg = Segmented([("instance", ui_text("scope.this")), ("linked", ui_text("scope.all", n=len(others) + 1))],
                                command["scope"])

                def rescope(scope, i=i):
                    edited = [dict(c) for c in commands]
                    edited[i]["scope"] = scope
                    self.shell.guard(lambda: controller.revise(rec, edited, edited=True))
                seg.changed.connect(rescope)
                line.addWidget(seg)
                if command["scope"] == "instance" and others:
                    line.addWidget(label(ui_text("scope.hint", iid=command["target"], others=", ".join(others)), "hint", wrap=True))
            section.body.addLayout(line)
        reason = getattr(rec, "reason", None)
        if reason:
            section.body.addWidget(label(ui_text("pending.why"), "section"))
            section.body.addWidget(label(reason, "sub", wrap=True))
        self.layout_.addWidget(section)
        return True

    def _pad(self, widget):
        widget.setContentsMargins(14, 12, 14, 12)
        return widget

    def apply(self, commands, label_text, *, desktop=False):
        self.shell.clear_preview()
        try:
            self.shell.apply_commands(commands, label_text, desktop=desktop)
            self.error = None
        except Exception as exc:          # shown inline; nothing was applied
            self.error = str(exc)
        self.refresh(force=True)

    def stage(self, commands):
        try:
            self.shell.preview_commands(commands)
        except Exception as exc:
            self.shell.clear_preview()
            self.shell.set_hint(str(exc))

    def _scoped(self, p, iid, make):
        """Build a command for a cabinet, asking for This one or All when it is linked."""
        scope = self.scopes.get(iid) if model.linked_with(p, iid) else None
        return make(scope)

    def _header(self, title, sub, chips=(), mono_sub=True):
        head = Qt.QWidget()
        box = Qt.QVBoxLayout(head)
        box.setContentsMargins(14, 12, 14, 10)
        box.setSpacing(6)
        box.addWidget(label(title, "title", wrap=True))
        box.addWidget(label(sub, "mono" if mono_sub else "sub", wrap=True))
        if chips:
            # One row as on the canvas; stacked when the chips are wider than the Inspector (long labels, Chinese).
            available = self.viewport().width() - 28
            for w in chips:
                w.ensurePolished()
            wide = sum(max(w.minimumWidth(), w.sizeHint().width()) for w in chips) + 6 * (len(chips) - 1) > available
            row = Qt.QVBoxLayout() if wide else Qt.QHBoxLayout()
            row.setSpacing(6)
            for widget in chips:
                row.addWidget(widget, 0, QtCore.Qt.AlignLeft) if wide else row.addWidget(widget)
            if not wide:
                row.addStretch(1)
            box.addLayout(row)
        self.layout_.addWidget(head)
        return box

    def _length(self, key_label, value, *, on_commit, on_stage=None, marker=None, minimum=1, show_unit=True):
        unit = self.shell.prefs.units
        field = LengthField(key_label, value, unit, marker=marker, minimum=minimum, show_unit=show_unit)
        field.committed.connect(on_commit)
        if on_stage:
            field.staged.connect(on_stage)
        field.canceled.connect(self.shell.clear_preview)
        return field

    # ------------------------------------------------------------------ nothing selected
    def _project(self, p, compiled, lang):
        try:
            from ...quotation import estimate
            unpriced = estimate(compiled, p.get("quote_rates"))["unpriced_count"]
        except Exception:
            unpriced = None
        view = model.project_view(p, compiled, lang, unpriced=unpriced)
        self._header(view["title"], view["sub"], mono_sub=False)
        brief = Section(ui_text("ins.brief"), view["brief_summary"])
        fields = (p.get("requirements") or {}).get("fields", {})
        for key in model.BRIEF_LABELS:
            edit = Qt.QLineEdit(fields.get(key, ""))
            edit.setObjectName(f"FMBrief_{key}")
            edit.setAccessibleName(ui_text(f"brief.{key}"))
            edit.editingFinished.connect(lambda key=key, edit=edit: self._brief(p, key, edit.text()))
            if key == "site_measurements" and fields.get(key):
                set_prop(edit, "staged", False)
                edit.setToolTip(ui_text("prov.confirm"))
            brief.row(ui_text(f"brief.{key}"), edit)
        self.layout_.addWidget(brief)
        self._look_section(p, lang)
        units = Section(ui_text("ins.units"))
        seg = Segmented([(u, ui_text(f"unit.{u}")) for u in ("mm", "cm", "in")], self.shell.prefs.units)
        seg.changed.connect(self.shell.set_units)
        units.stack(ui_text("ins.lengths"), seg)
        self.layout_.addWidget(units)
        shop = Section(ui_text("ins.shop"))
        rules = Qt.QWidget()
        r = Qt.QHBoxLayout(rules)
        r.setContentsMargins(0, 0, 0, 0)
        r.addWidget(label(view["rules"], "mono", wrap=True), 1)
        r.addWidget(chip(ui_text("chip.reference")))
        r.addStretch(1)
        shop.row(ui_text("ins.rules"), rules)
        from ...nesting import REFERENCE
        profile = p.get("stock_profile", REFERENCE)
        shop.body.addWidget(label(ui_text("ins.stock"), "sub"))
        for key in ("width", "height", "kerf", "trim"):
            caption = {"width": "X", "height": "Y", "kerf": ui_text("stock.kerf"), "trim": ui_text("stock.trim")}[key]
            field = self._length(caption, profile[key], minimum=1,
                                 on_commit=lambda v, key=key: self._stock(p, key, v))
            field.setObjectName(f"FMStock_{key}")
            shop.body.addWidget(field)
        from ..make import own_sheets
        if compiled and (own := own_sheets(compiled, language_code(), self.shell.prefs.units)):
            shop.body.addWidget(label(own, "hint", wrap=True))
        rates = label(view["rates"], None, "warn" if unpriced else "ok")
        shop.row(ui_text("ins.rates"), rates)
        self.layout_.addWidget(shop)
        production_view.project_sections(self, p, compiled)
        self._scope_section(p, compiled)

    def _choice(self, options, current, on_change, name):
        combo = Qt.QComboBox()
        combo.setObjectName(name)
        combo.setSizeAdjustPolicy(Qt.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(8)
        for key, caption in options:
            combo.addItem(caption, key)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        combo.activated.connect(lambda _i: combo.currentData() != current and on_change(combo.currentData()))
        return combo

    def _finish(self, surface, choice, caption, current):
        if choice != visuals.MORE:
            self.apply([visuals.finish_command(surface, choice)], "Change finish")
            return
        from ...render.library import Library            # opened only on request, so the panel stays quick
        from .material_picker import MaterialPicker
        library = Library()
        picker = MaterialPicker(self.window(), library, caption, group="stone" if surface == "counter" else "wood", current=current,
                                project=(self.shell.context.project() or {}).get("materials"), pictures=False)
        picker.chosen.connect(lambda key: self.apply(visuals.material_commands(surface, key, library), "Change finish", desktop=True))
        picker.finished.connect(lambda _: self.refresh(force=True))
        picker.show()
        self.picker = picker

    def _room_section(self, p):
        room = p.get("staging", {}).get("room")
        openings = len((room or {}).get("openings", []))
        section = Section(ui_text("ins.room"), ui_text("ins.room.openings", n=openings) if openings else "")
        if room:
            line = Qt.QHBoxLayout()
            for field, key in (("width", "W"), ("depth", "D"), ("height", "H")):
                f = self._length(ui_text(f"dim.{key}"), room[field], show_unit=False, on_commit=lambda value, field=field:
                                 self.apply([model.room_command(**{field: value})], "Change room size"))
                f.setObjectName(f"FMRoom_{field}")
                line.addWidget(f)
            section.body.addLayout(line)
            section.body.addWidget(button(ui_text("ins.room.remove"), link=True, callback=lambda: self.apply(
                [model.room_command(remove=True)], "Remove room size")))
        else:
            add = button(ui_text("ins.room.add"), link=True, icon_name="plus",
                         callback=lambda: self.apply([model.room_command()], "Set room size"))
            add.setObjectName("FMAddRoom")
            section.body.addWidget(add)
        section.body.addWidget(label(ui_text("ins.room.hint"), "hint", wrap=True))
        self.layout_.addWidget(section)

    def _bay(self, *args):
        combo = self._choice(*args)              # narrow, so the length beside it stays readable
        combo.setMinimumContentsLength(4)
        combo.setMaximumWidth(84)
        return combo

    def _look_section(self, p, lang):
        v = visuals.look_view(p, lang)
        look = Section(ui_text("vis.look"))
        look.row(ui_text("vis.room"), self._choice(v["rooms"], v["room"], lambda k: self.apply(
            [visuals.look_command(room=k)], "Change room"), "FMLook_room"))
        light = Segmented(v["lights"], v["light"])
        light.setObjectName("FMLook_light")
        light.changed.connect(lambda k: self.apply([visuals.look_command(light=k)], "Change light"))
        look.stack(ui_text("vis.light"), light)
        strips = Qt.QSpinBox()
        strips.setObjectName("FMLook_strips")
        strips.setRange(-1, 150)
        strips.setSuffix(" %")
        strips.setSpecialValueText(ui_text("vis.strips.auto"))
        strips.setValue(-1 if v["cabinet_light"] is None else v["cabinet_light"])
        strips.editingFinished.connect(lambda: strips.value() not in (-1, v["cabinet_light"]) and self.apply(
            [visuals.look_command(cabinet_light=strips.value())], "Change cabinet lights"))
        look.row(ui_text("vis.strips"), strips)
        for surface, caption, current in v["finishes"]:
            look.row(caption, self._choice(visuals.finish_choices(lang, p, current), current, lambda k, surface=surface, caption=caption, current=current:
                                           self._finish(surface, k, caption, current), f"FMFinish_{surface}"))
        look.body.addWidget(label(ui_text("vis.look.hint"), "hint", wrap=True))
        self.layout_.addWidget(look)
        self._room_section(p)
        rows = visuals.item_rows(p, lang)
        items = Section(ui_text("vis.items"), "" if rows else ui_text("vis.items.none"))
        items.body.addWidget(label(ui_text("vis.items.hint"), "hint", wrap=True))
        self.layout_.addWidget(items)
        units = self.shell.prefs.units
        for row in rows:
            def build(section, row=row):
                line = Qt.QHBoxLayout()
                for i, axis in enumerate("XYZ"):
                    def move(value, i=i):
                        origin = list(row["origin"])
                        origin[i] = value
                        self.apply([visuals.move_item_command(row["id"], origin)], "Move decor")
                    line.addWidget(self._length(axis, row["origin"][i], minimum=None, on_commit=move, show_unit=False))
                section.body.addLayout(line)
                for key, low, high, suffix in (("turn", 0, 359, "°"), ("scale", 10, 1000, " %")):
                    spin = Qt.QSpinBox()
                    spin.setObjectName(f"FMItem_{key}")
                    spin.setRange(low, high)
                    spin.setSuffix(suffix)
                    spin.setValue(row[key])
                    spin.editingFinished.connect(lambda key=key, spin=spin: spin.value() != row[key] and self.apply(
                        [{"action": "PlaceItem", "id": row["id"], key: spin.value()}], "Edit decor"))
                    section.row(ui_text("vis." + key), spin, stretch=False)
                section.body.addWidget(button(ui_text("vis.remove"), link=True, callback=lambda: self.apply(
                    [{"action": "RemoveItem", "id": row["id"]}], "Remove decor")))
            place = " · ".join(f"{a} {format_length(row['origin'][i], units)}" for i, a in enumerate("XYZ"))
            self._collapsible("decor." + row["id"], f"{row['name']} · {row['id']}", place, build)

    def _scope_section(self, p, compiled):
        section = Section(ui_text("scope.title"), ui_text("scope.sum", n=len(p.get("manufacturing_scope") or []),
                                                            total=len(p["instances"])))
        current = set(p.get("manufacturing_scope") or [])
        checks = {}
        for iid in sorted(p["instances"]):
            check = Qt.QCheckBox(iid)
            check.setObjectName(f"FMScope_{iid}")
            check.setChecked(iid in current)
            section.body.addWidget(check)
            checks[iid] = check
        if p.get("manufacturing_scope") is None:
            section.body.addWidget(label(ui_text("ins.scope.none"), "hint", "warn", wrap=True))
        apply_button = button(ui_text("scope.apply"))
        apply_button.setObjectName("FMScopeApply")
        apply_button.clicked.connect(lambda: self._scope(p, sorted(i for i, c in checks.items() if c.isChecked())))
        section.body.addWidget(apply_button)
        section.body.addWidget(label(ui_text("scope.cut.hint"), "hint", wrap=True))
        self.layout_.addWidget(section)

    def _scope(self, p, targets, *, confirm=True):
        if confirm and not self.shell.confirm(ui_text("scope.confirm.title"), ui_text("scope.confirm", n=len(targets))):
            return
        self.apply([{"action": "SetManufacturingScope", "targets": targets}], "Set draft manufacturing scope")

    def _brief(self, p, key, value):
        current = (p.get("requirements") or {}).get("fields", {}).get(key, "")
        if value != current:
            self.apply([{"action": "SetRequirements", "fields": {key: value}}], "Update customer brief")

    def _stock(self, p, key, value):
        from ...nesting import REFERENCE
        profile = dict(p.get("stock_profile", REFERENCE))
        profile[key] = value
        self.apply([{"action": "SetStockProfile", **{k: profile[k] / 1000 for k in ("width", "height", "trim", "kerf")},
                     "unit": "mm"}], "Edit reference stock", desktop=True)

    # ------------------------------------------------------------------ one cabinet
    def _cabinet(self, v, p):
        iid = v["id"]
        issues = None
        if v["issues"]:
            issues = Qt.QPushButton(ui_text("ins.issues", n=v["issues"]))
            issues.setProperty("link", True)
            issues.setProperty("tone", "warn")
            issues.clicked.connect(lambda: self.shell.set_stage("check"))
        link_chip = chip(v["link_chip"], "p" if v["linked"] else "n")
        self._header(v["title"], v["sub"], [w for w in (link_chip, issues) if w])
        if v["linked"]:
            section = Section(ui_text("scope.apply_to"))
            seg = Segmented([("instance", ui_text("scope.this")), ("linked", ui_text("scope.all", n=len(v["linked"]) + 1))],
                            self.scopes.get(iid))
            seg.setObjectName("FMScopeChoice")
            seg.changed.connect(lambda s: (self.scopes.__setitem__(iid, s), self.refresh(force=True)))
            section.body.addWidget(seg)
            if self.scopes.get(iid) == "instance":
                section.body.addWidget(label(ui_text("scope.hint", iid=iid, others=", ".join(v["linked"])), "hint", wrap=True))
            elif self.scopes.get(iid) is None:
                section.body.addWidget(label(ui_text("scope.choose"), "hint", "warn", wrap=True))
            make = button(ui_text("scope.make_independent"), link=True,
                          callback=lambda: self.apply([model.detach_command(iid)], "Detach FormaMill instance"))
            section.body.addWidget(make)
            self.layout_.addWidget(section)

        def dim(field):
            return lambda value: self._edit(p, iid, lambda s: model.dimension_command(p, iid, field, value, s),
                                            "Edit FormaMill module")

        def stage(field):
            return lambda value: self._stage(p, iid, lambda s: model.dimension_command(p, iid, field, value, s))

        size = Section(ui_text("ins.size"))
        row = Qt.QHBoxLayout()
        for field, key in (("width", "W"), ("depth", "D"), ("height", "H")):
            f = self._length(ui_text(f"dim.{key}"), v["size"][field], on_commit=dim(field), on_stage=stage(field),
                             show_unit=False)
            f.setObjectName(f"FMSize_{field}")
            row.addWidget(f)
        size.body.addLayout(row)
        size.body.addWidget(label(ui_text("ins.size.hint", unit=ui_text(f"unit.{self.shell.prefs.units}")), "hint", wrap=True))
        self.layout_.addWidget(size)

        fronts = Section(ui_text("ins.fronts"))
        seg = Segmented([(k, ui_text(f"front.{k}")) for k in v["fronts"]], v["front"])
        seg.changed.connect(lambda f: self._edit(p, iid, lambda s: model.front_command(p, iid, f, max(1, v["count"]), s),
                                                 "Edit FormaMill module"))
        fronts.body.addWidget(seg)
        if v["front"] != "open" and (v["corner"] or {}).get("type") != "L":
            count = Qt.QSpinBox()
            count.setRange(1, 12)
            count.setValue(v["count"])
            count.setObjectName("FMFrontCount")
            count.editingFinished.connect(lambda: count.value() != v["count"] and self._edit(
                p, iid, lambda s: model.mixed_command(p, iid, s, count=count.value()) if v["front"] == "mixed"
                else model.front_command(p, iid, v["front"], count.value(), s), "Edit FormaMill module"))
            fronts.row(ui_text("ins.doors" if v["front"] == "mixed" else "ins.count"), count, stretch=False)
        if v["front"] == "mixed":
            def mixed(**changes):
                self._edit(p, iid, lambda s: model.mixed_command(p, iid, s, **changes), "Edit FormaMill module")

            drawers = Qt.QSpinBox()
            drawers.setRange(1, 12)
            drawers.setValue(v["drawers"])
            drawers.setObjectName("FMDrawerCount")
            drawers.editingFinished.connect(lambda: drawers.value() != v["drawers"] and mixed(drawers=drawers.value()))
            fronts.row(ui_text("ins.drawers"), drawers, stretch=False)
            fronts.body.addWidget(self._length(ui_text("ins.zone"), v["drawer_zone"]["height"],
                                               on_commit=lambda value: mixed(height=value)))
            at = Segmented([(k, ui_text(f"zone.{k}")) for k in ("top", "bottom")], v["drawer_zone"]["at"])
            at.changed.connect(lambda k: mixed(at=k))
            fronts.body.addWidget(at)
        if v["front"] in ("doors", "mixed") and (v["corner"] or {}).get("type") != "L":
            glass = Qt.QCheckBox(ui_text("ins.glass"))
            glass.setChecked(v["glass"])
            glass.toggled.connect(lambda on: self._edit(p, iid, lambda s: model.glass_command(p, iid, on, s),
                                                        "Edit FormaMill module"))
            fronts.body.addWidget(glass)
        self.layout_.addWidget(fronts)
        if v["family"] == "corner":
            self._corner_section(v, p, iid)

        if v["front"] != "drawers" and v["family"] not in ("panel", "worktop"):
            interior = Section(ui_text("ins.interior"), ui_text("ins.shelves.sum", n=len(v["shelves"])))
            diagram = ShelfDiagram(v["size"]["width"], v["size"]["height"], v["construction"]["thickness"], v["shelves"],
                                   dividers=v["dividers"], rails=v["rails"], bays=v["shelf_bays"])
            diagram.setObjectName("FMShelfDiagram")
            diagram.moved.connect(lambda key, z: self._edit(p, iid, lambda s: model.shelf_command(p, iid, key, z, s),
                                                            "Move shelf"))
            interior.body.addWidget(diagram)
            for key, z in v["shelves"]:
                line = Qt.QHBoxLayout()
                f = self._length(key.upper(), z, on_commit=lambda value, key=key: self._edit(
                    p, iid, lambda s: model.shelf_command(p, iid, key, value, s), "Move shelf"))
                line.addWidget(f, 1)
                if v["dividers"]:
                    line.addWidget(self._bay(v["bays"], v["shelf_bays"].get(key, 0), lambda n, key=key: self._edit(
                        p, iid, lambda s: model.shelf_bay_command(p, iid, key, n, s), "Move shelf"), f"FMShelfBay_{key}"))
                line.addWidget(button(ui_text("ins.shelf.remove"), link=True, callback=lambda key=key: self._edit(
                    p, iid, lambda s: model.remove_shelf_command(p, iid, key, s), "Remove shelf")))
                interior.body.addLayout(line)
            add = button(ui_text("ins.shelf.add"), link=True, icon_name="plus",
                         callback=lambda: self._edit(p, iid, lambda s: model.add_shelf_command(p, iid, s), "Add shelf"))
            add.setObjectName("FMAddShelf")
            interior.body.addWidget(add)
            interior.body.addWidget(label(ui_text("ins.shelf.hint"), "hint", wrap=True))
            if (v["corner"] or {}).get("type") != "L":
                self._uprights(interior, v, p, iid)
            self.layout_.addWidget(interior)

        materials = Section(ui_text("ins.materials"))
        for surface, key, current in (("body", "ins.body", v["material"]), ("front", "ins.front_material", v["front_material"])):
            combo = Qt.QComboBox()
            for code, text_value in v["materials"]:
                combo.addItem(_swatch(code), text_value, code)
            combo.setCurrentIndex(combo.findData(current))
            combo.activated.connect(lambda _i, combo=combo, surface=surface: self._edit(
                p, iid, lambda s: model.material_command(p, iid, surface, combo.currentData(), s), "Edit materials"))
            materials.row(ui_text(key), combo)
        grain = Segmented(v["grains"], v["grain"])
        grain.changed.connect(lambda g: self._edit(p, iid, lambda s: model.grain_command(p, iid, g, s), "Edit grain"))
        materials.stack(ui_text("ins.grain"), grain)
        for kind, chosen, options in v["hardware"]:
            materials.row(ui_text(f"hw.{kind}"), self._choice(options, chosen, lambda sku, kind=kind: self._edit(
                p, iid, lambda s: model.hardware_command(p, iid, kind, sku, s), "Choose hardware"), f"FMHardware_{kind}"))
        if v["hardware"]:
            materials.body.addWidget(label(ui_text("ins.hw.hint"), "hint", wrap=True))
        self.layout_.addWidget(materials)

        if v["family"] not in ("panel", "worktop"):
            self._fittings_section(p, iid)
        units = self.shell.prefs.units

        def build_construction(section):
            grid = Qt.QGridLayout()
            for i, key in enumerate(model.CONSTRUCTION):
                f = self._length(ui_text(f"ins.{key}"), v["construction"][key], marker=v["markers"][key],
                                 minimum=1 if key == "thickness" else 0, on_commit=dim(key), on_stage=stage(key))
                grid.addWidget(f, i // 2, i % 2)
            section.body.addLayout(grid)

        summary = " · ".join(f"{ui_text(f'ins.{k}')} {format_length(v['construction'][k], units)}" for k in model.CONSTRUCTION)
        self._collapsible("construction", ui_text("ins.construction"), summary, build_construction)

        def build_placement(section):
            row = Qt.QHBoxLayout()
            for axis, idx in (("X", 0), ("Y", 1), ("Z", 2)):
                def move(value, idx=idx):
                    origin = list(v["origin"])
                    origin[idx] = value
                    self.apply([model.move_command(iid, origin)], "Move FormaMill module")
                f = self._length(axis, v["origin"][idx], minimum=None, on_commit=move, show_unit=False)
                row.addWidget(f)
            section.body.addLayout(row)
            section.body.addWidget(label(ui_text(f"unit.{units}"), "hint"))
            rot = Segmented([(str(t), f"{t * 90}°") for t in range(4)], str(v["turn"]))
            rot.changed.connect(lambda t: self.apply([model.rotate_command(iid, int(t))], "Rotate FormaMill module"))
            section.stack(ui_text("ins.rotation"), rot)
            mirror = Qt.QCheckBox(ui_text("ins.mirror"))
            mirror.setChecked(v["mirror"])
            mirror.toggled.connect(lambda on: self.apply([model.mirror_command(iid, on)], "Mirror FormaMill module"))
            section.body.addWidget(mirror)

        summary = (" · ".join(f"{axis} {format_length(v['origin'][i], units)}" for i, axis in enumerate("XYZ"))
                   + f" · {v['turn'] * 90}°" + (f" · {ui_text('ins.mirror')}" if v["mirror"] else ""))
        self._collapsible("placement", ui_text("ins.placement"), summary, build_placement)

        manufacturing = Section(ui_text("ins.manufacturing"))
        inscope = Qt.QCheckBox(ui_text("ins.in_cut_list"))
        inscope.setObjectName("FMInCutList")
        inscope.setChecked(bool(v["in_scope"]))
        inscope.toggled.connect(lambda on: self._scope(p, model.scope_toggle(p, iid, on)["targets"]))
        manufacturing.body.addWidget(inscope)
        if v["in_scope"] is None:
            manufacturing.body.addWidget(label(ui_text("ins.scope.none"), "hint", "warn", wrap=True))
        for row_ in v["completeness"]:
            manufacturing.row(row_["label"], label(row_["status"], None, row_["tone"]))
        self.layout_.addWidget(manufacturing)

    def _corner_section(self, v, p, iid):
        corner = v["corner"] or {"type": "none"}
        section = Section(ui_text("ins.corner"))
        seg = Segmented([(k, ui_text(f"corner.{k}")) for k in ("none", "L", "blind")], corner["type"])
        seg.setObjectName("FMCornerType")
        seg.changed.connect(lambda k: self._edit(p, iid, lambda s: model.corner_command(p, iid, k, scope=s), "Edit corner"))
        section.body.addWidget(seg)
        if corner["type"] != "none":
            section.body.addWidget(self._length(
                ui_text(f"ins.corner.{corner['type']}"), corner["arm" if corner["type"] == "L" else "blind"],
                on_commit=lambda value: self._edit(p, iid, lambda s: model.corner_command(p, iid, corner["type"], value, s),
                                                   "Edit corner")))
        self.layout_.addWidget(section)

    def _uprights(self, section, v, p, iid):
        """Dividers and hanging rails, one line each, like the shelves above them."""
        def line(kind, key, value, commit, bay=None):
            row = Qt.QHBoxLayout()
            row.addWidget(self._length(key.upper(), value, on_commit=commit), 1)
            if bay is not None and v["dividers"]:
                row.addWidget(bay)
            row.addWidget(button(ui_text("ins.shelf.remove"), link=True, callback=lambda: self._edit(
                p, iid, lambda s: model.remove_interior_command(p, iid, kind, key, s), f"Remove {kind}")))
            section.body.addLayout(row)

        for key, x in v["dividers"]:
            line("divider", key, x, lambda value, key=key: self._edit(
                p, iid, lambda s: model.divider_command(p, iid, key, value, s), "Move divider"))
        for key, z, bay in v["rails"]:
            line("rail", key, z, lambda value, key=key, bay=bay: self._edit(
                p, iid, lambda s: model.rail_command(p, iid, key, value, bay, s), "Move rail"),
                self._bay(v["bays"], bay, lambda n, key=key, z=z: self._edit(
                    p, iid, lambda s: model.rail_command(p, iid, key, z, n, s), "Move rail"), f"FMRailBay_{key}"))
        for kind, make in (("divider", model.add_divider_command), ("rail", model.add_rail_command)):
            add = button(ui_text(f"ins.{kind}.add"), link=True, icon_name="plus",
                         callback=lambda make=make, kind=kind: self._edit(p, iid, lambda s: make(p, iid, s), f"Add {kind}"))
            add.setObjectName(f"FMAdd{kind.title()}")
            section.body.addWidget(add)

    def _fittings_section(self, p, iid):
        """Finish, handle, legs and trim. Collapsed to one line, so selecting a cabinet builds no extra controls."""
        lang = language_code()
        rows = visuals.fittings_view(p, iid, lang)
        finish = p.get("look", {}).get("finishes", {}).get(iid, {}).get("finish", "default")
        finishes = visuals.finish_choices(lang, p, finish)

        def build(section):
            section.row(ui_text("vis.finish"), self._choice(finishes, finish, lambda k: self._finish(iid, k, iid, finish),
                                                               "FMFinish_cabinet"))
            for row in rows:
                control = self._choice(row["choices"], row["model"], lambda k, part=row["part"]: self._edit(
                    p, iid, lambda s: visuals.fitting_command(p, iid, part, k, s), "Change fittings"), f"FMFitting_{row['part']}")
                control.setEnabled(row["usable"] or row["model"] != "none")
                if row["part"] == "leg" and not row["usable"]:
                    control.setToolTip(ui_text("vis.leg.hint"))
                section.row(ui_text("vis." + row["part"]), control)

        chosen = [f"{ui_text('vis.finish')}: {dict(finishes)[finish]}"] if finish != "default" else []
        chosen += [f"{ui_text('vis.' + r['part'])}: {dict(r['choices']).get(r['model'], r['model'])}"
                   for r in rows if r["model"] != "none"]
        self._collapsible("fittings", ui_text("vis.fittings"), " · ".join(chosen) or ui_text("vis.none"), build)

    def _collapsible(self, key, title, summary, build):
        """A section shown as a one-line summary until opened (canvas: Construction, Placement); its fields are
        built only when open."""
        section = Section(title, "")
        opened = key in self.expanded
        toggle = Qt.QToolButton(objectName="FMIconButton")
        toggle.setObjectName(f"FMExpand_{key}")
        toggle.setIcon(theme.icon("chevron", "text3", 12))
        toggle.setAccessibleName(title)
        toggle.clicked.connect(lambda: (self.expanded.symmetric_difference_update({key}), self.refresh(force=True)))
        section.layout().itemAt(0).layout().insertWidget(0, toggle)
        if opened:
            build(section)
        else:
            line = label(summary, "sub", wrap=True)
            line.setObjectName(f"FMSummary_{key}")
            section.body.addWidget(line)
        self.layout_.addWidget(section)
        return section

    def _edit(self, p, iid, make, label_text):
        try:
            command = self._scoped(p, iid, make)
        except ValueError:
            self.error = ui_text("scope.choose")
            self.refresh(force=True)
            return
        self.apply([command], label_text)

    def _stage(self, p, iid, make):
        try:
            command = self._scoped(p, iid, make)
        except ValueError:
            return
        self.stage([command])

    # ------------------------------------------------------------------ one board
    def _board(self, v, p):
        self._header(v["title"], v["sub"] + " · " + v["id"], [chip(c) for c in v["chips"]])
        size = Section(ui_text("ins.size"))
        for key, values in (("ins.finished", v["finished"]), ("ins.core", v["core"]), ("ins.blank", v["blank"])):
            size.row(ui_text(key), label(" × ".join(format_length(x, self.shell.prefs.units) for x in values)))
        size.row(ui_text("ins.materials"), label(v["material"]))
        self.layout_.addWidget(size)
        edges = Section(ui_text("ins.edges"), ui_text("ins.edges.sum", n=v["edge_count"]))
        row = Qt.QHBoxLayout()
        diagram = EdgeDiagram(v["finished"][0], v["finished"][1], v["edges"])
        diagram.setObjectName("FMEdgeDiagram")
        iid = v["cabinet"]
        diagram.toggled.connect(lambda edge, on: self._edit(
            p, iid, lambda s: model.edge_command(p, v["id"], edge, 1_000 if on else 0, s), "Edit board edging"))
        row.addWidget(diagram)
        listing = Qt.QVBoxLayout()
        for edge, thickness in v["edges"].items():
            line = Qt.QHBoxLayout()
            line.addWidget(label(ui_text(f"edge.{edge}"), "sub"))
            line.addStretch(1)
            line.addWidget(label(f"{format_length(thickness)} mm" if thickness else ui_text("ins.edge.none"),
                                 None, "sel" if thickness else "muted"))
            listing.addLayout(line)
        row.addLayout(listing, 1)
        edges.body.addLayout(row)
        edges.body.addWidget(label(ui_text("ins.edge.hint"), "hint", wrap=True))
        self.layout_.addWidget(edges)
        ops = Section(ui_text("ins.ops"), ui_text("ins.ops.sum", n=len(v["operations"])))
        if not v["operations"]:
            ops.body.addWidget(label(ui_text("ins.ops.none"), "hint"))
        if v["hole_marks"]:
            ops.body.addWidget(production_view.BoardHoles(*v["finished"][:2], v["hole_marks"]))
            ops.body.addWidget(label(ui_text("prod.holes.legend"), "hint", wrap=True))
        for group in v["hole_groups"]:
            line = Qt.QHBoxLayout()
            line.addWidget(label(group["text"], wrap=True), 1)
            line.addWidget(chip(ui_text("src.rule" if group["generated"] else "src.manual")))
            ops.body.addLayout(line)
        self.layout_.addWidget(ops)
        parent = button(ui_text("ins.parent"), link=True, callback=lambda: (
            self.shell.context.leave() if self.shell.context.entered else self.shell.context.select([iid])))
        parent.setObjectName("FMEditParent")
        holder = Qt.QWidget()
        h = Qt.QHBoxLayout(holder)
        h.setContentsMargins(14, 8, 14, 8)
        h.addWidget(parent)
        h.addStretch(1)
        self.layout_.addWidget(holder)

    # ------------------------------------------------------------------ several cabinets
    def _cabinets(self, v, p):
        self._header(v["title"], v["sub"], mono_sub=False)
        run = Section(ui_text("ins.run"), ui_text("ins.run.sum"))
        if v["run_problem"]:
            run.body.addWidget(label(ui_text("ins.run.invalid", reason=v["run_problem"]), None, "warn", wrap=True))
        else:
            strip = RunStrip(v["strip"])
            strip.setObjectName("FMRunStrip")
            strip.lock_toggled.connect(self._toggle_lock)
            run.body.addWidget(strip)
            total = self._length("", v["total"], on_commit=lambda value: self.apply(
                [model.run_command(v["ids"], self.locks, value, self.allocation)], "Resize FormaMill run"))
            total.setObjectName("FMRunTotal")
            run.row(ui_text("ins.run.total"), total)
            share = Segmented([("equal", ui_text("share.equal")), ("proportional", ui_text("share.proportional"))],
                              self.allocation)
            share.changed.connect(lambda a: (setattr(self, "allocation", a), self.refresh(force=True)))
            run.stack(ui_text("ins.run.share"), share)
            run.body.addWidget(label(ui_text("ins.run.hint"), "hint", wrap=True))
        self.layout_.addWidget(run)
        shared = Section(ui_text("ins.shared"))
        row = Qt.QHBoxLayout()
        for field, key in (("width", "W"), ("depth", "D"), ("height", "H")):
            value = v["shared"][field]
            f = self._length(ui_text(f"dim.{key}"), value, show_unit=False, on_commit=lambda val, field=field: self.apply(
                model.shared_dimension_commands(p, v["ids"], field, val), "Edit FormaMill modules"))
            if value is None:
                f.set_value(None, mixed=True)
                f.edit.setText(ui_text("ins.mixed"))
            row.addWidget(f)
        shared.body.addLayout(row)
        shared.body.addWidget(label(ui_text(f"unit.{self.shell.prefs.units}"), "hint"))
        self.layout_.addWidget(shared)
        arrange = Section(ui_text("ins.arrange"))
        line = Qt.QHBoxLayout()
        for key, axis in (("arrange.fronts", "y"), ("arrange.bottoms", "z")):
            line.addWidget(button(ui_text(key), callback=lambda axis=axis: self.apply(
                [model.align_command(v["ids"], axis)], "Align cabinet positions")))
        line.addStretch(1)
        arrange.body.addLayout(line)
        self.layout_.addWidget(arrange)
        linking = Section(ui_text("ins.linking"))
        linking.row(ui_text("ins.status"), label(v["designs"], "sub"))
        self.layout_.addWidget(linking)

    def _toggle_lock(self, iid):
        self.locks.symmetric_difference_update({iid})
        self.refresh(force=True)
