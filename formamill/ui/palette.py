"""The command and ask palette, Qt-free (section 5, point 1).

Short words match commands, cabinets and boards; a matching command always ranks first, and Enter on a command never
sends anything to a model. A sentence adds an explicit "Ask the assistant" row naming where it goes. With no model set
up, the ask row is "Set up the assistant…" and everything else works the same.
"""
from __future__ import annotations

import re

from .catalog import FAMILY, board_name, name
from .strings import add, text

add({
    "pal.commands": ("Commands", "命令", "命令"),
    "pal.objects": ("In this project", "本工程中", "本工程中"),
    "pal.matching": ("Matching commands", "匹配的命令", "匹配的命令"),
    "pal.ask": ("Ask the assistant about “{q}”", "就“{q}”询问助手", "就「{q}」詢問助手"),
    "pal.ask.sentence": ("Ask the assistant to propose this change", "请助手提出这项修改", "請助手提出這項修改"),
    "pal.setup": ("Set up the assistant…", "设置助手…", "設定助手…"),
    "pal.where.local": ("Local model · nothing leaves this computer", "本地模型 · 数据不离开本机", "本機模型 · 資料不離開本機"),
    "pal.where.cloud": ("{provider} · the request and project context are sent to {provider}",
                        "{provider} · 请求和工程上下文将发送给 {provider}", "{provider} · 請求和工程內容將傳送給 {provider}"),
    "pal.where.off": ("No model set up · commands only", "未设置模型 · 仅命令", "未設定模型 · 僅命令"),
    "pal.approval": ("Proposals need your approval", "提议需经您批准", "提議需經您核准"),
    "pal.foot": ("↑↓ move · ↵ run · Tab ask", "↑↓ 移动 · ↵ 执行 · Tab 提问", "↑↓ 移動 · ↵ 執行 · Tab 提問"),
    "pal.count": ("{n} commands", "{n} 个命令", "{n} 個命令"),
    "pal.placeholder": ("Search commands, cabinets and boards, or ask", "搜索命令、柜体和板件，或提问", "搜尋命令、櫃體和板件，或提問"),
    "chip.selection": ("Selection: {ids}", "选择：{ids}", "選取：{ids}"),
    "chip.run": ("{run}", "{run}", "{run}"),
    "chip.revision": ("rev {rev}", "修订 {rev}", "修訂 {rev}"),
    "chip.remove": ("Remove {what} from the request", "从请求中移除 {what}", "從請求中移除 {what}"),
    "pal.go": ("Go to {stage}", "前往{stage}", "前往{stage}"),
    "pal.insert": ("Insert {family}", "插入{family}", "插入{family}"),
    "pal.issues": ("{n} issues", "{n} 个问题", "{n} 個問題"),
})


def is_sentence(query):
    """Several words, or Chinese text longer than a short name, reads as a request rather than a search."""
    q = query.strip()
    if re.search(r"[㐀-鿿]", q):
        return len(q) >= 5
    return len(q.split()) >= 3


def _score(query, label):
    q, l = query.casefold().strip(), label.casefold()
    if not q:
        return 1
    if l.startswith(q):
        return 100 - len(l) / 100
    if q in l:
        return 60 - l.index(q) / 100
    words = q.split()
    if words and all(w in l for w in words):
        return 40
    # initials, e.g. "ec" for "Edge banding … current"
    initials = "".join(part[0] for part in re.split(r"[\s/·]+", l) if part)
    if initials.startswith(q.replace(" ", "")):
        return 30
    return 0


def search(query, commands, project=None, compiled=None, lang="en", *, assistant="off", provider=None, limit=8):
    """Rows for the palette, in display order. ``commands`` is [(id, label, key hint)]."""
    rows = []
    ranked = sorted(((s, cid, label, hint) for cid, label, hint in commands if (s := _score(query, label)) > 0),
                    key=lambda r: -r[0])
    sentence = is_sentence(query)
    group = text("pal.matching" if sentence else "pal.commands", lang)
    for _s, cid, label, hint in ranked[: (3 if sentence else limit)]:
        rows.append({"group": group, "kind": "command", "id": cid, "label": label, "hint": hint})
    if project is not None and query.strip() and not sentence:
        issues = {}
        for row in (compiled or {}).get("issues", []):
            issues[row["subject"]] = issues.get(row["subject"], 0) + 1
        objects = []
        for iid, item in project["instances"].items():
            shape = project["definitions"][item["definition"]]
            label = f"{iid} · {name(FAMILY, shape['family'], lang)}"
            if (s := max(_score(query, iid), _score(query, label))) > 0:
                objects.append((s, {"kind": "cabinet", "id": iid, "label": label, "hint": ""}))
        for part in (compiled or {}).get("parts", []):
            label = f"{part['module_id']} / {board_name(part['role'], lang)}"
            if (s := max(_score(query, part["part_id"]), _score(query, label))) > 0:
                objects.append((s - 5, {"kind": "board", "id": part["part_id"], "label": label, "hint": ""}))
        for _s, row in sorted(objects, key=lambda r: -r[0])[:limit]:
            n = issues.get(row["id"], 0)
            rows.append({**row, "group": text("pal.objects", lang),
                         "hint": text("pal.issues", lang, n=n) if n else ""})
    if query.strip():
        if assistant == "off":
            rows.append({"group": "", "kind": "setup", "id": "setup", "label": text("pal.setup", lang), "hint": ""})
        else:
            label = text("pal.ask.sentence", lang) if sentence else text("pal.ask", lang, q=query.strip())
            ask = {"group": "", "kind": "ask", "id": "ask", "label": label, "hint": "↵" if sentence else "Tab"}
            # A command always ranks first; a sentence puts the ask row above the (fewer) matching commands.
            rows = ([ask] + rows) if sentence and not ranked else rows + [ask] if not sentence else [ask] + rows
    return rows


def destination(assistant, provider=None, lang="en"):
    if assistant == "off":
        return text("pal.where.off", lang)
    if assistant == "cloud":
        return text("pal.where.cloud", lang, provider=provider or "cloud")
    return text("pal.where.local", lang)


def context_chips(selection, run_label, revision, lang="en"):
    chips = []
    if selection:
        chips.append(("selection", text("chip.selection", lang, ids=", ".join(selection[:3]) + ("…" if len(selection) > 3 else ""))))
    if run_label:
        chips.append(("run", text("chip.run", lang, run=run_label)))
    if revision:
        chips.append(("revision", text("chip.revision", lang, rev=revision[:6])))
    return chips
