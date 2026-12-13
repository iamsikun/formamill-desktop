"""Window screenshots for probes and evidence.

``QWidget.grab()`` does not capture the engine's OpenGL 3D view (it comes out as a flat fill), so ``screenshot`` grabs
the window and then paints each visible 3D view's own render (``View3DInventor.saveImage`` at the viewer's pixel size,
with its current background) into the viewer's rectangle. Overlays drawn in Coin3D are part of that render; Qt widgets
floating over the view are painted on top again afterwards.
"""
from __future__ import annotations

import os
import tempfile

import FreeCADGui as Gui
from PySide6 import QtCore, QtGui, QtWidgets as Qt


def _views():
    import FreeCAD as App
    from .qtsafe import viewer_of
    for name in App.listDocuments():
        gui = Gui.getDocument(name)
        for view in (gui.mdiViewsOfType("Gui::View3DInventor") if gui else ()):
            viewer = viewer_of(view)
            if viewer is None:
                continue
            try:
                shown = viewer.isVisible() and viewer.viewport().isVisible() and _on_top(viewer)
            except RuntimeError:
                continue          # the view of a document being closed
            if shown:
                yield view, viewer


def _on_top(viewer):
    """Only the active MDI sub-window is on screen; others stay 'visible' behind it."""
    parent = viewer.parentWidget()
    while parent is not None and not isinstance(parent, Qt.QMdiSubWindow):
        parent = parent.parentWidget()
    if parent is None:
        return True
    return parent.mdiArea() is None or parent.mdiArea().activeSubWindow() is parent


def screenshot(window=None):
    window = window or Gui.getMainWindow()
    image = window.grab()
    ratio = image.devicePixelRatio()
    painter = QtGui.QPainter(image)
    floating = []
    for view, viewer in _views():
        port = viewer.viewport()
        top_left = port.mapTo(window, QtCore.QPoint(0, 0))
        rect = QtCore.QRect(top_left, port.size())
        visible = rect.intersected(window.rect())
        if visible.isEmpty():
            continue
        handle, path = tempfile.mkstemp(suffix=".png")
        os.close(handle)
        try:
            view.saveImage(path, int(port.width() * ratio), int(port.height() * ratio), "Current")
            render = QtGui.QImage(path)
            render.setDevicePixelRatio(ratio)
            painter.drawImage(QtCore.QRectF(rect), render)
        finally:
            os.unlink(path)
        floating += [w for w in viewer.findChildren(Qt.QWidget, options=QtCore.Qt.FindDirectChildrenOnly)
                     if w.isVisible() and w is not port]
        floating += [w for w in port.findChildren(Qt.QWidget, options=QtCore.Qt.FindDirectChildrenOnly) if w.isVisible()]
    # FormaMill's floating widgets (view header, tool rail, action bar, review card) sit on the MDI viewport, above
    # the 3D view; paint them again over the render.
    mdi = window.findChild(Qt.QMdiArea)
    if mdi is not None:
        floating += [w for w in mdi.viewport().findChildren(Qt.QWidget, options=QtCore.Qt.FindDirectChildrenOnly)
                     if w.isVisible() and w.objectName().startswith("FM")]
    for widget in floating:
        painter.drawPixmap(widget.mapTo(window, QtCore.QPoint(0, 0)), widget.grab())
    # FormaMill's own popups (the palette) are separate top-level windows; paint them where they sit over the window.
    origin = window.mapToGlobal(QtCore.QPoint(0, 0))
    for widget in Qt.QApplication.topLevelWidgets():
        if widget is not window and widget.isVisible() and widget.objectName().startswith("FM"):
            painter.drawPixmap(widget.mapToGlobal(QtCore.QPoint(0, 0)) - origin, widget.grab())
    painter.end()
    return image
