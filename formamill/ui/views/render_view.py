"""Local product photography panel. The same revision-bound worker serves MCP and the desktop."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ..tokens import STUDIO
from . import theme
from ...render import ASPECTS, FINISHES, LIGHTS, LONG_EDGE, PRESETS, SLOTS, VIEWS, boards, dimensions, settings, slot
from ...render.aisle import find_aisle
from ...render.library import BUILTIN, words
from .material_picker import icon as material_icon
from .render_share import file_language
from .render_session import RenderSession, copy_output
from .render_widgets import ASSETS, Preview, combo, inspect_photo, photo_font, plain, spin, surface_swatches, title, tr


class Studio(Qt.QDialog, RenderSession):
    def __init__(self, parent, service, binding, initial=None, artwork=None, sample=None):
        super().__init__(parent, objectName="FMStudio")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setPalette(parent.palette())
        self.setFont(photo_font())
        self.setWindowTitle(tr("Product photography", "产品渲染", "產品算圖") + "  ·  Forma Mill")
        available = parent.screen().availableGeometry()
        width = max(720, min(1250, available.width() - 56))
        self.setMinimumSize(720, 464)
        self.resize(width, min(735, available.height() - 85, round(width * .64) + 95))
        self.service, self.binding = service, binding
        self.operation = self.folder = self.pixmap = None
        self.advanced = self.draft = self.refresh_pending = self.queue_final = False
        self.saved = self.requested = self.current_task = self.current_key = self.previous_image = None
        self.after_render = None
        self.cache = {}
        self.drafts = set()
        self.finished.connect(self._release)
        self.artwork, self.sample = artwork, sample
        current = service.host.active()
        if service.bind(current) != binding:
            raise ValueError(tr("Reopen this panel for the current revision.", "工程已变更，请重新打开渲染面板。", "工程已變更，請重新開啟算圖面板。"))
        self.compiled = service.host.verify(current)
        self.rows = boards(self.compiled)
        r = settings(initial if initial is not None else {"views": ["overview"]}, self.compiled, local=True)
        self.canvas_pose = r.get("canvas_view") or self._read_canvas()
        self.selected_module = self._selection(current)
        self.overrides = {f["target"]: deepcopy(f) for f in r["finishes"]}
        self.scene_id, self.scene_edits = r["preset"], {}
        layout = Qt.QHBoxLayout(self)
        # A size hint for the large thumbnails must not prevent the resize that folds them to one row.
        layout.setSizeConstraint(Qt.QLayout.SetNoConstraint)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(18)
        left = Qt.QVBoxLayout()
        layout.addLayout(left, 1)
        bar = Qt.QHBoxLayout()
        self.caption = plain(tr("Product preview", "产品预览", "產品預覽"))
        self.caption.setProperty("role", "title")
        self.caption.setToolTip(binding["revision"])
        bar.addWidget(self.caption, 1)
        self.compare = Qt.QPushButton(tr("Hold to compare", "按住看上张", "按住看上一張"), objectName="FMPhotoCompare")
        self.compare.setIcon(theme.icon("eye"))
        self.compare.pressed.connect(lambda: self._fit(True))
        self.compare.released.connect(self._fit)
        self.compare.hide()
        bar.addWidget(self.compare)
        self.reveal = Qt.QPushButton(tr("Show saved file", "打开保存位置", "開啟儲存位置"))
        self.reveal.setIcon(theme.icon("folder"))
        self.reveal.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.saved))))
        self.reveal.hide()
        bar.addWidget(self.reveal)
        left.addLayout(bar)
        self.image = Preview(tr("Check the settings and click Preview.", "检查设置后，点击快速预览。", "檢查設定後，點擊快速預覽。"))
        self.image.setWordWrap(True)
        self.image.resized.connect(self._fit)
        self.image.clicked.connect(lambda: inspect_photo(self, self.pixmap, self.caption.text()))
        self.image.setToolTip(tr("Click to zoom", "点击放大查看", "點擊放大檢視"))
        self.image.setAccessibleName(self.image.toolTip())
        self.image.setObjectName("FMRenderImage")
        self.image.setAlignment(QtCore.Qt.AlignCenter)
        self.image.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Ignored)
        self.image.setMinimumSize(260, 190)
        left.addWidget(self.image, 1)
        self.status = plain()
        self.status.setProperty("role", "sub")
        progress = Qt.QHBoxLayout()
        progress.addWidget(self.status, 1)
        left.addLayout(progress)
        self.busy = Qt.QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setTextVisible(False)
        self.busy.setFixedHeight(4)
        self.busy.hide()
        left.addWidget(self.busy)
        self.files = Qt.QWidget()
        files = Qt.QHBoxLayout(self.files)
        files.setContentsMargins(0, 0, 0, 0)
        left.addWidget(self.files)
        self.result = combo([], None, "result")
        self.result.setEnabled(False)
        self.result.currentIndexChanged.connect(self._display)
        files.addWidget(self.result, 1)
        self.save_button = Qt.QPushButton(tr("Save image…", "另存图片…", "另存圖片…"))
        self.open_button = Qt.QPushButton(tr("Open folder", "打开文件夹", "開啟資料夾"))
        for button, action in ((self.save_button, self._save), (self.open_button, self._open)):
            button.clicked.connect(action)
            button.setEnabled(False)
            files.addWidget(button)
        self.side = Qt.QWidget()
        self.side.setSizePolicy(Qt.QSizePolicy.Fixed, Qt.QSizePolicy.Ignored)
        self.side.setFixedWidth(388)
        side = Qt.QVBoxLayout(self.side)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(12)
        layout.addWidget(self.side)
        heading = plain(tr("Scene presets", "场景风格", "場景風格"))
        heading.setProperty("role", "title")
        top = Qt.QHBoxLayout()
        top.addWidget(heading)
        top.addStretch()
        self.styles = Qt.QToolButton(objectName="FMRenderRecipes")
        self.styles.setText(tr("Settings", "配方", "配方"))
        self.styles.setPopupMode(Qt.QToolButton.InstantPopup)
        menu = Qt.QMenu(self.styles)
        menu.addAction(tr("Save settings…", "保存配方…", "儲存配方…"), self._save_settings)
        menu.addAction(tr("Open in new panel…", "在新窗口载入配方…", "在新視窗載入配方…"), self._open_settings)
        self.styles.setMenu(menu)
        top.addWidget(self.styles)
        self.explore = Qt.QToolButton(objectName="FMRenderExplore")
        self.explore.setText(tr("Explore", "互动与风格", "互動與風格"))
        self.explore.setPopupMode(Qt.QToolButton.InstantPopup)
        wider = Qt.QMenu(self.explore)
        wider.addAction(tr("Tour for a customer…", "客户漫游…", "客戶漫遊…"), lambda: self._explore("tour"))
        wider.addAction(tr("Photo to relight and repaint…", "可调灯光、换饰面的照片…", "可調燈光、換飾面的照片…"), lambda: self._explore("living"))
        wider.addAction(tr("Nine looks…", "九种风格…", "九種風格…"), lambda: self._explore("looks"))
        wider.addAction(tr("Match a reference photo…", "参考一张照片…", "參考一張照片…"), lambda: self._explore("match"))
        wider.addSeparator()
        wider.addAction(tr("Open a customer's reply…", "打开客户的回复…", "開啟客戶的回覆…"), self._choices)
        self.explore.setMenu(wider)
        top.addWidget(self.explore)
        self.toggle = Qt.QPushButton(objectName="FMRenderAdvanced")
        self.toggle.setIcon(theme.icon("settings"))
        self.toggle.clicked.connect(lambda: self.mode(not self.advanced))
        top.addWidget(self.toggle)
        side.addLayout(top)
        self.presets = Qt.QButtonGroup(self)
        choices = self.grid = Qt.QGridLayout()
        choices.setSpacing(8)
        for i, name in enumerate(PRESETS):
            b = Qt.QToolButton(objectName="FMRender_" + name)
            b.setProperty("scene", True)
            b.setProperty("preset", name)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            b.setCheckable(True)
            b.setText(title(name))
            b.setToolTip(tr("Example style", "风格示例", "風格範例") + " · " + title(name))
            b.setToolButtonStyle(QtCore.Qt.ToolButtonTextUnderIcon)
            b.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Fixed)
            thumb = ASSETS / (name + ".jpg")
            if thumb.is_file():
                b.setIcon(QtGui.QIcon(str(thumb)))
                b.setIconSize(QtCore.QSize(80, 45))
            self.presets.addButton(b)
            b.setChecked(name == r["preset"])
            choices.addWidget(b, i // 2, i % 2)
        side.addLayout(choices)
        tabs = self.tabs = Qt.QTabWidget()
        tabs.setMinimumWidth(272)
        tabs.setMaximumWidth(408)
        side.addWidget(tabs, 1)

        def page(label):
            scroll = Qt.QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(Qt.QFrame.NoFrame)
            panel = Qt.QWidget()
            form = Qt.QFormLayout(panel)
            form.setFieldGrowthPolicy(Qt.QFormLayout.AllNonFixedFieldsGrow)
            form.setContentsMargins(1, 14, 7, 8)
            form.setVerticalSpacing(12)
            form.setHorizontalSpacing(14)
            scroll.setWidget(panel)
            tabs.addTab(scroll, label)
            return form

        camera = page(tr("Camera", "镜头", "鏡頭"))
        self.views = {}
        shots = Qt.QGridLayout()
        for i, key in enumerate(VIEWS):
            if key == "aisle" and not find_aisle(self.rows):
                continue
            check = Qt.QCheckBox(title(key), objectName="FMRender_" + key)
            if key == "aisle":
                check.setToolTip(tr("Look down the aisle between facing cabinets. Automatic wide-angle framing.",
                                    "从两排相对的高柜中间取景，自动使用广角。", "從兩排相對的高櫃中間取景，自動使用廣角。"))
            check.setChecked(key in r["views"])
            self.views[key] = check
            shots.addWidget(check, i // 2, i % 2)
        camera.addRow(shots)
        self.canvas = Qt.QCheckBox(tr("Match the design view", "沿用画布视角", "沿用畫布視角"), objectName="FMCanvas")
        self.canvas.setChecked("canvas_view" in r)
        self.canvas.setToolTip(tr("Reuse orientation and projection. Refit the subject to the photo format.",
                                  "沿用三维视图的朝向和投影方式，按出图画幅重新取景。",
                                  "沿用三維視圖的朝向和投影方式，依輸出畫幅重新取景。"))
        self.canvas.setVisible(self.canvas_pose is not None)
        camera.addRow(self.canvas)
        self.aspect = combo(ASPECTS, r["aspect"], "aspect")
        camera.addRow(tr("Format", "画幅", "畫幅"), self.aspect)
        self.quality = combo(LONG_EDGE, r["quality"], "quality")
        for i, (quality, edge) in enumerate(LONG_EDGE.items()):
            self.quality.setItemText(i, f"{title(quality)}  ·  {edge} px")
        camera.addRow(tr("Output", "输出", "輸出"), self.quality)
        ids = sorted({r["module_id"] for r in self.rows}) + [r["part_id"] for r in self.rows]
        self.focus = combo(["", *ids], r.get("focus", ""), "focus")
        self.focus.setItemText(0, tr("Entire design", "整个工程", "整個工程"))
        camera.addRow(tr("Frame", "取景", "取景"), self.focus)
        self.isolate = Qt.QCheckBox(tr("Only the selection", "仅拍所选柜体或板件", "僅拍選取的櫃體或板件"))
        self.isolate.setChecked(r["isolate"])
        self.isolate.setEnabled(bool(self.focus.currentData()))
        self.focus.currentIndexChanged.connect(self._focus)
        camera.addRow("", self.isolate)
        self.angle = spin(-66, 65, r.get("angle", -66), "°")
        self.angle.setSpecialValueText(tr("Automatic", "自动", "自動"))
        camera.addRow(tr("View angle", "左右角度"), self.angle)
        self.lens = spin(24, 100, r["lens_mm"], " mm")
        camera.addRow(tr("Lens", "焦距"), self.lens)
        self.canvas.clicked.connect(self._canvas_changed)
        self._canvas_controls()
        self.zoom = spin(70, 160, r["zoom"], " %")
        self.zoom.setToolTip(tr("100% fits the subject. Larger values may crop it.",
                                "100% 自动取景，放大可能裁切产品。", "100% 自動取景，放大可能裁切產品。"))
        camera.addRow(tr("Zoom", "画面缩放", "畫面縮放"), self.zoom)
        self.mask = Qt.QCheckBox(tr("Include product mask for AI editing", "附带产品蒙版，供 AI 换背景", "附帶產品遮罩，供 AI 換背景"))
        self.mask.setChecked(r["product_mask"])
        camera.addRow(self.mask)
        hint = plain(tr("Front is orthographic. The mask shows the product in white, including glass.",
                        "正立面采用正投影。蒙版用白色标出产品范围，包含玻璃。", "正立面採用正投影。遮罩以白色標示產品範圍，包含玻璃。"))
        hint.setProperty("role", "hint")
        camera.addRow(hint)

        surfaces = page(tr("Finishes", "材质", "材質"))
        opaque = [r for r in self.rows if r["material"] != "REF_GLASS_6"]
        targets = [s for s in SLOTS if any(slot(r) == s for r in opaque)]
        targets += sorted({r["material"] for r in opaque}) + sorted({r["module_id"] for r in opaque})
        targets += [r["part_id"] for r in opaque]
        self.target = combo(dict.fromkeys(targets), next(iter(self.overrides), None), "target")
        surfaces.addRow(tr("Surface", "应用范围", "套用範圍"), self.target)
        self.finish = combo(["", *FINISHES, "sample"], "", "finish")
        own = (self.compiled.get("visual") or {}).get("materials", {})
        for key, material in {**own, **BUILTIN}.items():
            if self.finish.findData(key) < 0:
                self.finish.addItem(material_icon(key, material), words(key, material, file_language()), key)
        self.finish.setEnabled(bool(targets))
        surface_swatches(self.finish)
        self.finish.setItemText(0, tr("Inherit", "沿用原设置", "沿用原設定"))
        surfaces.addRow(tr("Material", "材质", "材質"), self.finish)
        self.sample_button = Qt.QPushButton(tr("Use my texture…", "导入板材图片…", "匯入板材圖片…"))
        self.sample_button.setEnabled(bool(targets))
        self.sample_button.clicked.connect(self._sample)
        surfaces.addRow(self.sample_button)
        self.sample_width = spin(50, 10000, r.get("sample_width_mm", 1200), " mm")
        surfaces.addRow(tr("Tile width", "纹理实际宽度", "紋理實際寬度"), self.sample_width)
        self.sample_width.setToolTip(tr("The physical width of one full repeat. Use a seamless, straight-on image.",
                                       "图片在板材上平铺一次的宽度。建议使用无缝、正拍的纹理图。",
                                       "圖片在板材上平鋪一次的寬度。建議使用無縫、正拍的紋理圖。"))
        self.color = Qt.QPushButton()
        self.color.clicked.connect(self._color)
        surfaces.addRow(tr("Tint", "颜色", "顏色"), self.color)
        self.rough = spin(4, 100, 4, " %")
        self.rough.setSpecialValueText(tr("Automatic", "自动", "自動"))
        surfaces.addRow(tr("Roughness", "粗糙度"), self.rough)
        self.changes = plain()
        surfaces.addRow(self.changes)
        reset = Qt.QPushButton(tr("Restore project finishes", "还原工程材质", "還原工程材質"))
        reset.clicked.connect(self._reset)
        surfaces.addRow(reset)
        surfaces.addRow(plain(tr("Render only. The design, order and price stay unchanged.",
                                 "换材质只影响图片，工程、拆单和报价都不会改变。", "換材質只影響圖片，工程、拆單和報價都不會改變。")))
        self.target.currentIndexChanged.connect(self._target)
        self.finish.currentIndexChanged.connect(self._edit)
        self.rough.valueChanged.connect(self._edit)
        self._target()

        room = page(tr("Lighting", "灯光与布景", "燈光與佈景"))
        self.key = combo(("left", "right"), r["key"], "key")
        room.addRow(tr("Window", "窗光方向"), self.key)
        self.light = combo(LIGHTS, r["light"], "light")
        room.addRow(tr("Time of day", "时间", "時間"), self.light)
        self.exposure = spin(-2, 2, r["exposure"], " EV", 2)
        room.addRow(tr("Exposure", "曝光"), self.exposure)
        self.true = Qt.QCheckBox(tr("True colour, for comparing finishes", "真实色彩，便于比对饰面", "真實色彩，便於比對飾面"))
        self.true.setChecked(r["tone"] == "true")
        room.addRow(self.true)
        self.lighting = spin(0, 150, r["lighting"], " %")
        room.addRow(tr("Shelf lights", "柜内灯带", "櫃內燈帶"), self.lighting)
        self.floor = combo(("planks", "parquet", "plain", "marble"), r["floor"], "floor")
        self.wall = combo(("white", "ivory", "taupe", "graphite", "sage"), r["wall"], "wall")
        surface_swatches(self.floor)
        surface_swatches(self.wall)
        room.addRow(tr("Floor", "地板"), self.floor)
        room.addRow(tr("Wall", "墙面", "牆面"), self.wall)
        self.decor = Qt.QCheckBox(tr("Style empty shelves and walls", "添加摆件与挂画", "加入擺件與掛畫"))
        self.decor.setChecked(r["decor"])
        room.addRow(self.decor)
        self.art = Qt.QPushButton()
        self.art.clicked.connect(self._art)
        self._art_label()
        room.addRow(self.art)
        room.addRow(plain(tr("For tall runs with wall space, choose an AI-generated or local print (4:5). "
                             "Staging stays outside the cut list. No uploads.",
                             "高柜旁有空间时，可用 AI 生成的竖版画作（4:5）。布景不计入拆单，渲染不会上传文件。",
                             "高櫃旁有空間時，可用 AI 生成的直式畫作（4:5）。佈景不計入拆單，算圖不會上傳檔案。")))
        ai = page("AI")
        ai.addRow(plain(tr("Keep the product, change the room", "保留产品，替换环境", "保留產品，替換環境")))
        ai.addRow(plain(tr(
            "The AI mask includes the product and its props. For a clean cutout, use the studio preset.",
            "换景时会一并保留产品和前景摆件。只想展示产品，可选择纯色摄影棚。",
            "換景時會一併保留產品和前景擺件。只想展示產品，可選擇純色攝影棚。")))
        self.prepare_ai = Qt.QPushButton(tr("Generate masks only for this photo set", "仅生成原图和蒙版", "僅產生原圖與遮罩"))
        self.prepare_ai.clicked.connect(self._with_mask)
        self.try_ai = Qt.QPushButton(tr("Try built-in room…", "试用内置 AI 背景…", "試用內建 AI 背景…"),
                                     objectName="FMRenderTryRoom")
        self.try_ai.setProperty("primary", True)
        self.generate_ai = Qt.QPushButton(tr("Describe a new room…  ·  Online", "文字生成新背景…  ·  在线",
                                             "文字產生新背景…  ·  線上"), objectName="FMGenerateBackground")
        self.export_ai = Qt.QPushButton(tr("Export images and prompt…", "导出原图、蒙版和提示词…", "匯出原圖、遮罩與提示詞…"))
        self.import_ai = Qt.QPushButton(tr("Preview my background…", "导入背景并合成…", "匯入背景並合成…"))
        self.try_ai.clicked.connect(lambda: self._when_ready(lambda: self._background(True)))
        self.generate_ai.clicked.connect(lambda: self._when_ready(lambda: self._background(True, online=True)))
        self.export_ai.clicked.connect(lambda: self._when_ready(self._export_ai))
        self.import_ai.clicked.connect(lambda: self._when_ready(lambda: self._background(False)))
        self.ai_tools = (self.try_ai, self.generate_ai, self.import_ai, self.export_ai)
        for button in self.ai_tools:
            ai.addRow(button)
        ai.addRow(plain(tr(
            "Local by default. Online generation sends text to OpenAI only after confirmation and uses a paid "
            "API key. You can also use the exported kit with an image generator and import an empty room.",
            "默认离线。在线生图需要 API 密钥，确认后才向 OpenAI 发送文字并计费。"
            "也可把导出的文件交给 ChatGPT 生图，再导入空房间背景。",
            "預設離線。線上生圖需要 API 金鑰，確認後才向 OpenAI 傳送文字並計費。"
            "也可把匯出的檔案交給 ChatGPT 生圖，再匯入空房間背景。")))
        ai.addRow(self.prepare_ai)
        self.presets.buttonClicked.connect(self._preset)
        self._allow_decor()
        self.preview = Qt.QPushButton(tr("Preview", "快速预览", "快速預覽"), objectName="FMRenderPreview")
        self.final = QtGui.QAction(tr("Render to history only", "仅生成到出图记录", "僅產生至算圖記錄"),
                                  self, objectName="FMRenderFinal")
        menu.addSeparator()
        menu.addAction(self.final)
        self.stop = Qt.QPushButton(tr("Cancel", "取消"), objectName="FMRenderStop")
        self.stop.hide()
        self.stop.clicked.connect(self._cancel)
        progress.addWidget(self.stop)
        self.preview.clicked.connect(lambda: self.launch(True))
        self.final.triggered.connect(lambda: self.launch(False))
        actions = Qt.QHBoxLayout()
        from .render_quick import QuickControls
        self.quick = QuickControls(self)
        left.addWidget(self.quick.shots)
        side.addWidget(self.quick, 1)
        self.save_final = Qt.QPushButton(objectName="FMRenderSave")
        self.save_final.clicked.connect(self._save_final)
        self.save_final.setCursor(QtCore.Qt.PointingHandCursor)
        for button in (self.preview, self.save_final):
            button.setMinimumHeight(36)
            actions.addWidget(button)
        self.save_final.setMinimumHeight(46)
        side.addLayout(actions)
        for b in self.findChildren(Qt.QPushButton):
            b.setAutoDefault(False)
        self.timer = QtCore.QTimer(self, interval=250)
        self.timer.timeout.connect(self._poll)
        self.delay = QtCore.QTimer(self, singleShot=True, interval=320)
        self.delay.timeout.connect(self._auto)
        for widget in self.tabs.findChildren(Qt.QComboBox):
            if widget != self.target:
                widget.currentIndexChanged.connect(self._changed)
        for widget in self.tabs.findChildren(Qt.QCheckBox):
            widget.toggled.connect(self._changed)
        for widget in self.tabs.findChildren(Qt.QAbstractSpinBox):
            widget.valueChanged.connect(self._changed)
        self.presets.buttonClicked.connect(self._changed)
        self.tabs.currentChanged.connect(self._actions)
        self.mode(initial is not None and (len(r["views"]) > 1 or r["isolate"] or "sample_width_mm" in r))

    def mode(self, advanced, page=None):
        was_advanced = self.advanced
        self.advanced = advanced
        self.toggle.setText(tr("Quick view", "返回简洁模式", "返回簡潔模式") if advanced else
                            tr("Advanced", "高级设置", "進階設定"))
        self.styles.setVisible(advanced)
        self.tabs.setVisible(advanced)
        self.quick.setVisible(not advanced)
        self.quick.shots.setVisible(not advanced)
        self.files.setVisible(advanced)
        self._actions()
        self._adapt()
        if page is not None:
            self.tabs.setCurrentIndex(page)
        if not advanced:
            if self.result.currentData() and self.result.currentData().endswith("-mask"):
                self.result.setCurrentIndex(self.result.findData(self.result.currentData().removesuffix("-mask")))
            self.quick.sync()
            self._save_label()
            if was_advanced:
                try:
                    recipe = self.recipe()
                    if self.current_task and self.current_task.get("temporary"):
                        recipe.update(quality="preview", views=recipe["views"][:1], product_mask=False)
                    if self._key(recipe) != self.current_key:
                        self._changed()
                except (OSError, ValueError) as exc:
                    self.status.setText(str(exc))

    def _actions(self):
        visible = self.advanced and self.tabs.currentIndex() != 3
        self.preview.setVisible(visible)
        self.save_final.setVisible(visible or not self.advanced)
        self._save_label()

    def hasHeightForWidth(self):
        # Windows otherwise uses the old two-row size hint before a resize can switch layouts.
        return False

    def _adapt(self):
        short = self.height() < 670
        compact = self.height() < 610
        columns = 4 if self.advanced or compact else 2
        if columns != getattr(self, "_columns", None):
            self._columns = columns
            for i, button in enumerate(self.presets.buttons()):
                self.grid.removeWidget(button)
                self.grid.addWidget(button, i // columns, i % columns)
        width = min(388, max(300, round(self.width() * .34)))
        if self.side.width() != width:
            self.side.setFixedWidth(width)
        icon = (width - 24) // 4 - 12 if columns == 4 else min((width - 8) // 2 - 14, 130 if short else 172)
        for button in self.presets.buttons():
            button.setIconSize(QtCore.QSize(icon, round(icon * 9 / 16)))
            name = button.property("preset")
            small = {"studio": tr("Studio", "摄影棚", "攝影棚"), "boutique": tr("Gallery", "展厅", "展廳")}
            button.setText(small.get(name, title(name)) if columns == 4 and width < 365 else title(name))
        self.quick.adapt_shots(self.width() - width - 50)
        self.side.layout().setSpacing(6 if short else 12)
        self.quick.layout().setSpacing(5 if short else 10)
        for button in self.quick.samples.buttons():
            short_name = {"walnut": tr("Walnut", "胡桃"), "ivory": tr("Ivory", "米白"),
                          "graphite": tr("Dark", "墨灰")}
            button.setText(short_name.get(button.property("finish"), button.toolTip()) if width < 370 else button.toolTip())
            if button.text().isascii():
                button.setFont(theme.ui_font(11 if width < 330 else 12 if width < 370 else 14))
            button.setIconSize(QtCore.QSize(min(42, width // 6 - 16), 21))
            button.setFixedHeight(47 if short else 55)

    def _save_label(self):
        count = sum(check.isChecked() for check in self.views.values())
        text = {"standard": tr("Save HD image…", "保存高清图…", "儲存高畫質圖片…"),
                "print": tr("Save 4K image…", "保存 4K 图片…", "儲存 4K 圖片…"),
                "preview": tr("Save draft…", "保存预览图…", "儲存預覽圖…")}
        label = text[self.quality.currentData()] if count == 1 else tr(
            f"Save {count} shots…", f"保存 {count} 个镜头…", f"儲存 {count} 個鏡頭…")
        self.save_final.setText(label)
        self.save_final.setEnabled(count > 0 and not self.queue_final and (not self.timer.isActive() or self.draft))

    def _changed(self):
        self.reveal.hide()
        self.status.setToolTip("")
        self._save_label()
        self._lens_controls()
        if not self.advanced:
            self.quick.sync()
        if self.queue_final or (self.timer.isActive() and not self.draft):
            return
        if self.sender() == self.quality:
            if self.current_task and self.current_task.get("temporary"):
                self._preview_hint()
            return
        if not self.advanced:
            self.delay.start()
            self.refresh_pending = True
            self.status.setText(tr("Updating preview…", "正在更新预览…", "正在更新預覽…"))
        elif self.folder and not self.timer.isActive():
            self.status.setText(tr("Settings changed. Preview to update.",
                                   "设置已变更，点击快速预览更新图片。", "設定已變更，點擊快速預覽更新圖片。"))

    def reject(self):
        if self.requested is not None:
            answer = Qt.QMessageBox.question(self, self.windowTitle(),
                tr("Cancel saving and close?", "图片正在生成，取消保存并关闭吗？", "正在產生圖片，取消儲存並關閉嗎？"),
                Qt.QMessageBox.Yes | Qt.QMessageBox.No, Qt.QMessageBox.No)
            if answer != Qt.QMessageBox.Yes:
                return
            self._cancel()
        super().reject()

    def _save_settings(self):
        try:
            data = self.recipe()
            path, _ = Qt.QFileDialog.getSaveFileName(self, self.styles.text(), "settings.json", "JSON (*.json)")
            if not path:
                return
            if self.folder and Path(path).resolve().parent == self.folder.resolve():
                raise ValueError(tr("Save settings outside your render folder.", "请把配方另存到渲染文件夹之外。",
                                    "請把配方另存到算圖資料夾之外。"))
            saved = QtCore.QSaveFile(path)
            payload = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            if not saved.open(QtCore.QIODevice.WriteOnly) or saved.write(payload) != len(payload) or not saved.commit():
                raise OSError(saved.errorString())
            self.status.setText(tr("Settings saved. Local images are separate.", "配方已保存，自选图片需另行保留。",
                                   "配方已儲存，自選圖片需另行保留。"))
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def _open_settings(self):
        path, _ = Qt.QFileDialog.getOpenFileName(self, self.styles.text(), "", "JSON (*.json)")
        if path:
            try:
                source = Path(path)
                if source.stat().st_size > 2 * 1024**2:
                    raise ValueError(tr("Settings file too large.", "配方文件过大。", "配方檔案過大。"))
                data = json.loads(source.read_bytes())
                if isinstance(data, dict) and "settings" in data and "views" in data:
                    data = data["settings"]
                if not isinstance(data, dict):
                    raise ValueError(tr("Choose a settings file.", "请选择渲染配方文件。", "請選擇算圖配方檔案。"))
                self.loaded = show_studio(self.parentWidget(), self.service, self.binding, data, auto_preview=False)
                if self.loaded.sample_width.isEnabled():
                    self.loaded.status.setText(tr("Choose a local texture in Materials before previewing.",
                                                  "请到材质页重新选择本地纹理。", "請至材質頁重新選取本機紋理。"))
            except (ValueError, OSError, RuntimeError, RecursionError) as exc:
                self.status.setText(str(exc))

    # ------------------------------------------------------------------ interactive files, looks and customers
    @property
    def keys(self):
        """Where this computer keeps the key that signs customer offers."""
        return self.service.journal.path.parent

    def _explore(self, kind):
        try:
            self._check_binding()
            self._cancel()
            if kind in ("tour", "living"):
                from .render_share import ShareWindow
                self.child = ShareWindow(self, kind)
            else:
                from .render_looks import LooksWindow, from_photo
                ideas = None
                if kind == "match":
                    path, _ = Qt.QFileDialog.getOpenFileName(self, tr("Match a reference photo", "参考一张照片", "參考一張照片"), "",
                                                             "PNG / JPEG (*.png *.jpg *.jpeg)")
                    if not path:
                        return
                    ideas = from_photo(Path(path), {slot(r) for r in self.rows if r["material"] != "REF_GLASS_6"})
                self.child = LooksWindow(self, ideas)
            self.child.show()
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def propose(self, commands, summary):
        """Open commands as an ordinary proposal. Nothing changes before the user applies it."""
        self._check_binding()
        from ...shell import current
        shell = current()
        if shell is not None and shell.assistant is not None:
            shell.assistant.ensure_hooked()
            shell.assistant.add_fix(commands, summary)
        else:
            self.service.preview_local(self.binding, commands)
        self.status.setText(tr("Ready to review in the design window.", "已在设计窗口中等待审阅。", "已在設計視窗中等待審閱。"))
        self.parentWidget().activateWindow()

    def ask_about(self, part):
        """The clicked part goes with the words."""
        self.service.host.highlight(self.service.host.active(), [part.split("/")[0]])
        self.ask(part + ": ")

    def ask(self, text):
        """Put words in the assistant's box. Nothing is sent before the user presses Return."""
        from ...shell import current
        shell = current()
        if shell is None or shell.palette is None:
            return
        shell.palette.open(ask=True, text=" ".join(text.split()) + (" " if text.endswith(" ") else ""))

    def read_reply(self, data):
        """(what the customer sent, did the design change since)."""
        from ...render import offer
        found = offer.read(data, self.binding["project"], offer.key(self.keys))
        return found, found["revision"] != self.binding["revision"]

    def accept_choice(self, commands):
        try:
            self.propose(commands, tr("Customer's choice.", "客户的选择。", "客戶的選擇。"))
        except (ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def _choices(self):
        from ...render import offer
        from .tour_view import FILTER, show_reply
        path, _ = Qt.QFileDialog.getOpenFileName(self, tr("Open a customer's reply", "打开客户的回复", "開啟客戶的回覆"), "", FILTER)
        if not path:
            return
        try:
            with Path(path).open("rb") as stream:
                found, old = self.read_reply(stream.read(offer.LIMIT + 1))
            self.child = show_reply(self, found, old=old, propose=self.accept_choice, ask=self.ask)
        except (OSError, ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def _with_mask(self):
        self.mask.setChecked(True)
        if self.timer.isActive() and self.draft:
            self.queue_final = True
            self._lock(True)
            self.service.invoke("cancel", {"operation": self.operation})
            return
        self.launch(False)

    def _when_ready(self, action):
        try:
            if (self.current_task and self.current_task["settings"]["product_mask"]
                    and self.current_key == self._key(self.recipe()) and not self.timer.isActive()):
                action()
                return
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))
            return
        self.after_render = action
        self._with_mask()

    def _export_ai(self):
        from .render_background import export_kit
        parent = Qt.QFileDialog.getExistingDirectory(self, self.export_ai.text())
        if parent:
            try:
                view = self.result.currentData().removesuffix("-mask")
                folder = export_kit(self.folder, view, parent, self.result_key)
                self.status.setText(str(folder))
                QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))
            except (ValueError, OSError) as exc:
                self.status.setText(str(exc))

    def _background(self, example, *, online=False):
        from .render_background import Composition
        path = None
        if not example:
            selected, _ = Qt.QFileDialog.getOpenFileName(self, self.import_ai.text(), "", "PNG / JPEG (*.png *.jpg *.jpeg)")
            if not selected:
                return
            path = Path(selected)
        try:
            view = self.result.currentData().removesuffix("-mask")
            panel = Composition(self, self.folder, view, path, self.result_key)
            panel.show()
            if online:
                panel.describe()
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def _focus(self):
        if not self.focus.currentData():
            self.isolate.setChecked(False)
        self.isolate.setEnabled(bool(self.focus.currentData()))
        if aisle := self.views.get("aisle"):
            aisle.setEnabled(not self.canvas.isChecked() and not self.focus.currentData())
            if not aisle.isEnabled() and aisle.isChecked():
                aisle.setChecked(False)
                if not any(b.isChecked() for b in self.views.values()):
                    self.views["overview"].setChecked(True)

    def _read_canvas(self):
        try:
            return self.service.host.canvas_view()
        except (AttributeError, RuntimeError):
            return None

    def _selection(self, current):
        try:
            picked = self.service.host.selection(current)["instances"]
            if len(picked) == 1 and picked[0] in {row["module_id"] for row in self.rows}:
                return picked[0]
        except (AttributeError, RuntimeError):
            pass  # Some non-3D hosts do not provide CAD selection.
        return None

    def refresh_selection(self):
        current = self.service.host.active()
        if current and self.service.bind(current) == self.binding:
            self.selected_module = self._selection(current)
            self.quick.sync()

    def _canvas_controls(self):
        use = self.canvas.isChecked()
        for name, button in self.views.items():
            if use:
                with QtCore.QSignalBlocker(button):
                    button.setChecked(name == "overview")
            button.setEnabled(not use and not (name == "aisle" and self.focus.currentData()))
        self._lens_controls()

    def _lens_controls(self):
        fixed = not any(button.isChecked() for key, button in self.views.items()
                        if key not in ("aisle", "elevation"))
        self.angle.setEnabled(not self.canvas.isChecked() and not fixed)
        self.lens.setEnabled(not fixed and not (self.canvas.isChecked() and self.canvas_pose["orthographic"]))

    def _canvas_changed(self):
        if self.canvas.isChecked():
            self.canvas_pose = self._read_canvas() or self.canvas_pose
        self._canvas_controls()
        self._changed()

    def _allow_decor(self):
        allowed = self.presets.checkedButton().property("preset") != "studio"
        self.decor.setEnabled(allowed)
        self.art.setEnabled(allowed)

    def _preset(self):
        scene_id = self.presets.checkedButton().property("preset")
        if self.scene_id == scene_id:
            return
        self.scene_edits[self.scene_id] = dict(wall=self.wall.currentData(), floor=self.floor.currentData(),
                                                lighting=self.lighting.value(), decor=self.decor.isChecked())
        self.scene_id = scene_id
        defaults = self.scene_edits.get(scene_id, PRESETS[scene_id])
        for key in ("wall", "floor"):
            widget = getattr(self, key)
            widget.setCurrentIndex(widget.findData(defaults[key]))
        self.lighting.setValue(defaults["lighting"])
        self.decor.setChecked(defaults["decor"])
        self._allow_decor()

    def _target(self):
        spec = self.overrides.get(self.target.currentData(), {})
        with QtCore.QSignalBlocker(self.finish), QtCore.QSignalBlocker(self.rough):
            self.finish.setCurrentIndex(self.finish.findData(spec.get("finish", "")))
            self.rough.setValue(round(spec.get("roughness", 0) * 100))
        self.tint = spec.get("color")
        self._summary()

    def _edit(self):
        target, name = self.target.currentData(), self.finish.currentData()
        if not name:
            self.overrides.pop(target, None)
            self._target()
            return
        spec = {"target": target, "finish": name}
        if self.tint:
            spec["color"] = self.tint
        if self.rough.value() > self.rough.minimum():
            spec["roughness"] = self.rough.value() / 100
        if "grain_scale" in (old := self.overrides.get(target, {})) and old["finish"] == name:
            spec["grain_scale"] = old["grain_scale"]
        self.overrides[target] = spec
        self._summary()

    def _summary(self):
        self.color.setText(self.tint or tr("Pick colour…", "选择颜色…", "選取顏色…"))
        self.color.setEnabled(bool(self.finish.currentData()))
        self.rough.setEnabled(self.color.isEnabled())
        self.sample_width.setEnabled(any(f["finish"] == "sample" for f in self.overrides.values()))
        self.sample_button.setText(tr("Replace texture…", "更换并应用纹理…", "更換並套用紋理…") if self.sample
                                   else tr("Use my texture…", "导入板材图片…", "匯入板材圖片…"))
        self.sample_button.setToolTip(str(self.sample or ""))
        self.changes.setText("\n".join(f"{title(k)}  →  {title(f['finish'])} {f.get('color', '')}"
                                      for k, f in self.overrides.items()))

    def _color(self):
        selected = Qt.QColorDialog.getColor(QtGui.QColor(self.tint or STUDIO["tint"]), self)
        if selected.isValid():
            self.tint = selected.name()
            self._edit()
            self._changed()

    def _reset(self):
        self.overrides.clear()
        self.sample = None
        self._target()
        self._changed()

    def _sample(self):
        path, _ = Qt.QFileDialog.getOpenFileName(self, self.sample_button.text(), "", "PNG / JPEG (*.png *.jpg *.jpeg)")
        if path:
            self.sample = Path(path)
            self.tint = None
            self.finish.setCurrentIndex(self.finish.findData("sample"))
            self._edit()
            self._changed()

    def _art_label(self):
        self.art.setText(tr("Remove custom print", "移除自选挂画", "移除自選掛畫") if self.artwork else
                         tr("Choose artwork…", "选择挂画…", "選取掛畫…"))

    def _art(self):
        if self.artwork:
            self.artwork = None
        else:
            path, _ = Qt.QFileDialog.getOpenFileName(self, self.art.text(), "", "PNG / JPEG (*.png *.jpg *.jpeg)")
            if path:
                self.artwork = Path(path)
                self.decor.setChecked(True)
        self._art_label()
        self._changed()

    def recipe(self):
        data = {key: getattr(self, key).currentData() for key in ("aspect", "quality", "key", "light", "floor", "wall")}
        data["preset"] = self.presets.checkedButton().property("preset")
        data.update(lens_mm=self.lens.value(), zoom=self.zoom.value(), exposure=self.exposure.value(), lighting=self.lighting.value(),
                    views=[key for key, box in self.views.items() if box.isChecked()],
                    isolate=self.isolate.isChecked(), product_mask=self.mask.isChecked(),
                    decor=self.decor.isChecked(), finishes=list(self.overrides.values()),
                    tone="true" if self.true.isChecked() else "photo")
        if self.canvas.isChecked():
            data["canvas_view"] = self.canvas_pose
        elif self.angle.value() > -66:
            data["angle"] = self.angle.value()
        if focus := self.focus.currentData():
            data["focus"] = focus
        if not data["views"]:
            raise ValueError(tr("Choose a view.", "请至少选择一个镜头。", "請至少選擇一個鏡頭。"))
        if any(f["finish"] == "sample" for f in self.overrides.values()):
            if not self.sample:
                raise ValueError(tr("Choose a texture image first.", "请先导入板材图片。", "請先匯入板材圖片。"))
            data["sample_width_mm"] = self.sample_width.value()
        return settings(data, self.compiled, local=True)


    def _preview_hint(self):
        w, h = dimensions({"aspect": self.aspect.currentData(), "quality": self.quality.currentData()})
        self.status.setText(tr(f"Preview  ·  Save at {w} × {h}  ·  Click the image to zoom",
                               f"当前是预览图  ·  保存尺寸 {w} × {h}  ·  点图可放大",
                               f"目前是預覽圖  ·  儲存尺寸 {w} × {h}  ·  點圖可放大"))

    def show_result(self, task):
        if self.pixmap and not self.pixmap.isNull() and task != self.current_task:
            self.previous_image = self.pixmap.scaled(1280, 960, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
            self.compare.show()
        self.current_task = task
        self.folder = Path(task["destination"]) / "render"
        recipe = task["settings"]
        self.current_key = self._key(recipe) if task["revision"] == self.binding["revision"] else None
        self.result_key = recipe["key"]
        self.result.clear()
        for key in recipe["views"]:
            self.result.addItem(title(key), key)
            if recipe.get("product_mask"):
                self.result.addItem(title(key) + tr(" · Mask", " · 蒙版", " · 遮罩"), key + "-mask")
        w, h = dimensions(recipe)
        self.caption.setText(title(recipe["preset"]) + "  ·  " + title(recipe["views"][0]))
        caption = title(recipe["quality"]) + f"  ·  {w} × {h}"
        if task["revision"] != self.binding["revision"]:
            caption += "  ·  " + tr("Older revision", "旧修订", "舊修訂")
        if task.get("custom_artwork"):
            manifest = json.loads((self.folder / "render-manifest.json").read_bytes())
            if "artwork" not in manifest["assets"]:
                caption += "  ·  " + tr("No wall space for the print", "墙面不足，未放挂画", "牆面不足，未放掛畫")
        self.status.setText(caption)
        if task.get("temporary") and not self.advanced:
            self._preview_hint()
        self.image.setCursor(QtCore.Qt.PointingHandCursor)
        self.save_button.setText(tr("Save draft…", "另存预览图…", "另存預覽圖…") if recipe["quality"] == "preview"
                                 else tr("Save current image…", "另存当前图片…", "另存目前圖片…"))
        self.save_button.setEnabled(True)
        self.open_button.setEnabled(not task.get("temporary"))
        self.result.setEnabled(self.result.count() > 1)
        self._display()

    def _display(self):
        if key := self.result.currentData():
            if self.current_task:
                shot = key.removesuffix("-mask")
                label = title(shot) if shot == key else self.result.currentText()
                if self.current_task["settings"].get("canvas_view") and shot == key:
                    label = tr("Design view", "画布视角", "畫布視角")
                self.caption.setText(title(self.current_task["settings"]["preset"]) + "  ·  " + label)
            self.pixmap = QtGui.QPixmap(str(self.folder / (key + ".png")))
            self._fit()

    def _fit(self, compare=False):
        image = self.previous_image if compare or self.compare.isDown() else self.pixmap
        if image and not image.isNull():
            self.image.setPixmap(image.scaled(self.image.size(), QtCore.Qt.KeepAspectRatio,
                                              QtCore.Qt.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "quick"):
            self._adapt()
        self._fit()

    def _save(self):
        source = self.folder / (self.result.currentData() + ".png")
        path, _ = Qt.QFileDialog.getSaveFileName(self, self.save_button.text(), source.name, "PNG (*.png)")
        if path:
            try:
                if Path(path).resolve().parent == self.folder.resolve():
                    self.status.setText(tr("Choose another folder for the copy.", "请把副本保存到其他文件夹。",
                                           "請把副本儲存到其他資料夾。"))
                    return
                match = next(a for a in self.current_task["artifacts"] if a["name"] == source.name)
                copy_output(source, Path(path), match["sha256"])
                self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + Path(path).name)
            except (OSError, ValueError) as exc:
                self.status.setText(str(exc))

    def _open(self):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.folder)))


def show_studio(parent, service, binding, initial=None, *, previous=None, auto_preview=None):
    direct = initial is None and previous is None and auto_preview is not False
    if direct:
        # A second click on the toolbar should reveal the same work, without spawning another worker.
        for existing in parent.findChildren(Studio):
            if existing.isVisible() and existing.binding == binding and existing.service is service:
                existing.refresh_selection()
                if existing.isMinimized():
                    existing.showNormal()
                existing.raise_()
                existing.activateWindow()
                return existing
        # Prefer an existing local shot from this open document and revision. Never adopt remote jobs.
        for task in reversed(service.outputs.tasks.values()):
            if (task["owner"] == "desktop" and task["action"] == "render" and task["state"] == "ready"
                    and not task.get("temporary") and task.get("settings")
                    and task["document"] == binding["document"] and task["revision"] == binding["revision"]):
                root = Path(task["destination"])
                if (all((root / "render" / entry["name"]).is_file() for entry in task["artifacts"])
                        and all(not task.get("custom_" + key) or (root / key).is_file() for key in ("sample", "artwork"))):
                    previous, initial = task, task["settings"]
                    break
    artwork = sample = None
    if previous and previous.get("custom_artwork"):
        artwork = Path(previous["destination"]) / "artwork"
    if previous and previous.get("custom_sample"):
        sample = Path(previous["destination"]) / "sample"
    panel = Studio(parent, service, binding, initial, artwork, sample)
    if previous and previous["state"] == "ready":
        if not direct:
            panel.mode(True)
        panel.show_result(previous)
    panel.show()
    panel.raise_()
    if not previous and (auto_preview if auto_preview is not None else initial is None):
        panel.launch(True)
    elif not previous:
        panel.mode(True)
    return panel
