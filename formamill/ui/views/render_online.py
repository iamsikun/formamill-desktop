"""Explicit, one-shot, text-only requests. Desktop photos never leave this process."""
from __future__ import annotations

from queue import Empty, SimpleQueue
import threading

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...agent_providers import ProviderError, ROOM_MODEL, ROOM_SIZES, generate_room
from .render_widgets import photo_font, plain, tr


def _brief(left):
    side = tr("left", "左") if left else tr("right", "右")
    return tr(
        "A quiet gallery with warm limestone walls, a pale matte oak floor and a tall window on the "
        f"{side}. Soft daylight from the {side}. Photoreal architectural photography, straight verticals, "
        "eye level. Empty room for product compositing. Leave the central 80% clear. The rear wall meets "
        "the floor about 78% down the image. No cabinets, furniture, people, text or logos.",
        f"暖色石灰岩墙面，浅橡木哑光地板，{side}侧有落地窗，柔和日光从{side}侧照入。"
        "写实室内摄影，平视，竖线垂直。只画空房间，方便之后合成产品。画面中间八成留空，"
        "墙地交界约在画面从上往下 78% 的位置。不要柜子、家具、人物、文字或标志。",
        f"暖色石灰岩牆面，淺橡木霧面地板，{side}側有落地窗，柔和日光從{side}側照入。"
        "寫實室內攝影，平視，豎線垂直。只畫空房間，方便之後合成產品。畫面中間八成留空，"
        "牆地交界約在畫面從上往下 78% 的位置。不要櫃子、家具、人物、文字或標誌。")


def _run(queue, cancel, prompt, aspect, secret):
    # This worker must not touch Qt objects, the workspace, the image or the CAD host.
    try:
        queue.put((generate_room(prompt, aspect, cancel=cancel, api_key=secret or None), None))
    except ProviderError as exc:
        queue.put((None, exc.code))
    except Exception:
        queue.put((None, "unknown"))


def _error(code):
    if code in {"credential", "authentication"}:
        return tr("Check the OpenAI API key and image model access. You can also use a built-in room.",
                  "请检查 OpenAI API 密钥和生图权限。也可关闭此窗口，使用内置背景。",
                  "請檢查 OpenAI API 金鑰和生圖權限。也可關閉此視窗，使用內建背景。")
    if code == "rate_limit":
        return tr("Check your API quota or try again later.", "请检查 API 额度或稍后再试。", "請檢查 API 額度或稍後再試。")
    if code in {"unsupported", "not_found"}:
        return tr("Check the prompt and access to this image model.", "请检查提示词及生图模型权限。", "請檢查提示詞及生圖模型權限。")
    return tr("No usable image received. Check your connection and API usage before retrying.",
              "未收到可用的图片。请先检查网络和 API 用量，再决定是否重试。",
              "未收到可用的圖片。請先檢查網路和 API 用量，再決定是否重試。")


class RoomRequest(Qt.QDialog):
    generated = QtCore.Signal(QtGui.QImage)

    def __init__(self, parent, aspect, left):
        super().__init__(parent, objectName="FMGenerateRoom")
        self.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.setWindowModality(QtCore.Qt.WindowModal)
        self.setWindowTitle(tr("New AI backdrop", "生成新背景", "產生新背景"))
        self.setPalette(parent.palette())
        self.setFont(photo_font())
        self.aspect = aspect
        self.resize(540, 420)
        box = Qt.QVBoxLayout(self)
        box.setSpacing(12)
        head = plain(tr("Describe the empty room", "描述你想要的空房间", "描述你想要的空房間"))
        head.setProperty("role", "title")
        box.addWidget(head)
        self.prompt = Qt.QPlainTextEdit(_brief(left), objectName="FMRoomPrompt")
        self.prompt.setTabChangesFocus(True)
        box.addWidget(self.prompt, 1)
        box.addWidget(plain(f"OpenAI  ·  {ROOM_MODEL}  ·  {ROOM_SIZES[aspect]}  ·  medium"))
        box.addWidget(plain(tr(
            "This sends the text above and image options to OpenAI. No images or project files are sent. "
            "Your API account is billed separately. Stopping a request may still incur a charge.",
            "只把上面的文字和生图参数发送给 OpenAI，不上传图片和工程文件。"
            "由 API 账户另行计费。发送后即使停止等待也可能计费。",
            "只把上面的文字和生圖參數傳送給 OpenAI，不上傳圖片和工程檔。"
            "由 API 帳戶另行計費。送出後即使停止等待也可能計費。")))
        self.secret = Qt.QLineEdit(objectName="FMRoomKey")
        self.secret.setEchoMode(Qt.QLineEdit.Password)
        self.secret.setPlaceholderText(tr("One-time OpenAI API key · blank uses your saved key",
                                          "本次使用的 OpenAI API 密钥，留空用已配置的密钥",
                                          "本次使用的 OpenAI API 金鑰，留空用已設定的金鑰"))
        box.addWidget(self.secret)
        self.note = plain()
        box.addWidget(self.note)
        actions = Qt.QHBoxLayout()
        self.cancel = Qt.QPushButton(tr("Cancel", "取消"))
        self.cancel.clicked.connect(self.reject)
        self.send = Qt.QPushButton(tr("Send text and generate 1 image (paid)", "发送文字，生成一张（计费）",
                                      "送出文字，產生一張（計費）"), objectName="FMRoomSend")
        self.send.setProperty("primary", True)
        self.send.clicked.connect(self._send)
        for button in (self.cancel, self.send):
            button.setAutoDefault(False)
            button.setMinimumHeight(36)
            actions.addWidget(button)
        box.addLayout(actions)
        self.queue = SimpleQueue()
        self.stop = threading.Event()
        self.timer = QtCore.QTimer(self, interval=120)
        self.timer.timeout.connect(self._poll)
        self.finished.connect(self._close)
        self.destroyed.connect(self.stop.set)

    def _close(self):
        self.timer.stop()
        self.stop.set()
        self.secret.clear()

    def _send(self):
        if self.timer.isActive() or self.stop.is_set():
            return
        text = self.prompt.toPlainText().strip()
        if not 1 <= len(text) <= 2400:
            self.note.setText(tr("Use 1–2400 characters.", "请填写 1 至 2400 个字。", "請填寫 1 至 2400 個字。"))
            return
        secret = self.secret.text().strip()
        self.secret.clear()
        self._busy(True)
        self.note.setText(tr("Generating a backdrop…", "正在生成背景…", "正在產生背景…"))
        self.timer.start()
        threading.Thread(target=_run, args=(self.queue, self.stop, text, self.aspect, secret), daemon=True).start()

    def _busy(self, busy):
        for widget in (self.send, self.secret, self.prompt):
            widget.setEnabled(not busy)
        self.cancel.setText(tr("Stop waiting", "停止等待") if busy else tr("Cancel", "取消"))

    def _poll(self):
        try:
            data, code = self.queue.get_nowait()
        except Empty:
            return
        self.timer.stop()
        if self.stop.is_set():
            return
        image = QtGui.QImage.fromData(data, "PNG") if data else QtGui.QImage()
        if image.isNull():
            self._busy(False)
            self.note.setText(_error(code))
            return
        self.generated.emit(image)
        self.accept()
