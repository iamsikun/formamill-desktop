import csv
from pathlib import Path
from shutil import copytree
from zipfile import ZipFile

import pytest

from formamill.domain import add, definition
from formamill.fixtures import syn_edge, syn_ops
from formamill.job import build
from tools.factory_history import _job_tables, main, reconcile_history

TEMPLATES = Path(__file__).resolve().parents[1] / "factory" / "templates"


def write_table(path, rows):
    with path.open(newline="", encoding="utf-8") as stream:
        columns = next(csv.reader(stream))
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture
def comparison(tmp_path):
    root = tmp_path / "shop"
    copytree(TEMPLATES, root)
    draft = syn_edge()
    draft["id"] = "TEST_R02"
    draft["definitions"]["panel"]["operations"] = syn_ops()["definitions"]["left"]["operations"]
    add(draft, "cabinet", definition("base", 600, 500, 700, doors=2), (2000, 0, 0))
    draft["manufacturing_scope"].append("cabinet")
    build(draft, root / "shadow.zip")
    for name in ("order.txt", "prior.txt", "delivery.txt", "rules.txt", "approval.txt"):
        (root / name).write_text(f"Temporary test input for {name}", encoding="utf-8")
    order = {"order_id": "TEST-1", "approved_source": "order.txt", "legacy_records": "prior.txt",
             "production_evidence": "delivery.txt", "new_job": "shadow.zip", "legacy_folder": "history"}
    write_table(root / "history.csv", [order])
    write_table(root / "approved-rules.csv", [{"rules_version": "REF_JOINERY_1", "materials_evidence": "rules.txt",
                                               "hardware_evidence": "rules.txt", "construction_evidence": "rules.txt",
                                               "approval_evidence": "approval.txt"}])
    _, tables, _ = _job_tables(root / "shadow.zip")
    for table, rows in tables.items():
        write_table(root / "history" / f"{table}.csv", [{**row, "sku": row["sku"] or "LEGACY_HINGE"}
                                                        if table == "purchasing" else row for row in rows])
    return root, order


def test_empty_pack_reports_zero_orders_and_cannot_pass(tmp_path, monkeypatch, capsys):
    root = tmp_path / "shop"
    copytree(TEMPLATES, root)
    monkeypatch.setattr("sys.argv", ["factory_history.py", str(root)])
    assert main() == 1
    report = reconcile_history(root)
    assert report["compared_with_evidence"] == 0
    assert report["remaining_order_packets"] == 20
    assert report["issues"] == []
    assert not report["factory_approval"]
    assert '"submitted_orders": 0' in capsys.readouterr().out


def test_reconciles_dimensions_edges_faces_purchases_and_steps(comparison):
    root, _ = comparison
    _, shadow, _ = _job_tables(root / "shadow.zip")
    panel = next(row for row in shadow["parts"] if row["part_id"] == "panel/board")
    assert [panel[k] for k in ("finished_y_mm", "core_y_mm", "blank_y_mm")] == ["500", "497", "503"]
    assert next(row for row in shadow["steps"] if row["feature"] == "panel/board/op3")["face"] == "back"

    panel["quantity"] = "2"
    panel["blank_y_mm"] = "503.101"
    panel["finished_y_mm"] = "500.10"
    shadow["edges"][0]["sku"] = "OTHER_TAPE"
    shadow["operations"][2]["face"] = "front"
    shadow["steps"].append({"part_id": "panel/board", "stage": "outside", "feature": "shop-route", "face": ""})
    for table in ("parts", "edges", "operations", "steps"):
        write_table(root / "history" / f"{table}.csv", shadow[table])
    report = reconcile_history(root)
    order, = report["orders"]
    assert {(delta["table"], delta["field"]) for delta in order["differences"]} == {
        ("parts", "quantity"), ("parts", "blank_y_mm"), ("edges", "sku"), ("operations", "face"),
        ("purchasing", "sku"), ("steps", "row"),
    }
    assert order["open_differences"] == 6
    assert report["remaining_order_packets"] == 19
    assert report["orders_with_job_issues"] == 1  # The real exporter retains the unresolved hinge model.


def test_decision_is_revision_bound_and_duplicate_evidence_is_flagged(comparison):
    root, entry = comparison
    report = reconcile_history(root)
    delta, = report["orders"][0]["differences"]
    write_table(root / "history/differences.csv", [{"difference_id": delta["difference_id"],
                                                    "explanation": "Test discrepancy",
                                                    "approval_evidence": "approval.txt"}])
    assert reconcile_history(root)["orders"][0]["open_differences"] == 0
    (root / "prior.txt").write_text("Changed test legacy input", encoding="utf-8")
    write_table(root / "history.csv", [entry, {**entry, "order_id": "TEST-2"}])
    first, second = reconcile_history(root)["orders"]
    assert first["open_differences"] == 1
    assert any("Stale or unknown" in issue for issue in first["issues"])
    assert any("same source and production evidence" in issue for issue in second["issues"])


def test_incomplete_or_changed_job_data_is_rejected(comparison):
    root, _ = comparison
    with ZipFile(root / "shadow.zip") as original, ZipFile(root / "tampered.zip", "w") as tampered:
        for name in original.namelist():
            data = original.read(name)
            tampered.writestr(name, data + b"\n" if name == "operations.json" else data)
    (root / "tampered.zip").replace(root / "shadow.zip")
    report = reconcile_history(root)
    assert report["compared_with_evidence"] == 0
    assert report["orders"][0]["issues"] == ["Shadow job checksum mismatch: operations.json."]
