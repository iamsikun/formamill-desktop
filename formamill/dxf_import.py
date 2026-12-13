"""Import one planar DXF panel for review. Internal loops require an explicit depth policy."""
import argparse
from collections import defaultdict
from hashlib import sha256
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import ezdxf

from . import geometry
from .domain import DesignError, add, compile_project, definition, encode, project, um


def _loops(doc, scale):
    edges = []
    incident = defaultdict(list)

    def point(v):
        if abs(v.z * scale) > 0.001 or not all(math.isfinite(x) and abs(x * scale) <= 1e9 for x in v):
            raise DesignError("Expected finite XY geometry at Z=0.")
        return round(v.x * scale), round(v.y * scale)

    def edge(a, b, mid=()):
        if len(edges) >= 1000 or a == b:
            raise DesignError("Too many segments or zero-length segment.")
        for p in (a, b):
            incident[p].append(len(edges))
        edges.append((a, b, mid, depth))

    def read(e):
        kind = e.dxftype()
        if e.dxf.layer.startswith("FM_") and e.dxf.layer not in ("FM_FINISHED_OUTLINE", "FM_CUTOUT"):
            raise DesignError("This drawing contains FormaMill operations. Open its project instead.")
        if e.dxf.get("invisible", 0) or e.dxf.get("extrusion", (0, 0, 1)) != (0, 0, 1):
            raise DesignError("Hidden, extruded or tilted entities cannot be imported.")
        if kind == "LINE":
            edge(point(e.dxf.start), point(e.dxf.end))
        elif kind in ("ARC", "CIRCLE"):
            if not 0 < e.dxf.radius * scale <= 1e8:
                raise DesignError("Invalid radius.")
            if kind == "CIRCLE":
                pts = list(map(point, e.vertices(range(0, 361, 45))))
                for i in range(0, 8, 2):
                    edge(pts[i], pts[i+2], pts[i+1])
            else:
                a, m, b = map(point, e.vertices(e.angles(3)))
                edge(a, b, m)
        elif kind == "LWPOLYLINE":
            if e.has_width or len(e) < 2 or len(e) > 1000:
                raise DesignError("Expected an unweighted polyline with 2–1000 vertices.")
            for item in e.virtual_entities():
                read(item)
        else:
            raise DesignError(f"Unsupported DXF entity {kind}. Supply only one panel's contours.")

    for entity in doc.modelspace():
        layer = doc.layers.get(entity.dxf.layer)
        if layer.is_off() or layer.is_frozen():
            raise DesignError("Remove hidden layers before importing.")
        depth = round(getattr(entity.dxf, "thickness", 0) * scale)
        read(entity)
    if not edges or any(len(ids) != 2 for ids in incident.values()):
        raise DesignError("Contours must close without gaps, branches or shared vertices.")
    unused = set(range(len(edges)))
    loops = []
    count = 0
    while unused:
        start = p = edges[min(unused)][0]
        path, depths = [], set()
        while True:
            i = next(idx for idx in incident[p] if idx in unused)
            unused.remove(i)
            a, b, mid, d = edges[i]
            depths.add(d)
            path.append([*p, *mid])
            p = b if a == p else a
            if p == start:
                break
        count += len(geometry.tessellate(path, True))
        if count > 2000:
            raise DesignError("DXF too complex for single-panel review.")
        if len(depths) != 1:
            raise DesignError("A single contour has mixed DXF thickness values.")
        loops.append((path, depths.pop()))
    return loops


def panel_project(source, thickness, *, unitless_mm=False, through=False, signed=False):
    source = Path(source)
    with source.open("rb") as f:
        data = f.read(8_000_001)
    if len(data) > 8_000_000:
        raise DesignError("DXF exceeds 8 MB.")
    # Parse the exact bounded bytes whose hash will appear in the review project.
    with TemporaryDirectory(prefix="formamill-dxf-") as folder:
        snapshot = Path(folder) / "panel.dxf"
        snapshot.write_bytes(data)
        doc = ezdxf.readfile(snapshot)
    if doc.units == 0 and not unitless_mm:
        raise DesignError("DXF has no units. Confirm millimetres before importing.")
    scale = {0: 1000, 1: 25400, 4: 1000, 5: 10000, 6: 1000000}.get(doc.units)
    if not scale:
        raise DesignError("Expected mm, cm, metres or inches.")
    loops = _loops(doc, scale)
    if signed and through:
        raise DesignError("Choose one depth interpretation.")
    if any(d for _, d in loops) and not signed:
        raise DesignError("Nonzero DXF thickness. Confirm signed depths before importing.")
    if len(loops) > 1 and not (through or signed):
        raise DesignError("Confirm all internal contours are through cut-outs. Blind holes and grooves are unsupported.")

    def area(path):
        x, y, u, v = geometry.bbox(path, True)
        return (u-x)*(v-y)

    loops.sort(key=lambda item: area(item[0]), reverse=True)
    outer, outer_depth = loops[0]
    t = um(thickness)
    if signed and abs(outer_depth) != t:
        raise DesignError("Signed outer contour depth must match the entered thickness.")
    x, y, u, v = geometry.bbox(outer, True)
    for path, _ in loops:
        for vertex in path:
            for i in range(len(vertex)):
                vertex[i] -= (x, y)[i % 2]
    cuts, ops = [], []
    for i, (path, depth) in enumerate(loops[1:]):
        if through or abs(depth) == t:
            cuts.append(path)
        elif 0 < abs(depth) < t:
            ops.append({"id": f"p{i+1}", "type": "pocket", "path": path, "depth": abs(depth),
                        "face": "front" if depth < 0 else "back", "source": "DXF signed depth (proposed)"})
        else:
            raise DesignError("Missing or excessive internal depth.")
    digest = sha256(data).hexdigest()
    p = project("DXF_" + digest[:16], source.stem)
    p["source_refs"].append({"file": source.name, "sha256": digest, "units": doc.units,
                             "origin_um": [x, y], "scale_um": scale, "through_cutouts": len(cuts),
                             "contour_depths_um": [d for _, d in loops]})
    if t <= 0:
        raise DesignError("Thickness must be positive.")
    add(p, "panel", definition("panel", (u-x)/1000, (v-y)/1000, thickness, thickness=thickness,
        material="DXF_UNCONFIRMED", board_outlines={"board": {"path": outer, "cutouts": cuts}},
        operations={"board": ops},
        source={"method": "DXF contours", "status": "proposed"}))
    p["manufacturing_scope"] = []
    compiled = compile_project(p)
    errors = {err for op in compiled["operations"] for err in op["validation_errors"]}
    if errors:
        raise DesignError("Invalid DXF operations: " + ", ".join(sorted(errors)))
    return p


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--thickness", required=True, help="finished thickness in mm")
    parser.add_argument("--unitless-mm", action="store_true")
    parser.add_argument("--through", action="store_true")
    parser.add_argument("--signed", action="store_true", help="negative depth = front, positive = back")
    args = parser.parse_args()
    try:
        p = panel_project(args.source, args.thickness, unitless_mm=args.unitless_mm, through=args.through,
                          signed=args.signed)
        if args.output.suffix.lower() == ".fmill":
            from .storage import save
            save(args.output, p, expected_revision=None)
        elif args.output.suffix.lower() == ".json":
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(encode(p))
        else:
            parser.error("Choose a new .fmill or .json file.")
    except (ValueError, OverflowError, OSError, ezdxf.DXFError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
