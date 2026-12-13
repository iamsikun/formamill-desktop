"""Apply the token module to Qt: palette, style sheet, fonts, icons and the 3D view background."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import sys

from PySide6 import QtCore, QtGui, QtSvg, QtWidgets as Qt

from .. import tokens

ROOT = Path(__file__).resolve().parents[3]
ICON_DIR = ROOT / "desktop" / "FormaMill" / "assets" / "icons" / "ui"
_STATE = {"theme": "light", "density": "compact"}


def current_theme():
    return _STATE["theme"]


def current_density():
    return _STATE["density"]


def color(role):
    return QtGui.QColor(tokens.COLORS[_STATE["theme"]][role])


def system_dark():
    hints = Qt.QApplication.styleHints()
    try:
        return hints.colorScheme() == QtCore.Qt.ColorScheme.Dark
    except AttributeError:
        return Qt.QApplication.palette().color(QtGui.QPalette.Window).lightness() < 128


@lru_cache(maxsize=64)
def _font(size, weight, mono, tabular, platform):
    font = QtGui.QFont()
    font.setFamilies(tokens.MONO_FAMILIES if mono else tokens.FONT_FAMILIES[platform])
    font.setPixelSize(round(size))
    font.setWeight(QtGui.QFont.Weight(weight))
    if tabular:
        try:
            font.setFeature(QtGui.QFont.Tag("tnum"), 1)
        except (AttributeError, TypeError):
            pass
    return font


def ui_font(size=13, weight=400, *, mono=False, tabular=True):
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform == "win32" else "other"
    return QtGui.QFont(_font(size, weight, mono, tabular, platform))


def _ui_font_uncached(size=13, weight=400, *, mono=False, tabular=True):
    platform = "darwin" if sys.platform == "darwin" else "win32" if sys.platform == "win32" else "other"
    font = QtGui.QFont()
    font.setFamilies(tokens.MONO_FAMILIES if mono else tokens.FONT_FAMILIES[platform])
    font.setPixelSize(round(size))
    font.setWeight(QtGui.QFont.Weight(weight))
    if tabular:
        try:
            font.setFeature(QtGui.QFont.Tag("tnum"), 1)
        except (AttributeError, TypeError):
            pass
    return font


def apply(window, theme="light", density="compact"):
    """Restyle the application for one theme and density. Safe to call at runtime."""
    _STATE.update(theme=theme, density=density)
    app = Qt.QApplication.instance()
    palette = QtGui.QPalette()
    for role, value in tokens.palette_roles(theme).items():
        palette.setColor(getattr(QtGui.QPalette, role), QtGui.QColor(value))
    window.setPalette(palette)
    window.setFont(ui_font(*tokens.TYPE["body"]))
    window.setStyleSheet(tokens.stylesheet(theme, density))
    icon.cache_clear()
    pixmap.cache_clear()
    for hook in list(THEME_HOOKS):
        try:
            hook()
        except RuntimeError:          # a deleted widget's hook
            THEME_HOOKS.remove(hook)
    if app is not None:
        app.setPalette(palette, "QToolTip")


def restore(window):
    """Engineering mode: give the engine back its own look."""
    window.setStyleSheet("")
    window.setPalette(Qt.QApplication.style().standardPalette())
    window.setFont(Qt.QApplication.font())


THEME_HOOKS = []


def _svg(name, role, size, ratio):
    data = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8")
    data = data.replace("currentColor", tokens.COLORS[_STATE["theme"]][role])
    renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(data.encode("utf-8")))
    image = QtGui.QPixmap(int(size * ratio), int(size * ratio))
    image.fill(QtCore.Qt.transparent)
    painter = QtGui.QPainter(image)
    renderer.render(painter)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


@lru_cache(maxsize=512)
def pixmap(name, role="text2", size=16, ratio=2.0):
    return _svg(name, role, size, ratio)


@lru_cache(maxsize=512)
def icon(name, role="text2", size=16):
    """An SVG icon in a token colour, sharp at 1x and 2x."""
    result = QtGui.QIcon()
    for ratio in (1.0, 2.0):
        result.addPixmap(_svg(name, role, size, ratio), QtGui.QIcon.Normal)
        result.addPixmap(_svg(name, "text3", size, ratio), QtGui.QIcon.Disabled)
    return result
