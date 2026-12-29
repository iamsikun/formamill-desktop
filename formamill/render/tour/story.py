"""What a tour says and in which order: plain JSON a person or an assistant can edit without making the space again.

No renderer and no Qt here. Places are cameras the author saved, numbered SketchUp scenes, or points in metres.
"""
from __future__ import annotations

import re

from ...agent_commands import BOOL, ID, array, check, choices, number, record
from ...domain import DesignError

LANGUAGES = ("zh", "zh-Hant", "en")
MAX_PLACES = 12
NAME = {"type": "string", "maxLength": 60}
CAPTION = {"type": "string", "maxLength": 240}
POINT = array(number(-500, 500, "number"), 3, 3)
PLACE = record({}, {"camera": ID, "scene": number(0, 999), "eye": POINT, "target": POINT, "name": NAME, "caption": CAPTION})
SCHEMA = record({}, {
    "title": {"type": "string", "maxLength": 80}, "language": choices(*LANGUAGES), "places": array(PLACE, 0, MAX_PLACES),
    "finishes": array({"type": "string", "maxLength": 200}, 0, 6), "names": BOOL, "apart": BOOL, "measure": BOOL,
    "note": {"type": "string", "maxLength": 200}, "answer": BOOL})
DEFAULTS = {"title": "", "language": "zh", "places": [], "finishes": [], "names": False, "apart": False, "measure": False, "note": "", "answer": True}
VIEW = {"zh": "视角", "zh-Hant": "視角", "en": "View"}
GENERIC = re.compile(r"(?:scene|cena|escena|page|view|场景|場景|页面|cảnh)?[\s_#-]*\d*", re.I)
NUMBER = re.compile(r"(\d+(?:[.,]\d+)?)\s*(mm|cm|m|in|inch(?:es)?|毫米|公厘|厘米|公分|米|公尺|英寸|吋)?(?![a-z\d])", re.I)
MM = {"mm": 1, "毫米": 1, "公厘": 1, "cm": 10, "厘米": 10, "公分": 10, "m": 1000, "米": 1000, "公尺": 1000,
      "in": 25.4, "inch": 25.4, "inches": 25.4, "英寸": 25.4, "吋": 25.4}


def story(value=None):
    check(SCHEMA, value or {}, "tour")
    result = {**DEFAULTS, **(value or {})}
    for n, row in enumerate(result["places"], 1):
        given = [k for k in ("camera", "scene", "eye") if k in row]
        if len(given) != 1 or ("eye" in row) != ("target" in row) or row.get("eye") is not None and row["eye"] == row["target"]:
            raise DesignError(f"Place {n}: give one saved camera, one scene, or an eye and a target.")
    return result


def from_project(project_tour, **more):
    """The story a FormaMill design keeps, see SetTour and SetPlace."""
    tour = project_tour or {}
    return story({**{k: tour[k] for k in ("title", "finishes") if k in tour},
                  "places": [dict(p) for p in tour.get("places", [])], **more})


def label(given, saved, number_, language):
    """The author's name for a place. A name such as "Scene 3" says nothing, so it becomes a plain number."""
    name = (given or "").strip() or ("" if GENERIC.fullmatch((saved or "").strip()) else saved.strip())
    return name[:60] or f"{VIEW[language]} {number_}"


def numbers(text):
    """(value in millimetres or None, the plain number, the words) for every number in a sentence."""
    for m in NUMBER.finditer(text):
        value, unit = float(m[1].replace(",", ".")), (m[2] or "").lower()
        yield (value * MM[unit] if unit else None), value, m[0].strip()


def unsupported(places, lengths=(), counts=()):
    """Numbers in captions that the model does not confirm: [(place number, words)]."""
    found = []
    for n, row in enumerate(places, 1):
        for mm, plain, words in numbers(row.get("caption", "") + " " + row.get("name", "")):
            good = plain in counts if mm is None else any(abs(mm - v) <= max(1, .004 * v) for v in lengths)
            if not good and not (mm is None and words in row.get("name", "")):
                found.append((n, words))
    return found


def facts(compiled):
    """(lengths in mm, counts) that a caption about this design may use."""
    lengths, counts = set(), {len(compiled.get("instances", {}))}
    for row in compiled["parts"]:
        lengths.update(v / 1000 for v in row["finished"])
    boxes = {}
    for row in compiled["parts"]:
        ends = [[sum((0, a[k] * f)[i] for a, f, i in zip(row["axes"], row["finished"], bits)) + row["origin"][k] for k in range(3)]
                for bits in ((x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1))]
        boxes.setdefault(row["module_id"], []).extend(ends)
        boxes.setdefault("", []).extend(ends)
    for points in boxes.values():
        lengths.update((max(p[k] for p in points) - min(p[k] for p in points)) / 1000 for k in range(3))
    roles = {}
    for row in compiled["parts"]:
        kind = row["role"].split("-")[0]
        roles[kind] = roles.get(kind, 0) + 1
    return lengths, counts | set(roles.values())
