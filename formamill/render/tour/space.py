"""One neutral description of a place: triangles, paints, parts and light. Metres, Z up. Everything after this file is
the same for a SketchUp model and a FormaMill design."""
from __future__ import annotations

from dataclasses import dataclass, field

import mitsuba as mi
import numpy as np

from ..device import on_gpu
from ..dress import library_dress
from ..palette import RELIEF
from ..surfaces import Surface, linear

GLOSS = {"planks": .30, "parquet": .28}                 # as in skp_stage

FLOORS = ("planks", "parquet", "plain", "marble", "concrete", "keep")

CHANNELS = ("daylight", "ceiling", "cabinet")          # what the viewer can dim. Other lamps join the ceiling


@dataclass
class Paint:
    color: tuple = (.76, .75, .73)                      # linear
    pixels: np.ndarray | None = None                    # linear, 0..1
    alpha: np.ndarray | None = None                     # 0..1, for leaves and other cut-outs
    rough: float = .4
    metal: float = 0.
    specular: float = .45
    glass: bool = False
    target: int | None = None                           # which changeable surface this belongs to
    metres: float = 1.                                  # size of one picture for finishes that replace it
    relief: float = 0.                                  # height of the fine detail in metres, drawn from the picture
    vary: float = 0.                                    # how uneven the gloss is


@dataclass
class Space:
    pos: np.ndarray
    normal: np.ndarray
    uv: np.ndarray
    tri: np.ndarray
    front: np.ndarray                                   # paint per triangle
    back: np.ndarray                                    # paint of the other side, or -1 for the same one
    part: np.ndarray                                    # part per triangle, 0 is the room itself
    paints: list
    box: tuple                                          # (x0, y0), (x1, y1)
    base: float
    ceiling: float
    source: object                                      # gives scenes and lamps, see Sketch and Design
    starts: list = field(default_factory=list)          # cameras the author saved: {"eye", "target", "name"}
    parts: list = field(default_factory=lambda: [{"id": "", "name": "", "size": ""}])
    window: bool = True                                 # show the view outside darker than its light, as a photographer does
    rims: list = field(default_factory=list)            # rounded edges for looks, see edges.lines
    whole: np.ndarray | None = None                     # triangles kept even when hidden, so parts can move apart
    targets: list = field(default_factory=list)         # {"id", "label", "swatch", "choices"}

    def __post_init__(self):
        self.glass = np.array([p.glass for p in self.paints])[self.front]
        self.cut = np.array([p.alpha is not None for p in self.paints])[self.front]
        if self.whole is None:
            self.whole = np.zeros(len(self.tri), bool)

    @property
    def solid(self):
        return np.flatnonzero(~self.glass & ~self.cut)


class _Collect:
    def __init__(self):
        self.rows, self.count = [], 0

    def add(self, pos, normal, uv, tri, front, back=-1, part=0, whole=False):
        n = len(tri)
        fill = lambda v, kind: np.full(n, v, kind) if np.ndim(v) == 0 else np.asarray(v, kind)  # noqa: E731
        self.rows.append((np.asarray(pos, np.float32), np.asarray(normal, np.float32), np.asarray(uv, np.float32),
                          np.asarray(tri, np.int64) + self.count, fill(front, np.int32), fill(back, np.int32),
                          fill(part, np.int32), fill(whole, bool)))
        self.count += len(pos)

    def done(self):
        return dict(zip(("pos", "normal", "uv", "tri", "front", "back", "part", "whole"),
                        (np.concatenate(v) for v in zip(*self.rows))))


def dim(spec, k):
    """The same lamp, ``k`` times as strong."""
    out = dict(spec)
    if "emitter" in spec:
        out["emitter"] = dim(spec["emitter"], k)
    elif spec["type"] == "envmap":
        out["scale"] = spec.get("scale", 1.) * k
    else:
        key = next(n for n in ("radiance", "irradiance", "intensity") if n in spec)
        out[key] = {"type": "rgb", "value": [float(v) * k for v in np.ravel(spec[key]["value"])]}
    return out


class _Source:
    """What both kinds of project can do: build a renderable scene with chosen lights."""
    solids = False                                      # are all shapes closed, so that nobody sees their inside?
    apart = False                                       # leave the sun out of scenes with panes, see ``sunlit``
    exact_daylight = False                              # needs lamps sampled at the first point, for a sun

    def __init__(self):
        self.gains = dict.fromkeys(CHANNELS, 1.)
        self._shapes = None

    def channels(self):
        return [c for c in CHANNELS if self.lamps(c)]

    def shapes(self, glass=True):
        if self._shapes is None:
            self._shapes = self._build()
        return {k: v for k, (v, pane) in self._shapes.items() if glass or not pane}

    def sunlit(self, k=1.):
        """A sun that must be worked out apart, see SkpStage.sunlit. None when the ordinary scene holds it."""
        return None

    def scene(self, channels=(), *, glass=True, levels=None):
        spec = {"type": "scene", **self.shapes(glass)}
        for c in channels:
            k = self.gains[c] * (1 if levels is None else levels[c])
            if k > 0:
                spec.update({f"{c}-{n}": dim(row, k) for n, row in self.lamps(c).items() if not (glass and self.apart and row["type"] == "directional")})
        return mi.load_dict(spec)


class Sketch(_Source):
    apart = True

    def sunlit(self, k=1.):
        sun = self.lamps("daylight").get("sun")
        k *= self.gains["daylight"]
        return mi.load_dict({"type": "scene", **self.shapes(False), "sun": dim(sun, k)}) if sun and k > 0 else None

    def __init__(self, stage, objects):
        super().__init__()
        self.stage, self.objects = stage, objects

    def _build(self):
        own, glass = self.stage.shapes, self.stage._glass
        return {k: (v, k in own and (glass(own[k][1]) or own[k][1] < 0 and glass(own[k][2]))) for k, v in self.objects.items()}

    def lamps(self, channel):
        groups = {"daylight": ("daylight",), "ceiling": ("ceiling", "file"), "cabinet": ("cabinet",)}[channel]
        return {k: v for g in groups if g in self.stage.groups() for k, v in self.stage.emitters(g, self.stage.gains[g]).items()}

    def flat(self):
        return self.stage.flat_scene(self.objects)


class Design(_Source):
    exact_daylight = solids = True

    def __init__(self, stage):
        super().__init__()
        self.stage, self.set = stage, stage.source

    def _build(self):
        s = self.set
        panes = [surface.name == "glass" for surface in s.groups]
        rows = {k: (v, panes[int(k[7:])]) for k, v in s.objects.items() if k.startswith("surface")}
        for own in s.standing.values():
            rows.update({k: (v, False) for k, v in own.items()})
        rows.update({k: (v, False) for k, v in s.horizontal.items()})
        if "timber" in s.ceiling:
            rows["timber"] = s.ceiling["timber"], False
        return rows

    def lamps(self, channel):
        s, role = self.set, {"accent": "cabinet", "lamps": "ceiling"}
        rows = {k: v for k, v in s.lights.items() if role.get(s.roles.get(k), "daylight") == channel}
        if channel == "ceiling":
            rows.update({k: v for k, v in s.ceiling.items() if k != "timber"})
        return rows

    def flat(self):
        return self.set.flat_scene("interior")


def sample(key, own=None, pictures=None):
    """A library material a visitor can try on a surface."""
    return _worn(library_dress(key, own, pictures), False, None)


def _worn(own, glass, target):
    """A photo's surface as a paint."""
    return Paint(own.color, own.pixels, own.alpha, own.rough, own.metal, own.specular, glass, target, own.metres or 1., own.relief, own.vary)


def from_sketch(stage, objects, pages, targets=(), window=True):
    """``targets`` rows carry a material index, or "floor", as their id."""
    info = stage.scene.info["materials"]
    place = {t["id"]: n for n, t in enumerate(targets)}
    paints = []
    for i, m in enumerate(info):
        if (own := stage.dresses.get(i)) is None:        # on a hidden layer
            paints.append(Paint(tuple(np.clip(linear(np.asarray(m["color"]) / 255), 0, .88)), glass=m["opacity"] < .95))
        else:
            paints.append(_worn(own, m["opacity"] < .95, place.get(i)))
    plain, sky, ground = len(paints), len(paints) + 1, len(paints) + 2
    paints += [Paint(), Paint((.8, .79, .77), rough=1., specular=0.), Paint(rough=.42, target=place.get("floor"))]
    out, glass = _Collect(), stage._glass
    for key, (data, front, back) in stage.shapes.items():
        a, b = (front if front >= 0 else plain), (back if back >= 0 else -1)
        if front < 0 and glass(back):
            a = back
        out.add(*data, a, b if b >= 0 and not glass(b) else -1)
    parts = [{"id": "", "name": "", "size": ""}]
    if stage.extra:
        known = {}
        parts.append({"id": "decoration", "name": "", "size": ""})
        for data, finish in stage.extra.values():
            if finish not in known:
                known[finish] = len(paints)
                paints.append(painted(stage.library, Surface(finish)))
            out.add(*data, known[finish], part=1)
    if stage.floor is not None:
        n, name = len(stage.floor), stage.recipe["floor"]
        name = "plain" if name == "keep" or stage.found["add_floor"] and name == "planks" else name
        size = {"planks": 1.942, "parquet": 3.4}.get(name, 2.4)
        if name not in FLOORS:
            own = library_dress(name, stage.recipe["own"], stage.recipe["pictures"])
            paints[ground], size = _worn(own, False, place.get("floor")), own.metres or 1.
            colour = {"type": ""}
        else:
            colour = stage.library.paint(Surface(name))[0]
            paints[ground].rough = GLOSS.get(name, paints[ground].rough)
            paints[ground].relief = RELIEF.get(name, 0.)
            paints[ground].vary = .1 if name in RELIEF else 0.
        if not colour["type"]:
            pass
        elif colour["type"] == "bitmap":
            paints[ground].pixels, paints[ground].metres = np.array(colour["bitmap"])[..., :3], size
        else:
            paints[ground].color = tuple(np.ravel(colour["value"]))
        out.add(stage.floor, np.tile([0., 0, 1], (n, 1)), stage.floor[:, :2] / size, np.arange(n).reshape(-1, 3), ground)
    (x0, y0), (x1, y1) = stage.found["box"]
    if stage.found["add_ceiling"] and stage.recipe["ceiling"]:
        a, b, c, d, h = x0 - .1, y0 - .1, x1 + .1, y1 + .1, stage.found["ceiling"]
        out.add([[a, b, h], [a, d, h], [c, d, h], [c, b, h]], np.tile([0., 0, -1], (4, 1)), np.zeros((4, 2)), [[0, 1, 2], [0, 2, 3]], sky)
    return Space(**out.done(), paints=paints, box=((x0, y0), (x1, y1)), base=stage.found["base"], ceiling=stage.found["ceiling"],
                 source=Sketch(stage, objects), parts=parts, window=window, starts=[p for p in pages if not p.get("blocked")], targets=list(targets),
                 rims=[(rim, stage.dresses[front].edge) for rim, front in stage.rims.values()])


def painted(library, surface, target=None):
    """One of FormaMill's own finishes as a paint."""
    from ..palette import FABRICS, SURFACES, TEXTURES
    if surface.recipe:
        return _worn(library.made(surface), False, target)
    colour, _, metal = library.paint(surface)
    bitmap = colour["type"] == "bitmap"
    return Paint((.5, .5, .5) if bitmap else tuple(np.ravel(colour["value"])), np.array(colour["bitmap"])[..., :3] if bitmap else None, None,
                 surface.roughness or SURFACES[surface.name][1], metal, .2 if surface.name in FABRICS else .5, surface.name == "glass", target,
                 TEXTURES[surface.name][1] * surface.grain_scale if surface.name in TEXTURES else 1.,
                 RELIEF.get(surface.name, 0.) if bitmap else 0., .12 if bitmap else 0.)


def from_design(stage, targets=()):
    from .. import slot
    from ..room import size
    scene, place = stage.source, {t["id"]: n for n, t in enumerate(targets)}
    paints, known, out = [], {}, _Collect()
    parts, numbers = [{"id": "", "name": "", "size": ""}], {"": 0}

    def paint(surface, target=None):
        key = surface, target
        if key not in known:
            known[key] = len(paints)
            paints.append(painted(scene.materials, surface, target))
        return known[key]

    groups = [*scene.groups.items(), *(g for own in scene.walls.values() for g in own.items()),
              *((s, [e]) for s, e in scene.planes.values())]
    if scene.trusses:
        groups.append((Surface("beam"), scene.trusses))
    for surface, elements in groups:
        for pos, normal, uv in elements:
            tag = scene.tags.get(id(pos), "")
            row = stage.rows.get(tag)
            if tag not in numbers:
                numbers[tag] = len(parts)
                parts.append({"id": tag, "name": stage.names.get(tag.split("/")[0], tag.split("/")[0]),
                              "size": " × ".join(f"{v / 1000:g}" for v in row["finished"]) + " mm" if row else ""})
            goal = place.get(slot(row)) if row and row["material"] != "REF_GLASS_6" else None
            out.add(pos, normal, uv, np.arange(len(pos)).reshape(-1, 3), paint(surface, goal), -1, numbers[tag], row is not None)
    left, right, front, back, height = size(scene, stage.room)
    _, d, h = stage.layout.span
    middle = float((left + right) / 2)
    starts = [{"name": "", "eye": [middle, front + .5 * (0 - front), 1.55], "target": [middle, d / 2, min(1.3, h * .6)]}]
    for name in sorted(scene.visual.get("staging", {}).get("cameras", {})):
        from ..room import camera
        cam = camera(scene, name, 1.6)
        starts.append({"name": name, "eye": cam["eye"], "target": cam["target"], "saved": True})
    return Space(**out.done(), paints=paints, box=((left, front), (right, back)), base=0., ceiling=height,
                 source=Design(stage), starts=starts, parts=parts, targets=list(targets))


def mesh(pos, tri):
    """A bare scene that holds one mesh, for asking what a ray meets."""
    shape = mi.Mesh("m", len(pos), len(tri))
    params = mi.traverse(shape)
    params["vertex_positions"] = np.ascontiguousarray(pos, np.float32).ravel()
    params["faces"] = np.ascontiguousarray(tri, np.uint32).ravel()
    params.update()
    return mi.load_dict({"type": "scene", "m": shape})


def cast(scene, origin, way, far=np.inf):
    """(distance, triangle) for each ray. Distance is infinite where nothing is met."""
    origin, way = np.asarray(origin, np.float32), np.asarray(way, np.float32)
    if not on_gpu():
        t, prim = np.full(len(origin), np.inf), np.full(len(origin), -1)
        for i, (o, d) in enumerate(zip(origin.tolist(), way.tolist())):
            found = scene.ray_intersect_preliminary(mi.Ray3f(o, d))
            if found.is_valid() and found.t < far:
                t[i], prim[i] = found.t, found.prim_index
        return t, prim
    ray = mi.Ray3f(mi.Point3f(origin.T), mi.Vector3f(way.T))
    ray.maxt = far
    found = scene.ray_intersect_preliminary(ray)
    hit = np.array(found.is_valid())
    return np.where(hit, np.array(found.t), np.inf), np.where(hit, np.array(found.prim_index).astype(np.int64), -1)
