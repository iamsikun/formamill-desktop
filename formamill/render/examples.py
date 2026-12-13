"""Editable synthetic cabinets for learning the photography workflow."""
from ..domain import add, definition, project, um

OAK, WHITE, STONE = "REF_OAK_18", "REF_WHITE_18", "REF_STONE_20"


def kitchen():
    p = project("COURTYARD", "Courtyard • Oak and stone")
    common = dict(back=um(6), material=OAK, front_material=OAK, grain="vertical")
    for i in range(4):
        drawer = i == 1
        add(p, f"base-{i+1}", definition("drawers" if drawer else "base", 900, 595, 860, **common,
                                        toe=um(80), doors=0 if drawer else 2, drawers=3 if drawer else 0),
            (i * 900, 0, 0))
        add(p, f"upper-{i+1}", definition("wall", 900, 350, 725, doors=2, back=um(6), front_material=WHITE),
            (i * 900, 245, 1725))
        add(p, f"niche-{i+1}", definition("open", 900, 295, 265, **common), (i * 900, 300, 1460))
    add(p, "countertop", definition("worktop", 3612, 635, 30, thickness=30, material=STONE), (-12, -40, 860))
    add(p, "splash", definition("panel", 3600, 570, 20, thickness=20, material=STONE,
                               orientation="vertical"), (0, 595, 890))
    add(p, "pantry", definition("wardrobe", 960, 595, 2450, doors=2, toe=um(80), glass=True,
                                shelves=(450, 835, 1220, 1605, 1990), **common), (3612, 0, 0))
    return p


def gallery():
    p = project("GALLERY", "Gallery • Illuminated display")
    for i in range(4):
        add(p, f"plinth-{i}", definition("drawers", 920, 510, 510, drawers=2, toe=um(65),
                                        material=OAK, front_material=OAK, grain="horizontal"), (920 * i, 0, 0))
        add(p, f"display-{i}", definition("open", 920, 380, 1970, back=um(8), shelves=(390, 780, 1170, 1560),
                                         material=OAK, grain="vertical"), (920 * i, 130, 510))
    add(p, "continuous-toe", definition("panel", 3680, 65, 18, material=OAK, orientation="vertical"),
        (0, 37, 0))
    return p


def island():
    """The island, waterfall ends and toe boards are actual project parts, never inferred by the set."""
    p = kitchen()
    p.update(id="ATRIUM", label="Atrium • Kitchen island")
    add(p, "continuous-toe", definition("panel", 4572, 80, 18, material=OAK, orientation="vertical"),
        (0, 37, 0))
    for i in range(3):
        add(p, f"island-{i + 1}", definition("base", 690, 640, 850, doors=2, back=um(6),
                                            material=OAK, front_material=OAK, toe=um(80), grain="vertical"),
            (1130 + 690 * (i + 1), -1100, 0), turn=2)
    add(p, "island-front", definition("panel", 2070, 770, 18, material=OAK, orientation="vertical",
                                     grain="vertical"), (1130, -1740, 80))
    add(p, "island-sill", definition("panel", 2070, 80, 18, material="REF_DARK_18", orientation="vertical"),
        (1130, -1695, 0))
    for end, x in (("left", 1130), ("right", 3220)):
        add(p, f"island-{end}", definition("panel", 1000, 850, 20, thickness=20, material=STONE,
                                          orientation="vertical"), (x, -1065, 0), turn=3)
    add(p, "island-counter", definition("worktop", 2110, 1000, 40, thickness=40, material=STONE),
        (1110, -2065, 850))
    return p


def island_settings():
    return {"views": ["overview"], "lens_mm": 46, "angle": 1, "zoom": 114, "lighting": 105,
            "exposure": .1, "finishes": [{"target": "REF_OAK_18", "finish": "walnut", "color": "#856655"}]}


def walk_in():
    """Two banks of display cabinets and a glazed end wall, with a clear central aisle."""
    p = project("ARCADE", "Arcade • Walk-in showroom")
    common = dict(material=OAK, front_material=OAK, grain="vertical", back=um(8))
    for side, x, turn in (("west", -920, 1), ("east", 920, 3)):
        for i in range(3):
            y = 940 * (i + int(turn == 3))
            add(p, f"{side}-base-{i}", definition("drawers", 940, 510, 520, drawers=2, toe=um(72), **common),
                (x, y, 0), turn=turn)
            add(p, f"{side}-bay-{i}", definition("open", 940, 440, 1960, shelves=(380, 760, 1140, 1520),
                                                 **common), (x + (-70 if turn == 1 else 70), y, 520), turn=turn)
    for i in range(2):
        add(p, f"rear-{i}", definition("wardrobe", 920, 510, 2480, doors=2, glass=True, toe=um(72),
                                        shelves=(460, 840, 1220, 1600, 1980), **common), (-920 + 920 * i, 2820, 0))
    return p
