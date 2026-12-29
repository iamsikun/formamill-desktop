"""Reference guillotine stock planner. Distances are micrometres."""
from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction
from heapq import heapify, heappop, heappush
from itertools import groupby

from . import starter

REFERENCE = {"id": "REF_SHEET_2440x1220", "classification": "reference",
             "width": 2_440_000, "height": 1_220_000, "trim": 5_000, "kerf": 3_200, "grain_axis": "x"}
GRAIN_AXES = {"x", "y", "none"}


def make_parts(compiled):
    return [row for row in compiled["parts"] if row["in_draft_scope"] and row["classification"] == "make"]


def _free_leaves(node):
    if node["kind"] == "remnant":
        yield node
    elif node["kind"] == "cut":
        for child in node["children"]:
            yield from _free_leaves(child)


def _split(node, axis, at, kerf):
    x, y, w, h = node["rect"]
    length = (w, h)[axis]
    if at == length:
        return node
    remaining = length - at - kerf
    if remaining < 0:
        raise ValueError("Kerf exceeds available stock.")
    if axis == 0:
        inside, outside = [x, y, at, h], [x + at + kerf, y, remaining, h]
    else:
        inside, outside = [x, y, w, at], [x, y + at + kerf, w, remaining]
    children = [{"kind": "remnant", "rect": inside}]
    if remaining:
        children.append({"kind": "remnant", "rect": outside})
    node.update(kind="cut", axis="x" if axis == 0 else "y", offset=at, kerf=kerf, children=children)
    return children[0]


def required_rotation(part, grain_axis):
    """None when either orientation is allowed, else whether the part must be turned 90 degrees.

    Part grain names the board-local axis the grain runs along; the sheet grain axis names the stock axis.
    A grained part is placed so its grain axis lies along the sheet grain."""
    if part["grain"] == "none" or grain_axis == "none":
        return None
    return part["grain"] != grain_axis


def _orientations(row, grain_axis):
    w, h, _ = row["blank"]
    rotation = required_rotation(row, grain_axis)
    if rotation is None:
        yield w, h, False
        if w != h:
            yield h, w, True
    else:
        yield (h, w, True) if rotation else (w, h, False)


ORDERS = {
    "longest": lambda r: (-max(r["blank"][:2]), -r["blank"][0] * r["blank"][1], r["part_id"]),
    "area": lambda r: (-r["blank"][0] * r["blank"][1], -max(r["blank"][:2]), r["part_id"]),
    "width": lambda r: (-r["blank"][0], -r["blank"][1], r["part_id"]),
    "height": lambda r: (-r["blank"][1], -r["blank"][0], r["part_id"]),
}
FITS = {
    "area": lambda waste, dx, dy, rotated: (waste, min(dx, dy), max(dx, dy), rotated),
    "area_upright": lambda waste, dx, dy, rotated: (waste, rotated, min(dx, dy), max(dx, dy)),
    "short_side": lambda waste, dx, dy, rotated: (min(dx, dy), max(dx, dy), rotated),
    "long_side": lambda waste, dx, dy, rotated: (max(dx, dy), min(dx, dy), rotated),
}
SPLITS = ("longer_leftover", "shorter_leftover", "x_first", "y_first")


def _pack(rows, usable, kerf, grain_axis, order, fit, split):
    """One deterministic greedy guillotine pass. Returns (sheet trees, unplaced rows)."""
    roots, unplaced = [], []
    score = FITS[fit]
    for row in sorted(rows, key=ORDERS[order]):
        def options(nodes):
            for leaf in nodes:
                _, _, w, h = leaf["rect"]
                for pw, ph, rotated in _orientations(row, grain_axis):
                    dx, dy = w - pw, h - ph
                    if (dx == 0 or dx >= kerf) and (dy == 0 or dy >= kerf):
                        yield score(w * h - pw * ph, dx, dy, rotated), leaf, pw, ph, rotated
        hit = min(options(leaf for root in roots for leaf in _free_leaves(root)),
                  default=None, key=lambda entry: entry[0])
        if hit is None:
            root = {"kind": "remnant", "rect": list(usable)}
            hit = min(options([root]), default=None, key=lambda entry: entry[0])
            if hit is None:
                unplaced.append(row)
                continue
            roots.append(root)
        _, leaf, w, h, rotated = hit
        rem_x, rem_y = leaf["rect"][2] - w, leaf["rect"][3] - h
        x_first = {"longer_leftover": rem_x >= rem_y, "shorter_leftover": rem_x < rem_y,
                   "x_first": True, "y_first": False}[split]
        if x_first:
            child = _split(_split(leaf, 0, w, kerf), 1, h, kerf)
        else:
            child = _split(_split(leaf, 1, h, kerf), 0, w, kerf)
        child.update(kind="part", part_id=row["part_id"], rotated_90=rotated)
    return roots, unplaced


def _evaluate(runs, usable, kerf, fit, split, limit):
    """The sheet count and largest remnant that ``_pack`` would reach, without building its cut trees.

    ``runs`` groups consecutive parts with the same orientations, so each free leaf is scored once per group. A leaf's
    path orders leaves exactly as ``_free_leaves`` visits them, which keeps the choice between equal scores the same.
    Returns None as soon as the pass needs more than ``limit`` sheets."""
    score = FITS[fit]
    leaves, sheets = {}, 0          # path -> (width, height)
    for sizes, count in runs:
        heap = []

        def offer(path, w, h):
            for turn, (pw, ph, rotated) in enumerate(sizes):
                dx, dy = w - pw, h - ph
                if (dx == 0 or dx >= kerf) and (dy == 0 or dy >= kerf):
                    yield score(w * h - pw * ph, dx, dy, rotated), path, turn

        for path, (w, h) in leaves.items():
            heap.extend(offer(path, w, h))
        heapify(heap)
        for _ in range(count):
            while heap and heap[0][1] not in leaves:
                heappop(heap)
            if not heap:
                root = (sheets,)
                for entry in offer(root, *usable):
                    heappush(heap, entry)
                if not heap:
                    break               # larger than an empty sheet, as is every other part of this group
                sheets += 1
                if limit is not None and sheets > limit:
                    return None
                leaves[root] = usable
            _, path, turn = heappop(heap)
            w, h = leaves.pop(path)
            pw, ph, _ = sizes[turn]
            dx, dy = w - pw, h - ph
            x_first = {"longer_leftover": dx >= dy, "shorter_leftover": dx < dy, "x_first": True, "y_first": False}[split]
            # The first cut leaves the outer remnant, the second one the remnant beside the part.
            outer = (dx - kerf, h) if x_first else (w, dy - kerf)
            inner = (pw, dy - kerf) if x_first else (dx - kerf, ph)
            outer_cut, inner_cut = (dx, dy) if x_first else (dy, dx)
            inside = path + (0,) if outer_cut else path
            for cut, name, rect in ((inner_cut, inside + (1,), inner), (outer_cut, path + (1,), outer)):
                if cut and cut - kerf:
                    leaves[name] = rect
                    for entry in offer(name, *rect):
                        heappush(heap, entry)
    return sheets, max((w * h for w, h in leaves.values()), default=0)


def _best_pack(rows, usable, kerf, grain_axis):
    """Multi-start: every order x fit x split variant; keep the fewest unplaced, then fewest sheets, then the
    largest reusable offcut. Ties keep the first variant, so the result is deterministic.

    A part is unplaced only when it does not fit an empty sheet, so every variant leaves the same parts over."""
    best = None
    for order in ORDERS:
        sizes = [tuple(_orientations(row, grain_axis)) for row in sorted(rows, key=ORDERS[order])]
        runs = [(size, sum(1 for _ in group)) for size, group in groupby(sizes)]
        for fit in FITS:
            for split in SPLITS:
                result = _evaluate(runs, tuple(usable[2:]), kerf, fit, split, best and best[0][0])
                if result is not None and (best is None or (result[0], -result[1]) < best[0]):
                    best = ((result[0], -result[1]), {"order": order, "fit": fit, "split": split})
    strategy = best[1]
    return (*_pack(rows, usable, kerf, grain_axis, **strategy), strategy)


def _profile(profile):
    profile = REFERENCE if profile is None else {"grain_axis": "x", **profile}
    if profile["classification"] != "reference":
        raise ValueError("Only reference nesting profiles are supported by this build.")
    sw, sh, trim, kerf = (profile[k] for k in ("width", "height", "trim", "kerf"))
    if any(type(v) is not int or v <= 0 for v in (sw, sh, trim, kerf)) or min(sw, sh) <= 2 * trim:
        raise ValueError("Invalid reference stock profile.")
    if profile["grain_axis"] not in GRAIN_AXES:
        raise ValueError("Stock grain axis must be x, y or none.")
    return profile


def sheet_for(profile, material, thickness):
    """(width, height, grain axis) of the sheet a board is cut from: the maker's sheet for a catalogue board, else the
    project's sheet stock. Trim and kerf belong to the saw, so they always come from the project."""
    if known := starter.stock(material, thickness):
        (width, height), *_ = known[0]
        return width, height, known[1]
    return profile["width"], profile["height"], profile["grain_axis"]


def plan(compiled, profile=None):
    profile = _profile(profile)
    trim, kerf = profile["trim"], profile["kerf"]
    parts_by_stock = defaultdict(list)
    for row in make_parts(compiled):
        parts_by_stock[(row["material"], row["blank"][2], row["stock_batch"])].append(row)
    sheets, unplaced, strategies = [], [], {}
    for (material, thickness, batch), rows in sorted(parts_by_stock.items()):
        sw, sh, grain_axis = sheet_for(profile, material, thickness)
        usable = [trim, trim, sw - 2 * trim, sh - 2 * trim]
        roots, missing, strategy = _best_pack(rows, usable, kerf, grain_axis)
        strategies[f"{material}/{thickness}/{batch}"] = strategy
        for row in sorted(missing, key=lambda r: r["part_id"]):
            unplaced.append({"part_id": row["part_id"], "blank": row["blank"],
                             "reason": "EXCEEDS_AVAILABLE_STOCK_OR_KERF"})
        for root in roots:
            sheets.append({"stock_id": f"REF-{len(sheets)+1:03}", "material": material, "thickness": thickness,
                           "width": sw, "height": sh, "trim": trim, "batch": batch, "grain": grain_axis,
                           "tree": root})
    unplaced_ids = {row["part_id"] for row in unplaced}
    placed_area = sum(row["blank"][0] * row["blank"][1] for row in make_parts(compiled)
                      if row["part_id"] not in unplaced_ids)
    stock_area = sum(sheet["width"] * sheet["height"] for sheet in sheets)
    for sheet in sheets:
        for index, remnant in enumerate(_free_leaves(sheet["tree"]), 1):
            remnant["remnant_id"] = f"{sheet['stock_id']}-R{index}"
    return {"schema_version": 1, "unit": "um", "project_id": compiled["project_id"],
            "revision": compiled["revision"], "classification": "reference", "profile": profile,
            "sheets": sheets, "unplaced": unplaced, "placed_area_um2": placed_area,
            "full_stock_area_um2": stock_area, "strategies": strategies,
            "utilization": float(Fraction(placed_area, stock_area)) if stock_area else None}


def verify(compiled, layout):
    """Independently replay each split and reconcile all demands and stock."""
    if layout["revision"] != compiled["revision"] or layout["unit"] != "um":
        raise ValueError("Nesting revision or units differ.")
    requested = {r["part_id"]: r for r in make_parts(compiled)}
    seen = Counter()
    names = set()
    remnants = set()
    area = 0

    def check(node, rectangle, stock):
        nonlocal area
        if node["rect"] != rectangle or min(rectangle[2:]) <= 0:
            raise ValueError("Nesting rectangle is outside its allocated area.")
        x, y, w, h = rectangle
        if node["kind"] == "part":
            pid = node["part_id"]
            part = requested[pid]
            if (part["material"], part["blank"][2], part["stock_batch"]) != (
                stock["material"], stock["thickness"], stock["batch"]
            ):
                raise ValueError("Material, thickness, batch, or grain mixed on sheet.")
            rotated = node["rotated_90"]
            needed = required_rotation(part, stock["grain"])
            if type(rotated) is not bool or (needed is not None and rotated != needed):
                raise ValueError("Grain violation.")
            if [w, h] != (part["blank"][:2][::-1] if rotated else part["blank"][:2]):
                raise ValueError("Part dimensions differ.")
            seen[pid] += 1
            area += w * h
            return
        if node["kind"] == "remnant":
            remnant = node["remnant_id"]
            if remnant in remnants:
                raise ValueError("Duplicate remnant identifier.")
            remnants.add(remnant)
            return
        k = node["kerf"]
        n = node["offset"]
        if node["kind"] != "cut" or k != layout["profile"]["kerf"] or n <= 0:
            raise ValueError("Invalid cut record.")
        if node["axis"] == "x" and n + k <= w:
            expected = [[x, y, n, h], [x+n+k, y, w-n-k, h]]
        elif node["axis"] == "y" and n + k <= h:
            expected = [[x, y, w, n], [x, y+n+k, w, h-n-k]]
        else:
            raise ValueError("Invalid cut direction or bounds.")
        expected = [r for r in expected if min(r[2:]) > 0]
        if len(expected) != len(node["children"]):
            raise ValueError("Missing or overlapping cut branches.")
        for child, rect in zip(node["children"], expected):
            check(child, rect, stock)

    profile = _profile(layout["profile"])
    for sheet in layout["sheets"]:
        if sheet["stock_id"] in names:
            raise ValueError("Duplicate stock identifier.")
        names.add(sheet["stock_id"])
        w, h, trim = (sheet[k] for k in ("width", "height", "trim"))
        width, height, grain = sheet_for(profile, sheet["material"], sheet["thickness"])
        if [w, h, trim] != [width, height, profile["trim"]]:
            raise ValueError("Stock dimensions differ.")
        if sheet["grain"] != grain:
            raise ValueError("Material, thickness, batch, or grain mixed on sheet.")
        check(sheet["tree"], [trim, trim, w - 2 * trim, h - 2 * trim], sheet)
    for row in layout["unplaced"]:
        if row["blank"] != requested[row["part_id"]]["blank"]:
            raise ValueError("Unplaced dimensions differ.")
        seen[row["part_id"]] += 1
    if seen != Counter(requested.keys()) or area != layout["placed_area_um2"]:
        raise ValueError("Nesting lost or duplicated demand or miscounted area.")
    return {"parts": len(requested), "sheets": len(names), "unplaced": len(layout["unplaced"]),
            "remnants": len(remnants)}


def ordered_cuts(layout):
    """Traverse parent cuts before child cuts. Offsets are from each piece's low edge."""
    def visit(node, path):
        if node["kind"] == "cut":
            yield {"path": path, "axis": node["axis"], "piece_rect": node["rect"],
                   "fence_offset": node["offset"], "kerf": node["kerf"]}
            for i, child in enumerate(node["children"]):
                yield from visit(child, f"{path}.{i+1}")
    return {sheet["stock_id"]: list(visit(sheet["tree"], "1")) for sheet in layout["sheets"]}
