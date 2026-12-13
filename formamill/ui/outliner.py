"""The Outliner's tree, Qt-free. Rooms and wall runs are groupings derived from data the project already has (the
project ``room``, each cabinet's rotation, wall offset and height above the floor); they are not stored objects.
References (``source_refs``) are listed apart and never counted as make parts.
"""
from __future__ import annotations

from .catalog import FAMILY, board_name, name
from .inspector import issues_for, linked_with
from .strings import add, text
from .units import format_length

add({
    "out.wall": ("Wall {letter}", "{letter} 墙", "{letter} 牆"),
    "out.row.base": ("base row", "地柜排", "地櫃排"),
    "out.row.upper": ("upper row", "吊柜排", "吊櫃排"),
    "out.summary": ("{cabinets} cabinets · {boards} boards · 1 room", "{cabinets} 个柜体 · {boards} 块板件 · 1 个房间",
                    "{cabinets} 個櫃體 · {boards} 塊板件 · 1 個房間"),
    "out.references": ("References (not in the cut list)", "参考（不计入拆单）", "參考（不計入拆單）"),
    "out.linked": ("linked with {ids}", "与 {ids} 联动", "與 {ids} 聯動"),
    "out.filter.cabinets": ("Select cabinets", "选择柜体", "選擇櫃體"),
    "out.filter.boards": ("Select boards", "选择板件", "選擇板件"),
})
UPPER_FROM_UM = 1_000_000     # a cabinet whose bottom is 1 m or more above the floor is in the upper row


def runs(p):
    """Group cabinets into walls (rotation and wall offset) and rows (base or upper), left to right."""
    walls = {}
    for iid, item in p["instances"].items():
        wall_key = (item["turn"], item["origin"][1] if item["turn"] % 2 == 0 else item["origin"][0])
        row = "upper" if item["origin"][2] >= UPPER_FROM_UM else "base"
        along = item["origin"][0] if item["turn"] % 2 == 0 else item["origin"][1]
        walls.setdefault(wall_key, {}).setdefault(row, []).append((along, iid))
    result = []
    for n, wall_key in enumerate(sorted(walls)):
        letter = chr(ord("A") + n) if n < 26 else str(n + 1)
        for row in ("base", "upper"):
            members = [iid for _, iid in sorted(walls[wall_key].get(row, []))]
            if members:
                result.append({"wall": letter, "row": row, "members": members})
    return result


def tree(p, compiled, lang="en"):
    parts_by_cabinet = {}
    for row in (compiled or {}).get("parts", []):
        parts_by_cabinet.setdefault(row["module_id"], []).append(row)
    groups = []
    for run in runs(p):
        cabinets = []
        span = 0
        for iid in run["members"]:
            shape = p["definitions"][p["instances"][iid]["definition"]]
            span += shape["width"]
            links = linked_with(p, iid)
            boards = [{"id": r["part_id"], "label": board_name(r["role"], lang),
                       "size": " × ".join(format_length(v) for v in r["finished"][:2])}
                      for r in sorted(parts_by_cabinet.get(iid, []), key=lambda r: r["part_id"])]
            cabinets.append({"id": iid, "label": name(FAMILY, shape["family"], lang),
                             "width": format_length(shape["width"]), "linked": links,
                             "linked_tip": text("out.linked", lang, ids=", ".join(links)) if links else "",
                             "issues": len(issues_for(compiled, iid)), "boards": boards})
        groups.append({"label": f"{text('out.wall', lang, letter=run['wall'])} · {text('out.row.' + run['row'], lang)}",
                       "width": format_length(span), "cabinets": cabinets})
    references = [ref.get("label") or ref.get("file") or str(ref) if isinstance(ref, dict) else str(ref)
                  for ref in p.get("source_refs", [])]
    boards = sum(1 for r in (compiled or {}).get("parts", []) if r.get("classification", "make") == "make")
    return {"room": p.get("room", ""), "groups": groups, "references": references,
            "summary": text("out.summary", lang, cabinets=len(p["instances"]), boards=boards)}
