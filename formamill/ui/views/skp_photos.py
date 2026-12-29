"""Photograph a SketchUp file: tick saved scenes, correct what was guessed, save photos, a tour to walk through or one interactive file.

Pictures only. Nothing read here becomes a cabinet, a cut list or a price."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render.guess import KINDS
from ...render import offer, recipes
from ...render.library import Library, words as material_name
from ...render.offer import PICTURED
from .material_picker import MaterialPicker, group_of, icon
from .render_jobs import JobWindow, copy_folder, open_path, save_folder, section, slider
from .render_session import copy_output
from .render_share import LIGHT, describe_contents, file_language
from .render_widgets import combo, plain, title, tr
from .tour_view import FILTER, PhoneWindow, describe_tour, show_reply

KIND = {None: ("Not sure", "未识别", "未辨識"), "mirror": ("Mirror", "镜子", "鏡子"), "chrome": ("Chrome", "镀铬", "鍍鉻"),
        "brass": ("Brass", "黄铜", "黃銅"), "steel": ("Metal", "金属", "金屬"), "marble": ("Stone", "石材", "石材"),
        "tile": ("Tile", "瓷砖", "瓷磚"), "gloss": ("Gloss paint", "亮面漆", "亮面漆"), "leather": ("Leather", "皮革", "皮革"),
        "fabric": ("Fabric", "布料", "布料"), "concrete": ("Concrete or plaster", "水泥或石膏", "水泥或石膏"),
        "wood": ("Wood", "木材", "木材"), "paint": ("Matt paint", "哑光漆", "霧面漆"), "paper": ("Paper", "纸", "紙"), "foliage": ("Plants", "植物", "植物")}
FLOORS = {"planks": ("Oak boards", "木地板", "木地板"), "parquet": ("Herringbone", "人字拼", "人字拼"), "plain": ("Plain", "素色", "素色"),
          "marble": ("Marble", "大理石", "大理石"), "concrete": ("Concrete", "混凝土", "混凝土"), "keep": ("Add none", "不添加", "不加入")}
QUALITY = {"standard": "1920 px", "fine": "3840 px", "draft": "960 px"}
SUN = {"auto": ("Automatic", "自动", "自動"), "morning": ("Morning", "早晨", "早晨"), "midday": ("Midday", "正午", "正午"), "low": ("Late afternoon", "傍晚", "傍晚"),
       "none": ("Cloudy, no sun", "阴天，无直射阳光", "陰天，無直射陽光")}
LAMP = {"file": ("As in the file", "按文件设置", "依檔案設定"), "warm": ("Warm", "暖色", "暖色"), "neutral": ("Neutral", "中性", "中性"), "cool": ("Cool", "冷色", "冷色")}
FRAMING = {"saved": ("As saved in the file", "按文件中的场景", "依檔案中的場景"), "straight": ("Straight verticals", "垂直线校正", "垂直線校正"),
           "eye": ("Eye level", "人眼高度", "人眼高度"), "detail": ("Close-up", "近景特写", "近景特寫")}
SHAPES = ("16:9", "3:2", "4:3", "1:1", "4:5", "9:16")
SCENE = QtCore.Qt.UserRole
MORE, NONE = ":more", ":none"                           # entries of the material list that are not materials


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
    def __init__(self, parent, executable, source, cache, library=None, project=None):
        super().__init__(parent, executable, tr("Photograph SketchUp file", "拍摄 SketchUp 文件", "拍攝 SketchUp 檔案"), "FMSkpPhotos")
        self.source, self.cache, self.manifest = Path(source), Path(cache), None
        self.kinds, self.drawn = {}, None                # material name in the file: a kind or a library material
        self.library, self.project = library or Library(), project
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
        self.camera = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.camera)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.camera)
        rows.addWidget(plain(tr("Framing", "构图", "構圖")))
        self.compose = self._listed(FRAMING, "FMSkpFraming")
        rows.addWidget(self.compose)
        rows.addWidget(plain(tr("Background blur", "背景虚化", "背景模糊")))
        self.blur = slider(0, 100, 0, lambda *_: None)
        rows.addWidget(self.blur)
        rows.addWidget(plain(tr("Glow around lamps", "灯具光晕", "燈具光暈")))
        self.glow = slider(0, 300, 100, lambda *_: None)
        rows.addWidget(self.glow)
        self.window_view = Qt.QCheckBox(tr("Keep the view through windows visible", "保留窗外景色", "保留窗外景色"))
        self.window_view.setChecked(True)
        form.addWidget(self.window_view)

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
        self.measure = Qt.QCheckBox(tr("Visitors can measure sizes", "访客可测量尺寸", "訪客可測量尺寸"))
        rows.addWidget(self.measure)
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
        self.offer_own = Qt.QCheckBox(tr("Also offer my own materials", "同时提供我的材质", "同時提供我的材質"))
        self.offer_own.setToolTip(tr("Their names are shown to the customer.", "客户会看到材质名称。", "客戶會看到材質名稱。"))
        rows.addWidget(self.offer_own)

        form.addWidget(section(tr("Light, guessed where the file has none", "灯光，缺少时自动补充", "燈光，缺少時自動補充")))
        self.lamps = Qt.QVBoxLayout()
        form.addLayout(self.lamps)
        self.lights = {}
        grid = Qt.QGridLayout()
        self.sun, self.lamp_colour = self._listed(SUN, "FMSkpSun"), self._listed(LAMP, "FMSkpLamps")
        for i, (label, widget) in enumerate(((tr("Sun", "阳光", "陽光"), self.sun), (tr("Lamp colour", "灯光色温", "燈光色溫"), self.lamp_colour))):
            grid.addWidget(plain(label), 0, i)
            grid.addWidget(widget, 1, i)
        form.addLayout(grid)
        form.addWidget(section(tr("Floor and ceiling, if missing", "缺少时添加地面和天花", "缺少時加入地面和天花")))
        self.floor = Qt.QComboBox()
        for key, words in FLOORS.items():
            self.floor.addItem(tr(*words), key)
        for key in ("boards-grey", "tile-stone", "terrazzo"):
            self.floor.addItem(material_name(key, self.library.all()[key], file_language()), key)
        form.addWidget(self.floor)
        self.ceiling = Qt.QCheckBox(tr("Ceiling", "天花", "天花"))
        self.ceiling.setChecked(True)
        form.addWidget(self.ceiling)
        self.edges = Qt.QCheckBox(tr("Soften sharp edges slightly", "轻微倒圆锐边", "輕微倒圓銳邊"))
        self.edges.setChecked(True)
        form.addWidget(self.edges)
        self.decor = Qt.QCheckBox(tr("Add a vase, books and a bowl as decoration", "添加花瓶、书和碗作为装饰", "加入花瓶、書和碗作為裝飾"))
        form.addWidget(self.decor)
        form.addWidget(section(tr("Materials", "材质", "材質")))
        self.materials = Qt.QTableWidget(0, 2)
        self.materials.setHorizontalHeaderLabels([tr("In the file", "文件中", "檔案中"), tr("Treat as", "按此处理", "依此處理")])
        self.materials.horizontalHeader().setSectionResizeMode(0, Qt.QHeaderView.Stretch)
        self.materials.verticalHeader().hide()
        self.materials.setMinimumHeight(190)
        form.addWidget(self.materials)
        self.confirm = plain(tr("A question mark is a guess. Choosing a material confirms it, also for later files with the same name.",
                                "问号表示推测。选择后即确认，以后同名材质也会沿用。", "問號表示推測。選擇後即確認，之後同名材質也會沿用。"))
        self.confirm.setProperty("role", "hint")
        form.addWidget(self.confirm)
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

    @staticmethod
    def _listed(rows, name):
        box = Qt.QComboBox(objectName=name)
        for key, text in rows.items():
            box.addItem(tr(*text), key)
        return box

    # ------------------------------------------------------------------ settings
    def look(self):
        """The part of a job that changes the scene itself."""
        job = {"floor": self.floor.currentData(), "ceiling": self.ceiling.isChecked(), "materials": dict(self.kinds),
               "sun": self.sun.currentData(), "lamps": self.lamp_colour.currentData(), "edges": self.edges.isChecked(), "decor": self.decor.isChecked()}
        job.update(self.library.job({*self.kinds.values(), job["floor"]}))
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
               "exposure": self.exposure.value() / 10, "tone": "true" if self.true.isChecked() else "photo", "language": file_language(),
               "window": self.window_view.isChecked()}
        if mode == "photos":
            job.update(compose=self.compose.currentData(), blur=self.blur.value() / 100, glow=self.glow.value() / 100)
        else:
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
        job["measure"] = self.measure.isChecked()
        if self.offer_own.isChecked():
            mine = {k: v for k, v in self.library.all().items() if k in self.library.own or k in self.library.pictures}
            job["mine"] = [{"key": k, "name": material_name(k, v), "group": v["group"], "order": v.get("product", ""), "swatch": self._mean(v)} for k, v in mine.items()]
            more = self.library.job(mine)
            job["own"], job["pictures"] = {**job["own"], **more["own"]}, {**job["pictures"], **more["pictures"]}
        rows = targets(self.manifest["materials"], job["repaint"], file_language(), library=True, mine=job.get("mine", ()))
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
        self.camera.setVisible(kind == "photos")
        self.window_view.setVisible(kind != "living")
        self.offer_own.setVisible(kind == "tour" and bool(self.library.own or self.library.pictures))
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
        rows, recalled = [m for m in self.manifest["materials"] if not m["glass"]], 0
        self.materials.setRowCount(len(rows))
        if any(r["id"] == "added_floor" for r in self.manifest["guesses"]):
            self._offer("floor", tr("Added floor", "添加的地面", "加入的地面"), PICTURED["planks"])
        for i, row in enumerate(rows):
            item = Qt.QTableWidgetItem(self._chip(row["color"]), row["name"])
            item.setFlags(item.flags() & ~QtCore.Qt.ItemIsEditable)
            item.setToolTip(f"{row['name']}  ·  {row['area_m2']} m²")
            self.materials.setItem(i, 0, item)
            box = Qt.QComboBox(objectName=f"FMSkpMaterial_{i}")
            box.setIconSize(QtCore.QSize(30, 20))
            box.setSizeAdjustPolicy(Qt.QComboBox.AdjustToMinimumContentsLengthWithIcon)
            box.setMinimumContentsLength(11)
            box.view().setMinimumWidth(240)
            known = self.library.known.get(row["name"])
            if known in KINDS or known in self.library.all():
                self.kinds[row["name"]], recalled = known, recalled + (known != row["kind"])
            self._list_materials(box, row)
            box.activated.connect(lambda _, b=box, r=row: self.guard(self._treat, r, b))
            self.materials.setCellWidget(i, 1, box)
            if i < 16:
                self._offer(row["name"], row["name"], row["color"])
        if recalled:
            self.confirm.setText(self.confirm.text() + "\n" + tr(
                f"{recalled} remembered from earlier files. Update the small pictures to see them.", f"已沿用以前确认的 {recalled} 项，更新小图即可查看。",
                f"已沿用以前確認的 {recalled} 項，更新小圖即可查看。"))

    def _list_materials(self, box, row):
        """The best guess first, then materials of that type, then the other types of surface."""
        box.clear()
        chosen, guess = self.kinds.get(row["name"]), row["kind"]
        sure = guess is None or row.get("why") == "name" or chosen == guess
        box.addItem(tr(*KIND[guess]) + ("" if sure else tr("?", "？", "？")), guess)
        materials = self.library.all()
        group = materials[chosen]["group"] if chosen in materials else group_of(chosen or guess)
        fitting = [k for k, v in materials.items() if v["group"] == group][:8]
        for key in dict.fromkeys([*([chosen] if chosen in materials else []), *fitting]):
            box.addItem(icon(key, materials[key]), material_name(key, materials[key], file_language()), key)
        box.addItem(tr("More materials…", "更多材质…", "更多材質…"), MORE)
        box.insertSeparator(box.count())
        for key in (None, *KINDS):
            if key != guess:
                box.addItem(tr(*KIND[key]), key or NONE)
        box.setCurrentIndex(max(0, box.findData(chosen)) if chosen else 0)
        box.setToolTip(box.currentText())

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

    def _treat(self, row, box):
        choice = box.currentData()
        if choice == MORE:
            self._list_materials(box, row)               # closing the window without a choice changes nothing
            picker = MaterialPicker(self, self.library, row["name"], group=group_of(self.kinds.get(row["name"]) or row["kind"]),
                                    current=self.kinds.get(row["name"]), project=self.project() if self.project else None)
            picker.chosen.connect(lambda key: self._settle(row, box, key))
            picker.show()
            self.child = picker
            return
        self._settle(row, box, choice)

    def _settle(self, row, box, choice):
        """A choice is a confirmation, so it also holds for the next file that uses this name."""
        if choice in (None, NONE):
            self.kinds.pop(row["name"], None)
            self.library.remember(row["name"], None)
        else:
            self.kinds[row["name"]] = choice
            self.library.remember(row["name"], choice)
        self._list_materials(box, row)
        self.offer_own.setVisible(self.kind.currentData() == "tour" and bool(self.library.own or self.library.pictures))

    def _mean(self, material):
        """One colour that stands for a material in the tour's list."""
        if "recipe" in material:
            return recipes.face(material["recipe"])
        image = QtGui.QImage(str(material["picture"])).scaled(
            1, 1, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
        return image.pixelColor(0, 0).name()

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


def show_skp_photos(parent, executable, source, cache, project=None):
    window = SkpPhotos(parent, executable, source, cache, project=project)
    window.show()
    return window
