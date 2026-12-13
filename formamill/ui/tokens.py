"""Design tokens for the FormaMill interface: the only place colours, type, spacing and radii are defined.

Qt-free. ``stylesheet()`` generates the application style sheet and ``palette_roles()`` the values for ``QPalette``;
``formamill.ui.qt_theme`` turns them into Qt objects. The colour values are those of docs/UI-REDESIGN.md section 6
(and the tints of the design canvas); ``tests/test_ui_tokens.py`` recomputes the contrast table from them.
"""
from __future__ import annotations

THEMES = ("light", "dark")
DENSITIES = ("compact", "comfortable")
STUDIO = {"tint": "#d8cebb"}

COLORS = {
    "light": {
        # Surfaces and lines
        "top": "#ffffff", "panel": "#fafaf9", "panel2": "#f1f1ef", "field": "#ffffff",
        "line": "#e4e4e1", "line2": "#d3d3cf", "viewport": "#e9eaea",
        # Text
        "text": "#18191b", "text2": "#5b5f66", "text3": "#62676f",
        # Roles
        "sel": "#1a5fd6", "sel_tint": "#e8f0fe", "sel_hover": "#6f9be6",
        "prop": "#0d8f84", "prop_ink": "#0b7068", "prop_tint": "#e1f3f0",
        "warn": "#9e5500", "warn_tint": "#fdf1df",
        "err": "#c42b2b", "err_tint": "#fdeaea",
        "ok": "#287030", "ok_tint": "#e7f3e6",
        # Text on the one primary (ink) button per panel
        "on_ink": "#ffffff",
    },
    "dark": {
        "top": "#1b1c1f", "panel": "#202124", "panel2": "#2a2b2f", "field": "#16171a",
        "line": "#303236", "line2": "#3d4045", "viewport": "#2b2d31",
        "text": "#ececee", "text2": "#a7abb1", "text3": "#9196a0",
        "sel": "#5b9bff", "sel_tint": "#1d2b45", "sel_hover": "#9cc2ff",
        "prop": "#38c2b2", "prop_ink": "#4fd3c3", "prop_tint": "#11302d",
        "warn": "#f0a53c", "warn_tint": "#3a2a14",
        "err": "#f07070", "err_tint": "#3b1d1d",
        "ok": "#6cc070", "ok_tint": "#1b301b",
        "on_ink": "#1b1c1f",
    },
}
# Roles whose text must read on every panel surface and on its own tint (section 6).
TEXT_ROLES = ("text", "text2", "text3", "sel", "prop_ink", "warn", "err", "ok")
SURFACES = ("top", "panel", "panel2")
TINTS = {"sel": "sel_tint", "prop_ink": "prop_tint", "warn": "warn_tint", "err": "err_tint", "ok": "ok_tint"}
# Colours drawn as lines in the 3D view (selection, proposal markup, issue markers).
LINE_ROLES = ("sel", "prop", "warn", "err", "ok")

FONT_FAMILIES = {
    "darwin": [".AppleSystemUIFont", "SF Pro Text", "Helvetica Neue", "PingFang SC", "PingFang TC"],
    "win32": ["Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", "Microsoft JhengHei UI"],
    "other": ["Inter", "Noto Sans", "Noto Sans CJK SC", "Noto Sans CJK TC"],
}
MONO_FAMILIES = ["SF Mono", "Menlo", "Cascadia Mono", "Consolas", "monospace"]
TYPE = {"title": (15, 600), "body": (13, 400), "label": (12, 500), "small": (11.5, 400), "mono": (11.5, 400)}
DENSITY = {
    "compact": {"row": 26, "field": 26, "pad": 12, "gap": 6, "left": 248, "right": 320},
    "comfortable": {"row": 30, "field": 30, "pad": 14, "gap": 8, "left": 264, "right": 340},
}
RADII = {"control": 6, "menu": 8, "floating": 10, "chip": 11}


def colors(theme):
    if theme not in COLORS:
        raise ValueError(f"Unknown theme {theme!r}.")
    return dict(COLORS[theme])


def rgb(hex_colour):
    value = hex_colour.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def luminance(hex_colour):
    def channel(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb(hex_colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    """WCAG 2 contrast ratio."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def contrast_table(theme):
    """Every pair section 6 promises, with its measured ratio and the threshold it must meet."""
    c = COLORS[theme]
    rows = [(role, surface, contrast(c[role], c[surface]), 4.5) for role in TEXT_ROLES for surface in SURFACES]
    rows += [(role, tint, contrast(c[role], c[tint]), 4.5) for role, tint in TINTS.items()]
    rows += [(role, "viewport", contrast(c[role], c["viewport"]), 3.0) for role in LINE_ROLES]
    rows += [("on_ink", "text", contrast(c["on_ink"], c["text"]), 4.5)]
    return rows


def palette_roles(theme):
    """Values for QPalette's colour roles."""
    c = COLORS[theme]
    return {
        "Window": c["panel"], "WindowText": c["text"], "Base": c["field"], "AlternateBase": c["panel2"],
        "Text": c["text"], "PlaceholderText": c["text3"], "Button": c["top"], "ButtonText": c["text"],
        "BrightText": c["err"], "Highlight": c["sel"], "HighlightedText": c["on_ink"] if theme == "dark" else c["top"],
        "ToolTipBase": c["text"], "ToolTipText": c["top"], "Link": c["sel"], "LinkVisited": c["sel"],
        "Mid": c["line2"], "Midlight": c["line"], "Dark": c["line2"], "Shadow": c["line2"], "Light": c["top"],
    }


def stylesheet(theme="light", density="compact"):
    """The application style sheet for one theme and density. Object names starting with ``FM`` are FormaMill's."""
    c = COLORS[theme]
    d = DENSITY[density]
    r = RADII
    row, field, pad = d["row"], d["field"], d["pad"]
    return f"""
QMainWindow, QMainWindow > QWidget#FMRoot {{ background: {c['panel']}; color: {c['text']}; }}
QWidget#FMTopBar, QToolBar#FMTopBar {{ background: {c['top']}; border: none; border-bottom: 1px solid {c['line']};
    padding: 4px 10px; spacing: 6px; }}
QToolBar#FMTopBar QLabel {{ color: {c['text']}; }}
QLabel#FMRevision {{ color: {c['text2']}; padding: 0 6px; }}
QLabel#FMRevision[state="failed"], QLabel#FMRevision[state="unsaved"] {{ color: {c['warn']}; }}
QToolButton#FMProject {{ font-weight: 600; color: {c['text']}; border: none; padding: 4px 8px; border-radius: {r['control']}px; }}
QToolButton#FMProject:hover, QToolButton#FMIconButton:hover {{ background: {c['panel2']}; }}
QToolButton#FMProject::menu-indicator, QToolButton#FMIconButton::menu-indicator {{ image: none; width: 0; }}
QWidget#FMTabBar {{ background: {c['panel']}; border-bottom: 1px solid {c['line']}; }}
QToolButton#FMTab {{ border: none; border-bottom: 2px solid transparent; color: {c['text2']}; padding: 8px 8px 6px 8px;
    font-weight: 500; }}
QToolButton#FMTab:checked {{ color: {c['text']}; border-bottom: 2px solid {c['text']}; }}
QToolButton#FMTab:hover {{ color: {c['text']}; }}
QPushButton[link="true"][tone="warn"] {{ color: {c['warn']}; }}
QToolButton#FMIconButton {{ border: none; padding: 4px; border-radius: {r['control']}px; color: {c['text2']}; }}
QToolButton#FMIconButton:disabled {{ color: {c['text3']}; }}
QWidget#FMStages {{ background: {c['panel2']}; border-radius: {r['menu']}px; }}
QToolButton#FMStage {{ border: none; color: {c['text2']}; padding: 3px 12px; border-radius: {r['control']}px;
    font-weight: 500; min-height: {row - 6}px; }}
QToolButton#FMStage:checked {{ background: {c['top']}; color: {c['text']}; border: 1px solid {c['line']}; }}
QPushButton#FMPaletteField {{ background: {c['panel2']}; color: {c['text3']}; border: 1px solid {c['line']};
    border-radius: {r['control']}px; padding: 3px 10px; text-align: left; min-width: 200px; min-height: {row - 4}px; }}
QPushButton#FMPaletteField:hover {{ border-color: {c['line2']}; }}
QDockWidget#FMLeft, QDockWidget#FMRight {{ color: {c['text']}; titlebar-close-icon: none; }}
QDockWidget#FMLeft::title, QDockWidget#FMRight::title {{ height: 0px; padding: 0; }}
QWidget#FMPanel {{ background: {c['panel']}; border: none; }}
QWidget#FMLeftPanel {{ background: {c['panel']}; border-right: 1px solid {c['line']}; }}
QWidget#FMRightPanel {{ background: {c['panel']}; border-left: 1px solid {c['line']}; }}
QLabel {{ color: {c['text']}; }}
QLabel[role="title"] {{ font-size: 15px; font-weight: 600; }}
QLabel[role="sub"], QLabel[role="hint"] {{ color: {c['text2']}; }}
QLabel[role="hint"] {{ font-size: 11.5px; color: {c['text3']}; }}
QLabel[role="section"] {{ font-size: 12px; font-weight: 600; color: {c['text']}; }}
QLabel[role="sum"] {{ font-size: 12px; color: {c['text3']}; }}
QLabel[role="mono"] {{ color: {c['text2']}; }}
QLabel[tone="warn"] {{ color: {c['warn']}; }}
QLabel[tone="err"] {{ color: {c['err']}; }}
QLabel[tone="ok"] {{ color: {c['ok']}; }}
QLabel[tone="prop"] {{ color: {c['prop_ink']}; }}
QLabel[tone="sel"] {{ color: {c['sel']}; }}
QLabel[tone="muted"] {{ color: {c['text3']}; }}
QLabel[chip="n"] {{ background: {c['panel2']}; color: {c['text2']}; border-radius: {r['chip']}px; padding: 2px 8px; font-size: 12px; }}
QLabel[chip="p"] {{ background: {c['prop_tint']}; color: {c['prop_ink']}; border-radius: {r['chip']}px; padding: 2px 8px; font-size: 12px; font-weight: 600; }}
QLabel[chip="w"] {{ background: {c['warn_tint']}; color: {c['warn']}; border-radius: {r['chip']}px; padding: 2px 8px; font-size: 12px; font-weight: 600; }}
QLabel[chip="e"] {{ background: {c['err_tint']}; color: {c['err']}; border-radius: {r['chip']}px; padding: 2px 8px; font-size: 12px; font-weight: 600; }}
QLabel[chip="ok"] {{ background: {c['ok_tint']}; color: {c['ok']}; border-radius: {r['chip']}px; padding: 2px 8px; font-size: 12px; font-weight: 600; }}
QFrame#FMSection {{ border: none; border-top: 1px solid {c['line']}; background: transparent; }}
QFrame#FMCard, QFrame#FMFloating, QFrame#FMEmptyModel {{ background: {c['top']}; border: 1px solid {c['line']}; border-radius: {r['floating']}px; }}
QFrame#FMActionBar, QFrame#FMViewHeader, QFrame#FMToolRail, QFrame#FMNavHint {{ background: {c['top']}; border: 1px solid {c['line2']}; border-radius: {r['menu']}px; }}
QLabel#FMLegend {{ background: {c['top']}; color: {c['text2']}; border: 1px solid {c['line2']}; border-radius: {r['menu']}px; padding: 2px 8px; }}
QFrame#FMNotice {{ background: {c['warn_tint']}; border: none; border-radius: {r['control']}px; }}
QPushButton {{ background: {c['top']}; color: {c['text']}; border: 1px solid {c['line2']}; border-radius: {r['control']}px;
    padding: 4px 12px; min-height: {row - 8}px; font-weight: 500; }}
QPushButton:hover {{ border-color: {c['text3']}; }}
QPushButton:disabled {{ color: {c['text3']}; background: {c['panel2']}; border-color: {c['line']}; }}
QPushButton[primary="true"] {{ background: {c['text']}; color: {c['on_ink']}; border-color: {c['text']}; }}
QPushButton[link="true"] {{ background: transparent; border: none; color: {c['sel']}; padding: 2px 0; text-align: left; }}
QPushButton[link="true"][tone="prop"] {{ color: {c['prop_ink']}; }}
QPushButton[seg="true"] {{ background: transparent; border: none; color: {c['text2']}; border-radius: {r['control']}px;
    padding: 2px 10px; }}
QPushButton[seg="true"]:checked {{ background: {c['top']}; color: {c['text']}; border: 1px solid {c['line']}; }}
QWidget[seg="group"] {{ background: {c['panel2']}; border-radius: {r['menu']}px; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {c['field']}; color: {c['text']};
    border: 1px solid {c['line2']}; border-radius: {r['control']}px; padding: 2px 8px; min-height: {field - 6}px;
    selection-background-color: {c['sel']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {c['sel']}; }}
QLineEdit[staged="true"] {{ border-color: {c['prop']}; color: {c['prop_ink']}; background: {c['prop_tint']}; }}
QLineEdit[invalid="true"] {{ border-color: {c['err']}; }}
QLineEdit[mixed="true"] {{ color: {c['text3']}; }}
QCheckBox {{ color: {c['text']}; spacing: 6px; min-height: {row - 6}px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {c['line2']}; border-radius: 3px;
    background: {c['field']}; }}
QCheckBox::indicator:checked {{ background: {c['sel']}; border-color: {c['sel']}; }}
QCheckBox::indicator:disabled {{ background: {c['panel2']}; border-color: {c['line']}; }}
QTreeWidget, QTreeView, QListWidget, QListView, QTableWidget, QTableView {{ background: {c['panel']}; color: {c['text']};
    border: none; alternate-background-color: {c['panel2']}; selection-background-color: {c['sel_tint']};
    selection-color: {c['text']}; outline: none; }}
QTreeView::item, QListView::item {{ min-height: {row - 4}px; }}
QTreeView::item:selected, QListView::item:selected, QTableView::item:selected {{ background: {c['sel_tint']}; color: {c['text']}; }}
QHeaderView::section {{ background: {c['panel']}; color: {c['text2']}; border: none; border-bottom: 1px solid {c['line']};
    padding: 4px 6px; font-weight: 600; font-size: 12px; }}
QStatusBar#FMStatus, QStatusBar {{ background: {c['top']}; color: {c['text2']}; border-top: 1px solid {c['line']}; }}
QStatusBar QLabel {{ color: {c['text2']}; padding: 0 6px; }}
QStatusBar QLabel[tone="warn"] {{ color: {c['warn']}; }}
QStatusBar QLabel[tone="ok"] {{ color: {c['ok']}; }}
QLineEdit#FMMeasurements {{ min-width: 90px; max-width: 120px; min-height: {row - 10}px; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QToolTip {{ background: {c['text']}; color: {c['top']}; border: none; padding: 4px 6px; }}
QMenu {{ background: {c['top']}; color: {c['text']}; border: 1px solid {c['line']}; border-radius: {r['menu']}px; padding: 4px; }}
QMenu::item {{ padding: 5px 18px; border-radius: {r['control']}px; }}
QMenu::item:selected {{ background: {c['sel_tint']}; color: {c['text']}; }}
QDialog#FMPalette {{ background: transparent; }}
QDialog#FMStudio {{ background: {c['panel']}; color: {c['text']}; }}
QLabel#FMRenderImage {{ background: {c['viewport']}; color: {c['text2']}; border-radius: {r['menu']}px; }}
QDialog#FMStudio QTabWidget::pane {{ border: none; border-top: 1px solid {c['line']}; }}
QDialog#FMStudio QTabBar::tab {{ padding: 9px 13px; background: transparent; color: {c['text2']};
    border-bottom: 2px solid transparent; }}
QDialog#FMStudio QTabBar::tab:selected {{ color: {c['text']}; border-bottom-color: {c['text']}; font-weight: 600; }}
QDialog#FMStudio QTabBar::tab:hover {{ color: {c['text']}; background: {c['panel2']}; }}
QDialog#FMStudio QToolButton[scene="true"] {{ background: {c['top']}; color: {c['text2']};
    padding: 4px; border-radius: {r['control']}px; border: 1px solid {c['line']}; }}
QDialog#FMStudio QToolButton[scene="true"]:checked {{ background: {c['sel_tint']}; color: {c['sel']};
    border-color: {c['sel']}; }}
QDialog#FMStudio QToolButton[scene="true"]:hover {{ border-color: {c['sel_hover']}; }}
QDialog#FMStudio QPushButton[photoChoice="true"] {{ color: {c['text2']}; background: {c['top']};
    min-height: 28px; padding: 4px 7px; }}
QDialog#FMStudio QPushButton[photoChoice="true"]:checked {{ color: {c['sel']}; border: 1px solid {c['sel']};
    background: {c['sel_tint']}; font-weight: 600; }}
QDialog#FMStudio QPushButton[photoChoice="true"]:hover {{ border-color: {c['sel_hover']}; }}
QPushButton#FMRenderSave {{ min-height: 34px; }}
QPushButton#FMRenderSave:enabled {{ background: {c['text']}; color: {c['on_ink']}; border-color: {c['text']};
    font-size: 15px; font-weight: 600; }}
QPushButton#FMRenderSave:enabled:hover {{ background: {c['prop_ink']}; border-color: {c['prop_ink']}; }}
QWidget#FMRenderQuick QComboBox {{ min-height: 26px; }}
QWidget#FMRenderQuick QPushButton {{ min-height: 24px; }}
QPushButton#FMRenderFinal:enabled {{ background: {c['text']}; color: {c['on_ink']}; border-color: {c['text']}; }}
QPushButton#FMRenderFinal:enabled:hover {{ background: {c['prop_ink']}; border-color: {c['prop_ink']}; }}
QFrame#FMPaletteCard {{ background: {c['top']}; border: 1px solid {c['line']}; border-radius: 12px; }}
QLineEdit#FMPaletteInput {{ border: none; border-bottom: 1px solid {c['line']}; border-radius: 0; font-size: 15px;
    padding: 10px 14px; background: transparent; }}
QListWidget#FMPaletteList {{ background: transparent; }}
QListWidget#FMPaletteList::item {{ padding: 6px 8px; border-radius: 7px; }}
QListWidget#FMPaletteList::item:selected {{ background: {c['sel_tint']}; }}
QWidget#FMStage, QWidget#FMStart {{ background: {c['panel']}; }}
QFrame#FMSheet {{ background: {c['top']}; border: 1px solid {c['line']}; }}
QMdiArea {{ background: {c['viewport']}; }}
""".strip()


def view_background(theme):
    """Flat viewport colour as the engine's packed RGBA unsigned integer (no gradient, section 6)."""
    return int(COLORS[theme]["viewport"].lstrip("#") + "ff", 16)


def view_background_role(theme, role):
    """A role colour packed as the engine's RGBA unsigned integer (selection and preselection in the 3D view)."""
    return int(COLORS[theme][role].lstrip("#") + "ff", 16)


def coin_rgb(theme, role):
    """A role colour as three floats for Coin3D nodes."""
    return tuple(v / 255 for v in rgb(COLORS[theme][role]))
