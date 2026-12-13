"""Compute the reference nesting of a project in the worker process (used by the Make stage for large projects).

    python -m formamill.ui.layout_worker <project.json> <layout.json>
"""
import json
import sys

from ..domain import compile_project, encode
from .make import layout_for


def main(argv=None):
    source, target = (argv or sys.argv[1:])[:2]
    with open(source, encoding="utf-8") as stream:
        project = json.load(stream)
    layout = layout_for(project, compile_project(project))
    with open(target + ".tmp", "w", encoding="utf-8") as stream:
        stream.write(encode(layout))
    import os
    os.replace(target + ".tmp", target)


if __name__ == "__main__":
    main()
