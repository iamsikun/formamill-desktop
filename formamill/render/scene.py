"""Assemble the product and the removable studio set. All dimensions here are metres."""
from __future__ import annotations

from collections import defaultdict
from itertools import product
import math

import mitsuba as mi
import numpy as np

from .materials import Materials, Surface, finish, named, rgb, texture_uv
from .device import on_gpu
from .palette import FABRICS, LAMPS, SETS, TEXTURES, TIMES
from . import room, slot
from .solids import board_mesh, mesh, rounded_box
from .surfaces import model_uv, textured, varied


class Scene:
    def __init__(self, layout, recipe, compiled, artwork=None, sample=None, *, without=()):
        self.layout, self.recipe = layout, recipe
        self.tags = {}                   # which part each triangle array belongs to
        self.materials = Materials(artwork, sample, recipe.get("sample_width_mm"),
                                   relief=on_gpu() or recipe["quality"] == "print")
        self.groups = defaultdict(list)
        self.lights = {}
        self.roles = {}
        self.planes = {}
        self.ceiling = {}
        self.trusses = []
        self.walls = {}                  # the project's own room, one entry per wall
        self.closed = False              # a tour also needs the wall behind the photographer
        self.loft = (recipe["preset"] == "loft" and recipe["decor"] and
                     layout.span[0] >= 1.65 and layout.span[2] > 1.6)
        self.ceiling_height = layout.span[2] + (1.2 if self.loft else .255)
        self.finishes = {}
        self.staging = []
        self.props = []
        ops = {o["operation_id"]: o for o in compiled["operations"]}
        overrides = {o["target"]: o for o in recipe["finishes"]}
        self.made = (compiled.get("visual") or {}).get("materials", {})
        for row in layout.rows:
            if slot(row) in without:
                continue
            surface = varied(finish(row, compiled.get("visual_materials", {}), overrides, self.made), row["part_id"])
            pos, normals, uv = board_mesh(row, ops)
            self.finishes[row["part_id"]] = surface.name
            self.groups[surface].append((pos @ layout.axes.T - layout.origin, normals @ layout.axes.T,
                                         texture_uv(surface, uv, row["part_id"], self.materials.sample_size)))
            self.tags[id(self.groups[surface][-1][0])] = row["part_id"]
        self.items = []
        self.lamps = []
        self.visual = compiled.get("visual") or {}
        shown = {r["module_id"] for r in layout.rows}
        for row, shapes in self._placed(lambda row: row["part"] != "item" and row["module_id"] in shown
                                        and not (row["part"] == "handle" and "fronts" in without)):
            for surface, element in shapes:
                self.groups[surface].append(element)
                self.tags[id(element[0])] = row["module_id"]
        # Product-only pass uses these very same triangles, before the removable set is built.
        self.product = [p for shapes in self.groups.values() for p, n, uv in shapes]

    def _placed(self, wanted):
        """Fittings or decor from the project, in scene coordinates."""
        rows = [r for r in self.visual.get("placements", ()) if wanted(r)]
        if not rows:
            return []
        from ..meshes import placed
        axes = self.layout.axes.T
        result = []
        for row, shapes in placed({**self.visual, "placements": rows}):
            out = []
            for name, pos, normal, local in shapes:
                surface = named(name, self.made)
                uv = model_uv(local) if textured(surface) or surface.name in FABRICS else np.zeros((len(pos), 2))
                out.append((surface, (pos / 1000 @ axes - self.layout.origin, normal @ axes,
                                      texture_uv(surface, uv, row["id"]))))
            result.append((row, out))
        return result

    def furnish(self):
        """The project's own decor. It is part of the set, not of the product."""
        if self.recipe["isolate"]:
            return
        for row, shapes in self._placed(lambda row: row["part"] == "item"):
            low = np.min([e[0].min(axis=0) for _, e in shapes], axis=0)
            high = np.max([e[0].max(axis=0) for _, e in shapes], axis=0)
            self.items.append(row["id"])
            for surface, element in shapes:
                self.groups[surface].append(element)
                self.tags[id(element[0])] = row["id"]
                self.props.append(element[0])
            if drop := LAMPS.get(row["model"]):
                self.lamps.append((low, high, drop))
        if self.items:
            self.staging.append(f"project decor × {len(self.items)}")

    def box(self, name, corner, size, radius=0, *, grain="y"):
        radius = min(radius, min(size) * .3)
        solid = rounded_box(size, radius)
        pos, n, uv = mesh(solid, size=size, radius=radius, grain=grain)
        surface = Surface(name)
        self.groups[surface].append((pos + corner, n, texture_uv(surface, uv, str(corner))))

    def object(self, name, solid, *, smooth=True):
        self.groups[Surface(name)].append(mesh(solid, smooth=smooth))

    def timber(self, a, b, depth, height):
        """A rectangular timber in a vertical truss, with the grain along its axis."""
        size = np.asarray([math.dist(a, b), depth, height])
        pos, n, uv = mesh(rounded_box(size, .003), size=size, radius=.003, grain="x")
        axis = (np.asarray(b) - a) / size[0]
        across = np.array([0., 1., 0.]) if abs(axis[1]) < .99 else np.array([-1., 0., 0.])
        axes = np.array([axis, across, np.cross(axis, across)])
        self.trusses.append(((pos - size / 2) @ axes + np.mean([a, b], axis=0), n @ axes,
                             texture_uv(Surface("beam"), uv, str(a))))

    def plane(self, name, z, extent, *, down=False, box=None):
        # No visible slab cross-section in orthographic elevations.
        xy = np.array([[-1, -1], [1, -1], [1, 1], [-1, -1], [1, 1], [-1, 1]]) * extent
        if box:                          # left, right, front, back
            xy = np.clip(xy, [box[0], box[2]], [box[1], box[3]])
        if down:
            xy = xy[::-1]
        surface = Surface(name)
        self.planes["ceiling" if down else "floor"] = (surface, (np.column_stack((xy, np.full(6, z))),
            np.tile([0, 0, -1 if down else 1], (6, 1)), texture_uv(surface, xy, name)))

    def print(self, x, y, z, w, h, name="print", u0=0., u1=1.):
        uv = np.array([[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]])
        pts = np.column_stack([x + w * (uv[:, 0] - .5), np.full(6, y), z + h * (uv[:, 1] - .5)])
        self.groups[Surface(name)].append((pts, np.tile([0, -1, 0], (6, 1)), uv * [u1 - u0, -1] + [u0, 1]))

    def area(self, centre, direction, size, power, colour, weight=1, *, transparent=False):
        transform = mi.ScalarTransform4f
        up = [0, 1, 0] if abs(direction[2]) > .99 else [0, 0, 1]
        world = transform.look_at(origin=centre, target=np.asarray(centre) + direction, up=up)
        spec = {
            "type": "rectangle", "to_world": world @ transform.scale([size[0] / 2, size[1] / 2, 1]),
            "emitter": {"type": "area", "radiance": rgb(np.asarray(colour) * power), "sampling_weight": weight}}
        if transparent:
            spec["bsdf"] = {"type": "null"}
        self.lights[f"area{len(self.lights)}"] = spec

    def _shape(self, key, surface, elements, flat=False):
        pos, normal, uv = (np.ascontiguousarray(np.vstack(data), dtype=np.float32) for data in zip(*elements))
        props = mi.Properties()
        if flat:                         # the colour as light, for the processor's denoiser guide
            props["mesh_emitter"] = mi.load_dict({"type": "area", "radiance": self.materials.paint(surface)[0]})
        else:
            props["mesh_bsdf"] = self.materials.bsdf(surface)
        shape = mi.Mesh(key, len(pos), len(pos) // 3, has_vertex_normals=True, has_vertex_texcoords=True, props=props)
        params = mi.traverse(shape)
        params["vertex_positions"] = pos.ravel()
        params["vertex_normals"] = normal.ravel()
        params["vertex_texcoords"] = uv.ravel()
        params["faces"] = np.arange(len(pos), dtype=np.uint32)
        params.update()
        return shape

    def build(self):
        self.objects = {"type": "scene", **self.lights}
        for index, (surface, elements) in enumerate(self.groups.items()):
            key = f"surface{index}"
            self.objects[key] = self._shape(key, surface, elements)
        self.horizontal = {k: self._shape(k, surface, [element]) for k, (surface, element) in self.planes.items()}
        if self.trusses:
            self.ceiling["timber"] = self._shape("timber", Surface("beam"), self.trusses)
        self.standing = {wall: {f"{wall}{i}": self._shape(f"{wall}{i}", surface, elements)
                                for i, (surface, elements) in enumerate(groups.items())} for wall, groups in self.walls.items()}

    def for_camera(self, mode, lit=None, open_walls=()):
        """``lit`` limits the scene to some light groups: daylight, ceiling, cabinet or lamps."""
        group = {"accent": "cabinet", "lamps": "lamps"}
        objects = {k: v for k, v in self.objects.items()
                   if lit is None or k not in self.lights or group.get(self.roles.get(k), "daylight") in lit}
        for wall, shapes in self.standing.items():
            if wall not in open_walls:
                objects.update(shapes)
        if mode != "elevation":
            objects["floor"] = self.horizontal["floor"]
        if mode == "interior" and "ceiling" in self.horizontal:
            objects.update(ceiling=self.horizontal["ceiling"], **{
                k: v for k, v in self.ceiling.items() if lit is None or k == "timber" or "ceiling" in lit})
        return mi.load_dict(objects)

    def light_groups(self, mode):
        roles = {self.roles.get(k) for k in self.lights}
        return ["daylight", *(["ceiling"] if mode == "interior" and any(k != "timber" for k in self.ceiling) else []),
                *(["cabinet"] if "accent" in roles else []), *(["lamps"] if "lamps" in roles else [])]

    def tagged(self, shape_id):
        """(triangle ends, part per element) for a shape made in ``build``."""
        elements = list(self.groups.values())[int(shape_id.removeprefix("surface"))]
        return np.cumsum([len(e[0]) // 3 for e in elements]), [self.tags.get(id(e[0]), "") for e in elements]

    def identify(self, scene, eye):
        """An object number per pixel, and {number: the part or item it is}. 0 is the set."""
        from .device import identify
        shape, prim = identify(scene, eye)
        result, numbers = np.zeros(shape.shape, dtype=np.uint16), {}
        for index, found in enumerate(scene.shapes()):
            if not found.id().startswith("surface") or not (here := shape == index).any():
                continue
            ends, parts = self.tagged(found.id())
            which = np.clip(np.searchsorted(ends, prim[here], side="right"), 0, len(parts) - 1)
            result[here] = np.array([numbers.setdefault(p, len(numbers) + 1) if p else 0 for p in parts])[which]
        return result, {n: p for p, n in numbers.items()}

    def flat_scene(self, mode, open_walls=()):
        """What the camera sees as plain colours. Panes are left out, so the guide shows what is behind them."""
        groups = {f"flat{i}": (surface, elements) for i, (surface, elements) in enumerate(self.groups.items())}
        for wall, own in self.walls.items():
            if wall not in open_walls:
                groups.update({f"{wall}{i}": pair for i, pair in enumerate(own.items())})
        if mode != "elevation":
            groups["floor"] = self.planes["floor"][0], [self.planes["floor"][1]]
        if mode == "interior" and "ceiling" in self.planes:
            groups["ceiling"] = self.planes["ceiling"][0], [self.planes["ceiling"][1]]
            if self.trusses:
                groups["timber"] = Surface("beam"), self.trusses
        return mi.load_dict({"type": "scene", **{k: self._shape(k, surface, elements, True)
                                                 for k, (surface, elements) in groups.items() if surface.name != "glass"}})

    def mask_scene(self, with_props=False):
        shapes = self.product + self.props if with_props else self.product
        pos = np.ascontiguousarray(np.vstack(shapes), dtype=np.float32)
        shape = mi.Mesh("product", len(pos), len(pos) // 3)
        params = mi.traverse(shape)
        params["vertex_positions"] = pos.ravel()
        params["faces"] = np.arange(len(pos), dtype=np.uint32)
        params.update()
        return mi.load_dict({"type": "scene", "product": shape, "sky": {"type": "constant", "radiance": 1.}})


def time_of_day(scene):
    """Shift the set's lighting. Midday leaves every light exactly as staged."""
    light = scene.recipe["light"]
    if light not in TIMES:
        return
    key, sky, outside, lamps = TIMES[light]
    for name, spec in (() if room.of(scene) else list(scene.lights.items())):
        role = scene.roles.get(name)
        if role == "accent":
            continue
        emitter = spec.get("emitter", spec)
        gain, tint = key if role == "key" else (outside, sky[1]) if role == "outside" else sky
        emitter["radiance"] = rgb(np.asarray(emitter["radiance"]["value"]) * gain * tint)
    if lamps:
        for low, high, drop in scene.lamps:
            centre = (low + high) / 2
            centre[2] = high[2] - drop * (high[2] - low[2])
            width = .5 * min(high[0] - low[0], high[1] - low[1])
            for down in (-1, 1):
                scene.roles[f"area{len(scene.lights)}"] = "lamps"
                scene.area(centre + [0, 0, .01 * down], [0, 0, down], (width, width), 24, [1., .66, .38], .5,
                           transparent=True)
    scene.staging.append(f"{light} light")


def accent_lights(scene):
    layout = scene.layout
    intensity = scene.recipe["lighting"] / 100
    if not intensity:
        return
    count = 0
    bounds = {r["part_id"]: layout.bounds([r]) for r in layout.rows}
    for rows in layout.modules.values():
        # Concealed strips under a shelf/top in open or glazed bays, or below hanging cabinets.
        closed = any(r["role"].startswith(("door-", "drawer-")) for r in rows)
        glazed = any(r["material"] == "REF_GLASS_6" for r in rows)
        for row in rows:
            role = row["role"]
            low, high = bounds[row["part_id"]]
            cap = (layout.aisle is not None and role == "board" and low[2] > 1.8
                   and abs(row["axes"][2][2]) == 1 and high[2] - low[2] < .10)
            under = cap or (role == "bottom" and low[2] > .7)
            if not under and ((closed and not glazed) or (role != "top" and not role.startswith("shelf-"))):
                continue
            span = high - low
            if min(span[:2]) < .10 or count >= 48:
                continue
            inward = np.array([0, 1, 0]) if cap else np.asarray(row["axes"][1]) @ layout.axes.T
            centre = (low + high) / 2
            centre[2] = low[2] - .001
            centre -= inward * (np.dot(abs(inward), span) / 2 - .06)
            length = span[:2] - .06
            length[np.argmax(abs(inward))] = .012
            if any(a[2] < centre[2] <= b[2] + .025 and np.all(a[:2] < centre[:2]) and
                   np.all(centre[:2] < b[:2]) for a, b in bounds.values()):
                continue
            scene.roles[f"area{len(scene.lights)}"] = "accent"
            scene.area(centre, [0, 0, -1], length, (104 if under else 66) * intensity, [1., .65, .37], .85)
            count += 1
    if count:
        scene.staging.append(f"accent strips × {count}")


def stage(scene):
    recipe, layout = scene.recipe, scene.layout
    if own := room.of(scene):
        scene.furnish()
        room.build(scene, own)
        room.fixtures(scene)
        accent_lights(scene)
        time_of_day(scene)
        return
    w, d, h = layout.span
    span = max(w, h, d, .35)
    studio = recipe["preset"] == "studio"
    side = -1 if recipe["key"] == "left" else 1
    # The set stays outside model bounds. Key and fill are broad, off-camera diffusers.
    depth = d + (.78 * span if studio else .035)
    wall = recipe["wall"]
    scene.plane(recipe["floor"], 0, 10 * span)
    scene.box(wall, (-10 * span, depth, -4 * span), (20 * span, .08, 16 * span))
    scene.staging += ["floor", "backdrop"]
    scene.furnish()
    # Close the far end of the set. With a wide lens at an oblique angle a corner ray can
    # run parallel to the rear wall. Keep the return beyond the diffusers and away from the eye.
    angle = recipe.get("angle", layout.angle())
    if abs(angle) > 24:
        x = math.copysign(span * 1.7, -angle)
        scene.box(wall, (x, -10 * span, -4 * span), (.04, depth + 10 * span, 16 * span))
        scene.staging.append("return wall")
    if not studio:
        scene.box(wall, (-10 * span, depth - .012, .001), (20 * span, .012, .075), .001)
        if recipe["decor"]:
            from .styling import decorate
            decorate(scene, depth, surfaces=not scene.items)
        if h > 1.6 and h / span > .32:
            ceiling = scene.ceiling_height
            scene.plane("plaster", ceiling, 8 * span, down=True)
            if scene.loft:
                from .styling import timber_frame
                timber_frame(scene, depth)
            xs = np.linspace(-w * .45, w * .45, max(2, min(7, math.ceil(w / 1.14))))
            stations = (-.36, d - 1.09) if d > 2 else (-.36,)
            if scene.loft:
                stations = (depth - .95, depth - 3.05)
            for x, y in product(xs, stations):
                centre = [x, y, ceiling - .002]
                scene.ceiling[f"spot{len(scene.ceiling)}"] = {
                    "type": "disk", "to_world": mi.ScalarTransform4f.translate(centre) @
                    mi.ScalarTransform4f.rotate([1, 0, 0], 180) @ mi.ScalarTransform4f.scale(.048),
                    "bsdf": {"type": "null"},
                    "emitter": {"type": "area", "radiance": rgb([74., 53., 35.]), "sampling_weight": .6}}
            scene.staging.append("ceiling downlights")
    # A broad side window, a weaker cool bounce card and an ambient sky.
    look = SETS[recipe["preset"]]
    warm = list(look["warm"])
    scene.area([side * span * 1.1, -.65 * span, .72 * h + .13 * span],
               [-side, .7, -.32], (span * .73, span * 1.04), look["key"], warm, 5., transparent=True)
    scene.area([-side * span * 1.3, -.78 * span, .62 * h],
               [side, .7, -.25], (span * 1.2, span * .8), 1.68, [.83, .92, 1.], 2., transparent=True)
    scene.lights["sky"] = {"type": "constant", "radiance": rgb(list(look["sky"])), "sampling_weight": 2.}
    scene.roles[f"area{len(scene.lights) - 3}"] = "key"
    room.fixtures(scene)
    accent_lights(scene)
    time_of_day(scene)
