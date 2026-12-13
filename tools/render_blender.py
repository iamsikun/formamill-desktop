"""Render the frozen FormaMill BOM through Blender/Cycles."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

import bpy
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

COLORS = {
    "REF_WHITE_18": (0.78, 0.76, 0.70), "REF_OAK_18": (0.36, 0.18, 0.086),
    "REF_DARK_18": (0.053, 0.045, 0.039), "REF_BLUE_18": (0.20, 0.39, 0.50),
    "REF_GLASS_6": (0.64, 0.78, 0.83), "REF_STONE_20": (0.39, 0.39, 0.37),
    "REF_DRAWER_12": (0.60, 0.42, 0.24), "REF_DRAWER_BOTTOM_6": (0.48, 0.39, 0.28),
    "Studio plaster": (0.23, 0.27, 0.29), "Studio mineral floor": (0.37, 0.34, 0.30),
}
CORNERS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
FACES = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def checksum(path):
    with path.open("rb") as stream:
        from hashlib import file_digest
        return file_digest(stream, "sha256").hexdigest()


def material(name, *, grain="none"):
    key = f"{name}.{grain}"
    if key in bpy.data.materials:
        return bpy.data.materials[key]
    mat = bpy.data.materials.new(key)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    link = mat.node_tree.links.new
    base = COLORS.get(name, (0.57, 0.55, 0.50))
    principled = nodes.get("Principled BSDF")
    principled.inputs["Base Color"].default_value = (*base, 1)
    principled.inputs["Roughness"].default_value = 0.36 if name != "REF_OAK_18" else 0.48
    if name == "REF_GLASS_6":
        principled.inputs["Transmission Weight"].default_value = 1.0
        principled.inputs["Roughness"].default_value = 0.14
        principled.inputs["IOR"].default_value = 1.46
    if name in {"REF_OAK_18", "REF_STONE_20"}:
        coord = nodes.new("ShaderNodeTexCoord")
        stretch = nodes.new("ShaderNodeVectorMath")
        stretch.operation = "MULTIPLY"
        if name == "REF_STONE_20":
            stretch.inputs[1].default_value = (28, 28, 28)
        elif grain == "y":
            stretch.inputs[1].default_value = (120, 3.5, 20)
        else:
            stretch.inputs[1].default_value = (3.5, 120, 20)
        link(coord.outputs["Object"], stretch.inputs[0])
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 1.0
        noise.inputs["Detail"].default_value = 3.5
        link(stretch.outputs[0], noise.inputs["Vector"])
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.24
        ramp.color_ramp.elements[0].color = (*(x * 0.65 for x in base), 1)
        ramp.color_ramp.elements[1].position = 0.77
        ramp.color_ramp.elements[1].color = (*(x * 1.27 for x in base), 1)
        link(noise.outputs["Fac"], ramp.inputs[0])
        link(ramp.outputs[0], principled.inputs["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.18
        bump.inputs["Distance"].default_value = 0.00014
        link(noise.outputs["Fac"], bump.inputs["Height"])
        link(bump.outputs[0], principled.inputs["Normal"])
    return mat


def mesh_box(name, origin, dimensions):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(k * d for k, d in zip(corner, dimensions)) for corner in CORNERS], [], FACES)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = origin
    return obj


def _board(row, ops):
    from mathutils import Matrix
    length, width, t = [n / 1_000_000 for n in row["finished"]]
    origin = Vector([n / 1_000_000 for n in row["origin"]])
    axes = Matrix(row["axes"]).transposed()
    if any(op["validation_errors"] for op in ops):
        raise ValueError(f"Cannot render invalid operations on {row['part_id']}.")
    if native := row.get("native_mesh_mm"):
        mesh = bpy.data.meshes.new(row["part_id"])
        local = axes.transposed()
        points = [local @ (Vector(v) / 1000 - origin) for v in native["points"]]
        faces = native["triangles"]
        if axes.determinant() < 0:
            faces = [tuple(reversed(face)) for face in faces]
        mesh.from_pydata(points, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(row["part_id"], mesh)
        bpy.context.collection.objects.link(obj)
        obj.matrix_world = Matrix.Translation(origin) @ axes.to_4x4()
        obj.data.materials.append(material(row["material"], grain=row["grain"]))
        obj["part_id"], obj["material_id"] = row["part_id"], row["material"]
        return obj
    if row.get("outline") or any(op["face"] not in ("front", "back") or
                                 op["type"] in ("pocket", "mill_path", "kerf_slots") for op in ops):
        raise ValueError("This board needs a native mesh. Render from the FormaMill desktop.")
    # Keep board-local texture coordinates and a proper rotation. For a
    # mirrored board flip the local X geometry and its operation locations.
    sign = -1 if row["mirrored"] else 1
    obj = mesh_box(row["part_id"], (0, 0, 0), (length, width, t))
    if sign == -1:
        for vertex in obj.data.vertices:
            vertex.co.x -= length
        origin += axes.col[0] * length
        axes.col[0] *= -1
    transform = axes.to_4x4()
    transform.translation = origin
    obj.matrix_world = transform
    obj.data.materials.append(material(row["material"], grain=row["grain"]))
    obj["part_id"] = row["part_id"]
    obj["material_id"] = row["material"]
    for op in ops:
        if op["validation_errors"]:
            raise ValueError(f"Cannot render unvalidated operation: {op['operation_id']}")
        a, b = (n / 1_000_000 for n in op["at"])
        d = op["depth"] / 1_000_000
        clearance = 0.00002
        face_front = op["face"] == "front"
        z = t - d if face_front else -clearance
        if len(op["size"]) == 1:
            bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=op["size"][0] / 2_000_000,
                                                depth=d + clearance, location=(0, 0, 0))
            cut = bpy.context.object
            local = Vector((-a if sign < 0 else a, b, z + (d + clearance) / 2))
        else:
            dx, dy = (n / 1_000_000 for n in op["size"])
            cut = mesh_box("Cutter", (0, 0, 0), (dx, dy, d + clearance))
            local = Vector((-a - dx if sign < 0 else a, b, z))
        cut.matrix_world = transform @ Matrix.Translation(local)
        bpy.context.view_layer.objects.active = obj
        mod = obj.modifiers.new("Joinery cut", "BOOLEAN")
        mod.operation = "DIFFERENCE"
        mod.object = cut
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.data.objects.remove(cut, do_unlink=True)
    bevel = obj.modifiers.new("Board edge radius", "BEVEL")
    bevel.width, bevel.segments = min(t * 0.05, 0.0008), 3
    normal = obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL")
    normal.keep_sharp = True
    return obj


def aim(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def area(name, center, where, power, size, color):
    light = bpy.data.lights.new(name, "AREA")
    light.energy, light.size, light.color = power, size, color
    obj = bpy.data.objects.new(name, light)
    bpy.context.collection.objects.link(obj)
    obj.location = where
    aim(obj, center)


def run(args):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    p = json.loads(args.bom.read_text(encoding="utf-8"))
    args.output.mkdir(parents=True, exist_ok=True)
    for sku, rgb in p.get("visual_materials", {}).items():
        if len(rgb) != 3 or any(type(n) not in (int, float) or not 0 <= n <= 1 for n in rgb):
            raise ValueError(f"Invalid preview swatch for {sku}.")
        COLORS[sku] = tuple(rgb)
    ops = {op["operation_id"]: op for op in p["operations"]}
    rows = [row for row in p["parts"] if row["classification"] in {"make", "purchased"}]
    boards = [_board(row, [ops[key] for key in row["operation_ids"]]) for row in rows]
    if len({b["part_id"] for b in boards}) != len(boards) or not boards:
        raise ValueError("Empty or duplicated board render scene.")
    bpy.context.view_layer.update()
    points = [obj.matrix_world @ Vector(point) for obj in boards for point in obj.bound_box]
    lo, hi = [Vector([fn(point[i] for point in points) for i in range(3)]) for fn in (min, max)]
    center = (lo + hi) / 2
    span = hi - lo
    extent = max(span.x, span.z, 1)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Studio ambient")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.53, 0.63, 0.75, 1)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.27
    floor = mesh_box("Studio floor", (center.x - extent * 7, center.y - extent * 7, min(lo.z, 0) - 0.06),
                     (extent * 14, extent * 14, 0.06))
    floor.data.materials.append(material("Studio mineral floor"))
    if p["project_id"] in {"F01", "F06"}:
        wall = mesh_box("Studio wall", (lo.x - extent * 4, hi.y + 0.02, lo.z - 0.01),
                        (extent * 9, 0.12, extent * 4))
        wall.data.materials.append(material("Studio plaster"))
    area("Large window", center, center + Vector((-extent * .8, -extent, extent)), 155 * extent**2,
         extent, (1.0, 0.88, 0.74))
    area("Fill", center, center + Vector((extent, -extent * .6, extent * .65)), 55 * extent**2,
         extent, (0.75, 0.86, 1.0))
    area("Overhead", center, center + Vector((0, extent * .55, extent)), 90 * extent**2,
         extent, (1, 0.95, 0.88))
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    scene.render.threads_mode = "FIXED"
    scene.render.threads = args.threads
    scene.render.resolution_x, scene.render.resolution_y = args.width, args.height
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    corner_room = p["project_id"] == "F05"
    direction = -.92 if corner_room else .53
    distance = 1.33 if corner_room else 1.62
    views = {
        "overview": (center + Vector((extent * direction, -extent * distance - span.y * .5, extent * .53)), center, "PERSP"),
        "elevation": (center + Vector((-extent * .33 if corner_room else 0, -extent * 2, extent * .075)),
                      center, "ORTHO"),
        "detail": (Vector((hi.x + extent * .20, lo.y - extent * .54, lo.z + span.z * .72 + .2)),
                   Vector((center.x + span.x * .22, lo.y, lo.z + span.z * .44)), "PERSP"),
    }
    if len(boards) == 1 and span.z < min(span.x, span.y) * .4:
        size = max(span.x, span.y * args.width / args.height)
        views["overview"] = (center + Vector((.36, -.74, 1.32)) * size, center, "PERSP")
        views["elevation"] = (center + Vector((0, 0, size * 2)), center, "ORTHO")
        views["detail"] = (center + Vector((.28, -.48, .68)) * size, center, "PERSP")
    if corner_room:
        glass = [obj for obj in boards if obj["material_id"] == "REF_GLASS_6"]
        glass_points = [obj.matrix_world @ Vector(corner) for obj in glass for corner in obj.bound_box]
        glass_target = sum(glass_points, Vector()) / len(glass_points)
        glass_target.z -= .12
        views["detail"] = (glass_target + Vector((-2.2, -1.25, .5)), glass_target, "PERSP")
    manifest = {
        "renderer_source_sha256": checksum(Path(__file__)),
        "project_id": p["project_id"], "revision": p["revision"], "engine": "Blender Cycles",
        "engine_version": bpy.app.version_string, "engine_commit": bpy.app.build_hash.decode(),
        "input_sha256": checksum(args.bom), "manufacturing_digest": p["manufacturing_digest"],
        "compiler_version": p["compiler_version"], "dimensions": [args.width, args.height],
        "materials": dict(Counter(obj["material_id"] for obj in boards)),
        "part_ids": sorted(obj["part_id"] for obj in boards),
        "material_source": "Procedural material nodes and reference swatches authored in render_blender.py.",
        "views": {},
    }
    for key, (position, target, kind) in views.items():
        camera = bpy.data.cameras.new(key)
        camera.type = kind
        camera.lens = 42 if key != "detail" else 56
        camera.ortho_scale = max(span.x, (span.y if position.x == center.x and position.y == center.y
                                         else span.z) * args.width / args.height) * 1.18
        camera.clip_start = .001
        obj = bpy.data.objects.new(key, camera)
        bpy.context.collection.objects.link(obj)
        obj.location = position
        aim(obj, target)
        if key == "overview":
            for _ in range(12):
                bpy.context.view_layer.update()
                screen = [world_to_camera_view(scene, obj, point) for point in points]
                if all(.055 <= v.x <= .945 and .055 <= v.y <= .945 and v.z > 0 for v in screen):
                    break
                obj.location = Vector(target) + (obj.location - Vector(target)) * 1.10
                aim(obj, target)
        if key == args.views[0]:
            scene.camera = obj
    blend = args.output / "scene.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(blend.resolve()))
    manifest["scene_sha256"] = checksum(blend)
    for key in args.views:
        camera = bpy.data.objects[key]
        scene.camera = camera
        output = args.output / f"{key}.png"
        scene.render.filepath = str(output.resolve())
        started = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        manifest["views"][key] = {"file": output.name, "sha256": checksum(output),
                                  "seconds": round(time.perf_counter() - started, 3),
                                  "position_m": list(camera.location), "type": camera.data.type}
    (args.output / "render-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bom", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--views", nargs="+", choices=("overview", "elevation", "detail"),
                        default=["overview", "elevation", "detail"])
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--samples", type=int, default=24)
    parser.add_argument("--threads", type=int, default=8)
    run(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]))


if __name__ == "__main__":
    main()
