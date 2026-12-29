"""FreeCAD adapter, queued loopback requests, and revision-bound desktop workers."""
from base64 import b64encode
from concurrent.futures import Future, TimeoutError
from hashlib import file_digest
import json
from time import time
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

import FreeCAD as App
import FreeCADGui as Gui
from PySide6 import QtCore, QtWidgets as Qt

from .agent_service import READ_LIMIT, Journal, Service, ToolError, failure
from .domain import digest, encode
from .render.checks import passes
from .freecad_host import ROOT as PROJECT_ROOT, apply_project, new_document, read_project, render_input, verify_geometry
from .storage import save
from .worker import environment

PACKAGE = Path(__file__).resolve().parents[1]
DRAFTS_KEPT = 5


def profile_path():
    if override := os.environ.get("FORMAMILL_PREFERENCES_DIR"):
        return Path(override)
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "FormaMill"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "FormaMill"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "formamill"


class NativeHost:
    def __init__(self, portable):
        self.portable = portable

    documents = staticmethod(lambda: App.listDocuments().values())
    active = staticmethod(lambda: App.ActiveDocument)
    name = staticmethod(lambda doc: doc.Name)
    create = staticmethod(new_document)
    read = staticmethod(read_project)
    verify = staticmethod(verify_geometry)
    render_input = staticmethod(render_input)

    @staticmethod
    def canvas_view():
        """World-space right-handed camera basis. Capture only orientation, never a screen image."""
        gui = Gui.activeDocument() if hasattr(Gui, "activeDocument") else None
        view = gui.activeView() if gui else None
        if not view or not hasattr(view, "getCameraOrientation"):
            return None
        rotation = view.getCameraOrientation()
        def rotate(axis):
            point = rotation.multVec(App.Vector(*axis))
            return [point.x, point.y, point.z]
        return {"back": rotate((0, 0, 1)), "up": rotate((0, 1, 0)),
                "orthographic": view.getCameraType() == "Orthographic"}

    @staticmethod
    def apply(doc, p, label, *, marker=None):
        apply_project(doc, p, label, marker=marker, verify=True)

    @staticmethod
    def marker(doc):
        return getattr(doc.getObject(PROJECT_ROOT), "LastAssistantOperation", None)

    @staticmethod
    def selection(doc):
        objects = Gui.Selection.getSelection(doc.Name)
        instances, boards = [], []
        for obj in objects:
            pid = getattr(obj, "PartID", None)
            iid = getattr(obj, "InstanceID", None) or (pid.split("/", 1)[0] if pid else None)
            if iid and iid not in instances:
                instances.append(iid)
            if pid:
                boards.append(pid)
        return {"instances": instances, "boards": boards}

    @staticmethod
    def highlight(doc, ids):
        Gui.Selection.clearSelection()
        for obj in doc.Objects:
            if getattr(obj, "InstanceID", None) in ids:
                Gui.Selection.addSelection(doc.Name, obj.Name)

    @staticmethod
    def history(doc, action):
        if not (doc.UndoCount if action == "undo" else doc.RedoCount):
            raise ToolError("NO_HISTORY", f"No native {action} is available.")
        getattr(doc, action)()
        doc.recompute()

    def autosave(self, doc, p):
        known = self.portable.get(doc.Name)
        if known and known[2] == doc:
            save(known[0], p, expected_revision=known[1], autosave=True)
            return "saved"
        return "no_portable_destination"

    def save(self, doc, p):
        known = self.portable.get(doc.Name)
        result = {"portable_save": "not_assigned", "native_save": "not_assigned"}
        if known and known[2] == doc:
            try:
                revision = save(known[0], p, expected_revision=known[1])
                self.portable[doc.Name] = (known[0], revision, doc)
                result["portable_save"] = "saved"
            except Exception:
                result["portable_save"] = "failed"
        if doc.FileName:
            try:
                result["native_save"] = "failed" if doc.save() is False else "saved"
            except Exception:
                result["native_save"] = "failed"
        return result


class DocumentObserver:
    def __init__(self, service, portable, on_close):
        self.service, self.portable, self.on_close = service, portable, on_close
        self.active = App.ActiveDocument

    def slotChangedObject(self, obj, prop):
        if prop in {"ProjectJSON", "Revision", "Shape", "PartID", "PartJSON", "Placement", "ShapeDigest"}:
            self.service.event(obj.Document)

    def slotCreatedObject(self, obj):
        self.service.event(obj.Document)

    def slotDeletedObject(self, obj):
        self.service.event(obj.Document)

    # FreeCAD 1.1 calls slotUndo/slotRedo without a document; the active document is the one undone.
    def slotUndo(self, doc=None):
        self.service.event(doc if doc is not None else App.ActiveDocument)

    def slotRedo(self, doc=None):
        self.service.event(doc if doc is not None else App.ActiveDocument)

    def slotActivateDocument(self, doc):
        if self.active and self.active != doc:
            try:
                self.service.event(self.active)
            except ReferenceError:
                pass
        self.active = doc

    def slotDeletedDocument(self, doc):
        self.portable.pop(doc.Name, None)
        if self.active == doc:
            self.active = None
        self.service.closed(doc)
        self.on_close()


class MainQueue(QtCore.QObject):
    received = QtCore.Signal(object)

    def __init__(self, service, parent):
        super().__init__(parent)
        self.service = service
        self.enabled = True
        self.received.connect(self.dispatch, QtCore.Qt.ConnectionType.QueuedConnection)

    def invoke(self, name, args, session):
        if not self.enabled:
            return failure("NOT_CONNECTED", "The FormaMill workbench is inactive.", True)
        pending = Future()
        self.received.emit((pending, name, args, session))
        try:
            return pending.result(timeout=16)
        except TimeoutError:
            if pending.cancel():
                return failure("MAIN_THREAD_BUSY", "FormaMill is busy. Try again.", True)
            return failure("RESULT_UNKNOWN", "Check operation status before attempting this action again.", True)

    @QtCore.Slot(object)
    def dispatch(self, call):
        pending, name, args, session = call
        if pending.set_running_or_notify_cancel():
            pending.set_result(self.service.invoke(name, args, session) if self.enabled else
                               failure("NOT_CONNECTED", "The FormaMill workbench is inactive.", True))


class Outputs:
    """Workers own snapshots; no output path ever comes from a tool caller."""
    def __init__(self, parent, worker, folder):
        self.parent, self.worker, self.folder = parent, worker, folder
        self.tasks, self.artifacts = {}, {}
        self._previews = {}
        if self.folder.is_dir():
            for receipt in self.folder.glob("*/receipt.json"):
                try:
                    task = json.loads(receipt.read_text(encoding="utf-8"))
                    if task["operation"] != receipt.parent.name or task["owner"] != "desktop":
                        continue
                    if task["state"] in {"running", "canceling"}:
                        task["state"] = "unknown"
                    task["native"], task["process"] = None, None
                    # Removable volumes can have a different drive letter on the next launch.
                    task["destination"] = str(receipt.parent)
                    self.tasks[task["operation"]] = task
                    for item in task["artifacts"]:
                        path = receipt.parent / ("render" if task["action"] == "render" else "") / item["name"]
                        if path.resolve().is_relative_to(receipt.parent) and path.is_file():
                            self.artifacts[item["artifact"]] = (task, path, item["mime_type"], item["sha256"])
                except (OSError, KeyError, ValueError, TypeError):
                    continue

    def _persist(self, task):
        if task.get("temporary"):
            return
        payload = {k: v for k, v in task.items() if k not in {"native", "process"}}
        folder = self.folder / task["operation"]
        temporary = folder / "receipt.tmp"
        temporary.write_text(encode(payload), encoding="utf-8")
        temporary.replace(folder / "receipt.json")

    def _record(self, task, path, media):
        aid = uuid4().hex
        with path.open("rb") as stream:
            sha = file_digest(stream, "sha256").hexdigest()
        self.artifacts[aid] = (task, path, media, sha)
        return {"artifact": aid, "name": path.name, "size": path.stat().st_size, "mime_type": media, "sha256": sha}

    def release_preview(self, oid):
        """Only a local, short-lived draft can be discarded. Saved outputs keep their receipts."""
        if oid not in self._previews:
            return
        task = self.tasks[oid]
        if task["process"] is not None:
            task["release"] = True
            task["state"] = "canceling"
            task["process"].kill()
            return
        for item in task["artifacts"]:
            self.artifacts.pop(item["artifact"], None)
        del self.tasks[oid]
        self._previews.pop(oid).cleanup()

    def start(self, action, owner, doc, project, binding, compiled, *, recipe=None, artwork=None,
              sample=None, temporary=False):
        limit = 1 if os.environ.get("FORMAMILL_LOW_SPACE") == "1" else 2
        if sum(task["state"] in {"running", "canceling"} for task in self.tasks.values()) >= limit:
            raise ToolError("WORKER_BUSY", "Wait for a current output or cancel it.", True)
        if action == "render" and compiled["revision"] != binding["revision"]:
            raise ToolError("STALE_DOCUMENT", "The project changed before rendering.")
        exe = self.worker()
        if action == "look":             # drafts are for looking, not for keeping
            old = [oid for oid in self._previews if self.tasks[oid]["owner"] == owner and self.tasks[oid]["action"] == "look"]
            for oid in old[:-DRAFTS_KEPT]:
                self.release_preview(oid)
        oid = uuid4().hex
        if temporary:
            if recipe["quality"] != "preview" or action != "look" and (action != "render" or owner != "desktop"):
                raise ToolError("INVALID_INPUT", "Only local previews may use temporary output.")
            directory = TemporaryDirectory(prefix="FormaMill-preview-", ignore_cleanup_errors=True)
            folder = Path(directory.name)
        else:
            folder = self.folder / oid
            folder.mkdir(parents=True, mode=0o700)
        # Keep inputs and partial outputs on the same drive until validation. The parent cleans
        # them up even on cancellation, when a killed worker cannot remove its own files.
        scratch = TemporaryDirectory(dir=folder, prefix="work-", ignore_cleanup_errors=True)
        work = Path(scratch.name)
        try:
            if action == "export_job":
                snapshot = work / "project.FCStd"
                doc.saveCopy(str(snapshot))
                inp = work / "project.json"
                inp.write_text(encode(project), encoding="utf-8")
                output = work / "reference-job.zip"
                args = ["-m", "formamill.job", str(inp), str(output), "--native", str(snapshot)]
            else:
                inp = work / "bom.json"
                inp.write_text(encode(compiled), encoding="utf-8")
                config = work / "settings.json"
                config.write_text(encode(recipe), encoding="utf-8")
                output = work / "render"
                args = ["-m", "formamill.render", str(inp), str(output), "--settings", str(config)]
                for name, image in (("artwork", artwork), ("sample", sample)):
                    if image is None:
                        continue
                    if owner != "desktop" or not image.is_file() or image.stat().st_size > 24 * 1024 * 1024:
                        raise ToolError("INVALID_INPUT", "Choose a local image up to 24 MiB.")
                    # The studio reuses custom images for a later edit or retry.
                    snapshot = folder / name
                    shutil.copyfile(image, snapshot)
                    args.extend(["--" + name, str(snapshot)])
        except Exception:
            scratch.cleanup()
            if temporary:
                directory.cleanup()
            else:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        process = QtCore.QProcess(self.parent)
        process.setWorkingDirectory(str(PACKAGE))
        process.setProcessEnvironment(environment())
        process.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        process.setStandardOutputFile(str(folder / "worker.log"))
        task = self.tasks[oid] = {"owner": owner, "native": doc, "process": process, "operation": oid, **binding,
                                  "action": action, "state": "running", "artifacts": [],
                                  # What the output entry shows: when, which cut-list scope, and where it is kept.
                                  "started_at": time(), "scope": project.get("manufacturing_scope"),
                                  "destination": str(folder)}
        if action == "look":
            task["settings"] = recipe
            task["draft"] = compiled["revision"] != binding["revision"]
        elif action == "render":
            task["settings"] = recipe
            task["custom_artwork"] = artwork is not None
            task["custom_sample"] = sample is not None
        if temporary:
            self._previews[oid] = directory
            task["temporary"] = True
        try:
            self._persist(task)
        except OSError:
            del self.tasks[oid]
            process.deleteLater()
            scratch.cleanup()
            shutil.rmtree(folder, ignore_errors=True)
            raise

        def finish(code, _status=None):
            if task["process"] is None:
                return
            try:
                if task["state"] != "canceling":
                    task["state"] = "failed"
                    if code == 0 and output.exists():
                        if action == "export_job":
                            with ZipFile(output) as archive:
                                manifest = json.loads(archive.read("manifest.json"))
                            files = [(output, "application/zip")]
                        else:
                            manifest = json.loads((output / "render-manifest.json").read_text(encoding="utf-8"))
                            if (manifest["manufacturing_digest"] != compiled["manufacturing_digest"]
                                    or manifest["input_sha256"] != digest(compiled)
                                    or manifest["settings_sha256"] != digest(recipe)
                                    or set(manifest["views"]) != set(recipe["views"])):
                                raise ValueError("Render snapshot mismatch.")
                            files = []
                            for view in recipe["views"]:
                                info = manifest["views"][view]
                                expected = [(".png", "image/png", "sha256"),
                                            ("-preview.jpg", "image/jpeg", "preview_sha256")]
                                if recipe["product_mask"]:
                                    expected.append(("-mask.png", "image/png", "mask_sha256"))
                                    if "foreground" in info:
                                        expected.append(("-foreground.png", "image/png", "foreground_sha256"))
                                if action == "look":
                                    expected = [("-labels.jpg", "image/jpeg", "labels_sha256")]
                                    task["facts"], task["passes"] = info["facts"], passes(info["facts"])
                                for suffix, media, key in expected:
                                    path = output / (view + suffix)
                                    with path.open("rb") as stream:
                                        if file_digest(stream, "sha256").hexdigest() != info[key]:
                                            raise ValueError("Render checksum mismatch.")
                                    files.append((path, media))
                        if manifest["revision"] != compiled["revision"]:
                            raise ValueError("Output revision mismatch.")
                        if files:
                            output.replace(folder / output.name)
                            task["artifacts"] = [self._record(task, folder / path.relative_to(work), media)
                                                 for path, media in files]
                            task["state"] = "ready"
                else:
                    task["state"] = "canceled"
            except (OSError, ValueError, KeyError, TypeError, BadZipFile):
                task["state"] = "failed"
                task["artifacts"] = []
            finally:
                scratch.cleanup()
                task["process"] = None
                process.deleteLater()
                try:
                    self._persist(task)
                except OSError:
                    task["state"] = "failed"
                if task.get("release"):
                    self.release_preview(oid)

        process.finished.connect(finish)
        # For a crash or cancellation wait for finished, after the worker has released its files.
        process.errorOccurred.connect(lambda error: finish(1) if error == QtCore.QProcess.ProcessError.FailedToStart else None)
        process.start(str(exe), args)
        return self.public(task)

    def public(self, task):
        result = {k: v for k, v in task.items() if k not in {"owner", "process", "native"}}
        try:
            result["stale"] = digest(read_project(task["native"])) != task["revision"]
        except Exception:
            result["stale"] = True
        if task["owner"] != "desktop":
            result.pop("destination", None)
        return result

    def query(self, name, owner, args):
        if name == "read_artifact":
            entry = self.artifacts.get(args["artifact"])
            if not entry or entry[0]["owner"] != owner:
                raise ToolError("ARTIFACT_NOT_FOUND", "No matching artifact belongs to this connection.")
            task, path, media, sha = entry
            offset = args.get("offset", 0)
            size = path.stat().st_size
            if offset > size:
                raise ToolError("INVALID_OFFSET", "The requested offset exceeds the artifact size.")
            with path.open("rb") as stream:
                stream.seek(offset)
                content = stream.read(args.get("length", READ_LIMIT))
            result = {"artifact": args["artifact"], "revision": task["revision"], "offset": offset, "size": size,
                      "next_offset": offset + len(content) if offset + len(content) < size else None,
                      "base64": b64encode(content).decode("ascii"), "mime_type": media, "sha256": sha,
                      "stale": self.public(task)["stale"]}
            if media.startswith("image/") and len(content) == size:
                result["image"] = {"mime_type": media, "data": result["base64"]}
            return result
        task = self.tasks.get(args["operation"])
        if not task or task["owner"] != owner:
            raise ToolError("OPERATION_NOT_FOUND", "No matching operation belongs to this connection.")
        if name == "cancel" and task["state"] == "running":
            task["state"] = "canceling"
            task["process"].kill()
        return self.public(task)

    def close(self):
        for task in list(self.tasks.values()):
            if task["process"] is not None:
                task["state"] = "canceling"
                task["process"].kill()


def create_service(window, actions):
    profile = profile_path() / "design-assistant"
    destination = os.environ.get("FORMAMILL_OUTPUT_DIR")
    outputs = Outputs(window, actions._worker, Path(destination).resolve() if destination else profile / "artifacts")
    service = Service(NativeHost(actions.portable), Journal(profile / "operations.sqlite"), outputs=outputs)
    return service, profile
