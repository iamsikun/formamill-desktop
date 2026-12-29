"""A small starter catalogue of real boards, hinges and drawer slides. Lengths are integer micrometres.

The values come from published product pages (``note``) and every entry stays ``reference``: check the maker's current
data sheet and your supplier's stock before ordering or drilling. Only facts found in a source are listed, so a missing
parameter means "not confirmed", not zero.
"""
from __future__ import annotations

from .catalog import SCHEMA

_SHEET = [{"width": 2_800_000, "height": 2_070_000}]


def _board(key, code, name, name_zh, grain, note):
    return {"id": key, "name": f"EGGER {code} {name}", "name_zh": f"EGGER {code} {name_zh}", "thickness": 18_000,
            "sheets": [dict(_SHEET[0])], "grain_axis": grain, "status": "reference", "supplier_code": code,
            "decor": name, "note": note}


CATALOG = {
    "schema": SCHEMA, "id": "REF_STARTER", "version": 1, "status": "reference", "edge_bands": [],
    "materials": [
        _board("EGGER_W1000_ST9_18", "W1000 ST9", "Premium White", "优质白", "none",
               "source.thenbs.com/product/egger-eurodekor-faced-chipboard"),
        _board("EGGER_W1200_ST19_18", "W1200 ST19", "Porcelain White", "瓷白", "none", "lawcris.co.uk cmew1200st1918"),
        _board("EGGER_U250_ST9_18", "U250 ST9", "Caramel Beige", "焦糖米色", "none", "sheetmaterialswholesale.co.uk"),
        _board("EGGER_F187_ST9_18", "F187 ST9", "Dark Grey Chicago Concrete", "深灰芝加哥混凝土", "none",
               "sheetmaterialswholesale.co.uk"),
        _board("EGGER_H3303_ST10_18", "H3303 ST10", "Natural Hamilton Oak", "天然汉密尔顿橡木", "x",
               "forest.one/natural-hamilton-oak-h3303-st10"),
    ],
    "hardware": [
        {"sku": "BLUM_71B3550", "kind": "hinge", "name": "Blum CLIP top BLUMOTION 110° 71B3550", "brand": "Blum",
         "supplier_code": "71B3550", "status": "reference", "note": "cabinetparts.com BH71B3550",
         "params": {"cup_diameter": 35_000, "cup_depth": 13_000}},
        {"sku": "HETTICH_SENSYS_8645I", "kind": "hinge", "name": "Hettich Sensys 8645i 110°", "brand": "Hettich",
         "supplier_code": "Sensys 8645i", "status": "reference", "note": "shop.hettich.com 9073689",
         "params": {"cup_diameter": 35_000, "cup_depth": 12_800, "door_thickness_min": 15_000,
                    "door_thickness_max": 24_000}},
        {"sku": "BLUM_563H", "kind": "slide", "name": "Blum TANDEM plus BLUMOTION 563H", "brand": "Blum",
         "supplier_code": "563H", "status": "reference", "note": "Blum TANDEM 563H sheet: inside width = opening - 42 mm",
         "params": {"lengths": [228_600, 304_800, 381_000, 457_200, 533_400]}},
        {"sku": "ACCURIDE_3832", "kind": "slide", "name": "Accuride 3832", "brand": "Accuride", "supplier_code": "3832",
         "status": "reference", "note": "Accuride 3832 sheet: 12.7 mm each side, up to 45 kg",
         "params": {"lengths": [300_000, 350_000, 400_000], "load_kg": 45}},
    ],
}
MATERIALS = {row["id"]: row for row in CATALOG["materials"]}
HARDWARE = {row["sku"]: row for row in CATALOG["hardware"]}
KINDS = {"hinges": "hinge", "slide-pairs": "slide"}        # the cabinet's purchasing line -> the catalogue kind
# What a slide needs from the drawer box. The kernel sizes the box from it.
FITS = {"BLUM_563H": {"inside_deduction": 42_000}, "ACCURIDE_3832": {"side_clearance": 12_700}}


def stock(material, thickness):
    """([[width, height], ...], grain axis) of a catalogue board at its own thickness, else None."""
    row = MATERIALS.get(material)
    if row is None or row["thickness"] != thickness:
        return None
    return [[s["width"], s["height"]] for s in row["sheets"]], row["grain_axis"]


def choices(kind):
    return [row for row in HARDWARE.values() if row["kind"] == KINDS[kind]]


def proposal(sku):
    """The ``hardware_models`` entry for a catalogue item."""
    row = HARDWARE[sku]
    return {"sku": sku, "source": f"{CATALOG['id']}@{CATALOG['version']}: {row['name']}",
            **{k: v for k, v in row["params"].items() if k in ("lengths", "cup_diameter", "cup_depth")}, **FITS.get(sku, {})}
