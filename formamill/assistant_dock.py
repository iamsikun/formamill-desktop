"""The bilingual operator surface for model requests and trusted confirmations."""
from base64 import b64encode
import json
from pathlib import Path
from threading import Event
from uuid import uuid4

import FreeCAD as App
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from .agent_bridge import Bridge
from .agent_desktop import DocumentObserver, MainQueue, create_service
from .agent_providers import (PROVIDER_DEFAULTS, ImageInput, Provider, ProviderConfig, clear_api_key, load_config,
                              save_config, set_api_key)
from .agent_service import DRAFTS, LOCAL, ApprovalCards, ToolError
from .desktop_locale import chinese, local
from .design_agent import Conversation, Limits, measurements, run_turn
from .domain import DesignError
from .ui.tokens import COLORS

TOOL_ERRORS = {
    "STALE_DOCUMENT": "工程已变更，请重新读取并预览。",
    "GEOMETRY_DIVERGED": "原生几何与工程数据不一致。请检查工程。",
    "APPROVAL_REQUIRED": "请在设计助手中审阅并批准。",
    "HISTORY_CONFLICT": "此操作之后还有其他编辑。请先审阅后续编辑。",
    "NO_HISTORY": "没有可用的撤销或重做。",
}


class Task(QtCore.QThread):
    completed = QtCore.Signal(object, str)

    def __init__(self, parent, call):
        super().__init__(parent)
        self.call, self.cancellation = call, Event()

    def run(self):
        try:
            result = self.call(self.cancellation)
            if not self.cancellation.is_set():
                self.completed.emit(result, "")
        except Exception as exc:
            if not self.cancellation.is_set():
                self.completed.emit(None, str(exc))


def _value(result):
    if not result["ok"]:
        err = result["error"]
        raise ToolError(err["code"], local(err["message"], TOOL_ERRORS.get(err["code"], err["message"])), err["retryable"])
    return result["data"]


class AssistantDock(Qt.QDockWidget):

    def _reveal(self):
        """Show the dock for a new preview or request, in engineering mode only: in the FormaMill window the review
        card and Activity show them, and this dock stays hidden."""
        try:
            from .ui.views.shell import engineering_mode
            if not engineering_mode():
                return
        except Exception:
            pass
        self.show()
        self.raise_()

    def __init__(self, parent, actions):
        super().__init__(parent)
        self.actions = actions
        self.setObjectName("FormaMillDesignAssistant")
        self.service, self.profile = create_service(parent, actions)
        self.service.on_preview = self.show_proposal
        self.service.on_authorize = self.show_action
        self.queue = MainQueue(self.service, self)
        self.observer = DocumentObserver(self.service, actions.portable, self._document_closed)
        App.addDocumentObserver(self.observer)
        self.bridge = None
        self.pairings = {}
        self.task = None
        self.active_lifecycle = True
        # One visible approval card at a time; later requests wait instead of replacing it.
        self.cards = ApprovalCards()
        self.last_commit = None
        self.conversation = Conversation(self.profile / "sessions", "desktop")
        self.config = None
        self.attachment = None
        self.last_output = None
        try:
            self.limits = Limits(**json.loads((self.profile / "limits.json").read_text(encoding="utf-8")))
        except (OSError, TypeError, ValueError):
            self.limits = Limits()

        content = Qt.QWidget(self)
        layout = Qt.QVBoxLayout(content)
        self.context = Qt.QLabel()
        self.context.setWordWrap(True)
        layout.addWidget(self.context)
        self.destination = Qt.QLabel()
        self.destination.setWordWrap(True)
        layout.addWidget(self.destination)
        self.transcript = Qt.QPlainTextEdit(readOnly=True)
        self.transcript.setObjectName("FormaMillAssistantTranscript")
        for row in self.conversation.rows[-20:]:
            if row["kind"] in {"user", "answer", "clarify"} and row.get("text"):
                self.transcript.appendPlainText(row["text"])
        layout.addWidget(self.transcript, 2)
        self.card = Qt.QPlainTextEdit(readOnly=True)
        self.card.setObjectName("FormaMillAssistantCard")
        self.card.setMaximumHeight(160)
        self.card.hide()
        layout.addWidget(self.card)
        self.view = Qt.QGraphicsView(Qt.QGraphicsScene(self))
        self.view.setMaximumHeight(155)
        self.view.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.hide()
        layout.addWidget(self.view)
        self.input = Qt.QPlainTextEdit()
        self.input.setObjectName("FormaMillAssistantInput")
        self.input.setMaximumHeight(90)
        layout.addWidget(self.input)
        self.buttons = {}
        for group in (
            (("send", self.send), ("stop", self.stop), ("settings", self.settings)),
            (("attach", self.attach), ("output", self.open_output)),
            (("apply", self.apply), ("discard", self.discard), ("undo", lambda: self.history("undo")), ("redo", lambda: self.history("redo"))),
            (("connect", self.connect_dialog), ("disconnect", self.disconnect_all)),
        ):
            line = Qt.QHBoxLayout()
            layout.addLayout(line)
            for name, handler in group:
                button = self.buttons[name] = Qt.QPushButton()
                button.setObjectName("FormaMillAssistant_" + name)
                button.clicked.connect(lambda _=False, handler=handler: self.guard(handler))
                line.addWidget(button)
        self.setWidget(content)
        self.resize(440, 660)
        self.timer = QtCore.QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh_context)
        self.timer.start()
        self.retranslate()
        self.refresh_context()

    def retranslate(self):
        self.setWindowTitle(local("Design Assistant", "设计助手"))
        self.input.setPlaceholderText(local("Describe what you want to do…", "描述您想做的修改…"))
        for key, en, zh in (
            ("send", "Send", "发送"), ("stop", "Cancel", "取消"), ("settings", "Model settings", "模型设置"),
            ("attach", "Attach image", "附加图片"), ("output", "Open output folder", "打开输出目录"),
            ("apply", "Apply / Approve", "应用 / 批准"), ("discard", "Discard", "丢弃"),
            ("undo", "Undo", "撤销"), ("redo", "Redo", "重做"), ("connect", "Connect AI assistant", "连接 AI 助手"),
            ("disconnect", "Disconnect clients", "断开连接"),
        ):
            self.buttons[key].setText(local(en, zh))

    def guard(self, operation):
        try:
            operation()
        except (DesignError, OSError, ValueError, RuntimeError) as exc:
            self.say(str(exc))

    def say(self, text):
        if text:
            self.transcript.appendPlainText(text)

    def _config(self):
        return self.config or load_config()

    def refresh_context(self):
        if not self.isVisible():
            return
        try:
            binding, selection = self.snapshot()
            summary = _value(self.service.invoke("summary", {"document": binding["document"]}))
            chosen = ", ".join(selection["instances"]) or local("no selection", "未选中对象")
            self.context.setText(f"{summary['label']} · {chosen}")
        except (ValueError, AttributeError):
            self.context.setText(local("Open a FormaMill project to start.", "打开 FormaMill 工程后开始。"))
        try:
            cfg = self._config()
            mode = local("Cloud", "云端") if cfg.cloud else local("Local", "本地")
            self.destination.setText(f"{mode}: {cfg.kind} / {cfg.model}  ·  {local('Clients', '已连接客户端')}: {len(self.pairings)}")
        except DesignError:
            self.destination.setText(local("Set up a model to continue.", "请先配置模型。"))
        output = self.service.outputs.tasks.get(self.last_output)
        self.buttons["stop"].setEnabled(self.task is not None or bool(output and output["state"] == "running"))
        self.buttons["output"].setEnabled(bool(output and output["state"] == "ready"))
        if output:
            public = self.service.outputs.public(output)
            state = (public["state"], public["stale"])
            if state != getattr(self, "_output_state", None):
                self._output_state = state
                stale = local(" (older revision)", "（旧修订）") if public["stale"] else ""
                self.say(local("Output: ", "输出：") + public["state"] + stale)
        self.buttons["send"].setEnabled(self.task is None)
        card = self.cards.current
        if card is not None and card.kind == "proposal" and card.value["proposal"] not in self.service.proposals:
            # The request under review was withdrawn or expired. Say so instead of silently swapping it.
            self.say(local("The change under review is no longer available.", "正在审阅的修改已失效。"))
            self._clear_card()
            return
        self.buttons["apply"].setEnabled(card is not None)
        self.buttons["discard"].setEnabled(card is not None)
        self.buttons["disconnect"].setEnabled(bool(self.pairings))

    def snapshot(self):
        native = self.service.host.active()
        if native is None:
            raise DesignError(local("Open a project first.", "请先打开工程。"))
        binding = self.service.bind(native)
        return binding, self.service.host.selection(native)

    def _start(self, call, finish):
        if self.task is not None:
            raise DesignError(local("Wait for the active request or cancel it.", "请等待当前请求，或取消后重试。"))
        task = Task(self.parentWidget(), call)
        self.task = task

        def done(result, error):
            if self.active_lifecycle and not task.cancellation.is_set():
                if error:
                    self.say(error)
                    self.conversation.append("error", text=error)
                else:
                    self.guard(lambda: finish(result))

        def cleanup():
            if self.task is task:
                self.task = None
                if self.active_lifecycle:
                    self.refresh_context()
            task.deleteLater()

        task.completed.connect(done)
        task.finished.connect(cleanup)
        task.start()
        self.refresh_context()

    def attach(self):
        if self.attachment:
            self.attachment = None
            self.buttons["attach"].setText(local("Attach image", "附加图片"))
            return
        filename, _ = Qt.QFileDialog.getOpenFileName(self, local("Attach a design reference", "附加设计参考图"),
                                                     "", "Images (*.png *.jpg *.jpeg *.webp *.gif)")
        if not filename:
            return
        file = Path(filename)
        media = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                 ".webp": "image/webp", ".gif": "image/gif"}.get(file.suffix.lower())
        with file.open("rb") as stream:
            self.attachment = ImageInput(media, stream.read(5 * 1024 * 1024 + 1))
        self.buttons["attach"].setText(local("Remove image", "移除图片"))

    def open_output(self):
        if self.last_output:
            folder = self.service.outputs.folder / self.last_output
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or len(text) > 4000:
            raise DesignError(local("Enter a request of up to 4000 characters.", "请输入不超过 4000 字的请求。"))
        intent = text.casefold().strip(" .。!")
        if intent in {"new project", "new blank project", "新建工程", "新建空白工程"}:
            self.input.clear()
            self.actions.new()
            return
        binding, selection = self.snapshot()
        previous = self.conversation.clarification(binding, selection)
        turns = [*previous, text]
        self.input.clear()
        images = (self.attachment,) if self.attachment else ()
        self.attachment = None
        self.buttons["attach"].setText(local("Attach image", "附加图片"))
        self.say(local("You: ", "您：") + text)
        self.conversation.append("user", text=text, binding=binding)
        if intent in {"undo", "undo last change", "撤销", "撤销最近修改", "撤销上次修改"}:
            self.history("undo")
            return
        if intent in {"redo", "redo last change", "重做", "重做最近修改"}:
            self.history("redo")
            return
        actions = {
            "render": {"render", "render this design", "render current design", "渲染", "渲染当前工程"},
            "export_job": {"export reference job", "export the reference job", "导出参考工单"},
            "save": {"save project", "保存工程"},
            "quote": {"quote", "estimate a quote", "报价", "估算报价"},
        }
        action = next((key for key, phrases in actions.items() if intent in phrases), None)
        if action == "quote":
            quote = _value(self.service.invoke("quote", {"document": binding["document"]}))["quotation"]
            self.say(local("Draft quotation (PHP): ", "草稿报价（PHP）：") + json.dumps(
                {k: v for k, v in quote.items() if k != "lines"}, ensure_ascii=False))
            return
        if action:
            self.show_action(LOCAL, action, binding)
            return
        summary = _value(self.service.invoke("summary", {"document": binding["document"]}))
        review = _value(self.service.invoke("review", {"document": binding["document"]}))
        native = self.service.host.active()
        p = self.service.host.read(native)
        neighbors = {iid: {direction: self.service._candidates(p, direction, iid, selection)
                           for direction in ("left", "right")} for iid in p["instances"]}
        context = {"summary": summary, "selection": selection, "review": review, "neighbors": neighbors}
        cfg, language = self._config(), "zh" if chinese() else "en"

        def finish(result):
            plan, evidence = result
            # Discard a network response whose context changed in the meantime.
            current_binding, current_selection = self.snapshot()
            if current_binding != binding or current_selection != selection:
                raise DesignError(local("The project or selection changed. Send the request again.", "工程或选中对象已变更，请重新发送。"))
            self.say(plan["message"])
            log = {"text": plan["message"], "binding": binding, "selection": selection,
                   "user_turns": turns, "evidence": evidence}
            if plan["status"] == "render":
                self.show_action(LOCAL, "render", {**binding, "settings": plan["settings"]})
            if plan["status"] == "propose":
                proposal = self.service.preview_local(binding, plan["commands"], measurements=measurements(turns), turns=turns)
                log.update(proposal=proposal["proposal"], measurements=proposal["change"]["measurements"])
            self.conversation.append(plan["status"], **log)

        def plan(cancel):
            from .design_agent import quick_plan
            quick = quick_plan(context, turns, language) if not images else None
            if quick is not None:
                return quick, {"path": "built_in"}
            return run_turn(Provider(cfg), context, turns, language=language, cancel=cancel, allow_shortcuts=False, limits=self.limits, images=images)

        self._start(plan, finish)

    def stop(self):
        if self.task is not None:
            self.task.cancellation.set()
            self.say(local("Request canceled.", "请求已取消。"))
        elif self.last_output:
            _value(self.service.invoke("cancel", {"operation": self.last_output}))

    def _source(self, owner):
        return local("FormaMill chat", "FormaMill 对话") if owner == LOCAL else local(
            f"external assistant {owner[:8]}", f"外部助手 {owner[:8]}")

    def show_proposal(self, owner, proposal):
        _, shown = self.cards.offer("proposal", owner, proposal)
        if not shown:
            self.say(local(f"Another change from {self._source(owner)} is waiting until you finish the current review.",
                           f"来自{self._source(owner)}的另一项修改正在等待，请先完成当前审阅。"))
            self.refresh_context()
            return None
        return self._render(self.cards.current)

    def _render(self, card):
        if card is None:
            self.card.hide()
            self.view.hide()
            return None
        if card.kind == "action":
            return self._render_action(card)
        owner, proposal = card.owner, card.value
        lines = [local("Review the change", "审阅修改") + f" ({self._source(owner)})",
                 local("Objects: ", "对象：") + ", ".join(proposal["change"]["instances"])]
        if proposal.get("high_risk"):
            lines.insert(1, local("HIGH RISK: changes the manufacturing scope. Apply asks for a second confirmation.",
                                  "高风险：将修改制造范围。应用时需要再次确认。"))
        for row in proposal["change"]["fields"]:
            parts, before, after = row["field"], row["before"], row["after"]
            labels = {"width": ("Width", "宽度"), "depth": ("Depth", "深度"), "height": ("Height", "高度"),
                      "thickness": ("Board thickness", "板厚"), "doors": ("Doors", "门"),
                      "drawers": ("Drawers", "抽屉"), "origin": ("Position", "位置")}
            label = labels.get(parts[-1])
            field = " · ".join([parts[-2], local(*label)]) if label and len(parts) > 1 else "/".join(parts)
            length = row["field"][-1] in {"width", "depth", "height", "thickness", "back", "toe", "gap"} or "shelves" in row["field"]
            def display(v):
                if length and type(v) is int:
                    return f"{v / 1000:g} mm"
                return json.dumps(v, ensure_ascii=False)
            lines.append(f"{field}: {display(before)} → {display(after)}")
        for key, en, zh in (("added", "New issues", "新增问题"), ("worsened", "Worsened issues", "恶化问题"),
                            ("existing", "Existing issues", "已有问题"), ("resolved", "Resolved issues", "已解决问题")):
            if issues := proposal["change"]["issues"][key]:
                lines.append(local(en, zh) + ": " + ", ".join(r["code"] + " / " + r["subject"] for r in issues))
        if not proposal["can_apply"]:
            lines.append(local("This preview cannot be applied.", "此预览无法应用。"))
        self.card.setPlainText("\n".join(lines))
        self.card.show()
        self._draw(proposal["preview_geometry"])
        self._reveal()
        self.refresh_context()
        if not proposal["preview_geometry"]:
            return None
        bitmap = QtGui.QImage(480, 320, QtGui.QImage.Format.Format_RGB32)
        bitmap.fill(QtGui.QColor(COLORS["light"]["panel"]))
        painter = QtGui.QPainter(bitmap)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.view.scene().render(painter, QtCore.QRectF(16, 16, 448, 288))
        painter.end()
        buf = QtCore.QBuffer()
        buf.open(QtCore.QIODevice.OpenModeFlag.WriteOnly)
        bitmap.save(buf, "PNG")
        return {"mime_type": "image/png", "data": b64encode(bytes(buf.data())).decode("ascii")}

    def _draw(self, rows):
        scene = self.view.scene()
        scene.clear()
        for row in rows[:300]:
            corners = []
            for i in range(8):
                x, y, z = [o + sum(row["finished"][k] * v for k, v in enumerate(column) if i & (1 << k))
                           for o, column in zip(row["origin"], zip(*row["axes"]))]
                corners.append((x / 1000 + y / 2000, -z / 1000 - y / 3000))
            pen = QtGui.QPen(QtGui.QColor(COLORS["light"]["prop"]))
            pen.setCosmetic(True)
            for i, (x, y) in enumerate(corners):
                for k in (1, 2, 4):
                    if not i & k:
                        xx, yy = corners[i | k]
                        scene.addLine(x, y, xx, yy, pen)
        self.view.setVisible(bool(rows))
        if rows:
            rect = scene.itemsBoundingRect().adjusted(-20, -20, 20, 20)
            scene.setSceneRect(rect)
            self.view.fitInView(rect, QtCore.Qt.AspectRatioMode.KeepAspectRatio)

    def show_action(self, owner, action, args):
        _, shown = self.cards.offer("action", owner, [action, args])
        if not shown:
            self.say(local(f"Another request from {self._source(owner)} is waiting until you finish the current review.",
                           f"来自{self._source(owner)}的另一项请求正在等待，请先完成当前审阅。"))
            self.refresh_context()
            return
        self._render(self.cards.current)

    def _render_action(self, card):
        owner, (action, args) = card.owner, card.value
        labels = {"undo": ("Undo last edit", "撤销最近编辑"), "redo": ("Redo last edit", "重做最近编辑"),
                  "export_job": ("Export reference job", "导出参考工单"), "render": ("Render design", "渲染工程"),
                  "save": ("Save project", "保存工程"),
                  "look": (f"Draw up to {args.get('drafts', DRAFTS)} small pictures", f"绘制最多 {args.get('drafts', DRAFTS)} 张小图")}
        en, zh = labels.get(action, (action, action))
        prefix = local("Confirm: ", "确认：") if owner == LOCAL else local("External assistant requests: ", "外部助手请求：")
        detail = ""
        if action == "render":
            from .render import describe
            detail = "\n" + describe(args.get("settings"), chinese())
        self.card.setPlainText(prefix + local(en, zh) + detail)
        self.card.show()
        self.view.hide()
        self._reveal()
        self.refresh_context()

    def apply(self):
        current = self.cards.current
        if current is None:
            return
        # Apply exactly the snapshot taken when this card was shown, never a later request.
        card = self.cards.take(current.snapshot)
        kind, owner, value = card.kind, card.owner, card.value
        if kind == "action":
            if owner == LOCAL:
                result = _value(self.service.invoke(*value))
                self.conversation.append("receipt", data=result)
                if operation := result.get("operation"):
                    self.last_output = operation
                    self._output_state = None
                else:
                    self.say(json.dumps(result, ensure_ascii=False))
            else:
                self.service.authorize_action(owner, *value)
                self.say(local("Approved. The external assistant can retry this action.", "已批准，外部助手现在可以重试。"))
        else:
            if not value["can_apply"]:
                raise DesignError(local("Resolve the issues shown in the preview first.", "请先处理预览中显示的问题。"))
            pid = value["proposal"]
            risky = bool(value.get("high_risk"))
            if risky and Qt.QMessageBox.question(
                    self, local("Manufacturing scope", "制造范围"),
                    local("This change alters which cabinets are released for manufacture. Apply it?",
                          "此修改将改变投产的柜体范围。确定应用吗？")) != Qt.QMessageBox.StandardButton.Yes:
                return
            self.service.approve(pid, expected_digest=value["digest"], confirm_high_risk=risky)
            if owner == LOCAL:
                key = uuid4().hex
                receipt = _value(self.service.invoke("commit", {"proposal": pid, "idempotency_key": key}))
                self.last_commit = receipt if receipt["application"] == "applied" else None
                self.conversation.append("receipt", data=receipt, confirmed_measurements=(
                    value["change"]["measurements"] if receipt["application"] == "applied" else []))
                if receipt["application"] == "applied":
                    self.say(local("Change applied.", "修改已应用。"))
                else:
                    self.say(local("The result is unknown. Check the operation before retrying.", "执行结果未知，请先核对操作。"))
                if receipt["autosave"] == "failed":
                    self.say(local("Autosave failed. Save the project again; the edit is already applied.",
                                   "自动保存失败。请重新保存工程，修改已经应用。"))
            else:
                self.say(local("Approved. The external assistant can apply this preview.", "已批准，外部助手现在可以提交。"))
        self._clear_card()

    def _clear_card(self):
        """Close the visible card, then show the next waiting request, if any."""
        self.card.hide()
        self.view.hide()
        while (card := self.cards.advance()) is not None:
            if card.kind != "proposal" or card.value["proposal"] in self.service.proposals:
                self._render(card)
                break
        self.refresh_context()

    def discard(self):
        card = self.cards.current
        if card is not None and card.kind == "proposal":
            self.service.invoke("discard", {"proposal": card.value["proposal"]}, card.owner)
        self._clear_card()

    def history(self, action):
        binding, _ = self.snapshot()
        result = _value(self.service.invoke(action, binding))
        self.conversation.append("history", data=result)
        self.say(local("Undo complete." if action == "undo" else "Redo complete.",
                       "已撤销。" if action == "undo" else "已重做。"))
        self._clear_card()

    def settings(self):
        try:
            cfg = self._config()
        except DesignError:
            cfg = ProviderConfig()
        dialog = Qt.QDialog(self)
        dialog.setWindowTitle(local("Model connection", "模型连接"))
        form = Qt.QFormLayout(dialog)
        providers = Qt.QComboBox()
        providers.addItems(list(PROVIDER_DEFAULTS))
        providers.setCurrentText(cfg.kind)
        endpoint = Qt.QLineEdit(cfg.endpoint)
        model = Qt.QComboBox(editable=True)
        model.addItem(cfg.model)
        mode = Qt.QComboBox()
        mode.addItems(["json", "tools", "text"])
        mode.setCurrentText(cfg.mode)
        key = Qt.QLineEdit()
        key.setEchoMode(Qt.QLineEdit.EchoMode.Password)
        key.setPlaceholderText(local("Leave blank to reuse stored key", "留空以复用已存储的密钥"))
        lan = Qt.QCheckBox(local("Allow private network endpoint", "允许访问私有网络端点"), checked=cfg.allow_lan)
        stream = Qt.QCheckBox(local("Stream model responses", "流式接收模型响应"), checked=cfg.stream)
        status = Qt.QLabel()
        status.setWordWrap(True)
        status.setMinimumWidth(420)
        test = Qt.QPushButton(local("Test and list models", "测试并列出模型"))
        forget = Qt.QPushButton(local("Remove stored API key", "移除已存储的 API 密钥"))
        for en, zh, widget in (("Provider", "提供方", providers), ("Endpoint", "端点", endpoint), ("Model ID", "模型 ID", model),
                               ("Planning mode", "规划模式", mode), ("API key", "API 密钥", key)):
            form.addRow(local(en, zh), widget)
        for widget in (lan, stream, test, forget, status):
            form.addRow(widget)
        providers.currentTextChanged.connect(lambda kind: endpoint.setText(PROVIDER_DEFAULTS[kind]))
        buttons = Qt.QDialogButtonBox(Qt.QDialogButtonBox.StandardButton.Save | Qt.QDialogButtonBox.StandardButton.Cancel)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        def collect():
            return ProviderConfig(providers.currentText(), endpoint.text().strip(), model.currentText().strip(),
                                  mode.currentText(), stream.isChecked(), lan.isChecked())

        def save_settings():
            try:
                configured = collect()
                if key.text().strip():
                    set_api_key(configured, key.text().strip())
                save_config(configured)
                self.config = configured
                dialog.accept()
            except (DesignError, OSError) as exc:
                status.setText(str(exc))

        def probe():
            try:
                configured = collect()
                secret = key.text().strip() or None
                status.setText(local("Testing with synthetic data…", "正在使用合成数据测试…"))

                def show(result):
                    if not dialog.isVisible():
                        return
                    current = model.currentText()
                    found = result.get("models")
                    if isinstance(found, list):
                        model.addItems([item for item in found if isinstance(item, str)])
                        model.setCurrentText(current)
                    status.setText(json.dumps(result, ensure_ascii=False, default=str)[:2200])

                self._start(lambda cancel: Provider(configured, api_key=secret).diagnose(cancel=cancel), show)
            except (DesignError, OSError) as exc:
                status.setText(str(exc))

        test.clicked.connect(probe)
        forget.clicked.connect(lambda: self.guard(lambda: clear_api_key(collect())))
        buttons.accepted.connect(save_settings)
        form.addRow(Qt.QLabel(local("A cloud provider receives the project context when you send a message.",
                                    "使用云端模型发送消息时，工程上下文将发送给该提供方。")))
        dialog.exec()
        self.refresh_context()

    def pair(self, path, *, write=True):
        binding, _ = self.snapshot()
        if self.bridge is None:
            self.bridge = Bridge(self.queue.invoke).start()
        owner = uuid4().hex
        self.service.grant(owner, binding["document"], write=write)
        pairing = self.bridge.issue(owner)
        try:
            pairing.save(path)
        except Exception:
            self.service.revoke(owner)
            self.bridge.revoke(owner)
            raise
        self.pairings[owner] = Path(path)
        self.refresh_context()
        return owner

    def connect_dialog(self):
        from .agent_connectors import launcher_spec, write_client_bundle
        destination = Qt.QFileDialog.getExistingDirectory(self, local("Choose where to write connector resources", "选择连接资源保存位置"))
        if not destination:
            return
        selected, ok = Qt.QInputDialog.getItem(self, self.windowTitle(), local("Project access", "工程访问权限"),
                                               [local("Read and propose changes", "读取并提议修改"), local("Read only", "只读")], 0, False)
        if not ok:
            return
        folder = Path(destination) / f"FormaMill-connect-{uuid4().hex[:8]}"
        pairing_path = self.profile / f"pairing-{uuid4().hex[:12]}.json"
        self.pair(pairing_path, write=selected == local("Read and propose changes", "读取并提议修改"))
        worker = self.actions._worker()
        bundled = Path(worker).with_name("mcp")
        script = Path(__file__).resolve().parents[1] / "tools" / "start_agent_mcp.py"
        spec = launcher_spec(str(bundled if bundled.is_file() else worker), str(pairing_path),
                             script=None if bundled.is_file() else str(script))
        write_client_bundle(folder, spec)
        self.say(local(f"Connector resources saved to {folder}", f"连接资源已保存到 {folder}"))

    def _document_closed(self):
        if self.task is not None:
            self.task.cancellation.set()
        for owner, path in list(self.pairings.items()):
            if owner not in self.service.clients:
                self.pairings.pop(owner)
                if self.bridge:
                    self.bridge.revoke(owner)
                path.unlink(missing_ok=True)
        self.cards.drop(lambda card: card.owner != LOCAL and card.owner not in self.service.clients)
        self.cards.drop(lambda card: card.kind == "proposal" and card.value["proposal"] not in self.service.proposals)
        if self.cards.current is None:
            self.card.hide()
            self.view.hide()
        else:
            self._render(self.cards.current)

    def disconnect_all(self):
        for owner, path in self.pairings.items():
            self.service.revoke(owner)
            path.unlink(missing_ok=True)
        self.pairings.clear()
        if self.bridge:
            self.bridge.close()
            self.bridge = None
        self.cards.clear()
        self._clear_card()

    def shutdown(self):
        self.suspend()
        if self.task is not None:
            self.task.cancellation.set()
            self.task.wait(2000)

    def suspend(self):
        if not self.active_lifecycle:
            return
        self.active_lifecycle = False
        self.queue.enabled = False
        self.timer.stop()
        self.stop()
        self.disconnect_all()
        App.removeDocumentObserver(self.observer)
        self.service.docs.clear()
        self.service.proposals.clear()
        self.service.outputs.close()
        self.hide()

    def resume(self):
        if self.active_lifecycle:
            return
        self.active_lifecycle = True
        self.queue.enabled = True
        self.observer.active = App.ActiveDocument
        App.addDocumentObserver(self.observer)
        self.timer.start()
        self._reveal()
        self.refresh_context()
