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
    "corner": (("L-shaped corner", "L 形转角柜", "L 形轉角櫃"), 900, 900, 720, 2, 0, 0),
    "corner-blind": (("Blind corner", "盲角柜", "盲角櫃"), 1000, 560, 720, 1, 0, 0),
    "panel": (("Loose board", "独立板件", "獨立板件"), 600, 560, 18, 0, 0, 0),
    "worktop": (("Worktop", "台面", "檯面"), 2000, 600, 20, 0, 0, 870),
}
CORNERS = {"corner": ("L", 560), "corner-blind": ("blind", 560)}       # template: (kernel type, size in mm)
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
        corner = shape.get("corner", {})
        front = shape["depth"] - corner["arm"] if corner.get("type") == "L" else 0
        if item["origin"][1] + front == 0:           # the fronts line up, wherever the walls are
            right = max(right, item["origin"][0] + shape["width"])
    y = CORNERS[family][1] - TEMPLATES[family][2] if CORNERS.get(family, ("",))[0] == "L" else 0
    return [right / 1000, y, elevation]


def insert_command(project, family, new_id):
    _, width, depth, height, doors, drawers, _ = TEMPLATES[family]
    command = {"action": "Insert", "id": new_id, "family": family.split("-")[0], "width": width, "depth": depth,
               "height": height, "unit": "mm", "position": next_position(project, family)}
    if doors:
        command["doors"] = doors
    if drawers:
        command["drawers"] = drawers
    if family in CORNERS:
        command["corner"], command["corner_size"] = CORNERS[family]
    return command


def insert_commands(project, family, new_id):
    """The insert, turned to the right-hand corner when it ends a run instead of starting one."""
    command = insert_command(project, family, new_id)
    ends_run = family in CORNERS and command["position"][0] > 0
    return [command, *([{"action": "Mirror", "target": new_id, "mirrored": True}] if ends_run else [])]


def next_id(project, family):
    prefix = {"base": "B", "drawers": "D", "wall": "W", "wardrobe": "T", "open": "O", "vanity": "V",
              "corner": "C", "corner-blind": "C", "panel": "P", "worktop": "WT"}[family]
    taken = set(project["instances"]) | set(project["definitions"])
    n = 1
    while f"{prefix}-{n:02}" in taken:
        n += 1
    return f"{prefix}-{n:02}"
