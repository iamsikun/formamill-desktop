"""Worst-case synthetic projects for UI8 (all SYN_*, G5): long bilingual names, an empty project, 200 cabinets, many
issues, unknown materials and unpriced items. Imported by the matrix probe's UI8 screens and by tests."""
from formamill.domain import add, definition, project, um

LONG_LABEL = "Lin residence — ground-floor kitchen, pantry and laundry 林宅一楼厨房、储藏间与洗衣房"
LONG_ROOM = "Open-plan kitchen and dining 开放式厨房与餐厅"


def empty():
    return project("SYN_EMPTY", "Empty room")


def long_names():
    p = project("SYN_LONG", LONG_LABEL)
    p["room"] = LONG_ROOM
    add(p, "very-long-cabinet-identifier-01", definition("base", 600, 560, 720, doors=2))
    p["requirements"] = {"status": "draft", "fields": {
        "space": LONG_ROOM, "site_measurements": "Water pipe 450 from the left wall, confirm on site 水管距左墙 450，现场确认",
        "materials": "Oak veneer fronts with matching edge banding 橡木贴皮门板及同色封边"}}
    p["manufacturing_scope"] = list(p["instances"])
    return p


def many(count=200):
    """200 cabinets in rows of 20, alternating families, unknown materials on some: many issues, all unpriced."""
    p = project("SYN_MANY", f"{count} cabinet worst case")
    families = ("base", "drawers", "wall", "open")
    for i in range(count):
        family = families[i % len(families)]
        shape = definition(family, 600, 560 if family != "wall" else 330, 720, shelves=(350,) if family in ("base", "open") else (),
                           doors=2 if family in ("base", "wall") else 0, drawers=3 if family == "drawers" else 0,
                           back=um(6))
        if i % 7 == 0:
            shape["material"] = "SHOP_UNKNOWN_19"      # not in the reference catalogue
        add(p, f"c-{i + 1:03}", shape, ((i % 20) * 600, (i // 20) * 1200, 1450 if family == "wall" else 0))
    p["manufacturing_scope"] = list(p["instances"])
    return p
