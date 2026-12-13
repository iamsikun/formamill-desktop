"""Create an unscoped panel layout from explicitly selected SketchUp cuboids."""
from pathlib import Path

from .domain import DesignError, add, compile_project, definition, project


def review_project(scan, selections):
    """selections maps each source instance path to its chosen local thickness axis (0..2)."""
    if not selections:
        raise DesignError("Select at least one cuboid.")
    rows = {r["path"]: r for r in scan["candidates"]}
    if len(rows) != len(scan["candidates"]) or not selections.keys() <= rows.keys():
        raise DesignError("Unknown or duplicate SketchUp instance path.")
    p = project("SKP_" + scan["sha256"][:16], Path(scan["source"]).stem)
    p["manufacturing_scope"] = []
    source = {"file": scan["source"], "sha256": scan["sha256"], "panels": {}}
    p["source_refs"].append(source)
    x = y = row_height = 0
    for index, (path, axis) in enumerate(selections.items(), 1):
        item = rows[path]
        if type(axis) is not int or axis not in range(3):
            raise DesignError("Select the thickness axis for every panel.")
        dims = item["axes_um"]
        w, h = [value for i, value in enumerate(dims) if i != axis]
        t = dims[axis]
        if x and x + w > 12000000:
            x, y, row_height = 0, y + row_height + 50000, 0
        iid = f"panel_{index:04}"
        source["panels"][iid] = {**item, "thickness_axis": "XYZ"[axis]}
        d = definition("panel", w/1000, h/1000, t/1000, thickness=t/1000,
                       material="SKP_UNCONFIRMED", source={"method": "SKP box review", "status": "proposed"})
        add(p, iid, d, origin=(x/1000, y/1000, 0), mirror=item["mirrored"])
        x += w + 50000
        row_height = max(row_height, h)
    compile_project(p)
    return p
