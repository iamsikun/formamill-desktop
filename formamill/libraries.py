"""Make the libraries that ship beside the app importable inside the CAD engine's own process, only when needed.

The photo worker gets them through PYTHONPATH. The engine does not, so starting the app stays fast and the engine's own
packages always win: the folders are appended, never put first.
"""
from __future__ import annotations

from importlib.util import find_spec
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def folders():
    listed = [Path(p) for p in os.environ.get("FORMAMILL_SITE", "").split(os.pathsep) if p]
    beside = [ROOT.parent / "site", ROOT.parent / "site" / "pure.zip",
              ROOT / ".venv" / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"]
    return [p for p in (*listed, *beside) if p.exists()]


def ensure():
    if all(find_spec(name) for name in ("numpy", "manifold3d", "PIL")):
        return
    for folder in folders():
        if str(folder) not in sys.path:
            sys.path.append(str(folder))
