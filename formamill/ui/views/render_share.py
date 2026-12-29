"""Make a file a customer can open: a tour to walk through, or a photo to relight and repaint. Nothing is sent anywhere."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets as Qt

from ...desktop_locale import language_code
from ...domain import encode
from ...quotation import estimate
from ...render import offer
from .living_view import LivingView
from .render_jobs import JobWindow, copy_folder, open_path, save_folder, section, slider
from .render_session import copy_output
from .render_widgets import combo, plain, title, tr
from .tour_view import PhoneWindow, cover, describe_tour

LIGHT = {"daylight": ("Daylight", "日光", "日光"), "ceiling": ("Ceiling", "顶灯", "頂燈"),
         "cabinet": ("Cabinet lights", "柜内灯带", "櫃內燈帶"), "lamps": ("Lamps", "灯具", "燈具"),
         "file": ("Lights in the file", "文件中的灯", "檔案中的燈")}


def file_language():
    return {"zh-Hans": "zh", "zh-Hant": "zh-Hant"}.get(language_code(), "en")


def describe_contents(found):
    """What a customer can read in the file, in one short paragraph for the person who is about to share it."""
    rows = [tr(f"Pictures: {found['pictures']}.", f"图片 {found['pictures']} 张。", f"圖片 {found['pictures']} 張。")]
    if found["customer_choices"]:
        names = "、".join(found["customer_choices"]) if language_code() != "en" else ", ".join(found["customer_choices"])
        rows.append(tr(f"The customer can change: {names}.", f"客户可更换：{names}。", f"客戶可更換：{names}。"))
    names = [*found["part_names"], *found["finish_names"]]
    if names:
        shown = ", ".join(names[:8]) + (" …" if len(names) > 8 else "")
        rows.append(tr(f"It contains names: {shown}", f"包含名称：{shown}", f"包含名稱：{shown}"))
    else:
        rows.append(tr("No part names.", "不含板件名称。", "不含板件名稱。"))
    rows.append(tr("Sizes are included.", "包含尺寸。", "包含尺寸。") if found["sizes"] else tr("No sizes.", "不含尺寸。", "不含尺寸。"))
    rows.append(found["note"] or tr("No price.", "不含价格。", "不含價格。"))
    return " ".join(rows)


class ShareWindow(JobWindow):
    def __init__(self, studio, kind="tour"):
        self.studio, self.service, self.binding = studio, studio.service, studio.binding
        super().__init__(studio, self.service.outputs.worker(), tr("Interactive file", "互动文件", "互動檔案"), "FMShare")
        self.setWindowModality(QtCore.Qt.WindowModal)     # one worker at a time for this design
        self.compiled, self.recipe = studio.compiled, studio.recipe()
        self.folder = self.found = self.view = None
        self.stack = Qt.QStackedWidget()
        self.poster = Qt.QLabel(alignment=QtCore.Qt.AlignCenter)
        self.poster.setWordWrap(True)
        self.poster.setMinimumSize(260, 190)
        self.stack.addWidget(self.poster)
        self.left.addWidget(self.stack, 1)
        self.pages = combo([], None, "sharePages")
        self.pages.hide()
        self.pages.currentIndexChanged.connect(lambda n: self.view and n >= 0 and self._page(n))
        self.left.addWidget(self.pages)

        self.options = Qt.QWidget()
        form = Qt.QVBoxLayout(self.options)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        self.side.addWidget(self.options)
        self.kind = Qt.QComboBox(objectName="FMShareKind")
        self.kind.addItem(tr("Tour to walk through", "可走动的漫游", "可走動的漫遊"), "tour")
        self.kind.addItem(tr("One photo to relight and repaint", "可调灯光、换饰面的单张照片", "可調燈光、換飾面的單張照片"), "living")
        self.kind.setCurrentIndex(self.kind.findData(kind))
        self.kind.currentIndexChanged.connect(self._kind)
        form.addWidget(self.kind)
        self.name = Qt.QLineEdit(tr("Design preview", "设计预览", "設計預覽"))
        self.name.setMaxLength(80)
        self.name.setAccessibleName(tr("Title", "标题", "標題"))
        form.addWidget(section(tr("Title in the file", "文件标题", "檔案標題")))
        form.addWidget(self.name)
        story = (self.compiled.get("visual") or {}).get("staging", {}).get("tour", {})
        self.story = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.story)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(self.story)
        rows.addWidget(section(tr("Places to stop", "停留位置", "停留位置")))
        rows.addWidget(plain("\n".join(f"{n}  {p.get('name') or p['camera']}" for n, p in enumerate(story.get("places", []), 1)) or
                             tr("Good places are found automatically.", "将自动选取合适的位置。", "將自動選取合適的位置。")))
        rows.addWidget(self.button(tr("Copy a tour request for your AI client", "复制漫游请求给 AI 客户端", "複製漫遊請求給 AI 用戶端"), self._write))
        if story.get("title"):
            self.name.setText(story["title"])
        self.living = Qt.QWidget()
        rows = Qt.QVBoxLayout(self.living)
        rows.setContentsMargins(0, 0, 0, 0)
        form.addWidget(section(tr("The customer can change", "客户可以更换", "客戶可以更換")))
        self.repaint = {}
        for row in offer.targets(self.compiled, self.recipe, ("fronts", "body", "counter"), file_language()):
            self.repaint[row["id"]] = self._check(form, title(row["id"]), row["id"] in story.get("finishes", ("fronts",)))
        self.answer = self._check(form, tr("Let them send back choices and notes", "可发回选择与备注", "可傳回選擇與備註"), True)
        form.addWidget(self.living)
        self.xray = self._check(rows, tr("Slider to see inside", "可透视柜内", "可透視櫃內"), False)
        self.around = self._check(rows, tr("Look around the room", "可环视房间", "可環視房間"), False)
        own = bool((self.compiled.get("visual") or {}).get("staging", {}).get("room"))
        self.around.setEnabled(own)
        self.around.setToolTip("" if own else tr("Add a room to this design first. Your agent can do it via MCP.",
                                                 "请先为工程添加房间，可请智能体通过 MCP 完成。", "請先為工程加入房間，可請智慧體透過 MCP 完成。"))
        form.addWidget(section(tr("Also show", "同时显示", "同時顯示")))
        self.apart = self._check(form, tr("Take the furniture apart", "可拆开家具查看", "可拆開家具檢視"), False)
        self.measure = self._check(form, tr("Visitors can measure sizes", "访客可测量尺寸", "訪客可測量尺寸"), False)
        self.names = self._check(form, tr("Part names and sizes", "板件名称与尺寸", "板件名稱與尺寸"), False)
        self.price = self._check(form, tr("Draft price", "草稿报价", "草稿報價"), False)
        priced = float(self._quote()["priced_subtotal_php"]) > 0
        self.price.setEnabled(priced)
        self.price.setToolTip("" if priced else tr("Set your rates in Quote first.", "请先在报价中设置费率。", "請先在報價中設定費率。"))
        self.results = Qt.QWidget()
        self.controls = Qt.QVBoxLayout(self.results)
        self.controls.setContentsMargins(0, 0, 0, 0)
        self.results.hide()
        self.side.addWidget(self.results)

        self.review = plain()
        self.review.setProperty("role", "hint")
        self.review.hide()
        self.actions.addWidget(self.review)
        self.make = self.button(tr("Make the file", "生成文件", "產生檔案"), self._make, primary=True, name="FMShareMake")
        self.back = self.button(tr("Change what is included…", "修改内容…", "修改內容…"), self._again)
        self.phone = self.button(tr("Show on a phone…", "在手机上查看…", "在手機上查看…"), self._phone)
        self.browse = self.button(tr("Open in the browser", "在浏览器中打开", "在瀏覽器中開啟"), lambda: open_path(self.file))
        self.save = self.button(tr("Save HTML file…", "保存 HTML 文件…", "儲存 HTML 檔案…"), self._save, primary=True, name="FMShareSave")
        self.website = self.button(tr("Save as a website folder…", "保存为网站文件夹…", "儲存為網站資料夾…"), self._save_folder)
        for button in (self.make, self.back, self.phone, self.browse, self.website, self.save):
            self.actions.addWidget(button)
        self.finish_layout()
        self._kind()
        self._show_result(False)

    def _check(self, layout, text, on):
        box = Qt.QCheckBox(text.replace("&", "&&"))
        box.setChecked(on)
        layout.addWidget(box)
        return box

    def _kind(self):
        tour = self.kind.currentData() == "tour"
        self.living.setVisible(not tour)
        self.story.setVisible(tour)
        self.apart.setVisible(tour)
        self.measure.setVisible(tour)
        self.poster.setText(tr("Light is prepared once, then the file works offline on a phone or computer.",
                               "光线只需计算一次。生成的文件可在手机或电脑上离线打开。",
                               "光線只需計算一次。產生的檔案可在手機或電腦上離線開啟。"))

    def working(self, busy):
        self.options.setDisabled(busy)
        self.make.setDisabled(busy)

    def _show_result(self, ready):
        self.options.setVisible(not ready)
        self.results.setVisible(ready)
        self.make.setVisible(not ready)
        for widget in (self.back, self.browse, self.save, self.review):
            widget.setVisible(ready)
        for widget in (self.phone, self.website):
            widget.setVisible(ready and self.kind.currentData() == "tour")

    def _quote(self):
        return estimate(self.compiled, self.service.host.read(self.service.host.active()).get("quote_rates"))

    def note(self):
        quote = self._quote()
        missing = quote["unpriced_count"]
        text = tr("Draft price", "草稿报价", "草稿報價") + f" {quote['currency']} {float(quote['priced_subtotal_php']):,.2f}"
        return text + (tr(f" ({missing} items not priced)", f"（{missing} 项未定价）", f"（{missing} 項未定價）") if missing else "")

    def order(self):
        """The worker's job, and the offer that a returned file must match."""
        mode = self.kind.currentData()
        job = {"mode": mode, "settings": self.recipe, "names": self.names.isChecked(), "language": file_language(),
               "title": self.name.text().strip() or "FormaMill"}
        slots = [k for k, box in self.repaint.items() if box.isChecked()]
        job["repaint"] = slots
        if mode == "tour":
            job.update(folder=True, apart=self.apart.isChecked(), measure=self.measure.isChecked())
        else:
            job.update(xray=self.xray.isChecked(), around=self.around.isEnabled() and self.around.isChecked())
        if self.price.isEnabled() and self.price.isChecked():
            job["note"] = self.note()
        if (slots or mode == "tour") and self.answer.isChecked():
            rows = offer.targets(self.compiled, self.recipe, slots, file_language(), library=mode == "tour")
            job["offer"] = offer.make(self.binding, rows, offer.key(self.studio.keys))
        return job

    def _make(self):
        self.studio._check_binding()
        source = self.work / "bom.json"
        source.write_text(encode(self.compiled), encoding="utf-8")
        extra = []
        for name, path in (("artwork", self.studio.artwork if self.recipe["decor"] else None),
                           ("sample", self.studio.sample if "sample_width_mm" in self.recipe else None)):
            if path:
                extra += ["--" + name, path]
        self.run("formamill.render.share", source, self.order(), self._ready,
                 tr("Preparing the light. This takes a minute or more.", "正在计算光线，需一分钟以上。", "正在計算光線，需一分鐘以上。"),
                 extra=[*extra, "--cache", self.work / "space"])

    def _write(self):
        """The request goes to the clipboard, for the user's own AI client."""
        self.studio.ask(tr("Write a customer tour for this design: save eye-height cameras on free floor that show every cabinet, "
                           "give each place a short name and one plain sentence, and set the order.",
                           "为此设计编写客户漫游：在可站立处保存视线高度的相机，展示每个柜子；为每个位置写简短名称和一句说明，并排好顺序。",
                           "為此設計編寫客戶漫遊：在可站立處儲存視線高度的相機，展示每個櫃子；為每個位置寫簡短名稱和一句說明，並排好順序。"))
        self.close()

    def _phone(self):
        self.view_on_phone = PhoneWindow(self, self.folder / "tour", self.studio.read_reply, propose=self.studio.accept_choice, ask=self.studio.ask)
        self.view_on_phone.show()

    def _save_folder(self):
        if target := save_folder(self, self.website.text()):
            saved = copy_folder(self.files, self.folder, target / (self.name.text().strip() or "Tour").replace("/", "-"))
            self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + saved.name)

    def _again(self):
        self.stack.setCurrentWidget(self.poster)
        self.pages.hide()
        self._show_result(False)

    def _ready(self, folder):
        manifest = json.loads((folder / "share-manifest.json").read_text(encoding="utf-8"))
        self.folder = folder
        self.file = folder / (manifest["mode"] + ".html")
        self.checksum = next(f["sha256"] for f in manifest["files"] if f["name"] == self.file.name)
        size = self.file.stat().st_size / 1e6
        self._clear()
        if manifest["mode"] == "living":
            self.review.setText(describe_contents(manifest["contents"]) + f" {size:.1f} MB")
            self._viewer(folder / "desktop")
        else:
            self.files = manifest["files"]
            cover(folder, self.poster)
            self.review.setText(describe_tour(manifest["contents"]) + f"\n{size:.1f} MB")
        self._show_result(True)

    def _clear(self):
        while item := self.controls.takeAt(0):
            if widget := item.widget():
                widget.deleteLater()

    def _viewer(self, folder):
        if self.view is not None:
            self.stack.removeWidget(self.view)
            self.view.deleteLater()
        self.view = LivingView(folder)
        self.view.picked.connect(self._picked)
        self.stack.addWidget(self.view)
        self.stack.setCurrentWidget(self.view)
        with QtCore.QSignalBlocker(self.pages):
            self.pages.clear()
            for page in self.view.data["pages"]:
                self.pages.addItem(page["name"])
        self.pages.setVisible(self.pages.count() > 1)
        self._controls()

    def _page(self, index):
        self.view.open(index)
        self._clear()
        self._controls()

    def _controls(self):
        view = self.view
        self.controls.addWidget(section(tr("Light", "灯光", "燈光")))
        for group in view.data["groups"]:
            self.controls.addWidget(plain(tr(*LIGHT[group["id"]])))
            self.controls.addWidget(slider(0, 160, round(100 * view.lights[group["id"]] ** .5),
                                           lambda v, g=group["id"]: view.set(light=(g, (v / 100) ** 2))))
        for n, target in enumerate(view.data["targets"]):
            self.controls.addWidget(section(target["label"]))
            box = Qt.QComboBox()
            for text, colour in ((tr("As designed", "原设计", "原設計"), target["swatch"]),
                                 *((c["name"], c.get("swatch") or c.get("paint")) for c in target["choices"])):
                chip = QtGui.QPixmap(28, 16)
                chip.fill(QtGui.QColor(colour))
                box.addItem(QtGui.QIcon(chip), text)
            box.setCurrentIndex(view.choice[n] + 1)
            box.currentIndexChanged.connect(lambda k, n=n: view.set(choice=(n, k - 1)))
            self.controls.addWidget(box)
        if view.has_xray():
            self.controls.addWidget(section(tr("See inside", "透视柜内", "透視櫃內")))
            self.controls.addWidget(slider(0, 100, round(view.xray * 100), lambda v: view.set(xray=v / 100)))
        self.part = plain(tr("Click a part in the picture.", "点击照片中的板件。", "點擊照片中的板件。"))
        self.controls.addWidget(section(tr("Selected part", "所选板件", "所選板件")))
        self.controls.addWidget(self.part)
        self.ask = self.button(tr("Copy for your AI client", "复制给 AI 客户端", "複製給 AI 用戶端"), self._ask)
        self.ask.setEnabled(False)
        self.controls.addWidget(self.ask)

    def _picked(self, part):
        """A click selects the same cabinet in the design, so the inspector shows it."""
        self.ask.setEnabled(part is not None)
        self.part.setText(part or tr("Click a part in the picture.", "点击照片中的板件。", "點擊照片中的板件。"))
        if part:
            row = next((r for r in self.studio.rows if r["part_id"] == part), None)
            if row:
                self.part.setText(part + "\n" + " × ".join(f"{v / 1000:g}" for v in row["finished"]) + " mm")
            self.guard(lambda: self.service.host.highlight(self.service.host.active(), [part.split("/")[0]]))

    def _ask(self):
        self.studio.ask_about(self.part.text().split("\n")[0])
        self.close()

    def _save(self):
        path, _ = Qt.QFileDialog.getSaveFileName(self, self.save.text(), self.name.text().strip() + ".html", "HTML (*.html)")
        if path:
            copy_output(self.file, Path(path), self.checksum)
            self.status.setText(tr("Saved", "已保存", "已儲存") + "  ·  " + Path(path).name)
