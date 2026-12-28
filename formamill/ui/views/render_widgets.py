"""Small shared controls and localised labels for product photography."""
import os
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code
from ...render.labels import LABELS
from ...render.palette import SURFACES, TEXTURES
from . import theme

ASSETS = Path(__file__).parents[2] / "render" / "assets"


class Preview(Qt.QLabel):
    """Refit on the actual photo area's final layout, including late toolbar size changes."""
    resized = QtCore.Signal()
    clicked = QtCore.Signal()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self.pixmap() and not self.pixmap().isNull():
            self.clicked.emit()
            event.accept()
        else:
            super().mousePressEvent(event)


def photo_font():
    font = theme.ui_font(14)
    if os.name == "nt" and language_code().startswith("zh"):
        font.setFamilies(["Microsoft YaHei UI" if language_code() == "zh-Hans" else "Microsoft JhengHei UI",
                          "Segoe UI"])
    return font


class ZoomPhoto(Qt.QGraphicsView):
    """Inspect the actual output pixels. Zoom around the cursor and pan by dragging."""

    def __init__(self, pixmap, parent):
        super().__init__(parent)
        self.setScene(Qt.QGraphicsScene(self))
        self.photo = self.scene().addPixmap(pixmap)
        self.setBackgroundBrush(theme.color("viewport"))
        self.setFrameShape(Qt.QFrame.NoFrame)
        self.setRenderHint(QtGui.QPainter.SmoothPixmapTransform)
        self.setDragMode(Qt.QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(Qt.QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(Qt.QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)

    def fit(self):
        self.resetTransform()
        self.fitInView(self.photo, QtCore.Qt.KeepAspectRatio)

    def zoom(self, ratio):
        current = self.transform().m11()
        factor = min(8, max(.08, current * ratio)) / current
        self.scale(factor, factor)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta:
            self.zoom(1.2 ** min(4, max(-4, delta / 120)))
            event.accept()

    def mouseDoubleClickEvent(self, event):
        self.fit()
        event.accept()


def inspect_photo(parent, pixmap, caption):
    window = Qt.QDialog(parent, objectName="FMInspectPhoto")
    window.setAttribute(QtCore.Qt.WA_DeleteOnClose)
    window.setWindowTitle(f"{caption}  ·  {pixmap.width()} × {pixmap.height()}")
    space = parent.screen().availableGeometry()
    window.resize(int(space.width() * .90), int(space.height() * .86))
    layout = Qt.QVBoxLayout(window)
    photo = ZoomPhoto(pixmap, window)
    layout.addWidget(photo, 1)
    row = Qt.QHBoxLayout()
    row.addWidget(plain(tr("Wheel to zoom, drag to pan.", "滚轮缩放，拖动查看细节。", "滾輪縮放，拖曳查看細節。")), 1)
    for text, action in (("−", lambda: photo.zoom(1 / 1.25)), ("+", lambda: photo.zoom(1.25)),
                         ("100%", photo.resetTransform), (tr("Fit", "看全图", "看全圖"), photo.fit),
                         (tr("Close", "关闭", "關閉"), window.close)):
        button = Qt.QPushButton(text)
        button.clicked.connect(action)
        button.setAutoDefault(False)
        row.addWidget(button)
    layout.addLayout(row)
    window.show()
    photo.fit()
    photo.setFocus()
    return window


def tr(en, zh, tw=None):
    return {"zh-Hans": zh, "zh-Hant": tw or zh}.get(language_code(), en)


def title(key):
    return tr(*LABELS[key]) if key in LABELS else key


def surface_swatches(control):
    """Show the actual texture or a display-space swatch without importing the native renderer."""
    control.setIconSize(QtCore.QSize(36, 20))
    for index in range(control.count()):
        name = control.itemData(index)
        if name in TEXTURES:
            suffix = "_Color.jpg" if TEXTURES[name][0].startswith("Marble") else "-Diffuse.jpg"
            image = QtGui.QPixmap(str(ASSETS / (TEXTURES[name][0] + suffix)))
            image = image.scaled(72, 40, QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
            tint = SURFACES[name][0]
            if max(tint) < .5 or min(tint) > 1.2:      # a darker or paler finish made from the same picture
                paint = QtGui.QPainter(image)
                if max(tint) < .5:
                    paint.setCompositionMode(QtGui.QPainter.CompositionMode_Multiply)
                    paint.fillRect(image.rect(), QtGui.QColor.fromRgbF(*(c ** (1 / 2.2) for c in tint)))
                else:
                    paint.fillRect(image.rect(), QtGui.QColor(255, 255, 255, 90))
                paint.end()
        elif name in SURFACES and name != "sample":
            image = QtGui.QPixmap(72, 40)
            image.fill(QtGui.QColor.fromRgbF(*(1.055 * c ** (1 / 2.4) - .055 for c in SURFACES[name][0])))
        else:
            continue
        control.setItemIcon(index, QtGui.QIcon(image))


def combo(values, selected, name):
    widget = Qt.QComboBox(objectName="FMRender_" + name)
    widget.setSizeAdjustPolicy(Qt.QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(9)
    for value in values:
        widget.addItem(title(value), value)
    widget.setCurrentIndex(max(0, widget.findData(selected)))
    return widget


def spin(lo, hi, value, suffix="", decimals=0):
    widget = Qt.QDoubleSpinBox() if decimals else Qt.QSpinBox()
    if decimals:
        widget.setDecimals(decimals)
        widget.setSingleStep(.1)
    widget.setRange(lo, hi)
    widget.setValue(value)
    widget.setSuffix(suffix)
    return widget


def plain(text=""):
    widget = Qt.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    return widget
