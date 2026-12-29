"""Display names for project codes (families, materials, board roles, grain, operations), Qt-free.

Codes and object IDs are shown to engineers as they are; these are the readable names next to them.
"""
from __future__ import annotations

from .. import starter
from .strings import S, add, text

FAMILY = {
    "base": ("Base cabinet", "地柜", "地櫃"), "wall": ("Wall cabinet", "吊柜", "吊櫃"),
    "wardrobe": ("Wardrobe", "衣柜", "衣櫃"), "open": ("Open unit", "开放柜", "開放櫃"),
    "vanity": ("Vanity", "浴室柜", "浴室櫃"), "drawers": ("Drawer base", "抽屉柜", "抽屜櫃"),
    "corner": ("Corner cabinet", "转角柜", "轉角櫃"), "panel": ("Loose board", "独立板件", "獨立板件"),
    "worktop": ("Worktop", "台面", "檯面"),
}
MATERIAL = {
    "REF_WHITE_18": ("Reference white 18", "参考白色板 18", "參考白色板 18"),
    "REF_OAK_18": ("Reference oak 18", "参考橡木板 18", "參考橡木板 18"),
    "REF_BLUE_18": ("Reference blue 18", "参考蓝色板 18", "參考藍色板 18"),
    "REF_DARK_18": ("Reference dark 18", "参考深色板 18", "參考深色板 18"),
    "REF_GLASS_6": ("Reference glass 6", "参考玻璃 6", "參考玻璃 6"),
    "REF_STONE_20": ("Reference stone 20", "参考石材 20", "參考石材 20"),
    "REF_DRAWER_BOTTOM_6": ("Drawer bottom 6", "参考抽屉底板 6", "參考抽屜底板 6"),
    "REF_DRAWER_12": ("Drawer box 12", "参考抽屉围板 12", "參考抽屜圍板 12"),
    "REF_RAIL": ("Hanging rail tube", "挂衣杆管材", "掛衣桿管材"),
    **{key: (row["name"], row["name_zh"], row["name_zh"]) for key, row in starter.MATERIALS.items()},
}
GRAIN = {"vertical": ("Vertical", "竖纹", "豎紋"), "horizontal": ("Horizontal", "横纹", "橫紋"),
         "none": ("None", "无方向", "無方向"), "x": ("Board X (old)", "板件 X（旧）", "板件 X（舊）"),
         "y": ("Board Y (old)", "板件 Y（旧）", "板件 Y（舊）")}
ROLE = {
    "side-L": ("Left side", "左侧板", "左側板"), "side-R": ("Right side", "右侧板", "右側板"),
    "top": ("Top", "顶板", "頂板"), "bottom": ("Bottom", "底板", "底板"), "back": ("Back", "背板", "背板"),
    "toe": ("Toe kick", "踢脚板", "踢腳板"), "board": ("Board", "板件", "板件"), "front": ("Front", "前板", "前板"),
    "left": ("Left side", "左侧板", "左側板"), "right": ("Right side", "右侧板", "右側板"),
    "glass": ("Glass", "玻璃", "玻璃"), "inner-front": ("Inner front", "内前板", "內前板"),
    "inner-back": ("Inner back", "内后板", "內後板"),
    "mid": ("Fixed shelf", "固定层板", "固定層板"), "divider": ("Divider", "中立板", "中立板"), "rail": ("Hanging rail", "挂衣杆", "掛衣桿"),
    "end-L": ("Left end", "左端板", "左端板"), "back-2": ("Left back", "左背板", "左背板"), "toe-2": ("Left toe kick", "左踢脚板", "左踢腳板"),
    "blind-panel": ("Blind panel", "转角封板", "轉角封板"),
    "shelf": ("Shelf", "层板", "層板"), "door": ("Door", "门板", "門板"), "drawer": ("Drawer", "抽屉", "抽屜"),
}
DOOR_PART = {"left": ("left stile", "左竖框", "左豎框"), "right": ("right stile", "右竖框", "右豎框"),
             "top": ("top rail", "上横框", "上橫框"), "bottom": ("bottom rail", "下横框", "下橫框"),
             "glass": ("glass", "玻璃", "玻璃")}
OPERATION = {"blind_hole": ("Blind hole", "盲孔", "盲孔"), "through_hole": ("Through hole", "通孔", "通孔"),
             "straight_groove": ("Groove", "直槽", "直槽"), "rectangular_opening": ("Rectangular opening", "矩形开口", "矩形開口"),
             "round_opening": ("Round opening", "圆形开口", "圓形開口"), "side_hole": ("Side hole", "侧孔", "側孔"),
             "pocket": ("Pocket", "铣槽", "銑槽"), "mill_path": ("Milled path", "铣型", "銑型"),
             "kerf_slots": ("Bending kerfs", "弯板锯齿槽", "彎板鋸齒槽")}
EDGE = {"x_min": ("Edge X−", "X 最小侧", "X 最小側"), "x_max": ("Edge X+", "X 最大侧", "X 最大側"),
        "y_min": ("Edge Y−", "Y 最小侧", "Y 最小側"), "y_max": ("Edge Y+", "Y 最大侧", "Y 最大側")}
_LANG = {"en": 0, "zh-Hans": 1, "zh-Hant": 2}

for table, prefix in ((FAMILY, "fam"), (MATERIAL, "mat"), (GRAIN, "grain"), (ROLE, "role"), (DOOR_PART, "door"),
                      (OPERATION, "op"), (EDGE, "edge")):
    add({f"{prefix}.{key}": value for key, value in table.items()})


def name(table, key, lang="en"):
    value = table.get(key)
    return value[_LANG.get(lang, 0)] if value else key


def board_name(role, lang="en"):
    """``shelf-s2`` → Shelf 2, ``door-1-left`` → Door 1 left stile, ``drawer-2-front`` → Drawer 2 Front."""
    kind, _, suffix = role.partition("-")
    if role in ROLE:
        return name(ROLE, role, lang)
    if kind in ("shelf", "divider", "rail"):
        return f"{name(ROLE, kind, lang)} {suffix.removeprefix(kind[0])}"
    if kind in ("door", "drawer"):
        number, _, part = suffix.partition("-")
        table = DOOR_PART if kind == "door" else ROLE
        label = f"{name(ROLE, kind, lang)} {number}"
        return f"{label} {name(table, part, lang)}".rstrip() if part else label
    return role
