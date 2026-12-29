"""Custom-painted Inspector widgets: a cabinet front with draggable shelves, a board with clickable edges, and the run
strip with locks. Colours come from theme tokens; geometry comes from the view model in micrometres."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ..units import format_length
from . import theme


def _pen(role, width=1.0, dashed=False):
    pen = QtGui.QPen(theme.color(role), width)
    if dashed:
        pen.setStyle(QtCore.Qt.DashLine)
    return pen


class ShelfDiagram(Qt.QWidget):
    """The cabinet's inside seen from the front. Drag a shelf; release emits ``moved(shelf, height_um)``."""
    moved = QtCore.Signal(str, int)

    def __init__(self, width_um, height_um, thickness_um, shelves, parent=None, *, dividers=(), rails=(), bays=None):
        super().__init__(parent)
        self.width_um, self.height_um, self.thickness_um = width_um, height_um, thickness_um
        self.shelves = dict(shelves)
        self.dividers, self.rails = list(dividers), list(rails)
        self.bays = bays or {}
        self.drag = None
        self.setMinimumHeight(132)
        self.setMouseTracking(True)
        self.setAccessibleName("Shelf positions")
        self.setAccessibleDescription(", ".join(f"{k} at {format_length(v)} mm" for k, v in sorted(self.shelves.items())))

    def _frame(self):
        r = self.rect().adjusted(8, 6, -8, -6)
        scale = min(r.width() / self.width_um, r.height() / self.height_um)
        w, h = self.width_um * scale, self.height_um * scale
        return QtCore.QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h), scale

    def _y(self, z_um):
        frame, scale = self._frame()
        return frame.bottom() - (z_um + self.thickness_um) * scale

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        frame, scale = self._frame()
        p.fillRect(frame, theme.color("field"))
        p.setPen(_pen("line2", 1.2))
        p.drawRect(frame)
        t = self.thickness_um * scale
        p.drawRect(frame.adjusted(t, t, -t, -t))
        for _, x in self.dividers:
            p.drawRect(QtCore.QRectF(frame.left() + x * scale, frame.top() + t, t, frame.height() - 2 * t))
        edges = [self.thickness_um, *(v for _, x in self.dividers for v in (x, x + self.thickness_um)), self.width_um - self.thickness_um]
        for _, z, bay in self.rails:
            a, b = (edges[2 * bay - 2], edges[2 * bay - 1]) if bay else (edges[0], edges[-1])
            y = frame.bottom() - z * scale
            p.setPen(_pen("text2", 3))
            p.drawLine(QtCore.QPointF(frame.left() + a * scale + 2, y), QtCore.QPointF(frame.left() + b * scale - 2, y))
        p.setFont(theme.ui_font(10))
        for key, z in sorted(self.shelves.items(), key=lambda kv: kv[1]):
            y = self._y(self.drag[1] if self.drag and self.drag[0] == key else z)
            active = self.drag and self.drag[0] == key
            p.setPen(_pen("prop" if active else "sel", 2.4))
            bay = self.bays.get(key, 0)
            a, b = (edges[2 * bay - 2], edges[2 * bay - 1]) if bay else (edges[0], edges[-1])
            p.drawLine(QtCore.QPointF(frame.left() + a * scale, y), QtCore.QPointF(frame.left() + b * scale, y))
            p.setPen(_pen("prop_ink" if active else "text2"))
            value = self.drag[1] if active else z
            p.drawText(QtCore.QPointF(frame.right() + 2 - 44, y - 3), f"{format_length(value)}")
        p.end()

    def _hit(self, pos):
        for key, z in self.shelves.items():
            if abs(self._y(z) - pos.y()) < 6:
                return key
        return None

    def mousePressEvent(self, event):
        key = self._hit(event.position())
        if key:
            self.drag = [key, self.shelves[key]]

    def mouseMoveEvent(self, event):
        if self.drag:
            frame, scale = self._frame()
            z = (frame.bottom() - event.position().y()) / scale - self.thickness_um
            top = self.height_um - 2 * self.thickness_um
            self.drag[1] = int(max(self.thickness_um, min(top - self.thickness_um, round(z / 1000) * 1000)))
            self.update()
        else:
            self.setCursor(QtCore.Qt.SizeVerCursor if self._hit(event.position()) else QtCore.Qt.ArrowCursor)

    def mouseReleaseEvent(self, _event):
        if self.drag:
            key, z = self.drag
            self.drag = None
            self.update()
            if z != self.shelves[key]:
                self.moved.emit(key, z)


class EdgeDiagram(Qt.QWidget):
    """A board outline whose four edges toggle banding when clicked: ``toggled(edge, banded)``."""
    toggled = QtCore.Signal(str, bool)
    SIDES = ("x_min", "x_max", "y_min", "y_max")

    def __init__(self, length_um, width_um, edges, parent=None):
        super().__init__(parent)
        self.length_um, self.width_um, self.edges = length_um, width_um, dict(edges)
        self.setFixedSize(132, 112)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setAccessibleName("Board edges")
        self.setAccessibleDescription(", ".join(f"{k}: {'banded' if v else 'none'}" for k, v in self.edges.items()))

    def _rect(self):
        r = self.rect().adjusted(18, 10, -18, -10)
        ratio = self.length_um / max(self.width_um, 1)
        w = min(r.width(), r.height() * ratio)
        h = w / ratio
        return QtCore.QRectF(r.center().x() - w / 2, r.center().y() - h / 2, w, h)

    def _lines(self):
        r = self._rect()
        return {"x_min": (r.topLeft(), r.bottomLeft()), "x_max": (r.topRight(), r.bottomRight()),
                "y_min": (r.bottomLeft(), r.bottomRight()), "y_max": (r.topLeft(), r.topRight())}

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing)
        p.fillRect(self._rect(), theme.color("field"))
        for side, (a, b) in self._lines().items():
            banded = bool(self.edges.get(side))
            p.setPen(_pen("sel", 5) if banded else _pen("text3", 1.5, dashed=True))
            p.drawLine(a, b)
        p.end()

    def mousePressEvent(self, event):
        pos = event.position()
        best, distance = None, 1e9
        for side, (a, b) in self._lines().items():
            line = QtCore.QLineF(a, b)
            # Zero on the segment, growing with the distance from it.
            d = QtCore.QLineF(pos, a).length() + QtCore.QLineF(pos, b).length() - line.length()
            if d < distance:
                best, distance = side, d
        if best is not None and distance < 14:
            self.toggled.emit(best, not bool(self.edges.get(best)))


class RunStrip(Qt.QWidget):
    """Cabinets of a run in spatial order, widths proportional; click a cabinet to lock or unlock it."""
    lock_toggled = QtCore.Signal(str)

    def __init__(self, strip, parent=None):
        super().__init__(parent)
        self.strip = strip
        self.setMinimumHeight(48)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setAccessibleName("Run strip")
        self.setAccessibleDescription(", ".join(f"{c['id']} {format_length(c['width'])} mm"
                                                + (" locked" if c["locked"] else "") for c in strip))

    def _cells(self):
        total = sum(c["width"] for c in self.strip) or 1
        x = 0.0
        r = self.rect().adjusted(0, 0, -1, -1)
        for c in self.strip:
            w = r.width() * c["width"] / total
            yield c, QtCore.QRectF(r.left() + x, r.top(), w, r.height())
            x += w

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setFont(theme.ui_font(11))
        for c, cell in self._cells():
            p.fillRect(cell, theme.color("sel_tint" if c["locked"] else "field"))
            p.setPen(_pen("line2"))
            p.drawRect(cell)
            p.setPen(theme.color("sel" if c["locked"] else "text2"))
            top = cell.adjusted(2, 4, -2, -cell.height() / 2)
            p.drawText(top, QtCore.Qt.AlignCenter, p.fontMetrics().elidedText(c["id"], QtCore.Qt.ElideRight, int(top.width())))
            if c["locked"]:
                p.drawPixmap(int(cell.left() + 4), int(cell.top() + 4), theme.pixmap("lock", "sel", 12))
            p.setPen(theme.color("text"))
            bottom = cell.adjusted(2, cell.height() / 2, -2, -4)
            p.drawText(bottom, QtCore.Qt.AlignCenter, format_length(c["width"]))
        p.end()

    def mousePressEvent(self, event):
        for c, cell in self._cells():
            if cell.contains(event.position()):
                self.lock_toggled.emit(c["id"])
                return
