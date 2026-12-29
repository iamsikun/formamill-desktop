"""The assistant in the model (UI4): pinned requests, proposal markup, the review card, edit values, plans with
steps, clarifications as choices, external clients approved (not applied), and one history in Activity.

The AssistantDock stays the owner of the service, Qt queue, conversation log and client pairing (ADR-002); this
controller only changes how its state is shown. Approval still goes through ``Service.approve`` and the commit path,
so ``tests/test_agent_security.py`` holds unchanged.
"""
from __future__ import annotations

from copy import deepcopy
from uuid import uuid4

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...agent_service import DRAFTS, LOCAL, ToolError
from ...desktop_locale import chinese, language_code, ui_text
from .. import activity as act
from .. import proposals as pr
from . import theme
from .widgets import button_row, show_all, button, chip, clear, label


class AssistantController(QtCore.QObject):
    changed = QtCore.Signal()

    def __init__(self, shell):
        super().__init__(shell)
        self.shell = shell
        self.records = []           # newest last
        self.current = None         # the record shown in the review card
        self.log = act.ActivityLog()
        self.compare = False
        self.task = None
        self._hooked = None
        self.ensure_hooked()
        self.timer = QtCore.QTimer(self, interval=700)
        self.timer.timeout.connect(self._poll)
        self.timer.start()
        shell.assistant = self

    @property
    def dock(self):
        return self.shell.actions.assistant_dock

    @property
    def service(self):
        return self.dock.service if self.dock else None

    def ensure_hooked(self):
        """The dock (service owner) is created when the workbench activates, after the shell; hook it once it exists."""
        dock = self.dock
        if dock is not None and self._hooked is not dock:
            self._hooked = dock
            self.log.load_conversation(dock.conversation.rows[-30:])
            self._hook(dock)
            self.shell.apply()          # the engineering assistant dock stays hidden outside engineering mode
        return dock

    def _hook(self, dock):
        """External clients' previews and action requests come to the review card instead of the dock's text card."""
        original_preview, original_action = dock.show_proposal, dock.show_action

        def on_preview(owner, proposal):
            visual = original_preview(owner, proposal)       # keeps the dock's one-card-at-a-time queue
            if owner != LOCAL:
                self._present_external()
            return visual

        def on_action(owner, action, args):
            original_action(owner, action, args)
            if owner != LOCAL:
                self._present_external()

        dock.service.on_preview = on_preview
        dock.service.on_authorize = on_action
        dock.service.on_drafts = self.shell.context.schedule

    def _present_external(self):
        """Only the request actually visible at the head of the approval queue may be reviewed."""
        card = self.dock.cards.current if self.dock else None
        if not card or card.owner == LOCAL or getattr(self.current, "snapshot", None) == card.snapshot:
            return
        if self.current and not self.current.receipt and not getattr(self.current, "answer", False):
            return
        if card.kind == "proposal":
            self.add_external(card.owner, card.value)
        else:
            from ..strings import S
            action, args = card.value
            rec = pr.Record(source="client", owner=card.owner, client=self.client_name(card.owner),
                            summary=ui_text(f"action.{action}", n=args.get("drafts", DRAFTS)) if f"action.{action}" in S else action)
            rec.action = (action, args)
            rec.pinned_revision = args["revision"]
            if action == "render":
                from ...render import describe
                rec.summary += "\n" + describe(args.get("settings"), chinese())
            self._show(rec)
        self.current.snapshot = card.snapshot

    def client_name(self, owner):
        names = getattr(self.dock, "client_names", {}) if self.dock else {}
        return names.get(owner) or ui_text("client.generic", id=owner[:6])

    # ------------------------------------------------------------------ asking
    def config(self):
        return self.shell._assistant_config()

    def ask(self, text_value, *, chips=("selection", "run", "revision"), extra_turns=()):
        """Send a request pinned to the current revision and selection."""
        if self.ensure_hooked() is None or not text_value.strip():
            return
        if self.config() is None:
            raise ValueError(ui_text("pal.where.off"))
        if self.task is not None:
            raise ValueError(ui_text("assist.busy"))
        dock = self.dock
        binding, selection = dock.snapshot()
        if "selection" not in chips:
            selection = {"instances": [], "boards": []}
        previous = list(extra_turns)
        turns = [*previous, text_value]
        rec = pr.Record(source="assistant", where=self._where(), pinned_revision=binding["revision"],
                        pinned_selection=tuple(selection["instances"]),
                        phase=ui_text("assist.reading", n=len(dock.service.host.read(dock.service.host.active())["instances"])))
        rec.turns, rec.binding = turns, binding
        self.log.add(act.Entry("ask", "you", text_value, revision=binding["revision"]))
        dock.conversation.append("user", text=text_value, binding=binding)
        self._show(rec)
        self._run(rec, binding, selection, turns)

    def _where(self):
        cfg = self.config()
        kind, provider = __import__("formamill.ui.state", fromlist=["x"]).assistant_state(cfg)
        return provider or kind

    def _run(self, rec, binding, selection, turns):
        dock = self.dock
        service = dock.service
        from ...agent_providers import Provider
        from ...design_agent import measurements, quick_plan, run_turn
        summary = service.invoke("summary", {"document": binding["document"]})["data"]
        review = service.invoke("review", {"document": binding["document"]})["data"]
        p = service.host.read(service.host.active())
        neighbors = {iid: {d: service._candidates(p, d, iid, selection) for d in ("left", "right")} for iid in p["instances"]}
        context = {"summary": summary, "selection": selection, "review": review, "neighbors": neighbors}
        cfg, language = self.config(), "zh" if chinese() else "en"

        def plan(cancel):
            quick = quick_plan(context, turns, language)
            if quick is not None:
                return quick, {"path": "built_in"}
            return run_turn(Provider(cfg), context, turns, language=language, cancel=cancel, allow_shortcuts=False,
                            limits=dock.limits)

        from ...assistant_dock import Task
        task = Task(self.shell.window, plan)
        self.task = task

        def done(result, error):
            self.task = None
            rec.phase = None
            if error:
                rec.question, rec.error = None, error
                rec.summary = error
                self.log.add(act.Entry("answer", "assistant", error))
                rec.proposal = None
                rec.failed = True
            else:
                self._finish(rec, result, turns, measurements(turns))
            self.changed.emit()

        task.completed.connect(done)
        task.finished.connect(task.deleteLater)
        rec.cancel = task.cancellation
        task.start()

    def _finish(self, rec, result, turns, allowed):
        plan, evidence = result
        dock, service = self.dock, self.service
        dock.conversation.append(plan["status"], text=plan["message"], binding=rec.binding,
                                 selection={"instances": list(rec.pinned_selection), "boards": []}, user_turns=turns,
                                 evidence=evidence)
        self.log.add(act.Entry("answer", "assistant", plan["message"]))
        if plan["status"] == "render":
            rec.answer, rec.summary = True, plan["message"]
            self._close(rec)
            from .render_view import show_studio
            self.shell.guard(lambda: show_studio(self.shell.window, service, rec.binding, plan["settings"],
                                                 auto_preview=evidence.get("path") == "built_in"))
            return
        if plan["status"] == "clarify":
            rec.question = plan["message"]
            rec.choices = tuple(pr.clarify_choices(plan["message"], turns, language_code()))
            return
        if plan["status"] != "propose":
            rec.summary = plan["message"]
            rec.answer = True
            return
        current = service.bind(service.host.active())
        if current["revision"] != rec.binding["revision"] or current["document"] != rec.binding["document"]:
            # Pinned: a later edit never retargets the request; it makes it out of date.
            rec.stale_plan = plan["commands"]
            rec.proposal = {"proposal": None, "binding": rec.binding, "change": {"fields": []}, "high_risk": []}
            rec.forced_status = {"state": "out_of_date", "current_revision": current["revision"]}
            return
        proposal = service.preview_local(current, plan["commands"], measurements=allowed, turns=turns)
        self._attach_proposal(rec, proposal)
        rec.reason = plan["message"]
        rec.steps = [{"command": c, "included": True} for c in plan["commands"]]
        self.log.add(act.Entry("proposal", "assistant", rec.summary, proposal=proposal["proposal"],
                               steps=[{"label": pr.summarize({"change": {"fields": []}}) or c["action"], "included": True}
                                      for c in plan["commands"]]))

    def _attach_proposal(self, rec, proposal):
        rec.proposal = proposal
        rec.summary = pr.summarize(proposal, language_code()) or ui_text("assist.no_change")
        rec.forced_status = None
        self.show_markup(rec)

    def add_external(self, owner, proposal):
        rec = pr.Record(source="client", owner=owner, client=self.client_name(owner),
                        pinned_revision=proposal["binding"]["revision"])
        self._attach_proposal(rec, proposal)
        rec.steps = [{"command": c, "included": True} for c in proposal["commands"]]
        self.log.add(act.Entry("client", "client", rec.summary, client=rec.client, proposal=proposal["proposal"]))
        self._show(rec)

    def add_fix(self, commands, summary=None):
        """A one-click fix opens as a proposal, the same review as the assistant's (section 5, point 6)."""
        service = self.service
        binding = service.bind(service.host.active())
        proposal = service.preview_local(binding, commands)
        rec = pr.Record(source="fix", pinned_revision=binding["revision"])
        self._attach_proposal(rec, proposal)
        if summary:
            rec.summary = summary
        rec.steps = [{"command": c, "included": True} for c in commands]
        self._show(rec)
        return rec

    # ------------------------------------------------------------------ state
    def status(self, rec):
        if getattr(rec, "forced_status", None):
            return rec.forced_status
        pid = (rec.proposal or {}).get("proposal")
        if not pid or self.service is None:
            return None
        status = self.service.status(pid)
        if status["state"] == "expired" and rec.receipt is None:
            return {"state": "out_of_date", "current_revision": self.shell.context.revision()}
        return status

    def consequences(self, rec):
        pid = (rec.proposal or {}).get("proposal")
        if not pid:
            return None
        cached = getattr(rec, "effects", None)
        if cached is not None:
            return cached
        try:
            rec.effects = self.service.consequences(pid)
        except Exception:
            rec.effects = None
        return rec.effects

    def card(self, rec):
        if getattr(rec, "answer", False) or getattr(rec, "failed", False):
            return None
        return pr.card(rec, self.status(rec), self.consequences(rec), language_code())

    def _show(self, rec):
        self.records.append(rec)
        self.current = rec
        self.changed.emit()

    def _poll(self):
        """Receipts for approved external proposals; staleness of the card on screen."""
        self.ensure_hooked()
        self._present_external()
        rec = self.current
        if rec is None or self.service is None:
            return
        if rec.action and getattr(rec, "approved", False):
            from ...domain import digest
            name, args = rec.action
            if (rec.owner, name, digest(args)) not in self.service.action_grants:
                self._drop_action(rec)
                self._close(rec)
                self.changed.emit()
            return
        if rec.source == "client" and rec.proposal and rec.receipt is None and getattr(rec, "approved", False):
            receipt = self.service.receipt(rec.owner, rec.proposal["proposal"])
            if receipt is not None:
                rec.receipt = receipt
                self.log.add(act.Entry("receipt", "client_approved", rec.summary, client=rec.client,
                                       revision=receipt.get("after_revision")))
                self.changed.emit()
        state = pr.state(rec, self.status(rec))
        if state != getattr(rec, "last_state", None):
            rec.last_state = state
            self.changed.emit()

    # ------------------------------------------------------------------ actions
    def act(self, key, value=None):
        rec = self.current
        if rec is None:
            return
        getattr(self, f"_act_{key}")(rec, value) if key != "choose" else self._act_choose(rec, value)
        self.changed.emit()
        self.shell.context.schedule()

    def _act_cancel(self, rec, _):
        if getattr(rec, "cancel", None):
            rec.cancel.set()
        self.task = None
        self._close(rec)

    def _act_apply(self, rec, _):
        value = rec.proposal
        risky = bool(value.get("high_risk"))
        if risky and not self.shell.confirm(ui_text("scope.confirm.title"), ui_text("prop.high_risk")):
            return
        self.service.approve(value["proposal"], expected_digest=value["digest"], confirm_high_risk=risky)
        receipt = self.service.invoke("commit", {"proposal": value["proposal"], "idempotency_key": uuid4().hex})
        if not receipt["ok"]:
            raise ToolError(receipt["error"]["code"], receipt["error"]["message"])
        rec.receipt = receipt["data"]
        self.dock.conversation.append("receipt", data=rec.receipt, confirmed_measurements=(
            value["change"]["measurements"] if rec.receipt["application"] == "applied" else []))
        if rec.receipt.get("autosave") == "failed":
            record = self.shell.context.saves.record(self.shell.context.doc())
            rec.save_failure = (record.path or "", ui_text("assist.autosave_failed"))
            self.shell.saver.autosave_failed(self.shell.context.doc(), ui_text("assist.autosave_failed"))
        who = "assistant_approved" if rec.source == "assistant" else "you"
        self.log.add(act.Entry("receipt", who, rec.summary, revision=rec.receipt.get("after_revision")))
        self.clear_markup()
        self._drop_from_dock(value["proposal"])

    def _act_approve(self, rec, _):
        if getattr(rec, "snapshot", None):
            self.dock.cards.take(rec.snapshot)
        if getattr(rec, "action", None):
            self.service.authorize_action(rec.owner, *rec.action)
            self._drop_action(rec)
            rec.approved = True
            rec.forced_status = {"state": "approved_waiting"}
        else:
            value = rec.proposal
            self.service.approve(value["proposal"], expected_digest=value["digest"],
                                 confirm_high_risk=bool(value.get("high_risk")))
            rec.approved = True
        self.log.add(act.Entry("client", "you", "", client=rec.client, key="assist.approved_for",
                               values={"client": rec.client}))

    def _act_withdraw(self, rec, _):
        action = getattr(rec, "action", None)
        self.service.withdraw_approval((rec.proposal or {}).get("proposal"), owner=rec.owner,
                                       action=action[0] if action else None, args=action[1] if action else None)
        rec.approved = False
        rec.forced_status = None
        self._close(rec)

    def _act_discard(self, rec, _):
        if rec.action:
            self._drop_action(rec)
        pid = (rec.proposal or {}).get("proposal")
        if pid:
            self.service.invoke("discard", {"proposal": pid}, rec.owner)
            self._drop_from_dock(pid)
        self.clear_markup()
        self._close(rec)

    _act_decline = _act_discard

    def _act_reevaluate(self, rec, _):
        self._close(rec)
        if getattr(rec, "turns", None):
            self.ask(rec.turns[-1], extra_turns=rec.turns[:-1])
        elif rec.steps:
            service = self.service
            proposal = service.preview_local(service.bind(service.host.active()), [s["command"] for s in rec.steps])
            new = pr.Record(source=rec.source, pinned_revision=proposal["binding"]["revision"])
            self._attach_proposal(new, proposal)
            new.steps = deepcopy(rec.steps)
            self._show(new)

    def _act_edit_values(self, rec, _):
        self.shell.right.show()
        self.shell.inspector.pending = rec
        self.shell.inspector.refresh(force=True)

    def _act_show_it(self, rec, _):
        blockers = (self.status(rec) or {}).get("blockers") or []
        ids = sorted({b["subject"].split("/", 1)[0] for b in blockers if b.get("subject")})
        project = self.shell.context.project()
        ids = [i for i in ids if i in project["instances"]]
        if ids:
            self.shell.viewport.frame(ids)

    def _act_undo(self, rec, _):
        self.shell.history("undo")
        self.log.add(act.Entry("history", "you", "undo"))
        self._close(rec)

    def _act_save_again(self, rec, _):
        self.shell.saver.save("save")
        rec.save_failure = None
        rec.receipt = {**rec.receipt, "autosave": "saved"}

    def _act_save_as(self, rec, _):
        if self.shell.saver.save("as"):
            rec.save_failure = None
            rec.receipt = {**rec.receipt, "autosave": "saved"}

    def _act_history(self, rec, _):
        self.shell.left.show()
        self.shell.show_activity()

    def _act_edit_request(self, rec, _):
        if getattr(self.shell, "palette", None):
            self.shell.palette.open(ask=True, text=(getattr(rec, "turns", None) or [""])[-1])
        self._close(rec)

    def _act_choose(self, rec, value):
        label_text, appended = value
        self._close(rec)
        turns = getattr(rec, "turns", [])
        self.ask(appended, extra_turns=turns)

    def _close(self, rec):
        if self.current is rec:
            self.current = None
        self.clear_markup()

    def _drop_from_dock(self, pid):
        dock = self.dock
        if dock is not None:
            dock.cards.drop(lambda card: card.kind == "proposal" and card.value.get("proposal") == pid)

    def _drop_action(self, rec):
        dock = self.dock
        card, changed = dock.cards.drop(lambda item: item.kind == "action" and item.owner == rec.owner
                                       and item.value == list(rec.action))
        if changed:
            dock._render(card)

    # ------------------------------------------------------------------ edits and steps
    def revise(self, rec, commands, *, edited):
        new = self.service.repreview(rec.proposal["proposal"], commands, edited=edited)
        rec.effects = None
        steps = rec.steps
        self._attach_proposal(rec, new)
        rec.pinned_revision = new["binding"]["revision"]
        if not edited:
            rec.steps = steps
        else:
            rec.steps = [{"command": c, "included": True} for c in commands]
        self.changed.emit()

    def toggle_step(self, rec, index, included):
        rec.steps[index]["included"] = included
        chosen = [s["command"] for s in rec.steps if s["included"]]
        if not chosen:
            rec.steps[index]["included"] = True
            raise ValueError(ui_text("assist.keep_one"))
        self.revise(rec, chosen, edited=False)

    # ------------------------------------------------------------------ markup
    def show_markup(self, rec):
        proposal = rec.proposal or {}
        rows = proposal.get("preview_geometry") or []
        overlay = self.shell.overlay
        overlay.clear("preview", "old")
        if not rows:
            return
        overlay.boxes(rows, layer="preview", role="prop", dashed=True, fill=True)
        compiled = self.shell.context.compiled()
        changed = set(proposal.get("change", {}).get("instances", []))
        old = [r for r in (compiled or {}).get("parts", []) if r["module_id"] in changed]
        overlay.boxes(old, layer="old", role="text3", dashed=True)

    def set_compare(self, before):
        """Hold \\ (or the Before/After switch) to see the model without the proposal."""
        self.compare = before
        layer = self.shell.overlay.layers.get("preview")
        if layer is not None:
            if before:
                self.shell.overlay.clear("preview")
            elif self.current is not None:
                self.show_markup(self.current)

    def clear_markup(self):
        self.shell.overlay.clear("preview", "old")


class ReviewCard(Qt.QFrame):
    """The floating review card over the model (section 5, point 3), and every proposal state of canvas screen 9."""

    def __init__(self, shell, controller):
        super().__init__(objectName="FMCard")
        self.shell, self.controller = shell, controller
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setFixedWidth(340)
        self.layout_ = Qt.QVBoxLayout(self)
        self.layout_.setContentsMargins(14, 10, 14, 12)
        self.layout_.setSpacing(8)
        controller.changed.connect(self.refresh)
        shell.refresh_hooks.append(self.refresh)
        shell.review = self
        self.hide()

    def refresh(self):
        viewer = getattr(self.shell.viewport, "viewer", None)
        rec = self.controller.current
        view = self.controller.card(rec) if rec is not None else None
        if viewer is None or view is None or self.shell.stage not in ("design", "check"):
            self.hide()
            return
        container = self.shell.viewport.container()
        if self.parentWidget() is not container:
            self.setParent(container)
        clear(self.layout_)
        head = Qt.QHBoxLayout()
        head.addWidget(chip(view["tag"], view["tone"]))
        head.addStretch(1)
        self.layout_.addLayout(head)
        source = label(view["source"] + (f" · {view['based_on']}" if view["based_on"] else ""), "sum", wrap=True)
        source.setObjectName("FMReviewSource")
        self.layout_.addWidget(source)
        if view["title"]:
            if rec.action and rec.action[0] == "render":
                details = Qt.QPlainTextEdit()
                details.setReadOnly(True)
                details.setPlainText(view["title"])
                details.setFixedHeight(min(184, max(104, viewer.height() // 3)))
                self.layout_.addWidget(details)
            else:
                self.layout_.addWidget(label(view["title"], "section", wrap=True))
        if view["body"]:
            body = label(view["body"], "sub", wrap=True)
            body.setProperty("user_data", view["state"] == "needs_detail")   # the model's own question
            self.layout_.addWidget(body)
        for line in view["effects"]:
            self.layout_.addWidget(label(line, "hint", wrap=True))
        if view["high_risk"]:
            self.layout_.addWidget(label(view["high_risk"], None, "warn", wrap=True))
        if view["state"] == "working":
            bar = Qt.QProgressBar()
            bar.setRange(0, 0)
            bar.setFixedHeight(3)
            bar.setTextVisible(False)
            self.layout_.addWidget(bar)
        if view["state"] == "ready" and rec.source != "client":
            switch = Qt.QHBoxLayout()
            from .widgets import Segmented
            seg = Segmented([("after", ui_text("assist.after")), ("before", ui_text("assist.before"))],
                            "before" if self.controller.compare else "after")
            seg.changed.connect(lambda v: self.controller.set_compare(v == "before"))
            switch.addWidget(seg)
            switch.addWidget(label(ui_text("assist.hold"), "hint"))
            switch.addStretch(1)
            self.layout_.addLayout(switch)
        if getattr(rec, "steps", None) and len(rec.steps) > 1 and view["state"] == "ready" and rec.source != "client":
            for i, step in enumerate(rec.steps):
                box = Qt.QCheckBox(_describe(step["command"]))
                box.setObjectName(f"FMStep_{i}")
                box.setChecked(step["included"])
                box.toggled.connect(lambda on, i=i: self.shell.guard(lambda: self.controller.toggle_step(rec, i, on)))
                self.layout_.addWidget(box)
        buttons = []
        for i, (key, text_value) in enumerate(view["actions"]):
            value = None
            if key == "choose":
                value = text_value
                text_value = text_value[0]
            b = button(text_value, primary=(i == 0 and view["primary"] is not None) or key == "approve")
            b.setObjectName(f"FMReview_{key}" if key != "choose" else f"FMReview_choose_{i}")
            b.clicked.connect(lambda _=False, k=key, v=value: self.shell.guard(lambda: self.controller.act(k, v)))
            buttons.append(b)
        m = self.layout_.contentsMargins()
        self.layout_.addLayout(button_row(buttons, self.width() - m.left() - m.right()))
        if view["footer"]:
            self.layout_.addWidget(label(view["footer"], "hint", wrap=True))
        show_all(self.layout_)
        self.layout_.activate()
        self.resize(self.width(), self.layout_.totalHeightForWidth(self.width()))
        self.move(self.shell.viewport.at(viewer.width() - self.width() - 12, 56))
        self.show()
        self.raise_()


def _describe(command):
    from ..units import format_length
    action = command.get("action", "")
    target = command.get("target") or ", ".join(command.get("targets", []))
    detail = ""
    if "field" in command and "value" in command:
        detail = f" {command['field']} {command['value']} {command.get('unit', '')}".rstrip()
    return f"{action} {target}{detail}"
