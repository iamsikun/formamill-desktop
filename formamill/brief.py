"""Capture a customer brief without applying manufacturing changes."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .domain import DesignError

FIELDS = {
    "space": "Space",
    "modules": "Cabinet groups",
    "measurements": "Stated measurements and units",
    "materials": "Materials and finishes",
    "budget_php": "Budget in PHP",
    "functions": "Functions",
    "hardware_preferences": "Hardware preferences",
    "clearances": "Clearances and utilities",
    "site_measurements": "Site measurements to confirm",
}


def validate(value):
    if not isinstance(value, dict) or value.keys() != FIELDS.keys():
        raise DesignError("Brief requires all fields. Unknown values may be blank.")
    if any(not isinstance(text, str) or len(text) > 2000 for text in value.values()):
        raise DesignError("Each brief field must be text of up to 2000 characters.")
    if value["budget_php"].strip():
        try:
            amount = Decimal(value["budget_php"])
            if not amount.is_finite() or amount < 0:
                raise DesignError("Use a nonnegative PHP budget.")
        except InvalidOperation as exc:
            raise DesignError("Use a numeric PHP budget or leave it blank.") from exc
    return {k: text.strip() for k, text in value.items()}
