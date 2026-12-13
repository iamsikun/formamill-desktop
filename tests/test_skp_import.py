"""SKP ledger source registration and the pure-data instance tree (synthetic models)."""
from decimal import Decimal

import pytest
from openskp.model import Definition, Instance, Layer, Material, SkpModel, Vertex

from formamill import source_audit
from formamill.skp_preview import instance_tree
from formamill.source_audit import (definition_local_bounds, instance_local_extent_mm, sha,
                                    skp_sources, source_status)


def _box(def_id, name, size, **extra):
    x, y, z = size
    corners = [(a, b, c) for a in (0, x) for b in (0, y) for c in (0, z)]
    return Definition(id=def_id, name=name, vertices={i: Vertex(i, *p) for i, p in enumerate(corners)}, **extra)


def _matrix(linear=(1, 0, 0, 0, 1, 0, 0, 0, 1), origin=(0, 0, 0)):
    return [*linear, *origin, 1.0]


def _model():
    panel = _box(1, "Panel", (24, 0.75, 30))
    cabinet = Definition(id=2, name="Cabinet", instances=[
        Instance(name="Left", ref_idx=1, matrix=_matrix()),
        Instance(name="Right", ref_idx=1, matrix=_matrix((-1, 0, 0, 0, 1, 0, 0, 0, 1), (48, 0, 0)), material_id=7,
                 layer="Doors", attribute_dictionaries={"Plugin": {"blob": b"\x01\xff", "n": 3}}),
    ])
    root = Definition(id=0, name="", instances=[
        Instance(name="Base A", ref_idx=2, matrix=_matrix(origin=(10, 0, 0)), material_id=5, layer="Cabinets",
                 attribute_dictionaries={"dynamic_attributes": {
                     "_lengthunits": "CENTIMETERS", "lenx": 48.0, "leny": 1.0, "lenz": 30.0}}),
        Instance(name="Ghost", ref_idx=99, matrix=_matrix()),
    ])
    return SkpModel(version="synthetic", definitions={1: panel, 2: cabinet}, root=root,
                    layers=[Layer("Layer0"), Layer("Cabinets"), Layer("Doors")],
                    materials_by_id={5: Material(name="Oak", id=5), 7: Material(name="White", id=7)})


def test_unregistered_skp_is_accepted_with_hash(tmp_path):
    path = tmp_path / "Customer Kitchen.skp"
    path.write_bytes(b"synthetic not-really-skp bytes")
    assert source_status(path) == "unregistered_source"
    assert len(sha(path)) == 64


def test_registered_name_still_integrity_checked(tmp_path, monkeypatch):
    path = tmp_path / "registered.skp"
    monkeypatch.setitem(source_audit.EXPECTED_SKP, path.name, (1, "0" * 64))
    path.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="integrity"):
        source_status(path)


def test_registered_name_with_expected_hash_is_verified(tmp_path, monkeypatch):
    path = tmp_path / "registered.skp"
    path.write_bytes(b"synthetic registered")
    monkeypatch.setitem(source_audit.EXPECTED_SKP, path.name, (path.stat().st_size, sha(path)))
    assert source_status(path) == "registered_verified"
    renamed = tmp_path / "copy.skp"
    renamed.write_bytes(path.read_bytes())
    assert source_status(renamed) == "registered_content_renamed"


def test_source_discovery_accepts_any_skp(tmp_path, monkeypatch):
    monkeypatch.setitem(source_audit.EXPECTED_SKP, "registered.skp", (1, "0" * 64))
    for name in ("b.skp", "registered.skp", "a.skp", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    assert [p.name for p in skp_sources(tmp_path)] == ["registered.skp", "a.skp", "b.skp"]
    assert skp_sources(tmp_path / "a.skp") == [tmp_path / "a.skp"]


def test_local_extent_includes_nested_and_scale():
    model = _model()
    definitions = {"root": model.root, **{str(k): v for k, v in model.definitions.items()}}
    assert definition_local_bounds(definitions, "2") == ([0.0, 0.0, 0.0], [48.0, 0.75, 30.0])
    extent = instance_local_extent_mm(definition_local_bounds(definitions, "2"), _matrix((2, 0, 0, 0, 1, 0, 0, 0, 1)))
    assert extent == pytest.approx([2438.4, 19.05, 762.0])


def test_instance_tree_preserves_hierarchy_and_source_data():
    nodes = {node["path"]: node for node in instance_tree(_model())}
    assert list(nodes) == ["/root", "/root/0", "/root/0/0", "/root/0/1", "/root/1"]
    assert all(node["mapping"] in {"unresolved", "import_failed"} for node in nodes.values())
    assert nodes["/root"]["children"] == ["/root/0", "/root/1"]
    cabinet, left, right = nodes["/root/0"], nodes["/root/0/0"], nodes["/root/0/1"]
    assert cabinet["mapping"] == "unresolved" and cabinet["parent"] == "/root"
    assert cabinet["definition_name"] == "Cabinet" and cabinet["instance_name"] == "Base A"
    assert cabinet["bounds_mm"] == [[254.0, 0.0, 0.0], [1473.2, 19.05, 762.0]]
    assert cabinet["layer"] == "Cabinets" and cabinet["material_name"] == "Oak"
    # Children inherit layer/material unless they override them.
    assert left["layer"] == "Cabinets" and left["material_id"] == 5 and not left["mirrored"]
    assert right["layer"] == "Doors" and right["material_name"] == "White"
    assert right["mirrored"] and right["determinant"] == -1
    assert right["transform_inch"][9:12] == [58, 0, 0]
    assert right["bounds_mm"] == [[863.6, 0.0, 0.0], [1473.2, 19.05, 762.0]]
    assert right["attribute_dictionaries"] == {"Plugin": {"blob": {"opaque_bytes_hex": "01ff"}, "n": 3}}
    dynamic = cabinet["dynamic_length_candidates"]
    assert dynamic["lenx"]["status"] == "matches_geometry" and Decimal(dynamic["lenx"]["candidate_mm"]) == Decimal("1219.2")
    assert dynamic["leny"]["status"] == "conflicts_geometry"
    assert dynamic["lenz"]["status"] == "matches_geometry"
    assert nodes["/root/1"]["mapping"] == "import_failed" and nodes["/root/1"]["definition_name"] is None
