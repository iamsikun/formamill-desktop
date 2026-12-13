"""Record the deployed Python dependency graph and upstream binary inventory."""
import argparse
from hashlib import file_digest
import importlib.metadata as metadata
import json
from pathlib import Path
import re

from packaging.requirements import Requirement


def _component(dist):
    info = dist.metadata
    key = re.sub(r"[-_.]+", "-", info["Name"].lower())
    licenses = [str(f) for f in dist.files or [] if "license" in f.name.lower() or "copying" in f.name.lower()]
    expression = info.get("License-Expression")
    component = {"type": "library", "bom-ref": f"pkg:pypi/{key}@{dist.version}",
                 "purl": f"pkg:pypi/{key}@{dist.version}", "name": info["Name"], "version": dist.version}
    if expression:
        component["licenses"] = [{"expression": expression}]
    elif info.get("License") and len(info["License"]) < 200:
        component["licenses"] = [{"license": {"name": info["License"]}}]
    component["properties"] = [{"name": "formamill:license_file", "value": f} for f in licenses]
    direct = dist.read_text("direct_url.json")
    if direct:
        component["properties"].append({"name": "formamill:origin", "value": direct})
    return key, component


def build(site, output, *, conda=None, binary=()):
    installed = {}
    requirements = {}
    for dist in metadata.distributions(path=[str(site)]):
        key, comp = _component(dist)
        installed[key] = comp
        requirements[key] = [Requirement(s) for s in dist.requires or []]
    all_refs = {key: component["bom-ref"] for key, component in installed.items()}
    depends = [{"ref": all_refs[key], "dependsOn": sorted({all_refs[dep] for spec in specs
               if (dep := re.sub(r"[-_.]+", "-", spec.name.lower())) in all_refs})} for key, specs in requirements.items()]
    host = []
    if conda:
        for path in sorted(conda.glob("*.json")):
            data = json.loads(path.read_text())
            if "name" in data:
                host.append({"name": data["name"], "version": data["version"], "build": data.get("build"),
                             "license": data.get("license"), "url": data.get("url"),
                             "sha256": data.get("sha256")})
    artifacts = []
    for path in binary:
        with path.open("rb") as stream:
            artifacts.append({"name": path.name, "bytes": path.stat().st_size,
                              "sha256": file_digest(stream, "sha256").hexdigest()})
    result = {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
              "components": sorted(installed.values(), key=lambda c: c["name"].lower()),
              "dependencies": sorted(depends, key=lambda d: d["ref"])}
    output.mkdir(parents=True, exist_ok=True)
    (output / "python-sbom.cdx.json").write_text(json.dumps(result, indent=2)+"\n")
    (output / "upstream-inventory.json").write_text(json.dumps({"conda_packages": host, "upstream_binaries": artifacts},
                                                               indent=2)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--conda", type=Path)
    parser.add_argument("--binary", type=Path, action="append", default=[])
    args = parser.parse_args()
    build(args.site, args.output, conda=args.conda, binary=args.binary)


if __name__ == "__main__":
    main()
