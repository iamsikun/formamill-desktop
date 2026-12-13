"""The engine's 3D viewer and PySide's wrapper cache.

A document's 3D viewer is created and destroyed by the engine. After documents close and open, PySide can still hold
the wrapper of a destroyed viewer and hand it out for a new viewer created at the same address; every call on it
raises "Internal C++ object already deleted" (and widgets parented to the new viewer report that dead wrapper as their
parent). ``viewer_of`` detects that, evicts the stale wrapper with ``shiboken6.invalidate`` and asks the view again,
which wraps the live viewer afresh.
"""
from __future__ import annotations

import shiboken6


def usable(widget):
    try:
        widget.viewport()
        return True
    except RuntimeError:
        return False


def viewer_of(view):
    """The live QGraphicsView of a View3DInventor, or None while its document is closing."""
    if view is None:
        return None
    for _attempt in range(2):
        try:
            viewer = view.graphicsView()
        except Exception:
            return None
        if viewer is None:
            return None
        if usable(viewer):
            return viewer
        try:
            shiboken6.invalidate(viewer)       # drop the dead wrapper from PySide's map
        except Exception:
            pass
        del viewer
    return None
