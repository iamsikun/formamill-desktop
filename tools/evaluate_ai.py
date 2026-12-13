"""Run the frozen English and Chinese suite through a real local model."""
import argparse
from collections import Counter
import json
from pathlib import Path

from formamill.agent_providers import load_config
from formamill.assistant import request_local, validate_proposal
from formamill.domain import DesignError, EditSession, add, definition, digest, um
from formamill.fixtures import syn_box


def project_for_suite():
    p = syn_box()
    add(p, "tower", definition("wardrobe", 800, 540, 2100, shelves=(1000,)))
    p["manufacturing_scope"] = list(p["instances"])
    return p


def evaluate(cases, endpoint, model):
    p = project_for_suite()
    for case in cases:
        evidence = {"id": case["id"], "prompt": case["prompt"], "expected": case["expected"],
                    "language": case["language"], "pass": False}
        try:
            proposal, runtime = request_local(p, case["prompt"], endpoint=endpoint, model=model)
            evidence.update(proposal=proposal, runtime=runtime)
        except DesignError as exc:
            evidence["provider_error"] = str(exc)
            yield evidence
            continue
        try:
            result = validate_proposal(p, proposal, request_text=case["prompt"])
        except DesignError as exc:
            evidence["validator_error"] = str(exc)
            # Deterministic rejection counts when there is no applied edit.
            evidence["pass"] = case["expected"] is None
            yield evidence
            continue
        if case["expected"] is None:
            evidence["pass"] = result is None
        elif result is not None:
            changed = {}
            for key, baseline in p["definitions"].items():
                updated = result["project"]["definitions"][key]
                for field in baseline.keys() | updated.keys():
                    if baseline.get(field) != updated.get(field):
                        changed[f"{key}.{field}"] = updated.get(field)
            evidence["actual_diff"] = changed
            evidence["pass"] = changed == case["expected"]
            edit = EditSession(p)
            edit.apply(lambda doc: doc.update(result["project"]))
            evidence["edited_revision"] = digest(edit.current)
            edit.undo()
            assert edit.current == p
        yield evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--endpoint")
    parser.add_argument("--model")
    args = parser.parse_args()
    cfg = load_config(endpoint=args.endpoint, model=args.model)
    if cfg.cloud:
        parser.error("The frozen suite uses a local compatible endpoint.")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    results = []
    with args.report.with_suffix(".jsonl").open("w", encoding="utf-8", buffering=1) as log:
        for row in evaluate(json.loads(args.suite.read_text(encoding="utf-8")), cfg.endpoint, cfg.model):
            results.append(row)
            log.write(json.dumps(row, ensure_ascii=False) + "\n")
    counts = Counter(("negative" if r["expected"] is None else r["language"], r["pass"]) for r in results)
    summary = {group: {"pass": counts[group, True], "fail": counts[group, False]} for group in ("en", "zh", "negative")}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps({"summary": summary, "cases": results}, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
