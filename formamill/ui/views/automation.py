"""Drive the new interface the way a person does, for tool macros and probes (G7). Each helper uses the same
widgets and signals as a click or a typed value, so the edit takes the Inspector's path to the kernel."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets as Qt


def shell():
    from ...shell import current
    return current()


def active():
    s = shell()
    from .shell import engineering_mode
    return s is not None and not engineering_mode()


def length_field(name):
    from .widgets import LengthField
    s = shell()
    s.inspector.refresh(force=True)
    return next(w for w in s.inspector.findChildren(LengthField) if w.objectName() == name)


def type_value(field, value):
    """Type ``value`` into a length field and press Enter."""
    field.edit.setFocus()
    field.edit.setText(str(value))
    field.edit.textEdited.emit(str(value))
    Qt.QApplication.sendEvent(field.edit, QtGui.QKeyEvent(QtCore.QEvent.KeyPress, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier))
    Qt.QApplication.processEvents()


def set_cabinet_size(iid, field, value_mm, scope=None):
    """Select a cabinet and type a size in the Inspector (``field`` is width, depth or height)."""
    s = shell()
    if scope:
        s.inspector.scopes[iid] = scope
    s.context.select([iid])
    Qt.QApplication.processEvents()
    s.inspector.refresh(force=True)
    type_value(length_field(f"FMSize_{field}"), value_mm)
    if s.inspector.error:
        raise ValueError(s.inspector.error)
