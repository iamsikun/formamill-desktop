"""Small widgets shared by the FormaMill panels. Colours come only from the style sheet and theme tokens."""
from __future__ import annotations

import sys

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from .. import units
from . import theme


def label(text="", role=None, tone=None, *, wrap=False, selectable=False):
    widget = Qt.QLabel(text)
    if role:
        widget.setProperty("role", role)
    if tone:
        widget.setProperty("tone", tone)
    if role == "mono":
        widget.setFont(theme.ui_font(11.5, mono=True))
    widget.setWordWrap(wrap)
    if selectable:
        widget.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    return widget


def chip(text, kind="n"):
    widget = Qt.QLabel(text)
    widget.setProperty("chip", kind)
    # A chip is never squeezed below its text: QLabel's size hint uses the text's ink width, a few pixels short of its
    # advance for bold chips, so size it from the advance plus the chip padding (8 px each side) once styled.
    widget.setSizePolicy(Qt.QSizePolicy.Fixed, Qt.QSizePolicy.Fixed)
    widget.ensurePolished()
    margins = widget.contentsMargins()
    widget.setMinimumWidth(widget.fontMetrics().horizontalAdvance(text) + 16 + margins.left() + margins.right() + 2)
    return widget


def key_hint(key):
    """A shortcut as this platform writes it: "⌘K" / "⇧⌘Z" on macOS, "Ctrl+K" / "Ctrl+Y" on Windows. `key` is a
    QKeySequence.StandardKey (its primary binding) or a portable string such as "Ctrl+K" (Ctrl is ⌘ on macOS)."""
    if isinstance(key, QtGui.QKeySequence.StandardKey):
        bindings = QtGui.QKeySequence.keyBindings(key)
        seq = bindings[0] if bindings else QtGui.QKeySequence()
    else:
        seq = QtGui.QKeySequence(key)
    return seq.toString(QtGui.QKeySequence.NativeText)


class _CellGap(Qt.QStyledItemDelegate):
    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        return QtCore.QSize(hint.width() + 6, hint.height())


def gap_columns(view):
    """Windows' style draws cell text with almost no margin, so a column sized to its contents runs into the next one
    ("Today 11:12121 issues"). Widen the contents hint there; macOS's style already leaves the gap."""
    if sys.platform == "win32":
        view.setItemDelegate(_CellGap(view))


def restyle(widget):
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_prop(widget, name, value):
    if widget.property(name) != value:
        widget.setProperty(name, value)
        restyle(widget)


def button(text, *, primary=False, link=False, tone=None, icon_name=None, callback=None):
    widget = Qt.QPushButton(text)
    if primary:
        widget.setProperty("primary", True)
        widget.setDefault(False)
    if link:
        widget.setProperty("link", True)
        widget.setCursor(QtCore.Qt.PointingHandCursor)
        widget.setFlat(True)
    if tone:
        widget.setProperty("tone", tone)
    if icon_name:
        widget.setIcon(theme.icon(icon_name, "text2"))
    if callback:
        widget.clicked.connect(lambda _=False: callback())
    return widget


def show_all(layout):
    """Show the widgets just added to a layout. Qt only queues the show of a child added to a visible parent, so a
    rebuilt panel can otherwise be grabbed (or painted once) empty."""
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() is not None:
            item.widget().show()
        elif item.layout() is not None:
            show_all(item.layout())


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            # Detach now: deleteLater only runs when control returns to the event loop.
            widget = item.widget()
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout():
            clear(item.layout())


class Section(Qt.QFrame):
    """An Inspector section: a 1 px top rule, a 12 px title with an optional summary, then its rows."""

    def __init__(self, title="", summary="", parent=None):
        super().__init__(parent)
        self.setObjectName("FMSection")
        outer = Qt.QVBoxLayout(self)
        outer.setContentsMargins(14, 10, 14, 12)
        outer.setSpacing(6)
        head = Qt.QHBoxLayout()
        self.title = label(title, "section")
        self.summary = label(summary, "sum")
        head.addWidget(self.title)
        head.addStretch(1)
        head.addWidget(self.summary)
        outer.addLayout(head)
        self.body = Qt.QVBoxLayout()
        self.body.setSpacing(6)
        outer.addLayout(self.body)

    def stack(self, name, widget):
        """A title above a full-width control (segmented controls do not fit beside a title in a 320 px panel)."""
        self.body.addWidget(label(name, "sub"))
        self.body.addWidget(widget)
        return widget

    def row(self, name, widget, *, stretch=True):
        line = Qt.QHBoxLayout()
        line.setSpacing(8)
        title = label(name, "sub", wrap=True)
        title.setMinimumWidth(92)
        title.setMaximumWidth(120)
        line.addWidget(title)
        line.addWidget(widget, 1 if stretch else 0)
        if not stretch:
            line.addStretch(1)
        self.body.addLayout(line)
        return widget


class Segmented(Qt.QWidget):
    """Mutually exclusive choices drawn as a segmented control."""
    changed = QtCore.Signal(str)

    def __init__(self, options, current=None, parent=None):
        super().__init__(parent)
        self.setProperty("seg", "group")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        row = Qt.QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.group = Qt.QButtonGroup(self)
        self.buttons = {}
        for key, text in options:
            b = Qt.QPushButton(text)
            b.setProperty("seg", True)
            b.setCheckable(True)
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(text) + 22)
            b.setChecked(key == current)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            row.addWidget(b, 1)

    def set_text(self, key, value):
        """Set a segment's text and widen it to fit (segments are often labelled after construction)."""
        b = self.buttons[key]
        b.setText(value)
        b.setMinimumWidth(b.fontMetrics().horizontalAdvance(value) + 22)

    def set_current(self, key):
        if key in self.buttons:
            with QtCore.QSignalBlocker(self.buttons[key]):
                self.buttons[key].setChecked(True)


class LengthField(Qt.QWidget):
    """A length field: shows its unit, stages a typed value as a preview, applies on Enter, cancels on Escape.

    ``staged(value_um)`` fires while typing a valid value (the view previews it); ``committed(value_um)`` on Enter;
    ``canceled()`` on Escape. Invalid input is marked and explained in the tooltip, never applied.
    """
    staged = QtCore.Signal(int)
    committed = QtCore.Signal(int)
    canceled = QtCore.Signal()

    def __init__(self, key_label, value_um=None, unit="mm", *, marker=None, minimum=1, show_unit=True, parent=None):
        super().__init__(parent)
        self.unit, self.value, self.minimum = unit, value_um, minimum
        row = Qt.QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)
        self.setSizePolicy(Qt.QSizePolicy.Expanding, Qt.QSizePolicy.Fixed)
        self.setMinimumWidth(60)
        self.key = label(key_label, "sum")
        self.key.setMinimumWidth(self.key.sizeHint().width())
        self.edit = Qt.QLineEdit()
        self.edit.setMinimumWidth(36)
        self.edit.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Fixed)
        self.edit.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        self.edit.setAccessibleName(key_label)
        self.edit.installEventFilter(self)
        self.edit.textEdited.connect(self._typed)
        self.edit.returnPressed.connect(self._enter)
        from ...desktop_locale import ui_text
        self.unit_label = label(ui_text(f"unit.{unit}"), "hint")      # 毫米 / 公分 in Chinese, as elsewhere
        # Only ever hide here: setVisible(True) on a widget that has no parent yet makes it a native window
        # (UI8 measured that at about 6 ms per field).
        if not show_unit:
            self.unit_label.hide()
        if not key_label:
            self.key.hide()
        self.marker = label(marker or "", "hint", "ok" if marker == "●" else None)
        for w in (self.key, self.edit, self.unit_label, self.marker):
            row.addWidget(w, 1 if w is self.edit else 0)
        self.set_value(value_um)

    def set_value(self, value_um, *, mixed=False):
        self.value = value_um
        with QtCore.QSignalBlocker(self.edit):
            self.edit.setText("Mixed" if mixed else ("" if value_um is None else units.format_length(value_um, self.unit)))
            self.edit.setCursorPosition(0)
        set_prop(self.edit, "mixed", mixed)
        set_prop(self.edit, "staged", False)
        set_prop(self.edit, "invalid", False)

    def parse(self):
        return units.parse(self.edit.text(), self.unit, current=self.value, minimum=self.minimum)

    def _typed(self, _text):
        try:
            value = self.parse()
        except ValueError as exc:
            set_prop(self.edit, "invalid", True)
            self.edit.setToolTip(str(exc))
            return
        set_prop(self.edit, "invalid", False)
        self.edit.setToolTip("")
        set_prop(self.edit, "staged", value != self.value)
        if value != self.value:
            self.staged.emit(value)

    def _enter(self):
        try:
            value = self.parse()
        except ValueError as exc:
            set_prop(self.edit, "invalid", True)
            self.edit.setToolTip(str(exc))
            Qt.QToolTip.showText(self.edit.mapToGlobal(QtCore.QPoint(0, self.edit.height())), str(exc), self.edit)
            return
        if value != self.value:
            self.committed.emit(value)
        set_prop(self.edit, "staged", False)

    def eventFilter(self, obj, event):
        if obj is self.edit and event.type() == QtCore.QEvent.KeyPress and event.key() == QtCore.Qt.Key_Escape:
            if self.edit.property("staged") or self.edit.property("invalid"):
                self.set_value(self.value)
                self.canceled.emit()
                return True
        return False


class Tabs(Qt.QWidget):
    """Left-panel tabs drawn from tokens (the native macOS tab bar ignores style sheets)."""
    currentChanged = QtCore.Signal(int)

    def __init__(self, object_name, parent=None):
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        layout = Qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = Qt.QWidget(objectName="FMTabBar")
        bar.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.row = Qt.QHBoxLayout(bar)
        self.row.setContentsMargins(8, 0, 8, 0)
        self.row.setSpacing(2)
        self.row.addStretch(1)
        layout.addWidget(bar)
        self.stack = Qt.QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.group = Qt.QButtonGroup(self)
        self.buttons = []

    def addTab(self, widget, text=""):
        b = Qt.QToolButton(objectName="FMTab")
        b.setCheckable(True)
        b.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        b.setText(text)
        index = len(self.buttons)
        b.clicked.connect(lambda _=False, i=index: self.setCurrentIndex(i))
        self.group.addButton(b)
        self.buttons.append(b)
        self.row.insertWidget(index, b)
        self.stack.addWidget(widget)
        if index == 0:
            b.setChecked(True)
        return index

    def setTabText(self, index, text):
        self.buttons[index].setText(text)
        self.buttons[index].setAccessibleName(text)

    def setTabIcon(self, index, icon):
        self.buttons[index].setIcon(icon)

    def setCurrentIndex(self, index):
        self.buttons[index].setChecked(True)
        self.stack.setCurrentIndex(index)
        self.currentChanged.emit(index)

    def currentIndex(self):
        return self.stack.currentIndex()

    def count(self):
        return len(self.buttons)


def button_row(buttons, available, spacing=6):
    """Buttons on one row when they fit in ``available`` pixels, else one per row (long labels, Chinese): never
    squeezed until their text is clipped."""
    for b in buttons:
        b.ensurePolished()
    wide = sum(b.sizeHint().width() for b in buttons) + spacing * max(0, len(buttons) - 1) > available
    row = Qt.QVBoxLayout() if wide else Qt.QHBoxLayout()
    row.setSpacing(spacing)
    for b in buttons:
        row.addWidget(b)
    if not wide:
        row.addStretch(1)
    return row
