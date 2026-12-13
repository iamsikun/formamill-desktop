"""Import a factory's 云熙 (Yunxi) settings into FormaMill reference profiles.

Reads the configuration files of 云熙柜体生产 (BoxPacking2014) and 云熙设计拆单 (PlateSplitter):
RawMaterials.xml/.json, LeftoverMaterials.xml, Hinge/Slide/Handle.json, CutSettings.xml, ToolSettings.xml,
Settings.xml, GangDrillSetting*.xml, *.gtxml and PrintLabelSettings.xml.

Rules:
- Everything produced is ``status: reference``. An import never approves anything (G2).
- Every source value is kept verbatim under ``source_values``. Mapped fields are also given FormaMill names and
  integer micrometres. Nothing is dropped silently (G4).
- Each assumption the source does not state is listed in the report (for example sheet grain axis or currency).
- Source files are untrusted: they are parsed as data only, size-limited, and never executed.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

from . import catalog as catalog_mod
from .domain import DesignError

MAX_BYTES = 8_000_000
XSI_NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"


def _read_text(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise DesignError(f"{Path(path).name}: file is larger than {MAX_BYTES} bytes.")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    for encoding in ("utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DesignError(f"{Path(path).name}: unknown text encoding.")


def _xml(path):
    text = _read_text(path)
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise DesignError(f"{Path(path).name}: DTDs and entities are not accepted.")
    text = re.sub(r"^<\?xml[^>]*\?>", "", text.lstrip())
    return ET.fromstring(text)


def _flat(element):
    """Leaf children as {tag: text}; nil elements become None; nested elements are skipped (handled by callers)."""
    out = {}
    for child in element:
        if len(child):
            continue
        out[child.tag] = None if child.get(XSI_NIL) == "true" else (child.text or "")
    return out


def um_of(value):
    """A millimetre value from a source file in integer micrometres (rounded half-even), or None."""
    if value in (None, ""):
        return None
    try:
        return int((Decimal(str(value)) * 1000).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
    except InvalidOperation:
        return None


def _bool(value):
    return None if value in (None, "") else str(value).strip().lower() == "true"


def _int(value):
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _money(value):
    if value in (None, ""):
        return None
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return str(amount.quantize(Decimal("0.01"))) if amount >= 0 else None


def _ident(prefix, raw):
    text = re.sub(r"[^A-Za-z0-9_.-]", "_", str(raw or "").strip()) or "X"
    return (prefix + text)[:64]


class Report:
    def __init__(self):
        self.files, self.assumptions, self.warnings = [], [], []

    def file(self, path, kind, mapped):
        self.files.append({"file": Path(path).name, "kind": kind, "mapped": mapped})

    def assume(self, subject, text):
        self.assumptions.append({"subject": subject, "assumption": text})

    def warn(self, subject, text):
        self.warnings.append({"subject": subject, "warning": text})


# --------------------------------------------------------------------------------------------- materials

def _sheet(length, width):
    a, b = um_of(length), um_of(width)
    if not a or not b or a <= 0 or b <= 0:
        return None
    return {"width": max(a, b), "height": min(a, b)}


def _add_material(materials, entry, report):
    key = entry["id"]
    if key in materials:
        other = materials[key]
        if other["thickness"] == entry["thickness"]:
            for sheet in entry["sheets"]:
                if sheet not in other["sheets"]:
                    other["sheets"].append(sheet)
            return
        entry = {**entry, "id": _ident(key + "_T", entry["thickness"] // 1000)}
        report.warn(key, "the same material code appears with two thicknesses; the second was renamed")
    materials[entry["id"]] = entry


def raw_materials_xml(path, materials, report):
    root = _xml(path)
    count = 0
    for node in root.iter("RawMaterial"):
        values = _flat(node)
        code = values.get("Code") or values.get("_Code")
        thickness, sheet = um_of(values.get("Thickness")), _sheet(values.get("Length"), values.get("Width"))
        if not code or not thickness or not sheet:
            report.warn(f"{Path(path).name}:{code}", "skipped: missing code, thickness or sheet size")
            continue
        name = (values.get("Note") or values.get("Name") or code).strip()
        entry = {"id": _ident("YX_", code), "name": name, "thickness": thickness, "sheets": [sheet],
                 "grain_axis": "x", "status": "reference", "source_values": values}
        if values.get("Color"):
            entry["decor"] = values["Color"]
        if _int(values.get("Inventory")) is not None:
            entry["stock"] = max(0, _int(values["Inventory"]))
        report.assume(entry["id"], "grain runs along the long sheet side (x); the source does not state grain")
        _add_material(materials, entry, report)
        count += 1
    report.file(path, "raw_materials", count)


def raw_materials_json(path, materials, report):
    rows = json.loads(_read_text(path))
    count = 0
    for values in rows if isinstance(rows, list) else []:
        code = values.get("ID") or values.get("Code")
        thickness, sheet = um_of(values.get("Thickness")), _sheet(values.get("Length"), values.get("Width"))
        if not code or not thickness or not sheet:
            report.warn(f"{Path(path).name}:{code}", "skipped: missing id, thickness or sheet size")
            continue
        entry = {"id": _ident("YX_", code), "name": (values.get("Note") or values.get("MaterialName") or code),
                 "core": values.get("MaterialName") or "", "thickness": thickness, "sheets": [sheet],
                 "grain_axis": "x", "status": "reference", "source_values": values}
        if not entry["core"]:
            del entry["core"]
        if (price := _money(values.get("Price"))) is not None:
            entry["price_per_sheet"], entry["currency"] = price, "CNY"
            report.assume(entry["id"], "price is in CNY")
        if _int(values.get("Inventory")) is not None:
            entry["stock"] = max(0, _int(values["Inventory"]))
        report.assume(entry["id"], "grain runs along the long sheet side (x); the source does not state grain")
        _add_material(materials, entry, report)
        count += 1
    report.file(path, "raw_materials", count)


def leftovers_xml(path, report):
    root = _xml(path)
    remnants = []
    for node in root.iter("LeftoverMaterial"):
        values = _flat(node)
        sheet, thickness = _sheet(values.get("Length"), values.get("Width")), um_of(values.get("Thickness"))
        quantity = _int(values.get("Inventory")) or 0
        if not sheet or not thickness or quantity <= 0:
            report.warn(f"{Path(path).name}", f"skipped a remnant row without size, thickness or quantity: {values}")
            continue
        remnants.append({"material": _ident("YX_", values.get("Code")), "name": values.get("Name") or "",
                         "thickness": thickness, "width": sheet["width"], "height": sheet["height"],
                         "quantity": quantity, "source_values": values})
    report.file(path, "leftovers", len(remnants))
    return remnants


# --------------------------------------------------------------------------------------------- hardware

def hardware_json(path, kind, hardware, report):
    rows = json.loads(_read_text(path))
    count = 0
    for values in rows if isinstance(rows, list) else []:
        code = values.get("ID") or values.get("TypeNo")
        if not code:
            report.warn(Path(path).name, "skipped a hardware row without ID or TypeNo")
            continue
        params = {}
        if kind == "hinge":
            for src, dst in (("HoleDiameter", "cup_diameter"), ("HoleDepth", "cup_depth"),
                             ("CupDistance", "cup_edge_distance")):
                if um_of(values.get(src)) is not None:
                    params[dst] = um_of(values[src])
        elif kind == "handle":
            for src, dst in (("HoleDistance", "hole_distance"), ("HoleDiameter", "hole_diameter"),
                             ("Length", "length"), ("Width", "width"), ("Height", "height")):
                if um_of(values.get(src)) is not None:
                    params[dst] = um_of(values[src])
        entry = {"sku": _ident(f"YX_{kind.upper()}_", code), "kind": kind,
                 "name": values.get("Name") or str(code), "status": "reference", "params": params,
                 "source_values": values}
        if values.get("Brand"):
            entry["brand"] = values["Brand"]
        if (price := _money(values.get("Price"))) is not None:
            entry["price"], entry["currency"] = price, "CNY"
        if _int(values.get("Inventory")) is not None:
            entry["stock"] = max(0, _int(values["Inventory"]))
        if entry["sku"] in hardware:
            report.warn(entry["sku"], "duplicate hardware code; the later row was ignored")
            continue
        hardware[entry["sku"]] = entry
        report.assume(entry["sku"], f"{kind} geometry mapped from 云熙 fields; check against the supplier sheet")
        count += 1
    report.file(path, f"{kind}_library", count)


# --------------------------------------------------------------------------------------------- machine

_CUT_MAP = {
    "Origin": ("origin", str), "isCCW": ("contour_ccw", _bool), "SafeHeight": ("safe_height", um_of),
    "DepthOffset": ("cut_through_offset", um_of), "bSlope": ("ramp_entry", _bool),
    "SlopeDistance": ("ramp_length", um_of), "ZSlopeDistance": ("ramp_depth", um_of),
    "IsMultiDepth": ("multi_depth", _bool), "bCutShortFirst": ("small_parts_first", _bool),
    "ShortFirstSize": ("small_part_size", um_of), "bXYExchange": ("swap_xy", _bool), "bXYMirror": ("mirror_xy", _bool),
    "bOriginOnBottom": ("origin_on_table", _bool), "T_StartCode": ("program_start_code", str),
    "T_EndCode": ("program_end_code", str), "ExtTopBottom": ("file_extension", str),
    "TopNCFormat": ("file_encoding", str), "bCommment": ("comments", _bool),
    "Label_StartCode": ("label_start_code", str), "Label_EndCode": ("label_end_code", str),
    "bAutoLabel": ("auto_label", _bool), "FileType": ("drill_file_type", str),
    "defaultWidth": ("default_sheet_width", um_of), "defaultLength": ("default_sheet_height", um_of),
    "defaultThickness": ("default_thickness", um_of), "DoubleZone": ("double_zone", _bool),
}
_NEST_MAP = {
    "BorderSpace": ("trim", um_of), "NEST_SPACE": ("part_spacing", um_of), "CanRotate": ("allow_rotation", _bool),
    "IterationCount": ("iterations", _int), "SmallWidth": ("small_part_width", um_of),
    "SmallHeight": ("small_part_height", um_of), "LeftOverWidth": ("min_remnant_width", um_of),
    "LeftOverHeight": ("min_remnant_height", um_of), "FengbianSize": ("edge_band_allowance", um_of),
    "Origin": ("origin", str),
}


def _mapped(values, table):
    out = {}
    for src, (dst, convert) in table.items():
        if values.get(src) not in (None, ""):
            converted = convert(values[src])
            if converted is not None:
                out[dst] = converted
    return out


def cut_settings(path, profile, report):
    values = _flat(_xml(path))
    profile["router"] = _mapped(values, _CUT_MAP)
    profile.setdefault("source_values", {})["CutSettings.xml"] = values
    report.file(path, "router_settings", len(profile["router"]))


def tool_settings(path, profile, report):
    root = _xml(path)
    tools, raw = [], {}
    for item in root.iter("item"):
        key = item.find("key/string")
        setting = item.find("value/OneToolSetting")
        if key is None or setting is None:
            continue
        values = _flat(setting)
        raw[key.text] = values
        number = re.match(r"\s*T(\d+)", key.text or "")
        tool = {"name": key.text, "number": int(number.group(1)) if number else None,
                "diameter": 2 * um_of(values.get("T_R")) if um_of(values.get("T_R")) else None,
                "plunge_feed_mm_min": _int(values.get("T_ZSpeed")), "feed_mm_min": _int(values.get("T_XYSpeed")),
                "rapid_mm_min": _int(values.get("T_XYMoveSpeed")), "start_code": values.get("T_StartCode") or "",
                "end_code": values.get("T_EndCode") or "", "depth": um_of(values.get("T_Depth")),
                "uses": sorted(k for k, v in values.items() if k.startswith("b") and _bool(v))}
        tools.append(tool)
    profile["tools"] = tools
    profile.setdefault("source_values", {})["ToolSettings.xml"] = raw
    report.file(path, "tools", len(tools))


def nest_settings(path, nesting, report):
    values = _flat(_xml(path))
    nesting.update(_mapped(values, _NEST_MAP))
    nesting.setdefault("source_values", {})[Path(path).name] = values
    report.file(path, "nesting_settings", len(nesting) - 1)


def gang_drill(path, report):
    root = _xml(path)
    setting = root.find("Setting")
    values = _flat(setting) if setting is not None else {}
    spindles = []
    for drill in root.iter("Drill"):
        d = _flat(drill)
        if d.get("Number") is None or d.get("D") is None:
            continue
        spindles.append({"number": _int(d["Number"]), "x": um_of(d.get("X")), "y": um_of(d.get("Y")),
                         "diameter": um_of(d["D"]), "reference_corner": d.get("RelativePos"),
                         "is_origin": _bool(d.get("IsOrigin")), "depth": um_of(d.get("Depth"))})
    head = {"name": Path(path).stem, "spindles": spindles,
            "group_start_code": values.get("T_GroupStartCode") or "", "group_end_code": values.get("T_GroupEndCode") or "",
            "start_code": values.get("T_StartCode") or "", "end_code": values.get("T_EndCode") or "",
            "default_depth": um_of(values.get("T_Depth")), "source_values": values}
    report.file(path, "drill_head", len(spindles))
    return head


def label_settings(path, report):
    values = _flat(_xml(path))
    fields = sorted(k[len("Output"):] for k, v in values.items() if k.startswith("Output") and _bool(v))
    label = {"cell_width": um_of(values.get("CellWidth")), "cell_height": um_of(values.get("CellHeight")),
             "rows": _int(values.get("RowCount")), "columns": _int(values.get("ColCount")),
             "font_size": _int(values.get("FontSize")), "fields": fields,
             "barcode_1d": bool(_bool(values.get("OutputBarcode")) or _bool(values.get("OutputBarcode1"))),
             "barcode_2d": bool(_bool(values.get("OutputBarcode2"))), "source_values": values}
    report.file(path, "label_layout", len(fields))
    return label


# --------------------------------------------------------------------------------------------- driver

def _find(root, pattern):
    return sorted(p for p in Path(root).rglob("*") if p.is_file() and re.fullmatch(pattern, p.name, re.I))


def import_folder(root, catalog_id="YX_IMPORT"):
    """Read every recognised file below ``root``; returns the reference outputs and the report."""
    report = Report()
    materials, hardware = {}, {}
    profile, nesting = {"status": "reference"}, {"status": "reference"}
    remnants, heads, labels = [], [], []
    for path in _find(root, r"RawMaterials\.xml"):
        raw_materials_xml(path, materials, report)
    for path in _find(root, r"RawMaterials\.json"):
        raw_materials_json(path, materials, report)
    for path in _find(root, r"LeftoverMaterials\.xml"):
        remnants += leftovers_xml(path, report)
    for name, kind in (("Hinge", "hinge"), ("Slide", "slide"), ("Handle", "handle")):
        for path in _find(root, rf"{name}\.json"):
            hardware_json(path, kind, hardware, report)
    for path in _find(root, r"CutSettings\.xml"):
        cut_settings(path, profile, report)
    for path in _find(root, r"ToolSettings\.xml"):
        tool_settings(path, profile, report)
    for path in _find(root, r"Settings\.xml"):
        nest_settings(path, nesting, report)
    for path in _find(root, r"GangDrillSetting\d*\.xml") + _find(root, r".+\.gtxml"):
        heads.append(gang_drill(path, report))
    for path in _find(root, r"PrintLabelSettings\.xml"):
        labels.append(label_settings(path, report))
    for kind, data in (("router", profile.get("router")), ("tools", profile.get("tools"))):
        if not data:
            report.warn(kind, "no source file found")
    cat = catalog_mod.empty(catalog_id)
    cat["source"] = "云熙 settings import"
    cat["materials"] = [{k: v for k, v in m.items() if k != "source_values"} for m in materials.values()]
    cat["hardware"] = [{k: v for k, v in h.items() if k != "source_values"} for h in hardware.values()]
    cat = catalog_mod.load(cat)
    return {
        "catalog.json": cat,
        "catalog-source-values.json": {"materials": {m["id"]: m["source_values"] for m in materials.values()},
                                       "hardware": {h["sku"]: h["source_values"] for h in hardware.values()}},
        "remnants.json": {"status": "reference", "remnants": remnants},
        "machine-profile.json": profile,
        "nesting-profile.json": nesting,
        "drill-heads.json": {"status": "reference", "heads": heads},
        "label-profiles.json": {"status": "reference", "labels": labels},
        "import-report.json": {"status": "reference", "files": report.files, "assumptions": report.assumptions,
                               "warnings": report.warnings},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="folder holding the copied 云熙 settings files")
    parser.add_argument("output", type=Path, help="folder for the FormaMill reference profiles")
    parser.add_argument("--catalog-id", default="YX_IMPORT")
    args = parser.parse_args(argv)
    outputs = import_folder(args.source, args.catalog_id)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in outputs.items():
        (args.output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                                        encoding="utf-8")
    report = outputs["import-report.json"]
    print(f"{len(report['files'])} files read, {len(outputs['catalog.json']['materials'])} materials, "
          f"{len(outputs['catalog.json']['hardware'])} hardware, {len(report['assumptions'])} assumptions, "
          f"{len(report['warnings'])} warnings -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    raise SystemExit(main())
