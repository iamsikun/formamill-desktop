"""Read a saved Blender scene and compare its actual objects to the furniture BOM."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

bom = Path(sys.argv[sys.argv.index("--") + 1])
p = json.loads(bom.read_text())
rows = {row["part_id"]: row for row in p["parts"] if row["classification"] in ("make", "purchased")}
boards = [obj for obj in bpy.data.objects if obj.get("part_id")]
assert {obj["part_id"] for obj in boards} == set(rows) and len(boards) == len(rows)
max_error_mm = 0.0
for obj in boards:
    row = rows[obj["part_id"]]
    xyz = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    for i, (start, *axes) in enumerate(zip(row["origin"], *row["axes"])):
        terms = [dim * axis for dim, axis in zip(row["finished"], axes)]
        expected = [start + sum(min(0, term) for term in terms), start + sum(max(0, term) for term in terms)]
        actual = [min(pt[i] for pt in xyz) * 1e6, max(pt[i] for pt in xyz) * 1e6]
        max_error_mm = max(max_error_mm, max(abs(a - b) for a, b in zip(actual, expected)) / 1000)
    material = obj.data.materials[0]
    assert material.name == f"{row['material']}.{row['grain']}"
    assert material.use_nodes
    if row["material"] in {"REF_OAK_18", "REF_STONE_20"}:
        assert any(node.type == "TEX_NOISE" for node in material.node_tree.nodes)
assert max_error_mm <= .1
assert not bpy.data.images or all(not image.filepath for image in bpy.data.images)
out = Path(bpy.data.filepath).parent / "scene-readback.json"
out.write_text(json.dumps({"revision": p["revision"], "board_objects": len(boards),
                            "max_bounds_error_mm": max_error_mm, "external_texture_files": 0}, indent=2)+"\n")
