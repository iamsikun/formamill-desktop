"""The Activity tab: your edits, the assistant's turns and proposals, and external clients' requests in one list,
filterable; a multi-step plan shows its steps with checkboxes; a waiting client request has a Review button."""
from __future__ import annotations

from PySide6 import QtCore, QtWidgets as Qt

from ...desktop_locale import language_code, ui_text
from .. import activity as act
from .widgets import show_all, Segmented, button, clear, key_hint, label


class ActivityView(Qt.QWidget):
    def __init__(self, shell, controller):
        super().__init__(objectName="FMPanel")
        self.shell, self.controller = shell, controller
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        outer = Qt.QVBoxLayout(self)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(6)
        self.filter = Segmented([("all", ""), ("assistant", ""), ("edits", "")], "all")
        self.filter.setObjectName("FMActivityFilter")
        self.filter.changed.connect(lambda f: (setattr(self, "mode", f), self.refresh()))
        self.mode = "all"
        outer.addWidget(self.filter)
        scroll = Qt.QScrollArea()
        scroll.setWidgetResizable(True)
        self.scroll = scroll
        body = Qt.QWidget(objectName="FMPanel")
        body.setSizePolicy(Qt.QSizePolicy.Ignored, Qt.QSizePolicy.Preferred)
        self.rows = Qt.QVBoxLayout(body)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.pending = label("", "hint")
        outer.addWidget(self.pending)
        self.ask = Qt.QPushButton(objectName="FMPaletteField")
        self.ask.clicked.connect(lambda: shell.palette.open(ask=True))
        outer.addWidget(self.ask)
        controller.changed.connect(self.refresh)
        shell.refresh_hooks.append(self.refresh)

    def refresh(self):
        lang = language_code()
        for key in self.filter.buttons:
            self.filter.set_text(key, ui_text(f"act.filter.{key}"))
        self.ask.setText(ui_text("palette.field") + "  " + key_hint("Ctrl+K"))
        clear(self.rows)
        entries = self.controller.log.visible(self.mode)
        if not entries:
            self.rows.addWidget(label(ui_text("act.empty"), "hint", wrap=True))
        for entry in entries[-60:]:
            box = Qt.QFrame(objectName="FMSection")
            lay = Qt.QVBoxLayout(box)
            lay.setContentsMargins(4, 6, 4, 2)
            lay.setSpacing(3)
            head = Qt.QHBoxLayout()
            head.addWidget(label(act.who_label(entry, lang), "section", wrap=True), 1)
            head.addStretch(1)
            head.addWidget(label(act.time_label(entry), "hint"))
            lay.addLayout(head)
            body = label(act.row_text(entry, lang), None, "prop" if entry.kind == "proposal" else None, wrap=True)
            body.setProperty("user_data", act.is_conversation(entry))
            lay.addWidget(body)
            if entry.revision:
                lay.addWidget(label(ui_text("chip.revision", rev=entry.revision[:6]), "hint"))
            self.rows.addWidget(box)
        waiting = [r for r in self.controller.records if r.source == "client" and r.receipt is None
                   and r is not self.controller.current]
        for rec in waiting[-3:]:
            line = Qt.QHBoxLayout()
            line.addWidget(label(ui_text("act.client_waiting", client=rec.client, summary=rec.summary or ""), None, "prop", wrap=True), 1)
            line.addWidget(button(ui_text("act.review"), callback=lambda rec=rec: self._review(rec)))
            self.rows.addLayout(line)
        self.rows.addStretch(1)
        show_all(self.rows)
        pending = sum(1 for r in self.controller.records if r is self.controller.current)
        self.pending.setText(ui_text("act.pending", n=pending, m=len(waiting)) if (pending or waiting) else "")
        # The newest activity is at the end; keep it in view, as a conversation does (after the layout pass).
        QtCore.QTimer.singleShot(0, self._to_newest)
        QtCore.QTimer.singleShot(60, self._to_newest)

    def _to_newest(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _review(self, rec):
        self.controller.current = rec
        self.controller.changed.emit()
