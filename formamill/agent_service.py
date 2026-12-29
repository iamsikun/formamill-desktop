"""Document-bound design tools. Call on the native document thread."""
from collections import deque
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import sqlite3
from time import monotonic
from uuid import uuid4

from . import models
from .agent_commands import (VISUAL_COMMANDS, COMMANDS, COMMAND_SCHEMA, HIGH_RISK, ID, MAX_COMMANDS, TEXT, array, build_candidate, check, choices,
                             describe_change, number, record)
from .domain import DesignError, compile_project, digest, encode, project
from .render import SCHEMA as RENDER_SCHEMA, settings as render_settings

VERSION = "1.0"
LOCAL = "desktop"
DOC = {"document": ID}
BINDING = {**DOC, "project": ID, "revision": ID, "sequence": number(0, 2**53 - 1)}
PROPOSAL = {"proposal": ID}
DRAFTS, DRAFT_LIMIT = 10, 30              # small pictures per approval: usual, and the most a client may ask for
READ_LIMIT = 4 * 1024 * 1024             # artifact bytes in one read
KEY = {"idempotency_key": ID}
OUTPUT = {
    "type": "object", "required": ["ok"], "properties": {
        "ok": {"type": "boolean"}, "data": {"type": "object"}, "error": record({
            "code": ID, "message": {"type": "string"}, "retryable": {"type": "boolean"},
        }),
    },
}
TOOLS = {
    "capabilities": ("List tool versions, units and connection permissions.", record({}), True),
    "documents": ("List connected live projects. Use their document IDs, not filenames.", record({}), True),
    "create_project": ("Create and open a new project, then keep working in it on this connection. template is blank, or sample for a small "
                       "finished example. Requires approval in FormaMill and an identical retry. Returns the new project's binding.", record(
        {"label": TEXT, "template": choices("blank", "sample")}), False),
    "command_schema": ("Read the exact argument schema for one preview command.", record({"action": choices(*COMMANDS)}), True),
    "summary": ("Read a live project's revision, instances, sizes in um, and linked definitions.", record(DOC), True),
    "selection": ("Read cabinet and board selections in this project.", record(DOC), True),
    "object_details": ("Read a cabinet or board, including linked cabinets and neighboring cabinets.", record({**DOC, "object": ID}), True),
    "resolve": ("Resolve a name, selection or left/right/nearby cabinet and highlight candidates. Left is negative world X on the same row.", record(
        {**DOC, "description": TEXT}, {"anchor": ID}), False),
    "review": ("Verify native geometry and list engineering review issues.", record(DOC), True),
    "bill": ("Read the verified reference board inventory and purchasing lines. Add include: drilling for every hole, the "
             "rules used and the joints; nesting for the saw and router layouts with yield per sheet and material, the "
             "position of every part, and the offcuts. Pass your own proposal ID from preview to read the same for the "
             "proposed design before asking for approval, for example to compare yields.", record(DOC, {
                 "include": array(choices("drilling", "nesting"), 0, 2), "proposal": ID}), True),
    "quote": ("Estimate a draft PHP quotation with the project's current rate table.", record(DOC), True),
    "preview": ('Preview a typed batch, up to a whole room at once, against a binding from summary. Example command: {"action":"AdjustDimension","target":"cabinet-id","field":"width","value":5,"unit":"cm"}. Use command_schema for exact fields. Changes require approval in FormaMill.', record(
        {**BINDING, "commands": array(COMMAND_SCHEMA, 1, MAX_COMMANDS)}), False),
    "commit": ("Apply the exact proposal once after approval in the FormaMill Dock. Reuse the key on a retry.", record({**PROPOSAL, **KEY}), False),
    "discard": ("Discard your own outstanding preview.", record(PROPOSAL), False),
    "operation_status": ("Look up an operation by idempotency key or output task ID. Check this after a lost response.", record({"operation": ID}), True),
    "undo": ("Undo the last native transaction with trusted approval. Pass the commit key to guard against undoing a later edit.", record(
        BINDING, {"operation": ID}), False),
    "redo": ("Redo the last native transaction with trusted approval.", record(BINDING), False),
    "save": ("Save to the native or portable destination already assigned in FormaMill. Requires trusted approval.", record(BINDING), False),
    "retry_save": ("Retry the autosave of the currently applied revision without repeating the edit.", record(BINDING), False),
    "export_job": ("Start a revision-bound reference job export into the managed artifact store. Requires trusted approval.", record(BINDING), False),
    "render": ("Photograph a verified design locally without changing its BOM. Pass optional settings, e.g. "
               '{"preset":"daylight","views":["overview"],"quality":"preview","finishes":[{"target":"fronts","finish":"walnut"}]}. '
               "Requires desktop approval and an identical retry. Poll operation_status, then read_artifact on a "
               "-preview.jpg for a visible image or on a PNG for full resolution.", record(BINDING, {"settings": RENDER_SCHEMA}), False),
    "look": ("See the design before proposing it. Draws one small local photo with every cabinet and item numbered, and returns "
             "measured facts: burnt or black areas, share of the product, items through cabinets, blocked doors. Optional commands "
             "are tried on a copy and change nothing. One desktop approval covers a limited number of drafts for this connection. "
             "Poll operation_status, then read_artifact on the -labels.jpg. Improve at most three times, keep the better round, "
             "then use preview.", record(BINDING, {"commands": array({"type": "object"}, 1, MAX_COMMANDS), "settings": RENDER_SCHEMA,
                                                    "drafts": number(1, DRAFT_LIMIT)}), False),
    "cancel": ("Request cancellation of an output task started by this session.", record({"operation": ID}), False),
    "read_artifact": ("Read a revision-bound artifact whole, up to 4 MiB in one call; continue at next_offset for a larger one. A picture "
                      "comes back as an image. Never accepts filesystem paths.", record(
        {"artifact": ID}, {"offset": number(0, 2**53 - 1), "length": number(1, READ_LIMIT)}), True),
}


def tool_catalog():
    return [{"name": name, "description": description, "inputSchema": deepcopy(schema),
             "outputSchema": deepcopy(OUTPUT), "read_only": read} for name, (description, schema, read) in TOOLS.items()
            ]


def success(data):
    return {"ok": True, "data": data}


def failure(code, message, retryable=False):
    return {"ok": False, "error": {"code": code, "message": str(message), "retryable": retryable}}


class ToolError(DesignError):
    def __init__(self, code, message, retryable=False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass
class LiveDocument:
    native: object
    document: str = field(default_factory=lambda: uuid4().hex)
    sequence: int = 0
    revision: str | None = None
    project_id: str | None = None

    def binding(self, p):
        revision = digest(p)
        if self.revision is not None and self.revision != revision:
            self.sequence += 1
        self.revision = revision
        self.project_id = p["id"]
        return dict(document=self.document, project=p["id"], revision=revision, sequence=self.sequence)


@dataclass
class ClientScope:
    """What one paired client may reach: the documents it was paired with or allowed to create."""
    write: bool
    documents: dict = field(default_factory=dict)          # {document: project ID}


@dataclass
class Proposal:
    owner: str
    binding: dict
    candidate: dict
    public: dict
    expires: float
    approved: bool = False
    before: dict | None = None           # the project the preview was built from


class Journal:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS operation
                (owner TEXT, key TEXT, signature TEXT NOT NULL, receipt TEXT NOT NULL,
                 PRIMARY KEY(owner,key))""")
            db.commit()

    def connect(self):
        return sqlite3.connect(self.path, timeout=2)

    def find_proposal(self, owner, proposal):
        """The receipt of the operation that applied ``proposal`` for ``owner``, if one was recorded."""
        with closing(self.connect()) as db:
            for (receipt,) in db.execute("SELECT receipt FROM operation WHERE owner=?", (owner,)):
                data = json.loads(receipt)
                if data.get("proposal") == proposal:
                    return data
        return None

    def get(self, owner, key):
        with closing(self.connect()) as db:
            row = db.execute("SELECT signature, receipt FROM operation WHERE owner=? AND key=?", (owner, key)).fetchone()
            return (row[0], json.loads(row[1])) if row else None

    def begin(self, owner, key, signature, receipt):
        with closing(self.connect()) as db:
            db.execute("INSERT INTO operation VALUES (?,?,?,?)", (owner, key, signature, encode(receipt)))
            db.commit()

    def update(self, owner, key, receipt):
        with closing(self.connect()) as db:
            db.execute("UPDATE operation SET receipt=? WHERE owner=? AND key=?", (encode(receipt), owner, key))
            db.commit()


@dataclass(frozen=True)
class Card:
    """One approval request exactly as the user is shown it."""
    kind: str
    owner: str
    value: object
    snapshot: str

    def intact(self):
        return digest({"kind": self.kind, "owner": self.owner, "value": self.value}) == self.snapshot


class ApprovalCards:
    """Show one approval at a time. Later requests wait; they never replace the visible card."""
    def __init__(self, limit=16):
        self.current = None
        self.waiting = deque()
        self.limit = limit

    def offer(self, kind, owner, value):
        value = deepcopy(value)
        card = Card(kind, owner, value, digest({"kind": kind, "owner": owner, "value": value}))
        if self.current is None:
            self.current = card
            return card, True
        # A client keeps at most one waiting request: its newest one.
        self.waiting = deque(item for item in self.waiting if item.owner != owner or owner == LOCAL)
        if len(self.waiting) >= self.limit:
            raise ToolError("TOO_MANY_PREVIEWS", "Wait for the user to review the current request.", True)
        self.waiting.append(card)
        return card, False

    def take(self, snapshot):
        """Return the visible card only if it is still the exact one the user approved."""
        card = self.current
        if card is None or card.snapshot != snapshot or not card.intact():
            raise ToolError("PREVIEW_CHANGED", "The request under review changed. Review it again.")
        return card

    def advance(self):
        self.current = self.waiting.popleft() if self.waiting else None
        return self.current

    def drop(self, predicate):
        self.waiting = deque(item for item in self.waiting if not predicate(item))
        if self.current is not None and predicate(self.current):
            return self.advance(), True
        return self.current, False

    def clear(self):
        self.current = None
        self.waiting.clear()


def _keep_cuts(verified, after):
    """Unchanged boards keep the cut shape the engine verified. A changed board with complex cuts needs a real preview."""
    known = {row["part_id"]: row for row in verified["parts"]}
    before = {op["operation_id"]: op for op in verified["operations"]}
    now = {op["operation_id"]: op for op in after["operations"]}
    for row in after["parts"]:
        old = known.get(row["part_id"])
        if (old and "native_mesh_mm" in old and old["finished"] == row["finished"] and old["operation_ids"] == row["operation_ids"]
                and all(before[k] == now[k] for k in row["operation_ids"])):
            row["native_mesh_mm"] = old["native_mesh_mm"]
        elif row.get("outline") or any(now[k]["face"] not in ("front", "back") or now[k]["type"] in ("pocket", "mill_path", "kerf_slots")
                                       for k in row["operation_ids"]):
            raise ToolError("PREVIEW_FIRST", f"{row['part_id']} has cuts that change here. Use preview for this edit.")
    return after


class Service:
    """One authority for preview, application, readback and trusted approvals."""
    def __init__(self, host, journal, *, on_preview=None, on_authorize=None, outputs=None):
        self.host, self.journal, self.outputs = host, journal, outputs
        self.on_preview, self.on_authorize = on_preview, on_authorize
        self.docs = {}
        self.clients = {}
        self.proposals = {}
        self.action_grants = set()
        self.drafts = {}                 # {client: small pictures it may still draw}
        self.on_drafts = None

    def _live(self, native):
        name = self.host.name(native)
        state = self.docs.get(name)
        if state is None or state.native != native:
            state = self.docs[name] = LiveDocument(native)
        return state

    def event(self, native):
        """Advance on native changes, even if revision returns to the same hash."""
        self._live(native).sequence += 1

    def closed(self, native):
        state = self.docs.pop(self.host.name(native), None)
        if state:
            for owner, scope in list(self.clients.items()):
                if scope.documents.pop(state.document, None) and not scope.documents:
                    self.revoke(owner)
            for pid, proposal in list(self.proposals.items()):
                if proposal.binding["document"] == state.document:
                    del self.proposals[pid]

    def grant(self, owner, document=None, *, write=True):
        """Pair a client. Without a document it can only ask to create a project."""
        if document is None:
            if owner == LOCAL:
                raise ValueError("Pair a client.")
            self.clients[owner] = ClientScope(write)
            return
        state = next((state for state in self.docs.values() if state.document == document), None)
        if owner == LOCAL or state is None or not state.project_id:
            raise ValueError("Pair a current live project.")
        self.clients[owner] = ClientScope(write, {document: state.project_id})

    def revoke(self, owner):
        self.clients.pop(owner, None)
        self.drafts.pop(owner, None)
        self.action_grants = {grant for grant in self.action_grants if grant[0] != owner}
        for pid, proposal in list(self.proposals.items()):
            if proposal.owner == owner:
                del self.proposals[pid]

    def _allow(self, owner, document=None, *, write=False):
        if owner == LOCAL:
            return
        scope = self.clients.get(owner)
        if scope is None or (document is not None and document not in scope.documents) or (write and not scope.write):
            raise ToolError("ACCESS_DENIED", "Connect this client to the current project with the required permissions.")

    def _available(self):
        for native in self.host.documents():
            try:
                p = self.host.read(native)
            except (ValueError, TypeError, AttributeError):
                continue
            yield self._live(native), p

    def _find(self, owner, args, *, bound=False):
        document = args["document"]
        self._allow(owner, document, write=bound)
        for state, p in self._available():
            if state.document != document:
                continue
            binding = state.binding(p)
            if owner != LOCAL and self.clients[owner].documents[document] != p["id"]:
                raise ToolError("ACCESS_DENIED", "Pair the current project again.")
            if bound and (self.host.active() != state.native or any(binding[k] != args[k] for k in BINDING)):
                raise ToolError("STALE_DOCUMENT", "The active project changed. Read it again and request a new preview.", True)
            return state, p, binding
        raise ToolError("DOCUMENT_CLOSED", "The live document is no longer open. Reconnect to a current document.", True)

    def _verify(self, native, *, render=False):
        try:
            if render and hasattr(self.host, "render_input"):
                return self.host.render_input(native)
            return self.host.verify(native)
        except (ValueError, RuntimeError, AttributeError) as exc:
            raise ToolError("GEOMETRY_DIVERGED", str(exc)) from exc

    def bind(self, native):
        return self._live(native).binding(self.host.read(native))

    def approve(self, proposal, *, expected_digest=None, confirm_high_risk=False):
        item = self.proposals.get(proposal)
        if item is None or monotonic() >= item.expires:
            raise ToolError("PROPOSAL_EXPIRED", "Request a new preview.", True)
        public = {k: v for k, v in item.public.items() if k != "digest"}
        if digest(public) != item.public["digest"] or (
                expected_digest is not None and item.public["digest"] != expected_digest):
            raise ToolError("PREVIEW_CHANGED", "Review the current preview.")
        if item.public.get("high_risk") and not confirm_high_risk:
            raise ToolError("CONFIRMATION_REQUIRED", "Confirm the manufacturing scope change separately.")
        self._find(item.owner, item.binding, bound=True)
        item.approved = True

    def authorize_action(self, owner, name, args):
        """Trusted host only; consumes the grant on the next exact request."""
        if name == "create_project":
            self._allow(owner, write=True)
        else:
            self._find(owner, args, bound=True)
        if name == "look":               # a budget for this connection, so a search does not need thirty approvals
            self._budget(owner, min(args.get("drafts", DRAFTS), DRAFT_LIMIT))
            return
        self.action_grants.add((owner, name, digest(args)))

    def _budget(self, owner, left):
        self.drafts[owner] = left
        if left <= 0:
            del self.drafts[owner]
        if self.on_drafts:
            self.on_drafts()

    def stop_drafts(self):
        """Trusted desktop only: take back every draft budget."""
        self.drafts.clear()

    def _look(self, owner, args, state, p, binding):
        """One draft of the design, or of a copy with ``commands`` applied. The project is never written."""
        compiled = self._verify(state.native, render=True)
        if "commands" in args:
            check(array(COMMAND_SCHEMA, 1, MAX_COMMANDS), args["commands"], "commands")
            if any(cmd["action"] in HIGH_RISK for cmd in args["commands"]):
                raise ToolError("ACCESS_DENIED", "Change the manufacturing scope in FormaMill itself.")
            _, after, _ = build_candidate(p, args["commands"])
            compiled = _keep_cuts(compiled, after)
        recipe = render_settings(args.get("settings"), compiled)
        recipe = render_settings({**recipe, "views": recipe["views"][:1], "quality": "preview", "facts": True,
                                  "product_mask": False}, compiled)
        if not self.outputs:
            raise ToolError("WORKER_UNAVAILABLE", "Output worker is not available.")
        if owner != LOCAL and self.drafts.get(owner, 0) <= 0:
            if self.on_authorize:
                self.on_authorize(owner, "look", deepcopy(args))
            raise ToolError("APPROVAL_REQUIRED", "Ask the user to allow drafts in FormaMill, then retry.", True)
        task = self.outputs.start("look", owner, state.native, p, binding, compiled, recipe=recipe, temporary=True)
        if owner != LOCAL:
            self._budget(owner, self.drafts[owner] - 1)
            task["drafts_left"] = self.drafts.get(owner, 0)
        return task

    def _authorize(self, owner, name, args):
        if owner == LOCAL:
            return
        grant = (owner, name, digest(args))
        if grant in self.action_grants:
            self.action_grants.remove(grant)
            return
        if self.on_authorize:
            self.on_authorize(owner, name, deepcopy(args))
        raise ToolError("APPROVAL_REQUIRED", "Review this action in the FormaMill Dock, then retry.", True)

    def _preview(self, owner, args, *, source="tool"):
        state, p, binding = self._find(owner, args, bound=True)
        risky = sorted({cmd["action"] for cmd in args["commands"] if cmd.get("action") in HIGH_RISK})
        if risky and owner != LOCAL:
            raise ToolError("ACCESS_DENIED", "Change the manufacturing scope in FormaMill itself.")
        self._verify(state.native)
        candidate, after, changes = build_candidate(p, args["commands"])
        blockers = [row for key in ("added", "worsened") for row in changes["issues"][key] if row["severity"] == "error"]
        pid = uuid4().hex
        public = {"proposal": pid, "binding": binding, "after_revision": after["revision"],
                  "commands": deepcopy(args["commands"]), "source": source, "change": changes,
                  "can_apply": not blockers and binding["revision"] != after["revision"],
                  "blockers": blockers, "approval": "required", "high_risk": risky,
                  "preview_geometry": [{"part_id": row["part_id"], "finished": row["finished"],
                                        "origin": row["origin"], "axes": row["axes"]}
                                       for row in after["parts"] if row["module_id"] in changes["instances"]]}
        if "visual" in after or p.get("decor") or p.get("models"):
            from .ui.visuals import changed_outlines
            public["preview_geometry"] += [{"part_id": f"visual-{i}", **row} for i, row in
                                           enumerate(changed_outlines(compile_project(p), after)[1])]
        public["digest"] = digest(public)
        self.proposals = {k: v for k, v in self.proposals.items() if monotonic() < v.expires}
        if len(self.proposals) >= 100:
            raise ToolError("TOO_MANY_PREVIEWS", "Discard unused previews and try again.", True)
        self.proposals[pid] = Proposal(owner, binding, candidate, public, monotonic() + 900, before=deepcopy(p))
        visible = self.on_preview(owner, deepcopy(public)) if self.on_preview else None
        return {**deepcopy(public), **({"preview_image": visible} if visible else {})}

    def preview_local(self, binding, commands):
        """Preview the desktop's own commands: a one-click fix or a customer's choice."""
        return self._preview(LOCAL, {**binding, "commands": commands}, source="desktop")

    # ------------------------------------------------------------------ review support for the desktop interface
    def consequences(self, pid):
        """The effect of a proposal on boards, sheets, quote and issues, recomputed from its exact candidate and the
        project it was built from (the same functions a direct recompute uses). Trusted desktop only."""
        from .nesting import plan
        from .quotation import estimate
        item = self.proposals.get(pid)
        if item is None or item.before is None:
            raise ToolError("PROPOSAL_NOT_FOUND", "No current preview has this ID.", True)
        before, after = compile_project(item.before), compile_project(item.candidate)
        parts = item.public["change"]["parts"]
        result = {"revision": item.binding["revision"], "after_revision": after["revision"],
                  "boards": {"added": len(parts["added"]), "removed": len(parts["removed"]),
                             "changed": len(parts["changed"])},
                  "issues": {key: sum(row["count"] for row in rows)
                             for key, rows in item.public["change"]["issues"].items()}}
        from .ui.visuals import effects
        result["visual"] = effects(item.public["change"]["fields"])
        try:
            sheets = [len(plan(c, project.get("stock_profile"))["sheets"])
                      for c, project in ((before, item.before), (after, item.candidate))]
            result["sheets"] = {"before": sheets[0], "after": sheets[1]}
        except ValueError:
            result["sheets"] = None
        quotes = [estimate(c, project.get("quote_rates")) for c, project in ((before, item.before), (after, item.candidate))]
        result["quote"] = {"currency": quotes[1]["currency"], "before": quotes[0]["priced_subtotal_php"],
                           "after": quotes[1]["priced_subtotal_php"], "unpriced_before": quotes[0]["unpriced_count"],
                           "unpriced_after": quotes[1]["unpriced_count"]}
        return result

    def status(self, pid):
        """Whether a proposal can still be applied: ``ready``, ``cant_apply``, ``out_of_date`` or ``expired``."""
        item = self.proposals.get(pid)
        if item is None or monotonic() >= item.expires:
            return {"state": "expired"}
        for state, p in self._available():
            if state.document != item.binding["document"]:
                continue
            current = state.binding(p)
            if any(current[k] != item.binding[k] for k in ("project", "revision", "sequence")):
                return {"state": "out_of_date", "current_revision": current["revision"],
                        "based_on": item.binding["revision"]}
            if not item.public["can_apply"]:
                return {"state": "cant_apply", "blockers": deepcopy(item.public["blockers"])}
            return {"state": "approved_waiting" if item.approved and item.owner != LOCAL else "ready"}
        return {"state": "out_of_date", "current_revision": None, "based_on": item.binding["revision"]}

    def withdraw_approval(self, pid=None, *, owner=None, action=None, args=None):
        """Trusted desktop only: take back an approval that has not been used yet (a proposal or an action grant)."""
        if pid is not None:
            item = self.proposals.get(pid)
            if item is not None:
                item.approved = False
        if owner is not None and action is not None:
            self.action_grants.discard((owner, action, digest(args)))

    def receipt(self, owner, pid):
        """The operation receipt for an approved proposal (an external client's result), or None while waiting."""
        return self.journal.find_proposal(owner, pid)

    def repreview(self, pid, commands):
        """A new validated proposal from an existing one: a subset of its steps, or values the user edited.
        The original proposal is discarded."""
        item = self.proposals.get(pid)
        if item is None or item.owner != LOCAL:
            raise ToolError("PROPOSAL_NOT_FOUND", "Only a current desktop proposal can be revised.", True)
        if not commands:
            raise ToolError("INVALID_INPUT", "Keep at least one step.")
        native = self.host.active()
        binding = self.bind(native)
        result = self._preview(LOCAL, {**binding, "commands": commands}, source=item.public["source"])
        self.proposals.pop(pid, None)
        return result

    def _get_proposal(self, owner, pid):
        proposal = self.proposals.get(pid)
        if not proposal or proposal.owner != owner or monotonic() >= proposal.expires:
            raise ToolError("PROPOSAL_NOT_FOUND", "No current preview belongs to this connection. Request a fresh preview.", True)
        return proposal

    def _autosave(self, native, p, receipt):
        try:
            receipt["autosave"] = self.host.autosave(native, p)
        except Exception:
            receipt["autosave"] = "failed"
            receipt["next_step"] = "Retry save on the current revision. The design edit is already applied."
        return receipt

    def _reconcile(self, owner, key, receipt):
        if receipt["application"] == "unknown":
            for state, p in self._available():
                if p["id"] == receipt["project"] and self.host.marker(state.native) == receipt["marker"]:
                    if digest(p) != receipt["after_revision"]:
                        continue
                    receipt["application"] = "applied"
                    self.journal.update(owner, key, receipt)
                    break
        return receipt

    def _commit(self, owner, args):
        key = args["idempotency_key"]
        signature = digest(args)
        previous = self.journal.get(owner, key)
        if previous is not None:
            if previous[0] != signature:
                raise ToolError("IDEMPOTENCY_CONFLICT", "This operation key was used with different parameters.")
            return self._reconcile(owner, key, previous[1])
        proposal = self._get_proposal(owner, args["proposal"])
        if not proposal.public["can_apply"]:
            raise ToolError("PREVIEW_BLOCKED", "The preview has blocking issues or makes no change. Review it before trying again.")
        if not proposal.approved:
            raise ToolError("APPROVAL_REQUIRED", "Approve this exact preview in the FormaMill Dock.", True)
        state, _, binding = self._find(owner, proposal.binding, bound=True)
        self._verify(state.native)
        receipt = {"operation": key, **binding, "after_revision": proposal.public["after_revision"],
                   "proposal": args["proposal"], "marker": uuid4().hex, "application": "unknown",
                   "autosave": "not_attempted", "native_save": "not_attempted"}
        self.journal.begin(owner, key, signature, receipt)
        try:
            self.host.apply(state.native, proposal.candidate, "Apply FormaMill design proposal", marker=receipt["marker"])
        except Exception:
            if self.host.marker(state.native) != receipt["marker"]:
                # The host may have aborted the native transaction. Only the host
                # can positively establish that a failed commit never applied.
                receipt["next_step"] = "Check the document and operation status before creating another edit."
            return self._reconcile(owner, key, receipt)
        self.event(state.native)
        receipt["application"] = "applied"
        receipt["result"] = state.binding(self.host.read(state.native))
        try:
            self.journal.update(owner, key, receipt)
        except sqlite3.Error:
            receipt["journal"] = "confirmation_pending"
            return receipt
        self._autosave(state.native, proposal.candidate, receipt)
        try:
            self.journal.update(owner, key, receipt)
        except sqlite3.Error:
            receipt["journal"] = "confirmation_pending"
        self.proposals.pop(args["proposal"], None)
        return receipt

    def apply_manual(self, native, before, candidate, label):
        state, current, _ = self._find(LOCAL, before, bound=True)
        if state.native != native:
            raise ToolError("STALE_DOCUMENT", "The active project changed. Reopen the editor.", True)
        compiled = self._verify(native)
        after = compile_project(candidate)
        if compiled["revision"] == after["revision"]:
            return compiled
        # An interactive dialog may deliberately preserve unresolved reference issues.
        self.host.apply(native, candidate, label)
        self.event(native)
        autosave = self._autosave(native, candidate, {})
        return {**after, **autosave, "change": describe_change(current, candidate, compiled, after)}

    def _instance(self, p, iid):
        item = p["instances"][iid]
        definition = p["definitions"][item["definition"]]
        return {"id": iid, "name": item.get("label", iid), "definition": item["definition"],
                "position_um": item["origin"], "quarter_turns": item["turn"], "mirrored": item["mirror"],
                "family": definition["family"], "shelves_um": definition["shelves"],
                "doors": definition["doors"], "drawers": definition["drawers"],
                "material": definition["material"], "front_material": definition["front_material"],
                **{k: definition[k] for k in ("dividers", "shelf_bays", "rails", "drawer_zone", "corner", "hardware_models")
                   if k in definition},
                **({"fittings": definition["fittings"]} if "fittings" in definition else {}),
                "size_um": {k: definition[k] for k in ("width", "depth", "height", "thickness")},
                "linked": [k for k, v in p["instances"].items() if k != iid and v["definition"] == item["definition"]]}

    def _candidates(self, p, description, anchor, selection):
        d = description.casefold().strip()
        if d in {"selected", "selection", "this", "选中", "所选", "这个"}:
            return selection["instances"]
        direction = next((key for key, forms in {"left": ("left", "左边", "左侧"), "right": ("right", "右边", "右侧"),
                                                 "nearby": ("nearby", "neighbor", "旁边", "相邻")}.items() if d in forms), None)
        if direction:
            anchor = anchor or (selection["instances"][0] if len(selection["instances"]) == 1 else None)
            if anchor not in p["instances"]:
                return []
            x, y, z = p["instances"][anchor]["origin"]
            ranked = []
            for iid, item in p["instances"].items():
                dx, yy, zz = item["origin"]
                dx -= x
                if iid == anchor or (yy, zz) != (y, z) or not dx:
                    continue
                if direction == "nearby" or (dx < 0) == (direction == "left"):
                    ranked.append((abs(dx), iid))
            return sorted(iid for distance, iid in ranked if distance == min(d for d, _ in ranked))
        labels = {iid: self._instance(p, iid) for iid in p["instances"]}
        exact = [iid for iid, item in labels.items() if d in {iid.casefold(), item["name"].casefold()}]
        return sorted(exact or [iid for iid, item in labels.items() if d in item["name"].casefold()])

    def _dispatch(self, name, args, owner):
        if name == "capabilities":
            self._allow(owner)
            return {"protocol_version": VERSION, "geometry_unit": "um", "length_input_units": ["mm", "cm", "in"],
                    "scope": "local" if owner == LOCAL else {"documents": sorted(self.clients[owner].documents), "write": self.clients[owner].write},
                    "tools": tool_catalog()}
        self._allow(owner)
        if name == "create_project":
            self._allow(owner, write=True)
            self._authorize(owner, name, args)
            if args["template"] == "sample":
                from .fixtures import syn_box
                draft = syn_box()
            else:
                draft = project(f"job-{uuid4().hex[:10]}", args["label"])
                draft["classification"] = "proposed"
            binding = self.bind(self.host.create(draft))
            if owner != LOCAL:           # the same connection goes on in the project it was allowed to create
                self.clients[owner].documents[binding["document"]] = binding["project"]
            return {**binding, "label": draft["label"]}
        if name == "command_schema":
            required, optional = COMMANDS[args["action"]]
            schema = record({"action": choices(args["action"]), **required}, optional)
            if args["action"] not in VISUAL_COMMANDS:
                return {"schema": schema}
            # The catalogue is read on demand, so it costs an agent nothing until it designs something visual.
            # Models imported into the project on screen are listed too.
            p = next((p for state, p in self._available() if self.host.active() == state.native
                      and (owner == LOCAL or state.document in self.clients[owner].documents)), None)
            return {"schema": schema, "guide": models.guide(p)}
        if name == "documents":
            return {"documents": [{**state.binding(p), "label": p["label"], "active": self.host.active() == state.native}
                                  for state, p in self._available() if owner == LOCAL or self.clients[owner].documents.get(state.document) == p["id"]]}
        if name == "preview":
            return self._preview(owner, args)
        if name == "commit":
            return self._commit(owner, args)
        if name == "discard":
            self._get_proposal(owner, args["proposal"])
            del self.proposals[args["proposal"]]
            return {"discarded": args["proposal"]}
        if name in {"operation_status", "cancel", "read_artifact"}:
            if name == "operation_status":
                result = self.journal.get(owner, args["operation"])
                if result:
                    return self._reconcile(owner, args["operation"], result[1])
            if self.outputs:
                return self.outputs.query(name, owner, args)
            raise ToolError("OPERATION_NOT_FOUND", "No matching operation belongs to this connection.")
        bound = name in {"undo", "redo", "save", "retry_save", "render", "look", "export_job"}
        state, p, binding = self._find(owner, args, bound=bound)
        if name == "look":
            return self._look(owner, args, state, p, binding)
        if name == "summary":
            return {**binding, "unit": "um", "label": p["label"], "classification": p["classification"],
                    "requirements": p.get("requirements"), "run_links": p.get("run_links", []),
                    "instances": [self._instance(p, iid) for iid in p["instances"]],
                    **{k: p[k] for k in ("look", "decor") if k in p},
                    **({"models": {k: {"kind": m["kind"], "label": m["label"], "size_um": models.size(m)}
                                   for k, m in p["models"].items()}} if "models" in p else {}),
                    **({"materials": {k: {"label": m["label"], "base": m["recipe"]["base"]} for k, m in p["materials"].items()}}
                       if "materials" in p else {})}
        if name == "selection":
            return self.host.selection(state.native)
        if name == "resolve":
            self._allow(owner, state.document, write=True)
            if self.host.active() != state.native:
                raise ToolError("STALE_DOCUMENT", "Activate this project before highlighting.")
            ids = self._candidates(p, args["description"], args.get("anchor"), self.host.selection(state.native))
            if ids:
                self.host.highlight(state.native, ids)
            return {"status": "resolved" if len(ids) == 1 else "clarify", "frame": "same world Y/Z, left = negative world X",
                    "candidates": [self._instance(p, iid) for iid in ids]}
        if name == "object_details":
            iid = args["object"]
            if iid in p["instances"]:
                item = self._instance(p, iid)
                item["boards"] = [row["part_id"] for row in compile_project(p)["parts"] if row["module_id"] == iid]
                item["left"] = self._candidates(p, "left", iid, {})
                item["right"] = self._candidates(p, "right", iid, {})
                return item
            compiled = compile_project(p)
            for row in compiled["parts"]:
                if row["part_id"] == iid:
                    return {"board": row, "operations": [op for op in compiled["operations"] if op["operation_id"] in row["operation_ids"]]}
            raise ToolError("OBJECT_NOT_FOUND", "Select an existing cabinet or board.")
        compiled = self._verify(state.native, render=name == "render")
        if name == "review":
            return {**binding, "issues": compiled["issues"], "production_eligible": False}
        if name == "bill":
            from . import production
            proposed = {}
            if "proposal" in args:
                item = self.proposals.get(args["proposal"])
                if (item is None or item.owner != owner or monotonic() >= item.expires
                        or item.binding["document"] != binding["document"]):
                    raise ToolError("PROPOSAL_NOT_FOUND", "No current preview has this ID.", True)
                p, compiled = item.candidate, compile_project(item.candidate)
                binding, proposed = item.binding, {"proposal": args["proposal"], "after_revision": compiled["revision"]}
            more = {key: getattr(production, key)(p, compiled) for key in args.get("include", [])}
            return {**binding, "parts": compiled["parts"], "purchasing": compiled["purchasing"], **proposed, **more}
        if name == "quote":
            from .quotation import estimate
            return {**binding, "quotation": estimate(compiled, p.get("quote_rates"))}
        if name == "undo" and "operation" in args:
            entry = self.journal.get(owner, args["operation"])
            if (not entry or entry[1]["application"] != "applied" or entry[1].get("result") != binding
                    or self.host.marker(state.native) != entry[1]["marker"]):
                raise ToolError("HISTORY_CONFLICT", "Other edits follow this operation. Review an inverse change or undo the latest edit.")
        if name == "render":
            recipe = render_settings(args.get("settings"), compiled)
        if name != "retry_save":
            self._authorize(owner, name, args)
        if name in {"undo", "redo"}:
            self.host.history(state.native, name)
            self.event(state.native)
            p = self.host.read(state.native)
            self._verify(state.native)
            return self._autosave(state.native, p, {**state.binding(p), "history": name})
        if name == "retry_save":
            return self._autosave(state.native, p, binding)
        if name == "save":
            return {**binding, **self.host.save(state.native, p)}
        if not self.outputs:
            raise ToolError("WORKER_UNAVAILABLE", "Output worker is not available.")
        if name == "render":
            return self.outputs.start(name, owner, state.native, p, binding, compiled, recipe=recipe)
        return self.outputs.start(name, owner, state.native, p, binding, compiled)

    def render_local(self, binding, options, artwork=None, sample=None, *, temporary=False):
        """Trusted UI only. Image paths are never fields on the tool wire."""
        state, project, current = self._find(LOCAL, binding, bound=True)
        compiled = self._verify(state.native, render=True)
        recipe = render_settings(options, compiled, local=True)
        if ("sample_width_mm" in recipe) != (sample is not None):
            raise ToolError("INVALID_INPUT", "Select a material sample first.")
        return self.outputs.start("render", LOCAL, state.native, project, current, compiled,
                                  recipe=recipe, artwork=artwork, sample=sample, temporary=temporary)

    def invoke(self, name, args, owner=LOCAL):
        try:
            if name not in TOOLS:
                raise ToolError("UNKNOWN_TOOL", "Read capabilities for supported engineering tools.")
            check(TOOLS[name][1], args)
            return success(self._dispatch(name, args, owner))
        except ToolError as exc:
            return failure(exc.code, str(exc), exc.retryable)
        except (DesignError, ValueError) as exc:
            return failure("INVALID_INPUT", str(exc))
        except (OSError, sqlite3.Error):
            return failure("STORAGE_ERROR", "Local storage or a worker is unavailable. Check operation status before retrying.", True)
        except Exception:
            logging.exception("FormaMill tool failed: %s", name)
            return failure("INTERNAL_ERROR", "The operation could not finish. Check operation status before retrying.", True)
