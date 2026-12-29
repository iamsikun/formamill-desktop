"""Measured facts about a picture, for an assistant that cannot be trusted to judge its own work."""
from __future__ import annotations

import numpy as np
from PIL import ImageDraw, ImageFont

from . import room
from .checks import passes, score  # noqa: F401 (measured together with these)


def _overlap(a, b, spare=.01):
    return bool(np.all(np.minimum(a[1], b[1]) - np.maximum(a[0], b[0]) > spare))


def items(scene):
    """{decor ID: (low, high)} in scene metres."""
    return {key: box for key in scene.items if (box := room._find(scene, key)) is not None}


def measure(scene, cam, pixels, ids, table):
    """``pixels`` is the finished 8-bit picture. ``table`` names each object number in ``ids``."""
    layout = scene.layout
    products = {n for n, part in table.items() if part not in scene.items}
    boards = {r["part_id"]: (layout.points[r["part_id"]].min(axis=0), layout.points[r["part_id"]].max(axis=0)) for r in layout.rows}
    placed = items(scene)
    through = sorted({f"{key} × {part.split('/')[0]}" for key, box in placed.items() for part, b in boards.items() if _overlap(box, b)})
    blocked = []
    for row in layout.rows:
        if not row["role"].startswith("door-"):
            continue
        low, high = (v.copy() for v in boards[row["part_id"]])
        out = -(layout.axes @ np.asarray(row["axes"][2], dtype=float))
        out = out if out[1] <= 0 else -out               # doors open towards the person
        axis, reach = int(np.argmax(abs(out))), row["finished"][0] / 1e6
        low[axis], high[axis] = (low[axis] - reach, low[axis]) if out[axis] < 0 else (high[axis], high[axis] + reach)
        blocked += [f"{row['part_id']} × {key}" for key, box in placed.items() if _overlap((low, high), box, .03)]
    eye = np.asarray(cam["eye"])
    inside = [part for part, (low, high) in boards.items() if np.all(eye > low) and np.all(eye < high)]
    light = pixels.astype(float) @ [.2126, .7152, .0722]
    return {"burnt": round(float(np.mean(pixels.min(axis=-1) >= 251)), 3), "black": round(float(np.mean(pixels.max(axis=-1) <= 8)), 3),
            "product": round(float(np.isin(ids, list(products)).mean()), 3), "contrast": round(float(light.std() / 255), 3),
            "brightness": round(float(light.mean() / 255), 3), "through_cabinets": through[:20], "blocked_doors": blocked[:20],
            "camera_inside": inside[:3], "outside_walls": list(cam.get("open_walls", ()))}


def label(image, ids, table):
    """The picture with a number on each cabinet and item, and the list of what the numbers mean below it."""
    image = image.copy()
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=max(12, image.width // 64))
    owners = {}
    for number, part in table.items():
        owners.setdefault(part.split("/")[0], []).append(number)
    lines = []
    for n, (owner, numbers) in enumerate(sorted(owners.items()), 1):
        y, x = np.nonzero(np.isin(ids, numbers))
        if len(x) < 60:
            continue
        at = int(np.argmin((x - np.median(x)) ** 2 + (y - np.median(y)) ** 2))
        box = draw.textbbox((int(x[at]), int(y[at])), str(n), font=font, anchor="mm")
        draw.rectangle([box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3], fill=(13, 143, 132))
        draw.text((int(x[at]), int(y[at])), str(n), font=font, anchor="mm", fill="white")
        lines.append(f"{n} {owner}")
    sheet = image.crop((0, 0, image.width, image.height + (font.size + 6) * (len(lines) // 4 + 1)))
    draw = ImageDraw.Draw(sheet)
    for i, line in enumerate(lines):
        draw.text((8 + i % 4 * image.width // 4, image.height + 3 + i // 4 * (font.size + 6)), line[:28], font=font, fill="white")
    return sheet


def save_label(image, path, limit=64_000):
    """Small enough for an assistant to read in one piece."""
    for quality in (84, 74, 62, 48, 34):
        image.save(path, quality=quality, optimize=True)
        if path.stat().st_size <= limit:
            break
