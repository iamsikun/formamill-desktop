"""Export with bounded scratch space and a revision-checked native snapshot."""
from hashlib import sha256
import json
from pathlib import Path
from xml.sax.saxutils import quoteattr
from zipfile import ZipFile

import pytest

from formamill import job
from formamill.domain import digest, encode
from formamill.fixtures import syn_box


def native_file(path, project):
    with ZipFile(path, "w") as archive:
        archive.writestr("Document.xml", (
            '<Document><ObjectData><Object name="FormaMillProject"><Properties>'
            f'<Property name="ProjectJSON"><String value={quoteattr(encode(project))}/></Property>'
            f'<Property name="Revision"><String value="{digest(project)}"/></Property>'
            '</Properties></Object></ObjectData></Document>'
        ))
        archive.writestr("Shape.brp", b"x" * (1024 * 1024))


def test_export_streams_native_and_repeats_byte_for_byte(tmp_path, monkeypatch):
    project = syn_box()
    source = tmp_path / "工程 sample.FCStd"
    native_file(source, project)
    snapshot = source.read_bytes()
    original_open = Path.open
    reads = []

    def tracked_open(path, *args, **kwargs):
        stream = original_open(path, *args, **kwargs)
        if path == source:
            read = stream.read

            def tracked_read(size=-1):
                assert 0 < size < len(snapshot)
                data = read(size)
                reads.append(len(data))
                return data

            stream.read = tracked_read
        return stream

    a, b = tmp_path / "A.zip", tmp_path / "B.zip"
    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", tracked_open)
        manifest = job.build(project, a, native=source)
    assert sum(reads) == len(snapshot)
    job.build(project, b, native=source)
    assert a.read_bytes() == b.read_bytes()
    with ZipFile(a) as archive:
        assert archive.read("project.FCStd") == snapshot
        assert json.loads(archive.read("manifest.json")) == manifest
        assert set(archive.namelist()) == set(manifest["files"]) | {"manifest.json"}
        for name, expected in manifest["files"].items():
            assert sha256(archive.read(name)).hexdigest() == expected


def test_export_checks_the_packed_revision_and_preserves_existing_files(tmp_path):
    source = tmp_path / "source.FCStd"
    output = tmp_path / "job.zip"
    native_file(source, {**syn_box(), "label": "Different revision"})
    output.write_bytes(b"prior job")
    original = source.read_bytes()
    with pytest.raises(ValueError, match="revision differs"):
        job.build(syn_box(), output, native=source)
    with pytest.raises(ValueError, match="separate"):
        job.build(syn_box(), source, native=source)
    assert output.read_bytes() == b"prior job"
    assert source.read_bytes() == original
    assert set(tmp_path.iterdir()) == {source, output}


def test_verifier_streams_native_and_only_spools_labels_without_qa(tmp_path, monkeypatch):
    from tools import verify_job

    project = syn_box()
    source, output = tmp_path / "source.FCStd", tmp_path / "job.zip"
    native_file(source, project)
    manifest = job.build(project, output, native=source)
    read = ZipFile.read

    def small_reads_only(archive, name, *args, **kwargs):
        if isinstance(name, str):
            assert not name.endswith((".FCStd", ".pdf"))
        return read(archive, name, *args, **kwargs)

    def decode(path, folder):
        assert path.name == "labels.pdf" and list(folder.iterdir()) == [path]
        return [(project["id"], digest(project), pid) for pid in manifest["part_ids"]]

    monkeypatch.setattr(ZipFile, "read", small_reads_only)
    monkeypatch.setattr(verify_job, "_decode_labels", decode)
    result = verify_job.verify(output)
    assert result["native_project"] and result["dxfs"] == len(manifest["part_ids"])


def test_disk_full_mid_export_leaves_only_the_previous_job(tmp_path, monkeypatch):
    output = tmp_path / "job.zip"
    output.write_bytes(b"prior job")
    add_bytes = job._add_bytes

    def fail_second_board(archive, name, data):
        if name == "reference-dxf/part-0002.dxf":
            # The first board and all prior outputs are inside the archive already.
            assert "reference-dxf/part-0001.dxf" in archive.namelist()
            assert list(Path(archive.filename).parent.iterdir()) == [Path(archive.filename)]
            raise OSError("disk full")
        return add_bytes(archive, name, data)

    monkeypatch.setattr(job, "_add_bytes", fail_second_board)
    with pytest.raises(OSError, match="disk full"):
        job.build(syn_box(), output)
    assert output.read_bytes() == b"prior job"
    assert list(tmp_path.iterdir()) == [output]


def test_independent_readback_checks_all_outlines_and_review_layers(tmp_path):
    from formamill.fixtures import syn_edge, syn_ops
    from tools.verify_job import compare_geometry, read_dxf

    for project in (syn_edge(), syn_ops()):
        path = tmp_path / "example.zip"
        job.build(project, path)
        with ZipFile(path) as archive:
            bom = json.loads(archive.read("bom.json"))
            parts = {part["part_id"]: part for part in bom["parts"]}
            operations = {op["operation_id"]: op for op in bom["operations"]}
            for entry in json.loads(archive.read("reference-dxf/index.json"))["board_files"]:
                part = parts[entry["part_id"]]
                ops = [operations[oid] for oid in part["operation_ids"]]
                entities = read_dxf(archive.read(entry["file"]))
                compare_geometry(entities, part, ops)
                for _, geometry in entities[:3]:
                    x = geometry[10][0]
                    geometry[10][0] = str(float(x) + 1)
                    with pytest.raises(AssertionError):
                        compare_geometry(entities, part, ops)
                    geometry[10][0] = x
                if entry["flagged_invalid_operations"]:
                    warning = next(data for kind, data in entities if kind == "TEXT")
                    warning[8] = ["FM_FRONT_THROUGH_HOLE"]
                    with pytest.raises(AssertionError):
                        compare_geometry(entities, part, ops)
