"""UI1: the token module is the only source of interface colours, and section 6's contrast table holds."""
from pathlib import Path
import re

import pytest

from formamill.ui import tokens

ROOT = Path(__file__).resolve().parents[1]
# Interface code. Excluded on purpose: freecad_host.py (material colours of the model itself, project data) and
# drawings.py (colours of the exported PDF drawings, an output format, not the interface).
INTERFACE = [*sorted((ROOT / "formamill" / "ui").rglob("*.py")), ROOT / "formamill" / "shell.py",
             ROOT / "formamill" / "workbench.py", ROOT / "formamill" / "assistant_dock.py",
             ROOT / "formamill" / "desktop_locale.py", ROOT / "desktop" / "FormaMill" / "InitGui.py",
             *sorted((ROOT / "tools" / "ui_probes").glob("*"))]
LITERAL = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![\w-])|\brgba?\(|QColor\(\s*['\"]|Qt\.(?:red|green|blue|white|black)\b")


def test_no_colour_literals_outside_tokens():
    offenders = []
    for path in INTERFACE:
        if path.name == "tokens.py" or path.suffix not in (".py", ".FCMacro"):
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if LITERAL.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_icons_use_current_colour_only():
    icons = sorted((ROOT / "desktop" / "FormaMill" / "assets" / "icons" / "ui").glob("*.svg"))
    assert len(icons) >= 50
    for icon in icons:
        svg = icon.read_text(encoding="utf-8")
        assert 'viewBox="0 0 24 24"' in svg and 'stroke-width="1.6"' in svg, icon.name
        assert not re.search(r"#[0-9a-fA-F]{3,6}", svg), icon.name


@pytest.mark.parametrize("theme", tokens.THEMES)
def test_section_six_contrast_table(theme):
    failures = [(a, b, round(r, 2)) for a, b, r, minimum in tokens.contrast_table(theme) if r < minimum]
    assert not failures


def test_section_six_values_are_exact():
    light, dark = tokens.COLORS["light"], tokens.COLORS["dark"]
    expected = {"sel": ("#1a5fd6", "#5b9bff"), "prop": ("#0d8f84", "#38c2b2"), "prop_ink": ("#0b7068", "#4fd3c3"),
                "warn": ("#9e5500", "#f0a53c"), "err": ("#c42b2b", "#f07070"), "ok": ("#287030", "#6cc070"),
                "text": ("#18191b", "#ececee"), "top": ("#ffffff", "#1b1c1f"), "panel": ("#fafaf9", "#202124"),
                "panel2": ("#f1f1ef", "#2a2b2f"), "viewport": ("#e9eaea", "#2b2d31"), "text2": ("#5b5f66", "#a7abb1"),
                "text3": ("#62676f", "#9196a0")}
    for role, (a, b) in expected.items():
        assert (light[role], dark[role]) == (a, b), role


def test_contrast_matches_wcag_examples():
    assert round(tokens.contrast("#000000", "#ffffff"), 2) == 21.0
    assert round(tokens.contrast("#777777", "#ffffff"), 2) == 4.48


@pytest.mark.parametrize("theme", tokens.THEMES)
@pytest.mark.parametrize("density", tokens.DENSITIES)
def test_stylesheet_uses_only_its_theme(theme, density):
    sheet = tokens.stylesheet(theme, density)
    other = "dark" if theme == "light" else "light"
    used = set(re.findall(r"#[0-9a-fA-F]{6}", sheet))
    assert used <= set(tokens.COLORS[theme].values())
    assert used - set(tokens.COLORS[other].values()), "the two themes must differ"
    assert sheet.count("{") == sheet.count("}")


def test_palette_roles_cover_qt_roles():
    roles = tokens.palette_roles("dark")
    assert {"Window", "WindowText", "Base", "Text", "Button", "ButtonText", "Highlight"} <= roles.keys()
    assert tokens.view_background("light") == 0xE9EAEAFF
