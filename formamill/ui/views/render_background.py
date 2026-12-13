"""Local background plates. Keep the CAD pixels and original render receipts independent."""
from __future__ import annotations

from hashlib import file_digest
import json
from pathlib import Path
import shutil
from tempfile import mkdtemp

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...render import ASPECTS
from .render_widgets import ASSETS, photo_font, plain, tr


def read_image(path):
    reader = QtGui.QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if (path.stat().st_size > 24 * 1024**2 or bytes(reader.format()).lower() not in {b"jpeg", b"png"}
            or not size.isValid() or size.width() * size.height() > 24_000_000):
        raise ValueError(tr("Choose a JPEG or PNG, up to 24 MiB and 24 MP.",
                            "请选择不超过 24 MiB、2400 万像素的 JPG 或 PNG 图片。",
                            "請選擇不超過 24 MiB、2400 萬畫素的 JPG 或 PNG 圖片。"))
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    return image


def layer_paths(folder, view):
    info = json.loads((folder / "render-manifest.json").read_bytes())["views"][view]
    key = "foreground" if "foreground" in info else "mask"
    photo = folder / (view + ".png")
    mask = folder / f"{view}-{key}.png"
    for path, digest in ((photo, "sha256"), (mask, key + "_sha256")):
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != info.get(digest):
                raise ValueError(tr("The original files changed. Render again.",
                                    "原始图片已变更，请重新渲染。", "原始圖片已變更，請重新算圖。"))
    return photo, mask


def images(folder, view):
    photo, mask = layer_paths(folder, view)
    hero, matte = read_image(photo), read_image(mask)
    if hero.size() != matte.size() or not matte.isGrayscale():
        raise ValueError(tr("Mask and photo do not match.", "蒙版和原图不匹配。", "遮罩與原圖不相符。"))
    return hero, matte.convertToFormat(QtGui.QImage.Format_Grayscale8)


def plate_crop(size, plate, zoom=100, centre=(.5, .5)):
    # Crop before resizing so an extremely long, thin panorama cannot cause a huge allocation.
    scale = min(plate.width() / size.width(), plate.height() / size.height()) * 100 / max(100, zoom)
    w, h = max(1, round(scale * size.width())), max(1, round(scale * size.height()))
    x = min(plate.width() - w, max(0, int(centre[0] * plate.width() - w / 2)))
    y = min(plate.height() - h, max(0, int(centre[1] * plate.height() - h / 2)))
    return QtCore.QRect(x, y, w, h)


def compose(hero, matte, plate, shadow=True, left=True, zoom=100, centre=(.5, .5)):
    """Resample only the backdrop. Qt blends mask coverage at antialiased edges."""
    size = hero.size()
    crop = plate.copy(plate_crop(size, plate, zoom, centre))
    result = crop.scaled(size, QtCore.Qt.IgnoreAspectRatio,
                         QtCore.Qt.SmoothTransformation).convertToFormat(QtGui.QImage.Format_RGB32)
    product = hero.convertToFormat(QtGui.QImage.Format_ARGB32)
    product.setAlphaChannel(matte)
    painter = QtGui.QPainter(result)
    try:
        if shadow:
            scene = Qt.QGraphicsScene()
            frame = QtCore.QRectF(0, 0, size.width(), size.height())
            item = scene.addPixmap(QtGui.QPixmap.fromImage(product))
            blur = Qt.QGraphicsDropShadowEffect()
            unit = min(size.width(), size.height())
            blur.setOffset(unit * (.011 if left else -.011), unit * .005)
            blur.setBlurRadius(unit * .036)
            blur.setColor(QtGui.QColor(20, 11, 5, 137))
            item.setGraphicsEffect(blur)
            scene.render(painter, frame, frame)
        else:
            painter.drawImage(0, 0, product)
    finally:
        painter.end()
    return result


def export_kit(folder, view, parent, key):
    """Export only two images and a short brief. No workstation paths or design files."""
    photo, mask = layer_paths(folder, view)
    hero = read_image(photo)
    size = f"{hero.width()} × {hero.height()}"
    side = tr("left", "左", "左") if key == "left" else tr("right", "右", "右")
    prompt = tr(
        f"Create a single empty room background at {size}, lit from the {side}. "
        "Use product.png for perspective and scale. White in mask.png marks the product and foreground props. "
        "Remove the cabinet entirely, leaving a clear wall and floor in its place. Keep the camera, horizon and "
        "footprint aligned. Add soft daylight and believable floor shadows. No objects in front of the reserved "
        "area, text, logos or borders. I will put the original product back in FormaMill.",
        f"请生成一张 {size} 的空房间背景，主光从{side}侧来。参考 product.png 的机位、尺度和透视。"
        "mask.png 白色为柜体和前景摆件。请把它们完全移除，原位置留出空墙和地面，保持视平线和落地位置不变。"
        "加入自然的日光和柔和的接触阴影。不要在预留区前放置物体，不加文字、徽标或边框。"
        "我会在 Forma Mill 里放回真实产品。",
        f"請產生一張 {size} 的空房間背景，主光從{side}側來。參考 product.png 的機位、尺度和透視。"
        "mask.png 白色為櫃體和前景擺件。請完全移除它們，在原位置留出空牆和地面，維持視平線和落地位置。"
        "加入自然日光與柔和接觸陰影。請勿在預留區前放置物體，不加文字、標誌或邊框。我會在 Forma Mill 放回原產品。")
    output = Path(mkdtemp(dir=parent, prefix="FormaMill-" + view + "-"))
    shutil.copyfile(photo, output / "product.png")
    shutil.copyfile(mask, output / "mask.png")
    (output / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    return output


def save_png(image, path):
    target = QtCore.QSaveFile(str(path))
    if (not target.open(QtCore.QIODevice.WriteOnly) or not image.save(target, "PNG")
            or not target.commit()):
        raise OSError(target.errorString())


class BackdropCanvas(Qt.QLabel):
    dragged = QtCore.Signal(float, float)
    zoomed = QtCore.Signal(int)
    anchor = None

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.anchor = event.position()
            self.setCursor(QtCore.Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.anchor is not None and event.buttons() & QtCore.Qt.LeftButton:
            diff = self.anchor - event.position()
            self.anchor = event.position()
            size = self.pixmap().deviceIndependentSize()
            if not size.isEmpty():
                self.dragged.emit(diff.x() / size.width(), diff.y() / size.height())

    def mouseReleaseEvent(self, event):
        self.anchor = None
        self.setCursor(QtCore.Qt.OpenHandCursor)

    def wheelEvent(self, event):
        self.zoomed.emit(round(event.angleDelta().y() / 12))
        event.accept()


class Composition(Qt.QDialog):
    """Includes an original/composite comparison before the user saves a separate file."""

    def __init__(self, parent, folder, view, background=None, key="left"):
        super().__init__(parent, objectName="FMRenderComposite")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setPalette(parent.palette())
        self.setFont(photo_font())
        self.setWindowTitle(tr("AI backdrop", "AI 换背景", "AI 換背景"))
        self.folder, self.view, self.left = folder, view, key == "left"
        self.hero, self.matte = images(folder, view)
        self.path = background or ASSETS / ("hills.png" if self.hero.width() > self.hero.height() else "salon.png")
        self.plate = read_image(self.path)
        self.centre = (.5, .5)
        self.finish = QtCore.QTimer(self, singleShot=True, interval=240)
        self.finish.timeout.connect(self._update)
        screen = parent.screen().availableGeometry()
        self.resize(min(960, screen.width() - 48), min(700, screen.height() - 84))
        col = Qt.QVBoxLayout(self)
        self.image = BackdropCanvas()
        self.image.setCursor(QtCore.Qt.OpenHandCursor)
        self.image.setAlignment(QtCore.Qt.AlignCenter)
        self.image.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Ignored)
        self.image.setMinimumSize(320, 190)
        col.addWidget(self.image, 1)
        self.note = plain(tr(
            "Zoom the background, then drag it into place. Check the floor, reflections and edges before saving.",
            "滚轮放大背景，拖动画面对齐地面。产品位置不变。另存前请核对反光和边缘。",
            "滾輪放大背景，拖動畫面對齊地面。產品位置不變。另存前請核對反光和邊緣。"))
        col.addWidget(self.note)
        adjust = Qt.QHBoxLayout()
        adjust.addWidget(plain(tr("Background size", "背景大小")))
        self.zoom = Qt.QSlider(QtCore.Qt.Horizontal, objectName="FMPlateZoom")
        self.zoom.setRange(100, 240)
        self.zoom.valueChanged.connect(self._preview)
        self.image.dragged.connect(self._move)
        self.image.zoomed.connect(lambda step: self.zoom.setValue(self.zoom.value() + step))
        adjust.addWidget(self.zoom, 1)
        self.percent = plain("100%")
        adjust.addWidget(self.percent)
        self.reset = Qt.QPushButton(tr("Reset", "复位", "重設"))
        self.reset.clicked.connect(self._reset)
        adjust.addWidget(self.reset)
        col.addLayout(adjust)
        row = Qt.QHBoxLayout()
        self.original = Qt.QCheckBox(tr("Show original", "对比原图", "對比原圖"))
        self.shadow = Qt.QCheckBox(tr("Soft shadow", "柔和投影"))
        self.shadow.setChecked(True)
        self.save = Qt.QPushButton(tr("Save composite…", "另存合成图…", "另存合成圖…"))
        self.save.setProperty("primary", True)
        self.save_room = Qt.QPushButton(tr("Save room…", "另存背景…", "另存背景…"))
        self.save_room.hide()
        self.new_room = Qt.QPushButton(tr("New room online…", "在线生成背景…", "線上產生背景…"))
        row.addWidget(self.original)
        row.addWidget(self.shadow)
        row.addStretch()
        row.addWidget(self.new_room)
        row.addWidget(self.save_room)
        row.addWidget(self.save)
        col.addLayout(row)
        self.original.toggled.connect(self._fit)
        self.shadow.toggled.connect(self._update)
        self.save.clicked.connect(self._save)
        self.new_room.clicked.connect(self.describe)
        self.save_room.clicked.connect(lambda: self._save(room=True))
        self._update()

    def describe(self):
        from .render_online import RoomRequest
        ratio = self.hero.width() / self.hero.height()
        aspect = min(ASPECTS, key=lambda key: abs(ASPECTS[key][0] / ASPECTS[key][1] - ratio))
        dialog = RoomRequest(self, aspect, self.left)
        dialog.generated.connect(self._replace)
        dialog.show()

    def _replace(self, room):
        self.plate = room
        self.save_room.show()
        self.original.setChecked(False)
        self._reset()
        self.note.setText(tr("New backdrop ready. Save the room separately if you want to reuse it.",
                             "新背景已生成。需要重复使用，请在关闭前另存背景。", "新背景已產生。若要重複使用，請在關閉前另存背景。"))

    def _reset(self):
        self.centre = (.5, .5)
        with QtCore.QSignalBlocker(self.zoom):
            self.zoom.setValue(100)
        self.percent.setText("100%")
        self._update()

    def _move(self, dx, dy):
        rect = plate_crop(self.hero.size(), self.plate, self.zoom.value(), self.centre)
        x = (rect.x() + rect.width() * (.5 + dx)) / self.plate.width()
        y = (rect.y() + rect.height() * (.5 + dy)) / self.plate.height()
        self.centre = (max(0., min(x, 1.)), max(0., min(y, 1.)))
        self._preview()

    def _preview(self):
        self.percent.setText(f"{self.zoom.value()}%")
        if not hasattr(self, "preview_pair"):
            hero = self.hero.scaled(800, 600, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
            matte = self.matte.scaled(hero.size(), QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
            self.preview_pair = hero, matte.convertToFormat(QtGui.QImage.Format_Grayscale8)
        self._paint(*self.preview_pair)
        self.finish.start()

    def _update(self):
        self.finish.stop()
        self._paint(self.hero, self.matte)

    def _paint(self, hero, matte):
        self.result = compose(hero, matte, self.plate, self.shadow.isChecked(), self.left,
                              self.zoom.value(), self.centre)
        self._fit()

    def _fit(self):
        data = self.hero if self.original.isChecked() else self.result
        for widget in (self.save, self.zoom, self.image, self.reset, self.shadow):
            widget.setEnabled(not self.original.isChecked())
        self.image.setPixmap(QtGui.QPixmap.fromImage(data.scaled(
            self.image.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def _save(self, *, room=False):
        if self.finish.isActive():
            self._update()
        title = self.save_room.text() if room else self.save.text()
        name = self.view + ("-room.png" if room else "-AI.png")
        target, _ = Qt.QFileDialog.getSaveFileName(self, title, name, "PNG (*.png)")
        if target:
            try:
                dest = Path(target).resolve()
                if dest.parent == self.folder.resolve() or dest == self.path.resolve():
                    raise ValueError(tr("Save a separate copy outside the source folder.",
                                        "请在原始渲染文件夹之外另存合成图。", "請在原始算圖資料夾之外另存合成圖。"))
                save_png(self.plate if room else self.result, dest)
                self.note.setText(str(dest))
            except (ValueError, OSError) as exc:
                self.note.setText(str(exc))
