"""Typed furniture commands. The model never supplies a replacement project graph."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import re

from .brief import FIELDS as BRIEF_FIELDS, validate as validate_brief
from .domain import DesignError, add, compile_project, definition, detach, duplicate, integer, resize_run, um

MATERIALS = ("REF_WHITE_18", "REF_OAK_18", "REF_DARK_18", "REF_BLUE_18")
DIMENSIONS = ("width", "depth", "height", "thickness")
FAMILIES = ("base", "wall", "wardrobe", "open", "vanity", "drawers", "corner", "panel", "worktop")
LENGTH_FIELDS = ("width", "depth", "height", "thickness", "back", "toe", "gap",
                 "shelf_front_clearance", "shelf_side_clearance", "allowance")
WARNING_CODES = {
    "MANUFACTURING_SCOPE_UNCONFIRMED", "REFERENCE_RULES_AND_MACHINE_UNAPPROVED",
    "HARDWARE_MODEL_UNCONFIRMED", "PLUMBING_CLEARANCE_MISSING", "DOOR_SWING_CLEARANCE",
    "DRAWER_TRAVEL_UNCONFIRMED", "DRAWER_OPEN_CLEARANCE",
}


def record(required, optional=None):
    return {"type": "object", "properties": {**required, **(optional or {})},
            "required": list(required), "additionalProperties": False}


def choices(*values):
    return {"enum": list(values)}


def array(items, minimum=0, maximum=100):
    return {"type": "array", "items": items, "minItems": minimum, "maxItems": maximum}


def number(lo, hi, kind="integer"):
    return {"type": kind, "minimum": lo, "maximum": hi}


TEXT = {"type": "string", "minLength": 1, "maxLength": 256}
ID = {**TEXT, "maxLength": 96}
BOOL = {"type": "boolean"}
UNIT = choices("mm", "cm", "in")
VALUE = number(-100000, 100000, "number")
POINT = array(VALUE, 3, 3)
MEASURE = {"value": VALUE, "unit": UNIT}
SCOPE = {"scope": choices("instance", "linked")}
TARGET = {"target": ID}
OPERATION = record({
    "type": choices("blind_hole", "through_hole", "straight_groove", "rectangular_opening", "round_opening"),
    "face": choices("front", "back"), "at": array(VALUE, 2, 2), "size": array(VALUE, 1, 2), "depth": VALUE,
})
REQUIREMENTS = record({}, {key: {"type": "string", "maxLength": 500} for key in BRIEF_FIELDS})
COMMANDS = {
    "SetDimension": ({**TARGET, "field": choices(*DIMENSIONS), **MEASURE}, SCOPE),
    "AdjustDimension": ({**TARGET, "field": choices(*DIMENSIONS), **MEASURE}, SCOPE),
    "MatchDimension": ({**TARGET, "field": choices(*DIMENSIONS), "reference": ID}, SCOPE),
    "SetConstruction": ({**TARGET, "field": choices(*LENGTH_FIELDS[4:]), **MEASURE}, SCOPE),
    "SetShelfHeight": ({**TARGET, "shelf": ID, **MEASURE}, SCOPE),
    "AddShelf": ({**TARGET, "shelf": ID, **MEASURE}, SCOPE),
    "RemoveShelf": ({**TARGET, "shelf": ID}, SCOPE),
    "SetFront": ({**TARGET, "front": choices("open", "doors", "drawers"), "count": number(0, 12)}, SCOPE),
    "SetMaterial": ({**TARGET, "surface": choices("body", "front"), "material": choices(*MATERIALS)}, SCOPE),
    "SetGrain": ({**TARGET, "grain": choices("vertical", "horizontal", "none", "x", "y")}, SCOPE),
    "SetGlass": ({**TARGET, "glazed": BOOL}, SCOPE),
    "SetInternalDrawers": ({**TARGET, "count": number(0, 24)}, SCOPE),
    "Move": ({**TARGET, "position": POINT, "unit": UNIT}, {"relative": BOOL}),
    "Rotate": ({**TARGET, "quarter_turns": number(0, 3)}, {}),
    "Mirror": ({**TARGET, "mirrored": BOOL}, {}),
    "Copy": ({**TARGET, "new_id": ID, "position": POINT, "unit": UNIT,
              "mode": choices("linked", "independent", "mirrored")}, {}),
    "Detach": (TARGET, {}),
    "Delete": (TARGET, {}),
    "Align": ({"targets": array(ID, 2), "axis": choices("x", "y", "z")}, {}),
    "ResizeRun": ({"targets": array(ID, 1), "locked": array(ID), "allocation": choices("equal", "proportional")},
                  {**MEASURE, "keep_total": BOOL}),
    "Insert": ({"id": ID, "family": choices(*FAMILIES), "width": VALUE, "depth": VALUE, "height": VALUE,
                "unit": UNIT}, {"position": POINT, "doors": number(0, 12), "drawers": number(0, 12)}),
    "SetEdging": ({**TARGET, "board": ID, "edge": choices("x_min", "x_max", "y_min", "y_max"), **MEASURE}, SCOPE),
    "SetMachining": ({**TARGET, "board": ID, "unit": UNIT, "operations": array(OPERATION, 0, 24)}, SCOPE),
    "SetRequirements": ({"fields": REQUIREMENTS}, {}),
    "SetManufacturingScope": ({"targets": array(ID)}, {}),
}
COMMAND_SCHEMA = {"anyOf": [record({"action": choices(action), **required}, optional)
                            for action, (required, optional) in COMMANDS.items()]}
# Reference shop settings edited in the FormaMill window only. They are not part of the public tool schema, so a
# model or an external client can never propose them, and a model-written plan containing one is rejected.
RATE = {"type": "string", "minLength": 1, "maxLength": 32}
DESKTOP_COMMANDS = {
    "SetStockProfile": ({"width": VALUE, "height": VALUE, "trim": VALUE, "kerf": VALUE, "unit": UNIT}, {}),
    "SetQuoteRates": ({"rates": {"type": "object", "additionalProperties": {
        "type": "object", "additionalProperties": RATE}}}, {}),
}
DESKTOP_ONLY = frozenset(DESKTOP_COMMANDS)
DESKTOP_SCHEMA = {"anyOf": [*COMMAND_SCHEMA["anyOf"], *(record({"action": choices(action), **required}, optional)
                                                          for action, (required, optional) in DESKTOP_COMMANDS.items())]}
# Keys whose numbers are lengths. Each needs an explicit unit on the same command.
LENGTH_KEYS = ("value", "width", "depth", "height", "position", "operations", "trim", "kerf")
# Changes that alter what is released for manufacture. Never inferred by a model or
# accepted from an external client; a local request must name the scope explicitly.
HIGH_RISK = frozenset({"SetManufacturingScope"})
EDIT_INTENT = re.compile(
    r"\b(?:set|change|make|widen|narrow|raise|lower|increase|reduce|decrease|add|remove|delete|insert|create"
    r"|move|rotate|turn|mirror|flip|copy|duplicate|detach|align|resize|replace|swap|switch|use|apply|update"
    r"|adjust|match|put|place|keep|convert|extend|shorten|shrink|enlarge|edit|modify|give|split|equali[sz]e"
    r"|include|exclude|scope|fit|install|fill)\w*"
    r"|\d\s*(?:mm|cm|in(?:ch(?:es)?)?|millimet|centimet|毫米|公厘|厘米|公分|英寸)(?![a-z])"
    r"|改|换|设|加|减|删|移|建|添|增|调|镜像|旋转|复制|对齐|放|装|变成|做成|匹配|拆|缩|扩|替|用|包含|排除",
    re.I,
)
SCOPE_INTENT = re.compile(
    r"manufactur\w*\s+scope|production\s+scope|scope\s+(?:of|for)\s+(?:manufactur|production)"
    r"|制造范围|生产范围|加工范围", re.I)
_POLITE = re.compile(r"^(?:(?:can|could|would|will)\s+(?:you|we)\b|please\b|kindly\b|请(?!问)|帮|麻烦)", re.I)
_ASKS = re.compile(
    r"^(?:what|which|how|why|where|when|who|whose|is|are|was|were|does|do|did|has|have|should|shall)\b"
    r"|什么|多少|为什么|怎么样|哪|是否|请问|吗[\s。.!！?？]*$|呢[\s。.!！?？]*$", re.I)


def read_only_request(text):
    """A question about the design, not a request to change it."""
    text = text.strip()
    if _POLITE.search(text):
        return False
    return text.endswith(("?", "？")) or bool(_ASKS.search(text)) or not EDIT_INTENT.search(text)


def screen_request(turns, commands):
    """Bind model-proposed commands to what the user actually asked for."""
    if not commands:
        return
    if not turns or not all(isinstance(turn, str) for turn in turns):
        raise DesignError("A model proposal needs the user's request.")
    text = "\n".join(turns)
    if read_only_request(turns[-1]) or not EDIT_INTENT.search(text):
        raise DesignError("This request only reads the design. Ask for the change directly to preview an edit.")
    if any(cmd.get("action") in HIGH_RISK for cmd in commands) and not SCOPE_INTENT.search(text):
        raise DesignError("Manufacturing scope changes need an explicit request for the manufacturing scope.")


def require_units(cmd):
    """Reject a length without an explicit unit before anything interprets it."""
    if any(key in cmd for key in LENGTH_KEYS) and cmd.get("unit") not in UNIT["enum"]:
        raise DesignError("State a unit (mm, cm or in) for every length.")


def check(schema, value, path="input"):
    """Validate the small JSON Schema vocabulary used on the wire."""
    if "anyOf" in schema:
        for candidate in schema["anyOf"]:
            try:
                check(candidate, value, path)
                return
            except DesignError:
                pass
        raise DesignError(f"{path}: no supported schema matches.")
    if "enum" in schema and not any(type(value) is type(item) and value == item for item in schema["enum"]):
        raise DesignError(f"{path}: use one of {schema['enum']}.")
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
            raise DesignError(f"{path}: expected an object.")
        fields = schema.get("properties", {})
        if set(schema.get("required", [])) - value.keys():
            raise DesignError(f"{path}: missing required fields.")
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in fields:
                check(fields[key], item, f"{path}.{key}")
            elif additional is False:
                raise DesignError(f"{path}: unexpected field {key}.")
            elif isinstance(additional, dict):
                check(additional, item, f"{path}.{key}")
    if kind == "array":
        if not isinstance(value, list) or not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 100):
            raise DesignError(f"{path}: unexpected list length.")
        for i, item in enumerate(value):
            check(schema["items"], item, f"{path}[{i}]")
    if kind == "string" and (not isinstance(value, str) or
                             not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 4000)):
        raise DesignError(f"{path}: unexpected text length.")
    if kind == "boolean" and type(value) is not bool:
        raise DesignError(f"{path}: expected a boolean.")
    if kind in {"number", "integer"} and (
        type(value) not in ((int,) if kind == "integer" else (int, float))
        or not schema.get("minimum", -1e12) <= value <= schema.get("maximum", 1e12)
    ):
        raise DesignError(f"{path}: number outside allowed range or precision.")


def _require_targets(project, ids):
    if any(iid not in project["instances"] for iid in ids):
        raise DesignError("An object is missing. Select a current cabinet or board.")
    if len(ids) != len(set(ids)):
        raise DesignError("Select each object once.")


def _shape(project, iid, scope=None):
    instances = project["instances"]
    key = instances[iid]["definition"]
    if sum(item["definition"] == key for item in instances.values()) > 1:
        if scope is None:
            raise DesignError("This cabinet is linked. Choose this instance only or all linked instances.")
        if scope == "instance":
            detach(project, iid)
    return project["definitions"][instances[iid]["definition"]]


def _point(values, unit):
    return [integer(um(n, unit), "Position", -100_000_000) for n in values]


def _millimetres(n):
    return Decimal(n) / 1000


def _instance_shape(p, iid):
    return p["definitions"][p["instances"][iid]["definition"]]


def _delete(p, iid):
    del p["instances"][iid]
    if p["manufacturing_scope"] is not None:
        p["manufacturing_scope"] = [other for other in p["manufacturing_scope"] if other != iid]
    keep = []
    for link in p.get("run_links", []):
        if iid in link.get("members", []) or iid in link.get("companion", []):
            continue
        for key in ("span_panels", "follow_end"):
            if key in link:
                link[key] = [other for other in link[key] if other != iid]
        keep.append(link)
    if "run_links" in p:
        p["run_links"] = keep


def _apply(p, cmd, facts):
    action = cmd["action"]
    iid = cmd.get("target")
    ids = cmd.get("targets", [])
    _require_targets(p, [iid] if iid is not None else ids)
    unit = cmd.get("unit")
    if action == "Insert":
        sizes = [_millimetres(um(cmd[k], unit)) for k in ("width", "depth", "height")]
        add(p, cmd["id"], definition(cmd["family"], *sizes, doors=cmd.get("doors", 0),
                                     drawers=cmd.get("drawers", 0)),
            [_millimetres(n) for n in _point(cmd.get("position", [0, 0, 0]), unit)])
        for key, result in zip(("width", "depth", "height"), sizes):
            facts.append({"object": cmd["id"], "field": key, "input": cmd[key], "input_unit": unit,
                          "rule": "explicit", "result_um": um(result), "source": "requested"})
        return
    if action == "SetRequirements":
        values = {key: "" for key in BRIEF_FIELDS}
        values.update(p.get("requirements", {}).get("fields", {}))
        values.update(cmd["fields"])
        p["requirements"] = {"status": "draft", "fields": validate_brief(values)}
        return
    if action == "SetManufacturingScope":
        p["manufacturing_scope"] = ids
        return
    if action == "SetStockProfile":
        from .nesting import REFERENCE, plan
        profile = dict(p.get("stock_profile", REFERENCE))
        profile.update({key: integer(um(cmd[key], unit), key, 1) for key in ("width", "height", "trim", "kerf")})
        p["stock_profile"] = profile
        plan(compile_project(p), profile)        # rejects a profile the layout cannot use
        return
    if action == "SetQuoteRates":
        from .quotation import estimate
        p["quote_rates"] = deepcopy(cmd["rates"])
        estimate(compile_project(p), p["quote_rates"])   # rejects malformed rates
        return
    if action == "Align":
        index = "xyz".index(cmd["axis"])
        anchor = p["instances"][ids[0]]["origin"][index]
        for other in ids[1:]:
            p["instances"][other]["origin"][index] = anchor
        return
    if action == "ResizeRun":
        _require_targets(p, cmd["locked"])
        keep = cmd.get("keep_total", False)
        if (keep and ("value" in cmd or "unit" in cmd)) or (not keep and ("value" not in cmd or "unit" not in cmd)):
            raise DesignError("Choose keep total or provide an explicit new width and unit.")
        total = sum(_instance_shape(p, k)["width"] for k in ids) if keep else um(cmd["value"], unit)
        resize_run(p, ids, _millimetres(total), locked=cmd["locked"], allocation=cmd["allocation"])
        facts.append({"objects": ids, "field": "run_width", "result_um": total,
                      "rule": "sum_current_widths" if keep else "explicit",
                      "source": "current_project" if keep else "requested"})
        return
    item = p["instances"][iid]
    if action == "Move":
        xyz = _point(cmd["position"], unit)
        item["origin"] = [integer(a+b, "Position", -100_000_000) for a, b in zip(item["origin"], xyz)] if cmd.get("relative") else xyz
        return
    if action == "Rotate":
        item["turn"] = cmd["quarter_turns"]
        return
    if action == "Mirror":
        item["mirror"] = cmd["mirrored"]
        return
    if action == "Copy":
        mode = cmd["mode"]
        duplicate(p, iid, [_millimetres(n) for n in _point(cmd["position"], unit)],
                  independent=mode != "linked", mirrored=mode == "mirrored", new_id=cmd["new_id"])
        return
    if action == "Detach":
        _shape(p, iid, "instance")
        return
    if action == "Delete":
        _delete(p, iid)
        return
    d = _shape(p, iid, cmd.get("scope"))
    if action in {"SetDimension", "AdjustDimension", "MatchDimension", "SetConstruction", "SetShelfHeight", "AddShelf"}:
        field = cmd.get("field", cmd.get("shelf"))
        values = d["shelves"] if "shelf" in cmd else d
        base = values.get(field)
        if action == "SetShelfHeight" and base is None or action == "AddShelf" and base is not None:
            raise DesignError("Check whether the shelf already exists.")
        if action == "MatchDimension":
            reference = cmd["reference"]
            _require_targets(p, [reference])
            value = _instance_shape(p, reference)[field]
            evidence = {"reference": reference, "rule": "copy_current_field", "source": "current_project"}
        else:
            input_um = um(cmd["value"], unit)
            relative = action == "AdjustDimension"
            value = base + input_um if relative else input_um
            evidence = {"input": cmd["value"], "input_unit": unit, "source": "requested",
                        "rule": "add_to_current_field" if relative else "explicit"}
        values[field] = integer(value, field, 0 if action == "SetConstruction" else 1)
        facts.append({"object": iid, "field": field, "base_um": base, "result_um": value, **evidence})
    elif action == "RemoveShelf":
        if cmd["shelf"] not in d["shelves"]:
            raise DesignError("Select an existing shelf.")
        del d["shelves"][cmd["shelf"]]
    elif action == "SetFront":
        front, count = cmd["front"], cmd["count"]
        if (front == "open") != (count == 0):
            raise DesignError("Choose a compatible front and count.")
        d.update(doors=count if front == "doors" else 0, drawers=count if front == "drawers" else 0)
        if front != "doors":
            d["internal_drawers"] = 0
        if front == "drawers":
            d["shelves"] = {}
    elif action == "SetMaterial":
        d["material" if cmd["surface"] == "body" else "front_material"] = cmd["material"]
    elif action == "SetGrain":
        d["grain"] = cmd["grain"]
    elif action == "SetGlass":
        if cmd["glazed"] and not d["doors"]:
            raise DesignError("Add a door before specifying a glass front.")
        if cmd["glazed"] or "glass" in d:
            d["glass"] = cmd["glazed"]
    elif action == "SetInternalDrawers":
        d["internal_drawers"] = cmd["count"]
    elif action in {"SetEdging", "SetMachining"}:
        board_id = f"{iid}/{cmd['board']}"
        board = next((row for row in compile_project(p)["parts"] if row["part_id"] == board_id), None)
        if board is None:
            raise DesignError("Choose an existing board role on the target.")
        role = board["role"]
        if action == "SetEdging":
            n = integer(um(cmd["value"], unit), "Edge thickness", 0, 10000)
            edges = d["edge"].setdefault(role, deepcopy(d["edge"].get("*", {})))
            if n:
                edges[cmd["edge"]] = {"sku": f"REF_EDGE_{n}", "thickness": n, "net_deduction": n}
            else:
                edges.pop(cmd["edge"], None)
        else:
            d["operations"][role] = [
                {**op, "at": [um(n, unit) for n in op["at"]], "size": [um(n, unit) for n in op["size"]],
                 "depth": um(op["depth"], unit), "source": "Requested reference operation"}
                for op in cmd["operations"]
            ]


def issue_diff(before, after):
    def count_issues(compiled):
        counts = Counter()
        for row in compiled["issues"]:
            subject, other = row["subject"], row.get("other", "")
            if row["code"] == "DRAFT_INTERFERENCE":
                subject, other = sorted((subject, other))
            level = row.get("severity", "warning" if row["code"] in WARNING_CODES else "error")
            counts[(row["code"], subject, other, level, tuple(row.get("overlap_um", [])))] += 1
        return counts

    def rows(counts):
        return [dict(code=code, subject=subject, severity=level, count=count,
                     **({"other": other} if other else {}),
                     **({"overlap_um": list(overlap)} if overlap else {}))
                for (code, subject, other, level, overlap), count in sorted(counts.items())]

    a, b = count_issues(before), count_issues(after)
    removed, added = a - b, b - a
    prior_keys = {k[:3] for k in a}
    rank = {"info": 0, "warning": 1, "error": 2}
    def worsened(k):
        old = [x for x in removed if x[:3] == k[:3]]
        if not old or sum(n for x, n in added.items() if x[:3] == k[:3]) > sum(removed[x] for x in old):
            return True
        return any(rank.get(k[3], 2) > rank.get(x[3], 2)
                   or k[3] == x[3] and any(a > b for a, b in zip(k[4], x[4])) for x in old)

    return {"added": rows({k: n for k, n in added.items() if k[:3] not in prior_keys}),
            "worsened": rows({k: n for k, n in added.items() if k[:3] in prior_keys and worsened(k)}),
            "existing": rows(a & b), "resolved": rows(removed),
            "changed": rows({k: n for k, n in added.items() if k[:3] in prior_keys and not worsened(k)})}


def describe_change(prior, next_project, before, after):
    fields = []

    def diff(path, a, b):
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(a.keys() | b.keys()):
                diff([*path, key], a.get(key), b.get(key))
        else:
            fields.append({"field": path, "before": a, "after": b})

    diff([], prior, next_project)
    a = {row["part_id"]: row for row in before["parts"]}
    b = {row["part_id"]: row for row in after["parts"]}
    instances = [iid for iid in sorted(prior["instances"].keys() | next_project["instances"].keys())
                 if prior["instances"].get(iid) != next_project["instances"].get(iid) or
                 (iid in prior["instances"] and _instance_shape(prior, iid) != _instance_shape(next_project, iid))]
    return {"unit": "um", "fields": fields, "instances": instances,
            "parts": {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()),
                      "changed": sorted(pid for pid in a.keys() & b.keys() if a[pid] != b[pid])},
            "issues": issue_diff(before, after)}


def build_candidate(project, commands, *, allowed_measurements=None, desktop=False):
    """``desktop=True`` also accepts the desktop-only shop-setting commands (the FormaMill window's own edits)."""
    check(array(DESKTOP_SCHEMA if desktop else COMMAND_SCHEMA, 1, 16), commands, "commands")
    before = compile_project(project)
    draft = deepcopy(project)
    facts = []
    for cmd in commands:
        require_units(cmd)
        if allowed_measurements is not None and any(key in cmd for key in LENGTH_KEYS):
            values = [cmd[k] for k in ("value", "width", "depth", "height") if k in cmd]
            values += cmd.get("position", [])
            for op in cmd.get("operations", []):
                values.extend([*op["at"], *op["size"], op["depth"]])
            if any(abs(um(v, cmd["unit"])) not in allowed_measurements for v in values):
                raise DesignError("Confirm the exact measurement and unit before applying this edit.")
        _apply(draft, cmd, facts)
    after = compile_project(draft)
    change = describe_change(project, draft, before, after)
    return draft, after, {**change, "measurements": facts}
