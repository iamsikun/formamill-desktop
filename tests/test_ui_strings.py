"""Every interface string exists in English, Simplified and Traditional Chinese (G8)."""
import importlib
import pkgutil
import re
import string

import formamill.ui as ui
from formamill.traditional_zh import TRADITIONAL
from formamill.ui import strings

CJK = re.compile(r"[㐀-鿿豈-﫿]")


def load_all():
    """Import every Qt-free interface module so its strings are registered."""
    for info in pkgutil.iter_modules(ui.__path__):
        if not info.ispkg:
            importlib.import_module(f"formamill.ui.{info.name}")


def fields(value):
    return sorted(name for _, name, _, _ in string.Formatter().parse(value) if name)


def test_three_languages_complete_and_consistent():
    load_all()
    assert len(strings.S) > 80
    for key, value in strings.S.items():
        assert len(value) == 3 and all(value), key
        en, hans, hant = value
        assert not CJK.search(en), f"CJK in English: {key}"
        assert fields(en) == fields(hans) == fields(hant), key
        if CJK.search(hans):
            assert CJK.search(hant), key


def test_traditional_registered_for_legacy_helper():
    load_all()
    for en, hans, hant in strings.S.values():
        if hans != hant:
            assert TRADITIONAL.get(hans) == hant


def test_text_lookup():
    assert strings.text("stage.check", "en") == "Check"
    assert strings.text("stage.check", "zh-Hans") == "检查"
    assert strings.text("stage.check", "zh-Hant") == "檢查"
    assert strings.text("status.issues", "en", n=3) == "3 issues"
    assert strings.text("stage.check", "fr") == "Check"
