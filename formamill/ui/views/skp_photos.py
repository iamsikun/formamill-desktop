"""Photograph a SketchUp file: tick saved scenes, correct what was guessed, save photos or one interactive file.

Pictures only. Nothing read here becomes a cabinet, a cut list or a price."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render.guess import KINDS
from ...render.offer import PICTURED
from .render_jobs import JobWindow, open_path, save_folder, section, slider
from .render_session import copy_output
from .render_share import LIGHT, describe_contents, file_language
from .render_widgets import combo, plain, title, tr

KIND = {None: ("Not sure", "未识别", "未辨識"), "mirror": ("Mirror", "镜子", "鏡子"), "chrome": ("Chrome", "镀铬", "鍍鉻"),
        "brass": ("Brass", "黄铜", "黃銅"), "steel": ("Metal", "金属", "金屬"), "marble": ("Stone", "石材", "石材"),
        "tile": ("Tile", "瓷砖", "瓷磚"), "gloss": ("Gloss paint", "亮面漆", "亮面漆"), "leather": ("Leather", "皮革", "皮革"),
        "fabric": ("Fabric", "布料", "布料"), "concrete": ("Concrete or plaster", "水泥或石膏", "水泥或石膏"),
        "wood": ("Wood", "木材", "木材"), "paper": ("Paper", "纸", "紙"), "foliage": ("Plants", "植物", "植物")}
FLOORS = {"planks": ("Oak boards", "木地板", "木地板"), "parquet": ("Herringbone", "人字拼", "人字拼"), "plain": ("Plain", "素色", "素色"),
          "marble": ("Marble", "大理石", "大理石"), "concrete": ("Concrete", "混凝土", "混凝土"), "keep": ("Add none", "不添加", "不加入")}
QUALITY = {"standard": "1920 px", "fine": "3840 px", "draft": "960 px"}
SHAPES = ("16:9", "3:2", "4:3", "1:1", "4:5", "9:16")
SCENE = QtCore.Qt.UserRole


def report_text(manifest):
    """What was added or skipped. Never fail silently."""
    rows, skipped = [], {k: v for k, v in manifest["report"].items() if v}
    found = {r["id"]: r for r in manifest["guesses"]}
    if "added_floor" in found:
        rows.append(tr("Added a floor, because the file has none.", "文件没有地面，已添加。", "檔案沒有地面，已加入。"))
    if "added_ceiling" in found:
        rows.append(tr("Added a ceiling, because the file has none.", "文件没有天花，已添加。", "檔案沒有天花，已加入。"))
    names = {"unreadable faces": ("个面无法读取", "個面無法讀取"), "hidden parts left out": ("个隐藏部件未显示", "個隱藏部件未顯示"),
             "missing components": ("个组件在文件中缺失", "個組件在檔案中缺失"),
             "flat figures that face the camera": ("个始终朝向镜头的平面人物或植物", "個始終朝向鏡頭的平面人物或植物")}
    for key, value in skipped.items():
        rows.append(f"{value} {tr(key, *names.get(key, (key, key)))}")
    return "\n".join(rows)


class SkpPhotos(JobWindow):
    def __init__(self, parent, executable, source, cache):
        super().__init__(parent, executable, tr("Photograph SketchUp file", "拍摄 SketchUp 文件", "拍攝 SketchUp 檔案"), "FMSkpPhotos")
        self.source, self.cache, self.manifest = Path(source), Path(cache), None
        self.kinds, self.drawn = {}, None
        self.caption = plain(self.source.name)
        self.caption.setProperty("role", "title")
        self.left.addWidget(self.caption)
        self.scenes = Qt.QListWidget(objectName="FMSkpScenes")
        self.scenes.setViewMode(Qt.QListView.IconMode)
        self.scenes.setIconSize(QtCore.QSize(224, 126))
        self.scenes.setGridSize(QtCore.QSize(240, 162))
        self.scenes.setResizeMode(Qt.QListView.Adjust)
        self.scenes.setMovement(Qt.QListView.Static)
        self.scenes.setUniformItemSizes(True)
        self.scenes.setWordWrap(False)
        self.scenes.setTextElideMode(QtCore.Qt.ElideRight)
        self.scenes.itemChanged.connect(self._count_changed)
        self.scenes.currentItemChanged.connect(self._current)
        self.left.addWidget(self.scenes, 1)

        self.options = Qt.QWidget()
        form = Qt.QVBoxLayout(self.options)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        self.side.addWidget(self.options)
        pick = Qt.QHBoxLayout()
        for text, on in ((tr("Tick all", "全选", "全選"), True), (tr("Untick all", "全不选", "全不選"), False)):
            pick.addWidget(self.button(text, lambda on=on: self._tick(on)))
        form.addLayout(pick)
        form.addWidget(section(tr("Make", "生成", "產生")))
        self.kind = Qt.QComboBox(objectName="FMSkpKind")
        self.kind.addItem(tr("Photos", "照片", "照片"), "photos")
        self.kind.addItem(tr("Interactive HTML file", "互动 HTML 文件", "互動 HTML 檔案"), "living")
        self.kind.currentIndexChanged.connect(self._kind)
        form.addWidget(self.kind)
        grid = Qt.QGridLayout()
        self.quality = Qt.QComboBox()
        for key, edge in QUALITY.items():
            self.quality.addItem(f"{ {'standard': title('standard'), 'fine': '4K', 'draft': title('preview')}[key]}  ·  {edge}", key)
        self.shape = combo(SHAPES, "16:9", "skpShape")
        for i, (label, widget) in enumerate(((tr("Resolution", "清晰度", "清晰度"), self.quality), (tr("Format", "画幅", "畫幅"), self.shape))):
            grid.addWidget(plain(label), 0, i)
            grid.addWidget(widget, 1, i)
        form.addLayout(grid)
        form.addWidget(plain(tr("Brightness", "亮度", "亮度")))
        self.exposure = slider(-20, 20, 0, lambda *_: None)
        form.addWidget(self.exposure)
        self.true = Qt.QCheckBox(tr("True colours, for comparing finishes", "真实色彩，便于比对饰面", "真實色彩，便於比對飾面"))
        form.addWidget(self.true)

        self.living = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.living)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.living)
        self.around = Qt.QCheckBox(tr("360° view from the selected scene", "所选场景加入 360° 环视", "所選場景加入 360° 環視"))
        self.around.clicked.connect(self._around)
        self.rooms = set()
        rows.addWidget(self.around)
        rows.addWidget(plain(tr("The customer can repaint (up to 3):", "客户可换饰面（最多 3 种）：", "客戶可換飾面（最多 3 種）：")))
        self.repaint = Qt.QListWidget()
        self.repaint.setMaximumHeight(150)
        self.repaint.itemChanged.connect(self._limit)
        rows.addWidget(self.repaint)
        self.names = Qt.QCheckBox(tr("Include component and material names", "包含组件与材质名称", "包含組件與材質名稱"))
        rows.addWidget(self.names)

        form.addWidget(section(tr("Light, guessed where the file has none", "灯光，缺少时自动补充", "燈光，缺少時自動補充")))
        self.lamps = Qt.QVBoxLayout()
        form.addLayout(self.lamps)
        self.lights = {}
        form.addWidget(section(tr("Floor and ceiling, if missing", "缺少时添加地面和天花", "缺少時加入地面和天花")))
        self.floor = Qt.QComboBox()
        for key, words in FLOORS.items():
            self.floor.addItem(tr(*words), key)
        form.addWidget(self.floor)
        self.ceiling = Qt.QCheckBox(tr("Ceiling", "天花", "天花"))
        self.ceiling.setChecked(True)
        form.addWidget(self.ceiling)
        form.addWidget(section(tr("Materials", "材质", "材質")))
        self.materials = Qt.QTableWidget(0, 2)
        self.materials.setHorizontalHeaderLabels([tr("In the file", "文件中", "檔案中"), tr("Treat as", "按此处理", "依此處理")])
        self.materials.horizontalHeader().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        self.materials.verticalHeader().hide()
        self.materials.setMinimumHeight(190)
        form.addWidget(self.materials)
        self.report = plain()
        self.report.setProperty("role", "hint")
        form.addWidget(self.report)

        self.update_button = self.button(tr("Update small pictures", "更新小图", "更新小圖"), self.preview)
        self.make = self.button("", self._make, primary=True, name="FMSkpMake")
        self.actions.addWidget(self.update_button)
        self.actions.addWidget(self.make)
        self.finish_layout()
        self._kind()
        self.make.setEnabled(False)
        self.preview()

    # ------------------------------------------------------------------ settings
    def look(self):
        """The part of a job that changes the scene itself."""
        job = {"floor": self.floor.currentData(), "ceiling": self.ceiling.isChecked(), "materials": dict(self.kinds)}
        if self.lights:
            job["lights"] = {k: box.isChecked() for k, (box, _) in self.lights.items()}
            job["strength"] = {k: round((bar.value() / 100) ** 2, 3) for k, (_, bar) in self.lights.items()}
        return job

    def ticked(self):
        rows = (self.scenes.item(i) for i in range(self.scenes.count()))
        return [r.data(SCENE) for r in rows if r.checkState() == QtCore.Qt.Checked]

    def order(self):
        mode = self.kind.currentData()
        job = {"mode": mode, **self.look(), "scenes": self.ticked(), "quality": self.quality.currentData(), "aspect": self.shape.currentData(),
               "exposure": self.exposure.value() / 10, "tone": "true" if self.true.isChecked() else "photo", "language": file_language()}
        if mode == "living":
            rows = (self.repaint.item(i) for i in range(self.repaint.count()))
            job.update(names=self.names.isChecked(), rooms=sorted(self.rooms), title=tr("Interactive photos", "互动照片", "互動照片"),
                       repaint=[r.data(SCENE) for r in rows if r.checkState() == QtCore.Qt.Checked])
        if not job["scenes"]:
            if not job.get("rooms"):
                raise ValueError(tr("Tick at least one scene.", "请至少勾选一个场景。", "請至少勾選一個場景。"))
            del job["scenes"]
        return job

    def working(self, busy):
        self.options.setDisabled(busy)
        self.update_button.setDisabled(busy)
        self.make.setDisabled(busy or not self.manifest)

    def _kind(self):
        living = self.kind.currentData() == "living"
        self.living.setVisible(living)
        self._count_changed()

    def _count_changed(self, *_):
        n = len(self.ticked())
        if self.kind.currentData() == "living":
            self.make.setText(tr("Make the HTML file…", "生成 HTML 文件…", "產生 HTML 檔案…"))
        else:
            self.make.setText(tr(f"Save {n} photos…", f"保存 {n} 张照片…", f"儲存 {n} 張照片…"))

    def _tick(self, on):
        for i in range(self.scenes.count()):
            row = self.scenes.item(i)
            row.setCheckState(QtCore.Qt.Checked if on and not row.data(SCENE + 1) else QtCore.Qt.Unchecked)

    def _current(self, item, _old=None):
        self.around.setEnabled(item is not None)
        self.around.setChecked(item is not None and item.data(SCENE) in self.rooms)

    def _around(self, on):
        number = self.scenes.currentItem().data(SCENE)
        (self.rooms.add if on else self.rooms.discard)(number)

    def _limit(self, changed):
        rows = [self.repaint.item(i) for i in range(self.repaint.count())]
        if sum(r.checkState() == QtCore.Qt.Checked for r in rows) > 3:
            changed.setCheckState(QtCore.Qt.Unchecked)

    # ------------------------------------------------------------------ work
    def preview(self):
        self.run("formamill.render.photograph", self.source, {"mode": "thumbnails", **self.look()}, self._drawn,
                 tr("Reading the file and drawing every saved scene…", "正在读取文件并绘制各个场景…", "正在讀取檔案並繪製各個場景…"),
                 extra=["--cache", self.cache])

    def _drawn(self, folder):
        first = self.manifest is None
        self.manifest = json.loads((folder / "photo-manifest.json").read_text(encoding="utf-8"))
        chosen, current = set(self.ticked()), self.scenes.currentRow()
        with QtCore.QSignalBlocker(self.scenes):
            self.scenes.clear()
            for row in self.manifest["scenes"]:
                n, blocked = row["index"], bool(row.get("blocked"))
                item = Qt.QListWidgetItem(QtGui.QIcon(QtGui.QPixmap(str(folder / f"{n}.jpg"))), row["name"])
                item.setData(SCENE, n)
                item.setData(SCENE + 1, blocked)
                item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
                on = not blocked if first else n in chosen
                item.setCheckState(QtCore.Qt.Checked if on else QtCore.Qt.Unchecked)
                item.setToolTip(row["name"] + ("\n" + tr("Something stands right in front of this camera.",
                                                          "镜头前有物体遮挡。", "鏡頭前有物體遮擋。") if blocked else ""))
                self.scenes.addItem(item)
        self.scenes.setCurrentRow(max(0, current))
        if first:
            self._first()
        self.report.setText(report_text(self.manifest))
        self.working(False)
        self._count_changed()

    def _first(self):
        for row in self.manifest["guesses"]:
            if row["id"] not in LIGHT:
                continue
            count = f"  ×  {row['count']}" if row["id"] != "daylight" else ""
            box = Qt.QCheckBox(tr(*LIGHT[row["id"]]) + count)
            box.setChecked(True)
            bar = slider(0, 160, 100, lambda *_: None)
            bar.setAccessibleName(box.text())
            box.toggled.connect(bar.setEnabled)
            self.lamps.addWidget(box)
            self.lamps.addWidget(bar)
            self.lights[row["id"]] = box, bar
        rows = [m for m in self.manifest["materials"] if not m["glass"]]
        self.materials.setRowCount(len(rows))
        if any(r["id"] == "added_floor" for r in self.manifest["guesses"]):
            self._offer("floor", tr("Added floor", "添加的地面", "加入的地面"), PICTURED["planks"])
        for i, row in enumerate(rows):
            item = Qt.QTableWidgetItem(self._chip(row["color"]), row["name"])
            item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
            item.setToolTip(f"{row['name']}  ·  {row['area_m2']} m²")
            self.materials.setItem(i, 0, item)
            box = Qt.QComboBox()
            for key in (None, *KINDS):
                box.addItem(tr(*KIND[key]), key)
            box.setCurrentIndex(box.findData(row["kind"]) if row["kind"] else 0)
            box.currentIndexChanged.connect(lambda _, b=box, r=row: self._treat(r, b.currentData()))
            self.materials.setCellWidget(i, 1, box)
            if i < 16:
                self._offer(row["name"], row["name"], row["color"])

    @staticmethod
    def _chip(colour):
        chip = QtGui.QPixmap(24, 14)
        chip.fill(QtGui.QColor(colour))
        return QtGui.QIcon(chip)

    def _offer(self, key, text, colour):
        item = Qt.QListWidgetItem(self._chip(colour), text)
        item.setData(SCENE, key)
        item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
        item.setCheckState(QtCore.Qt.Unchecked)
        self.repaint.addItem(item)

    def _treat(self, row, kind):
        if kind is None or kind == row["kind"]:
            self.kinds.pop(row["name"], None)
        else:
            self.kinds[row["name"]] = kind

    def _make(self):
        job = self.order()
        living = job["mode"] == "living"
        if not living:                                   # choose the place first, then leave the computer to it
            self.target = save_folder(self, self.make.text())
            if self.target is None:
                return
        self.run("formamill.render.photograph", self.source, job, self._made,
                 tr("Taking the photos…", "正在出图…", "正在算圖…"), extra=["--cache", self.cache])

    def _made(self, folder):
        manifest = json.loads((folder / "photo-manifest.json").read_text(encoding="utf-8"))
        if manifest["settings"]["mode"] == "living":
            row = manifest["files"][0]
            text = describe_contents(manifest["contents"]) + "\n\n" + tr("Save this file?", "保存此文件？", "儲存此檔案？")
            scenes = tr("The names of the scenes are shown in the file.", "文件中会显示场景名称。", "檔案中會顯示場景名稱。")
            if Qt.QMessageBox.question(self, self.windowTitle(), scenes + "\n" + text) != Qt.QMessageBox.Yes:
                return
            path, _ = Qt.QFileDialog.getSaveFileName(self, self.make.text(), self.source.stem + ".html", "HTML (*.html)")
            if path:
                copy_output(folder / row["name"], Path(path), row["sha256"])
                self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + Path(path).name)
                open_path(path)
            return
        output = self.target / f"{self.source.stem} photos"
        n = 2
        while output.exists():
            output, n = self.target / f"{self.source.stem} photos {n}", n + 1
        output.mkdir()
        for row in manifest["files"]:
            copy_output(folder / row["name"], output / row["name"], row["sha256"])
        self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + output.name)
        open_path(output)


def show_skp_photos(parent, executable, source, cache):
    window = SkpPhotos(parent, executable, source, cache)
    window.show()
    return window
