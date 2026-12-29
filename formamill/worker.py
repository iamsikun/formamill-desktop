"""How FormaMill starts its worker processes: no secrets in the environment, and only its own Python packages."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6 import QtCore

from .agent_credentials import secret_names

PACKAGE = Path(__file__).resolve().parents[1]


def environment():
    env = QtCore.QProcessEnvironment.systemEnvironment()
    for key in ("PYTHONHOME", "PYTHONPATH", *secret_names(env.keys())):
        env.remove(key)
    if site := os.environ.get("FORMAMILL_SITE"):
        env.insert("PYTHONPATH", site + os.pathsep + str(PACKAGE))
    env.insert("PYTHONIOENCODING", "utf-8")
    return env


class Job(QtCore.QObject):
    """One worker for a window. It reports lines as they are printed: ``progress``, ``file`` and ``error``."""
    progress = QtCore.Signal(str)
    file = QtCore.Signal(str)
    done = QtCore.Signal(bool, str)

    def __init__(self, parent, executable, module, args):
        super().__init__(parent)
        self.log, self.error, self.stopped, self._rest = [], "", False, b""
        self.process = QtCore.QProcess(self)
        self.process.setWorkingDirectory(str(PACKAGE))
        self.process.setProcessEnvironment(environment())
        self.process.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._finish)
        self.process.errorOccurred.connect(
            lambda e: self._finish(1) if e == QtCore.QProcess.ProcessError.FailedToStart else None)
        self.process.start(str(executable), ["-m", module, *map(str, args)])

    def _read(self):
        *lines, self._rest = (self._rest + bytes(self.process.readAllStandardOutput())).split(b"\n")
        for raw in lines:
            line = raw.decode("utf-8", errors="replace").strip()
            kind, _, text = line.partition(" ")
            if kind == "progress":
                self.progress.emit(text)
            elif kind == "file":
                self.file.emit(text)
            elif kind == "error":
                self.error = text
            elif line:
                self.log = [*self.log[-60:], line]

    def _finish(self, code, _status=None):
        if self.process is None:
            return
        self._rest += b"\n"
        self._read()
        process, self.process = self.process, None
        process.deleteLater()
        good = code == 0 and not self.stopped
        self.done.emit(good, "" if good or self.stopped else self.error or "\n".join(self.log[-3:]))

    def stop(self, wait=False):
        """Kill the worker. ``wait`` holds until its files are closed, so Windows can delete the folder."""
        if self.process is not None:
            self.stopped = True
            process = self.process
            process.kill()
            if wait:
                process.waitForFinished(4000)
