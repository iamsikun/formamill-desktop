"""The Check stage's model, Qt-free (W4 completeness inside the new interface).

Issues are grouped by code and labelled in plain words, with the code kept for engineers. Four kinds stay distinct:
invalid geometry or a failed computation, missing input, a reference assumption, and factory evidence not yet
supplied. There is no overall readiness percentage. Each group offers its truthful next action: opening the right
editor, and a one-click fix only where ``FIXES`` names a verified command (none yet: the shop rules of W3 do not exist).
"""
from __future__ import annotations

from .strings import add, text

KINDS = ("invalid", "missing", "assumed", "evidence")
KIND_OF = {
    "DRAFT_INTERFERENCE": "invalid", "INVALID_THROUGH_DEPTH": "invalid", "BLIND_DEPTH_REACHES_OTHER_FACE": "invalid",
    "OPERATION_OUT_OF_BOUNDS": "invalid", "OPERATION_CONFLICT": "invalid", "PROJECT_RULE_BROKEN": "invalid", "INVALID_OPERATION_NUMBERS": "invalid",
    "UNKNOWN_OR_UNSUPPORTED_FACE": "invalid", "UNSUPPORTED_OPERATION": "invalid", "OPERATION_TARGET_MISSING": "invalid",
    "EDGE_TARGET_MISSING": "invalid", "OUTLINE_TARGET_MISSING": "invalid", "EXCEEDS_AVAILABLE_STOCK_OR_KERF": "invalid", "GRAIN_DIRECTION_MIXED": "invalid",
    "EDGE_BANDING_UNDEFINED": "missing", "JOINERY_UNDEFINED": "missing", "HARDWARE_DRILLING_UNDEFINED": "missing",
    "MACHINING_UNDEFINED": "missing", "MISSING_OPERATION_SOURCE": "missing", "MANUFACTURING_SCOPE_UNCONFIRMED": "missing",
    "HARDWARE_MODEL_UNCONFIRMED": "missing", "PURCHASED_ITEM_UNCONFIRMED": "missing", "PLUMBING_CLEARANCE_MISSING": "missing",
    "DRAWER_TRAVEL_UNCONFIRMED": "missing", "HINGE_PLATE_TARGET_MISSING": "missing",
    "SLIDE_LENGTH_UNAVAILABLE": "missing", "WALL_FIT_WIDTH": "invalid", "WALL_FIT_DEPTH": "invalid",
    "WALL_FIT_HEIGHT": "invalid", "WALL_OPENING_BLOCKED": "invalid",
    "THICKNESS_ASSUMED": "assumed", "DOOR_SWING_CLEARANCE": "assumed", "DRAWER_OPEN_CLEARANCE": "assumed",
    "REFERENCE_RULES_AND_MACHINE_UNAPPROVED": "evidence",
}
# code: (English, Simplified, Traditional). The Simplified labels are workbench.ISSUES, so both stay in step.
LABELS = {
    "SLIDE_LENGTH_UNAVAILABLE": ("No listed slide length fits this depth", "所选滑轨没有适合此深度的长度", "所選滑軌沒有適合此深度的長度"),
    "WALL_FIT_WIDTH": ("Cabinets are wider than the wall", "柜体总宽超过墙面", "櫃體總寬超過牆面"),
    "WALL_FIT_DEPTH": ("Cabinets are deeper than the room", "柜体进深超过房间", "櫃體進深超過房間"),
    "WALL_FIT_HEIGHT": ("Cabinet is taller than the ceiling", "柜体高于天花", "櫃體高於天花"),
    "WALL_OPENING_BLOCKED": ("Cabinet covers a door or window", "柜体遮挡门窗", "櫃體遮擋門窗"),
    "HARDWARE_MODEL_UNCONFIRMED": ("Hardware model unconfirmed", "五金型号待确认", "五金型號待確認"),
    "PLUMBING_CLEARANCE_MISSING": ("Plumbing clearance missing", "缺少管线避让", "缺少管線避讓"),
    "DOOR_SWING_CLEARANCE": ("Door swing clearance to check", "门板开启空间待检查", "門板開啓空間待檢查"),
    "DRAWER_TRAVEL_UNCONFIRMED": ("Drawer travel unconfirmed", "抽屉行程待确认", "抽屜行程待確認"),
    "HINGE_PLATE_TARGET_MISSING": ("Hinge plate has no side panel to mount on", "铰链底座没有可安装的侧板", "鉸鏈底座沒有可安裝的側板"),
    "DRAWER_OPEN_CLEARANCE": ("Drawer opening clearance to check", "抽屉开启空间待检查", "抽屜開啓空間待檢查"),
    "OPERATION_TARGET_MISSING": ("Operation on a board that does not exist", "加工对应的板件不存在", "加工對應的板件不存在"),
    "EDGE_TARGET_MISSING": ("Edge banding on a board that does not exist", "封边对应的板件不存在", "封邊對應的板件不存在"),
    "OUTLINE_TARGET_MISSING": ("Shaped outline on a board that does not exist", "异形轮廓对应的板件不存在", "異形輪廓對應的板件不存在"),
    "MANUFACTURING_SCOPE_UNCONFIRMED": ("Cut-list scope not chosen", "拆单范围待确认", "拆單範圍待確認"),
    "REFERENCE_RULES_AND_MACHINE_UNAPPROVED": ("Shop rules and machine not approved", "工艺规则和机台待工厂验证",
                                               "工藝規則和機台待工廠驗證"),
    "DRAFT_INTERFERENCE": ("Boards may overlap", "板件可能相互干涉", "板件可能相互干涉"),
    "UNKNOWN_OR_UNSUPPORTED_FACE": ("Machining face unknown or unsupported", "加工面未知或暂不支持", "加工面未知或暫不支援"),
    "INVALID_THROUGH_DEPTH": ("Through-hole depth is wrong", "通孔深度有误", "通孔深度有誤"),
    "BLIND_DEPTH_REACHES_OTHER_FACE": ("Blind hole reaches the other face", "盲孔深度触及另一面", "盲孔深度觸及另一面"),
    "OPERATION_OUT_OF_BOUNDS": ("Operation outside the board", "加工位置超出板件", "加工位置超出板件"),
    "MISSING_OPERATION_SOURCE": ("Operation has no source", "缺少加工依据", "缺少加工依據"),
    "EXCEEDS_AVAILABLE_STOCK_OR_KERF": ("Does not fit the sheet stock and kerf", "按当前原板尺寸和锯缝无法排入",
                                        "按目前原板尺寸和鋸縫無法排入"),
    "THICKNESS_ASSUMED": ("Board thickness from shop default", "板厚为默认值，未按材料目录确认", "板厚為預設值，未按材料目錄確認"),
    "EDGE_BANDING_UNDEFINED": ("Edge banding not set", "封边规则未定义", "封邊規則未定義"),
    "JOINERY_UNDEFINED": ("Joinery holes not set", "柜体连接方式（孔位）未定义", "櫃體連接方式（孔位）未定義"),
    "HARDWARE_DRILLING_UNDEFINED": ("Hinge and runner holes not set", "五金孔位（铰链/滑轨）未定义", "五金孔位（鉸鏈/滑軌）未定義"),
    "MACHINING_UNDEFINED": ("Loose board machining not set", "独立板件加工未定义", "獨立板件加工未定義"),
    "GRAIN_DIRECTION_MIXED": ("Grain direction mixed within a cabinet", "同一柜体纹理方向不一致", "同一櫃體紋理方向不一致"),
    "PURCHASED_ITEM_UNCONFIRMED": ("Bought-in item unconfirmed", "外购件待确认", "外購件待確認"),
    "UNSUPPORTED_OPERATION": ("Operation type not supported", "加工类型暂不支持", "加工類型暫不支援"),
    "INVALID_OPERATION_NUMBERS": ("Operation values invalid", "加工参数无效", "加工參數無效"),
    "PROJECT_RULE_BROKEN": ("Breaks a rule of this project", "违反本工程设定的限制", "違反本工程設定的限制"),
    "OPERATION_CONFLICT": ("Operations conflict", "加工相互冲突", "加工相互衝突"),
}
EXPLAIN = {
    "invalid": ("Invalid geometry or a failed computation. Fix it before any output.", "几何无效或计算失败，输出前必须修正。",
                "幾何無效或計算失敗，輸出前必須修正。"),
    "missing": ("Missing input. Until it is set, outputs use finished sizes and leave it unpriced.",
                "缺少输入。设置之前，输出按成品尺寸计算且不计价。", "缺少輸入。設定之前，輸出按成品尺寸計算且不計價。"),
    "assumed": ("A reference assumption. Confirm it with the shop.", "参考假设，请与工厂确认。", "參考假設，請與工廠確認。"),
    "evidence": ("Factory evidence not yet supplied. A factory engineer must approve before production.",
                 "尚未提供工厂证据。投产前须经工厂工程师批准。", "尚未提供工廠證據。投產前須經工廠工程師核准。"),
}
add({f"issue.{k}": v for k, v in LABELS.items()})
add({f"issue.explain.{k}": v for k, v in EXPLAIN.items()})
add({
    "kind.invalid": ("Blocks the job", "阻止生产", "阻止生產"), "kind.missing": ("Needs a decision", "需要决定", "需要決定"),
    "kind.assumed": ("Assumed", "默认假设", "預設假設"), "kind.evidence": ("Factory evidence", "工厂证据", "工廠證據"),
    "kind.all": ("All", "全部", "全部"),
    "check.title": ("{n} issues", "{n} 个问题", "{n} 個問題"),
    "check.checked": ("{boards} boards checked in {seconds} s", "已检查 {boards} 块板件，用时 {seconds} 秒",
                      "已檢查 {boards} 塊板件，用時 {seconds} 秒"),
    "check.subjects": ("{n} subjects", "{n} 个对象", "{n} 個物件"),
    "check.boards": ("{n} boards", "{n} 块板件", "{n} 塊板件"),
    "check.project": ("project", "工程", "工程"),
    "check.legend": ("Grey: assumed or evidence. Amber: needs a decision. Red: blocks a production job until fixed.",
                     "灰色：假设或证据。琥珀色：需要决定。红色：修正前阻止生产。", "灰色：假設或證據。琥珀色：需要決定。紅色：修正前阻止生產。"),
    "check.open_editor": ("Open in the Inspector", "在检查器中打开", "在檢查器中開啟"),
    "check.open_scope": ("Choose the cut list", "选择拆单范围", "選擇拆單範圍"),
    "check.open_stock": ("Edit sheet stock", "编辑原板", "編輯原板"),
    "check.isolate": ("Isolate", "隔离显示", "隔離顯示"),
    "check.frame": ("Frame", "定位", "定位"),
    "check.back": ("Back", "返回", "返回"),
    "check.engineers": ("For engineers", "工程师信息", "工程師資訊"),
    "check.code": ("Code", "代码", "代碼"),
    "check.rules": ("Rule set", "规则集", "規則集"),
    "check.affected": ("Affected", "涉及", "涉及"),
    "check.no_fix": ("No one-click fix: it needs the shop's rules (W3). Open the editor to set it.",
                     "暂无一键修复：需要工厂规则（W3）。请打开编辑器设置。", "暫無一鍵修復：需要工廠規則（W3）。請開啟編輯器設定。"),
    "check.fix": ("Review the fix…", "审阅修复…", "審閱修復…"),
    "check.ask": ("Copy for your AI client", "复制给 AI 客户端", "複製給 AI 用戶端"),
    "check.empty": ("No issues.", "没有问题。", "沒有問題。"),
    "check.select": ("Select an issue to see where it is and what to do.", "选择一个问题，查看位置和处理方法。",
                     "選擇一個問題，查看位置和處理方法。"),
})
TONE = {"invalid": "err", "missing": "warn", "assumed": "muted", "evidence": "muted"}
# Verified one-click fixes: code -> function(project, issue) -> typed commands. Empty until W3 (shop edge rule).
FIXES = {}


def kind(code):
    return KIND_OF.get(code, "missing")


def label(code, lang="en"):
    if f"issue.{code}" in __import__("formamill.ui.strings", fromlist=["S"]).S:
        return text(f"issue.{code}", lang)
    return code


def groups(compiled, lang="en", *, filter_kind="all"):
    """One group per code, ordered by kind (blocking first), with its subjects and affected board counts."""
    found = {}
    for row in (compiled or {}).get("issues", []):
        code = row["code"]
        k = kind(code)
        if filter_kind != "all" and k != filter_kind:
            continue
        group = found.setdefault(code, {"code": code, "kind": k, "label": label(code, lang), "tone": TONE[k],
                                        "subjects": {}, "count": 0})
        group["count"] += 1
        subject = row["subject"]
        entry = group["subjects"].setdefault(subject, {"subject": subject, "roles": [], "count": 0})
        entry["count"] += 1
        entry["roles"].extend(row.get("roles", []))
    result = []
    for group in found.values():
        subjects = sorted(group["subjects"].values(), key=lambda s: s["subject"])
        boards = sum(len(s["roles"]) for s in subjects)
        cabinets = [s["subject"].split("/", 1)[0] for s in subjects]
        group.update(subjects=subjects, boards=boards, cabinets=sorted(set(cabinets)),
                     summary=(text("check.boards", lang, n=boards) if boards else
                              text("check.project", lang) if all(s["subject"] == compiled["project_id"] for s in subjects)
                              else text("check.subjects", lang, n=len(subjects))),
                     explain=text(f"issue.explain.{group['kind']}", lang),
                     fix=FIXES.get(group["code"]) is not None)
        result.append(group)
    order = {k: i for i, k in enumerate(KINDS)}
    return sorted(result, key=lambda g: (order[g["kind"]], -g["count"], g["code"]))


def counts(compiled):
    result = {k: 0 for k in KINDS}
    for row in (compiled or {}).get("issues", []):
        result[kind(row["code"])] += 1
    result["all"] = sum(result.values())
    return result


def subjects_in(project, group):
    """Cabinet IDs of the project an issue group concerns (project-level issues concern none)."""
    return [c for c in group["cabinets"] if c in project["instances"]]


def next_action(group):
    """The truthful next action: the editor that sets it. A fix only where FIXES has a verified command."""
    code = group["code"]
    if code == "MANUFACTURING_SCOPE_UNCONFIRMED":
        return "scope"
    if code == "EXCEEDS_AVAILABLE_STOCK_OR_KERF":
        return "stock"
    if code == "REFERENCE_RULES_AND_MACHINE_UNAPPROVED":
        return None
    return "inspector"


def fix_commands(project, group):
    """Typed commands for a verified fix (opened as a proposal), or None."""
    make = FIXES.get(group["code"])
    return make(project, group) if make else None
