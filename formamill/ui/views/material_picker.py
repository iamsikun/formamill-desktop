"""Choose what a surface is made of: built-in materials, own ones, a supplier's picture, or one made in the open project."""
from __future__ import annotations

from ...libraries import ensure

ensure()                                                # samples are worked out in this process

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render import recipes
from ...render.library import BUILTIN, GROUPS, check_material, words
from .render_share import file_language
from .render_widgets import photo_font, plain, tr

KEY = QtCore.Qt.UserRole
NAMES = {"stone": ("Stone", "石材", "石材"), "wood": ("Wood", "木材", "木材"), "metal": ("Metal", "金属", "金屬"), "fabric": ("Fabric", "布料皮革", "布料皮革"),
         "paint": ("Paint", "涂料", "塗料"), "tile": ("Tile", "瓷砖", "瓷磚")}
PICTURE_NAMES = {"wood": NAMES["wood"], "marble": NAMES["stone"], "tile": NAMES["tile"], "fabric": ("Fabric", "布料", "布料"),
                 "leather": ("Leather", "皮革", "皮革"), "concrete": ("Concrete", "混凝土", "混凝土")}
ORDER, IDEA = ("Available to order", "可订购", "可訂購"), ("Visual idea only", "仅为视觉方案", "僅為視覺方案")
_DRAWN = {}


def group_of(kind):
    """The tab that fits a kind of surface."""
    return {"marble": "stone", "concrete": "stone", "wood": "wood", "steel": "metal", "brass": "metal", "chrome": "metal", "fabric": "fabric",
            "leather": "fabric", "tile": "tile", "paint": "paint", "gloss": "paint"}.get(kind, "stone")


def sample_image(material, width=132, height=88):
    """A QImage of one material. Safe outside the window's own thread."""
    if "picture" in material:
        reader = QtGui.QImageReader(str(material["picture"]))
        reader.setAutoTransform(True)
        image = reader.read()
        return image.scaled(width, height, QtCore.Qt.KeepAspectRatioByExpanding, QtCore.Qt.SmoothTransformation).copy(0, 0, width, height)
    data = recipes.preview(material["recipe"], width, height)
    return QtGui.QImage(data.tobytes(), width, height, 3 * width, QtGui.QImage.Format_RGB888).copy()


def _stamp(key, material):
    return key, repr(sorted(material.get("recipe", {}).items())) + str(material.get("picture", ""))


def icon(key, material):
    """The sample if it was drawn before, else a flat chip that needs no work."""
    if image := _DRAWN.get(_stamp(key, material)):
        return _icon(QtGui.QPixmap.fromImage(image))
    chip = QtGui.QPixmap(132, 88)
    chip.fill(QtGui.QColor(recipes.face(material.get("recipe", {"base": "stone"}))))
    return _icon(chip)


def _icon(pixmap):
    """The same picture when selected. A tint would change the colour that a person is judging."""
    result = QtGui.QIcon(pixmap)
    result.addPixmap(pixmap, QtGui.QIcon.Selected)
    return result


class Samples(QtCore.QThread):
    """Draw the missing samples one after another, so the window opens at once."""
    drawn = QtCore.Signal(str, object)

    def __init__(self, parent, rows):
        super().__init__(parent)
        self.rows = rows

    def run(self):
        for key, material in self.rows:
            if self.isInterruptionRequested():
                return
            try:
                image = sample_image(material)
            except (OSError, ValueError):
                continue
            _DRAWN[_stamp(key, material)] = image
            self.drawn.emit(key, image)


class PictureForm(Qt.QDialog):
    """The facts a picture cannot say itself."""

    def __init__(self, parent, name):
        super().__init__(parent)
        self.setFont(parent.font())
        self.setWindowTitle(tr("Material from a picture", "用图片添加材质", "用圖片加入材質"))
        form = Qt.QFormLayout(self)
        self.label = Qt.QLineEdit(name[:60])
        self.label.setMaxLength(60)
        self.kind = Qt.QComboBox()
        for key, text in PICTURE_NAMES.items():
            self.kind.addItem(tr(*text), key)
        self.size = Qt.QSpinBox()
        self.size.setRange(20, 10000)
        self.size.setValue(600)
        self.size.setSuffix(" mm")
        self.gloss = Qt.QSlider(QtCore.Qt.Horizontal)
        self.gloss.setRange(0, 100)
        self.gloss.setValue(45)
        self.product = Qt.QLineEdit()
        self.product.setMaxLength(120)
        for text, widget in ((tr("Name", "名称", "名稱"), self.label), (tr("Type", "类型", "類型"), self.kind),
                             (tr("Real width of the picture", "图片对应的实际宽度", "圖片對應的實際寬度"), self.size),
                             (tr("Gloss", "光泽", "光澤"), self.gloss), (tr("Supplier and product number", "供应商和型号", "供應商和型號"), self.product)):
            form.addRow(text, widget)
        form.addRow(plain(tr("Use a flat, evenly lit picture without shadows.", "请使用平整、光线均匀、无阴影的图片。", "請使用平整、光線均勻、無陰影的圖片。")))
        buttons = Qt.QDialogButtonBox(Qt.QDialogButtonBox.Ok | Qt.QDialogButtonBox.Cancel)
        buttons.button(Qt.QDialogButtonBox.Ok).setText(tr("Add", "添加", "加入"))
        buttons.button(Qt.QDialogButtonBox.Cancel).setText(tr("Cancel", "取消"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)


class MaterialPicker(Qt.QDialog):
    """``chosen`` sends a material ID that is in the library by then. ``project`` holds the open project's own materials."""
    chosen = QtCore.Signal(str)

    def __init__(self, parent, library, surface, *, group="stone", current=None, project=None, pictures=True):
        super().__init__(parent, objectName="FMMaterialPicker")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setFont(photo_font())
        self.setWindowTitle(tr("Choose a material", "选择材质", "選擇材質") + "  ·  " + surface)
        self.resize(900, 600)
        self.library = library
        made = {k: check_material(k, v) for k, v in (project or {}).items() if k not in library.pictures}
        self.fresh = {k: v for k, v in made.items() if v != library.own.get(k)}      # new to the library, or changed since
        self.key, self.recipe, self.thread, self.pictures = None, None, None, pictures
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        body = Qt.QHBoxLayout()
        layout.addLayout(body, 1)
        left = Qt.QVBoxLayout()
        body.addLayout(left, 1)
        self.tabs = Qt.QTabBar(objectName="FMMaterialTabs")
        self.tabs.setExpanding(False)
        self.tabs.setDrawBase(False)
        for name in GROUPS:
            self.tabs.setTabData(self.tabs.addTab(tr(*NAMES[name])), name)
        self.tabs.setTabData(self.tabs.addTab(tr("My materials", "我的材质", "我的材質")), "own")
        left.addWidget(self.tabs)
        self.grid = Qt.QListWidget(objectName="FMMaterialGrid")
        self.grid.setViewMode(Qt.QListView.IconMode)
        self.grid.setIconSize(QtCore.QSize(132, 88))
        self.grid.setGridSize(QtCore.QSize(146, 128))
        self.grid.setResizeMode(Qt.QListView.Adjust)
        self.grid.setMovement(Qt.QListView.Static)
        self.grid.setWordWrap(True)
        self.grid.currentItemChanged.connect(self._show)
        self.grid.itemDoubleClicked.connect(lambda _: self.guard(self._use))
        left.addWidget(self.grid, 1)
        side = Qt.QVBoxLayout()
        side.setSpacing(6)
        body.addLayout(side)
        self.big = Qt.QLabel(alignment=QtCore.Qt.AlignCenter)
        self.big.setFixedSize(280, 187)
        side.addWidget(self.big)
        self.name = Qt.QLineEdit(objectName="FMMaterialName")
        self.name.setMaxLength(60)
        side.addWidget(self.name)
        self.adjust = Qt.QWidget()
        form = Qt.QFormLayout(self.adjust)
        form.setContentsMargins(0, 0, 0, 0)
        side.addWidget(self.adjust)
        self.colour = Qt.QPushButton()
        self.colour.clicked.connect(self._pick_colour)
        form.addRow(tr("Colour", "颜色", "顏色"), self.colour)
        self.bars = {}
        for field, text, low, high in (("size_mm", tr("Pattern size", "纹理大小", "紋理大小"), 25, 250), ("angle", tr("Direction", "方向", "方向"), -90, 90),
                                       ("gloss", tr("Gloss", "光泽", "光澤"), 0, 100)):
            bar = Qt.QSlider(QtCore.Qt.Horizontal, objectName="FMMaterial_" + field)
            bar.setRange(low, high)
            bar.valueChanged.connect(lambda value, f=field: self._moved(f, value))
            form.addRow(text, bar)
            self.bars[field] = bar
        self.product = Qt.QLineEdit(objectName="FMMaterialProduct")
        self.product.setMaxLength(120)
        self.product.setPlaceholderText(tr("Supplier and product number", "供应商和型号", "供應商和型號"))
        self.product.textChanged.connect(self._status_text)
        side.addWidget(self.product)
        self.state = plain()
        self.state.setProperty("role", "hint")
        side.addWidget(self.state)
        side.addStretch()
        self.remove = self._button(tr("Remove from my materials", "从我的材质中移除", "從我的材質中移除"), self._remove)
        side.addWidget(self.remove)
        row = Qt.QHBoxLayout()
        layout.addLayout(row)
        hint = plain(tr("Ask your agent for a new material via MCP. Once you approve it, it is listed under My materials.",
                        "可让您的智能体通过 MCP 生成新材质。批准后，会列在“我的材质”中。", "可讓您的智慧體透過 MCP 產生新材質。核准後，會列在「我的材質」中。"))
        hint.setProperty("role", "sub")
        row.addWidget(hint, 1)
        if pictures:
            row.addWidget(self._button(tr("From a picture…", "使用图片…", "使用圖片…"), self._picture, "FMMaterialPicture"))
        row = Qt.QHBoxLayout()
        layout.addLayout(row)
        self.status = plain()
        self.status.setProperty("role", "sub")
        row.addWidget(self.status, 1)
        row.addWidget(self._button(tr("Cancel", "取消"), self.close))
        self.use = self._button(tr("Use this material", "使用此材质", "使用此材質"), self._use, "FMMaterialUse")
        self.use.setProperty("primary", True)
        row.addWidget(self.use)
        self.timer = QtCore.QTimer(self, singleShot=True, interval=120)
        self.timer.timeout.connect(self._draw_big)
        self.tabs.currentChanged.connect(lambda _: self._fill())
        known = self._materials()
        first = known[current]["group"] if current in known else group
        first = "own" if current in known and current not in BUILTIN else first
        self.tabs.setCurrentIndex(next(i for i in range(self.tabs.count()) if self.tabs.tabData(i) == first))
        self._fill(current)

    def _button(self, text, action, name=None):
        widget = Qt.QPushButton(text)
        if name:
            widget.setObjectName(name)
        widget.setAutoDefault(False)
        widget.clicked.connect(lambda: self.guard(action))
        return widget

    def guard(self, action, *args):
        try:
            action(*args)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def _materials(self):
        return {**{k: v for k, v in self.library.all().items() if self.pictures or "picture" not in v}, **self.fresh}

    # ------------------------------------------------------------------ the list
    def _fill(self, current=None):
        self._quiet()
        group = self.tabs.tabData(self.tabs.currentIndex())
        rows = {k: v for k, v in self._materials().items() if (k not in BUILTIN if group == "own" else v["group"] == group)}
        with QtCore.QSignalBlocker(self.grid):
            self.grid.clear()
            for key, material in rows.items():
                item = Qt.QListWidgetItem(icon(key, material), words(key, material, file_language()))
                item.setData(KEY, key)
                item.setToolTip(tr(*(ORDER if material["status"] == "order" else IDEA)))
                self.grid.addItem(item)
        at = next((i for i in range(self.grid.count()) if self.grid.item(i).data(KEY) == current), 0)
        self.grid.setCurrentRow(at)
        self._show(self.grid.currentItem())
        missing = [(k, v) for k, v in rows.items() if _stamp(k, v) not in _DRAWN]
        if missing:
            self.thread = Samples(self, missing)
            self.thread.drawn.connect(self._drawn)
            self.thread.start()

    def _drawn(self, key, image):
        for i in range(self.grid.count()):
            if self.grid.item(i).data(KEY) == key:
                self.grid.item(i).setIcon(_icon(QtGui.QPixmap.fromImage(image)))

    def _quiet(self):
        if self.thread is not None:
            self.thread.drawn.disconnect()
            self.thread.requestInterruption()
            self.thread.wait()
            self.thread = None

    def _show(self, item, _old=None):
        for widget in (self.adjust, self.use, self.name, self.product):
            widget.setEnabled(item is not None)
        self.remove.setVisible(item is not None and item.data(KEY) not in BUILTIN and item.data(KEY) not in self.fresh)
        if item is None:
            self.key = self.recipe = None
            self.big.clear()
            self.name.clear()
            self.product.clear()
            self.state.setText(tr("Nothing here yet. Change a material, describe one or add a picture.", "这里还没有材质。可调整现有材质、用文字描述或添加图片。",
                                  "這裡還沒有材質。可調整現有材質、用文字描述或加入圖片。"))
            return
        self.key = item.data(KEY)
        material = self._materials()[self.key]
        self.recipe = recipes.check(material["recipe"]) if "recipe" in material else None
        self.name.setText(words(self.key, material, file_language()))
        self.product.setText(material.get("product", ""))
        self.adjust.setVisible(self.recipe is not None)
        self.name.setReadOnly(self.recipe is None)
        self.product.setReadOnly(self.recipe is None)
        if self.recipe:
            usual = recipes.KIND[self.recipe["base"]][0]
            for field, value in (("size_mm", 100 * self.recipe["size_mm"] / usual), ("angle", self.recipe["angle"]), ("gloss", 100 * self.recipe["gloss"])):
                with QtCore.QSignalBlocker(self.bars[field]):
                    self.bars[field].setValue(round(value))
            self.bars["angle"].setEnabled(self.recipe["base"] in ("marble", "stone", "brushed"))
            self._colour_chip()
        self._status_text()
        self._draw_big()

    # ------------------------------------------------------------------ changes
    def _colour_chip(self):
        chip = QtGui.QPixmap(40, 16)
        chip.fill(QtGui.QColor(recipes.face(self.recipe)))
        self.colour.setIcon(QtGui.QIcon(chip))
        self.colour.setIconSize(chip.size())
        self.colour.setText(self.recipe.get("color", tr("Natural", "原色", "原色")))

    def _pick_colour(self):
        found = Qt.QColorDialog.getColor(QtGui.QColor(recipes.face(self.recipe)), self)
        if found.isValid():
            self.recipe["color"] = found.name()
            self._colour_chip()
            self.timer.start()

    def _moved(self, field, value):
        if self.recipe:
            usual = recipes.KIND[self.recipe["base"]][0]
            self.recipe[field] = {"size_mm": min(6000., max(20., usual * value / 100)), "angle": float(value), "gloss": value / 100}[field]
            self.timer.start()

    def _draw_big(self):
        if self.key:
            material = {"recipe": self.recipe} if self.recipe else self._materials()[self.key]
            self.big.setPixmap(QtGui.QPixmap.fromImage(sample_image(material, 280, 187)))

    def _status_text(self, *_):
        ready = bool(self.product.text().strip())
        self.state.setText(tr(*(ORDER if ready else IDEA)) + ("" if ready else "  ·  " + tr(
            "Enter a product when it can be ordered.", "可订购时请填写产品。", "可訂購時請填寫產品。")))

    def _use(self):
        """A changed or new material is saved first, so the photo and the next file can use it."""
        if self.key is None:
            return
        material, product = self._materials()[self.key], self.product.text().strip()
        if self.recipe:
            label = self.name.text().strip()
            same = recipes.check(material["recipe"]) == self.recipe and product == material.get("product", "") and \
                label == words(self.key, material, file_language())
            if self.key in self.fresh or not same:
                own = self.key in self.library.own or self.key in self.fresh and same
                key = self.key if own else self.library.free(label)
                self.library.add(key, {"label": label, "recipe": self.recipe, **({"status": "order", "product": product} if product else {})})
                self.key = key
        self.chosen.emit(self.key)
        self.close()

    def _remove(self):
        self.library.remove(self.key)
        self._fill()

    def _picture(self):
        path, _ = Qt.QFileDialog.getOpenFileName(self, tr("Picture of the material", "材质图片", "材質圖片"), "", "JPEG, PNG, WebP (*.jpg *.jpeg *.png *.webp)")
        if not path:
            return
        form = PictureForm(self, QtCore.QFileInfo(path).completeBaseName())
        if form.exec() == Qt.QDialog.Accepted:
            key = self.library.add_picture(form.label.text(), path, form.size.value(), gloss=form.gloss.value() / 100, kind=form.kind.currentData(),
                                           product=form.product.text())
            self._own(key)

    def _own(self, key):
        with QtCore.QSignalBlocker(self.tabs):
            self.tabs.setCurrentIndex(self.tabs.count() - 1)
        self._fill(key)

    def closeEvent(self, event):
        self._quiet()
        super().closeEvent(event)
