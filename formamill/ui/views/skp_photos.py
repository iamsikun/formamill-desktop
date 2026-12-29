"""Photograph a SketchUp file: tick saved scenes, correct what was guessed, save photos, a tour to walk through or one interactive file.

Pictures only. Nothing read here becomes a cabinet, a cut list or a price."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render.guess import KINDS
from ...render import offer
from ...render.offer import PICTURED
from .render_jobs import JobWindow, copy_folder, open_path, save_folder, section, slider
from .render_session import copy_output
from .render_share import LIGHT, describe_contents, file_language
from .render_widgets import combo, plain, title, tr
from .tour_view import FILTER, PhoneWindow, describe_tour, show_reply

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
        self.kind.addItem(tr("Tour to walk through", "可走动的漫游", "可走動的漫遊"), "tour")
        self.kind.addItem(tr("Photos to relight and repaint", "可调灯光、换饰面的照片", "可調燈光、換飾面的照片"), "living")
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

        self.story = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.story)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.story)
        rows.addWidget(section(tr("Title in the file", "文件标题", "檔案標題")))
        self.heading = Qt.QLineEdit(tr("Design tour", "设计漫游", "設計漫遊"))
        self.heading.setMaxLength(80)
        rows.addWidget(self.heading)
        self.auto = Qt.QCheckBox(tr("Find good places automatically", "自动选取合适的位置", "自動選取合適的位置"))
        self.auto.setChecked(True)
        self.auto.toggled.connect(lambda _: self._count_changed())
        rows.addWidget(self.auto)
        self.places = Qt.QTableWidget(0, 2)
        self.places.setHorizontalHeaderLabels([tr("Place", "位置", "位置"), tr("One sentence", "一句说明", "一句說明")])
        self.places.horizontalHeader().setSectionResizeMode(Qt.QHeaderView.Stretch)
        self.places.verticalHeader().hide()
        self.places.setMinimumHeight(170)
        self.places.itemChanged.connect(self._worded)
        self.worded = {}
        rows.addWidget(self.places)
        self.living = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.living)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.living)
        self.around = Qt.QCheckBox(tr("360° view from the selected scene", "所选场景加入 360° 环视", "所選場景加入 360° 環視"))
        self.around.clicked.connect(self._around)
        self.rooms = set()
        rows.addWidget(self.around)
        self.names = Qt.QCheckBox(tr("Include component and material names", "包含组件与材质名称", "包含組件與材質名稱"))
        rows.addWidget(self.names)
        self.repainting = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.repainting)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.repainting)
        rows.addWidget(plain(tr("The customer can repaint (up to 3):", "客户可换饰面（最多 3 种）：", "客戶可換飾面（最多 3 種）：")))
        self.repaint = Qt.QListWidget()
        self.repaint.setMaximumHeight(150)
        self.repaint.itemChanged.connect(self._limit)
        rows.addWidget(self.repaint)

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
        self.reply = self.button(tr("Open a customer's reply…", "打开客户的回复…", "開啟客戶的回覆…"), self._reply)
        self.actions.addWidget(self.reply)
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
        if mode != "photos":
            rows = (self.repaint.item(i) for i in range(self.repaint.count()))
            job["repaint"] = [r.data(SCENE) for r in rows if r.checkState() == QtCore.Qt.Checked]
        if mode == "living":
            job.update(names=self.names.isChecked(), rooms=sorted(self.rooms), title=tr("Interactive photos", "互动照片", "互動照片"))
        if mode == "tour":
            return self._tour(job)
        if not job["scenes"]:
            if not job.get("rooms"):
                raise ValueError(tr("Tick at least one scene.", "请至少勾选一个场景。", "請至少勾選一個場景。"))
            del job["scenes"]
        return job

    def _tour(self, job):
        from ...render.photograph import targets
        scenes = job.pop("scenes")
        if self.auto.isChecked():
            job["auto"] = True
        elif not 1 <= len(scenes) <= 12:
            raise ValueError(tr("Tick 1 to 12 scenes for a tour.", "漫游请勾选 1 到 12 个场景。", "漫遊請勾選 1 到 12 個場景。"))
        else:
            job["places"] = [{"scene": n, **{k: v for k, v in self.worded.get(n, {}).items() if v}} for n in scenes]
        rows = targets(self.manifest["materials"], job["repaint"], file_language())
        job.update(title=self.heading.text().strip(), folder=True, offer=offer.make_file(self._digest(), rows, self._key()))
        return job

    def _digest(self):
        with self.source.open("rb") as stream:
            digest = sha256()
            while data := stream.read(1 << 20):
                digest.update(data)
        return digest.hexdigest()

    def _key(self):
        return offer.key(self.cache.parent / "photos")

    def _read_reply(self, data):
        return offer.read(data, "skp:" + self._digest(), self._key()), False

    def _reply(self):
        path, _ = Qt.QFileDialog.getOpenFileName(self, self.reply.text(), "", FILTER)
        if path:
            with Path(path).open("rb") as stream:
                self.child = show_reply(self, self._read_reply(stream.read(offer.LIMIT + 1))[0])

    def _worded(self, item):
        row = self.places.item(item.row(), 0)
        if row is not None and row.data(SCENE) is not None:
            text = item.text().strip()[:60 if item.column() == 0 else 240]
            self.worded.setdefault(row.data(SCENE), {})["caption" if item.column() else "name"] = text

    def _list_places(self):
        """The ticked scenes in their order, with words the user can change."""
        self.places.setVisible(not self.auto.isChecked())
        names = {self.scenes.item(i).data(SCENE): self.scenes.item(i).text() for i in range(self.scenes.count())}
        with QtCore.QSignalBlocker(self.places):
            ticked = self.ticked()
            self.places.setRowCount(len(ticked))
            for i, n in enumerate(ticked):
                own = self.worded.get(n, {})
                for k, text in enumerate((own.get("name") or names[n], own.get("caption", ""))):
                    item = Qt.QTableWidgetItem(text)
                    item.setData(SCENE, n)
                    self.places.setItem(i, k, item)

    def working(self, busy):
        self.options.setDisabled(busy)
        self.update_button.setDisabled(busy)
        self.make.setDisabled(busy or not self.manifest)

    def _kind(self):
        kind = self.kind.currentData()
        self.living.setVisible(kind == "living")
        self.story.setVisible(kind == "tour")
        self.repainting.setVisible(kind != "photos")
        self.shape.setEnabled(kind != "tour")            # a tour has one wide shape that fits every screen
        self.true.setEnabled(kind != "tour")
        self._count_changed()

    def _count_changed(self, *_):
        n = len(self.ticked())
        if self.kind.currentData() == "tour":
            self._list_places()
            self.make.setText(tr("Make the tour…", "生成漫游…", "產生漫遊…"))
        elif self.kind.currentData() == "living":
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
        if job["mode"] == "photos":                                   # choose the place first, then leave the computer to it
            self.target = save_folder(self, self.make.text())
            if self.target is None:
                return
        self.run("formamill.render.photograph", self.source, job, self._made,
                 tr("Taking the photos…", "正在出图…", "正在算圖…"), extra=["--cache", self.cache])

    def _made(self, folder):
        manifest = json.loads((folder / "photo-manifest.json").read_text(encoding="utf-8"))
        if manifest["settings"]["mode"] == "tour":
            self.child = TourReady(self, folder, manifest)
            self.child.show()
            return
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


class TourReady(Qt.QDialog):
    """A finished tour of a SketchUp file: look at it, show it on a phone, save it."""

    def __init__(self, parent, folder, manifest):
        super().__init__(parent, objectName="FMTourReady")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setFont(parent.font())
        self.setWindowTitle(tr("Tour is ready", "漫游已生成", "漫遊已產生") + "  ·  Forma Mill")
        self.folder, self.files, self.source = folder, manifest["files"], parent.source
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        picture = Qt.QLabel(alignment=QtCore.Qt.AlignCenter)
        picture.setPixmap(QtGui.QPixmap(str(folder / "cover.jpg")).scaledToWidth(560, QtCore.Qt.SmoothTransformation))
        layout.addWidget(picture)
        layout.addWidget(plain(describe_tour(manifest["contents"]) + f"\n{manifest['contents']['bytes'] / 1e6:.1f} MB"))
        self.status = plain()
        layout.addWidget(self.status)
        row = Qt.QHBoxLayout()
        layout.addLayout(row)
        for text, action, primary in ((tr("Open in the browser", "在浏览器中打开", "在瀏覽器中開啟"), lambda: open_path(folder / "tour.html"), False),
                                      (tr("Show on a phone…", "在手机上查看…", "在手機上查看…"), self._phone, False),
                                      (tr("Save as a website folder…", "保存为网站文件夹…", "儲存為網站資料夾…"), self._save_folder, False),
                                      (tr("Save HTML file…", "保存 HTML 文件…", "儲存 HTML 檔案…"), self._save, True)):
            row.addWidget(parent.button(text, action, primary=primary))

    def _phone(self):
        self.child = PhoneWindow(self, self.folder / "tour", self.parent()._read_reply)
        self.child.show()

    def _save(self):
        path, _ = Qt.QFileDialog.getSaveFileName(self, self.windowTitle(), self.source.stem + ".html", "HTML (*.html)")
        if path:
            row = next(r for r in self.files if r["name"] == "tour.html")
            copy_output(self.folder / "tour.html", Path(path), row["sha256"])
            self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + Path(path).name)

    def _save_folder(self):
        if target := save_folder(self, self.windowTitle()):
            saved = copy_folder(self.files, self.folder, target / f"{self.source.stem} tour")
            self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + saved.name)


def show_skp_photos(parent, executable, source, cache):
    window = SkpPhotos(parent, executable, source, cache)
    window.show()
    return window
