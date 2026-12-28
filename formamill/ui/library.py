"""The cabinet library: templates the Library tab offers and the typed Insert command each one produces. Qt-free."""
from __future__ import annotations

from . import visuals  # noqa: F401 (decor and appliances share the Library tab)
from .strings import add

# family: (en, zh-Hans, zh-Hant), width, depth, height (mm), doors, drawers, elevation (mm)
TEMPLATES = {
    "base": (("Base cabinet", "地柜", "地櫃"), 600, 560, 720, 2, 0, 0),
    "drawers": (("Drawer base", "抽屉柜", "抽屜櫃"), 600, 560, 720, 0, 3, 0),
    "wall": (("Wall cabinet", "吊柜", "吊櫃"), 600, 330, 720, 2, 0, 1450),
    "wardrobe": (("Wardrobe", "衣柜", "衣櫃"), 900, 580, 2100, 2, 0, 0),
    "open": (("Open shelf unit", "开放柜", "開放櫃"), 600, 350, 720, 0, 0, 0),
    "vanity": (("Vanity", "浴室柜", "浴室櫃"), 600, 480, 580, 2, 0, 0),
    "corner": (("Corner base", "转角柜", "轉角櫃"), 900, 560, 720, 1, 0, 0),
    "panel": (("Loose board", "独立板件", "獨立板件"), 600, 560, 18, 0, 0, 0),
    "worktop": (("Worktop", "台面", "檯面"), 2000, 600, 20, 0, 0, 870),
}
add({f"family.{k}": v[0] for k, v in TEMPLATES.items()})
add({
    "library.hint": ("Click a template to place it at the end of the run. Every insert is one undoable step.",
                     "单击模板，放到柜列末端。每次插入都可撤销。", "單擊範本，放到櫃列末端。每次插入都可復原。"),
    "library.size": ("{w} × {d} × {h} mm", "{w} × {d} × {h} 毫米", "{w} × {d} × {h} 毫米"),
    "library.empty": ("Open or create a project to place cabinets.", "打开或新建工程后放置柜体。", "開啟或新建工程後放置櫃體。"),
})


def next_position(project, family):
    """Place a new cabinet to the right of the furthest cabinet on the floor row, at the family's elevation."""
    _, _, _, _, _, _, elevation = TEMPLATES[family]
    right = 0
    for item in project["instances"].values():
        shape = project["definitions"][item["definition"]]
        if item["origin"][1] == 0:
            right = max(right, item["origin"][0] + shape["width"])
    return [right / 1000, 0, elevation]


def insert_command(project, family, new_id):
    _, width, depth, height, doors, drawers, _ = TEMPLATES[family]
    command = {"action": "Insert", "id": new_id, "family": family, "width": width, "depth": depth,
               "height": height, "unit": "mm", "position": next_position(project, family)}
    if doors:
        command["doors"] = doors
    if drawers:
        command["drawers"] = drawers
    return command


def next_id(project, family):
    prefix = {"base": "B", "drawers": "D", "wall": "W", "wardrobe": "T", "open": "O", "vanity": "V",
              "corner": "C", "panel": "P", "worktop": "WT"}[family]
    taken = set(project["instances"]) | set(project["definitions"])
    n = 1
    while f"{prefix}-{n:02}" in taken:
        n += 1
    return f"{prefix}-{n:02}"
