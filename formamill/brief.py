"""Capture a customer brief without applying manufacturing changes."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json

from .assistant import _record, request_json, request_measurements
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
SCHEMA = _record({key: {"type": "string"} for key in FIELDS})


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


def propose(text, *, endpoint, model):
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise DesignError("Enter a brief of 1 to 4000 characters.")
    request = {"model": model, "temperature": 0, "max_tokens": 500,
               "messages": [
                   {"role": "system", "content": (
                       "Extract a draft cabinet customer brief in the user's language. Return all requested keys. "
                       "Use an empty string for unknown values. Do not invent dimensions, brands, cost, or measurements "
                       "from photos. Preserve explicit measurements and their units. List needed site measurements separately. "
                       "budget_php is digits or decimal only if the user states a PHP budget. No commands or approvals. "
                       "Fields: " + json.dumps(FIELDS)
                   )},
                   {"role": "user", "content": text}
               ],
               "response_format": {"type": "json_schema", "json_schema": {
                   "name": "customer_brief", "strict": True, "schema": SCHEMA}}}
    value, evidence = request_json(request, endpoint=endpoint)
    value = validate(value)
    if not request_measurements("\n".join(value.values())) <= request_measurements(text):
        raise DesignError("The brief contains a dimension absent from the request. Review the input.")
    return {"status": "draft", "fields": value}, evidence
