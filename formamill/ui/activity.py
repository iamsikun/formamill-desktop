"""The Activity panel's model, Qt-free: one history joining your own edits (native transactions), assistant
conversation turns and proposals, and external clients' approvals and receipts. "You", "Assistant (approved by you)"
and "<client> (approved by you)" are treated the same way; undo is the engine's history for all of them."""
from __future__ import annotations

from dataclasses import dataclass, field
import time

from .strings import add, text

add({
    "who.you": ("You", "您", "您"),
    "who.assistant": ("Assistant", "助手", "助手"),
    "who.assistant_approved": ("Assistant (approved by you)", "助手（经您批准）", "助手（經您核准）"),
    "who.client_approved": ("{client} (approved by you)", "{client}（经您批准）", "{client}（經您核准）"),
    "who.client": ("{client}", "{client}", "{client}"),
    "act.filter.all": ("All", "全部", "全部"),
    "act.filter.assistant": ("Assistant", "助手", "助手"),
    "act.filter.edits": ("Edits", "编辑", "編輯"),
    "act.undo_row": ("Undid the last change", "撤销了最近的修改", "復原了最近的修改"),
    "act.redo_row": ("Redid a change", "重做了修改", "重做了修改"),
    "act.applied_row": ("Applied: {summary}", "已应用：{summary}", "已套用：{summary}"),
    "act.export_row": ("Reference job exported, rev {rev}", "已导出参考工单，修订 {rev}", "已匯出參考工單，修訂 {rev}"),
    "act.empty": ("Your edits and the assistant's proposals appear here, newest last.",
                  "您的编辑和助手的提议会显示在这里，最新的在最后。", "您的編輯和助手的提議會顯示在這裡，最新的在最後。"),
    "act.client_waiting": ("{client} is waiting: {summary}", "{client} 正在等待：{summary}", "{client} 正在等待：{summary}"),
    "act.review": ("Review", "审阅", "審閱"),
    "act.pending": ("{n} pending · {m} waiting", "{n} 项待审阅 · {m} 项等待", "{n} 項待審閱 · {m} 項等待"),
})
KINDS = ("edit", "ask", "answer", "proposal", "receipt", "history", "output", "client")


@dataclass
class Entry:
    kind: str
    who: str                 # "you", "assistant", "assistant_approved", "client", "client_approved"
    text: str
    client: str | None = None
    revision: str | None = None
    at: float | None = field(default_factory=time.time)
    proposal: str | None = None
    steps: list | None = None    # a multi-step plan: [{"label": ..., "included": bool}]
    key: str | None = None       # an interface string rendered in the current language (instead of stored text)
    values: dict | None = None


class ActivityLog:
    def __init__(self, limit=400):
        self.entries = []
        self.limit = limit

    def add(self, entry):
        self.entries = [*self.entries[-(self.limit - 1):], entry]
        return entry

    def edit(self, summary, revision):
        return self.add(Entry("edit", "you", summary, revision=revision))

    def load_conversation(self, rows):
        """Rows of an earlier session (``design_agent.Conversation``), oldest first, without timestamps."""
        mapping = {"user": ("ask", "you"), "answer": ("answer", "assistant"), "clarify": ("answer", "assistant"),
                   "propose": ("proposal", "assistant"), "receipt": ("receipt", "assistant_approved"),
                   "history": ("history", "you"), "error": ("answer", "assistant")}
        for row in rows:
            if row.get("kind") not in mapping:
                continue
            kind, who = mapping[row["kind"]]
            body = row.get("text") or ""
            if row["kind"] == "receipt":
                data = row.get("data") or {}
                if data.get("application") != "applied":
                    continue
                body = data.get("after_revision", "")[:6]
            if row["kind"] == "history":
                body = "undo" if (row.get("data") or {}).get("history") == "undo" else "redo"
            self.add(Entry(kind, who, body, at=None, proposal=row.get("proposal")))

    def visible(self, filter_="all"):
        if filter_ == "assistant":
            return [e for e in self.entries if e.who != "you" or e.kind == "ask"]
        if filter_ == "edits":
            return [e for e in self.entries if e.kind in ("edit", "history", "receipt", "output")]
        return list(self.entries)


def who_label(entry, lang="en"):
    key = {"you": "who.you", "assistant": "who.assistant", "assistant_approved": "who.assistant_approved",
           "client": "who.client", "client_approved": "who.client_approved"}[entry.who]
    return text(key, lang, client=entry.client or "") if "client" in entry.who else text(key, lang)


def row_text(entry, lang="en"):
    if entry.key:
        return text(entry.key, lang, **(entry.values or {}))
    if entry.kind == "history":
        return text("act.undo_row" if entry.text == "undo" else "act.redo_row", lang)
    if entry.kind == "receipt":
        return text("act.applied_row", lang, summary=entry.text)
    if entry.kind == "output":
        return text("act.export_row", lang, rev=(entry.revision or "")[:6])
    return entry.text


def is_conversation(entry):
    """Text a person or the model wrote (shown as written, in whatever language it was written)."""
    return entry.key is None and entry.kind in ("ask", "answer", "proposal", "client", "edit", "receipt")


def time_label(entry):
    return time.strftime("%H:%M", time.localtime(entry.at)) if entry.at else ""
