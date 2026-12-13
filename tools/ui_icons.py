"""Write FormaMill's 24 px interface icons (desktop/FormaMill/assets/icons/ui/*.svg).

One stroke width (1.6), round caps and joins, no fill, and ``currentColor`` only: the Qt icon loader substitutes the
token colour, so no colour literal lives in an icon. Run ``uv run --frozen python -m tools.ui_icons`` after editing.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "desktop" / "FormaMill" / "assets" / "icons" / "ui"
ICONS = {
    # tools (SketchUp keys)
    "select": '<path d="M6 4l12 7-5.5 1.5L10 18z"/>',
    "move": '<path d="M12 3v18M3 12h18M12 3l-3 3M12 3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/>',
    "rotate": '<path d="M19 12a7 7 0 1 1-2.05-4.95"/><path d="M19 4v4h-4"/>',
    "pushpull": '<path d="M4 14h16v6H4z"/><path d="M12 11V3M9 6l3-3 3 3"/>',
    "tape": '<path d="M4 16L16 4l4 4L8 20z"/><path d="M8 12l2 2M11 9l2 2M14 6l2 2"/>',
    "paint": '<rect x="4" y="6" width="16" height="12" rx="1"/><path d="M4 9h16"/>',
    "erase": '<path d="M9 20h11M5 15l9-9 5 5-9 9H8z"/>',
    "orbit": '<ellipse cx="12" cy="12" rx="9" ry="4"/><path d="M12 3v18"/><path d="M19 9l2 3"/>',
    "pan": '<path d="M8 11V5a1.5 1.5 0 0 1 3 0v5M11 10V4a1.5 1.5 0 0 1 3 0v6M14 10V6a1.5 1.5 0 0 1 3 0v7c0 4-3 7-6 7-2.5 0-4-1-5.5-3L4 13a1.5 1.5 0 0 1 2.5-1.5L8 13"/>',
    "zoom": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5M11 8v6M8 11h6"/>',
    "zoom_extents": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/><rect x="8" y="8" width="8" height="8" rx="1"/>',
    "align": '<path d="M4 4v16"/><rect x="7" y="6" width="10" height="4" rx="1"/><rect x="7" y="14" width="13" height="4" rx="1"/>',
    "section": '<path d="M3 12h18" stroke-dasharray="3 2"/><path d="M6 6h12v12H6z"/>',
    # panels and stages
    "library": '<rect x="4" y="4" width="7" height="7" rx="1"/><rect x="13" y="4" width="7" height="7" rx="1"/><rect x="4" y="13" width="7" height="7" rx="1"/><rect x="13" y="13" width="7" height="7" rx="1"/>',
    "outliner": '<path d="M5 5h14M8 10h11M8 15h11M11 20h8"/><path d="M5 5v10h3"/>',
    "activity": '<path d="M4 12h4l2-6 4 12 2-6h4"/>',
    "inspector": '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M14 4v16M16.5 8h1M16.5 11h1"/>',
    "design": '<path d="M4 20l4-1 11-11-3-3L5 16z"/><path d="M14 6l3 3"/>',
    "check": '<path d="M5 12l5 5 9-10"/>',
    "quote": '<path d="M7 4h10v16l-2-1.5-2 1.5-2-1.5L9 20l-2-1.5z"/><path d="M10 9h4M10 13h4"/>',
    "make": '<rect x="3" y="5" width="18" height="14" rx="1"/><path d="M3 12h10M13 5v14"/>',
    "view3d": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
    "plan": '<rect x="4" y="4" width="16" height="16" rx="1"/><path d="M4 10h7v10M11 4v3"/>',
    "elevation": '<path d="M3 20h18"/><rect x="5" y="9" width="6" height="11"/><rect x="13" y="13" width="6" height="7"/><path d="M5 5h14"/>',
    # actions and states
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "redo": '<path d="M15 14l5-5-5-5"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
    "ask": '<path d="M4 20l4-1 11-11-3-3L5 16z"/><path d="M14 6l3 3"/>',
    "warn": '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/>',
    "stop": '<path d="M8 3h8l5 5v8l-5 5H8l-5-5V8z"/><path d="M12 8v5M12 16v.5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>',
    "lock": '<rect x="5" y="11" width="14" height="9" rx="1"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
    "unlock": '<rect x="5" y="11" width="14" height="9" rx="1"/><path d="M8 11V8a4 4 0 0 1 7.5-2"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "chevron": '<path d="M6 9l6 6 6-6"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "save": '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4M8 20v-6h8v6"/>',
    "folder": '<path d="M3 6h6l2 2h10v11H3z"/>',
    "export": '<path d="M12 15V3M8 7l4-4 4 4"/><path d="M5 12v8h14v-8"/>',
    "render": '<rect x="3" y="5" width="18" height="14" rx="1"/><circle cx="9" cy="10" r="2"/><path d="M3 17l6-5 4 3 3-2 5 4"/>',
    "cabinet": '<rect x="5" y="4" width="14" height="16" rx="1"/><path d="M12 4v16M10 11v2M14 11v2"/>',
    "board": '<rect x="5" y="4" width="14" height="16" rx="1"/>',
    "room": '<path d="M3 10l9-6 9 6v10H3z"/><path d="M9 20v-6h6v6"/>',
    "run": '<path d="M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"/>',
    "duplicate": '<rect x="8" y="8" width="12" height="12" rx="1"/><path d="M16 8V4H4v12h4"/>',
    "mirror": '<path d="M12 3v18" stroke-dasharray="2 2"/><path d="M9 7L4 12l5 5zM15 7l5 5-5 5z"/>',
    "resize": '<path d="M4 12h16M8 8l-4 4 4 4M16 8l4 4-4 4"/><path d="M4 4v16M20 4v16"/>',
    "more": '<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>',
    "fit": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/><circle cx="12" cy="12" r="3"/>',
    "sheet": '<rect x="3" y="5" width="18" height="14"/><path d="M3 11h8v8M11 11V5M15 5v14"/>',
    "label": '<path d="M4 4h9l7 7-9 9-7-7z"/><circle cx="8.5" cy="8.5" r="1.5"/>',
    "drawing": '<path d="M4 20V4h16v16z"/><path d="M8 16h8M8 8h3v5H8z"/>',
    "person": '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
    "client": '<rect x="3" y="4" width="18" height="12" rx="1"/><path d="M8 20h8M12 16v4"/>',
}
TEMPLATE = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{}</svg>\n')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, body in ICONS.items():
        (OUT / f"{name}.svg").write_text(TEMPLATE.format(body), encoding="utf-8")
    print(f"{len(ICONS)} icons in {OUT}")


if __name__ == "__main__":
    main()
