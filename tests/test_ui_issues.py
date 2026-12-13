"""UI5: Check groups every issue by code and kind, labels every code in three languages, and offers a fix only for
verified commands; a fix opens as a proposal that clears only its own code."""
from pathlib import Path
import re

from formamill.agent_commands import build_candidate
from formamill.domain import compile_project
from formamill.fixtures import batch, syn_f01, syn_ops
from formamill.ui import issues

ROOT = Path(__file__).resolve().parents[1]


def workbench_issues():
    """workbench.ISSUES without importing the engine: read the literal from the source."""
    import ast
    tree = ast.parse((ROOT / "formamill" / "workbench.py").read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "ISSUES")
    return ast.literal_eval(node.value)


ZH = workbench_issues()


def emitted_codes():
    codes = set()
    for name in ("domain.py", "nesting.py", "quotation.py", "rules.py"):
        codes |= set(re.findall(r'"([A-Z][A-Z_]{6,})"', (ROOT / "formamill" / name).read_text(encoding="utf-8")))
    return {c for c in codes if not c.startswith("REF_")}


def test_every_code_has_a_kind_and_three_labels():
    for code in emitted_codes():
        assert code in issues.KIND_OF, code
        en, hans, hant = issues.LABELS[code]
        assert en and hans and hant
        assert ZH[code] == hans, code      # Simplified matches the workbench table


def test_groups_and_counts():
    c = compile_project(syn_f01())
    g = issues.groups(c, "en")
    assert sum(x["count"] for x in g) == len(c["issues"]) == issues.counts(c)["all"]
    kinds = [x["kind"] for x in g]
    assert kinds == sorted(kinds, key=issues.KINDS.index)
    edge = next(x for x in g if x["code"] == "EDGE_BANDING_UNDEFINED")
    assert edge["label"] == "Edge banding not set" and edge["tone"] == "warn" and edge["boards"] > 0
    assert edge["cabinets"] == ["center", "left", "right"]
    evidence = next(x for x in g if x["code"] == "REFERENCE_RULES_AND_MACHINE_UNAPPROVED")
    assert evidence["summary"] == "project" and issues.next_action(evidence) is None
    assert issues.groups(c, "zh-Hant")[0]["label"] != g[0]["label"]
    only = issues.groups(c, filter_kind="assumed")
    assert only and all(x["kind"] == "assumed" for x in only)


def test_invalid_kind_blocks():
    p = syn_ops()
    c = compile_project(p)
    invalid = [x for x in issues.groups(c) if x["kind"] == "invalid"]
    assert all(x["tone"] == "err" for x in invalid)


def test_no_readiness_percentage_and_no_unverified_fix():
    c = compile_project(batch())
    for group in issues.groups(c):
        assert "%" not in group["summary"]
        assert not group["fix"]
    assert issues.FIXES == {}


def test_fix_mechanism_clears_only_its_own_code(monkeypatch):
    """With a (test-only) verified fix registered, the commands it produces remove that code and nothing else."""
    p = syn_f01()

    def scope_all(project, group):
        return [{"action": "SetManufacturingScope", "targets": sorted(project["instances"])}]

    p["manufacturing_scope"] = None
    monkeypatch.setitem(issues.FIXES, "MANUFACTURING_SCOPE_UNCONFIRMED", scope_all)
    before = compile_project(p)
    group = next(x for x in issues.groups(before) if x["code"] == "MANUFACTURING_SCOPE_UNCONFIRMED")
    assert group["fix"]
    _, after, change = build_candidate(p, issues.fix_commands(p, group))
    resolved = {row["code"] for row in change["issues"]["resolved"]}
    added = change["issues"]["added"] + change["issues"]["worsened"]
    assert resolved == {"MANUFACTURING_SCOPE_UNCONFIRMED"} and not added
