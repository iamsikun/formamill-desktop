"""Redistributable fixtures. None contain actual factory specifications."""
from .domain import add, definition, project, um


def syn_box():
    p = project("SYN_BOX", "Synthetic five-part cabinet")
    add(p, "box", definition("base", 600, 560, 720, shelves=(360,)))
    p["manufacturing_scope"] = ["box"]
    return p


def syn_f03():
    p = project("SYN_F03", "F03 two-door validation cabinet")
    add(p, "vanity", definition("vanity", 600, 562, 580, back=um(6), toe=um(70), doors=2))
    p["manufacturing_scope"] = ["vanity"]
    return p


def syn_f01():
    p = project("SYN_F01", "F01 continuous layout validation")
    for iid, family, x, doors, drawers in (
        ("left", "base", 0, 2, 0), ("center", "drawers", 1000, 0, 2), ("right", "base", 2000, 2, 0),
    ):
        add(p, iid, definition(family, 1000, 560, 820, toe=um(70), back=um(6), doors=doors, drawers=drawers),
            (x, 0, 0))
    p["manufacturing_scope"] = list(p["instances"])
    return p


def batch():
    p = project("SYN_BATCH", "24 cabinet load")
    for i in range(24):
        add(p, f"bay-{i+1:02}", definition("base", 600, 550, 850, shelves=(350,), back=um(6),
                                          doors=2, toe=um(75)), ((i % 8) * 600, (i // 8) * 900, 0))
    p["manufacturing_scope"] = list(p["instances"])
    return p


def syn_edge():
    p = project("SYN_EDGE", "Specified reference edge deductions")
    edges = {"y_min": {"sku": "REF_EDGE_1", "thickness": um(1), "net_deduction": um(1)},
             "y_max": {"sku": "REF_EDGE_2", "thickness": um(2), "net_deduction": um(2)}}
    add(p, "panel", definition("panel", 800, 500, 18, edge={"board": edges}, allowance=um(3)))
    p["manufacturing_scope"] = ["panel"]
    return p


def syn_ops():
    from .domain import placement

    p = project("SYN_OPS", "Reference operations and handedness")
    ops = [
        {"type": "blind_hole", "face": "front", "at": [um(35), um(60)], "size": [um(5)],
         "depth": um(11), "source": "REF_GOLDEN_OPS"},
        {"type": "through_hole", "face": "front", "at": [um(160), um(45)], "size": [um(8)],
         "depth": um(18), "source": "REF_GOLDEN_OPS"},
        {"type": "straight_groove", "face": "back", "at": [um(40), um(120)], "size": [um(150), um(6)],
         "depth": um(4), "source": "REF_GOLDEN_OPS"},
    ]
    add(p, "left", definition("panel", 240, 150, 18, operations={"board": ops}), (0, 0, 0))
    p["instances"]["right"] = placement("left", (280, 0, 0), mirror=True)
    add(p, "unresolved", definition("panel", 180, 140, 18, operations={"board": [
        {"type": "side_hole", "face": "edge", "at": [um(20), um(8)], "size": [um(6)],
         "depth": um(24), "source": "REF_GOLDEN_OPS"},
    ]}), (560, 0, 0))
    p["manufacturing_scope"] = list(p["instances"])
    return p
