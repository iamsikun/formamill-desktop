"""Run with FreeCAD's Python, FORMAMILL_SITE and FORMAMILL_WORKER. Uses real OCCT, Qt and worker processes."""
from pathlib import Path
import argparse
import subprocess
from tempfile import TemporaryDirectory
import json
import os
import time
from unittest.mock import patch

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtGui, QtWidgets as Qt

from formamill.agent_desktop import MainQueue, NativeHost, Outputs
from formamill.agent_service import Journal, Service
from formamill.domain import add, definition, digest, project
from formamill.geometry import rect_path
from formamill.freecad_host import new_document, verify_geometry
from formamill.ui.views import theme
from formamill.ui.views.render_view import show_studio
from tools.render_examples import kitchen, walk_in


def wait(app, outputs, oid):
    task = outputs.tasks[oid]
    deadline = time.monotonic() + 300
    while task["state"] in {"running", "canceling"}:
        app.processEvents()
        if time.monotonic() > deadline:
            outputs.close()
            raise TimeoutError(oid)
        time.sleep(.02)
    if task["state"] == "failed":
        raise RuntimeError((Path(task["destination"]) / "worker.log").read_text(encoding="utf-8"))
    return task


def settle(app, dialog, timeout=180):
    deadline = time.monotonic() + timeout
    while dialog.timer.isActive() or dialog.delay.isActive() or dialog.queue_final:
        app.processEvents()
        if time.monotonic() > deadline:
            raise TimeoutError(dialog.status.text())
        time.sleep(.02)
    app.processEvents()
    assert not dialog.requested and not dialog.after_render, dialog.status.text()


def check_quick_controls(app, panel, folder):
    from PIL import Image

    panel.resize(1240, 720)
    app.processEvents()
    panel.grab().save(str(folder / "quick-wide.png"))
    original = panel.current_task["operation"]
    outputs = panel.service.outputs
    assert outputs.tasks[original]["temporary"]
    start = len(outputs.tasks)
    panel.findChild(Qt.QToolButton, "FMRender_loft").click()
    panel.findChild(Qt.QToolButton, "FMRender_boutique").click()
    panel.findChild(Qt.QToolButton, "FMQuickFinish_sage").click()
    panel.findChild(Qt.QPushButton, "FMQuick_detail").click()
    settle(app, panel)
    assert len(outputs.tasks) == start + 1, "Successive choices must be coalesced"
    assert panel.current_task["settings"]["views"] == ["detail"]
    assert panel.current_task["settings"]["preset"] == "boutique"
    assert panel.current_task["settings"]["finishes"] == [{"target": "fronts", "finish": "sage"}]
    assert panel.compare.isVisible()
    panel.grab().save(str(folder / "quick-edit.png"))
    panel.findChild(Qt.QToolButton, "FMRender_daylight").click()
    panel.findChild(Qt.QToolButton, "FMQuickFinish_reset").click()
    panel.findChild(Qt.QPushButton, "FMQuick_overview").click()
    settle(app, panel)
    assert panel.current_task["operation"] == original, "Return to the first draft without re-tracing"
    panel.quick.format.setCurrentIndex(panel.quick.format.findData("4:5"))
    panel._auto()
    assert panel.timer.isActive() and panel.save_final.isEnabled()
    target = folder / "直出高清图.png"
    with patch.object(Qt.QFileDialog, "getSaveFileName", return_value=(str(target), "")):
        panel.save_final.click()
    settle(app, panel)
    assert target.is_file(), panel.status.text()
    with Image.open(target) as image:
        assert image.size == (1536, 1920), "Save HD must not use the draft"
    assert panel.reveal.isVisible() and panel.current_task["settings"]["quality"] == "standard"
    assert not panel.current_task.get("temporary")
    assert len(list(outputs.folder.glob("*/receipt.json"))) == 1
    panel.grab().save(str(folder / "saved.png"))
    panel.image.clicked.emit()
    app.processEvents()
    inspect = panel.findChild(Qt.QDialog, "FMInspectPhoto")
    view = inspect.findChild(Qt.QGraphicsView)
    assert view.photo.pixmap().width() == 1536
    view.resetTransform()
    view.zoom(1.25)
    assert abs(view.transform().m11() - 1.25) < .001
    view.fit()
    assert 0 < view.transform().m11() < 1
    inspect.close()
    again = show_studio(panel.parentWidget(), panel.service, panel.binding)
    assert panel is again
    panel.quick.format.setCurrentIndex(panel.quick.format.findData("16:9"))
    settle(app, panel)
    assert panel.current_task["operation"] == original


def check_small_layout(service, app, win, binding, folder):
    """Exercise the shortest supported size even on a high-resolution test machine."""
    from formamill.ui.views.render_view import Studio
    pose = {"back": [0, -1, 0], "up": [0, 0, 1], "orthographic": True}
    with patch.object(service.host, "canvas_view", return_value=pose), \
            patch.object(service.host, "selection", return_value={"instances": ["pantry"]}) as selection:
        for language, code in (("Chinese (Simplified)", "zh"), ("Chinese (Traditional)", "tw"), ("English", "en")):
            with patch.object(Gui, "getLocale", return_value=language):
                selection.return_value = {"instances": ["pantry"]}
                panel = Studio(win, service, binding)
                panel.resize(720, 464)
                panel.show()
                panel.compare.show()
                app.processEvents()
                assert panel.size() == QtCore.QSize(720, 464)
                bottom = panel.save_final.mapTo(panel, QtCore.QPoint(0, panel.save_final.height())).y()
                check = panel.quick.only_selected
                assert check.isVisible() and check.mapTo(panel, QtCore.QPoint(0, check.height())).y() < (
                    bottom - panel.save_final.height()) < bottom < panel.height()
                assert len(panel.quick.group.buttons()) == 5
                panel.grab().save(str(folder / f"small-{code}.png"))
                selection.return_value = {"instances": ["pantry", "second"]}
                panel.refresh_selection()
                assert not check.isVisible()
                panel.toggle.click()
                app.processEvents()
                assert panel.tabs.isVisible() and panel.save_final.isVisible()
                panel.close()


def check_mcp(service, app, win, binding):
    """Visit the real SDK, loopback bridge, queued Qt dispatcher, OCCT and worker with a synthetic recipe."""
    from formamill.agent_bridge import Bridge

    owner = "local-photo-test"
    service.grant(owner, binding["document"])
    recipe = {"preset": "boutique", "views": ["overview"], "quality": "preview", "product_mask": True,
              "aspect": "4:5", "isolate": True, "focus": "pantry"}
    request = {**binding, "settings": recipe}

    def approval(user, name, args):
        assert (user, name, args) == (owner, "render", request)
        service.authorize_action(user, name, args)  # restricted to the synthetic smoke fixture above

    service.on_authorize = approval
    queue = MainQueue(service, win)
    bridge = Bridge(queue.invoke).start()
    try:
        with TemporaryDirectory(dir=service.outputs.folder) as temporary:
            root = Path(__file__).resolve().parents[1]
            client = root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            cli = Path(os.environ.get("FORMAMILL_TEST_CLIENT", client)).resolve()
            launcher = Path(os.environ.get("FORMAMILL_TEST_MCP", root / "tools/start_agent_mcp.py")).resolve()
            python = Path(os.environ["FORMAMILL_WORKER"]) if launcher.parent.parent.name == "root" else cli
            folder = Path(temporary)
            bridge.issue(owner).save(folder / "pairing.json")
            (folder / "request.json").write_text(json.dumps(request), encoding="utf-8")
            args = [cli, root / "tools/render_mcp_smoke.py", folder / "pairing.json", folder / "request.json",
                    python.resolve(), launcher]
            env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME"}}
            with (folder / "client.txt").open("wb") as stream:
                process = subprocess.Popen(args, cwd=folder, env=env, stdout=stream)
                deadline = time.monotonic() + 180
                while process.poll() is None:
                    app.processEvents()
                    if time.monotonic() >= deadline:
                        process.kill()
                        process.wait()
                        service.outputs.close()
                        raise TimeoutError("MCP render")
                    time.sleep(.01)
            assert process.returncode == 0, "The MCP client failed"
            return (folder / "client.txt").read_text().strip()
    finally:
        service.on_authorize = None
        bridge.close()


def check_native_cutout(app, service):
    part = project("CUTOUT")
    shape = {"path": rect_path(0, 0, 1200000, 800000), "cutouts": [rect_path(450000, 280000, 750000, 520000)]}
    add(part, "frame", definition("panel", 1200, 800, 18, orientation="vertical",
                                  board_outlines={"board": shape}), (1000, 200, 130), mirror=True)
    doc = new_document(part)
    try:
        operation = service.render_local(service.bind(doc), {"preset": "studio", "quality": "preview",
                                         "product_mask": True, "views": ["elevation"]})["operation"]
        task = wait(app, service.outputs, operation)
        folder = Path(task["destination"])
        native = json.loads((folder / "bom.json").read_bytes())["parts"][0]["native_mesh_mm"]
        assert native["triangles"] and native["points"]
        mask = QtGui.QImage(str(folder / "render" / "elevation-mask.png"))
        assert not mask.isNull() and mask.pixelColor(384, 216).red() == 0
        assert mask.pixelColor(220, 216).red() == 255
        return operation
    finally:
        App.closeDocument(doc.Name)


def check_aisle(app, win, service, folder):
    """Only show the additional photo option if the document has a clear cabinet aisle."""
    from formamill.ui.views.render_view import Studio

    model = walk_in()
    doc = new_document(model)
    try:
        with patch.object(service.host, "selection", return_value={"instances": ["west-bay-1"]}), \
                patch.object(service.host, "canvas_view", return_value={
                    "back": [0, -1, 0], "up": [0, 0, 1], "orthographic": True}):
            panel = Studio(win, service, service.bind(doc), {"views": ["overview"], "preset": "boutique"})
            panel.show()
            button = panel.findChild(Qt.QPushButton, "FMQuick_aisle")
            assert button and button.isVisible()
            panel.quick.only_selected.click()
            assert panel.recipe()["isolate"]
            button.click()
            assert "focus" not in panel.recipe() and panel.recipe()["views"] == ["aisle"]
            assert not panel.angle.isEnabled() and not panel.lens.isEnabled()
            settle(app, panel)
            assert panel.current_task["state"] == "ready" and panel.result.currentData() == "aisle"
            assert len(panel.rows) == 204 and verify_geometry(doc)["revision"] == digest(model)
            panel.resize(1250, 735)
            app.processEvents()
            panel.grab().save(str(folder / "aisle.png"))
            panel.resize(720, 464)
            app.processEvents()
            panel.grab().save(str(folder / "aisle-small.png"))
            panel.quick.only_selected.click()
            assert panel.recipe()["views"] == ["overview"] and panel.recipe()["focus"] == "west-bay-1"
            assert panel.angle.isEnabled() and panel.lens.isEnabled()
            panel.close()
    finally:
        App.closeDocument(doc.Name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    app = Qt.QApplication.instance() or Qt.QApplication([])
    if os.name == "nt" and app.platformName() == "offscreen":
        # Qt's offscreen platform does not enumerate the Windows font registry.
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
            QtGui.QFontDatabase.addApplicationFont(str(Path(os.environ["WINDIR"]) / "Fonts" / name))
        app.setFont(QtGui.QFont("Microsoft YaHei UI", 10))
        app.setStyle("Fusion")
    # A standalone FreeCAD interpreter has no main window to provide the user's language.
    Gui.getLocale = lambda: "Chinese (Simplified)"
    win = Qt.QMainWindow()
    theme.apply(win)
    doc = new_document(kitchen())
    revision = verify_geometry(doc)["revision"]
    worker = lambda: os.environ["FORMAMILL_WORKER"]
    outputs = Outputs(win, worker, folder / "测试出图")
    service = Service(NativeHost({}), Journal(folder / "journal.sqlite"), outputs=outputs)
    binding = service.bind(doc)
    check_small_layout(service, app, win, binding, folder)
    dialog = show_studio(win, service, binding)
    app.processEvents()
    assert dialog.operation, dialog.status.text()
    assert wait(app, outputs, dialog.operation)["state"] == "ready"
    dialog._poll()
    app.processEvents()
    assert not dialog.pixmap.isNull() and dialog.pixmap.width() == 768
    dialog.grab().save(str(folder / "studio.png"))
    assert not dialog.tabs.isVisible() and dialog.quick.isVisible()
    check_quick_controls(app, dialog, folder)
    dialog.toggle.click()
    dialog.findChild(Qt.QToolButton, "FMRender_studio").click()
    assert not dialog.decor.isChecked() and not dialog.decor.isEnabled()
    dialog.presets.buttons()[0].click()
    dialog.tabs.setCurrentIndex(1)
    dialog.angle.setValue(4)
    sample = Path("formamill/render/assets/walnut_veneer-Diffuse.jpg").resolve()
    with patch.object(Qt.QFileDialog, "getOpenFileName", return_value=(str(sample), "")):
        dialog.sample_button.click()
    dialog.sample_width.setValue(1800)
    dialog.rough.setValue(35)
    assert dialog.recipe()["sample_width_mm"] == 1800
    dialog.preview.click()
    assert dialog.operation, dialog.status.text()
    assert wait(app, outputs, dialog.operation)["state"] == "ready"
    dialog._poll()
    app.processEvents()
    assert not dialog.pixmap.isNull() and dialog.pixmap.width() == 768
    dialog.grab().save(str(folder / "materials.png"))
    dialog.views["detail"].setChecked(True)
    dialog.mask.setChecked(True)
    dialog.artwork = Path("formamill/render/assets/persimmons.jpg").resolve()
    dialog.final.trigger()
    task = wait(app, outputs, dialog.operation)
    dialog._poll()
    assert task["state"] == "ready" and len(task["artifacts"]) >= 6
    assert task["custom_sample"] and (dialog.folder.parent / "sample").read_bytes() == sample.read_bytes()
    dialog.result.setCurrentIndex(dialog.result.findData("detail"))
    app.processEvents()
    assert dialog.pixmap.width() == 1920
    with patch.object(Qt.QFileDialog, "getSaveFileName", return_value=(str(folder / "特写.png"), "")):
        dialog.save_button.click()
    assert (folder / "特写.png").read_bytes() == (dialog.folder / "detail.png").read_bytes()
    assert task["custom_artwork"] and (dialog.folder.parent / "artwork").exists()
    dialog.tabs.setCurrentIndex(2)
    app.processEvents()
    dialog.grab().save(str(folder / "lighting.png"))
    dialog.tabs.setCurrentIndex(3)
    dialog.result.setCurrentIndex(dialog.result.findData("overview-mask"))
    app.processEvents()
    dialog.grab().save(str(folder / "ai.png"))
    with patch.object(Qt.QFileDialog, "getExistingDirectory", return_value=str(folder)), \
            patch.object(QtGui.QDesktopServices, "openUrl"):
        dialog.export_ai.click()
    exported = Path(dialog.status.text())
    assert {p.name for p in exported.iterdir()} == {"product.png", "mask.png", "prompt.txt"}
    assert (exported / "product.png").read_bytes() == (dialog.folder / "overview.png").read_bytes()
    assert "1920 × 1080" in (exported / "prompt.txt").read_text(encoding="utf-8")
    example = Path("formamill/render/assets/hills.jpg").resolve()
    with patch.object(Qt.QFileDialog, "getOpenFileName", return_value=(str(example), "")):
        dialog.import_ai.click()
    composite = dialog.findChild(Qt.QDialog, "FMRenderComposite")
    assert composite, dialog.status.text()
    app.processEvents()
    composite.original.click()
    assert not composite.save.isEnabled()
    composite.original.click()
    with patch.object(Qt.QFileDialog, "getSaveFileName", return_value=(str(folder / "合成图.png"), "")):
        composite.save.click()
    import numpy as np
    from PIL import Image
    before = np.array(Image.open(exported / "product.png"))
    after = np.array(Image.open(folder / "合成图.png").convert("RGB"))
    mask = np.array(Image.open(exported / "mask.png"))
    assert (mask == 255).any() and (before[mask == 255] == after[mask == 255]).all()
    assert (before[mask == 0] != after[mask == 0]).any()
    composite.zoom.setValue(135)
    composite._move(.10, -.08)
    assert composite.finish.isActive()
    with patch.object(Qt.QFileDialog, "getSaveFileName", return_value=(str(folder / "移动背景.png"), "")):
        composite.save.click()
    moved = np.array(Image.open(folder / "移动背景.png").convert("RGB"))
    assert (before[mask == 255] == moved[mask == 255]).all()
    assert (after[mask == 0] != moved[mask == 0]).any()
    composite.reset.click()
    assert composite.zoom.value() == 100 and composite.centre == (.5, .5)
    composite.close()
    app.processEvents()
    with patch("formamill.ui.views.render_online.generate_room", return_value=example.read_bytes()) as generate:
        dialog.generate_ai.click()
        app.processEvents()
        prompt = dialog.findChild(Qt.QDialog, "FMGenerateRoom")
        assert prompt and prompt.isVisible() and not generate.called
        prompt.grab().save(str(folder / "room-request.png"))
        prompt.prompt.setPlainText("   ")
        prompt.send.click()
        assert not generate.called
        prompt.prompt.setPlainText("白色石材墙，原木色地板。")
        prompt.secret.setText("EXAMPLE_KEY")
        prompt.send.click()
        prompt.send.click()
        assert prompt.timer.isActive() and not prompt.secret.text()
        composite = prompt.parentWidget()
        deadline = time.monotonic() + 10
        while not composite.save_room.isVisible():
            app.processEvents()
            assert time.monotonic() < deadline
            time.sleep(.02)
        generate.assert_called_once()
        assert generate.call_args.args == ("白色石材墙，原木色地板。", "16:9")
        assert generate.call_args.kwargs["api_key"] == "EXAMPLE_KEY"
        assert composite.result.size() == composite.hero.size()
        with patch.object(Qt.QFileDialog, "getSaveFileName", return_value=(str(folder / "空房间.png"), "")):
            composite.save_room.click()
        assert Image.open(folder / "空房间.png").size == Image.open(example).size
        app.processEvents()
        composite.new_room.click()
        app.processEvents()
        prompt = composite.findChild(Qt.QDialog, "FMGenerateRoom")
        assert prompt.isVisible()
        stop = prompt.stop
        prompt.cancel.click()
        assert stop.is_set()
        generate.assert_called_once()
        composite.close()
    recipe = folder / "配方.json"
    with patch.object(Qt.QFileDialog, "getSaveFileName", return_value=(str(recipe), "")):
        dialog._save_settings()
    assert json.loads(recipe.read_bytes()) == task["settings"]
    with patch.object(Qt.QFileDialog, "getOpenFileName", return_value=(str(recipe), "")):
        dialog._open_settings()
    assert dialog.loaded.operation is None and not dialog.loaded.sample and not dialog.loaded.artwork
    dialog.loaded.close()
    reopened = show_studio(win, service, binding, task["settings"], previous=task)
    assert reopened.recipe() == task["settings"] and reopened.sample.is_file() and reopened.artwork.is_file()
    reopened.close()
    assert verify_geometry(doc)["revision"] == revision
    dialog.preview.click()
    dialog.stop.click()
    assert wait(app, outputs, dialog.operation)["state"] == "canceled"
    dialog._poll()
    active = set(dialog.drafts)
    dialog.close()
    app.processEvents()
    assert not active.intersection(outputs.tasks)
    same = show_studio(win, service, binding)
    assert same.operation is None and same.current_task == task
    same.close()
    service.grant("photo-client", binding["document"])
    request = {**binding, "settings": {"views": ["overview"], "preset": "boutique", "quality": "preview"}}
    assert service.invoke("render", request, "photo-client")["error"]["code"] == "APPROVAL_REQUIRED"
    service.authorize_action("photo-client", "render", request)
    started = service.invoke("render", request, "photo-client")["data"]
    assert "destination" not in started
    remote = wait(app, outputs, started["operation"])
    assert remote["state"] == "ready"
    preview = next(a for a in remote["artifacts"] if a["mime_type"] == "image/jpeg")
    result = service.invoke("read_artifact", {"artifact": preview["artifact"]}, "photo-client")["data"]
    assert result["image"]["mime_type"] == "image/jpeg" and result["next_offset"] is None
    assert not service.invoke("read_artifact", {"artifact": preview["artifact"]})["ok"]
    assert verify_geometry(doc)["revision"] == revision == digest(kitchen())
    assert Outputs(win, worker, outputs.folder).tasks[task["operation"]]["state"] == "ready"
    mcp = check_mcp(service, app, win, binding)
    native = check_native_cutout(app, service)
    check_aisle(app, win, service, folder)
    print(json.dumps({"revision": revision, "desktop": task["operation"], "client": remote["operation"],
                      "mcp": mcp, "native_cutout": native,
                      "parts": len(verify_geometry(doc)["parts"]), "preview_bytes": preview["size"]}))
    App.closeDocument(doc.Name)


if __name__ == "__main__":
    main()
