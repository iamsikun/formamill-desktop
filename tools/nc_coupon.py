"""Build a fixed two-panel offline NC test. No machine postprocessor or live tool settings."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from formamill.domain import add, compile_project, definition, encode, placement, project
from formamill.nc_review import parse, summary

# Independent drawing dimensions in mm. Back coordinates here are viewed from the flipped face.
EXPECTED = {
    "left-front": [(35, 60, 11), (160, 45, 18)],
    "right-front": [(205, 60, 11), (80, 45, 18)],
    "left-back": [(188, 110, 6), (62, 88, 9)],
    "right-back": [(52, 110, 6), (178, 88, 9)],
}


def order():
    p = project("SYN_NC_01", "Offline review - mirror pair")
    ops = []
    for i, (face, x, y, depth) in enumerate([
        ("front",35,60,11), ("front",160,45,18), ("back",52,110,6), ("back",178,88,9)
    ], 1):
        ops.append({"id": f"h{i}", "type": "through_hole" if depth == 18 else "blind_hole",
                    "at": [x*1000,y*1000], "size": [5000], "face": face,
                    "depth": depth*1000, "source": "Synthetic review drawing"})
    add(p, "left", definition("panel", 240, 150, 18, operations={"board":ops}))
    p["instances"]["right"] = placement("left", (280,0,0), mirror=True)
    p["manufacturing_scope"] = ["left", "right"]
    return p


def trace(bom, part, face):
    key = part["module_id"] + "-" + face
    lines = ["%", "(FORMAMILL SIMULATION ONLY - NEVER RUN ON EQUIPMENT)",
             f"({key} REV {bom['revision']})", "(VIRTUAL DIA 5 MM - NO MACHINE PARAMETERS)",
             "G21 G90 G17", "G00 Z10.000"]
    for op in bom["operations"]:
        if op["part_id"] != part["part_id"] or op["face"] != face:
            continue
        if op["validation_errors"] or op["type"] not in ("blind_hole", "through_hole") or op["size"] != [5000]:
            raise ValueError("Fixture accepts only validated 5 mm holes")
        x, y = op["at"]
        if face == "back":
            x = part["finished"][0] - x
        lines.extend([f"({op['operation_id']})", f"G00 X{x/1000:.3f} Y{y/1000:.3f}",
                      f"G01 Z{-op['depth']/1000:.3f}", "G00 Z10.000"])
    return "\r\n".join(lines + ["M30", "%", ""])


def verify_trace(key, text):
    # The coupon deliberately omits machine settings. Do not accept an unrelated
    # program with the same coordinates but added spindle, feed or tool words.
    import re
    lines = [s.strip() for s in text.splitlines() if s.strip() and not s.strip().startswith("(")]
    if (lines[:2] != ["%", "G21 G90 G17"] or lines[-2:] != ["M30", "%"] or
            any(not re.fullmatch(r"G0[01](?: [XYZ]-?\d+\.\d{3})+", s) for s in lines[2:-2])):
        raise ValueError("Changed simulation envelope or unexpected machine settings")
    moves = parse(text)
    expected = [(0, (None,None,10000))]
    for x, y, depth in EXPECTED[key]:
        for mode, z in [(0,10), (1,-depth), (0,10)]:
            expected.append((mode, (1000*x,1000*y,1000*z)))
    if [(m.mode, m.xyz) for m in moves] != expected:
        raise ValueError(f"Motion mismatch for {key}")
    return summary(moves)


def build(destination):
    from formamill.dxf_exchange import export
    from formamill.job import build as build_job
    from formamill.storage import save
    from tools.verify_job import verify
    p = order()
    bom = compile_project(p)
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError("Choose a new output directory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        root = Path(temp) / "order"
        root.mkdir()
        save(root/"mirror.fmill", p, expected_revision=None)
        (root/"project.json").write_text(encode(p), encoding="utf-8")
        build_job(p, root/"job.zip")
        report = verify(root/"job.zip")
        if report["operations"] != 8 or report["unresolved_operations"] or report["labels_decoded"] != 2:
            raise ValueError("Unexpected job readback")
        export(p, root/"panels-dxf.zip")
        report["programs"] = {}
        report["machine_ready"] = report["production_eligible"] = False
        for part in bom["parts"]:
            for face in ("front", "back"):
                key = part["module_id"] + "-" + face
                text = trace(bom, part, face)
                path = root / (key + ".nc.txt")
                path.write_bytes(text.encode("ascii"))
                report["programs"][key] = dict(verify_trace(key, path.read_text(encoding="ascii")),
                    sha256=sha256(path.read_bytes()).hexdigest(), virtual_diameter_mm=5,
                    expected_xyz_depth_mm=EXPECTED[key])
        (root/"readback.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        (root/"README.txt").write_text(
            "SIMULATION ONLY / 仅供离线仿真，禁止上机。\n"
            "Two 240 x 150 x 18 mm mirrored panels. Virtual diameter 5 mm. Each file starts in its own face frame.\n"
            "XY origin lower left, surface Z=0. Back frame X = 240 - front X. No spindle, feeds or machine setup.\n"
            "孔位以每一面左下角为原点，背面沿 Y 轴翻板。每个文件只模拟一块板的一面。\n"
            "No outer profile or sheet nesting toolpath. No machine compatibility or production approval.\n",
            encoding="utf-8-sig")
        root.rename(destination)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(build(args.destination)["revision"])
