"""Compute the FormaMill acceptance layers from the required gate outcomes."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VALID = {"PASS", "FAIL", "BLOCKED", "NOT_RUN"}
LAYERS = {"S": "SOFTWARE_MVP_READY", "R": "WORKFLOW_REPLACEMENT_VERIFIED", "F": "FACTORY_RELEASED"}
REQUIRED_FIELDS = {
    "inputs", "source_commit", "environment", "executed_at", "expected", "actual",
    "evidence", "reproduce", "owner",
}


def compute(spec, records):
    expected = [gate["id"] for gate in spec["gates"]]
    if len(expected) != len(set(expected)) or set(records) != set(expected):
        raise ValueError("Results must contain every required gate exactly once.")
    for name, record in records.items():
        status = record["status"]
        if status not in VALID or not REQUIRED_FIELDS <= record.keys():
            raise ValueError(f"{name}: invalid or incomplete record.")
        if status == "PASS" and not all(record.get(field) for field in (
            "inputs", "source_commit", "environment", "executed_at", "actual", "evidence", "reproduce"
        )):
            raise ValueError(f"{name}: PASS requires executed evidence and attribution.")
        if status == "BLOCKED" and not all(record.get(field) for field in ("required_input", "owner", "reproduce")):
            raise ValueError(f"{name}: BLOCKED requires input, owner and verification.")
    layers = {label: all(records[k]["status"] == "PASS" for k in expected if k.startswith(prefix + "-"))
              for prefix, label in LAYERS.items()}
    attained = [label for label, passed in layers.items() if passed]
    return {
        **layers, "FULL_MVP_ACCEPTED": all(layers.values()),
        "highest_passed_layer": attained[-1] if attained else None,
        "counts": {prefix: {status: sum(records[k]["status"] == status for k in expected
                                         if k.startswith(prefix + "-"))
                            for status in sorted(VALID)} for prefix in LAYERS},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="Refresh derived status in acceptance-results.json.")
    args = parser.parse_args()
    spec = json.loads((ROOT / "acceptance.yaml").read_text(encoding="utf-8"))
    path = ROOT / "acceptance-results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    derived = compute(spec, data["results"])
    if args.update:
        data["summary"] = derived
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif derived != data["summary"]:
        parser.exit(1, "Stored summary is stale. Run tools/acceptance.py --update.\n")
    print(json.dumps(derived, indent=2))


if __name__ == "__main__":
    main()
