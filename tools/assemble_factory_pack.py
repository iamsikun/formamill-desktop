"""Package blank shop capture forms and the already verified reference coupon."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("coupon", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    with ZipFile(args.coupon) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["project_id"] == "SYN_OPS" and not manifest["production_eligible"]
        issues = json.loads(archive.read("validation-report.json"))["issues"]
        assert any(i["code"] == "UNSUPPORTED_OPERATION" for i in issues)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", compression=ZIP_DEFLATED) as archive:
        archive.write("factory/START-HERE.md", "START-HERE.md")
        for entry in sorted(Path("factory/templates").rglob("*")):
            if entry.is_file() and entry.suffix in {".csv", ".md"}:
                archive.write(entry, entry.relative_to("factory").as_posix())
        archive.write("docs/machine-adapter-contract.md", "machine-adapter-contract.md")
        archive.write(args.coupon, "reference/SYN_OPS-job.zip")
        archive.write("tools/factory_reconcile.py", "factory_reconcile.py")
        archive.write("tools/factory_history.py", "factory_history.py")
    with args.output.open("rb") as stream:
        print(f"{file_digest(stream, 'sha256').hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
