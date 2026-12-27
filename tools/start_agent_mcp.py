"""Run the FormaMill MCP sidecar by absolute path from any working directory."""

import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
bundled_site = root.parent / "site"
if root.name == "root" and bundled_site.is_dir():
    sys.dont_write_bytecode = True
    sys.path[0:0] = [str(bundled_site), str(bundled_site / "pure.zip")]
    # --target installs are not processed by site.py. Use only our bundled
    # pywin32 extensions, even if another Python 3.11 installation is present.
    if sys.platform == "win32":
        sys.path[1:1] = [str(bundled_site / sub) for sub in ("win32", "win32/lib")]
        dll_directory = os.add_dll_directory(str(bundled_site / "pywin32_system32"))
sys.path.insert(0, str(root))

from formamill.agent_mcp import main

if __name__ == "__main__":
    main()
