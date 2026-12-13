"""Unit-aware length fields, Qt-free.

A field always shows its unit. A bare number means the field's unit (``650`` in a mm field is 650 mm). A typed unit
(``60cm``, ``2 in``, ``650 mm``, ``65 厘米``) overrides it, and a leading ``+`` or ``-`` adjusts the current value
(``+50``). Values convert exactly to integer micrometres through ``domain.um`` (G1); a value that does not convert
exactly, or is ambiguous, raises ``ValueError`` with the reason, which the field shows inline.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

from ..domain import DesignError, um

UNIT_WORDS = {
    "mm": "mm", "millimetre": "mm", "millimeter": "mm", "millimetres": "mm", "millimeters": "mm", "毫米": "mm", "公厘": "mm",
    "cm": "cm", "centimetre": "cm", "centimeter": "cm", "厘米": "cm", "公分": "cm",
    "in": "in", "inch": "in", "inches": "in", '"': "in", "英寸": "in", "吋": "in",
}
_PATTERN = re.compile(r"^\s*([+-]?)\s*(\d+(?:[.,]\d+)?|[.,]\d+)\s*([^\d\s.,+-][^\d]*)?\s*$")
DECIMALS = {"mm": 1, "cm": 2, "in": 3}
PER_UNIT = {"mm": 1000, "cm": 10_000, "in": 25_400}


def parse(text, unit="mm", *, current=None, minimum=None, maximum=None):
    """Return integer micrometres for what the user typed in a field whose unit is ``unit``."""
    match = _PATTERN.match(text or "")
    if not match:
        raise ValueError("Type a number, for example 650.")
    sign, number, suffix = match.groups()
    number = number.replace(",", ".")
    typed_unit = unit
    if suffix:
        typed_unit = UNIT_WORDS.get(suffix.strip().casefold())
        if typed_unit is None:
            raise ValueError(f"Unknown unit {suffix.strip()!r}. Use mm, cm or in.")
    try:
        value = um(Decimal(number), typed_unit)
    except (DesignError, InvalidOperation) as exc:
        raise ValueError("That length does not convert exactly to micrometres.") from exc
    if sign:
        if current is None:
            raise ValueError("A relative value needs a current value.")
        value = current + value if sign == "+" else current - value
    if minimum is not None and value < minimum:
        raise ValueError(f"Use at least {format_length(minimum, unit)} {unit}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"Use at most {format_length(maximum, unit)} {unit}.")
    return value


def format_length(value_um, unit="mm"):
    """Show micrometres in a display unit without trailing zeros; display units never change stored values."""
    value = Decimal(value_um) / PER_UNIT[unit]
    text = f"{value:.{DECIMALS[unit]}f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def to_unit_value(value_um, unit="mm"):
    """The number to put into a typed command with ``"unit": unit``; exact for whole micrometres in mm."""
    value = Decimal(value_um) / PER_UNIT[unit]
    return int(value) if value == value.to_integral_value() else float(value)
