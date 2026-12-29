"""Nine looks of one design side by side. Take the room from one, the light from another and the wood from a third."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...domain import encode
from ...render import ideas as looks
from ...render import SLOTS, match, slot
from . import theme
from .living_view import pixels, to_image
from .render_background import read_image
from .render_jobs import JobWindow, section
from .render_widgets import inspect_photo, plain, title, tr

PARTS = (("room", ("Room", "房间", "房間")), ("light", ("Light", "光线", "光線")), ("finishes", ("Finishes", "饰面", "飾面")))


class Photo(Qt.QToolButton):
    """A button filled by its picture at every size."""
    def __init__(self, image):
        super().__init__()
        self.image = image
        self.setProperty("scene", True)
        self.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Ignored)
        self.setMinimumSize(130, 74)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        size, scale = self.size() - QtCore.QSize(10, 10), self.devicePixelRatioF()
        self.setIconSize(size)
        self.setIcon(QtGui.QIcon(QtGui.QPixmap.fromImage(self.image).scaled(
            size * scale, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)))


class Tile(Qt.QWidget):
    """A picture and three small switches."""
    opened = QtCore.Signal(int)

    def __init__(self, number, row, image, groups):
        super().__init__()
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.photo = Photo(image)
        self.photo.setToolTip(tr("Click to zoom", "点击放大查看", "點擊放大檢視"))
        self.photo.clicked.connect(lambda: self.opened.emit(number))
        layout.addWidget(self.photo, 1)
        idea = row["idea"]
        text = " · ".join([title(idea["room"]), title(idea["light"]), *(title(v) for v in idea["finishes"].values())])
        label = plain(text)
        label.setWordWrap(False)
        label.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Fixed)
        label.setToolTip(text)
        label.setProperty("role", "sub")
        layout.addWidget(label)
        line = Qt.QHBoxLayout()
        line.setSpacing(4)
        for (key, words), group in zip(PARTS, groups):
            button = Qt.QRadioButton(tr(*words))
            group.addButton(button, number)
            line.addWidget(button)
        layout.addLayout(line)


class LooksWindow(JobWindow):
    def __init__(self, studio, ideas=None):
        self.studio = studio
        super().__init__(studio, studio.service.outputs.worker(), tr("Nine looks", "九种风格", "九種風格"), "FMLooks", (1240, 760))
        self.setWindowModality(QtCore.Qt.WindowModal)
        self.base, self.rows, self.seed, self.folder = studio.recipe(), [], 0, None
        self.slots = [s for s in SLOTS if any(slot(r) == s for r in studio.rows if r["material"] != "REF_GLASS_6")]
        self.area = Qt.QWidget()
        self.grid = Qt.QGridLayout(self.area)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(10)
        self.left.addWidget(self.area, 1)
        self.groups = []
        self.side.addWidget(section(tr("Your mix", "组合", "組合")))
        self.summary = plain()
        self.side.addWidget(self.summary)
        self.side.addWidget(plain(tr("Under each picture, choose where the room, the light and the finishes come from. "
                                     "Nothing changes in the design until you approve it.",
                                     "在图片下方分别选择房间、光线和饰面的来源。批准之前，工程不会改变。",
                                     "在圖片下方分別選擇房間、光線和飾面的來源。核准之前，工程不會改變。")))
        self.more = self.button(tr("Nine more", "换一批", "換一批"), self._more, name="FMLooksMore")
        self.many = self.button(tr("Search longer (27 looks)", "多找一些（27 种）", "多找一些（27 種）"), lambda: self._more(27))
        self.photo = self.button(tr("Match a reference photo…", "参考一张照片…", "參考一張照片…"), self._photo)
        self.draw = self.button(tr("Draw this mix", "预览组合", "預覽組合"), self._mix)
        self.sheet = self.button(tr("Save contact sheet…", "保存对比图…", "儲存對比圖…"), self._sheet)
        self.use = self.button(tr("Use in the design…", "用于工程…", "用於工程…"), self._use, primary=True, name="FMLooksUse")
        for button in (self.more, self.many, self.photo, self.sheet, self.draw, self.use):
            self.actions.addWidget(button)
        self.finish_layout()
        self._start({"ideas": ideas} if ideas else {"count": 12, "seed": self.seed})

    def working(self, busy):
        for button in (self.more, self.many, self.photo):
            button.setDisabled(busy)
        for button in (self.draw, self.sheet, self.use):
            button.setDisabled(busy or not self.rows)

    def _start(self, job):
        self.studio._check_binding()
        source = self.work / "bom.json"
        source.write_text(encode(self.studio.compiled), encoding="utf-8")
        base = {k: v for k, v in self.base.items() if k not in ("canvas_view", "sample_width_mm")}
        base["finishes"] = [f for f in base["finishes"] if f["finish"] != "sample"]
        self.run("formamill.render.share", source, {"mode": "looks", "settings": base, **job}, self._ready,
                 tr("Drawing small pictures…", "正在绘制小图…", "正在繪製小圖…"))

    def _more(self, count=12):
        self.seed += 1
        self._start({"count": count, "seed": self.seed})

    def _ready(self, folder):
        rows = json.loads((folder / "looks.json").read_text(encoding="utf-8"))
        images = [to_image(pixels(folder / r["file"])) for r in rows]
        if len(rows) == 1 and self.rows:                 # a mix replaces nothing. It opens beside the nine
            self.mixed = inspect_photo(self, QtGui.QPixmap.fromImage(images[0]), tr("Your mix", "组合", "組合"))
            return
        while item := self.grid.takeAt(0):
            item.widget().deleteLater()
        self.rows, self.images = rows, images
        self.groups = [Qt.QButtonGroup(self) for _ in PARTS]
        columns = 3 if len(rows) > 4 else 2
        for n, (row, image) in enumerate(zip(rows, images)):
            tile = Tile(n, row, image, self.groups)
            tile.opened.connect(lambda k: inspect_photo(self, QtGui.QPixmap.fromImage(self.images[k]), str(k + 1)))
            self.grid.addWidget(tile, n // columns, n % columns)
        for group in self.groups:
            group.button(0).setChecked(True)
            group.idClicked.connect(self._summary)
        self._summary()
        self.working(False)

    def idea(self):
        return looks.combine([r["idea"] for r in self.rows], *(g.checkedId() for g in self.groups))

    def _summary(self, *_):
        idea = self.idea()
        self.summary.setText("\n".join([title(idea["room"]), title(idea["light"]),
                                        *(f"{title(k)}  →  {title(v)}" for k, v in idea["finishes"].items())]))

    def _mix(self):
        self._start({"ideas": [self.idea()]})

    def _photo(self):
        path, _ = Qt.QFileDialog.getOpenFileName(self, self.photo.text(), "", "PNG / JPEG (*.png *.jpg *.jpeg)")
        if path:
            self._start({"ideas": from_photo(Path(path), self.slots)})

    def _use(self):
        self.studio.propose(looks.commands(self.idea()), tr("Look chosen from the contact sheet", "采用对比图中的风格", "採用對比圖中的風格"))
        self.close()

    def contact_sheet(self):
        """All looks on one picture, with their names."""
        columns = 3 if len(self.images) > 4 else 2
        w, h, line = self.images[0].width(), self.images[0].height(), 34
        count = -(-len(self.images) // columns)
        sheet = QtGui.QImage(columns * w + (columns + 1) * 12, count * (h + line) + 12, QtGui.QImage.Format_RGB888)
        sheet.fill(theme.color("top"))
        painter = QtGui.QPainter(sheet)
        font = QtGui.QFont(self.font())
        font.setPixelSize(17)
        painter.setFont(font)
        painter.setPen(theme.color("text"))
        for n, (row, image) in enumerate(zip(self.rows, self.images)):
            x, y = 12 + n % columns * (w + 12), 12 + n // columns * (h + line)
            painter.drawImage(x, y, image)
            idea = row["idea"]
            painter.drawText(QtCore.QRect(x, y + h, w, line - 6), QtCore.Qt.AlignVCenter, " · ".join(
                [str(n + 1), title(idea["room"]), title(idea["light"]), *(title(v) for v in idea["finishes"].values())]))
        painter.end()
        return sheet

    def _sheet(self):
        path, _ = Qt.QFileDialog.getSaveFileName(self, self.sheet.text(), "looks.png", "PNG (*.png)")
        if path:
            if not self.contact_sheet().save(path, "PNG"):
                raise OSError(tr("Could not save the picture.", "图片保存失败。", "圖片儲存失敗。"))
            self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + Path(path).name)


def from_photo(path, slots):
    """The photo's own mood first, then the same finishes in other rooms and light."""
    image = read_image(path).convertToFormat(QtGui.QImage.Format_RGB888).scaled(
        400, 400, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
    import numpy as np
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())
    found = match.read(rows[:, :image.width() * 3].reshape(image.height(), image.width(), 3))
    best = {"room": found["room"], "light": found["light"], "finishes": {k: v for k, v in found["finishes"].items() if k in slots}}
    other = "boutique" if best["room"] == "daylight" else "daylight"
    light = "evening" if best["light"] != "evening" else "noon"
    return [best, {**best, "light": light}, {**best, "room": other}, {**best, "room": other, "light": light}]
