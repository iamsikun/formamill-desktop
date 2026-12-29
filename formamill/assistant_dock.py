"""The bilingual operator surface for connected AI clients: pairing, review and trusted confirmations.

FormaMill holds no model, key or chat. Claude Code, Codex and other MCP clients bring their own."""
from base64 import b64encode
import json
from pathlib import Path
from uuid import uuid4

import FreeCAD as App
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from .agent_bridge import Bridge
from .agent_desktop import DocumentObserver, MainQueue, create_service
from .agent_service import DRAFTS, LOCAL, ApprovalCards, ToolError
from .desktop_locale import chinese, local
from .domain import DesignError
from .ui.tokens import COLORS

TOOL_ERRORS = {
    "STALE_DOCUMENT": "工程已变更，请重新读取并预览。",
    "GEOMETRY_DIVERGED": "原生几何与工程数据不一致。请检查工程。",
    "APPROVAL_REQUIRED": "请在 FormaMill 中审阅并批准。",
    "HISTORY_CONFLICT": "此操作之后还有其他编辑。请先审阅后续编辑。",
    "NO_HISTORY": "没有可用的撤销或重做。",
}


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
        self.active_lifecycle = True
        # One visible approval card at a time; later requests wait instead of replacing it.
        self.cards = ApprovalCards()

        content = Qt.QWidget(self)
        layout = Qt.QVBoxLayout(content)
        self.context = Qt.QLabel()
        self.context.setWordWrap(True)
        layout.addWidget(self.context)
        self.clients = Qt.QLabel()
        self.clients.setWordWrap(True)
        layout.addWidget(self.clients)
        self.transcript = Qt.QPlainTextEdit(readOnly=True)
        self.transcript.setObjectName("FormaMillAssistantTranscript")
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
        self.buttons = {}
        for group in (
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
        self.setWindowTitle(local("AI clients", "AI 客户端"))
        for key, en, zh in (
            ("apply", "Apply / Approve", "应用 / 批准"), ("discard", "Discard", "丢弃"),
            ("undo", "Undo", "撤销"), ("redo", "Redo", "重做"), ("connect", "Connect an AI client", "连接 AI 客户端"),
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
        self.clients.setText(local(f"Connected AI clients: {len(self.pairings)}", f"已连接的 AI 客户端：{len(self.pairings)}"))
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

    def _source(self, owner):
        return "FormaMill" if owner == LOCAL else local(f"AI client {owner[:8]}", f"AI 客户端 {owner[:8]}")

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
            length = row["field"][-1] in {"width", "depth", "height", "thickness", "back", "toe", "gap", "arm", "blind", "z"} or {"shelves", "dividers"} & set(row["field"])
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
        action, args = card.value
        labels = {"undo": ("Undo last edit", "撤销最近编辑"), "redo": ("Redo last edit", "重做最近编辑"),
                  "export_job": ("Export reference job", "导出参考工单"), "render": ("Render design", "渲染工程"),
                  "save": ("Save project", "保存工程"),
                  "create_project": (f"Create a new project: {args.get('label', '')}", f"新建工程：{args.get('label', '')}"),
                  "look": (f"Draw up to {args.get('drafts', DRAFTS)} small pictures", f"绘制最多 {args.get('drafts', DRAFTS)} 张小图")}
        en, zh = labels.get(action, (action, action))
        prefix = local("AI client requests: ", "AI 客户端请求：")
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
            self.service.authorize_action(owner, *value)
            self.say(local("Approved. The AI client can retry this action.", "已批准，AI 客户端现在可以重试。"))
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
                if receipt["application"] == "applied":
                    self.say(local("Change applied.", "修改已应用。"))
                else:
                    self.say(local("The result is unknown. Check the operation before retrying.", "执行结果未知，请先核对操作。"))
                if receipt["autosave"] == "failed":
                    self.say(local("Autosave failed. Save the project again; the edit is already applied.",
                                   "自动保存失败。请重新保存工程，修改已经应用。"))
            else:
                self.say(local("Approved. The AI client can apply this preview.", "已批准，AI 客户端现在可以提交。"))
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
        _value(self.service.invoke(action, binding))
        self.say(local("Undo complete." if action == "undo" else "Redo complete.",
                       "已撤销。" if action == "undo" else "已重做。"))
        self._clear_card()

    def pair(self, path, *, write=True):
        native = self.service.host.active()
        document = self.service.bind(native)["document"] if native is not None else None
        if self.bridge is None:
            self.bridge = Bridge(self.queue.invoke).start()
        owner = uuid4().hex
        self.service.grant(owner, document, write=write)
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

    def suspend(self):
        if not self.active_lifecycle:
            return
        self.active_lifecycle = False
        self.queue.enabled = False
        self.timer.stop()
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
