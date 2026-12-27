"""Sharing the DXF tables between boards must not change a byte of any file."""
from io import StringIO

import ezdxf
import pytest

from formamill import fixtures, job
from formamill.domain import compile_project


@pytest.mark.parametrize("name", ["syn_box", "syn_f01", "syn_f03", "syn_edge", "syn_ops", "batch"])
def test_board_files_equal_the_library_writer(name, monkeypatch):
    compiled = compile_project(getattr(fixtures, name)())
    operations = {op["operation_id"]: op for op in compiled["operations"]}
    monkeypatch.setattr(ezdxf.options, "write_fixed_meta_data_for_testing", True)
    job._shared_sections.cache_clear()
    boards = [row for row in compiled["parts"] if row["classification"] == "make"][:40]
    for row in boards * 2:
        rows = [operations[i] for i in row["operation_ids"]]
        stream = StringIO()
        doc = job._board_document(row, rows)[0]
        doc.write(stream)
        assert job._dxf_board(row, rows)[0] == doc.encode(stream.getvalue()), row["part_id"]
    assert job._shared_sections.cache_info().hits >= len(boards)
