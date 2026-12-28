"""Write the build stamp and the GPL/LGPL source offer into a staged desktop package."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

VERSION = "0.1.0"
INSTALLERS = {
    "macos": ("Mitsuba 3.9.1",
              "FormaMill.app/Contents/Helpers/FreeCAD.app (unmodified copy from FreeCAD_1.1.4-macOS-arm64-py311.dmg)"),
    "windows": ("Mitsuba 3.9.1",
                "the engine folder (unmodified copy of FreeCAD_1.1.4-Windows-x86_64-py311.7z)"),
}
# The offer for a package that tools/slim_package.py reduced. Keys are the wording it replaces.
SELECTED = ("(selected files of {}; native files are unchanged, Python modules are compiled, "
            "and metadata/slim-package.json lists what was kept)")
REDUCED_NOTICE = {"redistributes the unmodified FreeCAD engine.":
                  "redistributes the part of the FreeCAD engine that FormaMill runs."}
REDUCED_ENGINE = {
    INSTALLERS["windows"][1]: "the engine folder " + SELECTED.format("FreeCAD_1.1.4-Windows-x86_64-py311.7z"),
    INSTALLERS["macos"][1]: "FormaMill.app/Contents/Resources/engine "
                            + SELECTED.format("FreeCAD_1.1.4-macOS-arm64-py311.dmg"),
}
PORTABLE_ENGINES = {mode: engine for mode, (_, engine) in INSTALLERS.items()}


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def build_info():
    return {
        "formamill_version": VERSION,
        "source_commit": git("rev-parse", "HEAD"),
        "tree_clean": git("status", "--porcelain") == "",
        "uv_lock_sha256": sha256(Path("uv.lock").read_bytes()).hexdigest(),
    }


def source_offer(mode, info, contact, *, portable=False):
    renderer, freecad = INSTALLERS[mode]
    commit = info["source_commit"] + ("" if info["tree_clean"] else " (with uncommitted changes)")
    return Path("docs/SOURCE-OFFER.md").read_text(encoding="utf-8").format(
        version=VERSION, renderer=renderer, freecad_installer=freecad, contact=contact, commit=commit,
        distribution="portable package" if portable else "package")


def reduced_offer(text):
    engine = [full for full in REDUCED_ENGINE if full in text]
    if len(engine) != 1 or any(text.count(full) != 1 for full in (*engine, *REDUCED_NOTICE)):
        raise ValueError("The source offer no longer names one unmodified engine.")
    for full in engine:
        text = text.replace(full, REDUCED_ENGINE[full])
    for full, reduced in REDUCED_NOTICE.items():
        text = text.replace(full, reduced)
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=INSTALLERS)
    parser.add_argument("stage", type=Path)
    parser.add_argument("--portable", action="store_true")
    parser.add_argument("--contact", required=True, help="Where recipients ask for source (email or URL)")
    args = parser.parse_args()
    if not args.contact.strip():
        parser.error("A source-offer contact is required.")
    info = build_info()
    if args.portable:
        info["distribution"] = "portable"
    (args.stage / "metadata").mkdir(parents=True, exist_ok=True)
    (args.stage / "metadata" / "build-info.json").write_text(json.dumps(info, indent=2) + "\n")
    (args.stage / "SOURCE-OFFER.txt").write_text(
        source_offer(args.mode, info, args.contact.strip(), portable=args.portable), encoding="utf-8")


if __name__ == "__main__":
    main()
