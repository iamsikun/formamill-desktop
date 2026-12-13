"""Generate an exact shipped-resource inventory from unpacked upstream packages."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
from pathlib import Path


def inventory(root):
    output = []
    for file in sorted(root.rglob("*")):
        rel = file.relative_to(root).as_posix()
        if file.is_symlink():
            output.append({"file": rel, "symlink": str(file.readlink())})
        elif file.is_file():
            with file.open("rb") as stream:
                output.append({"file": rel, "bytes": file.stat().st_size,
                               "sha256": file_digest(stream, "sha256").hexdigest()})
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--component", required=True)
    p.add_argument("--origin", required=True)
    args = p.parse_args()
    items = inventory(args.root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"component": args.component, "origin": args.origin, "files": items},
                                      separators=(",", ":"))+"\n")
    print(args.component, len(items))


if __name__ == "__main__":
    main()
