"""The Inspector's view model, Qt-free: what to show for nothing, one cabinet, one board or several cabinets, and the
typed commands an edit produces. Every edit goes through ``agent_commands.build_candidate`` (one command list, one
undoable transaction when applied); nothing here writes the project.
"""
from __future__ import annotations

from .. import starter
from ..domain import RAIL, bays, definition as default_definition, zones
from ..nesting import REFERENCE
from .catalog import FAMILY, GRAIN, MATERIAL, OPERATION, board_name, name
from . import production
from .strings import add, text
from .units import to_unit_value

add({
    "ins.project.sub": ("{room} · revision {rev}", "{room} · 修订 {rev}", "{room} · 修訂 {rev}"),
    "ins.brief": ("Brief", "客户需求", "客戶需求"),
    "ins.brief.sum": ("{n} of {total} filled", "已填写 {n}/{total}", "已填寫 {n}/{total}"),
    "ins.brief.empty": ("No brief yet.", "尚无客户需求。", "尚無客戶需求。"),
    "ins.brief.edit": ("Edit brief", "编辑客户需求", "編輯客戶需求"),
    "prov.brief": ("from brief", "来自需求", "來自需求"),
    "prov.confirm": ("to confirm on site", "待现场确认", "待現場確認"),
    "ins.units": ("Units", "单位", "單位"),
    "ins.lengths": ("Lengths", "长度", "長度"),
    "ins.shop": ("Shop settings", "工艺设置", "工藝設定"),
    "ins.rules": ("Rule set", "规则集", "規則集"),
    "ins.stock": ("Sheet stock", "原板", "原板"),
    "ins.stock.value": ("{w} × {h} · kerf {k}", "{w} × {h} · 锯缝 {k}", "{w} × {h} · 鋸縫 {k}"),
    "ins.rates": ("Quote rates", "报价费率", "報價費率"),
    "ins.rates.unpriced": ("{n} lines unpriced", "{n} 项未定价", "{n} 項未定價"),
    "ins.rates.priced": ("All lines priced", "全部已定价", "全部已定價"),
    "chip.reference": ("reference", "参考", "參考"),
    "ins.linked": ("Shared design · {n} cabinets", "共用设计 · {n} 个柜体", "共用設計 · {n} 個櫃體"),
    "ins.unique": ("Unique · not linked", "独立设计 · 未联动", "獨立設計 · 未聯動"),
    "ins.issues": ("{n} issues · Check", "{n} 个问题 · 检查", "{n} 個問題 · 檢查"),
    "ins.size": ("Size", "尺寸", "尺寸"),
    "ins.size.hint": ("{unit} · ● set for this design · ○ template default", "{unit} · ● 本设计已设定 · ○ 模板默认",
                      "{unit} · ● 本設計已設定 · ○ 範本預設"),
    "ins.fronts": ("Fronts", "门板", "門板"),
    "front.open": ("Open", "开放", "開放"),
    "front.doors": ("Doors", "门", "門"),
    "front.drawers": ("Drawers", "抽屉", "抽屜"),
    "front.mixed": ("Both", "门加抽屉", "門加抽屜"),
    "ins.count": ("Count", "数量", "數量"),
    "ins.doors": ("Doors", "门", "門"), "ins.drawers": ("Drawers", "抽屉", "抽屜"),
    "ins.zone": ("Drawer bank height", "抽屉区高度", "抽屜區高度"),
    "zone.top": ("Drawers on top", "抽屉在上", "抽屜在上"), "zone.bottom": ("Drawers below", "抽屉在下", "抽屜在下"),
    "ins.room": ("Room size", "房间尺寸", "房間尺寸"),
    "ins.room.add": ("Set the room size", "设置房间尺寸", "設定房間尺寸"),
    "ins.room.remove": ("Remove the room", "移除房间尺寸", "移除房間尺寸"),
    "ins.room.hint": ("Check warns when the cabinets do not fit the wall or cover a door or window.",
                      "柜体超出墙面或遮挡门窗时，检查会提示。", "櫃體超出牆面或遮擋門窗時，檢查會提示。"),
    "ins.room.openings": ("{n} doors and windows", "{n} 个门窗", "{n} 個門窗"),
    "ins.corner": ("Corner", "转角", "轉角"),
    "corner.none": ("Straight", "直柜", "直櫃"), "corner.L": ("L-shaped", "L 形", "L 形"), "corner.blind": ("Blind", "盲角", "盲角"),
    "ins.corner.L": ("Leg depth", "单边进深", "單邊進深"), "ins.corner.blind": ("Hidden width", "盲区宽度", "盲區寬度"),
    "ins.divider.add": ("Add divider", "添加中立板", "新增中立板"), "ins.rail.add": ("Add hanging rail", "添加挂衣杆", "新增掛衣桿"),
    "ins.bay": ("Bay {n}", "第 {n} 格", "第 {n} 格"), "ins.bay.all": ("Full width", "整宽", "整寬"),
    "hw.hinges": ("Hinges", "铰链", "鉸鏈"), "hw.slide-pairs": ("Drawer slides", "抽屉滑轨", "抽屜滑軌"),
    "ins.hw.none": ("Not chosen", "未选择", "未選擇"),
    "ins.hw.hint": ("Reference data. Check the maker's sheet before drilling.",
                    "参考数据，打孔前请核对厂家资料。", "參考資料，打孔前請核對廠家資料。"),
    "ins.glass": ("Glass panel", "玻璃门", "玻璃門"),
    "ins.internal": ("Internal drawers", "内抽屉", "內抽屜"),
    "ins.interior": ("Interior", "内部", "內部"),
    "ins.shelves.sum": ("{n} shelves", "{n} 块层板", "{n} 塊層板"),
    "ins.shelf.add": ("Add shelf", "添加层板", "新增層板"),
    "ins.shelf.remove": ("Remove", "删除", "刪除"),
    "ins.shelf.hint": ("Drag a shelf in the drawing or type its height above the bottom.",
                       "在图中拖动层板，或输入距底板高度。", "在圖中拖動層板，或輸入距底板高度。"),
    "ins.materials": ("Materials", "材质", "材質"),
    "ins.body": ("Body", "柜体", "櫃體"),
    "ins.front_material": ("Fronts", "门板", "門板"),
    "ins.grain": ("Grain", "纹理", "紋理"),
    "ins.construction": ("Construction", "结构", "結構"),
    "ins.thickness": ("Board", "板厚", "板厚"),
    "ins.back": ("Back", "背板", "背板"),
    "ins.toe": ("Toe", "踢脚", "踢腳"),
    "ins.gap": ("Gap", "门缝", "門縫"),
    "ins.placement": ("Placement", "位置", "位置"),
    "ins.rotation": ("Rotation", "旋转", "旋轉"),
    "ins.mirror": ("Mirrored", "镜像", "鏡像"),
    "ins.manufacturing": ("Manufacturing", "生产", "生產"),
    "ins.in_cut_list": ("In cut list", "纳入拆单", "納入拆單"),
    "ins.scope.none": ("Not chosen yet (all cabinets are drafts)", "尚未选择（全部为草稿）", "尚未選擇（全部為草稿）"),
    "comp.thickness": ("Board thickness", "板厚", "板厚"),
    "comp.edges": ("Edge banding", "封边", "封邊"),
    "comp.machining": ("Holes and grooves", "孔槽加工", "孔槽加工"),
    "comp.assumed": ("Shop default", "工厂默认", "工廠預設"),
    "comp.undefined": ("Not set · {n} boards", "未设置 · {n} 块", "未設定 · {n} 塊"),
    "comp.specified": ("Set", "已设置", "已設定"),
    "comp.not_required": ("Not needed", "无需", "無需"),
    "scope.this": ("This one", "仅此柜", "僅此櫃"),
    "scope.all": ("All {n}", "全部 {n} 个", "全部 {n} 個"),
    "scope.make_independent": ("Make independent", "设为独立", "設為獨立"),
    "scope.hint": ("This one only: {iid} stops sharing its design with {others}.",
                   "仅此柜：{iid} 将不再与 {others} 共用设计。", "僅此櫃：{iid} 將不再與 {others} 共用設計。"),
    "ins.board.sub": ("{iid} · {family}", "{iid} · {family}", "{iid} · {family}"),
    "ins.finished": ("Finished", "成品", "成品"),
    "ins.core": ("Core, after edging", "芯板（扣封边）", "芯板（扣封邊）"),
    "ins.blank": ("Blank to cut", "开料尺寸", "開料尺寸"),
    "ins.edges": ("Edge banding", "封边", "封邊"),
    "ins.edges.sum": ("{n} of 4 edges", "4 边中 {n} 边", "4 邊中 {n} 邊"),
    "ins.edge.none": ("None", "无", "無"),
    "ins.edge.hint": ("Click an edge in the drawing to band it 1 mm or clear it.", "单击图中的边，封 1 毫米或清除。",
                      "單擊圖中的邊，封 1 毫米或清除。"),
    "ins.ops": ("Holes and grooves", "孔和槽", "孔和槽"),
    "ins.ops.sum": ("{n} operations", "{n} 项加工", "{n} 項加工"),
    "ins.ops.none": ("None on this board.", "此板件无加工。", "此板件無加工。"),
    "src.rule": ("rule", "规则", "規則"),
    "src.manual": ("manual", "手动", "手動"),
    "ins.parent": ("Edit parent cabinet", "编辑所属柜体", "編輯所屬櫃體"),
    "ins.hand.left": ("Left hand", "左手", "左手"),
    "ins.hand.right": ("Right hand", "右手", "右手"),
    "ins.cabinets": ("{n} cabinets", "{n} 个柜体", "{n} 個櫃體"),
    "ins.run": ("Run", "柜列", "櫃列"),
    "ins.run.sum": ("left to right", "从左到右", "從左到右"),
    "ins.run.total": ("Total width", "总宽", "總寬"),
    "ins.run.share": ("Share change", "分配方式", "分配方式"),
    "share.equal": ("Equally", "平均", "平均"),
    "share.proportional": ("By width", "按宽度", "按寬度"),
    "ins.run.hint": ("Click a cabinet in the strip to lock or unlock it. Locked widths stay as they are.",
                     "单击柜列中的柜体可锁定或解锁。锁定的宽度保持不变。", "單擊櫃列中的櫃體可鎖定或解鎖。鎖定的寬度保持不變。"),
    "ins.run.locked": ("locked", "已锁定", "已鎖定"),
    "ins.run.invalid": ("These cabinets cannot be resized as one run: {reason}",
                        "这些柜体无法作为一列调整：{reason}", "這些櫃體無法作為一列調整：{reason}"),
    "run.not_straight": ("they are not in one straight row along X", "它们不在沿 X 的同一直线上", "它們不在沿 X 的同一直線上"),
    "run.linked": ("two of them share a design; make them independent first", "其中有柜体共用设计，请先设为独立",
                   "其中有櫃體共用設計，請先設為獨立"),
    "ins.shared": ("Shared size", "共同尺寸", "共同尺寸"),
    "ins.mixed": ("Mixed", "不一致", "不一致"),
    "ins.arrange": ("Arrange", "排列", "排列"),
    "arrange.fronts": ("Align fronts", "对齐正面", "對齊正面"),
    "arrange.bottoms": ("Align bottoms", "对齐底部", "對齊底部"),
    "ins.linking": ("Linking", "联动", "聯動"),
    "ins.designs": ("{n} unique designs", "{n} 个独立设计", "{n} 個獨立設計"),
    "ins.status": ("Status", "状态", "狀態"),
    "stock.kerf": ("Kerf", "锯缝", "鋸縫"),
    "stock.trim": ("Trim", "修边", "修邊"),
    "dim.W": ("W", "宽", "寬"),
    "dim.D": ("D", "深", "深"),
    "dim.H": ("H", "高", "高"),
    "scope.title": ("In the cut list", "纳入拆单", "納入拆單"),
    "scope.sum": ("{n} of {total}", "{n}/{total}", "{n}/{total}"),
    "scope.apply": ("Apply cut-list scope…", "应用拆单范围…", "套用拆單範圍…"),
    "scope.cut.hint": ("Changing what is in the job asks for confirmation and is recorded against the revision.",
                       "更改拆单范围需要确认，并记录在修订中。", "更改拆單範圍需要確認，並記錄在修訂中。"),
    "scope.confirm.title": ("Manufacturing scope", "制造范围", "製造範圍"),
    "scope.confirm": ("This changes which cabinets are in the cut list ({n} cabinets). It is not a factory approval. Apply it?",
                      "这将更改纳入拆单的柜体（{n} 个）。这不是工厂批准。确定应用吗？",
                      "這將更改納入拆單的櫃體（{n} 個）。這不是工廠核准。確定套用嗎？"),
    "scope.apply_to": ("Apply edits to", "修改应用到", "修改套用到"),
    "scope.choose": ("This cabinet is linked. Choose This one or All before editing.",
                     "此柜体已联动。编辑前请选择“仅此柜”或“全部”。", "此櫃體已聯動。編輯前請選擇「僅此櫃」或「全部」。"),
})
BRIEF_LABELS = {
    "space": ("Space", "空间", "空間"), "modules": ("Cabinet groups", "柜组", "櫃組"),
    "measurements": ("Stated measurements", "已说明的尺寸", "已說明的尺寸"),
    "materials": ("Materials and finishes", "材料与饰面", "材料與飾面"), "budget_php": ("Budget (PHP)", "预算（PHP）", "預算（PHP）"),
    "functions": ("Functions", "功能", "功能"), "hardware_preferences": ("Hardware", "五金偏好", "五金偏好"),
    "clearances": ("Clearances and utilities", "避让和管线", "避讓和管線"),
    "site_measurements": ("To confirm on site", "待现场确认", "待現場確認"),
}
add({f"brief.{k}": v for k, v in BRIEF_LABELS.items()})
CONSTRUCTION = ("thickness", "back", "toe", "gap")
MATERIALS = ("REF_WHITE_18", "REF_OAK_18", "REF_DARK_18", "REF_BLUE_18", *starter.MATERIALS)


def _shape(p, iid):
    return p["definitions"][p["instances"][iid]["definition"]]


def linked_with(p, iid):
    key = p["instances"][iid]["definition"]
    return sorted(other for other, item in p["instances"].items() if other != iid and item["definition"] == key)


def issues_for(compiled, iid):
    return [row for row in (compiled or {}).get("issues", [])
            if row["subject"] == iid or row["subject"].startswith(iid + "/") or row.get("other") == iid]


def markers(shape):
    """● where this design differs from its family template, ○ where it keeps the template default.

    The data model has no per-value provenance (measured on site, from the brief); this is the provenance it can state.
    """
    template = default_definition(shape["family"], 1, 1, 1)
    return {key: "○" if shape.get(key) == template.get(key) else "●" for key in CONSTRUCTION}


def project_view(p, compiled, lang="en", *, unpriced=None):
    fields = (p.get("requirements") or {}).get("fields", {})
    brief = []
    for key, labels in BRIEF_LABELS.items():
        value = (fields.get(key) or "").strip()
        if value:
            prov = "confirm" if key == "site_measurements" else "brief"
            brief.append({"key": key, "label": labels[{"en": 0, "zh-Hans": 1, "zh-Hant": 2}.get(lang, 0)],
                          "value": value, "provenance": text(f"prov.{prov}", lang), "tone": "warn" if prov == "confirm" else None})
    profile = p.get("stock_profile", REFERENCE)
    return {
        "kind": "project", "title": p["label"],
        "sub": text("ins.project.sub", lang, room=p.get("room", ""), rev=(compiled or {}).get("revision", "")[:6]),
        "brief": brief, "brief_summary": text("ins.brief.sum", lang, n=len(brief), total=len(BRIEF_LABELS)),
        "rules": p["rules_version"],
        "stock": text("ins.stock.value", lang, w=profile["width"] // 1000, h=profile["height"] // 1000,
                      k=f"{profile['kerf'] / 1000:g}"),
        "unpriced": unpriced,
        "rates": (text("ins.rates.priced", lang) if unpriced == 0 else
                  text("ins.rates.unpriced", lang, n=unpriced) if unpriced is not None else ""),
    }


def completeness(compiled, iid):
    """Per completeness key, the counts of each status over the cabinet's boards."""
    rows = [r for r in (compiled or {}).get("parts", []) if r["module_id"] == iid and r.get("completeness")]
    summary = {}
    for key in ("thickness", "edges", "machining"):
        counts = {}
        for row in rows:
            counts[row["completeness"][key]] = counts.get(row["completeness"][key], 0) + 1
        summary[key] = counts
    return summary


def cabinet_view(p, compiled, iid, lang="en"):
    item = p["instances"][iid]
    shape = _shape(p, iid)
    links = linked_with(p, iid)
    front = "mixed" if shape.get("drawer_zone") else "drawers" if shape["drawers"] else "doors" if shape["doors"] else "open"
    scope = p.get("manufacturing_scope")
    rows = []
    for key, counts in completeness(compiled, iid).items():
        worst = next((s for s in ("undefined", "assumed", "specified", "not_required") if s in counts), None)
        if worst is None:
            continue
        status = (text("comp.undefined", lang, n=counts[worst]) if worst == "undefined"
                  else text(f"comp.{worst}", lang))
        rows.append({"key": key, "label": text(f"comp.{key}", lang), "status": status,
                     "tone": "warn" if worst in ("undefined",) else "muted" if worst == "assumed" else "ok"})
    return {
        "kind": "cabinet", "id": iid, "title": f"{iid} · {name(FAMILY, shape['family'], lang)}",
        "sub": item["definition"], "family": shape["family"],
        "linked": links, "link_chip": text("ins.linked", lang, n=len(links) + 1) if links else text("ins.unique", lang),
        "issues": len(issues_for(compiled, iid)),
        "size": {k: shape[k] for k in ("width", "depth", "height")},
        "construction": {k: shape[k] for k in CONSTRUCTION}, "markers": markers(shape),
        "front": front, "count": shape["doors"] or shape["drawers"],
        "fronts": ["open", "doors"] if shape.get("corner") else ["open", "doors", "drawers", "mixed"],
        "drawers": shape["drawers"], "drawer_zone": shape.get("drawer_zone"), "corner": shape.get("corner"),
        "dividers": sorted(shape.get("dividers", {}).items(), key=lambda kv: kv[1]),
        "rails": sorted((k, r["z"], r.get("bay", 0)) for k, r in shape.get("rails", {}).items()),
        "shelf_bays": shape.get("shelf_bays", {}),
        "bays": [(n, text("ins.bay", lang, n=n) if n else text("ins.bay.all", lang)) for n in range(len(bays(shape)) + 1)]
                if shape["family"] not in ("panel", "worktop") else [],
        "hardware": [(kind, shape.get("hardware_models", {}).get(kind, {}).get("sku", "none"),
                      [("none", text("ins.hw.none", lang)), *((row["sku"], row["name"]) for row in starter.choices(kind))])
                     for kind, used in (("hinges", shape["doors"]), ("slide-pairs", shape["drawers"] or shape.get("internal_drawers")))
                     if used],
        "glass": bool(shape.get("glass")),
        "internal_drawers": shape.get("internal_drawers", 0),
        "shelves": sorted(shape["shelves"].items(), key=lambda kv: kv[1]),
        "material": shape["material"], "front_material": shape["front_material"], "grain": shape["grain"],
        "materials": [(m, name(MATERIAL, m, lang)) for m in sorted({*MATERIALS, shape["material"], shape["front_material"]})],
        "grains": [(g, name(GRAIN, g, lang)) for g in ("vertical", "horizontal", "none")],
        "origin": list(item["origin"]), "turn": item["turn"], "mirror": item["mirror"],
        "in_scope": None if scope is None else iid in scope, "completeness": rows,
    }


def _op_source(op):
    source = (op.get("source") or "").lower()
    return "manual" if ("user" in source or "requested" in source or "manual" in source) else "rule"


def board_view(p, compiled, part_id, lang="en"):
    row = next(r for r in compiled["parts"] if r["part_id"] == part_id)
    ops = {o["operation_id"]: o for o in compiled["operations"]}
    edges = {key: (value or {}).get("thickness") for key, value in row["edges"].items()}
    shape = _shape(p, row["module_id"])
    chips = []
    if row.get("hand"):
        chips.append(text(f"ins.hand.{row['hand']}", lang) if row["hand"] in ("left", "right") else row["hand"])
    if row.get("grain") and row["grain"] != "none":
        chips.append(name(GRAIN, row["grain"], lang) if row["grain"] in GRAIN else row["grain"])
    return {
        "kind": "board", "id": part_id, "cabinet": row["module_id"], "role": row["role"],
        "title": board_name(row["role"], lang),
        "sub": text("ins.board.sub", lang, iid=row["module_id"], family=name(FAMILY, shape["family"], lang)),
        "chips": chips, "finished": row["finished"], "core": row["core"], "blank": row["blank"],
        "edges": edges, "edge_count": sum(bool(v) for v in edges.values()),
        "operations": [{"type": name(OPERATION, ops[i]["type"], lang), "size": ops[i].get("size", []),
                        "depth": ops[i].get("depth"), "source": _op_source(ops[i])}
                       for i in row["operation_ids"] if i in ops],
        "hole_groups": production.hole_groups([ops[i] for i in row["operation_ids"] if i in ops], lang),
        "hole_marks": production.hole_marks([ops[i] for i in row["operation_ids"] if i in ops]),
        "material": name(MATERIAL, row["material"], lang), "linked": linked_with(p, row["module_id"]),
    }


def run_check(p, ids):
    """Whether ``ids`` can be resized as one run under the kernel's rules; returns (ordered ids, reason key)."""
    items = {iid: p["instances"][iid] for iid in ids}
    ordered = sorted(ids, key=lambda iid: items[iid]["origin"][0])
    first = items[ordered[0]]
    if any(item["turn"] != 0 or item["origin"][1] != first["origin"][1] for item in items.values()):
        return ordered, "run.not_straight"
    if len({item["definition"] for item in items.values()}) != len(items):
        return ordered, "run.linked"
    return ordered, None


def cabinets_view(p, compiled, ids, lang="en", *, locked=()):
    ordered, problem = run_check(p, ids)
    widths = [_shape(p, iid)["width"] for iid in ordered]
    shared = {}
    for key in ("width", "depth", "height"):
        values = {_shape(p, iid)[key] for iid in ordered}
        shared[key] = values.pop() if len(values) == 1 else None
    designs = len({p["instances"][iid]["definition"] for iid in ordered})
    return {
        "kind": "cabinets", "ids": ordered, "title": text("ins.cabinets", lang, n=len(ordered)),
        "sub": ", ".join(ordered), "strip": [{"id": iid, "width": w, "locked": iid in locked}
                                            for iid, w in zip(ordered, widths)],
        "total": sum(widths), "run_problem": text(problem, lang) if problem else None,
        "shared": shared, "designs": text("ins.designs", lang, n=designs),
    }


# ----------------------------------------------------------------------------------------------- commands
def scope_args(p, iid, scope):
    """``scope`` is ``instance`` or ``linked`` for a linked cabinet; unlinked cabinets need none."""
    if not linked_with(p, iid):
        return {}
    if scope not in ("instance", "linked"):
        raise ValueError("Choose This one or All for a linked cabinet.")
    return {"scope": scope}


def dimension_command(p, iid, field, value_um, scope=None):
    action = "SetConstruction" if field in ("back", "toe", "gap") else "SetDimension"
    return {"action": action, "target": iid, "field": field, "value": to_unit_value(value_um), "unit": "mm",
            **scope_args(p, iid, scope)}


def shelf_command(p, iid, shelf, value_um, scope=None):
    return {"action": "SetShelfHeight", "target": iid, "shelf": shelf, "value": to_unit_value(value_um),
            "unit": "mm", **scope_args(p, iid, scope)}


def add_shelf_command(p, iid, scope=None):
    shape = _shape(p, iid)
    taken = set(shape["shelves"])
    key = next(f"s{n}" for n in range(1, 100) if f"s{n}" not in taken)
    heights = sorted([0, *shape["shelves"].values(), shape["height"] - 2 * shape["thickness"]])
    gaps = [(b - a, a) for a, b in zip(heights, heights[1:])]
    size, start = max(gaps)
    return {"action": "AddShelf", "target": iid, "shelf": key, "value": to_unit_value(start + size // 2),
            "unit": "mm", **scope_args(p, iid, scope)}


def _free_key(rows, prefix):
    return next(f"{prefix}{n}" for n in range(1, 100) if f"{prefix}{n}" not in rows)


def shelf_bay_command(p, iid, shelf, bay, scope=None):
    return {**shelf_command(p, iid, shelf, _shape(p, iid)["shelves"][shelf], scope), "bay": bay}


def divider_command(p, iid, divider, value_um, scope=None):
    return {"action": "SetDivider", "target": iid, "divider": divider, "value": to_unit_value(value_um), "unit": "mm",
            **scope_args(p, iid, scope)}


def add_divider_command(p, iid, scope=None):
    """A divider in the middle of the widest opening."""
    shape = _shape(p, iid)
    left, right = max(bays(shape), key=lambda bay: bay[1] - bay[0])
    middle = (left + right - shape["thickness"]) // 2
    return divider_command(p, iid, _free_key(shape.get("dividers", {}), "d"), middle // 1000 * 1000, scope)


def rail_command(p, iid, rail, value_um, bay=0, scope=None):
    return {"action": "SetRail", "target": iid, "rail": rail, "value": to_unit_value(value_um), "unit": "mm", "bay": bay,
            **scope_args(p, iid, scope)}


def add_rail_command(p, iid, scope=None):
    """A rail 60 mm under the top, in the first opening without one."""
    shape = _shape(p, iid)
    rails, count = shape.get("rails", {}), len(bays(shape))
    taken = {r.get("bay", 0) for r in rails.values()}
    bay = next((n for n in range(1, count + 1) if n not in taken), 1) if count > 1 else 0
    height = zones(shape)[0][1] - shape["thickness"] - RAIL[1] - 60_000
    return rail_command(p, iid, _free_key(rails, "r"), height, bay, scope)


def remove_interior_command(p, iid, kind, key, scope=None):
    return {"action": f"Remove{kind.title()}", "target": iid, kind: key, **scope_args(p, iid, scope)}


def mixed_command(p, iid, scope=None, **changes):
    """Doors with a drawer bank. ``changes``: count, drawers, height (um), at."""
    shape = _shape(p, iid)
    zone = shape.get("drawer_zone") or {}
    command = {"action": "SetFront", "target": iid, "front": "mixed", "count": changes.get("count", shape["doors"] or 1),
               "drawers": changes.get("drawers", shape["drawers"] if zone else 1), **scope_args(p, iid, scope)}
    if (height := changes.get("height", zone.get("height"))) is not None:
        command.update(drawer_height=to_unit_value(height), unit="mm")
    if at := changes.get("at", zone.get("at")):
        command["drawers_at"] = at
    return command


def room_command(**lengths_um):
    """The measured room the cabinets are checked against. Without lengths, the default room; ``remove`` drops it."""
    if lengths_um.pop("remove", False):
        return {"action": "SetRoom", "remove": True}
    return {"action": "SetRoom", **{k: to_unit_value(v) for k, v in lengths_um.items()}, **({"unit": "mm"} if lengths_um else {})}


def corner_command(p, iid, kind, size_um=None, scope=None):
    return {"action": "SetCorner", "target": iid, "type": kind,
            **({"size": to_unit_value(size_um), "unit": "mm"} if size_um else {}), **scope_args(p, iid, scope)}


def hardware_command(p, iid, kind, sku, scope=None):
    return {"action": "SetHardware", "target": iid, "kind": kind, "model": sku, **scope_args(p, iid, scope)}


def remove_shelf_command(p, iid, shelf, scope=None):
    return {"action": "RemoveShelf", "target": iid, "shelf": shelf, **scope_args(p, iid, scope)}


def front_command(p, iid, front, count, scope=None):
    if front == "mixed":
        return mixed_command(p, iid, scope, count=max(1, min(count, 2)))
    if _shape(p, iid).get("corner", {}).get("type") == "L":
        count = 2
    count = 0 if front == "open" else max(1, count)
    return {"action": "SetFront", "target": iid, "front": front, "count": count, **scope_args(p, iid, scope)}


def material_command(p, iid, surface, material, scope=None):
    return {"action": "SetMaterial", "target": iid, "surface": surface, "material": material, **scope_args(p, iid, scope)}


def grain_command(p, iid, grain, scope=None):
    return {"action": "SetGrain", "target": iid, "grain": grain, **scope_args(p, iid, scope)}


def glass_command(p, iid, glazed, scope=None):
    return {"action": "SetGlass", "target": iid, "glazed": glazed, **scope_args(p, iid, scope)}


def move_command(iid, origin_um):
    return {"action": "Move", "target": iid, "position": [to_unit_value(v) for v in origin_um], "unit": "mm"}


def rotate_command(iid, turns):
    return {"action": "Rotate", "target": iid, "quarter_turns": turns % 4}


def mirror_command(iid, mirrored):
    return {"action": "Mirror", "target": iid, "mirrored": mirrored}


def detach_command(iid):
    return {"action": "Detach", "target": iid}


def edge_command(p, part_id, edge, thickness_um, scope=None):
    iid, board = part_id.split("/", 1)
    return {"action": "SetEdging", "target": iid, "board": board, "edge": edge, "value": to_unit_value(thickness_um),
            "unit": "mm", **scope_args(p, iid, scope)}


def run_command(ids, locked, total_um, allocation):
    return {"action": "ResizeRun", "targets": list(ids), "locked": [i for i in ids if i in locked],
            "allocation": allocation, "value": to_unit_value(total_um), "unit": "mm"}


def shared_dimension_commands(p, ids, field, value_um):
    """One command per cabinet; linked cabinets in the selection change together (scope linked)."""
    commands, seen = [], set()
    for iid in ids:
        key = p["instances"][iid]["definition"]
        if key in seen:
            continue
        seen.add(key)
        commands.append(dimension_command(p, iid, field, value_um, "linked" if linked_with(p, iid) else None))
    return commands


def align_command(ids, axis):
    return {"action": "Align", "targets": list(ids), "axis": axis}


def scope_toggle(p, iid, include):
    """The manufacturing scope after including or excluding ``iid`` (a high-risk change the view confirms)."""
    current = list(p.get("manufacturing_scope") or [])
    if include and iid not in current:
        current.append(iid)
    if not include:
        current = [other for other in current if other != iid]
    return {"action": "SetManufacturingScope", "targets": sorted(current)}
