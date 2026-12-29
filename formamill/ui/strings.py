"""Every string of the new interface in English, Simplified and Traditional Chinese.

Qt-free. Views call ``formamill.desktop_locale.ui_text`` (which reads the desktop language) or ``text(key, lang)``.
The Simplified-to-Traditional pairs are also registered with ``traditional_zh.TRADITIONAL`` so the older
``desktop_locale.local(en, zh)`` helper renders them in Traditional Chinese too. Object IDs are never translated.
"""
from __future__ import annotations

from ..traditional_zh import TRADITIONAL

LANGUAGE_CODES = ("en", "zh-Hans", "zh-Hant")

S = {
    # ----------------------------------------------------------------- shell
    "app": ("FormaMill", "FormaMill", "FormaMill"),
    "stage.design": ("Design", "设计", "設計"),
    "stage.check": ("Check", "检查", "檢查"),
    "stage.quote": ("Quote", "报价", "報價"),
    "stage.make": ("Make", "生产", "生產"),
    "stage.start": ("Start", "开始", "開始"),
    "stage.quote.draft": ("Draft", "草稿", "草稿"),
    "stage.make.reference": ("Reference", "参考", "參考"),
    "tab.library": ("Library", "柜体库", "櫃體庫"),
    "tab.outliner": ("Outliner", "大纲", "大綱"),
    "tab.activity": ("Activity", "动态", "動態"),
    "palette.field": ("Search", "搜索", "搜尋"),
    "undo": ("Undo", "撤销", "復原"),
    "redo": ("Redo", "重做", "重做"),
    "settings": ("Settings", "设置", "設定"),
    "inspector": ("Inspector", "检查器", "檢查器"),
    "no.project": ("No project open", "未打开工程", "未開啟工程"),
    "rev": ("Rev {rev}", "修订 {rev}", "修訂 {rev}"),
    "save.saved": ("Saved", "已保存", "已儲存"),
    "save.unsaved": ("Not saved", "未保存", "未儲存"),
    "save.new": ("Never saved", "从未保存", "從未儲存"),
    "save.failed": ("Save failed", "保存失败", "儲存失敗"),
    "save.dest": ("Saves to {path} ({format})", "保存到 {path}（{format}）", "儲存到 {path}（{format}）"),
    "save.dest.none": ("Not saved yet. Save chooses a file and format.", "尚未保存。保存时选择文件和格式。",
                       "尚未儲存。儲存時選擇檔案和格式。"),
    "save.failed.detail": ("Saving to {path} failed: {reason}. The change is in the open model until you save or undo it.",
                           "保存到 {path} 失败：{reason}。修改仍在打开的模型中，直到保存或撤销。",
                           "儲存到 {path} 失敗：{reason}。修改仍在開啟的模型中，直到儲存或復原。"),
    "format.fmill": ("portable project", "便携工程", "便攜工程"),
    "format.fcstd": ("native FCStd", "原生 FCStd", "原生 FCStd"),
    "cmd.save": ("Save", "保存", "儲存"),
    "cmd.save_as": ("Save As…", "另存为…", "另存為…"),
    "cmd.save_copy": ("Save Portable Copy…", "保存便携副本…", "儲存便攜副本…"),
    "cmd.open": ("Open…", "打开…", "開啟…"),
    "cmd.new": ("New project", "新建工程", "新建工程"),
    "cmd.reset_workspace": ("Reset workspace", "重置工作区", "重設工作區"),
    "cmd.engineering": ("Show CAD tools", "显示 CAD 工具", "顯示 CAD 工具"),
    "cmd.engineering.off": ("Hide CAD tools", "隐藏 CAD 工具", "隱藏 CAD 工具"),
    "cmd.theme": ("Theme", "主题", "主題"),
    "theme.light": ("Light", "浅色", "淺色"),
    "theme.dark": ("Dark", "深色", "深色"),
    "theme.system": ("Follow system", "跟随系统", "跟隨系統"),
    "cmd.density": ("Density", "密度", "密度"),
    "density.compact": ("Compact", "紧凑", "緊湊"),
    "density.comfortable": ("Comfortable", "宽松", "寬鬆"),
    "cmd.language": ("Language", "界面语言", "介面語言"),
    "cmd.units": ("Units", "单位", "單位"),
    "cmd.navigation": ("Navigation", "视图导航", "視圖導航"),
    "status.clients": ("AI clients · {n}", "AI 客户端 · {n}", "AI 用戶端 · {n}"),
    "status.clients.none": ("AI clients · none", "AI 客户端 · 未连接", "AI 用戶端 · 未連線"),
    "clients.copied": ("Copied. Paste it into Claude Code, Codex or your connected AI client.",
                       "已复制。请粘贴到 Claude Code、Codex 或已连接的 AI 客户端。",
                       "已複製。請貼到 Claude Code、Codex 或已連線的 AI 用戶端。"),
    "clients.request": ("FormaMill project “{project}”, revision {rev}, selection: {ids}. Use the FormaMill tools and preview changes for my approval.",
                        "FormaMill 工程“{project}”，修订 {rev}，所选：{ids}。请使用 FormaMill 工具，并先预览修改供我批准。",
                        "FormaMill 工程「{project}」，修訂 {rev}，所選：{ids}。請使用 FormaMill 工具，並先預覽修改供我核准。"),
    "cmd.ai_clients": ("AI clients…", "AI 客户端…", "AI 用戶端…"),
    "status.hint.default": ("Click a cabinet to select it · double-click to edit its boards",
                            "单击选择柜体 · 双击编辑其板件", "單擊選擇櫃體 · 雙擊編輯其板件"),
    "status.issues": ("{n} issues", "{n} 个问题", "{n} 個問題"),
    "status.issues.one": ("1 issue", "1 个问题", "1 個問題"),
    "status.reference": ("Reference only", "仅供参考", "僅供參考"),
    "status.reference.tip": ("Shop rules and the machine are not approved, so every output is for review.",
                             "工艺规则和机台尚未批准，所有输出仅供审核。", "工藝規則和機台尚未核准，所有輸出僅供審核。"),
    "unit.mm": ("mm", "毫米", "毫米"),
    "unit.cm": ("cm", "厘米", "公分"),
    "unit.in": ("in", "英寸", "英寸"),
    "nav.sketchup": ("SketchUp", "SketchUp", "SketchUp"),
    "nav.fusion": ("Fusion", "Fusion", "Fusion"),
    "nav.freecad": ("FreeCAD", "FreeCAD", "FreeCAD"),
    "nav.trackpad": ("Trackpad", "触控板", "觸控板"),
    "error.title": ("FormaMill", "FormaMill", "FormaMill"),
    "first.title": ("Welcome to FormaMill", "欢迎使用 FormaMill", "歡迎使用 FormaMill"),
    "first.body": ("Choose your language, units and how the mouse moves the model. You can change them later in Settings.",
                   "选择界面语言、单位和鼠标操作模型的方式。之后可在设置中更改。", "選擇介面語言、單位和滑鼠操作模型的方式。之後可在設定中更改。"),
    "first.done": ("Start", "开始使用", "開始使用"),
    "hint.staged": ("Staged · Enter applies as one undo step · Esc cancels",
                    "已暂存 · 回车应用为一步可撤销操作 · Esc 取消", "已暫存 · Enter 套用為一步可復原操作 · Esc 取消"),
    "engineering.banner": ("CAD tools are shown. FormaMill panels return when you hide them.",
                           "已显示 CAD 工具。隐藏后恢复 FormaMill 面板。", "已顯示 CAD 工具。隱藏後恢復 FormaMill 面板。"),
    # shell.py
    "panel.left.toggle": ("Show or hide the left panel", "显示或隐藏左侧面板", "顯示或隱藏左側面板"),
    "panel.right.toggle": ("Show or hide the Inspector", "显示或隐藏检查器", "顯示或隱藏檢查器"),
    "measurements": ("Measurements", "测量值", "測量值"),
    "measurements.tip": ("Type a value and press Enter to apply it to the active dimension.",
    "输入数值并按回车，应用到当前尺寸。", "輸入數值並按 Enter，套用到目前尺寸。"),
    "project.menu": ("Project", "工程", "工程"),
    "open.documents": ("Open projects", "已打开的工程", "已開啟的工程"),
    "start.page": ("Start", "开始", "開始"),
    # saving.py
    "save.dialog": ("Save project", "保存工程", "儲存工程"),
    "save.dialog.copy": ("Save a portable copy", "保存便携副本", "儲存便攜副本"),
    "save.filter": ("FormaMill portable project (*.fmill);;FreeCAD document (*.FCStd)",
    "FormaMill 便携工程 (*.fmill);;FreeCAD 文档 (*.FCStd)", "FormaMill 便攜工程 (*.fmill);;FreeCAD 文件 (*.FCStd)"),
    "save.filter.copy": ("FormaMill portable project (*.fmill)", "FormaMill 便携工程 (*.fmill)", "FormaMill 便攜工程 (*.fmill)"),
    "save.exists": ("Open this portable file before updating it, or choose a new file name.",
    "请先打开该便携工程再更新，或另选文件名。", "請先打開該便攜工程再更新，或另選文件名。"),
    "save.changed": ("The project changed while saving. Save again.", "保存时工程已变更，请重新保存。", "儲存時工程已變更，請重新儲存。"),
    "save.copy.done": ("Portable copy saved to {path}. Save still writes to the original destination.",
    "便携副本已保存到 {path}。保存仍写入原位置。", "便攜副本已儲存到 {path}。儲存仍寫入原位置。"),
    # start_view.py
    "start.title": ("Projects", "工程", "工程"),
    "start.open": ("Open file…", "打开文件…", "開啟檔案…"),
    "start.sample": ("Sample project", "示例工程", "範例工程"),
    "start.empty": ("Projects you open or save appear here.", "打开或保存的工程会显示在这里。", "開啟或儲存的工程會顯示在這裡。"),
    "start.col.project": ("Project", "工程", "工程"),
    "start.col.folder": ("Folder", "文件夹", "資料夾"),
}


def register_traditional(catalogue=S):
    """Share Traditional wording with the legacy table; where it already has a term, its wording wins so the old
    helper and the new interface never show two different Traditional texts for one Simplified text."""
    for key, (en, hans, hant) in list(catalogue.items()):
        legacy = TRADITIONAL.get(hans)
        if legacy and legacy != hant:
            catalogue[key] = (en, hans, legacy)
            if catalogue is not S and key in S:
                S[key] = (en, hans, legacy)
        elif hans and hans != hant:
            TRADITIONAL.setdefault(hans, hant)


def text(key, lang="en", **values):
    en, hans, hant = S[key]
    value = {"en": en, "zh-Hans": hans, "zh-Hant": hant}[lang] if lang in LANGUAGE_CODES else en
    return value.format(**values) if values else value


def triple(key):
    return S[key]


def add(entries):
    """Add strings from another UI module; duplicate keys must agree."""
    entries = dict(entries)
    register_traditional(entries)
    for key, value in entries.items():
        if key in S and S[key] != value:
            raise ValueError(f"Conflicting UI string {key}")
        S[key] = value


register_traditional()
