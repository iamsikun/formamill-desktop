"""Cross-check linear NC samples using FreeCAD's independent Path and Part kernels."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import FreeCAD as App
import Path as CAM

from formamill.domain import compile_project
from formamill.freecad_host import solid
from formamill.nc_review import parse, summary

REV = "e84665f2fa9d1151f03282ac7e01320bc65e015b"
PUBLIC = {
    "bear": "43e8321cb74ffffa96564b2e85230d779d9b02de17bbdad233f7a19df1508940",
    "scorpion": "237ab729c95c191687489ed9228ded17d5fb912dc85802d9233dc6970fd886ba",
    "slant_test": "c7168c4d73b3617d804611ab5a896f65e1e5124fd8f7df0a256399f89e9b03cc",
}


def compare(text, public):
    moves = parse(text, assume_absolute=public)
    expanded = []
    previous = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("%", "(")):
            continue
        if match := re.match(r"^G0?[01](?![0-9])", line):
            previous = match[0]
        elif line.startswith(("X","Y","Z")):
            line = previous + " " + line
        expanded.append(line)
    path = CAM.Path("\n".join(expanded))
    actual = []
    pos = [None]*3
    for cmd in path.Commands:
        if cmd.Name not in ("G0","G1","G00","G01"):
            continue
        for i, axis in enumerate("XYZ"):
            if axis in cmd.Parameters:
                pos[i] = round(cmd.Parameters[axis]*1000)
        actual.append((int(cmd.Name[1:]), tuple(pos)))
    if actual != [(m.mode,m.xyz) for m in moves]:
        raise ValueError(f"FreeCAD path mismatch: {len(actual)} vs {len(moves)} positions")
    return dict(summary(moves), freecad_positions=len(actual), raw_freecad_commands=len(CAM.Path(text).Commands),
                sha256=sha256(text.encode("ascii")).hexdigest(), assumed_absolute=public)


def geometry(root):
    p = json.loads((root/"mirror/project.json").read_bytes())
    bom = compile_project(p)
    result = {}
    for row in bom["parts"]:
        ops = [op for op in bom["operations"] if op["part_id"]==row["part_id"]]
        shape = solid(row, ops)
        if not math.isclose(shape.Volume,240*150*18-math.pi*2.5**2*(11+18+6+9),abs_tol=0.001):
            raise ValueError("Unexpected volume")
        x0 = row["origin"][0]/1000
        for face in ("front", "back"):
            key = row["module_id"]+"-"+face
            hits = 0
            for move in parse((root/"mirror"/(key+".nc.txt")).read_text(encoding="ascii")):
                if move.mode != 1:
                    continue
                x,y,z = (v/1000 for v in move.xyz)
                if face == "back":
                    x = 240-x

                def material(dx,dy,depth):
                    pt = App.Vector(x0+x+dx,y+dy,18-depth if face=="front" else depth)
                    return shape.isInside(pt,1e-7,False)

                if material(0,0,-z-0.01) or (-z<18 and not material(0,0,-z+0.01)):
                    raise ValueError(key+" hole depth mismatch")
                for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    if material(2.49*dx,2.49*dy,1) or not material(2.51*dx,2.51*dy,1):
                        raise ValueError(key+" virtual diameter mismatch")
                hits+=1
            if hits != 2:
                raise ValueError("Unexpected hole count")
            result[key] = hits
    return result


def main(root):
    from tools.nc_coupon import EXPECTED, verify_trace
    report = {"machine_ready":False, "freecad":App.Version()[:3], "public":{}, "synthetic":{}}
    for name, digest in PUBLIC.items():
        raw = (root/(name+".nc.txt")).read_bytes()
        if sha256(raw).hexdigest()!=digest:
            raise ValueError("Unexpected sample hash: "+name)
        report["public"][name] = dict(compare(raw.decode("ascii"), True),
            source=f"https://github.com/CauldronDevelopmentLLC/CAMotics/blob/{REV}/examples/{name}/{name}.nc")
    for key in EXPECTED:
        file = root/"mirror"/(key+".nc.txt")
        text = file.read_bytes().decode("ascii")
        verify_trace(key, text)
        report["synthetic"][file.name] = compare(text, False)
    report["solid_holes_checked"] = geometry(root)
    (root/"cross-check.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(report["solid_holes_checked"])


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    main(parser.parse_args().root)
