"""Versioned reference construction rules. Distances are integer micrometres.

These values are REFERENCE defaults, not factory-approved process data. A project may override individual
keys through ``rule_overrides``; the effective rule set is hashed into the manufacturing digest so any change
stales earlier reviews.
"""
from __future__ import annotations

from copy import deepcopy

REFERENCE_RULES = {
    "REF_JOINERY_1": {
        "status": "reference",
        "default_thickness": 18_000,
        "toe_setback": 55_000,
        "drawer_wall": 12_000,
        "drawer_base": 6_000,
        "drawer_side_clearance": 13_000,
        "internal_drawer_side_clearance": 25_000,
        "drawer_depth_clearance": 35_000,
        "drawer_front_offset": 10_000,
        "drawer_lift": 8_000,
        "drawer_top_margin": 16_000,
        "drawer_max_wall_height": 150_000,
        "glass_rail": 45_000,
        "glass_thickness": 6_000,
        # Hinges per door by door height: (maximum door height inclusive, hinge count); None = any height.
        "hinges_by_door_height": [[900_000, 2], [1_600_000, 3], [2_200_000, 4], [None, 5]],
    },
}

INTEGER_KEYS = {key for key, value in REFERENCE_RULES["REF_JOINERY_1"].items() if isinstance(value, int)}


def effective_rules(p):
    """Return the rule set for a project, applying validated overrides."""
    from .domain import DesignError, integer

    try:
        rules = deepcopy(REFERENCE_RULES[p["rules_version"]])
    except KeyError as exc:
        raise DesignError("Unknown rule set.") from exc
    overrides = p.get("rule_overrides", {})
    if not isinstance(overrides, dict) or set(overrides) - set(rules) - {"note"}:
        raise DesignError("Unknown rule override.")
    for key, value in overrides.items():
        if key in INTEGER_KEYS:
            rules[key] = integer(value, f"Rule {key}", 1, 10_000_000)
        elif key == "hinges_by_door_height":
            if (not isinstance(value, list) or not value or value[-1][0] is not None
                    or any(not isinstance(row, list) or len(row) != 2 for row in value)):
                raise DesignError("Hinge table must end with an open-ended row.")
            limits = [row[0] for row in value[:-1]]
            if limits != sorted(limits) or any(type(v) is not int or v <= 0 for v in limits):
                raise DesignError("Hinge table heights must increase.")
            for _, count in value:
                integer(count, "Hinge count", 1, 12)
            rules[key] = deepcopy(value)
        elif key == "note":
            rules[key] = str(value)
    return rules


def hinge_count(rules, door_height):
    for limit, count in rules["hinges_by_door_height"]:
        if limit is None or door_height <= limit:
            return count
    raise AssertionError("unreachable")
