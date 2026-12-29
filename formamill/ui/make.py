"""Quote and Make models, Qt-free: the cut list grouped by material with edge glyphs, holes, sheet and status; sheet
layouts at scale; output entries bound to a revision; and the quote summary. Everything reads the compile, nesting
and quotation results; nothing here changes the project."""
from __future__ import annotations

import time

from ..nesting import make_parts, plan
from ..starter import stock as catalogue_stock
from ..production import router_layout
from ..quotation import estimate
from .catalog import MATERIAL, board_name, name
from .issues import label as issue_label
from .strings import S, add, text
from .units import format_length

add({
    "cut.title": ("{parts} parts · {sheets} sheets · grouped by material", "{parts} 块板件 · {sheets} 张原板 · 按材料分组",
                  "{parts} 塊板件 · {sheets} 張原板 · 按材料分組"),
    "cut.group": ("{parts} parts · {sheets} sheets · {used}% used", "{parts} 块 · {sheets} 张 · 利用率 {used}%",
                  "{parts} 塊 · {sheets} 張 · 利用率 {used}%"),
    "cut.col.part": ("Part", "板件编号", "板件編號"), "cut.col.board": ("Board", "板件", "板件"),
    "cut.col.length": ("Length", "长", "長"), "cut.col.width": ("Width", "宽", "寬"), "cut.col.qty": ("Qty", "数量", "數量"),
    "cut.col.edges": ("Edges", "封边", "封邊"), "cut.col.holes": ("Holes", "孔槽", "孔槽"), "cut.col.sheet": ("Sheet", "原板", "原板"),
    "cut.col.status": ("Status", "状态", "狀態"),
    "status.ready": ("Ready", "就绪", "就緒"), "status.edges": ("Edges not set", "封边未设置", "封邊未設定"),
    "status.thickness": ("Thickness assumed", "板厚为默认", "板厚為預設"), "status.machining": ("Holes not set", "孔位未设置", "孔位未設定"),
    "status.unplaced": ("Does not fit stock", "原板放不下", "原板放不下"),
    "cut.unplaced": ("not placed", "未排入", "未排入"),
    "cut.calculating": ("Calculating…", "计算中…", "計算中…"),
    "cut.group.pending": ("{parts} parts · sheets being calculated", "{parts} 块 · 正在计算排版", "{parts} 塊 · 正在計算排版"),
    "cut.title.pending": ("{parts} parts · calculating sheets…", "{parts} 块板件 · 正在计算排版…", "{parts} 塊板件 · 正在計算排版…"),
    "sheet.caption": ("{id} · {material} · {used}%", "{id} · {material} · {used}%", "{id} · {material} · {used}%"),
    "make.scope": ("In this job", "本次工单", "本次工單"),
    "make.scope.sum": ("{n} of {total}", "{n}/{total}", "{n}/{total}"),
    "make.stock": ("Sheet stock", "原板", "原板"),
    "make.stock.hint": ("Reference values. Confirm stock and kerf with the shop.", "参考值。请与工厂确认原板和锯缝。",
                        "參考值。請與工廠確認原板和鋸縫。"),
    "make.stock.own": ("Cut from the maker's own sheet, not the size above: {names}.", "以下板材按厂家原板尺寸排版，不使用上面的尺寸：{names}。",
                       "以下板材按廠家原板尺寸排版，不使用上面的尺寸：{names}。"),
    "make.materials": ("Materials", "材料", "材料"),
    "make.material.sheets": ("{n} sheets", "{n} 张", "{n} 張"),
    "make.material.sheet": ("1 sheet", "1 张", "1 張"),
    "cut.group.one": ("{parts} parts · 1 sheet · {used}% used", "{parts} 块 · 1 张 · 利用率 {used}%",
                      "{parts} 塊 · 1 張 · 利用率 {used}%"),
    "make.tab.cut": ("Cut list", "拆单", "拆單"), "make.tab.sheets": ("Sheets", "排版", "排版"),
    "make.job": ("Reference job", "参考工单", "參考工單"),
    "make.revision": ("Revision {rev} · current", "修订 {rev} · 当前", "修訂 {rev} · 目前"),
    "make.contents": ("Contents", "内容", "內容"),
    "make.reference": ("Reference only", "仅供参考", "僅供參考"),
    "make.reference.body": ("Shop rules and the machine profile are not approved, so this job is for review. {missing}",
                            "工艺规则和机台尚未批准，此工单仅供审核。{missing}", "工藝規則和機台尚未核准，此工單僅供審核。{missing}"),
    "make.missing": ("{n} boards still need edge banding.", "仍有 {n} 块板件需要封边。", "仍有 {n} 塊板件需要封邊。"),
    "make.export": ("Export reference package", "导出参考包", "匯出參考包"),
    "make.dxf": ("Export DXF for review", "导出 DXF 复核包", "匯出 DXF 複核包"),
    "make.render": ("Render revision", "渲染此修订", "算圖此修訂"),
    "render.short": ("Render", "渲染", "算圖"),
    "out.view": ("View image", "查看图片", "檢視圖片"),
    "make.stamp": ("The export is stamped with rev {rev}. Any later edit marks it out of date.",
                   "导出文件标有修订 {rev}。之后的任何编辑都会将其标为过期。", "匯出檔案標有修訂 {rev}。之後的任何編輯都會將其標為過期。"),
    "make.outputs": ("Outputs", "输出", "輸出"),
    "make.no_outputs": ("No outputs yet.", "尚无输出。", "尚無輸出。"),
    "make.find": ("Select a row to find the part on its sheet and in the model.", "选择一行，在排版和模型中找到该板件。",
                  "選擇一行，在排版和模型中找到該板件。"),
    "out.state.running": ("Running", "运行中", "執行中"), "out.state.ready": ("Ready", "已完成", "已完成"),
    "out.state.failed": ("Failed", "失败", "失敗"), "out.state.canceled": ("Canceled", "已取消", "已取消"),
    "out.state.unknown": ("Result unknown", "结果未知", "結果未知"), "out.state.canceling": ("Canceling", "正在取消", "正在取消"),
    "out.state.older": ("Older revision", "旧修订", "舊修訂"),
    "out.kind.export_job": ("Reference package", "参考包", "參考包"), "out.kind.render": ("Render", "渲染", "算圖"),
    "out.line": ("{kind} · rev {rev} · {scope} · {time}", "{kind} · 修订 {rev} · {scope} · {time}",
                 "{kind} · 修訂 {rev} · {scope} · {time}"),
    "out.scope": ("{n} cabinets", "{n} 个柜体", "{n} 個櫃體"),
    "out.scope.all": ("all cabinets (draft)", "全部柜体（草稿）", "全部櫃體（草稿）"),
    "out.open": ("Open folder", "打开文件夹", "開啟資料夾"), "out.retry": ("Retry", "重试", "重試"),
    "out.cancel": ("Cancel", "取消", "取消"),
    "quote.title": ("Draft quote", "草稿报价", "草稿報價"),
    "quote.subtotal": ("Priced subtotal", "已定价小计", "已定價小計"),
    "quote.unpriced": ("{n} lines unpriced", "{n} 项未定价", "{n} 項未定價"),
    "quote.excluded": ("{n} operations excluded (invalid)", "排除 {n} 项无效加工", "排除 {n} 項無效加工"),
    "quote.none_excluded": ("No operations excluded", "无排除的加工", "無排除的加工"),
    "quote.unit.m2": ("m²", "平方米", "平方公尺"), "quote.unit.each": ("each", "个", "個"),
    "quote.unit.job": ("job", "项", "項"),
    "quote.col.item": ("Item", "项目", "項目"), "quote.col.qty": ("Quantity", "数量", "數量"), "quote.col.unit": ("Unit", "单位", "單位"),
    "quote.col.rate": ("Rate", "费率", "費率"), "quote.col.amount": ("Amount", "金额", "金額"),
    "quote.rates.hint": ("Type a rate and press Enter; leave it blank to keep the line unpriced. Each change is one undo step.",
                         "输入费率并回车；留空表示不定价。每次修改为一步可撤销操作。", "輸入費率並按 Enter；留空表示不定價。每次修改為一步可復原操作。"),
    "quote.assumption": ("Priced subtotal excludes unpriced lines and invalid operations. Blank area before shop waste.",
                         "已定价小计不含未定价项和无效加工。按开料面积，未计工厂损耗。", "已定價小計不含未定價項和無效加工。按開料面積，未計工廠損耗。"),
    "quote.unpriced_line": ("unpriced", "未定价", "未定價"),
})
EDGE_ORDER = ("y_max", "x_max", "y_min", "x_min")     # top, right, bottom, left of the board drawing


def edge_glyph(edges):
    """A compact edge marker: one character per side (top, right, bottom, left); ▮ banded, · not banded."""
    return "".join("▮" if edges.get(side) else "·" for side in EDGE_ORDER)


def _leaves(node):
    if node["kind"] == "part":
        yield node
    elif node["kind"] == "cut":
        for child in node["children"]:
            yield from _leaves(child)


def sheet_of(layout):
    """part_id -> stock_id from a nesting plan."""
    result = {}
    for sheet in layout["sheets"]:
        for leaf in _leaves(sheet["tree"]):
            result[leaf["part_id"]] = sheet["stock_id"]
    return result


def sheet_usage(sheet):
    used = sum(leaf["rect"][2] * leaf["rect"][3] for leaf in _leaves(sheet["tree"]))
    return round(100 * used / (sheet["width"] * sheet["height"]))


def status_of(row, unplaced):
    if row["part_id"] in unplaced:
        return "unplaced", "err"
    comp = row.get("completeness") or {}
    if comp.get("edges") == "undefined":
        return "edges", "warn"
    if comp.get("machining") == "undefined":
        return "machining", "warn"
    if comp.get("thickness") == "assumed":
        return "thickness", "muted"
    return "ready", "ok"


def layout_for(project, compiled):
    """The reference nesting of a revision (slow on large projects; the Make view computes it off the UI thread).
    ``router`` holds the verified router layout when the project has one."""
    try:
        layout = plan(compiled, project.get("stock_profile"))
    except ValueError:
        layout = {"sheets": [], "unplaced": [{"part_id": r["part_id"]} for r in make_parts(compiled)]}
    if "router_profile" in project:
        try:
            layout["router"] = router_layout(project, compiled)
        except ValueError as exc:
            layout["router"] = {"error": str(exc)}
    return layout


def cut_list(project, compiled, lang="en", units="mm", *, layout=None, compute=True):
    """``layout`` may be passed in (cached); with ``compute=False`` and none, sheets read "Calculating…"."""
    parts = make_parts(compiled)
    pending = layout is None and not compute
    if layout is None and compute:
        layout = layout_for(project, compiled)
    if pending:
        layout = {"sheets": [], "unplaced": []}
    sheets = sheet_of(layout)
    unplaced = {row["part_id"] for row in layout["unplaced"]}
    groups = {}
    for row in sorted(parts, key=lambda r: r["part_id"]):
        status, tone = status_of(row, unplaced)
        groups.setdefault((row["material"], row["blank"][2]), []).append({
            "part_id": row["part_id"], "board": board_name(row["role"], lang),
            "length": format_length(row["blank"][0], units), "width": format_length(row["blank"][1], units),
            "qty": row["quantity"], "edges": edge_glyph(row["edges"]), "holes": len(row["operation_ids"]),
            "sheet": text("cut.calculating", lang) if pending else sheets.get(row["part_id"], text("cut.unplaced", lang)),
            "status": text(f"status.{status}", lang),
            "tone": tone})
    result = []
    for (material, thickness), rows in sorted(groups.items()):
        mine = [s for s in layout["sheets"] if s["material"] == material and s["thickness"] == thickness]
        used = round(sum(sheet_usage(s) for s in mine) / len(mine)) if mine else 0
        if pending:
            result.append({"material": material, "label": f"{name(MATERIAL, material, lang)} · {format_length(thickness)} {text('unit.mm', lang)}",
                           "rows": rows, "summary": text("cut.group.pending", lang, parts=sum(r["qty"] for r in rows))})
            continue
        result.append({"material": material, "label": f"{name(MATERIAL, material, lang)} · {format_length(thickness)} {text('unit.mm', lang)}",
                       "rows": rows,
                       "summary": text("cut.group.one", lang, parts=sum(r["qty"] for r in rows), used=used) if len(mine) == 1
                       else text("cut.group", lang, parts=sum(r["qty"] for r in rows), sheets=len(mine), used=used)})
    title = (text("cut.title.pending", lang, parts=sum(r["quantity"] for r in parts)) if pending else
             text("cut.title", lang, parts=sum(r["quantity"] for r in parts), sheets=len(layout["sheets"])))
    return {"groups": result, "layout": layout, "pending": pending, "title": title}


def sheet_drawing(sheet):
    """Rectangles (um, sheet coordinates) and part IDs for drawing one sheet at scale."""
    return {"stock_id": sheet["stock_id"], "size": (sheet["width"], sheet["height"]), "trim": sheet["trim"],
            "parts": [{"part_id": leaf["part_id"], "rect": leaf["rect"], "rotated": leaf.get("rotated_90", False)}
                      for leaf in _leaves(sheet["tree"])], "usage": sheet_usage(sheet), "material": sheet["material"]}


def _size(width, height, lang, units):
    return f"{format_length(width, units)} × {format_length(height, units)} {text('unit.' + units, lang)}"


def materials_summary(layout, lang="en", units="mm"):
    """How many sheets of which size each material needs."""
    counts = {}
    for sheet in layout["sheets"]:
        key = sheet["material"], sheet["width"], sheet["height"]
        counts[key] = counts.get(key, 0) + 1
    return [(name(MATERIAL, m, lang), (text("make.material.sheet", lang) if n == 1 else text("make.material.sheets", lang, n=n))
             + f"\n{_size(w, h, lang, units)}") for (m, w, h), n in sorted(counts.items())]


def own_sheets(compiled, lang="en", units="mm"):
    """Which boards in the job ignore the project's sheet size because the catalogue knows theirs; "" for none."""
    known = {row["material"]: stock[0][0] for row in make_parts(compiled)
             if (stock := catalogue_stock(row["material"], row["blank"][2]))}
    return text("make.stock.own", lang, names=", ".join(
        f"{name(MATERIAL, m, lang)} ({_size(*size, lang, units)})" for m, size in sorted(known.items()))) if known else ""


def output_entries(tasks, current_revision, lang="en"):
    """Output entries, newest first: kind, revision, scope, time, destination and state (Older revision when the
    project has changed since)."""
    entries = []
    for task in sorted(tasks, key=lambda t: t.get("started_at", 0), reverse=True):
        state = task["state"]
        older = task.get("revision") != current_revision and state in ("ready", "running")
        scope = task.get("scope")
        scope_text = text("out.scope.all", lang) if scope is None else text("out.scope", lang, n=len(scope))
        if task["action"] == "render" and task.get("settings"):
            from ..render import dimensions
            w, h = dimensions(task["settings"])
            scope_text = f"{w} × {h} · {len(task['settings']['views'])} PNG"
        when = time.strftime("%H:%M", time.localtime(task["started_at"])) if task.get("started_at") else ""
        entries.append({
            "operation": task["operation"], "action": task["action"],
            "line": text("out.line", lang, kind=text(f"out.kind.{task['action']}", lang), rev=task.get("revision", "")[:6],
                         scope=scope_text, time=when),
            "state": state, "state_label": text("out.state.older" if older else f"out.state.{state}", lang),
            "tone": "err" if state in ("failed", "unknown") else "warn" if older else "ok" if state == "ready" else "muted",
            "older": older, "destination": task.get("destination"), "settings": task.get("settings"),
            "can_open": state == "ready" and bool(task.get("destination")),
            "can_retry": state in ("failed", "canceled", "unknown") or older,
            "can_cancel": state == "running"})
    return entries


def unit_label(code, lang="en"):
    """A quote unit in the reader's language; codes without a translation are shown as they are."""
    key = f"quote.unit.{code}"
    return text(key, lang) if key in S else code


def quote_view(project, compiled, lang="en"):
    q = estimate(compiled, project.get("quote_rates"))
    lines = []
    for line in q["lines"]:
        if line["category"] == "markup":
            continue
        lines.append({"category": line["category"], "sku": line["sku"], "label": line["label"],
                      "quantity": line["quantity"], "unit": unit_label(line["unit"], lang), "unit_code": line["unit"], "rate": line["rate_php"] or "",
                      "amount": line["amount_php"] or text("quote.unpriced_line", lang),
                      "priced": line["amount_php"] is not None})
    excluded = len(q["excluded_invalid_operations"])
    return {"currency": q["currency"], "subtotal": q["priced_subtotal_php"], "unpriced": q["unpriced_count"],
            "unpriced_text": text("quote.unpriced", lang, n=q["unpriced_count"]),
            "excluded_text": text("quote.excluded", lang, n=excluded) if excluded else text("quote.none_excluded", lang),
            "lines": lines, "revision": q["revision"]}


def rates_command(project, category, sku, value):
    """The desktop-only command that sets (or clears, with an empty value) one rate."""
    from copy import deepcopy
    rates = deepcopy(project.get("quote_rates", {}))
    bucket = rates.setdefault(category, {})
    if value.strip():
        bucket[sku] = value.strip()
    else:
        bucket.pop(sku, None)
    return {"action": "SetQuoteRates", "rates": rates}
