"""Put a SketchUp model on the photo stage: its own materials and cameras, our guessed light. Metres, Z up."""
from __future__ import annotations

from collections import defaultdict
import io

import mitsuba as mi
import numpy as np
from PIL import Image

from . import guess, lights
from .device import develop, identify, look, on_gpu, page_sensor
from .materials import Materials, rgb
from .surfaces import Surface, linear
from .tone import meter

T = mi.ScalarTransform4f
MAX_PICTURE = 2048
# How much of the picture's middle brightness each group should give by default.
SHARES = {"daylight": .34, "ceiling": .42, "cabinet": .19, "file": .05}
FLOORS = ("planks", "parquet", "plain", "marble", "concrete", "keep")
DEFAULTS = {"floor": "planks", "ceiling": True, "lights": {}, "materials": {}, "tone": "photo", "exposure": 0.}


def _hls(rgb_values):
    high, low = rgb_values.max(axis=-1), rgb_values.min(axis=-1)
    light, spread = (high + low) / 2, high - low
    safe = np.where(spread > 0, spread, 1)
    sat = np.where(spread > 0, spread / np.maximum(np.where(light <= .5, high + low, 2 - high - low), 1e-6), 0)
    r, g, b = np.moveaxis(rgb_values, -1, 0)
    hue = np.where(high == r, (g - b) / safe % 6, np.where(high == g, (b - r) / safe + 2, (r - g) / safe + 4)) / 6
    return np.where(spread > 0, hue, 0), light, sat


def _from_hls(hue, light, sat):
    m2 = np.where(light <= .5, light * (1 + sat), light + sat - light * sat)
    m1 = 2 * light - m2

    def channel(h):
        h = h % 1
        return np.where(h < 1 / 6, m1 + (m2 - m1) * h * 6, np.where(
            h < .5, m2, np.where(h < 2 / 3, m1 + (m2 - m1) * (2 / 3 - h) * 6, m1)))

    return np.clip(np.stack([channel(hue + 1 / 3), channel(hue), channel(hue - 1 / 3)], axis=-1), 0, 1)


def retint(pixels, colour, mode):
    """SketchUp's Colorize. Shift moves every pixel by the same amount. Tint keeps only the picture's lightness."""
    hue, light, sat = _hls(pixels)
    mean = pixels.reshape(-1, 3).mean(axis=0)
    (h0, l0, s0), (h1, l1, s1) = (tuple(float(v) for v in _hls(np.asarray(c, dtype=float))) for c in (mean, colour))
    if mode == 1:
        return _from_hls(np.full_like(hue, h1), np.clip(light + l1 - l0, 0, 1), np.full_like(sat, s1))
    return _from_hls(hue + h1 - h0, np.clip(light + l1 - l0, 0, 1), np.clip(sat + s1 - s0, 0, 1))


def sky(width=1024, skyline=True):
    """A soft view for windows: pale sky, a hazy skyline far away and dim ground. Made here, so nothing to download."""
    high = width // 2
    y = np.linspace(1, -1, high)[:, None]                # +1 straight up
    up, down = np.clip(y, 0, 1) ** .55, np.clip(-y, 0, 1) ** .35
    horizon, zenith, ground = np.array([1.15, 1.12, 1.06]), np.array([.62, .82, 1.15]), np.array([.17, .18, .16])
    rows = np.where(y >= 0, horizon + (zenith - horizon) * up, .62 * horizon + (ground - .62 * horizon) * down)
    image = np.repeat(rows[:, None], width, axis=1)
    if not skyline:                                      # an even studio light
        level = .55 + .45 * np.clip(np.linspace(1, -1, high), 0, 1)[:, None, None]
        return (np.ones((high, width, 3)) * level * [1.02, 1., .97]).astype(np.float32)
    rng, x = np.random.default_rng(5), 0
    while x < width:                                     # far blocks first in tone, then blurred together
        w = int(rng.integers(5, 20))
        tall = int(high * rng.uniform(.008, .06) * (1.5 if rng.random() < .16 else 1))
        tone = rng.uniform(.52, .88) * np.array([.95, .99, 1.05])
        image[high // 2 - tall:high // 2 + 4, x:x + w] = tone
        x += int(w * rng.uniform(.7, 1.1))
    trees = (high * (.004 + .005 * abs(np.sin(np.arange(width) * .13) + .6 * np.sin(np.arange(width) * .051)))).astype(int)
    for x, tall in enumerate(trees):
        image[high // 2 - tall:high // 2 + 5, x] = (.27, .32, .25)
    kernel = np.exp(-(np.arange(-5, 6) / 1.6) ** 2)
    kernel /= kernel.sum()
    image = sum(k * np.roll(image, i - 5, axis=1) for i, k in enumerate(kernel))
    image = sum(k * np.roll(image, i - 5, axis=0) for i, k in enumerate(kernel))
    return image.astype(np.float32)


class SkpStage:
    def __init__(self, scene, recipe=None, hidden_layers=None):
        self.scene = scene
        self.recipe = {**DEFAULTS, **(recipe or {})}
        self.library = Materials(relief=on_gpu())
        hidden = scene.info["hidden_layers"] if hidden_layers is None else hidden_layers
        self.rows = scene.visible(hidden)
        if not len(self.rows):
            raise ValueError("Every part of this scene is on a hidden layer.")
        self.low, self.high = lights.bounds(scene, self.rows)
        eyes = [p["eye"] for p in scene.info["pages"]]
        self.found = lights.rig(scene, self.rows, eyes, self._free)
        self.pictures, self.shapes, self.owners = {}, {}, {}
        self.gains = dict.fromkeys(lights.GROUPS, 1.)
        self._build()

    # ------------------------------------------------------------------ geometry
    def _free(self, points, way, skip):
        """Distance from each point to the next surface along an axis, checked against the real triangles."""
        way = np.asarray(way, dtype=float)
        axis = int(np.argmax(abs(way)))
        sign, (i, j) = np.sign(way[axis]), [k for k in range(3) if k != axis]
        result = np.full(len(points), np.inf)
        for n, r in enumerate(self.rows):
            low, high = self.low[n], self.high[n]
            near = np.flatnonzero((points[:, i] >= low[i]) & (points[:, i] <= high[i]) & (points[:, j] >= low[j])
                                  & (points[:, j] <= high[j])
                                  & ((high[axis] if sign > 0 else -low[axis]) > sign * points[:, axis] + skip))
            if not len(near):
                continue
            start, first, count, faces = self.scene.meshes[r][:4]
            a, b, c = (self.scene.pos[start:start + count][self.scene.tri[first:first + faces, k]] for k in range(3))
            u, v = b - a, c - a
            area = u[:, i] * v[:, j] - u[:, j] * v[:, i]
            area = np.where(abs(area) > 1e-10, area, np.inf)
            for k in near:
                w = points[k] - a
                s = (w[:, i] * v[:, j] - w[:, j] * v[:, i]) / area
                t = (u[:, i] * w[:, j] - u[:, j] * w[:, i]) / area
                hit = (s >= 0) & (t >= 0) & (s + t <= 1) & np.isfinite(area)
                z = sign * (a[hit, axis] + s[hit] * u[hit, axis] + t[hit] * v[hit, axis] - points[k, axis])
                z = z[z > skip]
                if len(z):
                    result[k] = min(result[k], z.min())
        return result

    def _build(self):
        groups, floor = defaultdict(list), []
        base = self.found["base"]
        swap = self.recipe["floor"] != "keep"
        materials = self.scene.info["materials"]
        for r in self.rows:
            start, first, count, faces, front, back, _, owner = self.scene.meshes[r]
            pos, tri = self.scene.pos[start:start + count], self.scene.tri[first:first + faces]
            normal = self.scene.normal[start:start + count]
            if swap and np.ptp(pos[:, 0]) > 2.5 and np.ptp(pos[:, 1]) > 2.5 and pos[:, 2].min() < base + .05:
                # A plain or unpainted floor gets real boards. A floor with its own picture stays as drawn.
                plain = front < 0 or "picture" not in materials[front]
                flat = np.all(abs(pos[tri][:, :, 2] - base) < .06, axis=1) & (abs(normal[tri[:, 0], 2]) > .9)
                if plain and flat.any():
                    floor.append(pos[tri[flat]].reshape(-1, 3))
                    tri = tri[~flat]
                    if not len(tri):
                        continue
            groups[int(front), int(back)].append((pos, normal, self.scene.uv[start:start + count], tri, int(owner)))
        for (front, back), parts in groups.items():
            key = f"m{front + 1}x{back + 1}"
            offsets = np.cumsum([0, *(len(p[0]) for p in parts)])
            data = [np.concatenate([p[k] for p in parts]) for k in range(3)]
            data.append(np.concatenate([p[3] + o for p, o in zip(parts, offsets)]))
            self.shapes[key] = (data, front, back)
            self.owners[key] = np.cumsum([len(p[3]) for p in parts]), np.array([p[4] for p in parts])
        if self.found["add_floor"]:
            (x0, y0), (x1, y1) = self.found["box"]
            far = 30 + max(x1 - x0, y1 - y0)
            x0, y0, x1, y1, z = x0 - far, y0 - far, x1 + far, y1 + far, base - .002
            floor.append(np.array([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y0, z], [x1, y1, z], [x0, y1, z]]))
        self.floor = np.concatenate(floor) if floor else None

    @staticmethod
    def _mesh(name, data, *, bsdf=None, emitter=None):
        pos, normal, uv, tri = data
        props = mi.Properties()
        if bsdf is not None:
            props["mesh_bsdf"] = bsdf
        if emitter is not None:
            props["mesh_emitter"] = emitter
        shape = mi.Mesh(name, len(pos), len(tri), has_vertex_normals=True, has_vertex_texcoords=True, props=props)
        params = mi.traverse(shape)
        for key, value, kind in (("vertex_positions", pos, np.float32), ("vertex_normals", normal, np.float32),
                                 ("vertex_texcoords", uv, np.float32), ("faces", tri, np.uint32)):
            params[key] = np.ascontiguousarray(value, dtype=kind).ravel()
        params.update()
        return shape

    # ------------------------------------------------------------------ materials
    def _picture(self, material):
        """(linear pixels, opacity or None) of one material."""
        key = material["picture"], tuple(material["color"]), material.get("retint")
        if key not in self.pictures:
            try:
                with Image.open(self.scene.folder / material["picture"]) as image:
                    image.thumbnail((MAX_PICTURE, MAX_PICTURE))
                    alpha = None
                    if image.mode in ("RGBA", "LA", "P", "PA"):
                        image = image.convert("RGBA")
                        alpha = np.asarray(image, dtype=np.float32)[:, :, 3:] / 255
                        alpha = None if alpha.min() > .5 else np.ascontiguousarray(alpha)
                    pixels = np.asarray(image.convert("RGB"), dtype=np.float32) / 255
            except (OSError, ValueError):
                self.pictures[key] = None, None
                return None, None
            if "retint" in material:
                pixels = retint(pixels, np.asarray(material["color"]) / 255, material["retint"])
            self.pictures[key] = np.clip(linear(pixels), 0, .88).astype(np.float32), alpha
        return self.pictures[key]

    def _glass(self, index):
        return index >= 0 and self.scene.info["materials"][index]["opacity"] < .95

    def _paint(self, index):
        """(colour as a renderer input, opacity map or None)."""
        if index < 0:
            return rgb((.76, .75, .73)), None
        material = self.scene.info["materials"][index]
        if "picture" in material:
            pixels, alpha = self._picture(material)
            if pixels is not None:
                return Materials.bitmap(pixels), None if alpha is None else Materials.bitmap(alpha)
        return rgb(np.clip(linear(np.asarray(material["color"]) / 255), 0, .88)), None

    def _bsdf(self, index, override=None):
        """Without the two-sided wrapper."""
        colour, _ = self._paint(index)
        name = self.scene.info["materials"][index]["name"] if index >= 0 else ""
        rough, metal, specular = guess.surface(name, self.recipe["materials"].get(name))
        if override is not None:
            colour = rgb(override)
        return {"type": "principled", "base_color": colour, "roughness": rough, "metallic": metal, "specular": specular}

    def _material(self, front, back, repaint):
        if self._glass(front) or front < 0 and self._glass(back):
            c = self.scene.info["materials"][front if self._glass(front) else back]["color"]
            return mi.load_dict({"type": "thindielectric", "int_ior": 1.3,
                                 "specular_transmittance": rgb(.62 + .38 * linear(np.asarray(c) / 255))})
        spec = {"type": "twosided", "a_front": self._bsdf(front, repaint.get(front))}
        if back >= 0 and back != front and not self._glass(back):
            spec["b_back"] = self._bsdf(back, repaint.get(back))
        _, alpha = self._paint(front)
        return mi.load_dict({"type": "mask", "opacity": alpha, "bsdf": spec} if alpha else spec)

    def _floor_shape(self, flat=False, repaint=None):
        name = "plain" if self.found["add_floor"] and self.recipe["floor"] == "planks" else self.recipe["floor"]
        name = "plain" if name == "keep" else name
        n = len(self.floor)
        data = (self.floor, np.tile([0., 0., 1.], (n, 1)), self.floor[:, :2] / (1.942 if name == "planks" else
                3.4 if name == "parquet" else 2.4), np.arange(n).reshape(-1, 3))
        surface = Surface(name)
        if flat:
            return self._mesh("floor", data, emitter=mi.load_dict(
                {"type": "area", "radiance": self.library.paint(surface)[0]}))
        bsdf = self.library.bsdf(surface) if repaint is None else mi.load_dict(
            {"type": "principled", "base_color": rgb(repaint), "roughness": .45})
        return self._mesh("floor", data, bsdf=mi.load_dict({"type": "twosided", "bsdf": bsdf}))

    def objects(self, repaint=None):
        """Shapes only. ``repaint`` maps a material index, or "floor", to a linear colour."""
        repaint = repaint or {}
        result = {}
        for key, (data, front, back) in self.shapes.items():
            result[key] = self._mesh(key, data, bsdf=self._material(front, back, repaint))
        if self.floor is not None:
            result["floor"] = self._floor_shape(repaint=repaint.get("floor"))
        if self.found["add_ceiling"] and self.recipe["ceiling"]:
            (x0, y0), (x1, y1) = self.found["box"]
            result["ceiling"] = mi.load_dict({
                "type": "rectangle", "to_world": T().translate([(x0 + x1) / 2, (y0 + y1) / 2, self.found["ceiling"]])
                @ T().rotate([1, 0, 0], 180) @ T().scale([(x1 - x0) / 2 + .1, (y1 - y0) / 2 + .1, 1]),
                "bsdf": {"type": "twosided", "bsdf": {"type": "diffuse", "reflectance": rgb((.8, .79, .77))}}})
        return result

    def clear(self, objects):
        """The same shapes without panes, for asking what a pixel shows."""
        return mi.load_dict({"type": "scene", **{k: v for k, v in objects.items() if k not in self.shapes or not (
            self._glass(self.shapes[k][1]) or self.shapes[k][1] < 0 and self._glass(self.shapes[k][2]))}})

    def flat_scene(self, objects=None):
        """Plain colours for the denoiser. Clear panes are left out."""
        if on_gpu():                     # reads colours straight from the materials, no lights to build
            return self.clear(self.objects() if objects is None else objects)
        spec = {"type": "scene"}
        for key, (data, front, back) in self.shapes.items():
            if self._glass(front) or front < 0 and self._glass(back):
                continue
            colour, alpha = self._paint(front)
            if alpha is not None:
                continue                 # an emitter cannot be cut out, so leaves would show as squares
            spec[key] = self._mesh(key, data, emitter=mi.load_dict({"type": "area", "radiance": colour}))
            spec[key + "b"] = self._mesh(key + "b", (data[0], -data[1], data[2], data[3][:, ::-1]),
                                         emitter=mi.load_dict({"type": "area", "radiance": self._paint(
                                             back if back >= 0 and not self._glass(back) else front)[0]}))
        if self.floor is not None:
            spec["floor"] = self._floor_shape(flat=True)
        return mi.load_dict(spec)

    # ------------------------------------------------------------------ light
    def groups(self):
        """Light groups that exist here and are switched on."""
        off = {k for k, v in self.recipe["lights"].items() if not v}
        has = {"daylight": True, "ceiling": self.found["ceiling_lights"], "cabinet": self.found["cabinet_lights"],
               "file": self.found["file_lights"]}
        return [k for k in lights.GROUPS if has[k] and k not in off]

    def emitters(self, group, gain=1.):
        def panel(row, power, tint):
            return {"type": "rectangle", "to_world": (T().look_at(
                        origin=row["at"], target=np.add(row["at"], row["way"]).tolist(), up=[0, 0, 1]) if "way" in row
                        else T().translate(row["at"]) @ T().rotate([1, 0, 0], 180)) @ T().scale([row["size"][0] / 2, row["size"][1] / 2, 1]), "bsdf": {"type": "null"},
                    "emitter": {"type": "area", "radiance": rgb(np.multiply(tint, power * gain))}}

        if group == "daylight":
            return {"sky": {"type": "envmap", "bitmap": mi.Bitmap(sky(skyline=not self.found["layout"]) * np.float32(3.2 * gain) * np.float32(lights.SKY)),
                            "to_world": T().rotate([1, 0, 0], 90)}}
        if group == "ceiling":
            return {f"down{i}": panel(row, 150, lights.NEUTRAL) for i, row in enumerate(self.found["ceiling_lights"])}
        if group == "cabinet":
            return {f"strip{i}": panel(row, 55, lights.WARM) for i, row in enumerate(self.found["cabinet_lights"])}
        return {f"file{i}": {"type": "spot", "to_world": T().look_at(
                    origin=row["position"], target=(np.asarray(row["position"]) - row["axes"][2]).tolist(), up=row["axes"][1]),
                    "intensity": rgb(np.multiply(lights.WARM, 6 * gain)), "cutoff_angle": 38., "beam_width": 22.}
                for i, row in enumerate(self.scene.info["lights"])}

    def lit(self, groups=None, objects=None, page=None):
        """A renderable scene with the chosen light groups, at their balanced strength."""
        spec = dict(self.objects() if objects is None else objects)
        for group in self.groups() if groups is None else groups:
            spec.update(self.emitters(group, self.gains[group]))
        return mi.load_dict({"type": "scene", **spec})

    def balance(self, pages, objects):
        """Measure each group alone in a few small pictures, then set strengths so none drowns the others."""
        a, b = (np.asarray(v) for v in self.found["box"])
        inside = [p for p in pages if not p.get("blocked") and np.all(np.asarray(p["eye"])[:2] > a)
                  and np.all(np.asarray(p["eye"])[:2] < b) and p["eye"][2] < self.found["ceiling"]] or pages
        chosen = inside[::max(1, len(inside) // 5)][:5]
        levels, path = {}, mi.load_dict({"type": "path", "max_depth": 6, "rr_depth": 4})
        for group in self.groups():
            scene = self.lit([group], objects)
            stops = [meter(develop(scene, self.sensor(p, 112, 63), path, 48 if on_gpu() else 12, 3), target=1.) for p in chosen]
            levels[group] = 2. ** -float(np.median(stops))
        total = sum(SHARES[g] for g in levels)
        for group, level in levels.items():
            # A lamp that only touches one corner has almost no middle brightness. Do not turn it into a floodlight.
            self.gains[group] = float(np.clip(SHARES[group] / total / max(level, 1e-6), .02, {"daylight": 6, "file": 4}.get(group, 40)))
        return self.gains

    # ------------------------------------------------------------------ cameras
    @staticmethod
    def sensor(page, w, h):
        return page_sensor(page, w, h)

    def _unblock(self, scene, page):
        """SketchUp cuts away what is right in front of the camera, so authors stand inside walls. Do the same, at the
        depth that shows most. A view that stays blocked is marked."""
        clips = (.02, .1, .3, .6, .9, 1.3, 1.8, 2.5, 3.5, 4.5)
        shapes, _, depths = look(scene, page, 48, 27, clips)

        def largest(shape):
            return np.unique(shape, return_counts=True)[1].max() / shape.size

        first = shapes[0]
        if largest(first) < .8 and len(np.unique(first)) > 4 and np.mean((depths[0] < .25) & (first >= 0)) < .3:
            return page
        best, pick = len(np.unique(first)) + 2., 0
        for k, clip in enumerate(clips[1:], 1):
            # What is cut open right at the clip shows as a dark slab.
            score = len(np.unique(shapes[k])) - 4 * clip - 40 * np.mean((depths[k] < .12) & (shapes[k] >= 0))
            if score > best:
                best, pick = score, k
        result = {**page, "clip": clips[pick]} if pick else page
        return {**result, "blocked": True} if largest(shapes[pick]) > .93 else result

    def cameras(self, objects):
        """The author's saved scenes, or three views chosen by how much they show."""
        scene = mi.load_dict({"type": "scene", **objects})
        if self.scene.info["pages"]:
            return [self._unblock(scene, p) for p in self.scene.info["pages"]]
        common = {"up": [0, 0, 1], "fov": 38., "parallel": False, "height": 0.,
                  "hidden_layers": self.scene.info["hidden_layers"]}
        pages = self._around(common) if self.found["layout"] else self._inside(common)
        scored = []
        for n, page in enumerate(pages):
            shape, prim, depth = (v[0] for v in look(scene, page, 48, 27))
            reach = 1.7 * float(np.linalg.norm(np.subtract(page["target"], page["eye"]))) if self.found["layout"] else 25
            seen = (shape >= 0) & (depth < reach)
            close = seen & (depth < .9)
            things = len(np.unique(shape[seen] * 1_000_003 + self._owner(scene, shape, prim)[seen]))
            scored.append((things / 10 + seen.mean() - 4 * close.mean(), n, page))
        picked = []
        for _, _, page in sorted(scored, key=lambda s: -s[0]):
            if all(np.hypot(*np.subtract(page["target"], p["target"])[:2]) > 1.6 for p in picked):
                picked.append({**page, "name": f"View {len(picked) + 1}"})
            if len(picked) == 3:
                break
        return picked

    def _inside(self, common):
        base, (a, b) = self.found["base"], (np.asarray(v) for v in self.found["box"])
        rng = np.random.default_rng(8)
        for eye in rng.uniform(a + .4, np.maximum(b - .4, a + .5), (26, 2)):
            for angle in np.radians(np.arange(0, 360, 60) + rng.uniform(0, 60)):
                yield {**common, "fov": 45., "eye": [*eye, base + 1.45],
                       "target": [*(eye + 2 * np.array([np.cos(angle), np.sin(angle)])), base + 1.33]}

    def _around(self, common):
        """Eight directions around each of the largest pieces of furniture that stand together."""
        gap, low, high = .5, self.low, self.high
        parent = list(range(len(low)))

        def root(k):
            while parent[k] != k:
                parent[k] = k = parent[parent[k]]
            return k

        # One component can span the whole plan. It would tie every piece into one, so it does not count.
        order = np.argsort(low[:, 0])
        order = [i for i in order if np.hypot(*(high[i] - low[i])[:2]) < 12] or list(order)
        for n, i in enumerate(order):
            for j in order[n + 1:]:
                if low[j, 0] > high[i, 0] + gap:
                    break
                if low[j, 1] < high[i, 1] + gap and high[j, 1] > low[i, 1] - gap:
                    parent[root(j)] = root(i)
        groups = defaultdict(list)
        for i in order:
            groups[root(i)].append(i)
        pieces = [(low[g].min(axis=0), high[g].max(axis=0), len(g)) for g in groups.values()]
        # Wide enough to be furniture, not the person SketchUp puts in a new file.
        pieces = [p for p in pieces if p[1][2] - p[0][2] > .5 and np.hypot(*(p[1] - p[0])[:2]) > 1.05]
        for a, b, _ in sorted(pieces, key=lambda p: -np.prod(np.maximum(p[1] - p[0], .3)) * min(p[2], 40))[:6]:
            middle, reach = (a + b) / 2, np.hypot(*(b - a)[:2]) / 2
            away = max(reach / np.tan(np.radians(common["fov"] * .8)), (b - a)[2] * 1.15) + .5 * min((b - a)[:2])
            for angle in np.radians(np.arange(0, 360, 45) + 20):
                yield {**common, "eye": [middle[0] + away * np.cos(angle), middle[1] + away * np.sin(angle), a[2] + 1.45],
                       "target": [middle[0], middle[1], a[2] + min((b - a)[2] * .47, 1.3)]}

    def _owner(self, scene, shape, prim):
        """Which placed part each pixel shows, -1 for the room."""
        result = np.full(shape.shape, -1, dtype=np.int64)
        names = [s.id() for s in scene.shapes()]
        for index in np.unique(shape[shape >= 0]):
            if names[index] in self.owners:
                edges, owners = self.owners[names[index]]
                here = shape == index
                result[here] = owners[np.clip(np.searchsorted(edges, prim[here], side="right"), 0, len(owners) - 1)]
        return result

    def identify(self, objects, eye, page=None):
        """An object number per pixel (0 is the room), and {number: what it is}."""
        scene = self.clear(objects)
        shape, prim = identify(scene, eye)
        names = [s.id() for s in scene.shapes()]
        owner = self._owner(scene, shape, prim)
        front = np.array([self.shapes[n][1] if n in self.shapes else -2 for n in names] + [-2])[shape]
        if self.floor is not None and "floor" in names:
            front[shape == names.index("floor")] = -3
        pairs, numbers = np.unique(np.stack([owner.ravel(), front.ravel()]), axis=1, return_inverse=True)
        table, lookup = {}, np.zeros(pairs.shape[1], dtype=np.uint16)
        for k, (part, material) in enumerate(pairs.T.tolist()):
            if part < 0 and material != -3:
                continue
            lookup[k] = len(table) + 1
            table[len(table) + 1] = {
                "label": self.scene.label(part) if part >= 0 else "", "target": "floor" if material == -3 else material,
                "finish": self.scene.info["materials"][material]["name"] if material >= 0 else ""}
        return lookup[numbers].reshape(shape.shape), table

    # ------------------------------------------------------------------ the interface living.bake uses
    def variant(self, kind, target=None, option=None):
        return self.objects({target: (.9 if kind == "white" else 0.,) * 3} if kind in ("black", "white") else None)

    def flat(self, objects, page):
        return self.flat_scene(objects)

    @staticmethod
    def place(page):
        return ()                        # one set serves every camera
