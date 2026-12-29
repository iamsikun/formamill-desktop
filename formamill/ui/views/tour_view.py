"""Around a finished tour: what to check before sending it, showing it on a phone, and reading what a customer sent back."""
from __future__ import annotations

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code
from ...domain import DesignError
from ...render import offer
from ...render.labels import LABELS
from .render_jobs import section
from .render_widgets import photo_font, plain, tr

FILTER = "FormaMill (*.fmchoice.json *.json)"


def issue_text(row):
    """One thing to look at before the file goes to a customer."""
    n, detail = row.get("place"), row.get("detail", "")
    return {
        "blocked": lambda: tr(f"Place {n}: something stands close to the viewer.", f"位置 {n}：眼前有物体遮挡。", f"位置 {n}：眼前有物體遮擋。"),
        "moved": lambda: tr(f"Place {n}: moved {detail} to free floor.", f"位置 {n}：已移动 {detail} 到可站立处。", f"位置 {n}：已移動 {detail} 到可站立處。"),
        "dark": lambda: tr(f"Place {n}: the picture is dark.", f"位置 {n}：画面偏暗。", f"位置 {n}：畫面偏暗。"),
        "bright": lambda: tr(f"Place {n}: much of the picture is white.", f"位置 {n}：画面过亮。", f"位置 {n}：畫面過亮。"),
        "unseen": lambda: tr(f"No place shows {detail}.", f"没有位置能看到 {detail}。", f"沒有位置能看到 {detail}。"),
        "number": lambda: tr(f"Place {n}: the design does not confirm “{detail}”.", f"位置 {n}：设计中没有“{detail}”的依据。",
                             f"位置 {n}：設計中沒有「{detail}」的依據。"),
    }[row["code"]]()


def describe_tour(found):
    """What a customer can do and read, then what to check."""
    comma = ", " if language_code() == "en" else "、"
    rows = [tr(f"Places: {len(found['places'])}.", f"位置 {len(found['places'])} 个。", f"位置 {len(found['places'])} 個。") + " "
            + comma.join(p["name"] for p in found["places"])]
    if not found["walk"]:
        rows.append(tr("This computer has no graphics chip for the walk, so the file shows photos only.",
                       "本机没有可用显卡，因此文件只含照片，不能走动。", "本機沒有可用顯示卡，因此檔案只含照片，不能走動。"))
    if found["finishes"]:
        names = comma.join(found["finishes"])
        rows.append(tr(f"The customer can change: {names}.", f"客户可更换：{names}。", f"客戶可更換：{names}。"))
    rows.append(tr("It contains part names and sizes.", "包含板件名称与尺寸。", "包含板件名稱與尺寸。") if found["names"] else
                tr("No part names or sizes.", "不含板件名称与尺寸。", "不含板件名稱與尺寸。"))
    rows.append(found["note"] or tr("No price.", "不含价格。", "不含價格。"))
    if found["issues"]:
        rows += ["", tr("Check before sending:", "发送前请检查：", "傳送前請檢查："), *("•  " + issue_text(r) for r in found["issues"][:8])]
    return "\n".join(rows)


def cover(folder, label):
    picture = QtGui.QPixmap(str(folder / "cover.jpg"))
    if not picture.isNull():
        ratio = label.devicePixelRatioF()
        picture = picture.scaled(label.size() * ratio, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        label.setPixmap(picture)


def symbol(text, size=232):
    from ...qr import matrix
    rows = matrix(text)
    n, step = len(rows), max(2, size // len(rows))
    image = QtGui.QImage(n, n, QtGui.QImage.Format_RGB32)
    for y, row in enumerate(rows):
        for x, cell in enumerate(row):
            image.setPixel(x, y, 0xFF000000 if cell == "1" else 0xFFFFFFFF)
    return QtGui.QPixmap.fromImage(image.scaled(n * step, n * step))


class ReplyList(Qt.QWidget):
    """Finishes and notes from a customer. They are words to read. A button turns one into a proposal or a question."""

    def __init__(self, propose=None, ask=None):
        super().__init__(objectName="FMReply")
        self.propose, self.ask = propose, ask
        self.rows = Qt.QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(8)

    def add(self, found, old=False):
        if found["picks"]:
            self.rows.addWidget(section(tr("Chosen finishes", "选择的饰面", "選擇的飾面")))
            self.rows.addWidget(plain("\n".join(f"{self._word(a)}:  {self._word(b)}" for a, b in found["picks"])))
            if found["commands"] and self.propose:
                self._button(tr("Open as a proposal", "作为提案打开", "作為提案開啟"), lambda: self.propose(found["commands"]))
        if found["notes"]:
            self.rows.addWidget(section(tr("Notes", "备注", "備註")))
            for row in found["notes"]:
                self.say(row["text"])
        if old:
            self.rows.addWidget(plain(tr("The design changed after they saw it.", "客户查看后工程有变更。", "客戶查看後工程有變更。")))

    @staticmethod
    def _word(name):
        """Our own finish and surface IDs in the user's language. A SketchUp file sends plain words already."""
        return tr(*LABELS[name]) if name in LABELS else name

    def say(self, text):
        self.rows.addWidget(plain("“" + text + "”"))
        if self.ask:
            self._button(tr("Copy for your AI client", "复制给 AI 客户端", "複製給 AI 用戶端"), lambda: self.ask(text))

    def _button(self, text, action):
        button = Qt.QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        self.rows.addWidget(button, 0, QtCore.Qt.AlignLeft)


def _window(parent, heading, name, size):
    window = Qt.QDialog(parent, objectName=name)
    window.setAttribute(QtCore.Qt.WA_DeleteOnClose)
    window.setFont(photo_font())
    window.setWindowTitle(heading + "  ·  Forma Mill")
    window.resize(*size)
    return window


def _scroll(widget):
    area, inner = Qt.QScrollArea(), Qt.QWidget()
    area.setWidgetResizable(True)
    area.setFrameShape(Qt.QFrame.NoFrame)
    column = Qt.QVBoxLayout(inner)
    column.setContentsMargins(0, 0, 8, 0)
    column.addWidget(widget)
    column.addStretch()
    area.setWidget(inner)
    return area


def show_reply(parent, found, *, old=False, propose=None, ask=None):
    window = _window(parent, tr("Customer's reply", "客户的回复", "客戶的回覆"), "FMReplyWindow", (460, 420))
    rows = ReplyList(propose, ask)
    rows.add(found, old)
    Qt.QVBoxLayout(window).addWidget(_scroll(rows))
    window.show()
    return window


class PhoneWindow(Qt.QDialog):
    """While this window is open, a phone on the same network can open the tour and send words back."""
    received = QtCore.Signal(str, object)

    def __init__(self, parent, folder, read, *, propose=None, ask=None):
        super().__init__(parent, objectName="FMPhone")
        from ...render.tour.live import Live
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setFont(photo_font())
        self.setWindowTitle(tr("Show on a phone", "在手机上查看", "在手機上查看") + "  ·  Forma Mill")
        self.resize(640, 440)
        self.read = read
        self.received.connect(self._received)            # queued, because the server has threads of its own
        self.live = Live(folder, self.received.emit)
        layout, left = Qt.QHBoxLayout(self), Qt.QVBoxLayout()
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(18)
        code = Qt.QLabel(alignment=QtCore.Qt.AlignCenter)
        code.setPixmap(symbol(self.live.url))
        code.setAccessibleName(tr("QR code with the address of the tour", "漫游网址二维码", "漫遊網址二維碼"))
        left.addWidget(code)
        self.address = Qt.QLineEdit(self.live.url)
        self.address.setReadOnly(True)
        self.address.setAccessibleName(tr("Address", "网址", "網址"))
        left.addWidget(self.address)
        left.addWidget(plain(tr("Scan with a phone on the same Wi-Fi. The tour stays on this network, and the address stops working when you close "
                                "this window. If the phone cannot connect, allow FormaMill in the firewall.",
                                "请用同一 Wi-Fi 下的手机扫码。内容不会离开本地网络，关闭此窗口后网址即失效。若无法连接，请在防火墙中允许 FormaMill。",
                                "請用同一 Wi-Fi 下的手機掃碼。內容不會離開本地網路，關閉此視窗後網址即失效。若無法連線，請在防火牆中允許 FormaMill。")))
        left.addStretch()
        layout.addLayout(left)
        self.rows = ReplyList(propose, ask)
        self.empty = plain(tr("What the customer sends appears here. Nothing changes until you decide.",
                              "客户发来的内容会显示在这里。在您决定之前不会有任何更改。", "客戶傳來的內容會顯示在這裡。在您決定之前不會有任何更改。"))
        self.rows.rows.addWidget(self.empty)
        layout.addWidget(_scroll(self.rows), 1)

    def _received(self, kind, data):
        self.empty.hide()
        if kind == "say":
            if text := offer.words(data):
                self.rows.say(text)
            return
        try:
            self.rows.add(*self.read(data))
        except DesignError as exc:
            self.rows.rows.addWidget(plain(str(exc)))

    def done(self, code):
        self.live.close()
        super().done(code)

    def closeEvent(self, event):
        self.done(0)
        event.accept()
