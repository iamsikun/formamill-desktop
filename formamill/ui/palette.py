"""The command palette, Qt-free (section 5, point 1).

Short words match commands, cabinets and boards. A sentence reads as a request for an AI client: the palette can copy
it with the project context, or start a connection. FormaMill itself never sends anything to a model.
"""
from __future__ import annotations

import re

from .catalog import FAMILY, board_name, name
from .strings import add, text

add({
    "pal.commands": ("Commands", "命令", "命令"),
    "pal.objects": ("In this project", "本工程中", "本工程中"),
    "pal.matching": ("Matching commands", "匹配的命令", "匹配的命令"),
    "pal.copy": ("Copy this request for your AI client", "复制这项请求给 AI 客户端", "複製這項請求給 AI 用戶端"),
    "pal.connect": ("Connect an AI client…", "连接 AI 客户端…", "連線 AI 用戶端…"),
    "pal.clients": ("Claude Code, Codex and other MCP clients read and propose. You approve here.",
                    "Claude Code、Codex 等 MCP 客户端可读取并提议，由您在此批准。",
                    "Claude Code、Codex 等 MCP 用戶端可讀取並提議，由您在此核准。"),
    "pal.foot": ("↑↓ move · ↵ run", "↑↓ 移动 · ↵ 执行", "↑↓ 移動 · ↵ 執行"),
    "pal.count": ("{n} commands", "{n} 个命令", "{n} 個命令"),
    "pal.placeholder": ("Search commands, cabinets and boards", "搜索命令、柜体和板件", "搜尋命令、櫃體和板件"),
    "chip.revision": ("rev {rev}", "修订 {rev}", "修訂 {rev}"),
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


def search(query, commands, project=None, compiled=None, lang="en", *, clients=0, limit=8):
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
    if sentence:
        rows.append({"group": "", "kind": "copy", "id": "copy", "label": text("pal.copy", lang), "hint": ""})
    if query.strip() and not clients:
        rows.append({"group": "", "kind": "connect", "id": "connect", "label": text("pal.connect", lang), "hint": ""})
    return rows
