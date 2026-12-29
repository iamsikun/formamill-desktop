"""Give a FormaMill design the same interface as a SketchUp scene, so both make living photos and walkthroughs."""
from __future__ import annotations

from . import settings, slot
from .camera import Layout
from .device import page_sensor
from .living import WHITE
from .scene import Scene, stage

PAINTED = "#%02x%02x%02x" % ((round(255 * (1.055 * WHITE ** (1 / 2.4) - .055)),) * 3)


class BoardStage:
    def __init__(self, compiled, recipe, sample=None, artwork=None, *, closed=False):
        from . import boards, room
        self.compiled, self.recipe = compiled, settings(recipe, compiled, local=True)
        self.sample, self.artwork, self.closed = sample, artwork, closed
        rows = boards(compiled)
        from .aisle import find_aisle
        aisle = find_aisle(rows) if "focus" not in self.recipe else None
        self.layout = Layout(rows, self.recipe.get("focus"), self.recipe["isolate"], self.recipe.get("canvas_view"), aisle,
                             [r for r in compiled.get("visual", {}).get("placements", []) if r["part"] == "leg"])
        if closed and not (self.recipe["preset"] != "studio" and compiled.get("visual", {}).get("staging", {}).get("room")):
            self._furnish_room()
        self.source = self._scene()
        self.rows = {r["part_id"]: r for r in self.layout.rows}
        self.names = {k: v.get("label", k) for k, v in compiled.get("instances", {}).items()}
        self.room = room.of(self.source)

    def _furnish_room(self):
        """A plain room with space to walk, for a design that has none of its own. The project does not change."""
        w, d, h = self.layout.span
        width, depth, height = w + 2.6, d + 3.4, max(2.6, h + .25)
        plain = {"width": round(width * 1e6), "depth": round(depth * 1e6), "height": round(height * 1e6),
                 "openings": [{"wall": self.recipe["key"], "kind": "window", "at": 1_300_000, "size": [1_600_000, 1_400_000], "sill": 900_000}]}
        visual = self.compiled.get("visual", {})
        own = visual.get("staging", {}).get("room", {})
        self.compiled = {**self.compiled, "visual": {"look": {}, "placements": [], **visual, "staging": {**visual.get("staging", {}), "room": own or plain}}}
        if self.recipe["preset"] == "studio":
            self.recipe = {**self.recipe, "preset": "daylight"}

    def _scene(self, finishes=(), without=()):
        changed = {f["target"] for f in finishes}
        recipe = {**self.recipe, "finishes": [f for f in self.recipe["finishes"] if f["target"] not in changed] + list(finishes)}
        if changed:                      # a whole slot changes, so finishes saved for single boards inside it give way
            inside = {k for r in self.layout.rows if slot(r) in changed for k in (r["part_id"], r["module_id"], r["material"])}
            recipe["finishes"] = [f for f in recipe["finishes"] if f["target"] in changed or f["target"] not in inside]
        scene = Scene(self.layout, recipe, self.compiled, self.artwork, self.sample, without=without)
        scene.closed = self.closed
        stage(scene)
        scene.build()
        return scene

    def pages(self, aspect):
        from .engine import shot
        from .labels import LABELS
        result = []
        for view in self.recipe["views"]:
            cam = shot(self.source, view, aspect)
            result.append({**cam, "name": self.recipe["camera"] if view == "overview" and "camera" in self.recipe else LABELS[view][1],
                           "cam": cam})
        return result

    def around(self):
        """Where a visitor stands in the project's own room."""
        from .room import size
        if self.room is None:
            return []
        left, right, front, back, _ = size(self.source, self.room)
        low = max(-self.layout.span[1], front + .5)
        eye = [(left + right) / 2, max(low, front + .6 * (0 - front)), 1.5]
        return [{"name": "Room", "around": True, "eye": eye, "target": [eye[0], back, 1.4], "up": [0, 0, 1],
                 "mode": "interior", "open_walls": (), "hide_emitters": False}]

    # the interface living.bake uses
    def groups(self):
        return self.source.light_groups("interior")

    @staticmethod
    def place(page):
        return page.get("mode", "interior"), tuple(page.get("open_walls", ()))

    def lit(self, groups, objects, page):
        mode, walls = self.place(page)
        return objects.for_camera(mode, groups, walls)

    def flat(self, objects, page):
        return objects.flat_scene(*self.place(page))

    def variant(self, kind, target=None, option=None):
        if kind == "base":
            return self.source
        if kind == "xray":
            return self._scene(without=("fronts",))
        if kind == "swap":
            return self._scene([{"target": target, "finish": option["finish"], **({"color": option["color"]} if "color" in option else {})}])
        return self._scene([{"target": target, "finish": "plain", "color": PAINTED if kind == "white" else "#000000"}])

    @staticmethod
    def sensor(page, w, h):
        from .engine import sensor
        return sensor(page["cam"], w, h) if "cam" in page else page_sensor(page, w, h)

    def identify(self, objects, eye, page):
        ids, table = objects.identify(self.lit([], objects, page), eye)
        rows = {}
        for number, part in table.items():
            row = self.rows.get(part)
            module = part.split("/")[0]
            rows[number] = {"label": self.names.get(module, module), "target": slot(row) if row and row["material"] != "REF_GLASS_6" else None,
                            "part": part, "finish": self.source.finishes.get(part, ""),
                            "size": " × ".join(f"{v / 1000:g}" for v in row["finished"]) + " mm" if row else ""}
        return ids, rows
