"""Exact decimal reference quoting with explicit missing rates."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .nesting import make_parts


def estimate(compiled, rates=None):
    rates = rates or {}
    amounts = defaultdict(Decimal)
    for row in make_parts(compiled):
        x, y, _ = row["blank"]
        amounts[("material", row["material"], "m2")] += Decimal(x * y) / 10**12
        for edge, spec in row["edges"].items():
            if spec:
                length = row["finished"][1 if edge.startswith("x") else 0]
                amounts[("edging", spec["sku"], "m")] += Decimal(length) / 10**6
    scope = {r["module_id"] for r in compiled["parts"] if r["in_draft_scope"]}
    for item in compiled["purchasing"]:
        iid = item.get("module_id") or item["part_id"].split("/", 1)[0]
        if iid not in scope:
            continue
        amounts[("purchase", item["sku"] or f"UNCONFIRMED_{item['kind']}", "each")] += item["quantity"]
    excluded = []
    for operation in compiled["operations"]:
        if operation["part_id"].split("/", 1)[0] not in scope:
            continue
        if operation["validation_errors"]:
            excluded.append({"operation_id": operation["operation_id"], "errors": operation["validation_errors"]})
            continue
        amounts[("machining", operation.get("type", "unresolved"), "each")] += 1
    for name in ("labor", "installation", "transport", "waste_allowance"):
        amounts[("service", name, "job")] = Decimal(1)
    rows = []
    for (category, key, unit), quantity in sorted(amounts.items()):
        rate = rates.get(category, {}).get(key)
        if rate is None:
            total = None
        else:
            try:
                rate = Decimal(str(rate))
                if not rate.is_finite() or rate < 0:
                    raise ValueError(f"Invalid PHP rate for {key}.")
            except InvalidOperation as exc:
                raise ValueError(f"Invalid PHP rate for {key}.") from exc
            total = (rate * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rows.append({"label": f"{category.title()} / {key}", "category": category, "sku": key,
                     "unit": unit, "quantity": format(quantity, "f"), "rate_php": str(rate) if rate is not None else None,
                     "amount_php": str(total) if total is not None else None})
    subtotal = sum((Decimal(row["amount_php"]) for row in rows if row["amount_php"] is not None), Decimal("0.00"))
    markup = rates.get("markup_percent")
    if markup is not None:
        markup = Decimal(str(markup))
        if not markup.is_finite() or not 0 <= markup <= 10000:
            raise ValueError("Invalid reference markup percent.")
        added = (subtotal * markup / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rows.append({"label": "Markup on priced items", "category": "markup", "sku": "markup",
                     "unit": "percent", "quantity": str(markup), "rate_php": None, "amount_php": str(added)})
        subtotal += added
    return {"schema_version": 1, "revision": compiled["revision"], "classification": "reference", "currency": "PHP",
            "lines": rows, "priced_subtotal_php": str(subtotal),
            "unpriced_count": sum(row["amount_php"] is None for row in rows),
            "excluded_invalid_operations": excluded,
            "assumption": "Priced subtotal excludes all unpriced lines and operations that fail validation. Blank area before shop-specific waste and remnants."}
