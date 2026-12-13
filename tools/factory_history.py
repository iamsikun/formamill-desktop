"""Compare real completed shop orders with revision-bound FormaMill shadow jobs."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
from hashlib import file_digest, sha256
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

REQUIRED_ORDERS = 20
DIGITAL_MM = Decimal("0.1")
EDGES = ("x_min", "x_max", "y_min", "y_max")
DIMENSIONS = tuple(f"{size}_{axis}_mm" for size in ("finished", "core", "blank") for axis in "xy")
TABLES = {
    "parts": (("part_id",), ("quantity", "material", "thickness_mm", "grain", *DIMENSIONS)),
    "edges": (("part_id", "edge"), ("sku", "thickness_mm", "net_deduction_mm")),
    "operations": (("operation_id",), ("part_id", "type", "face", "x_mm", "y_mm",
                                        "size_x_mm", "size_y_mm", "depth_mm")),
    "purchasing": (("item_id",), ("kind", "sku", "quantity")),
    "steps": (("part_id", "stage", "feature"), ("face",)),
}
RULE_FILES = ("materials_evidence", "hardware_evidence", "construction_evidence", "approval_evidence")
ORDER_FILES = ("approved_source", "legacy_records", "production_evidence", "new_job")
ORDER_FIELDS = ("order_id", *ORDER_FILES, "legacy_folder")
APPROVAL_FIELDS = ("difference_id", "explanation", "approval_evidence")
READ_ERRORS = (OSError, ValueError, KeyError, TypeError, ArithmeticError, csv.Error, BadZipFile)
SIGNED_MM_FIELDS = {"x_mm", "y_mm", "net_deduction_mm"}


def _sha(path):
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"Missing or empty evidence file: {path}")
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _inside(root, relative):
    path = (root / relative).resolve()
    if not relative or Path(relative).is_absolute() or not path.is_relative_to(root):
        raise ValueError(f"Expected a path inside the evidence folder: {relative!r}")
    return path


def _rows(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames is None or sorted(reader.fieldnames) != sorted(fields):
            raise ValueError(f"{path.name}: expected columns {', '.join(fields)}.")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path.name}:{reader.line_num}: incomplete or extra columns.")
            yield {field: value.strip() for field, value in row.items()}


def _indexed(rows, keys, name):
    indexed = {}
    for row in rows:
        key = tuple(row[field] for field in keys)
        if not all(key) or key in indexed:
            raise ValueError(f"{name}: missing or duplicate key {key}.")
        indexed[key] = row
    return indexed


def _number(text):
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid number {text!r}.") from exc
    if not value.is_finite():
        raise ValueError(f"Invalid number {text!r}.")
    return value


def _validate_legacy(table, rows):
    for row in rows.values():
        for field, value in row.items():
            if field == "quantity":
                if not value.isascii() or not value.isdecimal() or int(value) < 1:
                    raise ValueError(f"{table}: quantity must be a positive integer.")
            elif field.endswith("_mm"):
                if field == "size_y_mm" and value == "":
                    continue
                number = _number(value)
                if number <= 0 and field not in SIGNED_MM_FIELDS:
                    raise ValueError(f"{table}: invalid {field}: {value!r}.")
            elif not value and not (table == "steps" and field == "face"):
                raise ValueError(f"{table}: missing {field}.")
        if table == "edges" and row["edge"] not in EDGES:
            raise ValueError(f"edges: unknown board edge {row['edge']!r}.")


def _mm(value):
    return format(Decimal(value) / 1000, "f") if type(value) is int else ""


def _placed_parts(node):
    if node["kind"] == "part":
        yield node["part_id"]
    elif node["kind"] == "cut":
        for child in node["children"]:
            yield from _placed_parts(child)
    elif node["kind"] != "remnant":
        raise ValueError(f"Unknown shadow cut-tree entry: {node['kind']!r}.")


def _job_tables(path):
    with ZipFile(path) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate shadow job archive entries.")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest["schema_version"] != 1 or manifest["unit"] != "um":
            raise ValueError("Unsupported shadow job schema or unit.")

        def read(name):
            data = archive.read(name)
            if sha256(data).hexdigest() != manifest["files"][name]:
                raise ValueError(f"Shadow job checksum mismatch: {name}.")
            obj = json.loads(data)
            if obj["revision"] != manifest["revision"]:
                raise ValueError(f"Shadow job revision mismatch: {name}.")
            return obj

        bom = read("bom.json")
        layout = read("nesting.json")
        operations = read("operations.json")["operations"]
        purchased = read("purchasing.json")["items"]
        issues = read("validation-report.json")["issues"]

    parts = [part for part in bom["parts"] if part["in_draft_scope"] and part["classification"] == "make"]
    part_ids = {part["part_id"] for part in parts}
    if sorted(part_ids) != manifest["part_ids"] or len(parts) != len(part_ids) or not part_ids:
        raise ValueError("Shadow job board list differs from its scoped BOM.")
    if operations != [op for op in bom["operations"] if op["part_id"] in part_ids] or purchased != bom["purchasing"]:
        raise ValueError("Shadow job operation or procurement list differs from the BOM.")
    if bom["rules_version"] != manifest["rules_version"] or bom["project_id"] != manifest["project_id"]:
        raise ValueError("Shadow job rules version or project differs from the BOM.")

    result = {table: [] for table in TABLES}
    placed = Counter(pid for sheet in layout["sheets"] for pid in _placed_parts(sheet["tree"]))
    if placed + Counter(row["part_id"] for row in layout["unplaced"]) != Counter(part_ids):
        raise ValueError("Shadow cut tree and unplaced demand do not cover the scoped boards once each.")

    for part in parts:
        pid = part["part_id"]
        dimensions = {field: _mm(value) for field, value in zip(DIMENSIONS, (
            *part["finished"][:2], *part["core"][:2], *part["blank"][:2],
        ), strict=True)}
        result["parts"].append({"part_id": pid, "quantity": str(part["quantity"]), "material": part["material"],
                                "thickness_mm": _mm(part["finished"][2]), "grain": part["grain"], **dimensions})
        if pid in placed:
            result["steps"].append({"part_id": pid, "stage": "cut", "feature": "blank", "face": ""})
        for edge in EDGES:
            tape = part["edges"][edge]
            if tape:
                result["edges"].append({"part_id": pid, "edge": edge, "sku": tape["sku"],
                                        "thickness_mm": _mm(tape["thickness"]),
                                        "net_deduction_mm": _mm(tape["net_deduction"])})
                result["steps"].append({"part_id": pid, "stage": "edge", "feature": edge, "face": ""})
    for op in operations:
        oid, pid = op["operation_id"], op["part_id"]
        at = op.get("at") if isinstance(op.get("at"), list) else []
        size = op.get("size") if isinstance(op.get("size"), list) else []
        at = (at + [None, None])[:2]
        size = (size + [None, None])[:2]
        result["operations"].append({"operation_id": oid, "part_id": pid, "type": op.get("type") or "",
                                     "face": op.get("face") or "", "x_mm": _mm(at[0]), "y_mm": _mm(at[1]),
                                     "size_x_mm": _mm(size[0]), "size_y_mm": _mm(size[1]),
                                     "depth_mm": _mm(op.get("depth"))})
        if not op["validation_errors"]:
            result["steps"].append({"part_id": pid, "stage": "machine", "feature": oid, "face": op["face"]})
    for item in purchased:
        result["purchasing"].append({"item_id": item["item_id"], "kind": item["kind"],
                                     "sku": item["sku"] or "", "quantity": str(item["quantity"])})
    return manifest, result, issues


def _equal(field, legacy, shadow):
    if legacy == shadow:
        return True
    if field == "quantity":
        return int(legacy) == int(shadow)
    return bool(field.endswith("_mm") and legacy and shadow and
                abs(_number(legacy) - _number(shadow)) <= DIGITAL_MM)


def _differences(table, legacy, shadow):
    for key in sorted(legacy.keys() | shadow.keys()):
        item = {"table": table, "key": key}
        if key not in legacy or key not in shadow:
            yield {**item, "field": "row", "legacy": legacy.get(key), "shadow": shadow.get(key)}
            continue
        for field in TABLES[table][1]:
            before, after = legacy[key][field], shadow[key][field]
            if not _equal(field, before, after):
                yield {**item, "field": field, "legacy": before, "shadow": after}


def _rules(root):
    catalog = _indexed(_rows(_inside(root, "approved-rules.csv"), ("rules_version", *RULE_FILES)),
                       ("rules_version",), "approved-rules")
    rules, errors = {}, []
    for (version,), row in catalog.items():
        try:
            rules[version] = {field: _sha(_inside(root, row[field])) for field in RULE_FILES}
        except READ_ERRORS as exc:
            errors.append(f"Rules {version}: {exc}")
    return rules, errors


def _order(root, row, rules):
    order_id = row["order_id"]
    paths = {field: _inside(root, row[field]) for field in ORDER_FILES}
    evidence = {field: _sha(path) for field, path in paths.items()}
    manifest, shadow, job_issues = _job_tables(paths["new_job"])
    if manifest["project_id"].startswith("SYN_"):
        raise ValueError("A software fixture cannot be submitted as a historical shadow job.")
    folder = _inside(root, row["legacy_folder"])
    rule_hashes = rules.get(manifest["rules_version"])
    legacy_tables, deltas = {}, []
    for table, (keys, fields) in TABLES.items():
        path = _inside(root, str((folder / f"{table}.csv").relative_to(root)))
        evidence[table] = _sha(path)
        legacy = _indexed(_rows(path, (*keys, *fields)), keys, table)
        _validate_legacy(table, legacy)
        legacy_tables[table] = legacy
        deltas.extend(_differences(table, legacy, _indexed(shadow[table], keys, table)))
    for table in ("edges", "operations", "steps"):
        for item in legacy_tables[table].values():
            if (item["part_id"],) not in legacy_tables["parts"]:
                raise ValueError(f"{table}: unknown legacy part {item['part_id']!r}.")

    fingerprint = _digest({"order_id": order_id, "files": evidence, "rules": rule_hashes})
    for delta in deltas:
        delta["difference_id"] = _digest({"order": fingerprint, "delta": delta})
    decisions_path = _inside(root, str((folder / "differences.csv").relative_to(root)))
    decisions = (_indexed(_rows(decisions_path, APPROVAL_FIELDS), ("difference_id",), "differences")
                 if decisions_path.exists() else {})
    issues = []
    if rule_hashes is None:
        issues.append(f"Missing shop rule evidence for {manifest['rules_version']}.")
    for delta in deltas:
        decision = decisions.pop((delta["difference_id"],), None)
        if decision is not None:
            try:
                if not decision["explanation"]:
                    raise ValueError("Missing discrepancy explanation.")
                approval = _sha(_inside(root, decision["approval_evidence"]))
                delta["submitted_decision"] = {**decision, "sha256": approval}
            except READ_ERRORS as exc:
                issues.append(f"Decision {delta['difference_id']}: {exc}")
    if decisions:
        issues.append(f"Stale or unknown difference decisions: {', '.join(key[0] for key in sorted(decisions))}.")
    return {"order_id": order_id, "project_id": manifest["project_id"], "revision": manifest["revision"],
            "rules_version": manifest["rules_version"], "rule_evidence_sha256": rule_hashes,
            "evidence_sha256": evidence, "comparison_fingerprint": fingerprint, "issues": issues,
            "job_issues": job_issues, "differences": deltas,
            "open_differences": sum("submitted_decision" not in delta for delta in deltas)}


def reconcile_history(root):
    root = Path(root).resolve()
    issues = []
    try:
        rules, issues = _rules(root)
    except READ_ERRORS as exc:
        rules = {}
        issues.append(f"Approved rules: {exc}")
    orders = []
    evidence_pairs = set()
    try:
        entries = _indexed(_rows(_inside(root, "history.csv"), ORDER_FIELDS), ("order_id",), "history")
    except READ_ERRORS as exc:
        entries = {}
        issues.append(f"Historical order index: {exc}")
    for (oid,), row in entries.items():
        try:
            result = _order(root, row, rules)
            files = result["evidence_sha256"]
            pair = (files["approved_source"], files["production_evidence"])
            if pair in evidence_pairs:
                result["issues"].append("The same source and production evidence pair was submitted for another order.")
            evidence_pairs.add(pair)
            orders.append(result)
        except READ_ERRORS as exc:
            orders.append({"order_id": oid, "issues": [str(exc)]})
    covered = sum("differences" in order and not order["issues"] for order in orders)
    return {"required_orders": REQUIRED_ORDERS, "submitted_orders": len(entries),
            "compared_with_evidence": covered, "remaining_order_packets": max(0, REQUIRED_ORDERS - covered),
            "orders_with_open_differences": sum(order.get("open_differences", 0) > 0 for order in orders),
            "orders_with_job_issues": sum(any(i["code"] != "REFERENCE_RULES_AND_MACHINE_UNAPPROVED"
                                              for i in order.get("job_issues", [])) for order in orders),
            "issues": issues, "orders": orders, "factory_approval": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_folder", type=Path)
    args = parser.parse_args()
    report = reconcile_history(args.evidence_folder)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return int(bool(report["issues"] or report["remaining_order_packets"] or
                    report["orders_with_open_differences"] or report["orders_with_job_issues"] or
                    any(order["issues"] for order in report["orders"])))


if __name__ == "__main__":
    raise SystemExit(main())
