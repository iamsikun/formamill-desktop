"""Revision-bound English workshop drawings and per-board label sheets."""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from itertools import product
import re
from urllib.parse import quote

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfgen.pathobject import PDFPathObject

from .geometry import tessellate
from .qr import matrix

INK = colors.HexColor("#182732")
MUTED = colors.HexColor("#4B626E")
LINE = colors.HexColor("#CAD4D8")
ACCENT = colors.HexColor("#236A71")
PAPER = colors.HexColor("#F1F6F6")
DARK = re.compile("1+")

rl_config.useA85 = 0              # Text-encoding compressed pages is slow in Python and makes them a quarter larger.


def mm(n):
    return format(Decimal(n) / 1000, "f")


def _text(canvas, x, y, value, width, *, font="Helvetica", size=10, color=INK):
    value = str(value)
    if stringWidth(value, font, size) > width:
        while value and stringWidth(value + "...", font, size) > width:
            value = value[:-1]
        value += "..."
    canvas.setFillColor(color)
    canvas.setFont(font, size)
    canvas.drawString(x, y, value)


def _page(canvas, compiled, subtitle, width, height):
    canvas.setFillColor(PAPER)
    canvas.rect(0, height - 82, width, 82, stroke=0, fill=1)
    _text(canvas, 36, height - 28, "FormaMill  /  REFERENCE REVIEW", width - 72,
          font="Helvetica-Bold", size=10, color=ACCENT)
    _text(canvas, 36, height - 55, subtitle, width - 72, font="Helvetica-Bold", size=19)
    canvas.setStrokeColor(LINE)
    canvas.line(36, 42, width - 36, 42)
    _text(canvas, 36, 25, f"{compiled['project_id']}   |   {compiled['revision'][:16]}   |   Dimensions in mm", width - 112)
    _text(canvas, width - 75, 25, f"{canvas.getPageNumber():02}", 39, size=9)


def corners(part):
    return [tuple(base + a * u + b * v + c * w for base, u, v, w in zip(part["origin"], *part["axes"]))
            for a, b, c in product(*[(0, n) for n in part["finished"]])]


def _projection(canvas, parts, indices, region, title):
    x, y, width, height = region
    _text(canvas, x, y + height + 10, title, width, font="Helvetica-Bold", color=ACCENT)
    extents = []
    for row in parts:
        pts = corners(row)
        extents.append([(min(p[i] for p in pts), max(p[i] for p in pts)) for i in indices])
    lows = [min(box[i][0] for box in extents) for i in range(2)]
    spans = [max(box[i][1] for box in extents) - lows[i] for i in range(2)]
    scale = min((width - 24) / max(spans[0], 1), (height - 30) / max(spans[1], 1))
    px, py = x + 12, y + 22
    canvas.setLineWidth(0.55)
    for row, ((a, b), (c, d)) in zip(parts, extents):
        canvas.setStrokeColor(ACCENT if row["classification"] == "make" else MUTED)
        canvas.rect(px + (a - lows[0]) * scale, py + (c - lows[1]) * scale, (b - a) * scale, (d - c) * scale)
    _text(canvas, x, y, f"Envelope  {mm(spans[0])} x {mm(spans[1])} mm", width, size=8, color=MUTED)



def _exploded(canvas, rows, region):
    x, y, width, height = region
    centers = [[sum(p[i] for p in corners(row)) / 8 for i in range(3)] for row in rows]
    center = [sum(c[i] for c in centers) / len(centers) for i in range(3)]
    projected = []
    for row, part_center in zip(rows, centers):
        shifted = [(a + (part_center[0] - center[0]) * 0.35, b + (part_center[1] - center[1]) * 0.35,
                    c + (part_center[2] - center[2]) * 0.35) for a, b, c in corners(row)]
        projected.append([(a - b * .56, c + (a+b) * .25) for a, b, c in shifted])
    lows = [min(pt[i] for board in projected for pt in board) for i in range(2)]
    highs = [max(pt[i] for board in projected for pt in board) for i in range(2)]
    scale = min((width - 24) / max(highs[0] - lows[0], 1), (height - 24) / max(highs[1] - lows[1], 1))
    canvas.setLineWidth(0.65)
    canvas.setStrokeColor(ACCENT)
    for index, poly in enumerate(projected, 1):
        screen = [(x + 12 + (a-lows[0])*scale, y + 12 + (b-lows[1])*scale) for a, b in poly]
        for i in range(8):
            for bit in (1, 2, 4):
                j = i ^ bit
                if j > i:
                    canvas.line(*screen[i], *screen[j])
        cx = sum(a for a, _ in screen) / 8
        cy = sum(b for _, b in screen) / 8
        canvas.setFillColor(colors.white)
        canvas.circle(cx, cy, 7, stroke=1, fill=1)
        _text(canvas, cx - 3.5, cy - 2.7, str(index), 15, size=7)


def _plot_path(c, path, closed, sx, sy, scale):
    points = tessellate(path, closed, 500)
    shape = c.beginPath()
    shape.moveTo(sx + points[0][0] * scale, sy + points[0][1] * scale)
    for px, py in points[1:]:
        shape.lineTo(sx + px * scale, sy + py * scale)
    if closed:
        shape.close()
    c.drawPath(shape, stroke=1, fill=0)


def _draw_operation(c, op, row, sx, sy, scale):
    """Plot one valid operation on the board view; returns its reference point in board coordinates."""
    x, y = row["finished"][:2]
    if op["face"] in ("x_min", "x_max", "y_min", "y_max"):
        u, depth = op["at"][0], op["depth"]
        (a, b), (e, f) = {"x_min": ((0, u), (depth, u)), "x_max": ((x, u), (x - depth, u)),
                          "y_min": ((u, 0), (u, depth)), "y_max": ((u, y), (u, y - depth))}[op["face"]]
        c.line(sx + a * scale, sy + b * scale, sx + e * scale, sy + f * scale)
        return a, b
    if op["type"] in ("pocket", "mill_path"):
        closed = op["type"] == "pocket" or op["closed"]
        _plot_path(c, op["path"], closed, sx, sy, scale)
        return op["path"][0][0], op["path"][0][1]
    if op["type"] == "kerf_slots":
        for i in range(op["count"]):
            low = op["start"] + i * op["pitch"]
            if op["axis"] == "x":
                c.rect(sx, sy + low * scale, x * scale, op["width"] * scale)
            else:
                c.rect(sx + low * scale, sy, op["width"] * scale, y * scale)
        return (0, op["start"]) if op["axis"] == "x" else (op["start"], 0)
    a, b = op["at"]
    if len(op["size"]) == 1:
        c.circle(sx + a * scale, sy + b * scale, op["size"][0] * scale / 2)
    else:
        c.rect(sx + a * scale, sy + b * scale, *[n * scale for n in op["size"]])
    return a, b


def drawings(path, compiled):
    parts = compiled["parts"]
    if not parts:
        raise ValueError("No boards are available for drawing.")
    pagesize = landscape(A4)
    width, height = pagesize
    c = Canvas(str(path), pagesize=pagesize, invariant=True)
    c.setTitle(f"{compiled['project_id']} furniture drawings")
    _page(c, compiled, "Assembly views", width, height)
    _projection(c, parts, (0, 2), (36, 287, width - 72, 180), "FRONT  /  WORLD X-Z")
    _projection(c, parts, (0, 1), (36, 75, width - 72, 171), "PLAN  /  WORLD X-Y")
    c.showPage()
    first = parts[0]["module_id"]
    assembly = [row for row in parts if row["module_id"] == first]
    _page(c, compiled, f"Assembly detail  /  {first}", width, height)
    _text(c, 36, 474, "EXPLODED VIEW  /  REFERENCE SEPARATION", 350, font="Helvetica-Bold", color=ACCENT)
    _exploded(c, assembly, (36, 211, 425, 240))
    _projection(c, parts, (1, 2), (36, 75, 425, 118), "SIDE  /  WORLD Y-Z")
    _text(c, 487, 474, "BOARD RELATIONSHIPS", width - 523, font="Helvetica-Bold", color=ACCENT)
    for i, row in enumerate(assembly[:23], 1):
        _text(c, 487, 467 - i * 16, f"{i:02}   {row['role']}   {row['material']}", width - 523, size=8)
    if len(assembly) > 23:
        _text(c, 487, 82, f"See the board schedule for all {len(assembly)} parts.", width - 523, size=8)
    c.showPage()
    by_part = defaultdict(list)
    for op in compiled["operations"]:
        by_part[op["part_id"]].append(op)
    for row in parts:
        _page(c, compiled, f"Board  {row['part_id']}", width, height)
        x, y, t = row["finished"]
        _text(c, 36, height - 109, f"{row['material']}    |    {mm(x)} x {mm(y)} x {mm(t)} finished",
              width - 72, font="Helvetica-Bold", size=12)
        _text(c, 36, height - 129, f"Grain {row['grain']}   /   {row['classification'].upper()}   /   "
              "Front is +local Z. Back plotted from front coordinates.", width - 72, size=10, color=MUTED)
        scale = min(340 / x, 285 / y)
        sx, sy = 52, 135
        c.setStrokeColor(INK)
        c.setLineWidth(1)
        if row.get("outline"):
            _plot_path(c, row["outline"]["path"], True, sx, sy, scale)
            for cutout in row["outline"].get("cutouts", []):
                _plot_path(c, cutout, True, sx, sy, scale)
        else:
            c.rect(sx, sy, x * scale, y * scale)
        _text(c, sx, sy - 19, f"X  {mm(x)} mm", 345, size=9)
        _text(c, sx, sy - 34, f"Y  {mm(y)} mm", 345, size=9)
        _text(c, 449, 425, "OPERATIONS   /   FACE AND DEPTH", width - 485, font="Helvetica-Bold", color=ACCENT)
        operations = by_part[row["part_id"]]
        if not operations:
            _text(c, 449, 403, "None in the current draft", width - 485, color=MUTED)
        for i, op in enumerate(operations):
            if i == 10:
                _text(c, 449, 403 - 20 * i, "See operations.json for the complete operation list.", width - 485, size=8)
                break
            if op["validation_errors"]:
                _text(c, 449, 403 - 20 * i, f"{i+1}  UNRESOLVED  {op.get('type')}", width - 485, size=8)
                continue
            c.setStrokeColor(ACCENT if op["face"] == "front" else colors.HexColor("#AC5B43"))
            c.setDash([] if op["face"] == "front" else [3, 2])
            a, b = _draw_operation(c, op, row, sx, sy, scale)
            c.setDash([])
            cx, cy = sx + a * scale, sy + b * scale
            _text(c, cx + 4, cy + 5, str(i + 1), 25, size=7)
            _text(c, 449, 403 - 20 * i, f"{i+1}  {op['face']}  {op['type']}  ({mm(a)}, {mm(b)})  D {mm(op['depth'])}",
                  width - 485, size=8)
        _text(c, 449, 142, "EDGE TREATMENT", width - 485, font="Helvetica-Bold", color=ACCENT)
        for i, (edge, treatment) in enumerate(row["edges"].items()):
            text = treatment["sku"] + "  " + mm(treatment["thickness"]) + " mm" if treatment else "None specified"
            _text(c, 449, 122 - 15 * i, f"{edge}   {text}", width - 485, size=8)
        c.showPage()
    c.save()


def label_payload(compiled, row):
    return "formamill:" + "/".join(quote(s, safe="") for s in
                                   (compiled["project_id"], compiled["revision"], row["part_id"]))


def _qr(canvas, text, x, y, size):
    symbol = matrix(text)
    cell = size / len(symbol)
    canvas.setFillColor(colors.white)
    canvas.rect(x, y, size, size, stroke=0, fill=1)
    canvas.saveState()
    canvas.setFillColor(colors.black)
    # Whole modules in the symbol's own grid, one rectangle per run of dark modules.
    canvas.transform(cell, 0, 0, cell, x, y)
    path = []
    for row, modules in enumerate(reversed(symbol)):
        path += [f"{run.start()} {row} {run.end() - run.start()} 1 re" for run in DARK.finditer(modules)]
    canvas.drawPath(PDFPathObject(path), stroke=0, fill=1)
    canvas.restoreState()


def labels(path, compiled, selected):
    c = Canvas(str(path), pagesize=A4, invariant=True)
    c.setTitle(f"{compiled['project_id']} board labels")
    width, height = A4
    slots = 10
    w, h = (width - 84) / 2, 123
    for i, row in enumerate(selected):
        slot = i % slots
        if slot == 0:
            _page(c, compiled, "Board labels", width, height)
        x, y = 36 + (slot % 2) * (w + 12), height - 104 - (slot // 2 + 1) * (h + 6)
        c.setStrokeColor(LINE)
        c.roundRect(x, y, w, h, 7)
        _qr(c, label_payload(compiled, row), x + w - 81, y + 13, 74)
        _text(c, x + 10, y + h - 18, row["part_id"], w - 20, font="Helvetica-Bold", size=11)
        _text(c, x + 10, y + h - 34, row["material"], w - 20, color=ACCENT)
        _text(c, x + 10, y + 71, " x ".join(mm(n) for n in row["finished"]) + " mm", w - 96, size=9)
        _text(c, x + 10, y + 58, f"Grain: {row['grain']}  |  Ops: {len(row['operation_ids'])}", w - 96, size=8)
        _text(c, x + 10, y + 46, "Edges: " + (", ".join(k for k, v in row["edges"].items() if v) or "none"),
              w - 96, size=8)
        hand = (row.get("hand") or "-").upper()
        face = row.get("faces", {}).get("front_is", "-")
        face = "upper or +Z" if face == "upper_or_+local_z" else face
        _text(c, x + 10, y + 34, f"Front: +local Z ({face})", w - 96, size=8)
        _text(c, x + 10, y + 22, f"Hand: {hand}" + ("  |  MIRRORED" if row.get("mirrored") else ""),
              w - 96, size=8, font="Helvetica-Bold")
        _text(c, x + 10, y + 10, f"REFERENCE ONLY  |  {compiled['revision'][:12]}", w - 96, size=8, color=ACCENT)
        if slot == slots - 1 or i == len(selected) - 1:
            c.showPage()
    c.save()


def quote_pdf(path, compiled, quotation):
    c = Canvas(str(path), pagesize=A4, invariant=True)
    width, height = A4
    c.setTitle(f"{compiled['project_id']} quotation")
    rows = quotation["lines"]
    if not rows:
        raise ValueError("No quote lines.")
    for offset in range(0, len(rows), 32):
        _page(c, compiled, "Draft cost estimate  /  PHP", width, height)
        for left, label, span in ((36, "COST ITEM", 255), (306, "QUANTITY", 90),
                                  (401, "UNIT", 58), (468, "TOTAL PHP", 92)):
            _text(c, left, height - 106, label, span, font="Helvetica-Bold", size=8, color=ACCENT)
        c.setStrokeColor(LINE)
        c.line(36, height - 114, width - 36, height - 114)
        y = height - 134
        for line in rows[offset:offset + 32]:
            _text(c, 36, y, line["label"], 255, size=9)
            _text(c, 306, y, str(line["quantity"]), 90, size=9)
            _text(c, 401, y, line["unit"], 58, size=9)
            _text(c, 468, y, line["amount_php"] if line["amount_php"] is not None else "Unpriced", 92, size=9)
            y -= 17
        _text(c, 36, 78, f"Priced subtotal: PHP {quotation['priced_subtotal_php']}   |   "
              f"Unpriced lines: {quotation['unpriced_count']}", width - 72, font="Helvetica-Bold")
        c.showPage()
    c.save()


def cutting_diagrams(path, compiled, layout):
    """One page per router sheet: the sheet to scale, each part with its ID, grain arrow and small-part mark, and the
    proposed offcuts."""
    if not layout["sheets"]:
        raise ValueError("No sheets to draw.")
    pagesize = landscape(A4)
    width, height = pagesize
    c = Canvas(str(path), pagesize=pagesize, invariant=True)
    c.setTitle(f"{compiled['project_id']} cutting diagrams")
    for sheet in layout["sheets"]:
        source = f"remnant {sheet['remnant_id']}" if sheet["source"] == "remnant" else "new sheet"
        _page(c, compiled, f"Sheet {sheet['stock_id']}  /  {sheet['material']}  {mm(sheet['thickness'])} mm", width, height)
        _text(c, 36, height - 104, f"{mm(sheet['width'])} x {mm(sheet['height'])} mm {source}   |   trim {mm(sheet['trim'])}   |   "
              f"sheet grain {sheet['grain']}   |   {len(sheet['placements'])} parts", width - 72, size=10, color=MUTED)
        scale = min((width - 72) / sheet["width"], (height - 170) / sheet["height"])
        sx, sy = 36, 56
        c.setStrokeColor(INK)
        c.setLineWidth(1)
        c.rect(sx, sy, sheet["width"] * scale, sheet["height"] * scale)
        c.setDash([2, 2])
        c.setStrokeColor(MUTED)
        for o in sheet.get("offcuts", []):
            c.rect(sx + o["x"] * scale, sy + o["y"] * scale, o["w"] * scale, o["h"] * scale)
            _text(c, sx + o["x"] * scale + 3, sy + o["y"] * scale + 3, f"{o['offcut_id']} {mm(o['w'])}x{mm(o['h'])}",
                  o["w"] * scale - 6, size=6, color=MUTED)
        c.setDash([])
        for q in sheet["placements"]:
            x, y, w, h = (v * scale for v in (q["x"], q["y"], q["w"], q["h"]))
            c.setStrokeColor(ACCENT)
            c.setFillColor(colors.HexColor("#FBE9D7") if q["small"] else colors.white)
            c.rect(sx + x, sy + y, w, h, stroke=1, fill=1)
            _text(c, sx + x + 3, sy + y + h - 9, q["part_id"], w - 6, size=6)
            _text(c, sx + x + 3, sy + y + 3, f"{mm(q['w'])} x {mm(q['h'])}", w - 6, size=6, color=MUTED)
            if q["grain"] != "none":
                c.setStrokeColor(MUTED)
                cx, cy = sx + x + w / 2, sy + y + h / 2
                along_x = (q["grain"] == "x") != q["rotated_90"]
                dx, dy = (min(w, 40) / 2, 0) if along_x else (0, min(h, 40) / 2)
                c.line(cx - dx, cy - dy, cx + dx, cy + dy)
        c.showPage()
    c.save()
