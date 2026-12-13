"""Run the shared editor trial with the pinned IngeTrazo source runtime."""
import json
import os
from pathlib import Path
import time

from PySide6.QtGui import QVector3D
from core.group import Group
from core.history import Command, History
from core.scene import Scene
from formats.igz import load_into, save_scene

from formamill.domain import compile_project
from tools.spike_common import run_trial

VERSION = "ffc7187bbaf8222ea5f5f19e33f6c4ed81ad4ad5"
CORNERS = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
FACES = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def board(row):
    group = Group(name=row["part_id"])
    group.ext = {"formamill": row}
    length, width, t = row["finished"]
    points = [QVector3D(*[(base + a * length * u + b * width * v + c * t * w) / 1_000_000
                          for base, u, v, w in zip(row["origin"], *row["axes"])]) for a, b, c in CORNERS]
    for indices in FACES:
        if row["mirrored"]:
            indices = indices[::-1]
        group.mesh.add_face([points[j] for j in indices])
    return group


class FurnitureCommand(Command):
    def __init__(self, scene, p, compiled):
        self.prior = scene.groups, scene.plugin_data
        self.after = [board(row) for row in compiled["parts"]], {"formamill": p}

    def do(self, scene):
        scene.groups, scene.plugin_data = self.after
        scene.selection.clear()
        scene.version += 1

    def undo(self, scene):
        scene.groups, scene.plugin_data = self.prior
        scene.selection.clear()
        scene.version += 1


def update(doc, p):
    from copy import deepcopy
    scene, history = doc
    compiled = compile_project(p)
    history.execute(FurnitureCommand(scene, deepcopy(p), compiled))
    assert history.last_error is None, history.last_error
    return compiled


def create(p):
    scene = Scene()
    scene.units = {"length": "mm", "precision": 1}
    doc = scene, History(scene)
    update(doc, p)
    return doc


def parts(doc):
    scene, _ = doc
    return {g.ext["formamill"]["part_id"]: g for g in scene.groups if len(g.mesh.faces) == 6}


def save_reopen(doc, base):
    path = base.with_suffix(".igz")
    save_scene(doc[0], path)
    scene = Scene()
    load_into(scene, path)
    return scene, History(scene)


def main():
    out = Path(os.environ["FORMAMILL_TRIAL_OUT"])
    start = time.perf_counter()
    result = run_trial(create, update, lambda d: d[0].plugin_data["formamill"], parts,
                       lambda d: d[1].undo(), lambda d: d[1].redo(), save_reopen, out)
    result.update(version=VERSION, seconds=time.perf_counter() - start, native_geometry="IngeTrazo Group/Mesh", operation_geometry="Not integrated in candidate spike")
    (out / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
