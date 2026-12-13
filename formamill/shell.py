"""Install FormaMill's own interface on top of the CAD engine (ADR-003).

In the packaged app (``Application=FormaMill``) ``install`` builds ``formamill.ui.views.shell.MainShell``: FormaMill's
top bar, panels, stages and status bar, with the engine's toolbars, model tree, property editor and tabs shown only in
engineering mode. A developer running the workbench inside a stock FreeCAD keeps the stock interface.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import FreeCAD as App

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "desktop" / "FormaMill" / "assets"
ICONS = ASSETS / "icons"
PARAM = "User parameter:BaseApp/Preferences/Mod/FormaMill"
RECENT_LIMIT = 24
VIEW = "User parameter:BaseApp/Preferences/View"
THEME_VERSION = 2


def apply_view_theme():
    """A flat neutral viewport (section 6) instead of the engine's gradient. Applied once per theme version, so a
    user who later changes the background in engineering mode keeps their choice."""
    from .ui import tokens

    params = App.ParamGet(PARAM)
    if params.GetInt("ViewThemeVersion", 0) >= THEME_VERSION:
        return False
    view = App.ParamGet(VIEW)
    view.SetBool("Simple", True)
    view.SetBool("Gradient", False)
    view.SetBool("RadialGradient", False)
    view.SetUnsigned("BackgroundColor", tokens.view_background("light"))
    # SketchUp navigation is the default (UI0: the engine's Blender style maps to it).
    view.SetString("NavigationStyle", "Gui::BlenderNavigationStyle")
    view.SetBool("ZoomAtCursor", True)
    params.SetInt("ViewThemeVersion", THEME_VERSION)
    return True


def packaged():
    return App.ConfigGet("Application") == "FormaMill"


def icon(name):
    return str(ICONS / f"{name}.svg")


def engineering_mode():
    return App.ParamGet(PARAM).GetBool("EngineeringMode", False)


def recent_projects():
    """FormaMill projects first (newest first), then FreeCAD documents from the engine's own list."""
    try:
        paths = json.loads(App.ParamGet(PARAM).GetString("RecentProjects", "[]"))
    except ValueError:
        paths = []
    engine = App.ParamGet("User parameter:BaseApp/Preferences/RecentFiles")
    paths += [engine.GetString(f"MRU{i}", "") for i in range(engine.GetInt("RecentFiles", 4))]
    seen, result = set(), []
    for raw in paths:
        if raw and isinstance(raw, str) and raw not in seen and Path(raw).is_file():
            seen.add(raw)
            result.append(Path(raw))
    return result[:RECENT_LIMIT]


def remember_project(path):
    params = App.ParamGet(PARAM)
    try:
        paths = json.loads(params.GetString("RecentProjects", "[]"))
    except ValueError:
        paths = []
    path = str(Path(path).resolve())
    paths = [path] + [p for p in paths if p != path]
    params.SetString("RecentProjects", json.dumps(paths[:RECENT_LIMIT]))
    if _SHELL is not None:
        _SHELL.context.schedule()


_SHELL = None


def install(actions):
    """Install the FormaMill shell in the packaged app. Returns None in a stock FreeCAD."""
    global _SHELL
    if not packaged():
        return None
    if _SHELL is None:
        from .ui.views.app import build
        _SHELL = build(actions)
        set_macos_app_name("FormaMill")
    _SHELL.apply()
    return _SHELL


def current():
    return _SHELL


# ----------------------------------------------------------------------------------------------- macOS name
def set_macos_app_name(name):
    """Show ``name`` instead of the engine's executable name in the macOS menu bar and app menu."""
    if sys.platform != "darwin":
        return False
    try:
        import ctypes as C

        objc = C.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")
        objc.objc_getClass.restype = C.c_void_p
        objc.objc_getClass.argtypes = [C.c_char_p]
        objc.sel_registerName.restype = C.c_void_p
        objc.sel_registerName.argtypes = [C.c_char_p]
        address = C.cast(objc.objc_msgSend, C.c_void_p).value
        send = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_void_p)(address)
        send_ptr = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p)(address)
        send_long = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_void_p, C.c_long)(address)
        send_str = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_void_p, C.c_char_p)(address)
        count = C.CFUNCTYPE(C.c_long, C.c_void_p, C.c_void_p)(address)
        sel = lambda s: objc.sel_registerName(s.encode())

        def nsstring(text):
            return send_str(objc.objc_getClass(b"NSString"), sel("stringWithUTF8String:"), text.encode("utf-8"))

        def text_of(obj):
            utf8 = C.CFUNCTYPE(C.c_char_p, C.c_void_p, C.c_void_p)(address)
            raw = utf8(obj, sel("UTF8String")) if obj else None
            return raw.decode("utf-8") if raw else ""

        process = send(objc.objc_getClass(b"NSProcessInfo"), sel("processInfo"))
        send_ptr(process, sel("setProcessName:"), nsstring(name))
        app = send(objc.objc_getClass(b"NSApplication"), sel("sharedApplication"))
        menu = send(app, sel("mainMenu"))
        if not menu or count(menu, sel("numberOfItems")) < 1:
            return False
        submenu = send(send_long(menu, sel("itemAtIndex:"), 0), sel("submenu"))
        if not submenu:
            return False
        send_ptr(submenu, sel("setTitle:"), nsstring(name))
        for i in range(count(submenu, sel("numberOfItems"))):
            item = send_long(submenu, sel("itemAtIndex:"), i)
            title = text_of(send(item, sel("title")))
            for engine_name in ("FreeCAD", "freecad"):
                if engine_name in title:
                    send_ptr(item, sel("setTitle:"), nsstring(title.replace(engine_name, name)))
                    break
        return True
    except Exception:  # cosmetic only; never block startup
        return False
