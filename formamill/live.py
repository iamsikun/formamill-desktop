"""What the live 3D view draws: the same finishes, patterns, fittings, decor and time of day as a photo, as plain
triangles with the light already worked out. Free of Qt and of the CAD engine.

Nothing here runs for a project without a look or decor unless the person turns on the Realistic display.
"""
from __future__ import annotations

from collections import OrderedDict, defaultdict
from functools import lru_cache

from .libraries import ensure

ensure()

import numpy as np

from .domain import DesignError, encode
from .meshes import placed
from .render import PRESETS, boards
from .render.palette import SURFACES, TEXTURES, TIMES
from .render.solids import board_mesh
from .render.surfaces import ASSETS, Surface, finish, linear, model_uv, named, texture_uv, textured

KEY = np.array([-.42, -.62, .66]) / np.linalg.norm([-.42, -.62, .66])
MARGIN = 900                             # mm of floor around the furniture
_BOARDS = OrderedDict()


def _light(light):
    """(key, sky) colours. The eye adapts on screen, so evening and night are shown brighter than they measure."""
    if light not in TIMES:
        return np.ones(3), np.ones(3)
    (key, key_tint), (sky, sky_tint), _, _ = TIMES[light]
    return key ** .55 * np.asarray(key_tint), sky ** .55 * np.asarray(sky_tint)


def _shade(surface, normals, light, occlusion=None):
    """Per-corner sRGB colours: a sky dome plus one soft key light, from the same side as the photos."""
    key, sky = _light(light)
    n = np.asarray(normals)
    level = (.58 + .22 * n[:, 2:]) * sky + .52 * np.maximum(n @ KEY, 0)[:, None] * key
    if occlusion is not None:
        level = level * occlusion[:, None]
    if not textured(surface):
        level = level * np.asarray(surface.color or SURFACES[surface.name][0])
    return (np.clip(level, 0, 1) ** (1 / 2.2) * 255).round().astype(np.uint32)


@lru_cache(maxsize=24)
def texture(surface, edge=512):
    """(width, height, RGB bytes, bottom row first) of a finish with a pattern, or None."""
    if surface.recipe:
        import json
        from .render.recipes import pictures
        data = pictures(json.loads(surface.recipe), edge).color
        return edge, edge, (np.clip(data, 0, 1) ** (1 / 2.2) * 255).round().astype(np.uint8)[::-1].tobytes()
    if surface.name not in TEXTURES:
        return None
    from PIL import Image
    prefix = TEXTURES[surface.name][0]
    path = ASSETS / (prefix + ("_Color" if prefix.startswith("Marble") else "-Diffuse") + ".jpg")
    with Image.open(path) as image:
        image.draft("RGB", (edge, edge))
        data = linear(np.asarray(image.convert("RGB").resize((edge, edge)), dtype=np.float32) / 255)
    if surface.color is not None:
        data = data / np.maximum(data.mean(axis=(0, 1)), 1e-6) * np.asarray(surface.color)
    else:
        data = data * np.asarray(SURFACES[surface.name][0])
    data = (np.clip(data, 0, 1) ** (1 / 2.2) * 255).round().astype(np.uint8)
    return edge, edge, data[::-1].tobytes()


def _board(row, operations):
    """A board's triangles in world millimetres, kept between edits so only changed boards are rebuilt."""
    key = encode([row["part_id"], row["finished"], row["axes"], row["origin"], row["grain"], row.get("outline"),
                  [operations[k] for k in row["operation_ids"]]])
    if key in _BOARDS:
        _BOARDS.move_to_end(key)
        return _BOARDS[key]
    try:
        pos, normal, uv = board_mesh(row, operations, bevel=False)
    except DesignError:                  # an operation that needs attention: show the board without its cuts
        pos, normal, uv = board_mesh({**row, "operation_ids": []}, operations, bevel=False)
    _BOARDS[key] = result = (pos * 1000, normal, uv)
    while len(_BOARDS) > 4000:
        _BOARDS.popitem(last=False)
    return result


def _footprints(compiled):
    """Floor rectangles of the cabinets and items that stand on the floor, as (x0, y0, x1, y1) in mm."""
    boxes = {}
    for row in boards(compiled):
        a = np.asarray(row["origin"], dtype=float) / 1000
        b = a + np.asarray(row["finished"], dtype=float) / 1000 @ np.asarray(row["axes"])
        low, high = np.minimum(a, b), np.maximum(a, b)
        old = boxes.get(row["module_id"])
        boxes[row["module_id"]] = (low, high) if old is None else (np.minimum(old[0], low), np.maximum(old[1], high))
    return boxes


def _floor(name, boxes, light):
    low = np.min([a for a, _ in boxes], axis=0)[:2] - MARGIN
    high = np.max([b for _, b in boxes], axis=0)[:2] + MARGIN
    counts = np.clip(np.ceil((high - low) / 90).astype(int), 2, 90)
    x, y = (np.linspace(low[k], high[k], counts[k] + 1) for k in (0, 1))
    gx, gy = np.meshgrid(x, y, indexing="ij")
    shade = np.ones(gx.shape)
    for a, b in boxes:
        if a[2] > 160:
            continue
        away = np.hypot(np.maximum(np.maximum(a[0] - gx, gx - b[0]), 0), np.maximum(np.maximum(a[1] - gy, gy - b[1]), 0))
        shade *= 1 - .42 * np.exp(-away / 150)
    grid = np.stack([gx, gy, np.full(gx.shape, -1.)], axis=2)
    i, j = (v.ravel() for v in np.meshgrid(range(counts[0]), range(counts[1]), indexing="ij"))
    corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j), (i + 1, j + 1), (i, j + 1)]
    pos = np.stack([grid[c] for c in corners], axis=1).reshape(-1, 3)
    occlusion = np.maximum(np.stack([shade[c] for c in corners], axis=1).ravel(), .3)
    surface = Surface(name)
    normal = np.tile([0., 0., 1.], (len(pos), 1))
    return surface, pos, _shade(surface, normal, light, occlusion), texture_uv(surface, pos[:, :2] / 1000, "floor")


def batches(compiled, *, realistic=True):
    """[{surface, points (mm), colours (0-255 sRGB), uv or None, floor}], one per finish, so a room is a few draw calls.

    Without ``realistic`` only fittings and decor are returned, for the plain material display."""
    visual = compiled.get("visual", {})
    look = visual.get("look", {})
    light = look.get("light", "noon") if realistic else "noon"
    groups = defaultdict(list)
    boxes = []
    if realistic:
        operations = {op["operation_id"]: op for op in compiled["operations"]}
        overrides, swatches = look.get("finishes", {}), compiled.get("visual_materials", {})
        materials = visual.get("materials", {})
        for row in boards(compiled):
            surface = finish(row, swatches, overrides, materials)
            if surface.name == "glass":
                continue                 # the engine already draws the panes transparent
            pos, normal, uv = _board(row, operations)
            groups[surface].append((pos, normal, texture_uv(surface, uv, row["part_id"])))
        boxes = list(_footprints(compiled).values())
    for row, shapes in placed(visual) if visual else ():
        low = np.min([s[1].min(axis=0) for s in shapes], axis=0)
        high = np.max([s[1].max(axis=0) for s in shapes], axis=0)
        if row["part"] == "item":
            boxes.append((low, high))
        for name, pos, normal, local in shapes:
            surface = named(name, visual.get("materials", {}))
            uv = texture_uv(surface, model_uv(local), row["id"]) if textured(surface) else np.zeros((len(pos), 2))
            groups[surface].append((pos, normal, uv))
    result = []
    for surface, rows in groups.items():
        pos, normal, uv = (np.vstack([r[k] for r in rows]) for k in range(3))
        result.append({"surface": surface, "points": pos, "colours": _shade(surface, normal, light),
                       "uv": uv if textured(surface) else None, "floor": False})
    if realistic and boxes:
        floor = PRESETS[look.get("room", "daylight")]["floor"]
        surface, pos, colours, uv = _floor(floor, boxes, light)
        result.append({"surface": surface, "points": pos, "colours": colours,
                       "uv": uv if surface.name in TEXTURES else None, "floor": True})
    return result
