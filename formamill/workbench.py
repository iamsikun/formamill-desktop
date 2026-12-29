"""FormaMill controls inside the FreeCAD desktop workbench."""
from __future__ import annotations

from copy import deepcopy
import gzip
import json
from math import dist
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtWidgets as Qt

from .agent_commands import build_candidate
from .agent_credentials import secret_names
from .assistant import request_local, validate_proposal
from .brief import FIELDS as BRIEF_FIELDS, validate as validate_brief
from .shell import remember_project
from .desktop_locale import DesktopLanguage, ENGLISH, LANGUAGES, board_label, chinese, local, set_language
from .domain import add, compile_project, definition, digest, encode, project, um
from .fixtures import syn_box
from .freecad_host import apply_project, new_document, read_project, reveal_headless_saved, verify_geometry
from .nesting import REFERENCE, make_parts, plan
from .quotation import estimate

ROOT = Path(__file__).resolve().parents[1]
MATERIALS = ("REF_WHITE_18", "REF_OAK_18", "REF_BLUE_18", "REF_DARK_18")
MATERIAL_LABELS = {
    "REF_WHITE_18": "参考白色板", "REF_OAK_18": "参考橡木板",
    "REF_BLUE_18": "参考蓝色板", "REF_DARK_18": "参考深色板",
    "REF_GLASS_6": "参考玻璃", "REF_STONE_20": "参考石材",
    "REF_DRAWER_BOTTOM_6": "参考抽屉底板", "REF_DRAWER_12": "参考抽屉围板",
}
FAMILIES = dict(base="地柜", wall="吊柜", wardrobe="衣柜", open="开放柜", vanity="浴室柜",
                drawers="抽屉柜", corner="转角柜", panel="独立板件", worktop="台面")
GRAIN = dict(vertical="竖纹（全柜一致）", horizontal="横纹（全柜一致）", none="无方向",
             x="沿板件 X 轴（旧设置）", y="沿板件 Y 轴（旧设置）")
FACES = dict(front="正面", back="背面", edge="侧边")
EDGES = dict(x_min="X 最小侧", x_max="X 最大侧", y_min="Y 最小侧", y_max="Y 最大侧")
OPERATIONS = dict(blind_hole="盲孔", through_hole="通孔", straight_groove="直槽",
                  rectangular_opening="矩形开口", round_opening="圆形开口", side_hole="侧孔")
ISSUES = {
    "PROJECT_RULE_BROKEN": "违反本工程设定的限制",
    "HARDWARE_MODEL_UNCONFIRMED": "五金型号待确认",
    "PLUMBING_CLEARANCE_MISSING": "缺少管线避让",
    "DOOR_SWING_CLEARANCE": "门板开启空间待检查",
    "DRAWER_TRAVEL_UNCONFIRMED": "抽屉行程待确认",
    "DRAWER_OPEN_CLEARANCE": "抽屉开启空间待检查",
    "OPERATION_TARGET_MISSING": "加工对应的板件不存在",
    "EDGE_TARGET_MISSING": "封边对应的板件不存在",
    "OUTLINE_TARGET_MISSING": "异形轮廓对应的板件不存在",
    "HINGE_PLATE_TARGET_MISSING": "铰链底座没有可安装的侧板",
    "MANUFACTURING_SCOPE_UNCONFIRMED": "拆单范围待确认",
    "REFERENCE_RULES_AND_MACHINE_UNAPPROVED": "工艺规则和机台待工厂验证",
    "DRAFT_INTERFERENCE": "板件可能相互干涉",
    "UNKNOWN_OR_UNSUPPORTED_FACE": "加工面未知或暂不支持",
    "INVALID_THROUGH_DEPTH": "通孔深度有误",
    "BLIND_DEPTH_REACHES_OTHER_FACE": "盲孔深度触及另一面",
    "OPERATION_OUT_OF_BOUNDS": "加工位置超出板件",
    "MISSING_OPERATION_SOURCE": "缺少加工依据",
    "EXCEEDS_AVAILABLE_STOCK_OR_KERF": "按当前原板尺寸和锯缝无法排入",
    "THICKNESS_ASSUMED": "板厚为默认值，未按材料目录确认",
    "EDGE_BANDING_UNDEFINED": "封边规则未定义",
    "JOINERY_UNDEFINED": "柜体连接方式（孔位）未定义",
    "HARDWARE_DRILLING_UNDEFINED": "五金孔位（铰链/滑轨）未定义",
    "MACHINING_UNDEFINED": "独立板件加工未定义",
    "GRAIN_DIRECTION_MIXED": "同一柜体纹理方向不一致",
    "PURCHASED_ITEM_UNCONFIRMED": "外购件待确认",
    "UNSUPPORTED_OPERATION": "加工类型暂不支持",
    "INVALID_OPERATION_NUMBERS": "加工参数无效",
    "OPERATION_CONFLICT": "加工相互冲突",
}


def main_window():
    return Gui.getMainWindow()


def _shell():
    from .shell import current
    return current()


def _inspector_shell():
    """The FormaMill window when it is showing (not engineering mode): the Inspector replaces the modal editors."""
    from .shell import current, engineering_mode
    shell = current()
    return shell if shell is not None and not engineering_mode() else None


def _reveal_inspector(shell, *, instances=(), boards=(), stage="design"):
    shell.set_stage(stage)
    shell.right.show()
    if instances or boards:
        shell.context.select(list(instances), boards=list(boards))
    shell.inspector.refresh(force=True)


def active():
    doc = App.ActiveDocument
    if doc is None:
        raise ValueError(local("Open or create a FormaMill project first.", "请先打开或新建 FormaMill 工程。"))
    return doc, read_project(doc)


def pick(title, message, choices, current=0):
    choice, okay = Qt.QInputDialog.getItem(main_window(), title, message, choices, current, False)
    return choice if okay else None


def _dimensions(values):
    return " × ".join(f"{value / 1000:g}" for value in values)


def _file(title, filt, *, save=False, directory=False):
    dialog = Qt.QFileDialog(main_window(), title)
    dialog.setOption(Qt.QFileDialog.DontUseNativeDialog, True)
    if directory:
        dialog.setFileMode(Qt.QFileDialog.Directory)
        dialog.setOption(Qt.QFileDialog.ShowDirsOnly, True)
    else:
        dialog.setNameFilter(filt)
        dialog.setAcceptMode(Qt.QFileDialog.AcceptSave if save else Qt.QFileDialog.AcceptOpen)
        dialog.setFileMode(Qt.QFileDialog.AnyFile if save else Qt.QFileDialog.ExistingFile)
    if dialog.exec() and dialog.selectedFiles():
        return Path(dialog.selectedFiles()[0])
    return None


def _selected(p):
    selection = Gui.Selection.getSelection()
    for obj in selection:
        if hasattr(obj, "InstanceID") and obj.InstanceID in p["instances"]:
            return obj.InstanceID
        if hasattr(obj, "PartID") and obj.PartID.split("/")[0] in p["instances"]:
            return obj.PartID.split("/")[0]
    return pick("FormaMill", local("Select cabinet or board", "选择柜体或板件"), sorted(p["instances"]))


def _number(form, label, value, lo, hi, *, decimals=3):
    field = Qt.QDoubleSpinBox()
    field.setDecimals(decimals)
    field.setRange(lo, hi)
    field.setValue(value)
    form.addRow(label, field)
    return field


def _choices(values, value, translations=None):
    field = Qt.QComboBox()
    for key in values:
        field.addItem(local(key, (translations or {}).get(key, key)), key)
    field.setCurrentIndex(field.findData(value))
    return field


def _combo(form, label, values, value, translations=None):
    field = _choices(values, value, translations)
    form.addRow(label, field)
    return field


def _button_box(standards):
    buttons = Qt.QDialogButtonBox(standards)
    if chinese():
        for standard, label in ((Qt.QDialogButtonBox.Ok, "确定"), (Qt.QDialogButtonBox.Cancel, "取消"),
                                (Qt.QDialogButtonBox.Close, "关闭")):
            if button := buttons.button(standard):
                button.setText(local(button.text(), label))
    return buttons


def _buttons(form, dialog):
    controls = _button_box(Qt.QDialogButtonBox.Ok | Qt.QDialogButtonBox.Cancel)
    controls.accepted.connect(dialog.accept)
    controls.rejected.connect(dialog.reject)
    form.addRow(controls)


def module_editor(p, iid):
    item = p["instances"][iid]
    shape = p["definitions"][item["definition"]]
    dialog = Qt.QDialog(main_window())
    dialog.setWindowTitle(f"FormaMill  /  {iid}")
    form = Qt.QFormLayout(dialog)
    fields = {}
    for key, en, zh in (("width", "Width", "宽"), ("depth", "Depth", "深"),
                        ("height", "Height", "高"), ("thickness", "Board thickness", "板厚"),
                        ("back", "Back thickness", "背板厚"), ("toe", "Toe height", "踢脚高度"),
                        ("gap", "Front gap", "门缝")):
        fields[key] = _number(form, local(en, zh) + " (mm)", shape[key] / 1000,
                              0 if key in {"back", "toe", "gap"} else 0.001, 100000)
    shelves = Qt.QLineEdit(", ".join(f"{v / 1000:g}" for _, v in sorted(shape["shelves"].items())))
    form.addRow(local("Shelf elevations (mm, comma separated)", "层板高度（毫米，逗号分隔）"), shelves)
    for key, en, zh in (("doors", "Doors", "门"), ("drawers", "Drawers", "抽屉"),
                        ("internal_drawers", "Internal drawers", "内抽屉")):
        fields[key] = _number(form, local(en, zh), shape[key], 0, 24, decimals=0)
    x, y, z = [_number(form, f"{axis} (mm)", n / 1000, -100000, 100000) for axis, n in zip("XYZ", item["origin"])]
    grid = _number(form, local("Snap placement to grid (0 off, mm)", "位置捕捉网格（0 为关闭，毫米）"), 0, 0, 10000)
    rotation = _combo(form, local("Rotation", "旋转"), ["0°", "90°", "180°", "270°"], f"{item['turn'] * 90}°")
    grain = _combo(form, local("Grain direction", "纹理方向"), GRAIN, shape["grain"], GRAIN)
    body = _combo(form, local("Body material", "柜体材质"), sorted(set([*MATERIALS, shape["material"]])),
                  shape["material"], MATERIAL_LABELS)
    front = _combo(form, local("Front material", "面板材质"), sorted(set([*MATERIALS, shape["front_material"]])),
                   shape["front_material"], MATERIAL_LABELS)
    mirror = Qt.QCheckBox(local("Mirror module", "镜像柜体"))
    mirror.setChecked(item["mirror"])
    glass = Qt.QCheckBox(local("Frame with glass", "带框玻璃门"))
    glass.setChecked(shape.get("glass", False))
    form.addRow(mirror)
    form.addRow(glass)
    _buttons(form, dialog)
    if not dialog.exec():
        return False
    for key, field in fields.items():
        shape[key] = int(field.value()) if key in {"doors", "drawers", "internal_drawers"} else um(field.value())
    values = [um(s.strip()) for s in shelves.text().split(",") if s.strip()]
    existing = list(sorted(shape["shelves"]))
    new_keys = (f"s{n}" for n in range(1, 1000) if f"s{n}" not in existing)
    shape["shelves"] = {existing[i] if i < len(existing) else next(new_keys): value for i, value in enumerate(values)}
    shape.update(grain=grain.currentData(), material=body.currentData(), front_material=front.currentData())
    if glass.isChecked() or "glass" in shape:
        shape["glass"] = glass.isChecked()
    origin = [um(field.value()) for field in (x, y, z)]
    if (step := um(grid.value())):
        origin = [((coordinate + step // 2) // step) * step for coordinate in origin]
    item.update(origin=origin, turn=rotation.currentIndex(), mirror=mirror.isChecked())
    return True


COMMAND_ICONS = {"Home": "home", "New": "new", "Open": "open", "Save": "save", "Import": "import",
                 "Insert": "insert", "Edit": "edit", "Bill": "bill", "Export": "export", "Render": "render",
                 "AI": "assistant", "Language": "language", "Engineering": "engineering"}


class _Command:
    def __init__(self, en, zh, callback, icon=None):
        self.en, self.zh, self.callback, self.icon = en, zh, callback, icon

    def GetResources(self):
        resources = {"MenuText": self.en, "ToolTip": self.en}
        if self.icon:
            resources["Pixmap"] = str(ROOT / "desktop" / "FormaMill" / "assets" / "icons" / f"{self.icon}.svg")
        return resources

    def Activated(self):
        try:
            self.callback()
        except Exception as exc:
            Qt.QMessageBox.warning(main_window(), "FormaMill", str(exc))


class Actions:
    def __init__(self):
        self.processes = []
        self.workers = []
        self.portable = {}
        self.assistant_dock = None
        self.edit_bindings = {}

    def register(self):
        commands = [
            ("Home", "Home", "首页", self.home),
            ("New", "New project", "新建工程", self.new),
            ("Brief", "Customer brief", "客户需求", self.brief),
            ("Open", "Open portable project", "打开便携工程", self.open_project),
            ("Save", "Save portable project", "保存便携工程", self.save_project),
            ("Import", "Open SKP reference", "打开 SKP 参考", self.import_reference),
            ("ImportDXF", "Import one DXF panel", "导入 DXF 单板", self.import_dxf),
            ("SketchUpPanels", "Select panels from SKP", "从 SKP 选取板件", self.skp_panels),
            ("SketchUpPhotos", "Photograph SketchUp file", "拍摄 SketchUp 文件", self.skp_photos),
            ("Insert", "Insert cabinet or board", "插入柜体或板件", self.insert),
            ("Edit", "Edit selected cabinet", "编辑所选柜体", self.edit),
            ("Operations", "Edit selected board operations", "编辑所选板件加工", self.operations),
            ("Edges", "Edit selected board edging", "编辑所选板件封边", self.edging),
            ("Duplicate", "Duplicate cabinet", "复制柜体", self.copy),
            ("Detach", "Make instance independent", "分离实例", self.detach),
            ("Delete", "Delete cabinet", "删除柜体", self.delete),
            ("Align", "Align selected cabinets", "对齐所选柜体", self.align),
            ("Resize", "Resize cabinet run", "调整整排柜宽", self.resize),
            ("Scope", "Set draft manufacturing scope", "设置拆单范围", self.scope),
            ("Bill", "Cut list", "拆单 / 板件清单", self.bill),
            ("Stock", "Reference stock and kerf", "参考板材与锯缝", self.stock),
            ("Rates", "Edit draft PHP rates", "编辑 PHP 报价费率", self.rates),
            ("Export", "Export reference job", "导出参考工单", self.export),
            ("ExchangeDXF", "Export DXF for review", "导出 DXF 复核包", self.exchange_dxf),
            ("Render", "Render current revision", "渲染当前修订", self.render),
            ("AI", "Design Assistant", "设计助手", self.ai),
            ("Language", "Language", "界面语言", self.language),
            ("Engineering", "Show or hide CAD tools", "显示或隐藏 CAD 工具", self.toggle_engineering),
        ]
        registered = {f"FormaMill_{key}": _Command(en, zh, callback, COMMAND_ICONS.get(key))
                      for key, en, zh, callback in commands}
        for name, command in registered.items():
            Gui.addCommand(name, command)
        Gui.addCommand("FormaMill_AIClassic", _Command("Classic local edit", "经典本地修改", self.ai_classic))
        self.locale = DesktopLanguage(main_window(), registered)
        return {"menu": [f"FormaMill_{key}" for key, *_ in commands],
                "toolbar": [f"FormaMill_{key}" if key != "Separator" else key for key in (
                    "Home", "New", "Open", "Save", "Separator", "Import", "Insert", "Edit", "Separator",
                    "Bill", "Export", "Render", "Separator", "AI")]}

    def home(self):
        from .shell import current
        if current():
            current().show_home()

    def toggle_engineering(self):
        from .shell import PARAM, current
        params = App.ParamGet(PARAM)
        params.SetBool("EngineeringMode", not params.GetBool("EngineeringMode", False))
        if current():
            current().apply()

    def new(self, template=None):
        if template is None:
            choice = pick("FormaMill", local("Start with", "选择起点"),
                          [local("Blank room", "空房间"), local("SYN_BOX sample", "SYN_BOX 示例")])
            if choice is None:
                return
            template = "sample" if choice.startswith("SYN_BOX") else "blank"
        sample = template == "sample"
        label = "SYN_BOX"
        if not sample:
            label, okay = Qt.QInputDialog.getText(main_window(), "FormaMill", local("Project name", "工程名称"))
            if not okay:
                return
            label = label.strip() or local("Untitled project", "未命名工程")
        if self.assistant_dock:
            result = self.assistant_dock.service.invoke(
                "create_project", {"label": label, "template": "sample" if sample else "blank"})
            if not result["ok"]:
                raise ValueError(result["error"]["message"])
        else:
            new_document(syn_box() if sample else project(f"job-{uuid4().hex[:10]}", label))
        if (shell := _inspector_shell()) is not None:
            shell.set_stage("design")
        self._fit()

    def brief(self):
        if (shell := _inspector_shell()) is not None:
            self._active()
            Gui.Selection.clearSelection()
            _reveal_inspector(shell)
            return
        doc, p = self._active()
        dialog = Qt.QDialog(main_window())
        dialog.resize(640, 480)
        dialog.setWindowTitle(local("Customer brief / draft", "客户需求 / 草稿"))
        form = Qt.QFormLayout(dialog)
        existing = p.get("requirements", {}).get("fields", {})
        zh_labels = ("空间", "柜组", "已说明的尺寸及单位", "材料与饰面", "PHP 预算", "功能", "五金偏好", "避让和管线", "待现场确认")
        fields = {}
        for (key, label), zh in zip(BRIEF_FIELDS.items(), zh_labels):
            entry = Qt.QLineEdit(existing.get(key, ""))
            form.addRow(local(label, zh), entry)
            fields[key] = entry
        suggest = Qt.QPushButton(local("Extract draft from a description", "从文字提取草稿"))
        form.addRow(suggest)

        def start():
            message, ok = Qt.QInputDialog.getMultiLineText(dialog, "FormaMill", local("Describe the order", "描述客户订单"))
            if not ok or not message.strip():
                return
            task = _AIRequest({}, message, main_window(), brief=True)
            self.workers.append(task)
            suggest.setEnabled(False)

            def fill(result, error):
                self.workers.remove(task)
                if not dialog.isVisible():
                    return
                suggest.setEnabled(True)
                if result is None:
                    Qt.QMessageBox.warning(dialog, "FormaMill", error)
                else:
                    for key, field in fields.items():
                        field.setText(result["fields"][key])
            task.ready.connect(fill)
            task.start()

        suggest.clicked.connect(start)
        _buttons(form, dialog)
        if dialog.exec():
            values = validate_brief({key: entry.text() for key, entry in fields.items()})
            p["requirements"] = {"status": "draft", "fields": values}
            self._apply(doc, p, "Update customer brief")

    def open_project(self, path=None):
        path = path or _file(local("Open portable project", "打开便携工程"), "FormaMill (*.fmill *.json)")
        if path:
            path = Path(path)
            if path.suffix.lower() == ".fmill":
                from .storage import StorageError, check_resources, load
                p, revision = load(path)
                try:
                    recovered, _ = load(path, recovery=True)
                except StorageError:
                    recovered = None
                if recovered and Qt.QMessageBox.question(
                    main_window(), "FormaMill", local("Open recovered autosave?", "打开恢复的自动保存版本？")
                ) == Qt.QMessageBox.Yes:
                    p = recovered
                missing = check_resources(p, path.parent)
                if missing:
                    Qt.QMessageBox.warning(main_window(), "FormaMill",
                                           "\n".join(row["file"] + " " + row["reason"] for row in missing))
            else:
                p = json.loads(path.read_text(encoding="utf-8"))
            doc = new_document(p)
            if path.suffix.lower() == ".fmill":
                self.portable[doc.Name] = (path.resolve(), revision, doc)
            shell = _shell()
            if shell is not None:
                shell.context.saves.opened(doc, path if path.suffix.lower() == ".fmill" else None, digest(p))
                if path.suffix.lower() == ".fmill" and digest(p) != revision:
                    shell.context.saves.record(doc).saved_revision = revision   # a recovered autosave is unsaved
                shell.set_stage("design")
            remember_project(path)
            self._fit()

    def save_project(self):
        if (shell := _shell()) is not None:
            shell.saver.save("save")
            return
        doc, p = self._active()
        before = verify_geometry(doc)["revision"]
        path = _file(local("Save portable project", "保存便携工程"), "FormaMill (*.fmill)", save=True)
        if path:
            from .storage import save
            if doc != App.ActiveDocument or verify_geometry(doc)["revision"] != before:
                raise ValueError(local("The project changed. Choose Save again.", "工程已变更，请重新保存。"))
            path = path.with_suffix(".fmill").resolve()
            known = self.portable.get(doc.Name)
            if known and known[0] == path and known[2] == doc:
                revision = known[1]
            elif path.exists():
                raise ValueError(local("Open this portable file before updating it, or choose a new filename.",
                                       "请先打开该便携工程再更新，或另选文件名。"))
            else:
                revision = None
            new_revision = save(path, p, expected_revision=revision)
            self.portable[doc.Name] = (path, new_revision, doc)
            remember_project(path)

    def activate_assistant(self):
        if self.assistant_dock is None:
            from .assistant_dock import AssistantDock
            window = main_window()
            self.assistant_dock = AssistantDock(window, self)
            window.addDockWidget(QtCore.Qt.RightDockWidgetArea, self.assistant_dock)
            Qt.QApplication.instance().aboutToQuit.connect(self.assistant_dock.shutdown)
        self.assistant_dock.resume()
        self.assistant_dock.show()

    def deactivate_assistant(self):
        if self.assistant_dock and self.assistant_dock.active_lifecycle:
            self.assistant_dock.suspend()

    def _active(self):
        doc, p = active()
        if self.assistant_dock:
            self.edit_bindings[doc.Name] = self.assistant_dock.service.bind(doc)
        return doc, p

    def _apply(self, doc, p, label, *, binding=None):
        if self.assistant_dock:
            service = self.assistant_dock.service
            binding = binding or self.edit_bindings.get(doc.Name) or service.bind(doc)
            result = service.apply_manual(doc, binding, p, label)
            if result.get("autosave") == "failed":
                main_window().statusBar().showMessage(
                    local("Edit applied. Autosave failed; save the project again.", "修改已应用。自动保存失败，请重新保存。"), 7000)
                if (shell := _shell()) is not None:
                    shell.saver.autosave_failed(doc, local("autosave failed", "自动保存失败"))
            return result
        return apply_project(doc, p, label)

    def insert_family(self, family):
        """Place a library template at the end of the run as one undoable insert, then select it."""
        from .ui.library import insert_command, next_id
        doc, p = self._active()
        iid = next_id(p, family)
        updated, _, _ = build_candidate(p, [insert_command(p, family, iid)])
        self._apply(doc, updated, "Insert FormaMill module")
        if (shell := _shell()) is not None:
            shell.context.select([iid])
        return iid

    def place_item(self, model_id):
        """Place a decor or appliance model as one undoable step."""
        from .ui.visuals import place_command
        doc, p = self._active()
        updated, _, _ = build_candidate(p, [place_command(p, compile_project(p), model_id)])
        self._apply(doc, updated, "Place decor")

    def import_model(self):
        """Read a local OBJ, STL or GLB file in the worker, then store the simplified model in the project and place it."""
        from .ui.strings import text as ui_words
        from .ui.visuals import place_command
        from .desktop_locale import language_code
        lang = language_code()

        def words(key):
            return ui_words(key, lang)
        doc, _ = self._active()
        path = _file(words("vis.import"), "3D (*.glb *.obj *.stl *.GLB *.OBJ *.STL)")
        if not path:
            return
        kinds = {words("vis." + k): k for k in ("decor", "appliance", "handle", "leg", "trim")}
        kind = pick("FormaMill", words("vis.import.kind"), list(kinds))
        if kind is None:
            return
        args = ["--kind", kinds[kind]]
        if path.suffix.lower() != ".glb":        # GLB files state both: metres, Y up
            unit = pick("FormaMill", words("vis.import.unit"), ["mm", "cm", "m", "in"])
            up = unit and pick("FormaMill", words("vis.import.up"), ["Z", "Y"])
            if not up:
                return
            args += ["--unit", unit, "--up", up.lower()]
        temp = TemporaryDirectory()
        target = Path(temp.name) / "model.json"
        name = doc.Name

        def place():
            model = json.loads(target.read_text(encoding="utf-8"))
            current, p = self._active()
            if current.Name != name:
                raise ValueError(local("Reopen the project and import the model again.", "请重新打开工程后再导入模型。"))
            stem = re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-")[:40] or "model"
            key = next(k for k in (stem, *(f"{stem}-{n}" for n in range(2, 100))) if k not in p.get("models", {}))
            p, compiled, _ = build_candidate(p, [{"action": "ImportModel", "id": key, "model": model}], desktop=True)
            if model["kind"] in ("decor", "appliance"):
                p, _, _ = build_candidate(p, [place_command(p, compiled, key)])
            self._apply(current, p, "Import 3D model")

        self._process(self._worker(), ["-m", "formamill.meshes", str(path), str(target), *args], temp=temp, success=place)

    def insert(self):
        if (shell := _inspector_shell()) is not None:
            self._active()
            shell.set_stage("design")
            shell.left.show()
            shell.left_tabs_widget.setCurrentIndex(0)
            return
        doc, p = self._active()
        templates = {local(key, label): key for key, label in FAMILIES.items()}
        selected = pick("FormaMill", local("Cabinet or board template", "柜体或板件模板"), list(templates))
        if selected is None:
            return
        family = templates[selected]
        iid = f"{family}-{uuid4().hex[:6]}"
        panel = family in {"panel", "worktop"}
        shape = definition(family, 600, 560, 18 if panel else 720,
                           doors=2 if family in {"wardrobe", "vanity"} else 0,
                           drawers=2 if family == "drawers" else 0)
        add(p, iid, shape)
        if module_editor(p, iid):
            self._apply(doc, p, "Insert FormaMill module")
            self._fit()

    def edit(self):
        if (shell := _inspector_shell()) is not None:
            doc, p = self._active()
            selected = shell.context.selection()["instances"] or (list(p["instances"]) if len(p["instances"]) == 1 else [])
            if not selected:
                raise ValueError(local("Select a cabinet in the model or the Outliner.", "请在模型或大纲中选择柜体。"))
            _reveal_inspector(shell, instances=selected[:1])
            return
        doc, p = self._active()
        iid = _selected(p)
        if iid is not None and module_editor(p, iid):
            self._apply(doc, p, "Edit FormaMill module")

    def _board_inspector(self, shell):
        doc, p, shape, role = self._part_selection()
        iid = next(obj.PartID for obj in Gui.Selection.getSelection() if hasattr(obj, "PartID")).split("/", 1)[0]
        shell.context.enter(iid)
        _reveal_inspector(shell, boards=[f"{iid}/{role}"])

    def _part_selection(self):
        doc, p = self._active()
        chosen = next((obj.PartID for obj in Gui.Selection.getSelection() if hasattr(obj, "PartID")), None)
        if chosen is None:
            raise ValueError(local("Select a board in the viewport or tree.", "请在视图或模型树中选择板件。"))
        iid, role = chosen.split("/", 1)
        return doc, p, p["definitions"][p["instances"][iid]["definition"]], role

    def operations(self):
        if (shell := _inspector_shell()) is not None:
            return self._board_inspector(shell)
        doc, p, shape, role = self._part_selection()
        dialog = Qt.QDialog(main_window())
        dialog.setWindowTitle(local("Board machining (mm)", "板件加工（毫米）"))
        dialog.resize(790, 370)
        layout = Qt.QVBoxLayout(dialog)
        table = Qt.QTableWidget(0, 7)
        table.setHorizontalHeaderLabels([local("Type", "类型"), local("Face", "加工面"),
            "X", "Y", local("Diameter / X size", "直径 / X 尺寸"), local("Y size", "Y 尺寸"), local("Depth", "深度")])
        table.horizontalHeader().setSectionResizeMode(Qt.QHeaderView.Stretch)
        types = ("blind_hole", "through_hole", "straight_groove", "rectangular_opening", "round_opening")

        def row(op=None):
            op = op or {"type": "blind_hole", "face": "front", "at": [0, 0], "size": [5000], "depth": 5000}
            i = table.rowCount()
            table.insertRow(i)
            for j, (values, selected) in enumerate(((types, op.get("type", "")), (("front", "back"), op.get("face", "")))):
                choice = _choices(dict.fromkeys((*values, selected)), selected, OPERATIONS if j == 0 else FACES)
                table.setCellWidget(i, j, choice)
            at = op.get("at", [0, 0])
            size = [*op.get("size", []), 0, 0]
            for j, value in enumerate((*at, *size[:2], op.get("depth", 0)), 2):
                table.setItem(i, j, Qt.QTableWidgetItem(f"{value / 1000:g}"))
        for op in shape["operations"].get(role, []):
            row(op)
        layout.addWidget(table)
        controls = Qt.QHBoxLayout()
        add_button = Qt.QPushButton(local("Add operation", "添加加工"))
        add_button.clicked.connect(lambda: row())
        controls.addWidget(add_button)
        remove_button = Qt.QPushButton(local("Remove selected", "删除选中行"))
        remove_button.clicked.connect(lambda: table.removeRow(table.currentRow()) if table.currentRow() >= 0 else None)
        controls.addWidget(remove_button)
        layout.addLayout(controls)
        buttons = _button_box(Qt.QDialogButtonBox.Ok | Qt.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if not dialog.exec():
            return
        ops = []
        for i in range(table.rowCount()):
            kind, face = (table.cellWidget(i, j).currentData() for j in range(2))
            x, y, w, h, depth = (um(table.item(i, j).text()) for j in range(2, 7))
            size = [w] if kind in {"blind_hole", "through_hole", "round_opening", "side_hole"} else [w, h]
            ops.append({"type": kind, "face": face, "at": [x, y], "size": size, "depth": depth,
                        "source": "User-entered proposed operation"})
        shape["operations"][role] = ops
        self._apply(doc, p, "Edit board machining")

    def edging(self):
        if (shell := _inspector_shell()) is not None:
            return self._board_inspector(shell)
        doc, p, shape, role = self._part_selection()
        dialog = Qt.QDialog(main_window())
        dialog.setWindowTitle(local("Proposed edging (mm)", "建议封边（毫米）"))
        form = Qt.QFormLayout(dialog)
        existing = shape["edge"].get(role, shape["edge"].get("*", {}))
        fields = {key: _number(form, local(key, label), existing.get(key, {}).get("thickness", 0) / 1000, 0, 10)
                  for key, label in EDGES.items()}
        form.addRow(Qt.QLabel(local("Reference net deduction equals edge thickness. Zero clears an edge.",
                                    "参考工艺的净扣减等于封边厚度。零表示清除封边。")))
        _buttons(form, dialog)
        if dialog.exec():
            shape["edge"][role] = {key: {"sku": f"REF_EDGE_{um(field.value())}", "thickness": um(field.value()),
                                         "net_deduction": um(field.value())}
                                   for key, field in fields.items() if field.value()}
            self._apply(doc, p, "Edit board edging")

    def copy(self):
        doc, p = self._active()
        iid = _selected(p)
        if iid is None:
            return
        choice = pick("FormaMill", local("Copy type", "复制类型"),
                      [local("Linked", "联动"), local("Independent", "独立"), local("Mirrored independent", "镜像独立")])
        if choice is None:
            return
        x, y, z = p["instances"][iid]["origin"]
        width = p["definitions"][p["instances"][iid]["definition"]]["width"]
        mode = "linked" if choice == local("Linked", "联动") else (
            "mirrored" if choice == local("Mirrored independent", "镜像独立") else "independent")
        updated, _, _ = build_candidate(p, [{"action": "Copy", "target": iid, "mode": mode,
            "new_id": f"m-{uuid4().hex[:12]}", "unit": "mm",
            "position": [(x + width + 50000) / 1000, y / 1000, z / 1000]}])
        self._apply(doc, updated, "Duplicate FormaMill module")
        self._fit()

    def detach(self):
        doc, p = self._active()
        if (iid := _selected(p)) is not None:
            updated, _, _ = build_candidate(p, [{"action": "Detach", "target": iid}])
            self._apply(doc, updated, "Detach FormaMill instance")

    def delete(self):
        doc, p = self._active()
        if (iid := _selected(p)) is not None:
            updated, _, _ = build_candidate(p, [{"action": "Delete", "target": iid}])
            self._apply(doc, updated, "Delete FormaMill module")

    def align(self):
        doc, p = self._active()
        ids = []
        for obj in Gui.Selection.getSelection():
            iid = getattr(obj, "InstanceID", None) or getattr(obj, "PartID", "/").split("/", 1)[0]
            if iid in p["instances"] and iid not in ids:
                ids.append(iid)
        if len(ids) < 2:
            raise ValueError(local("Select two or more cabinets. The first selection is the alignment anchor.",
                                   "请选择两个或更多柜体。第一个选中柜体为对齐锚点。"))
        axis = pick("FormaMill", local("Align positions along", "选择对齐坐标"), list("XYZ"))
        if axis:
            updated, _, _ = build_candidate(p, [{"action": "Align", "targets": ids, "axis": axis.lower()}])
            self._apply(doc, updated, "Align cabinet positions")

    def resize(self):
        if (shell := _inspector_shell()) is not None:
            doc, p = self._active()
            selected = shell.context.selection()["instances"]
            if len(selected) < 2:
                raise ValueError(local("Select the cabinets of the run (two or more); the Inspector shows the run strip.",
                                       "请选择柜列中的柜体（两个或以上）；检查器会显示柜列。"))
            _reveal_inspector(shell, instances=selected)
            return
        doc, p = self._active()
        dialog = Qt.QDialog(main_window())
        dialog.setWindowTitle(local("Resize cabinet run", "调整整排柜宽"))
        form = Qt.QFormLayout(dialog)
        ids = Qt.QLineEdit()
        locked = Qt.QLineEdit()
        form.addRow(local("Cabinet IDs in left-to-right order", "从左至右的柜体 ID"), ids)
        form.addRow(local("Locked cabinet IDs", "锁定的柜体 ID"), locked)
        width = _number(form, local("New total width (mm)", "新总宽（毫米）"), 3000, 1, 100000)
        allocation = {"": "请选择", "equal": "平均分配", "proportional": "按原宽度比例"}
        rule = _combo(form, local("Width allocation", "宽度分配"), allocation, "", allocation)
        _buttons(form, dialog)
        if dialog.exec():
            updated, _, _ = build_candidate(p, [{"action": "ResizeRun",
                "targets": ids.text().replace(",", " ").split(), "locked": locked.text().replace(",", " ").split(),
                "allocation": rule.currentData(), "value": width.value(), "unit": "mm"}])
            self._apply(doc, updated, "Resize FormaMill run")

    def scope(self):
        if (shell := _inspector_shell()) is not None:
            self._active()
            Gui.Selection.clearSelection()
            _reveal_inspector(shell)
            return
        doc, p = self._active()
        dialog = Qt.QDialog(main_window())
        dialog.setWindowTitle(local("Draft manufacturing scope", "草稿拆单范围"))
        form = Qt.QFormLayout(dialog)
        checks = {}
        for iid in sorted(p["instances"]):
            check = Qt.QCheckBox(iid)
            check.setChecked(iid in (p["manufacturing_scope"] or []))
            checks[iid] = check
            form.addRow(check)
        _buttons(form, dialog)
        if dialog.exec():
            p["manufacturing_scope"] = [iid for iid, check in checks.items() if check.isChecked()]
            self._apply(doc, p, "Set draft manufacturing scope")

    def stock(self):
        if (shell := _inspector_shell()) is not None:
            self._active()
            Gui.Selection.clearSelection()
            _reveal_inspector(shell)
            return
        doc, p = self._active()
        profile = p.get("stock_profile", REFERENCE).copy()
        dialog = Qt.QDialog(main_window())
        dialog.setWindowTitle(local("Reference stock and kerf", "参考板材与锯缝"))
        form = Qt.QFormLayout(dialog)
        fields = {}
        for key, en, zh in (("width", "Stock X", "原板 X"), ("height", "Stock Y", "原板 Y"),
                            ("trim", "Trim per edge", "每边修边"), ("kerf", "Kerf", "锯缝")):
            fields[key] = _number(form, local(en, zh) + " (mm)", profile[key] / 1000, 0.001, 100000)
        form.addRow(Qt.QLabel(local("Reference sizing for review. Check stock and kerf with the shop.",
                                    "仅供审查。请核实工厂的实际板材和锯缝。")))
        _buttons(form, dialog)
        if dialog.exec():
            profile.update({key: um(field.value()) for key, field in fields.items()})
            plan(verify_geometry(doc), profile)
            p["stock_profile"] = profile
            self._apply(doc, p, "Edit reference stock")

    def rates(self):
        if (shell := _inspector_shell()) is not None:
            self._active()
            Gui.Selection.clearSelection()
            _reveal_inspector(shell)
            return
        doc, p = self._active()
        prior = p.get("quote_rates", {})
        price = estimate(verify_geometry(doc), prior)
        dialog = Qt.QDialog(main_window())
        dialog.resize(640, 440)
        dialog.setWindowTitle(local("Draft rates (PHP)", "草稿费率（PHP）"))
        layout = Qt.QVBoxLayout(dialog)
        layout.addWidget(Qt.QLabel(local("Leave a rate blank to keep it unpriced.", "费率留空即标记未报价。")))
        table = Qt.QTableWidget(0, 3)
        table.setHorizontalHeaderLabels([local("Cost item", "费用项目"), local("Unit", "单位"), local("PHP rate", "PHP 费率")])
        table.horizontalHeader().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        lines = [line for line in price["lines"] if line["category"] != "markup"]
        categories = dict(material="板材", edging="封边", purchase="采购", machining="加工", service="服务")
        units = dict(m2="平方米", m="米", each="件", job="单")
        services = dict(labor="人工", installation="安装", transport="运输", waste_allowance="损耗预留")
        for i, line in enumerate(lines):
            table.insertRow(i)
            sku = line["sku"]
            category = line["category"]
            label = f"{local(category.title(), categories[category])} / {local(sku, services.get(sku, OPERATIONS.get(sku, sku)))}"
            for j, value in enumerate((label, local(line["unit"], units[line["unit"]]), line["rate_php"] or "")):
                cell = Qt.QTableWidgetItem(value)
                if j < 2:
                    cell.setFlags(cell.flags() & ~QtCore.Qt.ItemIsEditable)
                table.setItem(i, j, cell)
        layout.addWidget(table)
        buttons = _button_box(Qt.QDialogButtonBox.Ok | Qt.QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            rates = deepcopy(prior)
            for i, line in enumerate(lines):
                category = rates.setdefault(line["category"], {})
                value = table.item(i, 2).text().strip()
                if value:
                    category[line["sku"]] = value
                else:
                    category.pop(line["sku"], None)
            estimate(verify_geometry(doc), rates)
            p["quote_rates"] = rates
            self._apply(doc, p, "Edit draft PHP rates")

    def bill(self):
        if (shell := _inspector_shell()) is not None:
            self._active()
            shell.set_stage("make")
            return
        doc, p = self._active()
        compiled = verify_geometry(doc)
        cut_parts = make_parts(compiled)
        cut_ids = {part["part_id"] for part in cut_parts}
        dialog = Qt.QDialog(main_window())
        dialog.setWindowTitle(local("Cut list", "拆单 / 板件清单"))
        dialog.resize(1050, 590)
        layout = Qt.QVBoxLayout(dialog)
        count = sum(part["quantity"] for part in cut_parts)
        layout.addWidget(Qt.QLabel(local(
            "{count} boards in draft cut list", "本次草稿拆单共 {count} 件板件",
        ).format(count=count)))
        rows = compiled["parts"]
        table = Qt.QTableWidget(len(rows), 11)
        table.setHorizontalHeaderLabels([
            local("Board", "板件"), local("Part ID", "板件编号"), local("Material", "板材"),
            local("Qty", "数量"), local("Finished (mm)", "成品尺寸（毫米）"), local("Blank (mm)", "毛坯尺寸（毫米）"),
            local("Banded edges", "封边数"), local("Operations", "孔槽等加工数"), local("Scope", "拆单状态"),
            local("Hand", "左右手"), local("Missing info", "缺失信息"),
        ])
        table.setEditTriggers(Qt.QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(Qt.QAbstractItemView.SelectRows)
        table.verticalHeader().hide()
        table.horizontalHeader().setSectionResizeMode(Qt.QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(2, Qt.QHeaderView.Stretch)
        for i, part in enumerate(rows):
            pid = part["part_id"]
            sku = part["material"]
            if pid in cut_ids:
                scope = local("Included", "纳入拆单")
            elif not part["in_draft_scope"]:
                scope = local("Out of scope", "不在本次范围")
            elif part["classification"] == "purchased":
                scope = local("Purchased", "外购件")
            else:
                scope = local("Reference", "参考件")
            values = (board_label(part["role"]), pid, local(sku, MATERIAL_LABELS.get(sku, sku)),
                      part["quantity"], _dimensions(part["finished"]), _dimensions(part["blank"]),
                      sum(bool(edge) for edge in part["edges"].values()), len(part["operation_ids"]), scope,
                      (part.get("hand") or "-") + (local(" (mirrored)", "（镜像）") if part.get("mirrored") else ""),
                      ", ".join(local(key, {"thickness": "板厚", "edges": "封边", "machining": "加工"}[key])
                                for key, value in (part.get("completeness") or {}).items()
                                if value in {"assumed", "undefined"}) or "-")
            for j, value in enumerate(values):
                table.setItem(i, j, Qt.QTableWidgetItem(str(value)))
            table.item(i, 2).setToolTip(sku)
        layout.addWidget(table, 3)

        findings = [local("REFERENCE ONLY / Production unavailable", "仅供审核，暂不能投产")]
        for issue in compiled["issues"]:
            code = issue["code"]
            roles = f"  ({', '.join(issue['roles'])})" if issue.get("roles") else ""
            findings.append(f"{local(code, ISSUES.get(code, code))}  |  {issue['subject']}{roles}")
        for item in compiled.get("classified_items", []):
            findings.append(local("Not cut", "不拆单") + f": {item['label']}  |  {item['classification'].upper()}"
                            f"  |  {item['source_path']}")
        try:
            nesting = plan(compiled, p.get("stock_profile"))
        except ValueError:
            findings.append(local("Check the reference stock and kerf settings.", "请检查参考板材与锯缝设置。"))
        else:
            for part in nesting["unplaced"]:
                reason = part["reason"]
                findings.append(f"{local(reason, ISSUES.get(reason, reason))}  |  {part['part_id']}")
        issues = Qt.QPlainTextEdit("\n".join(findings), dialog)
        issues.setReadOnly(True)
        layout.addWidget(issues, 1)
        buttons = _button_box(Qt.QDialogButtonBox.Close)
        buttons.rejected.connect(dialog.reject)
        change_scope = buttons.addButton(local("Set cut scope…", "设置拆单范围…"), Qt.QDialogButtonBox.ActionRole)
        export = buttons.addButton(local("Export reference job…", "导出参考工单…"), Qt.QDialogButtonBox.ActionRole)
        export.setEnabled(bool(cut_parts))
        change_scope.clicked.connect(lambda: dialog.done(2))
        export.clicked.connect(dialog.accept)
        layout.addWidget(buttons)
        result = dialog.exec()
        if result == 2:
            self.scope()
        elif result == Qt.QDialog.Accepted:
            self.export()

    def export(self):
        doc, p = self._active()
        verify_geometry(doc)
        target = _file(local("Export reference job", "导出参考工单"),
                       local("Reference job (*.zip)", "参考工单 (*.zip)"), save=True)
        if target:
            temp = TemporaryDirectory()
            folder = Path(temp.name)
            snapshot = folder / "project.FCStd"
            doc.saveCopy(str(snapshot))
            inp = folder / "project.json"
            inp.write_text(encode(p), encoding="utf-8")
            self._process(self._worker(), ["-m", "formamill.job", str(inp), str(target.with_suffix(".zip")),
                                         "--native", str(snapshot)], temp=temp)

    def exchange_dxf(self):
        doc, p = self._active()
        verify_geometry(doc)
        target = _file(local("DXF review only · finished contours", "仅供复核 · DXF 成品轮廓"),
                       "DXF (*.zip)", save=True)
        if not target:
            return
        message = local("One DXF per panel. Negative depths indicate front, positive back. "
                        "Verify faces and depths in the receiving software. Never run directly on a machine.",
                        "每块板一个 DXF。负深度代表正面，正深度代表背面。请在接收软件复核面向与深度。禁止直接上机。")
        if Qt.QMessageBox.question(main_window(), "DXF", message) != Qt.QMessageBox.Yes:
            return
        temp = TemporaryDirectory()
        inp = Path(temp.name) / "project.json"
        inp.write_text(encode(p), encoding="utf-8")
        self._process(self._worker(), ["-m", "formamill.dxf_exchange", str(inp),
                                       str(target.with_suffix(".zip"))], temp=temp)

    def import_dxf(self):
        path = _file(local("Import one DXF panel", "导入 DXF 单板"), "DXF (*.dxf *.DXF)")
        if not path:
            return
        thickness, ok = Qt.QInputDialog.getDouble(main_window(), "DXF",
            local("Finished thickness (mm)", "成品板厚（毫米）"), 18, 0.001, 1000, 3)
        if not ok:
            return
        modes = [local("Outer contour only", "仅外轮廓"),
                 local("All inner loops are through cuts", "所有内轮廓均切穿"),
                 local("Signed depths (negative front, positive back)", "按带符号深度（负值正面，正值背面）")]
        mode = pick("DXF", local("Confirm contour meaning", "确认轮廓含义"), modes)
        if not mode:
            return
        temp = TemporaryDirectory()
        target = Path(temp.name) / "panel.json"
        args = ["-m", "formamill.dxf_import", str(path), str(target), "--thickness", str(thickness)]
        if mode != modes[0]:
            args.append("--through" if mode == modes[1] else "--signed")

        def show_panel():
            p = json.loads(target.read_text(encoding="utf-8"))
            if not p["source_refs"][0]["units"]:
                prompt = local("This DXF has no units. Interpret coordinates as millimetres?",
                               "此 DXF 未注明单位。确认按毫米解释坐标？")
                if Qt.QMessageBox.question(main_window(), "DXF", prompt, Qt.QMessageBox.Yes | Qt.QMessageBox.No,
                                           Qt.QMessageBox.No) != Qt.QMessageBox.Yes:
                    return
            d = p["definitions"]["panel"]
            dims = " × ".join(f"{d[k]/1000:g}" for k in ("width", "depth", "height"))
            cuts = len(d["board_outlines"]["board"]["cutouts"])
            pockets = len(d["operations"]["board"])
            message = local(f"{dims} mm, {cuts} through cuts, {pockets} pockets.\n"
                            "Review only. Verify material, faces and depths before setting cut scope. Open?",
                            f"{dims} 毫米，{cuts} 个切穿轮廓，{pockets} 个盲槽。\n"
                            "仅供复核。请在设置拆单范围前核实材料、正反面和深度。打开工程？")
            if Qt.QMessageBox.question(main_window(), "DXF", message) == Qt.QMessageBox.Yes:
                doc = new_document(p)
                if (shell := _shell()) is not None:
                    shell.context.saves.record(doc)
                    shell.set_stage("design")
                self._fit()

        self._process(self._worker(), [*args, "--unitless-mm"], temp=temp, success=show_panel)

    def skp_panels(self):
        path = _file(local("Select panels from SKP", "从 SKP 选取板件"), "SketchUp (*.skp *.SKP)")
        if not path:
            return
        temp = TemporaryDirectory()
        target = Path(temp.name) / "boxes.json"

        def review():
            from .skp_selection import review_project
            from .ui.views.skp_panels import choose_panels
            data = json.loads(target.read_text(encoding="utf-8"))
            if not data["candidates"]:
                Qt.QMessageBox.information(main_window(), "SketchUp", local(
                    "No complete box components found. Open as a SketchUp reference to inspect other geometry.",
                    "未找到完整长方体构件。可打开 SketchUp 参考模型查看其他几何。"))
                return
            selected = choose_panels(main_window(), data)
            if selected:
                doc = new_document(review_project(data, selected))
                if (shell := _shell()) is not None:
                    shell.context.saves.record(doc)
                    shell.set_stage("design")
                self._fit()

        self._process(self._worker(), ["-m", "formamill.skp_panels", str(path), str(target)],
                      temp=temp, success=review)

    def skp_photos(self):
        path = _file(local("Photograph SketchUp file", "拍摄 SketchUp 文件"), "SketchUp (*.skp *.SKP)")
        if path:
            from .agent_desktop import profile_path
            from .ui.views.skp_photos import show_skp_photos
            show_skp_photos(main_window(), self._worker(), path, profile_path() / "sketchup-cache",
                            lambda: ((shell.context.project() or {}) if (shell := _shell()) is not None else {}).get("materials"))

    def import_reference(self):
        path = _file(local("Open SKP reference", "打开 SKP 参考"), "SketchUp (*.skp)")
        if path:
            temp = TemporaryDirectory()
            target = Path(temp.name) / "preview.jsonl.gz"
            self._process(self._worker(), ["-m", "formamill.skp_preview", str(path), str(target)],
                          temp=temp, success=lambda: self._show_reference(target))

    def _show_reference(self, target):
        doc = App.newDocument()
        progress = Qt.QProgressDialog(local("Loading SketchUp geometry…", "正在加载 SketchUp 几何…"),
                                      local("Cancel", "取消"), 0, 0, main_window())
        progress.setWindowModality(QtCore.Qt.ApplicationModal)
        progress.setAutoReset(False)
        progress.show()
        try:
            self._populate_reference(doc, target, progress)
        except Exception:
            App.closeDocument(doc.Name)
            raise
        finally:
            progress.close()
            progress.deleteLater()

    def _populate_reference(self, doc, target, progress):
        import Mesh
        doc.Label = local("SketchUp reference", "SketchUp 参考")
        group = doc.addObject("App::DocumentObjectGroup", "Reference")
        group.Label = local("SketchUp reference (excluded from BOM)", "SketchUp 参考（不计入 BOM）")
        losses, objects = [], []
        with gzip.open(target, "rt", encoding="utf-8") as stream:
            metadata = json.loads(stream.readline())
            group.addProperty("App::PropertyString", "SourceHash", "Source").SourceHash = metadata["sha256"]
            group.addProperty("App::PropertyString", "SourceFile", "Source").SourceFile = metadata["file"]
            if (tree := metadata.get("instance_tree")) is not None:
                group.addProperty("App::PropertyString", "InstanceTree", "Source").InstanceTree = encode(tree)
                group.setEditorMode("InstanceTree", 1)
            del metadata, tree
            for line in stream:
                if len(objects) % 64 == 0:
                    progress.setLabelText(local(f"Loading SketchUp · {len(objects)} meshes",
                                                f"正在加载 SketchUp · 已读取 {len(objects)} 组网格"))
                    Qt.QApplication.processEvents()
                    if progress.wasCanceled():
                        raise ValueError(local("SketchUp import canceled.", "已取消 SketchUp 导入。"))
                row = json.loads(line)
                points, triangles = row["points"], row["triangles"]
                facets = [tuple(points[i] for i in triangles[n:n+3]) for n in range(0, len(triangles), 3)]
                mesh = Mesh.Mesh(facets)
                if mesh.CountFacets != len(facets):
                    degenerate = 0
                    for a, b, c in facets:
                        x, y, z = [b[i] - a[i] for i in range(3)]
                        u, v, w = [c[i] - a[i] for i in range(3)]
                        area2 = dist((y*w-z*v, z*u-x*w, x*v-y*u), (0, 0, 0))
                        degenerate += area2 < 1e-4 or min(dist(a, b), dist(b, c), dist(a, c)) < 1e-5
                    duplicates = len(facets) - len({tuple(sorted(tuple(p) for p in facet)) for facet in facets})
                    losses.append({"name": row["name"], "source_facets": len(facets),
                                   "native_facets": mesh.CountFacets, "near_degenerate_candidates": degenerate,
                                   "duplicate_triangle_candidates": duplicates})
                obj = doc.addObject("Mesh::Feature", "SourceMesh")
                obj.Label, obj.Mesh = row["name"], mesh
                obj.ViewObject.ShapeColor = tuple(row["rgba"][:3])
                objects.append(obj)
        group.Group = objects
        group.addProperty("App::PropertyString", "FacetAudit", "Source").FacetAudit = encode(losses)
        doc.recompute()
        self._fit()

    def render_example(self):
        from .render.examples import island, island_settings
        from .shell import current
        new_document(island())
        if (shell := current()) is not None and shell.stage == "start":
            shell.set_stage("design")
        self._fit()
        return self.render(initial=island_settings())

    def render(self, *, initial=None):
        from .ui.views.render_view import show_studio
        doc, _ = active()
        if self.assistant_dock is None:
            self.activate_assistant()
        service = self.assistant_dock.service
        return show_studio(main_window(), service, service.bind(doc), initial, auto_preview=True)

    def ai(self):
        if (shell := _inspector_shell()) is not None and shell.palette is not None:
            shell.palette.open(ask=True)
            return
        self.activate_assistant()
        self.assistant_dock.raise_()
        self.assistant_dock.input.setFocus()

    def ai_classic(self):
        doc, p = self._active()
        binding = self.edit_bindings.get(doc.Name)
        message, okay = Qt.QInputDialog.getMultiLineText(main_window(), "FormaMill", local("Describe a furniture edit", "描述要修改的内容"))
        if not okay or not message.strip():
            return
        task = _AIRequest(deepcopy(p), message, main_window())
        self.workers.append(task)

        def finish(preview, response):
            self.workers.remove(task)
            if preview is None:
                Qt.QMessageBox.information(main_window(), "FormaMill", response)
                return
            diff = local("Apply this draft edit?", "应用这项草稿修改？") + "\n\n" + response
            for key, label in (("added_parts", "新增板件"), ("removed_parts", "删除板件"), ("changed_parts", "修改板件")):
                diff += f"\n{local(key, label)}: {len(preview[key])}"
            if Qt.QMessageBox.question(main_window(), "FormaMill", diff) == Qt.QMessageBox.Yes:
                if digest(read_project(doc)) != preview["previous_revision"]:
                    Qt.QMessageBox.warning(main_window(), "FormaMill", local("Project changed. Request a new preview.", "工程已变更，请重新预览。"))
                else:
                    self._apply(doc, preview["project"], "Apply AI draft edit", binding=binding)

        task.ready.connect(finish)
        task.start()

    def language(self):
        labels = list(LANGUAGES.values())
        current = LANGUAGES.get(Gui.getLocale(), LANGUAGES[ENGLISH])
        selected = pick("FormaMill", local("Interface language", "界面语言"), labels, labels.index(current))
        if selected is not None and selected != current:
            set_language(next(language for language, label in LANGUAGES.items() if label == selected))
            self.locale.refresh()
        if self.assistant_dock:
            self.assistant_dock.retranslate()

    def _worker(self):
        worker = os.environ.get("FORMAMILL_WORKER") or str(ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
        if not Path(worker).exists():
            raise ValueError(local("The FormaMill export/import worker is missing. See setup instructions.", "缺少 FormaMill 导入导出组件，请参阅安装说明。"))
        return worker

    def _process(self, executable, args, *, temp, success=None):
        process = QtCore.QProcess(main_window())
        process.setWorkingDirectory(str(ROOT))
        env = QtCore.QProcessEnvironment.systemEnvironment()
        env.remove("PYTHONHOME")
        env.remove("PYTHONPATH")
        for key in secret_names(env.keys()):
            env.remove(key)
        env.insert("PYTHONIOENCODING", "utf-8")
        worker_site = os.environ.get("FORMAMILL_SITE")
        if worker_site and executable == os.environ.get("FORMAMILL_WORKER"):
            env.insert("PYTHONPATH", worker_site + os.pathsep + str(ROOT))
        process.setProcessEnvironment(env)
        self.processes.append(process)
        log = Path(temp.name) / "worker.log"
        process.setProcessChannelMode(QtCore.QProcess.MergedChannels)
        process.setStandardOutputFile(str(log))

        def complete(code, _status=None):
            if process not in self.processes:
                return
            self.processes.remove(process)
            try:
                if code:
                    detail = process.errorString()
                    if log.exists():
                        with log.open("rb") as stream:
                            stream.seek(max(0, log.stat().st_size - 16000))
                            detail = stream.read(16000).decode("utf-8", errors="replace")[-4000:] or detail
                    Qt.QMessageBox.warning(main_window(), "FormaMill", detail)
                elif success:
                    success()
                else:
                    Qt.QMessageBox.information(main_window(), "FormaMill", local("Output is ready.", "文件已生成。"))
            except Exception as exc:
                Qt.QMessageBox.warning(main_window(), "FormaMill", str(exc))
            finally:
                temp.cleanup()
                process.deleteLater()

        process.finished.connect(complete)
        process.errorOccurred.connect(lambda _error: complete(1))
        process.start(executable, args)
        Gui.getMainWindow().statusBar().showMessage(local("FormaMill worker is running", "FormaMill 正在处理"), 3500)

    @staticmethod
    def _fit():
        if Gui.activeDocument():
            Gui.activeDocument().activeView().viewAxonometric()
            Gui.activeDocument().activeView().fitAll()


class _AIRequest(QtCore.QThread):
    ready = QtCore.Signal(object, str)

    def __init__(self, p, prompt, parent, *, brief=False):
        super().__init__(parent)
        self.project, self.prompt, self.brief = p, prompt, brief

    def run(self):
        try:
            from .agent_providers import load_config
            cfg = load_config()
            if cfg.cloud:
                raise ValueError("Use the Design Assistant for cloud models.")
            endpoint, model = cfg.endpoint, cfg.model
            if self.brief:
                from .brief import propose
                result, _ = propose(self.prompt, endpoint=endpoint, model=model)
                self.ready.emit(result, "")
                return
            proposal, _ = request_local(self.project, self.prompt, endpoint=endpoint, model=model)
            self.ready.emit(validate_proposal(self.project, proposal, request_text=self.prompt), proposal["message"])
        except Exception as exc:
            self.ready.emit(None, str(exc))


class _RevealObserver:
    """Reveal FormaMill projects saved headless (no GuiDocument.xml) after the GUI has finished restoring them.

    The GUI applies its own (missing) view state after the App restore signal, so the reveal is retried shortly
    afterwards and runs once per opened document."""

    def __init__(self):
        self.done = set()
        self.calls = []

    def _schedule(self, doc):
        self.calls.append(doc.Name)
        if doc.FileName and doc.FileName not in self.done:
            for delay in (0, 250, 1000):
                QtCore.QTimer.singleShot(delay, lambda name=doc.Name: _reveal(name, self.done))

    slotFinishRestoreDocument = slotActivateDocument = _schedule


def _reveal(name, done):
    try:
        doc = App.getDocument(name)
    except (NameError, RuntimeError):
        return
    if doc.FileName in done or Gui.getDocument(name) is None:
        return
    if reveal_headless_saved(doc) and all(o.ViewObject is None or o.ViewObject.Visibility for o in doc.Objects):
        done.add(doc.FileName)
        view = Gui.getDocument(name).activeView()
        if view is not None and hasattr(view, "fitAll"):
            view.fitAll()


_OBSERVER = None


def install_reveal_observer():
    global _OBSERVER
    if _OBSERVER is None:
        _OBSERVER = _RevealObserver()
        App.addDocumentObserver(_OBSERVER)
