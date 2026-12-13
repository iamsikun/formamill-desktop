"""Build desktop icon formats from the FormaMill mark. The splash is pre-rendered by tools/render_splash.py."""
from pathlib import Path
import sys

from PIL import Image


def build(mode: str, assets: Path, resources: Path) -> None:
    with Image.open(assets / "formamill.png") as source:
        logo = source.convert("RGBA")
    if mode == "macos":
        logo.resize((1024, 1024), Image.Resampling.LANCZOS).save(resources / "FormaMill.icns")
    else:
        logo.resize((256, 256), Image.Resampling.LANCZOS).save(assets / "formamill.ico")


if __name__ == "__main__":
    build(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
