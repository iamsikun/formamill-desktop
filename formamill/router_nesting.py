"""CNC router nesting (排样) with MaxRects. Distances are integer micrometres.

A router cuts each part's contour with an end mill, so parts need not lie on guillotine lines. The only constraints
are:
- parts stay inside the trimmed sheet;
- neighbouring parts are at least ``spacing`` apart (the tool diameter plus any extra clearance);
- grained parts follow the sheet grain.

Spacing is applied by packing every part inflated by ``spacing`` into a usable area that is itself inflated by
``spacing``. This is exact for axis-aligned rectangles.

The planner is deterministic. Several part orders and placement rules are tried. The winner has the fewest unplaced
parts, then the least stock area, then the fewest sheets, then the largest free offcut. Ties keep the first variant.

Stock choice per material:
- available remnants (smallest first) are used before new sheets;
- among sheet sizes, the smallest one that fits the next part is opened.

Nothing here marks a layout machine-ready (G2).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from fractions import Fraction

from . import starter
from .nesting import make_parts, required_rotation

DEFAULT = {"classification": "reference", "sheet_width": 2_440_000, "sheet_height": 1_220_000, "grain_axis": "x",
           "trim": 5_000, "spacing": 12_000, "small_part_width": 200_000, "small_part_height": 100_000,
           "min_remnant_width": 300_000, "min_remnant_height": 200_000}
_KEYS = set(DEFAULT)


def profile_of(profile):
    p = {**DEFAULT, **(profile or {})}
    if set(p) - _KEYS:
        raise ValueError(f"Unknown router nesting setting(s): {sorted(set(p) - _KEYS)}.")
    if p["classification"] != "reference":
        raise ValueError("Only reference router profiles are supported by this build.")
    for key in _KEYS - {"classification", "grain_axis"}:
        if type(p[key]) is not int or p[key] < 0:
            raise ValueError(f"Router nesting {key} must be a non-negative integer (um).")
    if min(p["sheet_width"], p["sheet_height"]) <= 2 * p["trim"]:
        raise ValueError("Sheet is smaller than its trim.")
    if p["grain_axis"] not in {"x", "y", "none"}:
        raise ValueError("Sheet grain axis must be x, y or none.")
    return p


# ------------------------------------------------------------------------------------------------- MaxRects

class _Bin:
    __slots__ = ("width", "height", "free", "used")

    def __init__(self, width, height):
        self.width, self.height = width, height
        self.free = [(0, 0, width, height)]
        self.used = []

    def candidates(self, w, h, rule):
        for fx, fy, fw, fh in self.free:
            if w <= fw and h <= fh:
                if rule == "short_side":
                    key = (min(fw - w, fh - h), max(fw - w, fh - h), fy, fx)
                elif rule == "long_side":
                    key = (max(fw - w, fh - h), min(fw - w, fh - h), fy, fx)
                elif rule == "area":
                    key = (fw * fh - w * h, min(fw - w, fh - h), fy, fx)
                else:  # bottom_left
                    key = (fy + h, fx, fy, fx)
                yield key, fx, fy

    def place(self, x, y, w, h):
        self.used.append((x, y, w, h))
        new = []
        for fx, fy, fw, fh in self.free:
            if x >= fx + fw or x + w <= fx or y >= fy + fh or y + h <= fy:
                new.append((fx, fy, fw, fh))
                continue
            if x > fx:
                new.append((fx, fy, x - fx, fh))
            if x + w < fx + fw:
                new.append((x + w, fy, fx + fw - x - w, fh))
            if y > fy:
                new.append((fx, fy, fw, y - fy))
            if y + h < fy + fh:
                new.append((fx, y + h, fw, fy + fh - y - h))
        new = sorted(set(new))
        self.free = [a for i, a in enumerate(new) if not any(
            j != i and b[0] <= a[0] and b[1] <= a[1] and a[0] + a[2] <= b[0] + b[2] and a[1] + a[3] <= b[1] + b[3]
            and (b != a or j < i) for j, b in enumerate(new))]


ORDERS = {
    "area": lambda r: (-r["blank"][0] * r["blank"][1], -max(r["blank"][:2]), r["part_id"]),
    "longest": lambda r: (-max(r["blank"][:2]), -min(r["blank"][:2]), r["part_id"]),
    "perimeter": lambda r: (-(r["blank"][0] + r["blank"][1]), -max(r["blank"][:2]), r["part_id"]),
}
RULES = ("short_side", "area", "bottom_left", "long_side")


def _orientations(row, grain_axis):
    w, h = row["blank"][:2]
    rotation = required_rotation(row, grain_axis)
    if rotation is None:
        yield w, h, False
        if w != h:
            yield h, w, True
    else:
        yield (h, w, True) if rotation else (w, h, False)


def _fits(stock, row, spacing, trim, grain_axis):
    usable_w, usable_h = stock[0] - 2 * trim, stock[1] - 2 * trim
    return any(w <= usable_w and h <= usable_h for w, h, _ in _orientations(row, grain_axis))


def _pack(rows, stocks, spacing, trim, grain_axis, order, rule):
    """stocks: ordered list of dicts {kind, width, height, remnant_id?}; remnants are single-use."""
    bins, unplaced = [], []
    used_remnants = set()
    for row in sorted(rows, key=ORDERS[order]):
        best = None
        for index, (stock, b) in enumerate(bins):
            for w, h, rotated in _orientations(row, grain_axis):
                for key, x, y in b.candidates(w + spacing, h + spacing, rule):
                    if best is None or key < best[0]:
                        best = (key, index, x, y, w, h, rotated)
        if best is None:
            stock = next((s for s in stocks if (s["kind"] == "sheet" or s["remnant_id"] not in used_remnants)
                          and _fits((s["width"], s["height"]), row, spacing, trim, grain_axis)), None)
            if stock is None:
                unplaced.append(row)
                continue
            if stock["kind"] == "remnant":
                used_remnants.add(stock["remnant_id"])
            b = _Bin(stock["width"] - 2 * trim + spacing, stock["height"] - 2 * trim + spacing)
            bins.append((stock, b))
            for w, h, rotated in _orientations(row, grain_axis):
                for key, x, y in b.candidates(w + spacing, h + spacing, rule):
                    if best is None or key < best[0]:
                        best = (key, len(bins) - 1, x, y, w, h, rotated)
        _, index, x, y, w, h, rotated = best
        bins[index][1].place(x, y, w + spacing, h + spacing)
        bins[index][1].used[-1] = (x, y, w, h, row["part_id"], rotated)
    return bins, unplaced


def _largest_free(b):
    return max((fw * fh for _, _, fw, fh in b.free), default=0)


def _best(rows, stocks, spacing, trim, grain_axis):
    best = None
    for order in ORDERS:
        for rule in RULES:
            bins, unplaced = _pack(rows, stocks, spacing, trim, grain_axis, order, rule)
            area = sum(s["width"] * s["height"] for s, _ in bins)
            key = (len(unplaced), area, len(bins), -max((_largest_free(b) for _, b in bins), default=0))
            if best is None or key < best[0]:
                best = (key, bins, unplaced, {"order": order, "rule": rule})
    return best[1:]


def _offcuts(b, spacing, trim, min_w, min_h):
    """Non-overlapping reusable offcuts from the free list, largest first, in sheet coordinates."""
    chosen = []
    for fx, fy, fw, fh in sorted(b.free, key=lambda r: (-r[2] * r[3], r[1], r[0])):
        w, h = fw - spacing, fh - spacing   # the inflated bin adds one spacing at the far edges
        if min(w, h) < min(min_w, min_h) or max(w, h) < max(min_w, min_h):
            continue
        rect = (fx, fy, w, h)
        if any(rect[0] < c[0] + c[2] and c[0] < rect[0] + rect[2] and rect[1] < c[1] + c[3] and c[1] < rect[1] + rect[3]
               for c in chosen):
            continue
        chosen.append(rect)
    return [(trim + x, trim + y, w, h) for x, y, w, h in chosen]


def _stock(p, catalog, material, thickness):
    """(sheet sizes, grain axis, known) for a board: the shop's catalogue, then the starter catalogue, then the profile."""
    from . import catalog as catalog_mod

    if catalog and (sizes := catalog_mod.stock_sizes(catalog, material, thickness)):
        return sizes, catalog_mod.material(catalog, material)["grain_axis"], True
    if known := starter.stock(material, thickness):
        return *known, True
    return [[p["sheet_width"], p["sheet_height"]]], p["grain_axis"], False


def plan_router(compiled, profile=None, catalog=None, remnants=()):
    """Nest every in-scope make part. ``catalog`` (formamill.catalog) supplies sheet sizes and grain per material, before
    the starter catalogue and the profile's own sheet;
    ``remnants`` are available offcuts (formamill.remnants.available rows) to use first."""
    p = profile_of(profile)
    spacing, trim = p["spacing"], p["trim"]
    groups = defaultdict(list)
    for row in make_parts(compiled):
        groups[(row["material"], row["blank"][2], row["stock_batch"])].append(row)
    sheets, unplaced, strategies, assumptions = [], [], {}, []
    for (material, thickness, batch), rows in sorted(groups.items()):
        sizes, grain_axis, known = _stock(p, catalog, material, thickness)
        if not known:
            assumptions.append({"material": material, "thickness": thickness,
                                "assumption": "SHEET_SIZE_FROM_PROFILE_DEFAULT"})
        stocks = [{"kind": "remnant", "remnant_id": r["remnant_id"], "width": r["width"], "height": r["height"]}
                  for r in remnants if r["material"] == material and r["thickness"] == thickness
                  and r.get("grain_axis", "none") in (grain_axis, "none")]
        stocks.sort(key=lambda s: (s["width"] * s["height"], s["remnant_id"]))
        stocks += [{"kind": "sheet", "width": w, "height": h} for w, h in sorted(sizes, key=lambda s: (s[0] * s[1], s))]
        bins, missing, strategy = _best(rows, stocks, spacing, trim, grain_axis)
        strategies[f"{material}/{thickness}/{batch}"] = strategy
        for row in sorted(missing, key=lambda r: r["part_id"]):
            unplaced.append({"part_id": row["part_id"], "blank": row["blank"], "reason": "EXCEEDS_AVAILABLE_STOCK"})
        by_id = {r["part_id"]: r for r in rows}
        for stock, b in bins:
            index = len(sheets) + 1
            sheet_id = f"RTR-{index:03}"
            placements = []
            for x, y, w, h, pid, rotated in b.used:
                small = max(w, h) < max(p["small_part_width"], p["small_part_height"]) and \
                    min(w, h) < min(p["small_part_width"], p["small_part_height"])
                placements.append({"part_id": pid, "x": trim + x, "y": trim + y, "w": w, "h": h,
                                   "rotated_90": rotated, "small": small,
                                   "grain": by_id[pid]["grain"]})
            placements.sort(key=lambda q: (q["y"], q["x"], q["part_id"]))
            offcuts = [{"offcut_id": f"{sheet_id}-O{i}", "x": x, "y": y, "w": w, "h": h}
                       for i, (x, y, w, h) in enumerate(_offcuts(b, spacing, trim, p["min_remnant_width"],
                                                                 p["min_remnant_height"]), 1)]
            sheets.append({"stock_id": sheet_id, "source": stock["kind"],
                           **({"remnant_id": stock["remnant_id"]} if stock["kind"] == "remnant" else {}),
                           "material": material, "thickness": thickness, "batch": batch,
                           "width": stock["width"], "height": stock["height"], "trim": trim, "grain": grain_axis,
                           "placements": placements, "offcuts": offcuts})
    placed = sum(q["w"] * q["h"] for s in sheets for q in s["placements"])
    stock_area = sum(s["width"] * s["height"] for s in sheets)
    return {"schema_version": 1, "mode": "router", "unit": "um", "project_id": compiled["project_id"],
            "revision": compiled["revision"], "classification": "reference", "profile": p,
            "catalog_digest": catalog["digest"] if catalog else None,
            "sheets": sheets, "unplaced": unplaced, "placed_area_um2": placed, "full_stock_area_um2": stock_area,
            "utilization": float(Fraction(placed, stock_area)) if stock_area else None,
            "remnants_used": sorted(s["remnant_id"] for s in sheets if s["source"] == "remnant"),
            "strategies": strategies, "assumptions": assumptions, "machine_ready": False}


def verify_router(compiled, layout, catalog=None, remnants=()):
    """Independent check of a router layout: demand, dimensions, grain, bounds, spacing, stock and area."""
    if layout["revision"] != compiled["revision"] or layout["unit"] != "um" or layout["mode"] != "router":
        raise ValueError("Router layout revision, unit or mode differs.")
    p = profile_of(layout["profile"])
    spacing = p["spacing"]
    requested = {r["part_id"]: r for r in make_parts(compiled)}
    remnant_by_id = {r["remnant_id"]: r for r in remnants}
    seen, area, ids, used_remnants = Counter(), 0, set(), Counter()
    for sheet in layout["sheets"]:
        if sheet["stock_id"] in ids:
            raise ValueError("Duplicate sheet identifier.")
        ids.add(sheet["stock_id"])
        material, thickness, trim = sheet["material"], sheet["thickness"], sheet["trim"]
        if trim != p["trim"]:
            raise ValueError("Sheet trim differs from the profile.")
        if sheet["source"] == "remnant":
            r = remnant_by_id.get(sheet["remnant_id"])
            if r is None or (r["material"], r["thickness"], r["width"], r["height"]) != (
                    material, thickness, sheet["width"], sheet["height"]):
                raise ValueError("Remnant sheet does not match the remnant store.")
            used_remnants[sheet["remnant_id"]] += 1
        else:
            if [sheet["width"], sheet["height"]] not in _stock(p, catalog, material, thickness)[0]:
                raise ValueError("Sheet size is not a stock size of this material.")
        if sheet["grain"] != _stock(p, catalog, material, thickness)[1]:
            raise ValueError("Sheet grain differs from the stock of this material.")
        x0, y0, x1, y1 = trim, trim, sheet["width"] - trim, sheet["height"] - trim
        rects = []
        for q in sheet["placements"]:
            part = requested[q["part_id"]]
            if (part["material"], part["blank"][2], part["stock_batch"]) != (material, thickness, sheet["batch"]):
                raise ValueError("Material, thickness or batch mixed on a sheet.")
            needed = required_rotation(part, sheet["grain"])
            if type(q["rotated_90"]) is not bool or (needed is not None and q["rotated_90"] != needed):
                raise ValueError("Grain violation.")
            if [q["w"], q["h"]] != (part["blank"][:2][::-1] if q["rotated_90"] else part["blank"][:2]):
                raise ValueError("Placed dimensions differ from the blank.")
            if q["x"] < x0 or q["y"] < y0 or q["x"] + q["w"] > x1 or q["y"] + q["h"] > y1:
                raise ValueError("Part leaves the trimmed sheet.")
            rects.append((q["x"], q["y"], q["w"], q["h"], q["part_id"]))
            seen[q["part_id"]] += 1
            area += q["w"] * q["h"]
        rects.sort()
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                if b[0] >= a[0] + a[2] + spacing:
                    break
                gap_x = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]))
                gap_y = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]))
                if max(gap_x, gap_y) < spacing:
                    raise ValueError(f"Parts {a[4]} and {b[4]} are closer than the tool spacing.")
        for o in sheet.get("offcuts", []):
            if o["x"] < x0 or o["y"] < y0 or o["x"] + o["w"] > x1 or o["y"] + o["h"] > y1:
                raise ValueError("Offcut leaves the trimmed sheet.")
            for x, y, w, h, pid in rects:
                if max(o["x"] - (x + w), x - (o["x"] + o["w"]), o["y"] - (y + h), y - (o["y"] + o["h"])) < spacing:
                    raise ValueError(f"Offcut {o['offcut_id']} overlaps part {pid}.")
    if any(n > 1 for n in used_remnants.values()):
        raise ValueError("A remnant is used twice.")
    for row in layout["unplaced"]:
        seen[row["part_id"]] += 1
    if seen != Counter(requested.keys()) or area != layout["placed_area_um2"]:
        raise ValueError("Router layout lost or duplicated demand, or miscounted area.")
    return {"parts": len(requested), "sheets": len(ids), "unplaced": len(layout["unplaced"]),
            "remnants_used": len(used_remnants),
            "offcuts": sum(len(s.get("offcuts", [])) for s in layout["sheets"])}
