"""Finishes, light, fittings and decor for the desktop, Qt-free: names, what the panels list, and the typed commands
each control sends. They are the same commands an assistant proposes."""
from __future__ import annotations

from .. import models
from ..render.labels import LABELS
from .strings import add, text
from .units import to_unit_value

add({
    "display.realistic": ("Realistic", "实景", "實景"),
    "vis.look": ("Room and light", "房间与光线", "房間與光線"),
    "vis.look.hint": ("Shown in the Realistic view and in photos. Boards, cut list and price stay the same.",
                      "用于实景视图和照片。板件、拆单和报价不变。", "用於實景檢視和照片。板件、拆單和報價不變。"),
    "vis.room": ("Room", "房间", "房間"), "vis.light": ("Time of day", "时间", "時間"),
    "vis.strips": ("Cabinet lights", "柜内灯带", "櫃內燈帶"), "vis.strips.auto": ("Room default", "房间默认", "房間預設"),
    "vis.finishes": ("Finishes", "饰面", "飾面"), "vis.finish": ("Finish", "饰面", "飾面"),
    "vis.default": ("From material", "随材质", "隨材質"),
    "vis.items": ("Decor and appliances", "软装与电器", "軟裝與電器"), "vis.items.none": ("None yet", "尚无", "尚無"),
    "vis.items.hint": ("Add them from the Library or through a connected AI client. They stay out of the cut list.",
                       "可从柜体库添加或请助手布置，不计入拆单。", "可從櫃體庫加入或請助手佈置，不計入拆單。"),
    "vis.turn": ("Turn", "旋转角度", "旋轉角度"), "vis.scale": ("Size", "大小", "大小"),
    "vis.remove": ("Remove", "删除", "刪除"),
    "vis.fittings": ("Finish, handles and legs", "饰面、拉手与柜脚", "飾面、拉手與櫃腳"),
    "vis.handle": ("Handle", "拉手", "拉手"), "vis.leg": ("Legs", "柜脚", "櫃腳"), "vis.trim": ("Top trim", "顶线", "頂線"),
    "vis.none": ("None", "无", "無"),
    "vis.leg.hint": ("Set a toe height to use legs.", "先设置踢脚高度才能使用柜脚。", "先設定踢腳高度才能使用櫃腳。"),
    "vis.import": ("Import a 3D model…", "导入三维模型…", "匯入三維模型…"),
    "vis.import.kind": ("What is it?", "这是什么？", "這是什麼？"), "vis.import.unit": ("Units in the file", "文件单位", "檔案單位"),
    "vis.import.up": ("Which way is up in the file?", "文件中哪个方向朝上？", "檔案中哪個方向朝上？"),
    "vis.import.busy": ("Reading the model…", "正在读取模型…", "正在讀取模型…"),
    "vis.decor": ("Decor", "软装", "軟裝"), "vis.appliance": ("Appliances", "电器", "電器"),
    "vis.project_models": ("This project's models", "本工程模型", "本工程模型"),
    "vis.place": ("Place {name}", "放置{name}", "放置{name}"), "vis.set_light": ("Light: {name}", "光线：{name}", "光線：{name}"),
    "vis.sum.added": ("{id}: {name} added", "{id}：新增{name}", "{id}：新增{name}"),
    "vis.sum.removed": ("{id}: {name} removed", "{id}：移除{name}", "{id}：移除{name}"),
    "vis.sum.set": ("{what} → {name}", "{what} → {name}", "{what} → {name}"),
    "vis.sum.model": ("model “{name}” designed", "已设计模型“{name}”", "已設計模型「{name}」"),
    "vis.sum.material": ("material “{name}” made", "已制作材质“{name}”", "已製作材質「{name}」"),
    "vis.sum.unmaterial": ("material “{name}” removed", "已移除材质“{name}”", "已移除材質「{name}」"),
    "vis.sum.set_materials": ("material {id} changed", "材质 {id} 已调整", "材質 {id} 已調整"),
    "vis.more": ("More materials…", "更多材质…", "更多材質…"),
    "vis.sum.set_room": ("room for photos updated", "拍摄房间已更新", "拍攝房間已更新"),
    "vis.sum.set_lights": ("photo light {id}", "拍摄灯具 {id}", "拍攝燈具 {id}"),
    "vis.sum.set_cameras": ("saved camera {id}", "已存镜头 {id}", "已存鏡頭 {id}"),
    "vis.sum.set_limits": ("project rule {id}", "工程规则 {id}", "工程規則 {id}"),
    "prop.effect.visual": ("looks only: {items} items, {fittings} fittings, {look} finish or light settings",
                           "外观：{items} 件物品，{fittings} 项配件，{look} 项饰面或光线", "外觀：{items} 件物品，{fittings} 項配件，{look} 項飾面或光線"),
})
_LANG = {"en": 0, "zh-Hans": 1, "zh-Hant": 2}
# Heights where hanging things and things that sit on a worktop start (um); everything else stands on the floor.
ELEVATION = {"std.pendant": 1_650_000, "std.hood": 1_500_000, "std.mirror": 1_100_000, "std.cooktop": 870_000,
             "std.sink": 690_000, "std.tap": 870_000, "std.vase": 870_000, "std.bowl": 870_000, "std.books": 870_000,
             "std.table-lamp": 870_000, "std.microwave": 870_000}


def term(key, lang="en"):
    if key not in LABELS:
        from ..render.library import BUILTIN
        if key in BUILTIN:
            return BUILTIN[key]["label"][_LANG.get(lang, 0)]
    names = LABELS.get(key, (key,))
    return names[min(_LANG.get(lang, 0), len(names) - 1)]


def choices(p, kind, lang="en"):
    """[(model ID, name)] of one kind: the built-in ones, then this project's own."""
    own = [k for k, m in p.get("models", {}).items() if m["kind"] == kind]
    return [(k, models.label(p, k, lang)) for k in (*(k for k, m in models.CATALOG.items() if m["kind"] == kind), *own)]


def look_view(p, lang="en"):
    look = p.get("look", {})
    finishes = look.get("finishes", {})
    return {"room": look.get("room", "daylight"), "light": look.get("light", "noon"),
            "cabinet_light": look.get("cabinet_light"),
            "rooms": [(k, term(k, lang)) for k in models.ROOMS], "lights": [(k, term(k, lang)) for k in models.LIGHTS],
            "finishes": [(s, term(s, lang), finishes.get(s, {}).get("finish", "default"))
                         for s in ("fronts", "body", "counter")]}


MORE = ":more"                           # opens the material picker


def finish_choices(lang="en", p=None, current=None):
    """The project's own materials come right after its default. A chosen built-in material is listed too."""
    own = [(k, m["label"]) for k, m in (p or {}).get("materials", {}).items()]
    known = {"default", *models.FINISH_NAMES, *(k for k, _ in own)}
    extra = [(current, term(current, lang))] if current and current not in known else []
    more = [(MORE, text("vis.more", lang))] if p is not None else []
    return [("default", text("vis.default", lang)), *own, *extra, *((k, term(k, lang)) for k in models.FINISH_NAMES), *more]


def item_rows(p, lang="en"):
    return [{"id": key, "name": models.label(p, item["model"], lang), **item} for key, item in sorted(p.get("decor", {}).items())]


def fittings_view(p, iid, lang="en"):
    d = p["definitions"][p["instances"][iid]["definition"]]
    chosen = d.get("fittings", {})
    rows = []
    for part in models.FITTINGS:
        usable = {"handle": bool(d["doors"] or d["drawers"]), "leg": bool(d["toe"]), "trim": True}[part]
        rows.append({"part": part, "usable": usable, "model": chosen.get(part, {}).get("model", "none"),
                     "choices": [("none", text("vis.none", lang)), *choices(p, part, lang)]})
    return rows


# ----------------------------------------------------------------------------------------------- commands
def fitting_command(p, iid, part, model, scope=None):
    from .inspector import scope_args
    return {"action": "SetFitting", "target": iid, "part": part, "model": model, **scope_args(p, iid, scope)}


def material_commands(surface, key, library):
    """Use a material from the picker. An own one is copied into the project, so the file works on another computer."""
    from ..render.library import BUILTIN
    copy = [] if key in BUILTIN else [{"action": "ImportMaterial", "id": key, "material": library.own[key]}]
    return [*copy, finish_command(surface, key)]


def finish_command(surface, finish):
    return {"action": "SetFinish", "surface": surface, "finish": finish}


def look_command(**values):
    return {"action": "SetLook", **values}


def move_item_command(key, origin_um):
    return {"action": "PlaceItem", "id": key, "position": [to_unit_value(v) for v in origin_um], "unit": "mm"}


def next_item_id(p, model):
    stem = model.removeprefix("std.")[:50]
    n = 1
    while f"{stem}-{n}" in p.get("decor", {}):
        n += 1
    return f"{stem}-{n}"


def place_command(p, compiled, model_id):
    """Put a new item where it can be seen: appliances after the last cabinet, decor in a row in front of the run."""
    from .viewport import cabinet_box
    model = models.lookup(p, model_id)
    low, high = models.bounds(model)
    boxes = [b for iid in p["instances"] if (b := cabinet_box(compiled, iid)) is not None]
    x0 = min((b[0][0] for b in boxes), default=0)
    x1 = max((b[1][0] for b in boxes), default=0)
    front, back = min((b[0][1] for b in boxes), default=0), max((b[1][1] for b in boxes), default=0)
    appliance = model["kind"] == "appliance"
    y = back - high[1] if appliance else front - 900_000 - high[1]
    x = x1 + 20_000 if appliance else x0
    for item in p.get("decor", {}).values():
        other = models.lookup(p, item["model"])
        if (other["kind"] == "appliance") == appliance:
            x = max(x, item["origin"][0] + models.bounds(other)[1][0] + (20_000 if appliance else 150_000))
    origin = [x - low[0], y, ELEVATION.get(model_id, 0)]
    return {"action": "PlaceItem", "id": next_item_id(p, model_id), "model": model_id,
            "position": [to_unit_value(round(v)) for v in origin], "unit": "mm"}


# ----------------------------------------------------------------------------------------------- previews and summaries
def outline(visual, row):
    """A placement as a box row the overlay can draw, like a board's finished box."""
    low, high = models.bounds(visual["models"][row["model"]])
    scale = [row["length"] * 1000 / (high[i] - low[i]) if isinstance(s, str) else s for i, s in enumerate(row["scale"])]
    axes = row["axes"]
    origin = [row["origin"][k] + sum(low[i] * scale[i] * axes[i][k] for i in range(3)) for k in range(3)]
    return {"origin": origin, "axes": axes, "finished": [(high[i] - low[i]) * scale[i] for i in range(3)]}


def changed_outlines(before, after):
    """(old boxes, new boxes) of the fittings and items that differ between two compiled projects."""
    def rows(compiled):
        visual = (compiled or {}).get("visual", {})
        return visual, {repr((r["id"], r["model"], r["origin"], r["axes"], r["scale"], r.get("finish"))): r
                        for r in visual.get("placements", [])}
    (va, a), (vb, b) = rows(before), rows(after)
    return ([outline(va, a[k]) for k in a.keys() - b.keys()][:200], [outline(vb, b[k]) for k in b.keys() - a.keys()][:200])


def effects(fields):
    """How many looks a change touches, from its field diff."""
    items, fittings, look = set(), set(), 0
    for row in fields:
        path = row["field"]
        values = [v for v in (row["before"], row["after"]) if isinstance(v, dict)]
        if path[0] == "decor":
            items |= {path[1]} if len(path) > 1 else {k for v in values for k in v}
        elif "fittings" in path:
            at = path.index("fittings")
            fittings |= {(path[1], path[at + 1])} if len(path) > at + 1 else {(path[1], k) for v in values for k in v}
        elif path[0] in ("look", "staging", "materials"):
            look += 1
    return {"items": len(items), "fittings": len(fittings), "look": look}


def summary_parts(fields, lang="en"):
    """Readable phrases for the visual part of a change, and how many field rows they cover."""
    parts, used = [], 0

    def name(key):
        return models.label({"models": {}}, key, lang) if key in models.CATALOG else key

    touched = {}                         # each photo light, camera or rule once, however many of its fields changed
    for row in fields:
        path, before, after = row["field"], row["before"], row["after"]
        if path[0] in ("staging", "limits"):
            used += 1
            groups = path[1:] if path[0] == "staging" else ["limits", *path[1:]]
            value = after if after is not None else before
            if not groups:                               # the whole block appeared or went away
                groups_found = [(g, k) for g, rows in value.items() for k in (rows if g != "room" else [""])]
            elif len(groups) == 1 and groups[0] != "room":
                groups_found = [(groups[0], k) for k in value]
            else:
                groups_found = [(groups[0], groups[1] if groups[0] != "room" else "")]
            touched.update(dict.fromkeys(groups_found))
            continue
        if path[0] == "models" and len(path) <= 2 and isinstance(after, dict):
            for m in (after.values() if len(path) == 1 else [after]):
                parts.append(text("vis.sum.model", lang, name=m["label"]))
        elif path[0] == "materials" and len(path) <= 2 and isinstance(after or before, dict):
            for m in ((after or before).values() if len(path) == 1 else [after or before]):
                parts.append(text("vis.sum.material" if after else "vis.sum.unmaterial", lang, name=m["label"]))
        elif path[0] == "materials":
            touched[("materials", path[1])] = None
        elif path[0] == "decor" and len(path) <= 2:
            for value, key in ((after, "vis.sum.added"), (before, "vis.sum.removed")):
                entries = (value or {}).items() if len(path) == 1 else [(path[1], value)] if value else []
                parts += [text(key, lang, id=i, name=name(v["model"])) for i, v in entries]
        elif "fittings" in path:
            at = path.index("fittings")
            entries = ((after or before or {}).items() if len(path) == at + 1 else
                       [(path[at + 1], after)] if len(path) == at + 2 else
                       [(path[at + 1], {"model": after})] if path[-1] == "model" else [])
            for part, value in entries:
                shown = name(value["model"]) if value and after else text("vis.none", lang)
                parts.append(text("vis.sum.set", lang, what=f"{path[1]} {text('vis.' + part, lang)}", name=shown))
        elif path[0] == "look":
            values = after if len(path) == 1 else {path[1]: after} if len(path) == 2 else None
            if isinstance(values, dict):
                for key, value in values.items():
                    if key == "finishes":
                        parts += [text("vis.sum.set", lang, what=term(k, lang), name=term(v["finish"], lang))
                                  for k, v in (value or {}).items()]
                    elif key in ("room", "light"):
                        parts.append(text("vis.sum.set", lang, what=text("vis." + key, lang), name=term(value, lang)))
                    elif value is not None:
                        parts.append(text("vis.sum.set", lang, what=text("vis.strips", lang), name=f"{value}%"))
            elif len(path) == 3:
                parts.append(text("vis.sum.set", lang, what=term(path[2], lang),
                                  name=term(after["finish"], lang) if isinstance(after, dict) else text("vis.default", lang)))
            elif path[-1] == "finish":
                parts.append(text("vis.sum.set", lang, what=term(path[2], lang), name=term(after, lang)))
            else:
                continue
        else:
            continue
        used += 1
    return parts + [text(f"vis.sum.set_{group}", lang, id=key) for group, key in touched], used
