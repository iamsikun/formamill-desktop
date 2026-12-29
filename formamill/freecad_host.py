"""Native FreeCAD board solids and a transaction-bound FormaMill document."""
from __future__ import annotations

import json
from zipfile import BadZipFile, ZipFile

import FreeCAD as App
import Part

from .domain import compile_project, digest, encode
from .geometry import segments, tessellate

ROOT = "FormaMillProject"
COLORS = {"REF_WHITE_18": (0.85, 0.84, 0.81), "REF_OAK_18": (0.58, 0.38, 0.22),
          "REF_DARK_18": (0.20, 0.19, 0.18), "REF_BLUE_18": (0.46, 0.65, 0.74),
          "REF_GLASS_6": (0.48, 0.60, 0.66), "REF_STONE_20": (0.64, 0.62, 0.59),
          "REF_RAIL": (0.70, 0.71, 0.72), "EGGER_W1000_ST9_18": (0.93, 0.93, 0.92), "EGGER_W1200_ST19_18": (0.90, 0.90, 0.87),
          "EGGER_U250_ST9_18": (0.76, 0.68, 0.58), "EGGER_F187_ST9_18": (0.33, 0.32, 0.31),
          "EGGER_H3303_ST10_18": (0.67, 0.50, 0.33)}


def part_point(row, x, y, z):
    return App.Vector(*[(base + x * u + y * v + z * w) / 1000 for base, u, v, w in
                        zip(row["origin"], *row["axes"])])


def _box(row, x, y, z, dx, dy, dz):
    a, b = part_point(row, x, y, z), part_point(row, x + dx, y + dy, z + dz)
    corner = App.Vector(min(a.x, b.x), min(a.y, b.y), min(a.z, b.z))
    return Part.makeBox(abs(a.x - b.x), abs(a.y - b.y), abs(a.z - b.z), corner)


def _prism(row, path, z0, height):
    """Extrude a closed board-local path along +local z from z0 by height (micrometres)."""
    edges = []
    for a, m, b in segments(path, True):
        start, end = part_point(row, *a, z0), part_point(row, *b, z0)
        if m is None:
            edges.append(Part.makeLine(start, end))
        else:
            edges.append(Part.Arc(start, part_point(row, *m, z0), end).toShape())
    return Part.Face(Part.Wire(edges)).extrude(App.Vector(*row["axes"][2]) * (height / 1000))


def _extrude(row, points, z0, height):
    wire = Part.makePolygon([part_point(row, x, y, z0) for x, y in points] + [part_point(row, *points[0], z0)])
    normal = App.Vector(*row["axes"][2]) * (height / 1000)
    return Part.Face(wire).extrude(normal)


def _extended_cutter(row, op):
    """Cutters for edge holes, pockets, milled paths and bending kerfs."""
    length, width, thickness = row["finished"]
    depth = op["depth"]
    front = op["face"] == "front"
    if op["face"] in {"x_min", "x_max", "y_min", "y_max"}:
        (u, v), radius = op["at"], op["size"][0] / 2
        start, inward = {"x_min": ((-1000, u), (1, 0)), "x_max": ((length + 1000, u), (-1, 0)),
                         "y_min": ((u, -1000), (0, 1)), "y_max": ((u, width + 1000), (0, -1))}[op["face"]]
        base = part_point(row, start[0], start[1], v)
        tip = part_point(row, start[0] + inward[0] * 1000, start[1] + inward[1] * 1000, v)
        return Part.makeCylinder(radius / 1000, (depth + 1000) / 1000, base, tip.sub(base))
    z = thickness - depth if front else -1000
    span = depth + 1000
    if op["type"] == "pocket":
        return _prism(row, op["path"], z, span)
    if op["type"] == "kerf_slots":
        cutter = None
        for i in range(op["count"]):
            low = op["start"] + i * op["pitch"]
            box = (_box(row, -1000, low, z, length + 2000, op["width"], span) if op["axis"] == "x"
                   else _box(row, low, -1000, z, op["width"], width + 2000, span))
            cutter = box if cutter is None else cutter.fuse(box)
        return cutter
    points = tessellate(op["path"], op["closed"], 200)
    if op["closed"]:
        points.append(points[0])
    radius = op["tool_diameter"] / 2
    normal = App.Vector(*row["axes"][2])
    cutter = None
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        dx, dy = x1 - x0, y1 - y0
        scale = radius / max((dx * dx + dy * dy) ** 0.5, 1e-9)
        nx, ny = -dy * scale, dx * scale
        piece = _extrude(row, [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], z, span)
        for px, py in ((x0, y0), (x1, y1)):
            piece = piece.fuse(Part.makeCylinder(radius / 1000, span / 1000, part_point(row, px, py, z), normal))
        cutter = piece if cutter is None else cutter.fuse(piece)
    return cutter


def solid(row, operations):
    length, width, thickness = row["finished"]
    if row.get("outline"):
        result = _prism(row, row["outline"]["path"], 0, thickness)
        for cutout in row["outline"].get("cutouts", []):
            result = result.cut(_prism(row, cutout, -1000, thickness + 2000))
    else:
        result = _box(row, 0, 0, 0, length, width, thickness)
    for op in operations:
        if op["validation_errors"]:
            continue
        if op["face"] in {"x_min", "x_max", "y_min", "y_max"} or op["type"] in {"pocket", "mill_path", "kerf_slots"}:
            result = result.cut(_extended_cutter(row, op))
            continue
        x, y = op["at"]
        depth = op["depth"]
        front = op["face"] == "front"
        z = thickness - depth if front else 0
        if op["type"] in {"blind_hole", "through_hole", "round_opening"}:
            normal = App.Vector(*row["axes"][2])
            cutter = Part.makeCylinder(op["size"][0] / 2000, (depth + 2) / 1000,
                                       part_point(row, x, y, z - (0 if front else 2)), normal)
        else:
            cutter = _box(row, x, y, z - (0 if front else 2), *op["size"], depth + 2)
        result = result.cut(cutter)
    if not result.isValid() or result.Volume <= 0:
        raise RuntimeError(f"Invalid solid for {row['part_id']}.")
    return result



def _shape_digest(shape):
    """Canonical CAD measurements survive FCStd BREP reserialization."""
    def values(*numbers):
        return tuple(round(n * 100_000) for n in numbers)

    def center(obj):
        c = obj.CenterOfMass
        return values(c.x, c.y, c.z)

    def box(obj):
        b = obj.BoundBox
        return values(b.XMin, b.YMin, b.ZMin, b.XMax, b.YMax, b.ZMax)

    faces = sorted((type(face.Surface).__name__, values(face.Area), center(face), box(face))
                   for face in shape.Faces)
    edges = sorted((type(edge.Curve).__name__, values(edge.Length), box(edge))
                   for edge in shape.Edges)
    vertices = sorted(values(v.Point.x, v.Point.y, v.Point.z) for v in shape.Vertexes)
    return digest({"volume": values(shape.Volume), "bounds": box(shape),
                   "faces": faces, "edges": edges, "vertices": vertices})


def _property(obj, kind, name, value):
    if name not in obj.PropertiesList:
        obj.addProperty(kind, name, "FormaMill")
    setattr(obj, name, value)
    obj.setEditorMode(name, 1)


def new_document(p):
    doc = App.newDocument()
    try:
        doc.UndoMode = 1
        doc.Label = p["label"]
        apply_project(doc, p, "Create FormaMill project")
    except Exception:
        App.closeDocument(doc.Name)
        raise
    return doc


def render_input(doc):
    """Pass complex verified native solids to the renderer with their cut geometry intact."""
    result = verify_geometry(doc)
    shapes = {obj.PartID: obj.Shape for obj in doc.Objects if "PartID" in obj.PropertiesList}
    ops = {op["operation_id"]: op for op in result["operations"]}
    for row in result["parts"]:
        operations = [ops[key] for key in row["operation_ids"]]
        if any(op["validation_errors"] for op in operations):
            raise ValueError(f"Resolve invalid operations on {row['part_id']} before rendering.")
        if row.get("outline") or any(op["face"] not in ("front", "back") or
                                     op["type"] in ("pocket", "mill_path", "kerf_slots") for op in operations):
            # A copy: FreeCAD keeps the mesh on the shape and then measures the shape by it, so the live board would
            # no longer match its digest and the project would refuse every further edit.
            vertices, faces = shapes[row["part_id"]].copy().tessellate(0.05)
            row["native_mesh_mm"] = {"points": [list(v) for v in vertices], "triangles": faces}
    return result


def read_project(doc):
    root = doc.getObject(ROOT)
    if root is None or "ProjectJSON" not in root.PropertiesList:
        raise ValueError("Open a FormaMill project.")
    doc.UndoMode = 1
    return json.loads(root.ProjectJSON)


def apply_project(doc, p, transaction="Edit furniture", *, marker=None, verify=False):
    compiled = compile_project(p)
    rows = {row["part_id"]: row for row in compiled["parts"]}
    ops = {op["operation_id"]: op for op in compiled["operations"]}
    root = doc.getObject(ROOT)
    previous = {o.PartID: o for o in doc.Objects if "PartID" in o.PropertiesList}
    # Precompute the new shapes before modifying the document.
    payloads = {pid: encode({"part": row, "operations": [ops[oid] for oid in row["operation_ids"]]})
                for pid, row in rows.items()}
    changed = {pid: solid(row, [ops[oid] for oid in row["operation_ids"]]) for pid, row in rows.items()
               if pid not in previous or previous[pid].PartJSON != payloads[pid]
               or previous[pid].Shape.isNull() or previous[pid].ShapeDigest != _shape_digest(previous[pid].Shape)}
    doc.openTransaction(transaction)
    try:
        if root is None:
            root = doc.addObject("App::DocumentObjectGroup", ROOT)
            root.Label = "FormaMill furniture"
        _property(root, "App::PropertyString", "ProjectJSON", encode(p))
        _property(root, "App::PropertyString", "Revision", compiled["revision"])
        _property(root, "App::PropertyBool", "ProductionEligible", False)
        if marker is not None:
            _property(root, "App::PropertyString", "LastAssistantOperation", marker)
        cabinet_objects = {obj.InstanceID: obj for obj in root.Group if "InstanceID" in obj.PropertiesList}
        for pid in previous.keys() - rows.keys():
            doc.removeObject(previous[pid].Name)
        for iid in cabinet_objects.keys() - p["instances"].keys():
            doc.removeObject(cabinet_objects[iid].Name)
        for iid in p["instances"].keys() - cabinet_objects.keys():
            group = doc.addObject("App::DocumentObjectGroup", "Cabinet")
            group.Label = iid
            _property(group, "App::PropertyString", "InstanceID", iid)
            root.addObject(group)
            cabinet_objects[iid] = group
        for pid, row in rows.items():
            obj = previous.get(pid)
            if obj is None:
                obj = doc.addObject("Part::Feature", "Board")
                obj.Label = row["role"]
                cabinet_objects[row["module_id"]].addObject(obj)
                _property(obj, "App::PropertyString", "PartID", pid)
                obj.setEditorMode("Placement", 1)
            if pid in changed:
                obj.Shape = changed[pid]
                _property(obj, "App::PropertyString", "PartJSON", payloads[pid])
                view = obj.ViewObject
                if view is not None:
                    view.ShapeColor = COLORS.get(row["material"], (0.74, 0.70, 0.65))
                    view.LineColor = (0.19, 0.20, 0.22)
                    view.Transparency = 65 if row["material"] == "REF_GLASS_6" else 0
        doc.recompute()
        for obj in doc.Objects:
            if "PartID" in obj.PropertiesList and obj.PartID in changed:
                _property(obj, "App::PropertyString", "ShapeDigest", _shape_digest(obj.Shape))
        if verify:
            verify_geometry(doc)
        doc.commitTransaction()
    except BaseException:
        doc.abortTransaction()
        raise
    return compiled


def verify_geometry(doc):
    """Detect derived shapes changed outside the furniture editor before output."""
    compiled = compile_project(read_project(doc))
    if doc.getObject(ROOT).Revision != compiled["revision"]:
        raise ValueError("The native project revision does not match its stored design.")
    required = {row["part_id"]: row for row in compiled["parts"]}
    ops = {op["operation_id"]: op for op in compiled["operations"]}
    seen = {}
    for obj in doc.Objects:
        if "PartID" not in obj.PropertiesList:
            if "Shape" in obj.PropertiesList and not obj.Shape.isNull():
                raise ValueError(f"Unclassified native geometry: {obj.Label}.")
            continue
        pid = obj.PartID
        if pid in seen or pid not in required:
            raise ValueError(f"Unexpected native board {pid}.")
        row = required[pid]
        payload = encode({"part": row, "operations": [ops[oid] for oid in row["operation_ids"]]})
        if obj.PartJSON != payload:
            raise ValueError(f"Native geometry metadata diverged for {pid}.")
        if obj.Shape.isNull() or obj.ShapeDigest != _shape_digest(obj.Shape):
            raise ValueError(f"Board {pid} was altered outside FormaMill. Rebuild it from the project.")
        seen[pid] = obj
    if set(seen) != set(required):
        raise ValueError("Missing FormaMill boards. Rebuild the derived geometry.")
    return compiled


def reveal_headless_saved(doc):
    """FCStd files written without a GUI have no GuiDocument.xml, so FreeCAD opens every object hidden.

    Make the FormaMill objects visible and coloured again. Files saved from the GUI keep the user's own
    visibility. Returns True when the document was revealed."""
    if doc.getObject(ROOT) is None or not doc.FileName:
        return False
    try:
        with ZipFile(doc.FileName) as archive:
            if "GuiDocument.xml" in archive.namelist():
                return False
    except (OSError, BadZipFile):
        return False
    for obj in doc.Objects:
        obj.Visibility = True
        view = getattr(obj, "ViewObject", None)
        if view is None:
            continue
        view.Visibility = True
        if "PartJSON" in obj.PropertiesList:
            row = json.loads(obj.PartJSON)["part"]
            view.ShapeColor = COLORS.get(row["material"], (0.74, 0.70, 0.65))
            view.LineColor = (0.19, 0.20, 0.22)
            view.Transparency = 65 if row["material"] == "REF_GLASS_6" else 0
    return True
