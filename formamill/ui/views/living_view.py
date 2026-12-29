"""The living photo inside the app: the same layers and the same sum as the HTML file, added with NumPy.

A smaller copy moves while a slider is dragged, and the sharp one follows. Nothing here needs a graphics card."""
from __future__ import annotations

import json
from pathlib import Path

from ...libraries import ensure

ensure()                                                # the app's own process has these libraries only on demand

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render.layers import mix, pick, unpack
from . import theme


def pixels(path):
    """8-bit RGB. Qt reads it, because the app's own Python has no Pillow."""
    image = QtGui.QImage(str(path)).convertToFormat(QtGui.QImage.Format_RGB888)
    if image.isNull():
        raise ValueError(f"Cannot read {Path(path).name}.")
    rows = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())
    return rows[:, :image.width() * 3].reshape(image.height(), image.width(), 3).copy()


def to_image(data):
    h, w = data.shape[:2]
    data = np.ascontiguousarray(data)
    return QtGui.QImage(data.data, w, h, 3 * w, QtGui.QImage.Format_RGB888).copy()


class LivingView(Qt.QWidget):
    picked = QtCore.Signal(object)               # the part ID under a click, or None

    def __init__(self, folder, parent=None):
        super().__init__(parent)
        self.folder = Path(folder)
        self.data = json.loads((self.folder / "view.json").read_text(encoding="utf-8"))
        self.lights = {g["id"]: g["value"] for g in self.data["groups"]}
        self.choice = [-1] * len(self.data["targets"])
        self.xray, self.part, self.image = 0., 0, None
        self.setMinimumSize(260, 190)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self._later = QtCore.QTimer(self, singleShot=True, interval=140)
        self._later.timeout.connect(lambda: self._draw(1))
        self.open(0)

    def open(self, index):
        self.page = self.data["pages"][index]
        self.layers = [unpack(pixels(self.folder / layer["file"]), layer["scale"]) for layer in self.page["layers"]]
        self.small = [layer[::3, ::3] for layer in self.layers]
        self.ids = None
        if "ids" in self.page:
            code = pixels(self.folder / self.page["ids"]).astype(np.uint16)
            self.ids = code[..., 0] + 256 * code[..., 1]
        self.part = 0
        self._draw(1)

    def has_xray(self):
        return any(layer["kind"] == "xray" for layer in self.page["layers"])

    def set(self, *, light=None, choice=None, xray=None):
        if light:
            self.lights[light[0]] = light[1]
        if choice:
            self.choice[choice[0]] = choice[1]
        if xray is not None:
            self.xray = xray
        self._draw(3)
        self._later.start()

    def rendered(self, step=1):
        choices = {n: pick(self.data["targets"][n]["choices"][k], k) for n, k in enumerate(self.choice) if k >= 0}
        return mix(self.layers if step == 1 else self.small, self.page["layers"], self.lights, choices, self.xray, self.data["tone"])

    def _draw(self, step):
        shown = self.rendered(step)
        if step == 1 and self.part and self.ids is not None:
            h, w = shown.shape[:2]
            rows, columns = (np.arange(n) * m // n for n, m in zip((h, w), self.ids.shape))
            on = self.ids[np.ix_(rows, columns)] == self.part
            inner = on.copy()
            for axis in (0, 1):
                for way in (-2, 2):
                    inner &= np.roll(on, way, axis=axis)
            shown, accent = shown.astype(np.float32), np.array(theme.color("prop").getRgb()[:3], dtype=np.float32)
            shown[on] = shown[on] * .86 + accent * .14
            shown[on & ~inner] = accent
            shown = shown.astype(np.uint8)
        self.image = to_image(shown)
        self.update()

    def _frame(self):
        w, h = self.page["size"]
        size = QtCore.QSizeF(w, h).scaled(QtCore.QSizeF(self.size()), QtCore.Qt.KeepAspectRatio)
        return QtCore.QRectF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2, size.width(), size.height())

    def paintEvent(self, _event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), theme.color("viewport"))
        painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        painter.drawImage(self._frame(), self.image)

    def number_at(self, point):
        frame = self._frame()
        if self.ids is None or not frame.contains(point):
            return 0
        h, w = self.ids.shape
        x = int((point.x() - frame.x()) / frame.width() * w)
        y = int((point.y() - frame.y()) / frame.height() * h)
        return int(self.ids[min(h - 1, y), min(w - 1, x)])

    def mousePressEvent(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return
        number = self.number_at(event.position())
        self.part = 0 if number == self.part else number
        self._draw(1)
        self.picked.emit(self.page.get("links", {}).get(str(self.part)) if self.part else None)
