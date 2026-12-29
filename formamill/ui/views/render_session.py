"""A studio window's draft queue, short-lived cache and explicit Save action."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from tempfile import mkdtemp

from PySide6 import QtCore, QtWidgets as Qt

from .render_widgets import tr


def copy_output(source, dest, expected=None):
    """Commit only a complete, verified photo. Never leave a partial file at the requested name."""
    data = source.read_bytes()
    if expected and sha256(data).hexdigest() != expected:
        raise ValueError(tr("The original changed. Render again.", "原图有变动，请重新出图。", "原圖有變動，請重新算圖。"))
    target = QtCore.QSaveFile(str(dest))
    if not target.open(QtCore.QIODevice.WriteOnly) or target.write(data) != len(data) or not target.commit():
        raise OSError(target.errorString())


def signature(path):
    if not path or not path.exists():
        return None
    stat = path.stat()
    return str(path.resolve()), stat.st_mtime_ns, stat.st_size


class RenderSession:
    """Mixin for Studio. Keep a single worker per window and coalesce quick successive choices."""

    def _key(self, recipe):
        art = signature(self.artwork) if recipe["decor"] else None
        sample = signature(self.sample) if "sample_width_mm" in recipe else None
        return json.dumps(recipe, sort_keys=True), art, sample

    def _auto(self):
        self.delay.stop()
        if self.timer.isActive():
            self.refresh_pending = self.draft
            return
        self.refresh_pending = False
        self.launch(True)

    def _cancel(self):
        self.delay.stop()
        self.refresh_pending = False
        self.requested = None
        self.after_render = None
        self.queue_final = False
        if self.timer.isActive():
            self.service.invoke("cancel", {"operation": self.operation})

    def _release(self, *_):
        self.delay.stop()
        self.timer.stop()
        for oid in self.drafts:
            self.service.outputs.release_preview(oid)
        self.drafts.clear()
        self.cache.clear()

    def _check_binding(self):
        active = self.service.host.active()
        if not active or self.service.bind(active) != self.binding:
            raise ValueError(tr("This design changed. Open Render again for the current revision.",
                                "工程已经变更，请重新打开渲染窗口。", "工程已經變更，請重新開啟算圖視窗。"))

    def _save_final(self):
        try:
            self._check_binding()
            recipe = self.recipe()
            many = len(recipe["views"]) > 1
            if many:
                path = Qt.QFileDialog.getExistingDirectory(self, self.save_final.text())
            else:
                name = recipe["views"][0] + ".png"
                path, _ = Qt.QFileDialog.getSaveFileName(self, self.save_final.text(), name, "PNG (*.png)")
            if not path:
                return
            dest = Path(path).resolve()
            if not many and dest.suffix.lower() != ".png":
                raise ValueError(tr("Use the .png extension.", "请使用 .png 后缀。", "請使用 .png 副檔名。"))
            if self.folder and dest.is_relative_to(self.folder.parent.resolve()):
                raise ValueError(tr("Choose a location outside the render folder.", "请将成片保存到渲染文件夹之外。",
                                    "請將成品儲存至算圖資料夾之外。"))
            self._check_binding()
            self.requested = (dest, signature(dest), self._key(recipe))
            self.delay.stop()
            self.refresh_pending = False
            if self.timer.isActive():
                # The user has already chosen a destination. Prioritise the full image over the draft.
                self.queue_final = True
                self._lock(True)
                self.service.invoke("cancel", {"operation": self.operation})
                return
            if self.current_task and self.current_key == self.requested[2] and not self.current_task.get("temporary"):
                self._deliver(self.current_task)
            else:
                self.launch(False)
        except (ValueError, OSError, RuntimeError) as exc:
            self.requested = None
            self.after_render = None
            self.status.setText(str(exc))

    def _deliver(self, task):
        dest, original, key = self.requested
        self.requested = None
        if key != self.current_key:
            raise ValueError(tr("Settings changed. Save again.", "设置已变化，请重新保存。", "設定已改變，請重新儲存。"))
        recipe = task["settings"]
        files = {a["name"]: a["sha256"] for a in task["artifacts"]}
        if len(recipe["views"]) > 1:
            output = Path(mkdtemp(prefix="FormaMill-", dir=dest))
            for name, checksum in files.items():
                if name.endswith(".png"):
                    copy_output(self.folder / name, output / name, checksum)
            label = output.name
            self.saved = output
        else:
            if original != signature(dest):
                raise ValueError(tr("The file changed while rendering. Choose a new filename.",
                                    "出图期间目标文件有变动，请另选文件名。", "出圖期間目標檔案有變動，請另選檔名。"))
            name = recipe["views"][0] + ".png"
            copy_output(self.folder / name, dest, files[name])
            label = dest.name
            self.saved = dest.parent
        self.reveal.show()
        self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + label)
        self.status.setToolTip(str(self.saved))

    def _lock(self, locked):
        for control in (self.tabs, self.toggle, self.styles, self.explore, self.quick, self.quick.shots,
                        self.save_final, *self.presets.buttons()):
            control.setDisabled(locked)

    def launch(self, draft):
        self.delay.stop()
        self.refresh_pending = False
        if self.timer.isActive():
            if draft and self.draft:
                self.refresh_pending = True
            return
        try:
            self._check_binding()
            r = self.recipe()
            if draft:
                r.update(quality="preview", views=r["views"][:1], product_mask=False)
            key = self._key(r)
            if draft and (oid := self.cache.get(key)):
                cached = self.service.outputs.tasks.get(oid)
                if cached and cached["state"] == "ready":
                    self.show_result(cached)
                    return
            if self.requested and key != self.requested[2]:
                raise ValueError(tr("Settings changed. Save again.", "设置已变化，请重新保存。", "設定已改變，請重新儲存。"))
            task = self.service.render_local(self.binding, r, self.artwork if r["decor"] else None,
                                             self.sample if "sample_width_mm" in r else None, temporary=draft)
        except (ValueError, OSError, RuntimeError) as exc:
            self.requested = None
            self.after_render = None
            self.status.setText(str(exc))
            self._lock(False)
            return
        self.operation = task["operation"]
        self.draft, self.worker_key = draft, key
        if draft:
            self.drafts.add(self.operation)
        self.busy.show()
        self._lock(not draft)
        self.preview.setDisabled(True)
        self.final.setDisabled(True)
        self.prepare_ai.setDisabled(not draft)
        self.stop.show()
        self.status.setText(tr("Updating preview…", "正在更新预览…", "正在更新預覽…") if draft else
                            tr("Creating the full image…", "正在生成成片…", "正在產生成品…"))
        self.timer.start()

    def _poll(self):
        if not self.timer.isActive():
            return
        task = self.service.outputs.tasks[self.operation]
        if task["state"] in ("running", "canceling"):
            return
        self.timer.stop()
        self.busy.hide()
        self._lock(False)
        self.preview.setEnabled(True)
        self.final.setEnabled(True)
        self.prepare_ai.setEnabled(True)
        self.stop.hide()
        if self.draft and task["state"] == "ready":
            self.cache[self.worker_key] = self.operation
            while len(self.cache) > 6:
                oid = self.cache.pop(next(iter(self.cache)))
                self.drafts.discard(oid)
                self.service.outputs.release_preview(oid)
        if self.queue_final:
            self.queue_final = False
            self.launch(False)
            return
        if self.refresh_pending and self.draft:
            self._auto()
            return
        if task["state"] == "ready":
            try:
                self.show_result(task)
                self.current_key = self.worker_key
                if self.requested:
                    self._deliver(task)
                if self.after_render:
                    action, self.after_render = self.after_render, None
                    action()
            except (OSError, ValueError) as exc:
                self.requested = None
                self.after_render = None
                self.status.setText(str(exc))
        else:
            self.requested = None
            self.after_render = None
            if task["state"] == "canceled":
                self.status.setText(tr("Canceled", "已取消"))
            else:
                self.status.setText(tr("Render failed. See the worker log.", "渲染失败，请查看任务日志。",
                                       "算圖失敗，請查看工作日誌。") + "\n" + str(Path(task["destination"]) / "worker.log"))
