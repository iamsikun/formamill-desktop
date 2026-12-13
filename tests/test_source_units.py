from decimal import Decimal

from openskp._core import multiply_matrices, transform_point
from openskp.model import Dimension

from formamill.source_audit import IDENTITY, coords, dimension_record, mm


def test_three_unit_contexts():
    assert mm("24", "inch") == Decimal("609.6")
    assert mm("61.2", "cm") == Decimal("612")
    assert mm("61.2", "mm") == Decimal("61.2")
    assert coords([1, 24, -2]) == [25.4, 609.6, -50.8]


def test_nested_non_uniform_mirror_and_translation():
    parent = [0, -1, 0, 1, 0, 0, 0, 0, 1, 10, 20, 30, 1]
    child = [-2, 0, 0, 0, 3, 0, 0, 0, 1, 4, 5, 6, 1]
    composed = multiply_matrices(multiply_matrices(IDENTITY, parent), child)
    assert transform_point((1, 2, 3), composed) == (-1, 22, 39)
    assert coords(transform_point((1, 2, 3), composed)) == [-25.4, 558.8, 990.6]


def test_repeated_definition_uses_distinct_instance_transforms():
    left = IDENTITY.copy()
    right = IDENTITY.copy()
    right[9] = 24
    point = (0, 3, 0)
    assert coords(transform_point(point, left)) == [0.0, 76.2, 0.0]
    assert coords(transform_point(point, right)) == [609.6, 76.2, 0.0]


def test_dimension_span_is_not_automatic_projection():
    oblique = Dimension(a=(0, 0, 0), b=(3, 4, 0), plane_x=(0, 0, 1), normal=(1, 0, 0))
    rec = dimension_record(oblique)
    assert abs(rec["projection_mm"] - 76.2) < 1e-9
    assert rec["endpoint_span_mm"] == 127
    assert rec["status"] == "unresolved"
    missing = dimension_record(Dimension(a=(0, 0, 0), b=(3, 4, 0)))
    assert missing["projection_mm"] is None and missing["status"] == "unresolved"


def test_dynamic_lengths_are_internal_inches_not_display_unit():
    from openskp.model import Instance
    from formamill.source_audit import dynamic_length_candidates

    # Synthetic DC: _lengthunits is display-only; the stored number is SketchUp internal inches.
    raw = {"_lengthunits": "CENTIMETERS", "lenx": "24", "_lenx_formula": "LENY + 1", "leny": "abc", "lenz": True}
    obj = Instance(attribute_dictionaries={"dynamic_attributes": raw})
    result = dynamic_length_candidates(obj)
    assert result["lenx"]["candidate_mm"] == "609.6"
    assert result["lenx"]["raw"] == "24"
    assert result["lenx"]["stored_unit"] == "inch"
    assert result["lenx"]["display_unit"] == "CENTIMETERS"
    assert "internal inches" in result["lenx"]["method"]
    assert result["lenx"]["status"] == "unresolved"
    assert "leny" not in result and "lenz" not in result
    assert obj.attribute_dictionaries["dynamic_attributes"] == raw


def test_dynamic_lengths_cross_check_geometry():
    from openskp.model import Instance
    from formamill.source_audit import dynamic_length_candidates

    obj = Instance(attribute_dictionaries={"dynamic_attributes": {
        "_lengthunits": "CENTIMETERS", "lenx": 24.0, "leny": 12.0, "lenz": 30.0}})
    result = dynamic_length_candidates(obj, [609.65, 304.8, 254.0])
    assert result["lenx"]["status"] == "matches_geometry"  # within 0.1 mm
    assert result["leny"]["status"] == "matches_geometry"
    assert result["lenz"]["status"] == "conflicts_geometry"
    assert Decimal(result["lenz"]["geometry_mm"]) == 254 and Decimal(result["lenz"]["candidate_mm"]) == 762
    # Under the old cm hypothesis lenx would have been 240 mm, which no geometry supports.
    assert Decimal(result["lenx"]["candidate_mm"]) != 240
