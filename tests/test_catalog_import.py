"""M2: catalogue validation, the remnant store and the 云熙 settings importer (synthetic files only, G5)."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json

import pytest

from formamill import catalog, remnants
from formamill.domain import DesignError
from formamill.yunxi_import import import_folder, main, um_of


def good():
    cat = catalog.empty("SYN_CAT")
    cat["materials"] = [{"id": "SYN_WHITE_18", "name": "Warm white PB", "name_zh": "暖白颗粒板", "thickness": 18000,
                         "sheets": [{"width": 2440000, "height": 1220000}, {"width": 2745000, "height": 1220000}],
                         "grain_axis": "none", "status": "reference", "price_per_sheet": "128.50", "currency": "CNY"}]
    cat["edge_bands"] = [{"sku": "SYN_EB_1", "thickness": 1000, "width": 22000, "class": "thick", "status": "reference"}]
    cat["hardware"] = [
        {"sku": "SYN_HINGE_FULL", "kind": "hinge", "name": "Full overlay hinge", "status": "reference",
         "params": {"cup_diameter": 35000, "cup_depth": 12500, "cup_edge_distance": 22500, "overlay": "full",
                    "door_thickness_min": 16000, "door_thickness_max": 22000},
         "drilling": [{"face": "back", "at": [22500, 100000], "diameter": 35000, "depth": 12500}]},
        {"sku": "SYN_CAM", "kind": "connector", "name": "Cam and dowel", "status": "reference",
         "params": {"type": "cam_dowel", "cam_diameter": 15000, "cam_depth": 12500, "cam_setback": 34000}},
    ]
    return cat


def test_good_catalogue_loads_and_is_pinned_by_digest():
    a = catalog.load(good())
    b = catalog.load(json.loads(json.dumps(good())))
    assert a["digest"] == b["digest"] and len(a["digest"]) == 64
    assert catalog.stock_sizes(a, "SYN_WHITE_18", 18000) == [[2745000, 1220000], [2440000, 1220000]]
    assert catalog.stock_sizes(a, "SYN_WHITE_18", 16000) == [] and catalog.stock_sizes(a, "NOPE", 18000) == []
    assert catalog.confirms_thickness(a, "SYN_WHITE_18", 18000)
    assert not catalog.confirms_thickness(a, "SYN_WHITE_18", 19000)
    changed = good()
    changed["materials"][0]["price_per_sheet"] = "130.00"
    assert catalog.load(changed)["digest"] != a["digest"]


def _break(path, value=None, delete=False):
    cat = good()
    target = cat
    for key in path[:-1]:
        target = target[key]
    if delete:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return cat


@pytest.mark.parametrize("cat, message", [
    (_break(["colour"], "x"), "unknown field"),
    (_break(["schema"], "other"), "schema"),
    (_break(["materials", 0, "thickness"], -18000), "thickness"),
    (_break(["materials", 0, "thickness"], 18.0), "thickness must be int"),
    (_break(["materials", 0, "grain_axis"], "diagonal"), "grain_axis"),
    (_break(["materials", 0, "sheets"], []), "at least one sheet"),
    (_break(["materials", 0, "sheets"], [{"width": 2440000}]), "sheet size"),
    (_break(["materials", 0, "price_per_sheet"], "cheap"), "decimal"),
    (_break(["materials", 0, "price_per_sheet"], "-1"), "non-negative"),
    (_break(["materials", 0, "currency"], None, delete=True), "currency"),
    (_break(["materials", 0, "status"], "approved-ish"), "status"),
    (_break(["materials", 0, "density"], 650), "unknown field"),
    (_break(["materials", 0, "name"], None, delete=True), "missing field"),
    (_break(["edge_bands", 0, "class"], "medium"), "thick or thin"),
    (_break(["hardware", 0, "kind"], "rocket"), "unknown kind"),
    (_break(["hardware", 0, "params", "cup_colour"], 1), "unknown hinge parameter"),
    (_break(["hardware", 0, "params", "door_thickness_min"], 25000), "reversed"),
    (_break(["hardware", 0, "params", "overlay"], "double"), "overlay"),
    (_break(["hardware", 0, "drilling", 0, "face"], "top"), "unknown face"),
    (_break(["hardware", 1, "params", "type"], "glue"), "connector type"),
    (_break(["status"], "approved"), "approved entries only"),
    (_break(["parent_version"], 1), "Parent version"),
])
def test_catalogue_negative_cases(cat, message):
    with pytest.raises(DesignError, match=message):
        catalog.load(cat)


def test_duplicate_ids_are_refused():
    cat = good()
    cat["materials"].append(deepcopy(cat["materials"][0]))
    with pytest.raises(DesignError, match="duplicate"):
        catalog.load(cat)


# ---------- remnants ---------------------------------------------------------------------------------------------

def test_remnant_lifecycle_and_history(tmp_path):
    store = tmp_path / "remnants.sqlite"
    remnants.add(store, "R1", "SYN_WHITE_18", 18000, 1200000, 600000, origin="job A sheet 1")
    remnants.add(store, "R2", "SYN_WHITE_18", 18000, 500000, 400000, origin="job A sheet 2")
    remnants.add(store, "R3", "SYN_OAK_18", 18000, 900000, 400000, "x", origin="import")
    assert [r["remnant_id"] for r in remnants.available(store, "SYN_WHITE_18", 18000)] == ["R2", "R1"]
    with pytest.raises(DesignError, match="already exists"):
        remnants.add(store, "R1", "SYN_WHITE_18", 18000, 10, 10, origin="dup")
    remnants.reserve(store, ["R1"], "rev-1")
    with pytest.raises(DesignError, match="reserved by rev-1"):
        remnants.reserve(store, ["R2", "R1"], "rev-2")          # all or nothing:
    assert remnants.get(store, "R2")["state"] == "available"   # R2 was not taken
    with pytest.raises(DesignError, match="reserved by rev-1"):
        remnants.consume(store, ["R1"], "rev-2")
    remnants.consume(store, ["R1"], "rev-1")
    assert remnants.get(store, "R1")["state"] == "consumed"
    with pytest.raises(DesignError, match="consumed"):
        remnants.release(store, ["R1"], "rev-1")
    assert [e["event"] for e in remnants.history(store, "R1")] == ["added", "reserved", "consumed"]
    for bad in (dict(width=0), dict(grain_axis="z")):
        args = {"width": 100, "grain_axis": "none", **bad}
        with pytest.raises(DesignError):
            remnants.add(store, "RX", "SYN_WHITE_18", 18000, args["width"], 100, args["grain_axis"], origin="t")


def test_concurrent_reservations_have_one_winner(tmp_path):
    store = tmp_path / "remnants.sqlite"
    remnants.add(store, "R1", "SYN_WHITE_18", 18000, 1200000, 600000, origin="job")

    def take(holder):
        try:
            remnants.reserve(store, ["R1"], holder)
            return holder
        except DesignError:
            return None

    with ThreadPoolExecutor(8) as pool:
        winners = [w for w in pool.map(take, [f"rev-{i}" for i in range(16)]) if w]
    assert len(winners) == 1 and remnants.get(store, "R1")["holder"] == winners[0]
    assert sum(e["event"] == "reserved" for e in remnants.history(store)) == 1


# ---------- 云熙 importer ----------------------------------------------------------------------------------------

RAW_XML = """<?xml version="1.0"?>
<RawMaterials xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Data>
    <RawMaterial><Code>001</Code><Name>竖排</Name><Length>1220</Length><Width>2440</Width><Thickness>18</Thickness>
      <Color>暖白</Color><Inventory>40</Inventory><Note>暖白颗粒板</Note><Supplier>SYN</Supplier></RawMaterial>
    <RawMaterial><Code>001</Code><Name>竖排</Name><Length>1220</Length><Width>2745</Width><Thickness>18</Thickness>
      <Inventory>5</Inventory><Note>暖白颗粒板</Note></RawMaterial>
    <RawMaterial><Code>002</Code><Name>竖排</Name><Length>1220</Length><Width>2440</Width><Thickness>5.5</Thickness>
      <Note>背板</Note></RawMaterial>
    <RawMaterial><Code></Code><Length>1220</Length><Width>2440</Width><Thickness>18</Thickness></RawMaterial>
  </Data>
</RawMaterials>"""

LEFTOVER_XML = """<?xml version="1.0"?>
<LeftoverMaterials xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><Data>
  <LeftoverMaterial><Code>001</Code><Name>暖白</Name><Length>300</Length><Width>800</Width><Thickness>18</Thickness>
    <Inventory>3</Inventory></LeftoverMaterial>
</Data></LeftoverMaterials>"""

CUT_XML = """<?xml version="1.0"?>
<CutSetting xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Origin>LeftBottom</Origin><isCCW>true</isCCW><SafeHeight>10</SafeHeight><DepthOffset>-0.1</DepthOffset>
  <bSlope>true</bSlope><SlopeDistance>50</SlopeDistance><T_StartCode>M6T1
G43 H1
M3 S18000</T_StartCode><TopNCFormat>GB2312</TopNCFormat><SomethingNew>42</SomethingNew>
</CutSetting>"""

TOOLS_XML = """<?xml version="1.0"?>
<ToolSetting xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><Settings>
  <item><key><string>T1(切割)</string></key><value><OneToolSetting><T_R>6</T_R><bCutterShape>true</bCutterShape>
    <bTopDrill>false</bTopDrill><T_XYSpeed>10000</T_XYSpeed><T_ZSpeed>3000</T_ZSpeed><T_StartCode>M6T1</T_StartCode>
    <T_Depth>-10</T_Depth></OneToolSetting></value></item>
  <item><key><string>T2</string></key><value><OneToolSetting><T_R>2.5</T_R><bTopDrill>true</bTopDrill>
    </OneToolSetting></value></item>
</Settings></ToolSetting>"""

NEST_XML = """<?xml version="1.0"?>
<AlgorithmSetting><BorderSpace>3</BorderSpace><NEST_SPACE>0</NEST_SPACE><CanRotate>true</CanRotate>
<SmallWidth>200</SmallWidth><SmallHeight>100</SmallHeight><LONG_SIDE_PRIORITY xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:nil="true" /></AlgorithmSetting>"""

DRILL_XML = """<?xml version="1.0"?>
<GangDrillSetting xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Setting><T_Depth>-10</T_Depth><T_GroupStartCode>M100</T_GroupStartCode><T_GroupEndCode>M600</T_GroupEndCode></Setting>
  <DrillList>
    <Drill><RelativePos>左上角</RelativePos><X>0</X><Y>0</Y><D>15</D><Number>18</Number><IsOrigin>true</IsOrigin></Drill>
    <Drill><RelativePos>左上角</RelativePos><X>32</X><Y>0</Y><D>8</D><Number>17</Number><IsOrigin>false</IsOrigin></Drill>
    <Drill><X xsi:nil="true" /><D xsi:nil="true" /><Number xsi:nil="true" /></Drill>
  </DrillList>
</GangDrillSetting>"""

LABEL_XML = """<?xml version="1.0"?>
<PrintLabelSetting><CellWidth>60</CellWidth><CellHeight>40</CellHeight><OutputOrder>true</OutputOrder>
<OutputFengbian>true</OutputFengbian><OutputCustomer>false</OutputCustomer><OutputBarcode2>true</OutputBarcode2>
</PrintLabelSetting>"""

HINGE_JSON = [{"ID": "39137155", "TypeNo": "1234652", "Name": "铰链", "HoleDiameter": 35.0, "HoleDepth": 12.5,
               "CupDistance": 22.5, "Brand": "SYN", "Price": 10.0, "Inventory": 10}]
RAW_JSON = [{"ID": "30006566", "MaterialName": "颗粒板", "Length": 2440.0, "Width": 1220.0, "Thickness": 18.0,
             "Inventory": 100, "Note": "暖白18颗粒板", "Price": 120.0}]


def _source(tmp_path):
    src = tmp_path / "src"
    (src / "BangDrill").mkdir(parents=True)
    (src / "RawMaterials.xml").write_bytes(RAW_XML.encode("gb18030"))          # legacy GBK file
    (src / "LeftoverMaterials.xml").write_text(LEFTOVER_XML, encoding="utf-8")
    (src / "CutSettings.xml").write_bytes(b"\xef\xbb\xbf" + CUT_XML.encode("utf-8"))  # BOM
    (src / "ToolSettings.xml").write_text(TOOLS_XML, encoding="utf-16")
    (src / "Settings.xml").write_text(NEST_XML, encoding="utf-8")
    (src / "BangDrill" / "排钻刀具1.gtxml").write_text(DRILL_XML, encoding="utf-8")
    (src / "PrintLabelSettings.xml").write_text(LABEL_XML, encoding="utf-8")
    (src / "Hinge.json").write_text(json.dumps(HINGE_JSON, ensure_ascii=False), encoding="utf-8")
    (src / "RawMaterials.json").write_text(json.dumps(RAW_JSON, ensure_ascii=False), encoding="utf-8")
    return src


def test_importer_maps_values_and_keeps_every_source_value(tmp_path):
    out = import_folder(_source(tmp_path))
    cat = out["catalog.json"]
    assert cat["status"] == "reference" and all(m["status"] == "reference" for m in cat["materials"])
    by_id = {m["id"]: m for m in cat["materials"]}
    assert by_id["YX_001"]["sheets"] == [{"width": 2440000, "height": 1220000}, {"width": 2745000, "height": 1220000}]
    assert (by_id["YX_001"]["thickness"], by_id["YX_001"]["name"], by_id["YX_001"]["decor"]) == (18000, "暖白颗粒板", "暖白")
    assert by_id["YX_002"]["thickness"] == 5500
    assert by_id["YX_30006566"]["price_per_sheet"] == "120.00" and by_id["YX_30006566"]["currency"] == "CNY"
    raw = out["catalog-source-values.json"]["materials"]["YX_001"]
    assert raw["Supplier"] == "SYN"                                     # unmapped source key kept verbatim
    hinge = cat["hardware"][0]
    assert hinge["params"] == {"cup_diameter": 35000, "cup_depth": 12500, "cup_edge_distance": 22500}
    router = out["machine-profile.json"]["router"]
    assert router["safe_height"] == 10000 and router["cut_through_offset"] == -100 and router["ramp_length"] == 50000
    assert router["program_start_code"] == "M6T1\nG43 H1\nM3 S18000" and router["file_encoding"] == "GB2312"
    assert out["machine-profile.json"]["source_values"]["CutSettings.xml"]["SomethingNew"] == "42"
    tools = out["machine-profile.json"]["tools"]
    assert [(t["number"], t["diameter"]) for t in tools] == [(1, 12000), (2, 5000)]
    assert tools[0]["uses"] == ["bCutterShape"] and tools[0]["depth"] == -10000
    nest = out["nesting-profile.json"]
    assert (nest["trim"], nest["part_spacing"], nest["allow_rotation"], nest["small_part_width"]) == (3000, 0, True, 200000)
    assert nest["source_values"]["Settings.xml"]["LONG_SIDE_PRIORITY"] is None
    head = out["drill-heads.json"]["heads"][0]
    assert head["name"] == "排钻刀具1" and [s["number"] for s in head["spindles"]] == [18, 17]
    assert head["spindles"][1] == {"number": 17, "x": 32000, "y": 0, "diameter": 8000, "reference_corner": "左上角",
                                   "is_origin": False, "depth": None}
    label = out["label-profiles.json"]["labels"][0]
    assert (label["cell_width"], label["cell_height"], label["fields"], label["barcode_2d"]) == (
        60000, 40000, ["Barcode2", "Fengbian", "Order"], True)
    remnant = out["remnants.json"]["remnants"][0]
    assert (remnant["material"], remnant["width"], remnant["height"], remnant["quantity"]) == ("YX_001", 800000, 300000, 3)
    report = out["import-report.json"]
    assert any("grain" in a["assumption"] for a in report["assumptions"])
    assert any("skipped" in w["warning"] for w in report["warnings"])        # the row with no code


def test_importer_refuses_entity_tricks_and_is_deterministic(tmp_path):
    src = _source(tmp_path)
    a = import_folder(src)
    assert json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(import_folder(src), sort_keys=True,
                                                                           ensure_ascii=False)
    (src / "Settings.xml").write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>',
                                      encoding="utf-8")
    with pytest.raises(DesignError, match="DTD"):
        import_folder(src)


def test_cli_writes_reference_profiles(tmp_path, capsys):
    assert main([str(_source(tmp_path)), str(tmp_path / "out")]) == 0
    assert "materials" in capsys.readouterr().out
    written = {p.name for p in (tmp_path / "out").iterdir()}
    assert {"catalog.json", "machine-profile.json", "nesting-profile.json", "drill-heads.json", "remnants.json",
            "label-profiles.json", "import-report.json"} <= written
    catalog.load({k: v for k, v in json.loads((tmp_path / "out" / "catalog.json").read_text(encoding="utf-8")).items()
                  if k != "digest"})


def test_um_of_rounds_half_even_and_rejects_text():
    assert (um_of("12.7"), um_of("0.0005"), um_of("0.0015"), um_of("abc"), um_of("")) == (12700, 0, 2, None, None)
