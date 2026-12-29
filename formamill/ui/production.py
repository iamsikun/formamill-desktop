"""Drilling, construction rules and router nesting in the window, Qt-free: strings, what each control shows and the
command it sends. The settings live in ``formamill.production``."""
from __future__ import annotations

from ..production import JOINERY_SIZES, RULE_SIZES, preset_of, start_profile
from ..joinery import REFERENCE as JOINERY, PRESETS
from ..router_nesting import DEFAULT as ROUTER
from .strings import add, text
from .units import format_length, parse, to_unit_value

KEYS = ("joinery", "rule_overrides", "router_profile")
GROUPS = {
    "connectors": ("end_distance", "max_spacing", "short_joint", "cam_min_thickness", "screw_min_thickness", "cam_diameter",
                   "cam_depth", "cam_setback", "bolt_face_diameter", "bolt_face_depth", "bolt_edge_diameter", "dowel_offset",
                   "dowel_diameter", "dowel_face_depth", "dowel_edge_depth", "screw_clearance_diameter",
                   "screw_pilot_diameter", "screw_pilot_depth"),
    "hinges": ("hinge_plate_setback", "hinge_plate_spacing", "hinge_plate_diameter", "hinge_plate_depth",
               "hinge_end_distance", "hinge_cup_diameter", "hinge_cup_depth", "hinge_cup_edge_distance"),
    "slides": ("slide_height_offset", "slide_screw_diameter", "slide_screw_depth", "slide_box_screw_depth"),
    "pins": ("shelf_pin_setback", "shelf_pin_drop", "shelf_pin_diameter", "shelf_pin_depth"),
}
assert sorted(k for keys in GROUPS.values() for k in keys) == sorted(JOINERY_SIZES)
ROUTER_FIELDS = ("sheet_width", "sheet_height", "spacing", "trim")
ROUTER_MORE = ("min_remnant_width", "min_remnant_height", "small_part_width", "small_part_height")
add({
    "prod.drilling": ("Drilling", "钻孔", "鑽孔"),
    "prod.off": ("Off", "关闭", "關閉"),
    "prod.preset.cam_dowel": ("Cams and dowels", "偏心件加木榫", "偏心件加木榫"),
    "prod.preset.dowel": ("Dowels only", "仅木榫", "僅木榫"),
    "prod.preset.screw": ("Screws", "螺丝", "螺絲"),
    "prod.connector": ("Joints", "连接方式", "連接方式"),
    "prod.drilling.off": ("No holes are generated. Choose a joint type to drill joints, hinges, slides and shelf pins.",
                          "未生成孔位。选择连接方式后，将生成连接件、铰链、滑轨和层板托的孔。",
                          "未產生孔位。選擇連接方式後，將產生連接件、鉸鏈、滑軌和層板托的孔。"),
    "prod.drilling.on": ("{n} holes on {boards} boards. Reference sizes: check them against your hardware.",
                         "{boards} 块板件共 {n} 个孔。参考尺寸，请与所用五金核对。",
                         "{boards} 塊板件共 {n} 個孔。參考尺寸，請與所用五金核對。"),
    "prod.drilling.bad": ("{n} holes clash or leave the board. See Check.", "{n} 个孔冲突或超出板件，请查看“检查”。",
                          "{n} 個孔衝突或超出板件，請查看「檢查」。"),
    "prod.plate": ("Hinge plate", "铰链底座", "鉸鏈底座"),
    "prod.plate.cross": ("Cross", "十字形", "十字形"),
    "prod.plate.inline": ("Inline", "直形", "直形"),
    "prod.plate.cross.hint": ("Two holes one above the other, centred on the hinge.", "两孔上下排列，以铰链中心对称。",
                              "兩孔上下排列，以鉸鏈中心對稱。"),
    "prod.plate.inline.hint": ("Two holes one behind the other, at the hinge height.", "两孔前后排列，与铰链同高。",
                               "兩孔前後排列，與鉸鏈同高。"),
    "prod.sizes": ("Drilling sizes", "钻孔尺寸", "鑽孔尺寸"),
    "prod.sizes.sum": ("{n} changed from the reference", "{n} 项不同于参考值", "{n} 項不同於參考值"),
    "prod.sizes.same": ("Reference values", "参考值", "參考值"),
    "prod.reset": ("Back to reference values", "恢复参考值", "恢復參考值"),
    "prod.group.connectors": ("Joints", "连接件", "連接件"), "prod.group.hinges": ("Hinges", "铰链", "鉸鏈"),
    "prod.group.slides": ("Drawer slides", "抽屉滑轨", "抽屜滑軌"), "prod.group.pins": ("Shelf pins", "层板托", "層板托"),
    "prod.slide_positions": ("Screws from front", "螺丝距前边", "螺絲距前邊"),
    "prod.slide_positions.tip": ("Distances from the front, separated by commas.", "距前边的距离，用逗号分隔。",
                                 "距前邊的距離，用逗號分隔。"),
    "prod.rules": ("Construction rules", "结构规则", "結構規則"),
    "prod.rules.hinges": ("Hinges per door", "每扇门铰链数", "每扇門鉸鏈數"),
    "prod.rules.upto": ("Door up to", "门高不超过", "門高不超過"),
    "prod.rules.taller": ("Taller doors", "更高的门", "更高的門"),
    "prod.router": ("Router nesting", "数控排版", "數控排版"),
    "prod.router.use": ("Nest for a CNC router", "按数控开料机排版", "按數控開料機排版"),
    "prod.router.hint": ("Parts need not lie on saw lines. Catalogue boards keep the maker's sheet size. Reference layout only: it holds "
                         "no toolpaths.", "板件不必沿锯切线排列。目录板材使用厂家原板尺寸。仅为参考排版，不含刀路。",
                         "板件不必沿鋸切線排列。目錄板材使用廠家原板尺寸。僅為參考排版，不含刀路。"),
    "prod.router.more": ("Offcuts and small parts", "余料与小件", "餘料與小件"),
    "prod.router.grain": ("Sheet grain", "原板纹理", "原板紋理"),
    "prod.router.grain.x": ("Along X", "沿 X", "沿 X"), "prod.router.grain.y": ("Along Y", "沿 Y", "沿 Y"),
    "prod.router.grain.none": ("None", "无", "無"),
    "prod.router.tab": ("Router", "数控排版", "數控排版"),
    "prod.router.off": ("Router nesting is off. Turn it on in the panel on the left.", "数控排版未开启。请在左侧面板中开启。",
                        "數控排版未開啟。請在左側面板中開啟。"),
    "prod.router.result": ("{sheets} sheets · {used}% used · {parts} parts placed", "{sheets} 张 · 利用率 {used}% · 已排 {parts} 块",
                           "{sheets} 張 · 利用率 {used}% · 已排 {parts} 塊"),
    "prod.router.saw": ("Panel saw: {sheets} sheets", "裁板锯：{sheets} 张", "裁板鋸：{sheets} 張"),
    "prod.router.unplaced": ("{n} parts do not fit the sheet: {parts}", "{n} 块板件放不下：{parts}", "{n} 塊板件放不下：{parts}"),
    "prod.router.package": ("The reference package includes this layout and its cutting diagrams.",
                            "参考包包含此排版及开料图。", "參考包包含此排版及開料圖。"),
    "prod.router.failed": ("No router layout: {reason}", "无法排版：{reason}", "無法排版：{reason}"),
    "prod.holes.front": ("Front", "正面", "正面"), "prod.holes.back": ("Back", "背面", "背面"),
    "prod.holes.edge": ("Edges", "侧边", "側邊"),
    "prod.holes.legend": ("Solid: front · dashed: back · bars: edge holes", "实线：正面 · 虚线：背面 · 短条：侧孔",
                          "實線：正面 · 虛線：背面 · 短條：側孔"),
    "prod.sum.drilling": ("Drilling: {before} → {after}", "钻孔：{before} → {after}", "鑽孔：{before} → {after}"),
    "prod.sum.joinery": ("Drilling sizes changed", "钻孔尺寸已修改", "鑽孔尺寸已修改"),
    "prod.sum.rule_overrides": ("Construction rules changed", "结构规则已修改", "結構規則已修改"),
    "prod.sum.router_profile": ("Router nesting changed", "数控排版设置已修改", "數控排版設定已修改"),
})
HOLES = {
    "bolt": ("Cam bolt", "偏心件螺杆", "偏心件螺桿"), "cam": ("Cam", "偏心轮", "偏心輪"), "dowel": ("Dowel", "木榫", "木榫"),
    "screw": ("Screw clearance", "螺丝过孔", "螺絲過孔"), "pilot": ("Screw pilot", "螺丝底孔", "螺絲底孔"),
    "hinge-cup": ("Hinge cup", "铰链杯孔", "鉸鏈杯孔"), "hinge-plate": ("Hinge plate", "铰链底座", "鉸鏈底座"),
    "slide": ("Drawer slide", "抽屉滑轨", "抽屜滑軌"), "shelf-pin": ("Shelf pin", "层板托", "層板托"),
}
SIZES = {
    "end_distance": ("First from joint end", "首个距接缝端", "首個距接縫端"), "max_spacing": ("Largest gap", "最大间距", "最大間距"),
    "short_joint": ("One connector below", "短于此只装一个", "短於此只裝一個"),
    "cam_min_thickness": ("Thinnest board for cams", "偏心件最小板厚", "偏心件最小板厚"),
    "screw_min_thickness": ("Thinnest board for screws", "螺丝最小板厚", "螺絲最小板厚"),
    "cam_diameter": ("Cam diameter", "偏心轮直径", "偏心輪直徑"), "cam_depth": ("Cam depth", "偏心轮深度", "偏心輪深度"),
    "cam_setback": ("Cam from edge", "偏心轮距边", "偏心輪距邊"),
    "bolt_face_diameter": ("Bolt, face diameter", "螺杆板面孔径", "螺桿板面孔徑"),
    "bolt_face_depth": ("Bolt, face depth", "螺杆板面孔深", "螺桿板面孔深"),
    "bolt_edge_diameter": ("Bolt, edge diameter", "螺杆侧孔直径", "螺桿側孔直徑"),
    "dowel_offset": ("Dowel from connector", "木榫距连接件", "木榫距連接件"), "dowel_diameter": ("Dowel diameter", "木榫直径", "木榫直徑"),
    "dowel_face_depth": ("Dowel, face depth", "木榫板面孔深", "木榫板面孔深"),
    "dowel_edge_depth": ("Dowel, edge depth", "木榫侧孔深", "木榫側孔深"),
    "screw_clearance_diameter": ("Screw clearance", "螺丝过孔直径", "螺絲過孔直徑"),
    "screw_pilot_diameter": ("Pilot diameter", "底孔直径", "底孔直徑"), "screw_pilot_depth": ("Pilot depth", "底孔深度", "底孔深度"),
    "hinge_plate_setback": ("Plate from front", "底座距前边", "底座距前邊"),
    "hinge_plate_spacing": ("Plate hole spacing", "底座孔距", "底座孔距"),
    "hinge_plate_diameter": ("Plate hole diameter", "底座孔径", "底座孔徑"), "hinge_plate_depth": ("Plate hole depth", "底座孔深", "底座孔深"),
    "hinge_end_distance": ("Hinge from door end", "铰链距门端", "鉸鏈距門端"),
    "hinge_cup_diameter": ("Cup diameter", "杯孔直径", "杯孔直徑"), "hinge_cup_depth": ("Cup depth", "杯孔深度", "杯孔深度"),
    "hinge_cup_edge_distance": ("Cup centre from edge", "杯孔中心距边", "杯孔中心距邊"),
    "slide_height_offset": ("Above drawer bottom", "高于抽屉底边", "高於抽屜底邊"),
    "slide_screw_diameter": ("Screw diameter", "螺丝孔径", "螺絲孔徑"), "slide_screw_depth": ("Depth in side", "侧板孔深", "側板孔深"),
    "slide_box_screw_depth": ("Depth in drawer", "抽屉孔深", "抽屜孔深"),
    "shelf_pin_setback": ("From shelf edge", "距层板边", "距層板邊"), "shelf_pin_drop": ("Below shelf", "低于层板", "低於層板"),
    "shelf_pin_diameter": ("Pin diameter", "层板托孔径", "層板托孔徑"), "shelf_pin_depth": ("Pin depth", "层板托孔深", "層板托孔深"),
    "toe_setback": ("Toe kick setback", "踢脚内缩", "踢腳內縮"), "drawer_wall": ("Drawer side thickness", "抽屉侧板厚", "抽屜側板厚"),
    "drawer_base": ("Drawer bottom thickness", "抽屉底板厚", "抽屜底板厚"),
    "drawer_side_clearance": ("Slide space, each side", "滑轨每侧间隙", "滑軌每側間隙"),
    "internal_drawer_side_clearance": ("Internal drawer, each side", "内抽屉每侧间隙", "內抽屜每側間隙"),
    "drawer_depth_clearance": ("Space behind drawer", "抽屉后方间隙", "抽屜後方間隙"),
    "drawer_front_offset": ("Drawer box from front", "抽屉盒距前边", "抽屜盒距前邊"),
    "drawer_lift": ("Space above and below", "抽屉上下间隙", "抽屜上下間隙"),
    "drawer_max_wall_height": ("Tallest drawer side", "抽屉侧板最高", "抽屜側板最高"),
    "glass_rail": ("Glass door frame width", "玻璃门框宽", "玻璃門框寬"), "glass_thickness": ("Glass thickness", "玻璃厚度", "玻璃厚度"),
    "sheet_width": ("Sheet X", "原板 X", "原板 X"), "sheet_height": ("Sheet Y", "原板 Y", "原板 Y"),
    "spacing": ("Gap between parts", "板件间距", "板件間距"), "trim": ("Trim", "修边", "修邊"),
    "min_remnant_width": ("Keep offcuts from, long", "余料最小长", "餘料最小長"),
    "min_remnant_height": ("Keep offcuts from, short", "余料最小宽", "餘料最小寬"),
    "small_part_width": ("Small part below, long", "小件长小于", "小件長小於"),
    "small_part_height": ("Small part below, short", "小件宽小于", "小件寬小於"),
}
add({f"hole.{k}": v for k, v in HOLES.items()})
add({f"prod.size.{k}": v for k, v in SIZES.items()})


# ---------------------------------------------------------------------------------------------- what is shown

def drilling_view(p, compiled, lang="en"):
    preset = preset_of(p)
    options = [("off", text("prod.off", lang)), *((k, text(f"prod.preset.{k}", lang)) for k in PRESETS)]
    if preset is None:
        return {"preset": "off", "options": options, "note": text("prod.drilling.off", lang), "problem": None}
    rules = compiled["joinery_rules"]
    made = [op for op in compiled["operations"] if op.get("generated")]
    bad = sum(1 for op in made if op["validation_errors"])
    reference = JOINERY[p["joinery"]["rules"]]
    changed = [k for k in (*JOINERY_SIZES, "slide_positions") if rules[k] != reference[k]]
    return {"preset": preset, "options": options, "plate": rules["hinge_plate"], "rules": rules,
            "plates": [(k, text(f"prod.plate.{k}", lang)) for k in ("cross", "inline")],
            "plate_hint": text(f"prod.plate.{rules['hinge_plate']}.hint", lang),
            "note": text("prod.drilling.on", lang, n=len(made), boards=len({op["part_id"] for op in made})),
            "problem": text("prod.drilling.bad", lang, n=bad) if bad else None,
            "changed": len(changed), "summary": changed_text(len(changed), lang)}


def changed_text(n, lang="en"):
    return text("prod.sizes.sum", lang, n=n) if n else text("prod.sizes.same", lang)


def rules_view(p, compiled, lang="en"):
    changed = len(set(p.get("rule_overrides", {})) - {"note"})
    return {"rules": compiled["rules"], "sizes": RULE_SIZES, "hinges": compiled["rules"]["hinges_by_door_height"],
            "changed": changed, "summary": changed_text(changed, lang)}


def router_result(layout, lang="en"):
    """The router result of a Make layout (``make.layout_for``), or None while there is none to show."""
    router = (layout or {}).get("router")
    if not router:
        return None
    if "error" in router:
        return {"text": text("prod.router.failed", lang, reason=router["error"]), "problem": None, "sheets": []}
    placed = sum(len(s["placements"]) for s in router["sheets"])
    missing = [row["part_id"] for row in router["unplaced"]]
    names = ", ".join(missing[:4]) + ("…" if len(missing) > 4 else "")
    return {"text": text("prod.router.result", lang, sheets=len(router["sheets"]), parts=placed,
                         used=round(100 * (router["utilization"] or 0))),
            "saw": text("prod.router.saw", lang, sheets=len(layout["sheets"])),
            "problem": text("prod.router.unplaced", lang, n=len(missing), parts=names) if missing else None,
            "sheets": [router_drawing(s) for s in router["sheets"]]}


def router_drawing(sheet):
    """The same drawing record as ``make.sheet_drawing``, for one router sheet, with its reusable offcuts."""
    used = sum(q["w"] * q["h"] for q in sheet["placements"])
    return {"stock_id": sheet["stock_id"], "size": (sheet["width"], sheet["height"]), "trim": sheet["trim"],
            "parts": [{"part_id": q["part_id"], "rect": [q["x"], q["y"], q["w"], q["h"]], "rotated": q["rotated_90"]}
                      for q in sheet["placements"]],
            "offcuts": [[o["x"], o["y"], o["w"], o["h"]] for o in sheet["offcuts"]],
            "usage": round(100 * used / (sheet["width"] * sheet["height"])), "material": sheet["material"]}


def hole_groups(operations, lang="en"):
    """Equal holes as one line: ``4 × Hinge plate · ⌀5 × 12 · Front``."""
    groups = {}
    for op in operations:
        side = op["face"] if op["face"] in ("front", "back") else "edge"
        key = (op.get("generated"), op["type"], tuple(op.get("size", ())), op.get("depth"), side)
        groups[key] = groups.get(key, 0) + 1
    rows = []
    for (kind, op_type, size, depth, side), n in groups.items():
        name = text(f"hole.{kind}", lang) if kind in HOLES else text(f"op.{op_type}", lang)
        shape = f"⌀{format_length(size[0])}" if len(size) == 1 else " × ".join(format_length(v) for v in size)
        rows.append({"count": n, "generated": kind is not None,
                     "text": " · ".join(v for v in (f"{n} × {name}", shape + (f" × {format_length(depth)}" if depth else ""),
                                                    text(f"prod.holes.{side}", lang)) if v)})
    return rows


def hole_marks(operations):
    """Round holes for the board drawing, in board coordinates: face holes as circles, edge holes as bars."""
    marks = []
    for op in operations:
        if "at" not in op or len(op.get("size", ())) != 1:
            continue
        along, across = op["at"]
        mark = {"face": op["face"], "diameter": op["size"][0], "depth": op["depth"], "bad": bool(op["validation_errors"])}
        if op["face"] in ("front", "back"):
            mark.update(x=along, y=across)
        else:
            mark.update(along=along)
        marks.append(mark)
    return marks


# ---------------------------------------------------------------------------------------------- commands

def preset_command(preset):
    if preset == "off":
        return {"action": "SetJoineryRules", "remove": True}
    return {"action": "SetJoineryPreset", "preset": preset}


def plate_command(plate):
    return {"action": "SetJoineryRules", "hinge_plate": plate}


def size_command(action, key, value_um):
    return {"action": action, "unit": "mm", "sizes": {key: to_unit_value(value_um)}}


def reset_command(action):
    return {"action": action, "reset": True}


def slide_positions_command(typed, unit="mm"):
    """Distances typed as ``37, 165, 293``, in the window's unit."""
    values = [parse(v, unit, minimum=1) for v in typed.replace("，", ",").replace("、", ",").split(",") if v.strip()]
    return {"action": "SetJoineryRules", "unit": "mm", "slide_positions": [to_unit_value(v) for v in values]}


def hinges_command(table, row, *, count=None, up_to=None):
    """The hinge table with one row changed."""
    rows = [list(r) for r in table]
    if count is not None:
        rows[row][1] = count
    if up_to is not None:
        rows[row][0] = up_to
    return {"action": "SetConstructionRules", "unit": "mm", "hinges": [
        {"count": n, **({} if limit is None else {"up_to": to_unit_value(limit)})} for limit, n in rows]}


def router_command(p, on):
    """Turning router nesting on starts from the project's own sheet, so nobody types it twice."""
    if not on:
        return {"action": "SetRouterProfile", "remove": True}
    start = start_profile(p)
    return {"action": "SetRouterProfile", "unit": "mm", "grain_axis": start["grain_axis"],
            "sizes": {k: to_unit_value(start[k]) for k in ROUTER_FIELDS}}


# ---------------------------------------------------------------------------------------------- change summaries

def summary_parts(fields, lang="en"):
    """Readable phrases for a change to these settings, and how many field rows they cover."""
    rows = [row for row in fields if row["field"][0] in KEYS]
    parts = []

    def connector(value):
        if value is None:
            return None
        return value.get("overrides", {}).get("connector", JOINERY[value["rules"]]["connector"])

    for key in KEYS:
        mine = [row for row in rows if row["field"][0] == key]
        if not mine:
            continue
        pair = None
        for row in mine if key == "joinery" else ():
            path, before, after = row["field"], row["before"], row["after"]
            default = JOINERY["REF_CONNECT_1"]["connector"]
            if len(path) == 1:
                pair = connector(before), connector(after)
            elif path[1:] == ["overrides"]:
                pair = tuple((v or {}).get("connector", default) for v in (before, after))
            elif path[1:] == ["overrides", "connector"]:
                pair = before or default, after or default
        if pair and pair[0] != pair[1]:
            names = [text(f"prod.preset.{v}", lang) if v else text("prod.off", lang) for v in pair]
            parts.append(text("prod.sum.drilling", lang, before=names[0], after=names[1]))
        else:
            parts.append(text(f"prod.sum.{key}", lang))
    return parts, len(rows)
