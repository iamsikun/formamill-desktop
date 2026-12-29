"""The frame shared by the photo windows that run one worker: a picture area, a settings column, progress and Stop."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...worker import Job
from .render_widgets import photo_font, plain, tr


def section(text):
    label = plain(text)
    label.setProperty("role", "section")
    return label


def slider(low, high, value, moved):
    widget = Qt.QSlider(QtCore.Qt.Horizontal)
    widget.setRange(low, high)
    widget.setValue(value)
    widget.valueChanged.connect(moved)
    return widget


class JobWindow(Qt.QDialog):
    """``args`` for a worker come from ``run``. Every partial file lives in one temporary folder that closes with the window."""

    def __init__(self, parent, executable, heading, name, size=(1120, 700)):
        super().__init__(parent, objectName=name)
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setPalette(parent.palette())
        self.setFont(photo_font())
        self.setWindowTitle(heading + "  ·  Forma Mill")
        room = parent.screen().availableGeometry()
        self.setMinimumSize(720, 464)
        self.resize(min(size[0], room.width() - 56), min(size[1], room.height() - 85))
        self.executable, self.job, self._then, self._count = executable, None, None, 0
        self._temporary = TemporaryDirectory(prefix="FormaMill-photos-", ignore_cleanup_errors=True)
        self.work = Path(self._temporary.name)
        layout = Qt.QHBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(18)
        self.left = Qt.QVBoxLayout()
        layout.addLayout(self.left, 1)
        scroll = Qt.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(Qt.QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        scroll.setFixedWidth(330)
        panel = Qt.QWidget()
        self.side = Qt.QVBoxLayout(panel)
        self.side.setContentsMargins(0, 0, 8, 0)
        self.side.setSpacing(8)
        scroll.setWidget(panel)
        column = Qt.QVBoxLayout()
        column.addWidget(scroll, 1)
        self.actions = Qt.QVBoxLayout()
        column.addLayout(self.actions)
        layout.addLayout(column)
        self.status = plain()
        self.status.setProperty("role", "sub")
        self.stop = Qt.QPushButton(tr("Cancel", "取消"))
        self.stop.clicked.connect(self.cancel)
        self.stop.hide()
        self.bar = Qt.QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.hide()

    def finish_layout(self):
        """Call after the picture area is in place."""
        row = Qt.QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.stop)
        self.left.addLayout(row)
        self.left.addWidget(self.bar)
        self.side.addStretch()
        for button in self.findChildren(Qt.QPushButton):
            button.setAutoDefault(False)

    def button(self, text, action, *, primary=False, name=None):
        widget = Qt.QPushButton(text)
        if name:
            widget.setObjectName(name)
        if primary:
            widget.setProperty("primary", True)
        widget.setMinimumHeight(34)
        widget.setAutoDefault(False)
        widget.clicked.connect(lambda: self.guard(action))
        return widget

    def guard(self, action, *args):
        try:
            return action(*args)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            self.status.setText(str(exc))

    # ------------------------------------------------------------------ the worker
    def run(self, module, first, job, then, busy, *, extra=()):
        """Start ``module`` with an input, a new output folder and a JSON job. ``then(folder)`` gets a complete result."""
        if self.job is not None:
            return
        self._count += 1
        folder, config = self.work / f"out-{self._count}", self.work / f"job-{self._count}.json"
        config.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        self._folder, self._then = folder, then
        self.job = Job(self, self.executable, module, [first, folder, "--job", config, *extra])
        self.job.progress.connect(self._progress)
        self.job.done.connect(self._done)
        self.status.setText(busy)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.stop.show()
        self.working(True)

    def working(self, busy):
        """Enable or disable a window's own controls."""

    def _progress(self, text):
        done, slash, total = text.partition("/")
        if slash and done.isdigit() and total.isdigit():
            self.bar.setRange(0, int(total))
            self.bar.setValue(int(done))

    def _done(self, good, message):
        job, self.job = self.job, None
        self.bar.hide()
        self.stop.hide()
        self.working(False)
        if good:
            self.status.setText("")
            self.guard(self._then, self._folder)
        else:
            shutil.rmtree(self._folder, ignore_errors=True)
            self.status.setText(tr("Canceled", "已取消") if job.stopped else message or
                                tr("The photo worker stopped.", "出图程序意外停止。", "算圖程式意外停止。"))

    def cancel(self):
        if self.job is not None:
            self.job.stop()

    def done(self, code):
        if self.job is not None:
            self.job.done.disconnect(self._done)
            self.job.stop(wait=True)
            self.job = None
        super().done(code)
        self._temporary.cleanup()

    def closeEvent(self, event):
        self.done(0)
        event.accept()


def save_folder(window, caption):
    path = Qt.QFileDialog.getExistingDirectory(window, caption)
    return Path(path) if path else None


def copy_folder(rows, folder, target):
    """Copy a finished ``tour`` folder, checking every file, into a new folder next to ``target``'s name."""
    from .render_session import copy_output
    output, n = target, 2
    while output.exists():
        output, n = target.with_name(f"{target.name} {n}"), n + 1
    for row in rows:
        if row["name"].startswith("tour/"):
            path = output / row["name"][5:]
            path.parent.mkdir(parents=True, exist_ok=True)
            copy_output(folder / row["name"], path, row["sha256"])
    return output


def open_path(path):
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))
