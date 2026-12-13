"""Versioned factory catalogues: sheet materials, edge bands and hardware. Lengths are integer micrometres.

A catalogue is a JSON document. It is validated strictly on load: unknown fields, missing fields, negative sizes and
unknown kinds raise ``DesignError``, so a typo never becomes a silent default (rule G4). Every entry carries
``status: reference|approved``; nothing in this module can approve an entry (rule G2). Approval is a review record.

Money is a decimal string (for example ``"128.50"``) with an explicit ``currency``, never a float.
"""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal, InvalidOperation

from .domain import DesignError, digest, identifier, integer

SCHEMA = "formamill-catalog-1"
STATUSES = {"reference", "approved"}
GRAIN_AXES = {"x", "y", "none"}
EDGE_CLASSES = {"thick", "thin"}
HARDWARE_KINDS = {"hinge", "slide", "handle", "connector", "shelf_pin", "other"}

_MATERIAL = {"id": str, "name": str, "thickness": int, "sheets": list, "grain_axis": str, "status": str}
_MATERIAL_OPTIONAL = {"name_zh": str, "core": str, "decor": str, "price_per_sheet": str, "currency": str,
                      "stock": int, "supplier_code": str, "note": str}
_EDGE = {"sku": str, "thickness": int, "width": int, "class": str, "status": str}
_EDGE_OPTIONAL = {"name": str, "decor": str, "price_per_m": str, "currency": str, "supplier_code": str}
_HARDWARE = {"sku": str, "kind": str, "name": str, "status": str}
_HARDWARE_OPTIONAL = {"name_zh": str, "brand": str, "supplier_code": str, "price": str, "currency": str,
                      "stock": int, "note": str, "params": dict, "drilling": list}

# Parameters each hardware kind may carry (all lengths in um, counts as integers).
_PARAMS = {
    "hinge": {"cup_diameter", "cup_depth", "cup_edge_distance", "plate_hole_diameter", "plate_hole_depth",
              "plate_hole_spacing", "plate_setback", "door_thickness_min", "door_thickness_max", "overlay"},
    "slide": {"lengths", "screw_positions", "screw_diameter", "screw_depth", "height_offset", "load_kg"},
    "handle": {"hole_distance", "hole_diameter", "length", "width", "height"},
    "connector": {"type", "cam_diameter", "cam_depth", "cam_setback", "bolt_diameter", "bolt_depth",
                  "dowel_diameter", "dowel_face_depth", "dowel_edge_depth"},
    "shelf_pin": {"diameter", "depth", "pitch", "setback_front", "setback_back"},
    "other": set(),
}
_DRILL = {"face": str, "at": list, "diameter": int, "depth": int}


def money(value, label):
    if value is None:
        return None
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise DesignError(f"{label}: money is a decimal string.") from exc
    if not isinstance(value, str) or not amount.is_finite() or amount < 0:
        raise DesignError(f"{label}: money is a non-negative decimal string.")
    return value


def _fields(entry, required, optional, label):
    if not isinstance(entry, dict):
        raise DesignError(f"{label}: expected an object.")
    unknown = set(entry) - set(required) - set(optional)
    if unknown:
        raise DesignError(f"{label}: unknown field(s) {sorted(unknown)}.")
    missing = set(required) - set(entry)
    if missing:
        raise DesignError(f"{label}: missing field(s) {sorted(missing)}.")
    for key, kind in {**required, **optional}.items():
        if key in entry and not (type(entry[key]) is kind or (kind is str and isinstance(entry[key], str))):
            raise DesignError(f"{label}: {key} must be {kind.__name__}.")
    if entry["status"] not in STATUSES:
        raise DesignError(f"{label}: status must be reference or approved.")


def _material(entry):
    label = f"material {entry.get('id') if isinstance(entry, dict) else entry!r}"
    _fields(entry, _MATERIAL, _MATERIAL_OPTIONAL, label)
    identifier(entry["id"])
    integer(entry["thickness"], f"{label} thickness", 1, 200_000)
    if entry["grain_axis"] not in GRAIN_AXES:
        raise DesignError(f"{label}: grain_axis must be x, y or none.")
    if not entry["sheets"]:
        raise DesignError(f"{label}: at least one sheet size is required.")
    for sheet in entry["sheets"]:
        if not isinstance(sheet, dict) or set(sheet) != {"width", "height"}:
            raise DesignError(f"{label}: a sheet size is {{width, height}}.")
        for key in ("width", "height"):
            integer(sheet[key], f"{label} sheet {key}", 1, 10_000_000)
    if "stock" in entry:
        integer(entry["stock"], f"{label} stock", 0, 10_000_000)
    money(entry.get("price_per_sheet"), label)
    if "price_per_sheet" in entry and "currency" not in entry:
        raise DesignError(f"{label}: a price needs a currency.")


def _edge(entry):
    label = f"edge band {entry.get('sku') if isinstance(entry, dict) else entry!r}"
    _fields(entry, _EDGE, _EDGE_OPTIONAL, label)
    identifier(entry["sku"])
    integer(entry["thickness"], f"{label} thickness", 1, 10_000)
    integer(entry["width"], f"{label} width", 1, 200_000)
    if entry["class"] not in EDGE_CLASSES:
        raise DesignError(f"{label}: class must be thick or thin.")
    money(entry.get("price_per_m"), label)
    if "price_per_m" in entry and "currency" not in entry:
        raise DesignError(f"{label}: a price needs a currency.")


def _hardware(entry):
    label = f"hardware {entry.get('sku') if isinstance(entry, dict) else entry!r}"
    _fields(entry, _HARDWARE, _HARDWARE_OPTIONAL, label)
    identifier(entry["sku"])
    if entry["kind"] not in HARDWARE_KINDS:
        raise DesignError(f"{label}: unknown kind {entry['kind']!r}.")
    params = entry.get("params", {})
    unknown = set(params) - _PARAMS[entry["kind"]]
    if unknown:
        raise DesignError(f"{label}: unknown {entry['kind']} parameter(s) {sorted(unknown)}.")
    for key, value in params.items():
        if key == "type":
            if value not in {"cam_dowel", "dowel", "screw"}:
                raise DesignError(f"{label}: connector type must be cam_dowel, dowel or screw.")
        elif key in {"lengths", "screw_positions"}:
            if not isinstance(value, list) or not value or any(type(v) is not int or v <= 0 for v in value):
                raise DesignError(f"{label}: {key} is a list of positive micrometre values.")
        elif key == "overlay":
            if value not in {"full", "half", "inset"}:
                raise DesignError(f"{label}: overlay must be full, half or inset.")
        else:
            integer(value, f"{label} {key}", 0, 10_000_000)
    lo, hi = params.get("door_thickness_min"), params.get("door_thickness_max")
    if lo is not None and hi is not None and lo > hi:
        raise DesignError(f"{label}: door thickness range is reversed.")
    for i, hole in enumerate(entry.get("drilling", []), 1):
        if not isinstance(hole, dict) or set(hole) != set(_DRILL):
            raise DesignError(f"{label}: drilling hole {i} is {{face, at, diameter, depth}}.")
        if hole["face"] not in {"front", "back", "x_min", "x_max", "y_min", "y_max"}:
            raise DesignError(f"{label}: drilling hole {i} has an unknown face.")
        if (not isinstance(hole["at"], list) or len(hole["at"]) != 2
                or any(type(v) is not int for v in hole["at"])):
            raise DesignError(f"{label}: drilling hole {i} position is [x, y] in micrometres.")
        integer(hole["diameter"], f"{label} hole {i} diameter", 1, 200_000)
        integer(hole["depth"], f"{label} hole {i} depth", 1, 200_000)
    money(entry.get("price"), label)
    if "price" in entry and "currency" not in entry:
        raise DesignError(f"{label}: a price needs a currency.")
    if "stock" in entry:
        integer(entry["stock"], f"{label} stock", 0, 10_000_000)


_TOP = {"schema", "id", "version", "status", "materials", "edge_bands", "hardware"}
_TOP_OPTIONAL = {"parent_version", "author", "note", "source"}


def load(doc):
    """Validate a catalogue document and return a normalised deep copy with its digest."""
    if not isinstance(doc, dict):
        raise DesignError("A catalogue is a JSON object.")
    unknown = set(doc) - _TOP - _TOP_OPTIONAL
    if unknown:
        raise DesignError(f"Catalogue: unknown field(s) {sorted(unknown)}.")
    if set(_TOP) - set(doc):
        raise DesignError(f"Catalogue: missing field(s) {sorted(set(_TOP) - set(doc))}.")
    if doc["schema"] != SCHEMA:
        raise DesignError(f"Catalogue schema must be {SCHEMA}.")
    identifier(doc["id"])
    integer(doc["version"], "Catalogue version", 1, 1_000_000)
    if doc.get("parent_version") is not None:
        integer(doc["parent_version"], "Parent version", 1, doc["version"] - 1)
    if doc["status"] not in STATUSES:
        raise DesignError("Catalogue status must be reference or approved.")
    for key, check, id_key in (("materials", _material, "id"), ("edge_bands", _edge, "sku"),
                               ("hardware", _hardware, "sku")):
        if not isinstance(doc[key], list):
            raise DesignError(f"Catalogue {key} must be a list.")
        seen = set()
        for entry in doc[key]:
            check(entry)
            if entry[id_key] in seen:
                raise DesignError(f"Catalogue {key}: duplicate {id_key} {entry[id_key]}.")
            seen.add(entry[id_key])
    if doc["status"] == "approved" and any(e["status"] != "approved" for key in ("materials", "edge_bands", "hardware")
                                           for e in doc[key]):
        raise DesignError("An approved catalogue may contain approved entries only.")
    result = deepcopy(doc)
    return {**result, "digest": digest(result)}


def material(cat, material_id):
    return next((m for m in cat["materials"] if m["id"] == material_id), None)


def hardware(cat, sku):
    return next((h for h in cat["hardware"] if h["sku"] == sku), None)


def stock_sizes(cat, material_id, thickness):
    """Sheet sizes of a catalogued material at the given thickness, largest first; [] when not catalogued."""
    m = material(cat, material_id)
    if m is None or m["thickness"] != thickness:
        return []
    return sorted(([s["width"], s["height"]] for s in m["sheets"]), key=lambda s: (-s[0] * s[1], s))


def confirms_thickness(cat, material_id, thickness):
    m = material(cat, material_id)
    return m is not None and m["thickness"] == thickness


def empty(catalog_id="REF_CATALOG", version=1):
    return {"schema": SCHEMA, "id": catalog_id, "version": version, "status": "reference",
            "materials": [], "edge_bands": [], "hardware": []}
