"""Shop settings that turn on drilling and router nesting: the project keys ``joinery``, ``rule_overrides`` and
``router_profile``. Values are reference data; nothing here makes a job machine-ready (G2).

A project without these keys compiles as before. Rule values equal to the reference are not stored, and turning a
feature off removes its key, so going back gives the original revision.
"""
from __future__ import annotations

from collections import Counter

from .domain import DesignError, integer, um
from .joinery import HINGE_PLATES, PRESETS, REFERENCE as JOINERY, with_values
from .nesting import REFERENCE as STOCK, make_parts, plan, verify
from .router_nesting import DEFAULT as ROUTER, plan_router, verify_router
from .rules import INTEGER_KEYS, REFERENCE_RULES

ACTIONS = frozenset({"SetJoineryPreset", "SetJoineryRules", "SetConstructionRules", "SetRouterProfile"})
JOINERY_SIZES = tuple(k for k, v in JOINERY["REF_CONNECT_1"].items() if type(v) is int)
# The kernel reads neither of these two yet, so offering them would promise an effect they do not have.
RULE_SIZES = tuple(k for k in REFERENCE_RULES["REF_JOINERY_1"]
                   if k in INTEGER_KEYS - {"default_thickness", "drawer_top_margin"})
ROUTER_SIZES = tuple(k for k, v in ROUTER.items() if type(v) is int)


def preset_of(p):
    """The named preset a project's drilling uses, or None when drilling is off."""
    if "joinery" not in p:
        return None
    spec = p["joinery"]
    return spec.get("overrides", {}).get("connector", JOINERY[spec["rules"]]["connector"])


def _lengths(cmd, minimum):
    return {k: integer(um(v, cmd["unit"]), k, minimum, 10_000_000) for k, v in cmd.get("sizes", {}).items()}


def apply(p, cmd):
    """Apply one command to a draft project."""
    action = cmd["action"]
    values = set(cmd) - {"action", "unit"}
    if not values:
        raise DesignError("Choose at least one setting to change.")
    if values & {"reset", "remove"} and len(values) > 1:
        raise DesignError("Reset or turn off on its own, without other settings.")
    if any(cmd.get(k) is False for k in ("reset", "remove")):
        raise DesignError("Leave reset and remove out unless you want them.")
    if action == "SetJoineryPreset":
        preset = PRESETS[cmd["preset"]]
        p["joinery"] = with_values(p.get("joinery"), {"connector": preset["connector"]}, preset["rules"])
    elif action == "SetJoineryRules":
        if "joinery" not in p:
            raise DesignError("Turn on drilling before changing its rules.")
        if "remove" in cmd:
            del p["joinery"]
        elif "reset" in cmd:
            p["joinery"] = with_values({"rules": p["joinery"]["rules"]}, {"connector": preset_of(p)})
        else:
            changes = _lengths(cmd, 1)
            if "slide_positions" in cmd:
                rows = [integer(um(v, cmd["unit"]), "Slide position", 1, 10_000_000) for v in cmd["slide_positions"]]
                if rows != sorted(set(rows)):
                    raise DesignError("Slide positions must increase from the front.")
                changes["slide_positions"] = rows
            if "hinge_plate" in cmd:
                changes["hinge_plate"] = cmd["hinge_plate"]
                # Each plate has its own usual distance from the front; the other plate's would drill the wrong holes.
                changes.setdefault("hinge_plate_setback", HINGE_PLATES[cmd["hinge_plate"]])
            p["joinery"] = with_values(p["joinery"], changes)
    elif action == "SetConstructionRules":
        reference = REFERENCE_RULES[p["rules_version"]]
        if "reset" in cmd:
            p.pop("rule_overrides", None)
            return
        changes = _lengths(cmd, 1)
        if "hinges" in cmd:
            *rows, last = cmd["hinges"]
            if "up_to" in last or any("up_to" not in row for row in rows):
                raise DesignError("Every hinge row needs a door height except the last, which covers taller doors.")
            changes["hinges_by_door_height"] = [
                *([integer(um(row["up_to"], cmd["unit"]), "Door height", 1, 10_000_000), row["count"]] for row in rows),
                [None, last["count"]]]
            limits = [row[0] for row in changes["hinges_by_door_height"][:-1]]
            if limits != sorted(set(limits)):
                raise DesignError("Hinge table heights must increase.")
        overrides = {**p.get("rule_overrides", {}), **changes}
        overrides = {k: v for k, v in overrides.items() if k not in reference or v != reference[k]}
        p.pop("rule_overrides", None)
        if overrides:
            p["rule_overrides"] = overrides
    elif "remove" in cmd:
        if "router_profile" not in p:
            raise DesignError("Router nesting is already off.")
        del p["router_profile"]
    else:
        # Stored whole, like the sheet stock: the router defaults carry no version of their own.
        profile = {**ROUTER, **p.get("router_profile", {}), **_lengths(cmd, 0)}
        if "grain_axis" in cmd:
            profile["grain_axis"] = cmd["grain_axis"]
        if min(profile["sheet_width"], profile["sheet_height"]) <= 2 * profile["trim"]:
            raise DesignError("The trim leaves no usable sheet.")
        p["router_profile"] = profile


# ---------------------------------------------------------------------------------------------- reading it back

def drilling(p, compiled):
    """What is drilled and why, for an MCP client: the preset, the rules used, every operation and the joints."""
    rows = [{k: op[k] for k in ("part_id", "operation_id", "type", "face", "at", "size", "depth", "axis", "path",
                                "generated", "source", "validation_errors") if k in op}
            for op in compiled["operations"]]
    return {"unit": "um", "preset": preset_of(p), "presets": list(PRESETS), "rules": compiled.get("joinery_rules"),
            "status": "reference", "counts": dict(sorted(Counter(r.get("generated", "manual") for r in rows).items())),
            "operations": rows, "joints": compiled.get("joints", []), "machine_ready": False}


def router_layout(p, compiled):
    """The verified router layout of a project, or None when router nesting is off."""
    if "router_profile" not in p:
        return None
    layout = plan_router(compiled, p["router_profile"])
    layout["independent_verification"] = verify_router(compiled, layout)
    return layout


def start_profile(p):
    """The router settings a project starts from: its own stock sheet and the reference spacing."""
    stock = {**STOCK, **p.get("stock_profile", {})}
    return {**ROUTER, "sheet_width": stock["width"], "sheet_height": stock["height"], "trim": stock["trim"],
            "grain_axis": stock["grain_axis"]}


def _saw_sheet(sheet):
    parts, offcuts, nodes = [], [], [sheet["tree"]]
    while nodes:
        node = nodes.pop(0)
        x, y, w, h = node["rect"]
        if node["kind"] == "part":
            parts.append({"part_id": node["part_id"], "x": x, "y": y, "w": w, "h": h, "rotated_90": node["rotated_90"]})
        elif node["kind"] == "remnant":
            offcuts.append({"offcut_id": node["remnant_id"], "x": x, "y": y, "w": w, "h": h})
        nodes[:0] = node.get("children", [])
    return parts, offcuts


def _router_sheet(sheet):
    return ([{k: q[k] for k in ("part_id", "x", "y", "w", "h", "rotated_90")} for q in sheet["placements"]],
            sheet["offcuts"])


def _report(layout, read):
    """One layout in full: totals, yield by material and thickness, and where every part and offcut lies."""
    sheets, groups = [], {}
    for sheet in layout["sheets"]:
        parts, offcuts = read(sheet)
        placed, stock = sum(q["w"] * q["h"] for q in parts), sheet["width"] * sheet["height"]
        sheets.append({"stock_id": sheet["stock_id"], "material": sheet["material"], "thickness": sheet["thickness"],
                       "size": [sheet["width"], sheet["height"]], "yield": placed / stock,
                       "parts": parts, "offcuts": offcuts})
        row = groups.setdefault((sheet["material"], sheet["thickness"]), [0, 0, 0])
        for i, n in enumerate((1, placed, stock)):
            row[i] += n
    return {"sheets": len(sheets), "yield": layout["utilization"], "placed_area_um2": layout["placed_area_um2"],
            "stock_area_um2": layout["full_stock_area_um2"],
            "unplaced": [{k: row[k] for k in ("part_id", "blank", "reason") if k in row} for row in layout["unplaced"]],
            "materials": [{"material": m, "thickness": t, "sheets": n, "yield": placed / stock}
                          for (m, t), (n, placed, stock) in sorted(groups.items())],
            "profile": layout["profile"], "layout": sheets}


def nesting(p, compiled):
    """The panel-saw and router layouts with their yield. While router nesting is off, the router layout is an estimate
    on the project's own sheet (``enabled`` is false) and is not part of the reference package."""
    if not make_parts(compiled):
        return {"unit": "um", "status": "reference", "saw": None, "router": None, "machine_ready": False}
    saw = plan(compiled, p.get("stock_profile"))
    verify(compiled, saw)
    enabled = "router_profile" in p
    router = router_layout(p if enabled else {"router_profile": start_profile(p)}, compiled)
    return {"unit": "um", "status": "reference", "saw": _report(saw, _saw_sheet),
            "router": {"enabled": enabled, **_report(router, _router_sheet), "assumptions": router["assumptions"]},
            "machine_ready": False}
