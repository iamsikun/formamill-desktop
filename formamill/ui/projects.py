"""Start: the project list, Qt-free. Reads each recent file without opening it in the engine: a ``.fmill`` through
its committed snapshot, an ``.FCStd`` through the project graph stored in its Document.xml. Search matches project
names, file names and cabinet IDs."""
from __future__ import annotations

from functools import lru_cache
from hashlib import sha1
import json
from pathlib import Path
import time
from typing import NamedTuple
import xml.etree.ElementTree as ET
from zipfile import ZipFile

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
    "start.new.skp_photos": ("Photograph SketchUp file…", "拍摄 SketchUp 文件…", "拍攝 SketchUp 檔案…"),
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


def _native_graph(path):
    """Stream through the end for XML and ZIP integrity, discarding the CAD object properties as we go."""
    value = None
    with ZipFile(path) as archive:
        xml = archive.getinfo("Document.xml")
        if xml.file_size > 100_000_000:  # same ceiling as native_file.read_native_project
            raise ValueError("Native document is too large to preview.")
        with archive.open(xml) as stream:
            for _, node in ET.iterparse(stream):
                if value is None and node.tag == "Property" and node.get("name") == "ProjectJSON":
                    value = node.find("String").attrib["value"]
                if node.tag != "String":  # keep String attributes only until their enclosing Property ends
                    node.clear()
    return json.loads(value) if value is not None else None


def read_any(path):
    """The project graph stored in a .fmill or .FCStd file, or None if it cannot be read."""
    path = Path(path)
    try:
        if path.suffix.lower() == ".fmill":
            from ..storage import load
            return load(path)[0]
        if path.suffix.lower() == ".fcstd":
            return _native_graph(path)
        if path.suffix.lower() == ".json":
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return None


class _Summary(NamedTuple):
    label: str
    room: str
    cabinets: tuple[str, ...]
    revision: str
    boards: int
    issues: int | None


def _summarize(path):
    if path.suffix.lower() == ".fmill":
        from ..storage import load_compiled
        p, compiled = load_compiled(path, preview=True)
    else:
        p = read_any(path)
        if p is None:
            raise ValueError("No readable project.")
        try:
            compiled = compile_project(p)
        except ValueError:
            compiled = None
    label, room = p.get("label") or path.stem, p.get("room", "")
    if not isinstance(label, str) or not isinstance(room, str) or not isinstance(p["instances"], dict):
        raise ValueError("Invalid project metadata.")
    return _Summary(label, room, tuple(sorted(p["instances"])),
                    compiled["revision"][:6] if compiled else digest(p)[:6],
                    len(compiled["parts"]) if compiled else 0, len(compiled["issues"]) if compiled else None)


@lru_cache(maxsize=48)
def _cached_summary(path, stamp):
    """Only small, language-independent display data. Exceptions are retried on the next refresh."""
    return _summarize(path)


def _summary(path, stat):
    if path.suffix.lower() == ".fmill":
        # The main database's timestamp alone cannot identify the committed state while a journal is active.
        database = path.resolve()
        if any(Path(str(database) + suffix).exists() for suffix in ("-wal", "-journal")):
            return _summarize(path)
    stamp = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
    return _cached_summary(path.absolute(), stamp)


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
            stat = path.stat()
        except OSError:
            continue
        mtime = stat.st_mtime
        thumbnail = thumbnails / thumbnail_name(path) if thumbnails else None
        row = {"path": str(path), "name": path.stem, "folder": str(path.parent), "edited": edited_label(mtime, lang),
               "mtime": mtime, "stage": text(f"stage.{stages.get(str(path), 'design')}", lang),
               "thumbnail": str(thumbnail) if thumbnail and thumbnail.is_file() else None}
        try:
            summary = _summary(path, stat)
        except Exception:  # a corrupt, busy or missing file must not prevent the other projects from appearing
            row.update(revision="", status=text("start.unreadable", lang), tone="err", cabinets=[], label=path.stem)
        else:
            count = summary.issues
            row.update(label=summary.label, revision=summary.revision, cabinets=list(summary.cabinets),
                       boards=summary.boards, status=text("status.issues", lang, n=count) if count is not None else "",
                       tone="warn" if count else "ok", room=summary.room)
        result.append(row)
    return sorted(result, key=lambda r: -r["mtime"])


def search(rows_, query):
    q = query.casefold().strip()
    if not q:
        return rows_
    return [r for r in rows_ if q in r["name"].casefold() or q in r.get("label", "").casefold()
            or any(q in c.casefold() for c in r.get("cabinets", []))]
