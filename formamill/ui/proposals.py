"""Proposal states (section 5), Qt-free. Every proposal, whatever its source, is in exactly one state, and the card
offers only that state's actions. The card never claims more than the kernel computed.

Inputs are plain facts: the service's ``status`` and ``consequences``, the operation receipt, and what the
desktop knows (working, needs a detail). ``card()`` returns what the review card shows.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time

from .strings import S, add, text

STATES = ("working", "needs_detail", "ready", "cant_apply", "out_of_date", "approved_waiting", "applied",
          "applied_not_saved", "unknown")
add({
    "prop.tag.working": ("Working", "处理中", "處理中"),
    "prop.tag.needs_detail": ("Needs a detail", "需要补充", "需要補充"),
    "prop.tag.ready": ("Ready to review", "待审阅", "待審閱"),
    "prop.tag.waiting_for_you": ("Waiting for you", "等待您确认", "等待您確認"),
    "prop.tag.cant_apply": ("Can't apply", "无法应用", "無法套用"),
    "prop.tag.out_of_date": ("Out of date", "已过期", "已過期"),
    "prop.tag.approved_waiting": ("Approved", "已批准", "已核准"),
    "prop.tag.applied": ("Applied", "已应用", "已套用"),
    "prop.tag.applied_not_saved": ("Applied · not saved", "已应用 · 未保存", "已套用 · 未儲存"),
    "prop.tag.unknown": ("Result unknown", "结果未知", "結果未知"),
    "prop.src.assistant": ("Assistant · {where}", "助手 · {where}", "助手 · {where}"),
    "prop.src.fix": ("Fix", "修复", "修復"),
    "prop.src.client": ("{client}", "{client}", "{client}"),
    "prop.based_on": ("based on rev {rev}", "基于修订 {rev}", "基於修訂 {rev}"),
    "prop.working.body": ("The request is pinned to rev {rev} and {selection}; changing the selection now does not retarget it.",
                          "请求已固定在修订 {rev} 和 {selection}；现在更改选择不会改变目标。",
                          "請求已固定在修訂 {rev} 和 {selection}；現在更改選取不會改變目標。"),
    "prop.nothing_selected": ("no selection", "未选择对象", "未選取物件"),
    "prop.envelope": ("Envelope preview", "外形预览", "外形預覽"),
    "prop.effect.boards": ("{changed} boards changed, {added} added, {removed} removed",
                           "{changed} 块板件有改动，新增 {added}，删除 {removed}",
                           "{changed} 塊板件有改動，新增 {added}，刪除 {removed}"),
    "prop.effect.sheets": ("sheets {before} → {after}", "原板 {before} → {after}", "原板 {before} → {after}"),
    "prop.effect.quote": ("quote {currency} {before} → {after}", "报价 {currency} {before} → {after}", "報價 {currency} {before} → {after}"),
    "prop.effect.issues": ("{added} new issues, {resolved} resolved", "新增问题 {added}，解决 {resolved}", "新增問題 {added}，解決 {resolved}"),
    "prop.not_calculated": ("{what}: not calculated for this preview", "{what}：此预览未计算", "{what}：此預覽未計算"),
    "prop.what.sheets": ("Sheets", "原板", "原板"),
    "prop.what.quote": ("Quote", "报价", "報價"),
    "prop.out_of_date.body": ("The project changed after this proposal (now rev {now}). It was built on rev {rev}, so it cannot be applied as it is.",
                              "此提议之后工程已变更（现为修订 {now}）。它基于修订 {rev}，无法直接应用。",
                              "此提議之後工程已變更（現為修訂 {now}）。它基於修訂 {rev}，無法直接套用。"),
    "prop.cant_apply.body": ("{issue} on {subject}. The proposal stays here for inspection.",
                             "{subject} 出现 {issue}。提议保留以供检查。", "{subject} 出現 {issue}。提議保留以供檢查。"),
    "prop.approved.body": ("Nothing has run yet. The result appears here when FormaMill receives the operation receipt.",
                           "尚未执行。FormaMill 收到操作回执后，结果会显示在这里。", "尚未執行。FormaMill 收到操作回執後，結果會顯示在這裡。"),
    "prop.external.body": ("Approving lets {client} apply this exact change once. It cannot change anything else.",
                           "批准后，{client} 只能应用这一项修改一次，不能更改其他内容。", "核准後，{client} 只能套用這一項修改一次，不能更改其他內容。"),
    "prop.render.body": ("Allow {client} to render this revision once and read the resulting images. The design stays unchanged.",
                         "允许 {client} 按上述设置渲染一次并读取图片。工程和拆单保持不变。",
                         "允許 {client} 按以上設定算圖一次並讀取圖片。工程和拆單保持不變。"),
    "prop.action.wait": ("Waiting for {client} to repeat the approved request.",
                         "等待 {client} 重新发送已批准的请求。", "等待 {client} 重新傳送已核准的請求。"),
    "prop.applied.body": ("The change is in the model as rev {rev}. Undo reverses it in one step.",
                          "修改已进入模型，修订 {rev}。撤销可一步还原。", "修改已進入模型，修訂 {rev}。復原可一步還原。"),
    "prop.not_saved.body": ("Saving to {path} failed: {reason}. The edit stays in the open document until you save or undo it.",
                            "保存到 {path} 失败：{reason}。修改仍在打开的文档中，直到保存或撤销。",
                            "儲存到 {path} 失敗：{reason}。修改仍在開啟的文件中，直到儲存或復原。"),
    "prop.unknown.body": ("FormaMill lost track while applying. It will not retry on its own. Check History before asking again, so the change is not made twice.",
                          "FormaMill 在应用时失去跟踪，不会自动重试。再次请求前请先查看历史，以免重复修改。",
                          "FormaMill 在套用時失去追蹤，不會自動重試。再次請求前請先查看歷史，以免重複修改。"),
    "act.cancel": ("Cancel", "取消", "取消"), "act.apply": ("Apply", "应用", "套用"),
    "act.approve_for": ("Approve for {client}", "批准给 {client}", "核准給 {client}"),
    "act.edit_values": ("Edit values", "修改数值", "修改數值"), "act.discard": ("Discard", "放弃", "放棄"),
    "act.decline": ("Decline", "拒绝", "拒絕"), "act.show_it": ("Show it", "定位", "定位"),
    "act.reevaluate": ("Re-evaluate on rev {rev}", "在修订 {rev} 上重新评估", "在修訂 {rev} 上重新評估"),
    "act.withdraw": ("Withdraw approval", "撤回批准", "撤回核准"), "act.undo": ("Undo", "撤销", "復原"),
    "act.save_again": ("Save again", "重新保存", "重新儲存"), "act.save_as": ("Save As…", "另存为…", "另存為…"),
    "act.history": ("Open History", "打开历史", "開啟歷史"), "act.choose": ("Choose", "选择", "選擇"),
    "act.edit_request": ("Edit the request", "修改请求", "修改請求"),
    "prop.footer": ("Based on rev {rev} · envelope preview · applies as one undoable step",
                    "基于修订 {rev} · 外形预览 · 作为一步可撤销操作应用", "基於修訂 {rev} · 外形預覽 · 作為一步可復原操作套用"),
    "prop.high_risk": ("Changes the manufacturing scope: Apply asks for a second confirmation. Accepting it is not a factory approval.",
                       "将更改制造范围：应用时需要再次确认。接受并不等于工厂批准。", "將更改製造範圍：套用時需要再次確認。接受並不等於工廠核准。"),
})
TONE = {"working": "n", "needs_detail": "w", "ready": "p", "cant_apply": "e", "out_of_date": "w",
        "approved_waiting": "n", "applied": "ok", "applied_not_saved": "w", "unknown": "e"}
ACTIONS = {
    "working": ["cancel"], "needs_detail": ["choose", "edit_request"],
    "ready": ["apply", "edit_values", "discard"], "cant_apply": ["show_it", "edit_values", "discard"],
    "out_of_date": ["reevaluate", "discard"], "approved_waiting": ["withdraw"], "applied": ["undo"],
    "applied_not_saved": ["save_again", "save_as", "undo"], "unknown": ["history"],
}


@dataclass
class Record:
    """What the desktop tracks about one request or proposal."""
    source: str                        # "assistant", "fix" or "client"
    owner: str = "desktop"
    client: str | None = None          # display name of an external client
    where: str = "local model"         # where an assistant request went
    pinned_revision: str | None = None
    pinned_selection: tuple = ()
    phase: str | None = None           # while working: what it is doing
    question: str | None = None
    choices: tuple = ()
    proposal: dict | None = None       # the service's public proposal
    action: tuple | None = None        # revision-bound external action, with no editing proposal
    summary: str | None = None
    receipt: dict | None = None
    save_failure: tuple | None = None  # (path, reason)
    created: float = field(default_factory=time.time)


def state(record, status=None):
    """The one state a record is in. ``status`` is ``Service.status`` for its proposal, when there is one."""
    if record.receipt is not None:
        application = record.receipt.get("application")
        if application == "unknown":
            return "unknown"
        if application == "applied":
            if record.save_failure or record.receipt.get("autosave") == "failed":
                return "applied_not_saved"
            return "applied"
    if record.question:
        return "needs_detail"
    if record.proposal is None and not record.action:
        return "working"
    s = (status or {}).get("state", "ready")
    if s == "expired":
        return "out_of_date"
    return s if s in STATES else "ready"


def card(record, status=None, consequences=None, lang="en"):
    """Everything the review card shows for a record."""
    st = state(record, status)
    rev = (record.pinned_revision or (record.proposal or {}).get("binding", {}).get("revision") or "")[:6]
    external = record.source == "client"
    client = record.client or "client"
    src = (text("prop.src.client", lang, client=client) if external else
           text("prop.src.fix", lang) if record.source == "fix" else text("prop.src.assistant", lang, where=record.where))
    tag_key = "waiting_for_you" if (external and st == "ready") else st
    body, effects = "", []
    if st == "working":
        selection = ", ".join(record.pinned_selection) or text("prop.nothing_selected", lang)
        body = text("prop.working.body", lang, rev=rev, selection=selection)
    elif st == "needs_detail":
        body = record.question
    elif st in ("ready", "approved_waiting") or st == "cant_apply":
        effects = effect_lines(consequences, lang)
        body = text("prop.approved.body", lang) if st == "approved_waiting" else (
            text("prop.external.body", lang, client=client) if external else "")
        if record.action and st == "approved_waiting":
            body = text("prop.action.wait", lang, client=client)
        elif record.action and record.action[0] == "render":
            body = text("prop.render.body", lang, client=client)
        if st == "cant_apply":
            blocker = ((status or {}).get("blockers") or [{}])[0]
            body = text("prop.cant_apply.body", lang, issue=blocker.get("code", "?"), subject=blocker.get("subject", "?"))
    elif st == "out_of_date":
        now = ((status or {}).get("current_revision") or "")[:6]
        body = text("prop.out_of_date.body", lang, now=now or "?", rev=rev)
    elif st == "applied":
        body = text("prop.applied.body", lang, rev=((record.receipt or {}).get("after_revision") or "")[:6])
    elif st == "applied_not_saved":
        path, reason = record.save_failure or ("", "autosave failed")
        body = text("prop.not_saved.body", lang, path=path, reason=reason)
    elif st == "unknown":
        body = text("prop.unknown.body", lang)
    actions = []
    for key in ACTIONS[st]:
        if record.action and key == "edit_values":
            continue
        if key == "apply" and external:
            actions.append(("approve", text("act.approve_for", lang, client=client)))
        elif key == "discard" and external:
            actions.append(("decline", text("act.decline", lang)))
        elif key == "reevaluate":
            now = ((status or {}).get("current_revision") or "")[:6]
            actions.append((key, text("act.reevaluate", lang, rev=now or "?")))
        elif key == "choose":
            actions.extend(("choose", choice) for choice in record.choices)
        else:
            actions.append((key, text(f"act.{key}", lang)))
    return {"state": st, "tag": text(f"prop.tag.{tag_key}", lang), "tone": TONE[st], "source": src,
            "based_on": text("prop.based_on", lang, rev=rev) if rev else "", "title": record.summary or "",
            "body": body, "effects": effects, "actions": actions,
            "high_risk": text("prop.high_risk", lang) if (record.proposal or {}).get("high_risk") else None,
            "footer": text("prop.footer", lang, rev=rev) if st == "ready" and not record.action else "",
            "primary": actions[0][0] if actions and st in ("ready", "out_of_date", "applied_not_saved", "unknown") else None}


def effect_lines(consequences, lang="en"):
    """Consequence lines from ``Service.consequences``; anything not computed says so instead of guessing."""
    if not consequences:
        return [text("prop.not_calculated", lang, what=text(f"prop.what.{w}", lang)) for w in ("sheets", "quote")]
    lines = [text("prop.envelope", lang), text("prop.effect.boards", lang, **consequences["boards"])]
    if any(consequences.get("visual", {}).values()):
        from . import visuals  # noqa: F401 (its strings)
        lines.append(text("prop.effect.visual", lang, **consequences["visual"]))
    sheets = consequences.get("sheets")
    lines.append(text("prop.effect.sheets", lang, **sheets) if sheets else
                 text("prop.not_calculated", lang, what=text("prop.what.sheets", lang)))
    quote = consequences.get("quote")
    if quote:
        lines.append(text("prop.effect.quote", lang, currency=quote["currency"], before=quote["before"], after=quote["after"]))
    else:
        lines.append(text("prop.not_calculated", lang, what=text("prop.what.quote", lang)))
    issues = consequences.get("issues", {})
    lines.append(text("prop.effect.issues", lang, added=issues.get("added", 0) + issues.get("worsened", 0),
                      resolved=issues.get("resolved", 0)))
    return lines


FIELD_NAMES = {"width": ("width", "宽度", "寬度"), "depth": ("depth", "深度", "深度"), "height": ("height", "高度", "高度"),
               "thickness": ("board thickness", "板厚", "板厚"), "back": ("back", "背板", "背板"), "toe": ("toe", "踢脚", "踢腳"),
               "gap": ("gap", "门缝", "門縫"), "doors": ("doors", "门", "門"), "drawers": ("drawers", "抽屉", "抽屜"),
               "material": ("body material", "柜体材质", "櫃體材質"), "front_material": ("front material", "门板材质", "門板材質"),
               "grain": ("grain", "纹理", "紋理"), "origin": ("position", "位置", "位置"), "turn": ("rotation", "旋转", "旋轉"),
               "mirror": ("mirrored", "镜像", "鏡像"), "manufacturing_scope": ("cut list", "拆单范围", "拆單範圍")}
add({f"field.{k}": v for k, v in FIELD_NAMES.items()})


def summarize(proposal, lang="en"):
    """A one-line summary from the field diff: ``center width 1000 → 1100``."""
    from .units import format_length
    from .production import KEYS, summary_parts as production_parts
    from .visuals import summary_parts
    fields = proposal["change"]["fields"]
    parts, visual = summary_parts(fields, lang)
    made, production = production_parts(fields, lang)
    parts, visual = parts + made, visual + production
    parts, extra = parts[:4], max(0, len(parts) - 4)
    rest = [row for row in fields if row["field"][0] not in ("decor", "look", "models", "staging", "limits") and "fittings" not in row["field"]]
    rest = [row for row in rest if row["field"][0] not in KEYS]
    shown = 0
    for row in rest[:4]:
        path = row["field"]
        before, after = row["before"], row["after"]
        if isinstance(before, int) and isinstance(after, int) and path[-1] in (
                "width", "depth", "height", "thickness", "back", "toe", "gap") or "shelves" in path:
            before, after = format_length(before) if isinstance(before, int) else before, format_length(after) if isinstance(after, int) else after
        if isinstance(before, (dict, list)) or isinstance(after, (dict, list)):
            continue
        field = text(f"field.{path[-1]}", lang) if f"field.{path[-1]}" in S else path[-1]
        parts.append(f"{path[1] if len(path) > 2 else path[0]} {field} {before} → {after}")
        shown += 1
    extra += len(fields) - visual - shown
    return "; ".join(parts) + (f" (+{extra})" if extra > 0 else "")


add({
    "action.export_job": ("Export reference job", "导出参考工单", "匯出參考工單"),
    "action.render": ("Render the design", "渲染工程", "算圖工程"),
    "action.look": ("Draw up to {n} small pictures to check its ideas. They stay on this computer and change nothing. Saving, "
                    "exporting and edits still ask each time.",
                    "绘制最多 {n} 张小图来检查方案。图片留在本机，不改动工程。保存、导出和修改仍需逐次批准。",
                    "繪製最多 {n} 張小圖來檢查方案。圖片留在本機，不改動工程。儲存、匯出和修改仍需逐次核准。"),
    "status.drafts": ("{n} drafts left · Stop", "草图余 {n} 张 · 停止", "草圖餘 {n} 張 · 停止"),
    "action.save": ("Save the project", "保存工程", "儲存工程"),
    "action.undo": ("Undo the last edit", "撤销最近编辑", "復原最近編輯"),
    "action.redo": ("Redo the last edit", "重做最近编辑", "重做最近編輯"),
    "client.generic": ("Client {id}", "客户端 {id}", "用戶端 {id}"),
    "pending.title": ("Pending change · {n} cabinets", "待应用修改 · {n} 个柜体", "待套用修改 · {n} 個櫃體"),
    "pending.title.one": ("Pending change · 1 cabinet", "待应用修改 · 1 个柜体", "待套用修改 · 1 個櫃體"),
    "pending.sub": ("From {source}. Edit any value before you apply; each edit is checked again.",
                    "来自{source}。应用前可修改任何数值；每次修改都会重新检查。", "來自{source}。套用前可修改任何數值；每次修改都會重新檢查。"),
    "pending.was": ("was {value}", "原为 {value}", "原為 {value}"),
    "pending.why": ("Why these cabinets", "为何选择这些柜体", "為何選擇這些櫃體"),
    "assist.model_settings": ("Model settings…", "模型设置…", "模型設定…"),
    "assist.connect": ("Connect an AI client…", "连接 AI 客户端…", "連線 AI 用戶端…"),
    "assist.disconnect": ("Disconnect clients", "断开客户端", "中斷用戶端"),
    "assist.busy": ("Wait for the current request or cancel it.", "请等待当前请求，或先取消。", "請等待目前請求，或先取消。"),
    "assist.reading": ("Reading {n} cabinets", "正在读取 {n} 个柜体", "正在讀取 {n} 個櫃體"),
    "assist.no_change": ("No change", "无修改", "無修改"),
    "assist.autosave_failed": ("autosave failed", "自动保存失败", "自動儲存失敗"),
    "assist.approved_for": ("Approved for {client}", "已批准给 {client}", "已核准給 {client}"),
    "assist.keep_one": ("Keep at least one step.", "至少保留一步。", "至少保留一步。"),
    "assist.after": ("After", "修改后", "修改後"),
    "assist.before": ("Before", "修改前", "修改前"),
    "assist.hold": ("Hold \\ to compare", "按住 \\ 对比", "按住 \\ 對比"),
    "choice.this_one": ("Only this one", "只改这一个", "只改這一個"),
    "choice.all_linked": ("All linked cabinets", "所有联动柜体", "所有聯動櫃體"),
    "choice.unit": ("{n} {unit}", "{n} {unit}", "{n} {unit}"),
})
_UNIT_ZH = {"mm": "毫米", "cm": "厘米", "in": "英寸"}


def clarify_choices(question, turns, lang="en"):
    """Turn a clarification into choice buttons: (button label, text appended to the request).

    The appended texts are phrased so the kernel's own scope and unit rules read them (``screen_request``,
    ``require_units``): nothing is guessed, the person picks."""
    q = (question or "").casefold()
    if "linked" in q or "联动" in q or "聯動" in q:
        # Each answer is a request of its own (an edit verb plus the scope), so the kernel's request screen reads it
        # as an edit and its scope rules pick the scope.
        return [(text("choice.this_one", lang), "only change this one" if lang == "en" else "只改这一个"),
                (text("choice.all_linked", lang), "change all linked copies" if lang == "en" else "所有联动都改")]
    if "unit" in q or "单位" in q or "單位" in q:
        import re
        last = (turns or [""])[-1]
        numbers = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)(?!\s*(?:mm|cm|in|毫米|厘米|公分|英寸|[\d.]))", last)
        if numbers:
            n = numbers[-1]
            return [(text("choice.unit", lang, n=n, unit=u if lang == "en" else _UNIT_ZH[u]), f"{n} {u}")
                    for u in ("mm", "cm", "in")]
    return []
