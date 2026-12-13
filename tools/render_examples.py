"""Reproducible, synthetic product photography examples. No customer or reference imagery."""
from __future__ import annotations

from pathlib import Path
import argparse

from formamill.domain import compile_project, encode
from formamill.render.examples import gallery, island, island_settings, kitchen, walk_in
from formamill.storage import save


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    path = cli.parse_args().folder
    path.mkdir(parents=True, exist_ok=True)
    for factory in (kitchen, gallery, island, walk_in):
        p = factory()
        portable = path / f"{factory.__name__}.fmill"
        if not portable.exists():
            save(portable, p, expected_revision=None)
        (path / f"{factory.__name__}.json").write_text(encode(p), encoding="utf-8")
        (path / f"{factory.__name__}-bom.json").write_text(encode(compile_project(p)), encoding="utf-8")
    (path / "island-settings.json").write_text(encode(island_settings()), encoding="utf-8")


if __name__ == "__main__":
    main()
