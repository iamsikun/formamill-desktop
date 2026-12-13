"""Direct manipulation in the model, Qt-free: tool keys, cabinet boxes, dimension anchors, Push/Pull and Move with
snapping, and the typed commands each gesture commits. Lengths are integer micrometres.

A drag only moves a lightweight box proxy; the gesture commits one native transaction on release (section 8: a full
native update measures 1.8 s p95 on the 24-cabinet fixture, too slow to run per mouse move).
"""
from __future__ import annotations

from .strings import add
from .units import to_unit_value

# Tool, key, icon. Only tools with a working implementation are listed (no disabled promises).
TOOLS = [
    ("select", "Space", "select"), ("move", "M", "move"), ("rotate", "Q", "rotate"), ("pushpull", "P", "pushpull"),
    ("tape", "T", "tape"), ("erase", "E", "erase"), ("orbit", "O", "orbit"), ("pan", "H", "pan"),
    ("zoom", "Z", "zoom"), ("zoom_extents", "Shift+Z", "zoom_extents"), ("library", "L", "library"),
]
add({
    "tool.select": ("Select", "选择", "選擇"), "tool.move": ("Move", "移动", "移動"), "tool.rotate": ("Rotate", "旋转", "旋轉"),
    "tool.pushpull": ("Push/Pull", "推拉", "推拉"), "tool.tape": ("Tape measure", "卷尺", "捲尺"),
    "tool.erase": ("Erase", "删除", "刪除"), "tool.orbit": ("Orbit", "环绕", "環繞"), "tool.pan": ("Pan", "平移", "平移"),
    "tool.zoom": ("Zoom", "缩放", "縮放"), "tool.zoom_extents": ("Zoom extents", "全部显示", "全部顯示"),
    "tool.library": ("Library", "柜体库", "櫃體庫"),
    "hint.select": ("Click a cabinet to select it · double-click to edit its boards · Shift-click to add",
                    "单击选择柜体 · 双击编辑板件 · Shift 单击加选", "單擊選擇櫃體 · 雙擊編輯板件 · Shift 單擊加選"),
    "hint.move": ("Drag a cabinet along the floor; it snaps to neighbours. Release to apply as one undo step.",
                  "沿地面拖动柜体，会吸附到相邻柜体。松开后作为一步可撤销操作应用。", "沿地面拖動櫃體，會吸附到相鄰櫃體。放開後作為一步可復原操作套用。"),
    "hint.rotate": ("Click a cabinet to turn it 90°.", "单击柜体旋转 90°。", "單擊櫃體旋轉 90°。"),
    "hint.pushpull": ("Drag a side of a cabinet to resize it; it snaps to neighbours and the run end.",
                      "拖动柜体一侧调整尺寸，会吸附到相邻柜体和柜列末端。", "拖動櫃體一側調整尺寸，會吸附到相鄰櫃體和櫃列末端。"),
    "hint.tape": ("Click two points to measure between them.", "单击两点测量距离。", "單擊兩點測量距離。"),
    "hint.erase": ("Click a cabinet to delete it (Undo brings it back).", "单击柜体删除（可撤销）。", "單擊櫃體刪除（可復原）。"),
    "hint.orbit": ("Drag to orbit. Middle-drag orbits with any tool.", "拖动以环绕。任何工具下中键拖动均可环绕。",
                   "拖動以環繞。任何工具下中鍵拖動均可環繞。"),
    "hint.pan": ("Drag to pan. Shift and middle-drag pans with any tool.", "拖动以平移。任何工具下 Shift+中键拖动均可平移。",
                 "拖動以平移。任何工具下 Shift+中鍵拖動均可平移。"),
    "hint.zoom": ("Drag up or down to zoom. The wheel zooms at the cursor with any tool.", "上下拖动以缩放。任何工具下滚轮在光标处缩放。",
                  "上下拖動以縮放。任何工具下滾輪在游標處縮放。"),
    "hint.context": ("Inside {iid}: click a board · Esc steps out", "正在编辑 {iid}：单击板件 · Esc 退出", "正在編輯 {iid}：單擊板件 · Esc 退出"),
    "measure.width": ("Width", "宽度", "寬度"), "measure.depth": ("Depth", "深度", "深度"), "measure.height": ("Height", "高度", "高度"),
    "measure.distance": ("Distance", "距离", "距離"), "measure.offset": ("Move by", "移动距离", "移動距離"),
    "bar.resize": ("Resize", "调整尺寸", "調整尺寸"), "bar.duplicate": ("Duplicate", "复制", "複製"),
    "bar.mirror": ("Mirror", "镜像", "鏡像"), "bar.more": ("More", "更多", "更多"),
    "bar.ask": ("Ask about {iid}", "就 {iid} 提问", "就 {iid} 提問"),
    "view.3d": ("3D", "3D", "3D"), "view.plan": ("Plan", "平面", "平面"), "view.elevation": ("Elevation", "立面", "立面"),
    "display.materials": ("Materials", "材质", "材質"), "display.completeness": ("Completeness", "完整度", "完整度"),
    "view.fit": ("Fit selection", "适配选中", "適配選取"),
    "legend.completeness": ("Complete or assumed · Needs a decision · Out of the cut list",
                            "完整或默认 · 需要决定 · 不在拆单中", "完整或預設 · 需要決定 · 不在拆單中"),
    "breadcrumb.root": ("{room}", "{room}", "{room}"),
    "nav.hint": ("Middle-drag orbits · Shift+middle-drag pans · the wheel zooms at the cursor · O, H, Z do the same with the left button",
                 "中键拖动环绕 · Shift+中键拖动平移 · 滚轮在光标处缩放 · O、H、Z 用左键实现同样操作",
                 "中鍵拖動環繞 · Shift+中鍵拖動平移 · 滾輪在游標處縮放 · O、H、Z 以左鍵達成同樣操作"),
    "nav.hint.dismiss": ("Got it", "知道了", "知道了"),
})
SNAP_UM = 30_000          # snap when within 30 mm of a candidate


def cabinet_box(compiled, iid):
    """Axis-aligned bounds of a cabinet's finished parts: ((xmin, ymin, zmin), (xmax, ymax, zmax)) in um."""
    pts = []
    for row in compiled["parts"]:
        if row["module_id"] != iid:
            continue
        for i in range(8):
            pts.append([o + sum(row["finished"][k] * v for k, v in enumerate(column) if i & (1 << k))
                        for o, column in zip(row["origin"], zip(*row["axes"]))])
    if not pts:
        return None
    return tuple(min(p[a] for p in pts) for a in range(3)), tuple(max(p[a] for p in pts) for a in range(3))


def dimension_anchors(box):
    """Start and end points (um) of the width, depth and height labels around a cabinet box, SketchUp style:
    width along the front top edge, height up the front left edge, depth along the top left edge."""
    (x0, y0, z0), (x1, y1, z1) = box
    return {"width": ((x0, y0, z1), (x1, y0, z1)), "height": ((x0, y0, z0), (x0, y0, z1)),
            "depth": ((x0, y0, z1), (x0, y1, z1))}


def nearest_face(box, point):
    """Which face of ``box`` a picked point (um) lies on: (axis index, +1 for the max side or -1 for the min side)."""
    best = None
    for axis in range(3):
        for side, value in ((-1, box[0][axis]), (1, box[1][axis])):
            d = abs(point[axis] - value)
            if best is None or d < best[0]:
                best = (d, axis, side)
    return best[1], best[2]


def snap(value, candidates, tolerance=SNAP_UM):
    """Snap ``value`` (um) to the closest candidate within tolerance, else to a whole millimetre."""
    close = [c for c in candidates if abs(c - value) <= tolerance]
    if close:
        return min(close, key=lambda c: abs(c - value)), True
    return int(round(value / 1000)) * 1000, False


def neighbours(project, compiled, iid, axis):
    """Face coordinates of the other cabinets in the same row along ``axis``, plus 0 (the wall start)."""
    me = cabinet_box(compiled, iid)
    values = {0}
    for other in project["instances"]:
        if other == iid:
            continue
        box = cabinet_box(compiled, other)
        if box is None:
            continue
        # same row: overlapping height range
        if box[1][2] <= me[0][2] or box[0][2] >= me[1][2]:
            continue
        values.update((box[0][axis], box[1][axis]))
    return sorted(values)


FIELD_OF_AXIS = {0: "width", 1: "depth", 2: "height"}


def push_pull(project, compiled, iid, axis, side, delta_um):
    """Resize a cabinet by dragging one face. Returns (new box, commands, snapped)."""
    box = cabinet_box(compiled, iid)
    lo, hi = list(box[0]), list(box[1])
    candidates = neighbours(project, compiled, iid, axis) if axis != 2 else []
    if side > 0:
        hi[axis], snapped = snap(hi[axis] + delta_um, candidates)
        hi[axis] = max(hi[axis], lo[axis] + 1000)
    else:
        lo[axis], snapped = snap(lo[axis] + delta_um, candidates)
        lo[axis] = min(lo[axis], hi[axis] - 1000)
    item = project["instances"][iid]
    shape = project["definitions"][item["definition"]]
    field = FIELD_OF_AXIS[axis]
    if item["turn"] % 2 and axis in (0, 1):
        field = FIELD_OF_AXIS[1 - axis]
    size = hi[axis] - lo[axis]
    commands = [{"action": "SetDimension", "target": iid, "field": field, "value": to_unit_value(size + shape[field] - (box[1][axis] - box[0][axis])),
                 "unit": "mm"}]
    shift = lo[axis] - box[0][axis]
    if shift:
        offset = [0, 0, 0]
        offset[axis] = shift
        commands.append({"action": "Move", "target": iid, "position": [to_unit_value(v) for v in offset],
                         "unit": "mm", "relative": True})
    return (tuple(lo), tuple(hi)), commands, snapped


def move(project, compiled, iid, dx_um, dy_um):
    """Move a cabinet along the floor, snapping its sides to neighbours' sides. Returns (new box, command, snapped)."""
    box = cabinet_box(compiled, iid)
    result, snapped_any = [0, 0, 0], False
    for axis, delta in ((0, dx_um), (1, dy_um)):
        if not delta:
            continue
        candidates = neighbours(project, compiled, iid, axis)
        width = box[1][axis] - box[0][axis]
        lo, s1 = snap(box[0][axis] + delta, candidates)
        hi, s2 = snap(box[1][axis] + delta, candidates)
        if s2 and (not s1 or abs(hi - (box[1][axis] + delta)) < abs(lo - (box[0][axis] + delta))):
            lo = hi - width
        result[axis] = lo - box[0][axis]
        snapped_any |= s1 or s2
    new = tuple(a + d for a, d in zip(box[0], result)), tuple(a + d for a, d in zip(box[1], result))
    command = {"action": "Move", "target": iid, "position": [to_unit_value(v) for v in result], "unit": "mm",
               "relative": True}
    return new, command, snapped_any


def rotate_quarter(project, iid):
    return {"action": "Rotate", "target": iid, "quarter_turns": (project["instances"][iid]["turn"] + 1) % 4}


def duplicate(project, iid, new_id):
    """Duplicate as an independent copy placed just right of the original (SketchUp's Move with Option/Ctrl)."""
    item = project["instances"][iid]
    width = project["definitions"][item["definition"]]["width"]
    x, y, z = item["origin"]
    return {"action": "Copy", "target": iid, "mode": "independent", "new_id": new_id, "unit": "mm",
            "position": [to_unit_value(x + width), to_unit_value(y), to_unit_value(z)]}


def box_rows(box):
    """A box (um) as one pseudo part row the overlay can draw."""
    (x0, y0, z0), (x1, y1, z1) = box
    return [{"finished": [x1 - x0, y1 - y0, z1 - z0], "origin": [x0, y0, z0], "axes": [(1, 0, 0), (0, 1, 0), (0, 0, 1)]}]


def completeness_role(row, in_scope=True):
    """Display role for Completeness mode: out of the cut list, needs a decision, or complete/assumed."""
    if not in_scope or not row.get("in_draft_scope", True):
        return "line2"
    values = (row.get("completeness") or {}).values()
    return "warn" if "undefined" in values else "ok"
