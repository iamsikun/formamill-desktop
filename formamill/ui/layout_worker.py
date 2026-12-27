"""Compute the reference nesting of a project in the worker process (used by the Make stage for large projects).

    python -m formamill.ui.layout_worker <project.json> <layout.json>
    python -m formamill.ui.layout_worker  # UTF-8 stdin and stdout for the desktop
"""
import json
import sys

from ..domain import compile_project, encode
from .make import layout_for


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if not args:
        project = json.load(sys.stdin.buffer)
        sys.stdout.buffer.write(encode(layout_for(project, compile_project(project))).encode("utf-8"))
        return
    source, target = args[:2]
    with open(source, encoding="utf-8") as stream:
        project = json.load(stream)
    layout = layout_for(project, compile_project(project))
    with open(target + ".tmp", "w", encoding="utf-8") as stream:
        stream.write(encode(layout))
    import os
    os.replace(target + ".tmp", target)


if __name__ == "__main__":
    main()
