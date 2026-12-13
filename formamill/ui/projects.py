"""Start: the project list, Qt-free. Reads each recent file without opening it in the engine: a ``.fmill`` through
its committed snapshot, an ``.FCStd`` through the project graph stored in its Document.xml. Search matches project
names, file names and cabinet IDs."""
from __future__ import annotations

from hashlib import sha1
import json
from pathlib import Path
import time
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

from ..domain import compile_project, digest
from .strings import add, text

add({
    "start.col.stage": ("Stage", "阶段", "階段"), "start.col.revision": ("Revision", "修订", "修訂"),
    "start.col.edited": ("Edited", "编辑时间", "編輯時間"), "start.col.status": ("Status", "状态", "狀態"),
    "start.col.cabinets": ("Cabinets", "柜体", "櫃體"),
    "start.search": ("Search projects and cabinet IDs", "搜索工程和柜体编号", "搜尋工程和櫃體編號"),
    "start.unreadable": ("Cannot be read", "无法读取", "無法讀取"),
    "start.today": ("Today {time}", "今天 {time}", "今天 {time}"),
    "start.new.empty": ("Empty room", "空房间", "空房間"),
    "start.new.template": ("From a room template…", "使用房间模板…", "使用房間範本…"),
    "start.new.draft": ("Draft from notes or photos…", "从笔记或照片起草…", "從筆記或照片起草…"),
    "start.new.skp": ("Open SketchUp reference…", "打开 SketchUp 参考…", "開啟 SketchUp 參考…"),
    "start.new.dxf": ("Import one DXF panel…", "导入 DXF 单板…", "匯入 DXF 單板…"),
    "start.new.skp_panels": ("Select panels from SKP…", "从 SKP 选取板件…", "從 SKP 選取板件…"),
    "start.new.title": ("New project", "新建工程", "新建工程"),
    "start.sample.hint": ("A five-part cabinet to learn on", "用于学习的五件板示例柜", "用於學習的五件板範例櫃"),
    "start.photo": ("Try a kitchen render", "试拍中岛厨房", "試拍中島廚房"),
    "start.photo.title": ("Product photography", "产品渲染", "產品算圖"),
    "start.photo.hint": (
        "Open an editable kitchen. Change the door finish, switch the lights and pick a camera angle. Works offline.",
        "打开一套可编辑的厨房，试换门板材质、灯光和拍摄角度。无需准备图纸，也能离线试用。",
        "開啟可編輯的廚房，試換門板材質、燈光和拍攝角度。無需準備圖紙，也能離線試用。"),
    "start.details.cabinets": ("{n} cabinets · {boards} boards", "{n} 个柜体 · {boards} 块板件", "{n} 個櫃體 · {boards} 塊板件"),
    "start.details.file": ("File", "文件", "檔案"),
    "start.open_selected": ("Open", "打开", "開啟"),
    "start.show_file": ("Show file", "显示文件", "顯示檔案"),
    "start.empty.model": ("This project has no cabinets yet.", "此工程还没有柜体。", "此工程還沒有櫃體。"),
    "start.empty.insert": ("Insert cabinet", "插入柜体", "插入櫃體"),
    "start.empty.reference": ("Open reference", "打开参考", "開啟參考"),
    "brief.notes": ("Paste or type the customer's notes. The assistant drafts cabinets as a proposal for you to review.",
                    "粘贴或输入客户说明。助手会起草柜体，作为提议供您审阅。", "貼上或輸入客戶說明。助手會起草櫃體，作為提議供您審閱。"),
})


def read_any(path):
    """The project graph stored in a .fmill or .FCStd file, or None if it cannot be read."""
    path = Path(path)
    try:
        if path.suffix.lower() == ".fmill":
            from ..storage import load
            return load(path)[0]
        if path.suffix.lower() == ".fcstd":
            with ZipFile(path) as archive:
                root = ET.fromstring(archive.read("Document.xml"))
            for prop in root.iter("Property"):
                if prop.get("name") == "ProjectJSON":
                    node = prop.find("String")
                    return json.loads(node.get("value")) if node is not None else None
        if path.suffix.lower() == ".json":
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, BadZipFile, ET.ParseError, Exception):
        return None
    return None


def thumbnail_name(path):
    return sha1(str(Path(path).resolve()).encode("utf-8")).hexdigest() + ".png"


def edited_label(mtime, lang="en", now=None):
    now = now or time.time()
    local, today = time.localtime(mtime), time.localtime(now)
    if local[:3] == today[:3]:
        return text("start.today", lang, time=time.strftime("%H:%M", local))
    return time.strftime("%Y-%m-%d", local)


def rows(paths, lang="en", *, stages=None, thumbnails=None):
    """Rows for the project table, newest edit first."""
    stages, thumbnails = stages or {}, Path(thumbnails) if thumbnails else None
    result = []
    for path in paths:
        path = Path(path)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        p = read_any(path)
        row = {"path": str(path), "name": path.stem, "folder": str(path.parent), "edited": edited_label(mtime, lang),
               "mtime": mtime, "stage": text(f"stage.{stages.get(str(path), 'design')}", lang),
               "thumbnail": str(thumbnails / thumbnail_name(path)) if thumbnails and (thumbnails / thumbnail_name(path)).is_file() else None}
        if p is None:
            row.update(revision="", status=text("start.unreadable", lang), tone="err", cabinets=[], label=path.stem)
        else:
            try:
                compiled = compile_project(p)
                count = len(compiled["issues"])
                boards = len(compiled["parts"])
            except ValueError:
                count, boards = None, 0
            row.update(label=p.get("label") or path.stem, revision=digest(p)[:6], cabinets=sorted(p["instances"]),
                       boards=boards, status=text("status.issues", lang, n=count) if count is not None else "",
                       tone="warn" if count else "ok", room=p.get("room", ""))
        result.append(row)
    return sorted(result, key=lambda r: -r["mtime"])


def search(rows_, query):
    q = query.casefold().strip()
    if not q:
        return rows_
    return [r for r in rows_ if q in r["name"].casefold() or q in r.get("label", "").casefold()
            or any(q in c.casefold() for c in r.get("cabinets", []))]
