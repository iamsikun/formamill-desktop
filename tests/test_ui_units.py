"""Length fields: bare numbers in the field's unit, typed units, relative values, exact micrometres (G1)."""
import pytest

from formamill.ui.units import format_length, parse, to_unit_value


@pytest.mark.parametrize("text,unit,expected", [
    ("650", "mm", 650_000), ("650.5", "mm", 650_500), (" 650 ", "mm", 650_000), ("65", "cm", 650_000),
    ("60cm", "mm", 600_000), ("60 cm", "mm", 600_000), ("2in", "mm", 50_800), ('2"', "mm", 50_800),
    ("650mm", "cm", 650_000), ("65 厘米", "mm", 650_000), ("650 毫米", "cm", 650_000), ("65公分", "mm", 650_000),
    ("650,5", "mm", 650_500), (".5", "cm", 5_000),
])
def test_absolute(text, unit, expected):
    assert parse(text, unit) == expected


def test_relative_uses_current_value():
    assert parse("+50", "mm", current=600_000) == 650_000
    assert parse("-5cm", "mm", current=600_000) == 550_000
    with pytest.raises(ValueError):
        parse("+50", "mm")


@pytest.mark.parametrize("text", ["", "abc", "6 0", "60 parsecs", "1.0001", "--5", "5+5"])
def test_rejects(text):
    with pytest.raises(ValueError):
        parse(text, "mm")


def test_bounds():
    with pytest.raises(ValueError, match="at least"):
        parse("0", "mm", minimum=1)
    with pytest.raises(ValueError, match="at most"):
        parse("5000", "mm", maximum=4_000_000)


def test_format_never_changes_stored_values():
    assert format_length(650_000, "mm") == "650"
    assert format_length(650_500, "mm") == "650.5"
    assert format_length(650_000, "cm") == "65"
    assert format_length(50_800, "in") == "2"
    assert parse(format_length(650_500, "mm"), "mm") == 650_500
    assert to_unit_value(650_000) == 650 and to_unit_value(650_500) == 650.5
