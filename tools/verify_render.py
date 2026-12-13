"""Independently check render files against compiled revision and scene inventory."""
from __future__ import annotations

import argparse
from hashlib import file_digest
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from formamill.domain import compile_project, digest
from formamill.render import boards, dimensions, settings


def sha(path):
    with path.open("rb") as file:
        return file_digest(file, "sha256").hexdigest()


def check(bom, out, expected_views, *, allow_preview=False):
    if bom.suffix.lower() == ".fmill":
        from formamill.storage import load
        data, _ = load(bom)
    else:
        data = json.loads(bom.read_bytes())
    compiled = data if "parts" in data else compile_project(data)
    report = json.loads((out / "render-manifest.json").read_bytes())
    assert report["input_sha256"] == sha(bom)
    assert report["revision"] == compiled["revision"]
    assert report["manufacturing_digest"] == compiled["manufacturing_digest"]
    recipe = None
    if report["engine"] == "Mitsuba":
        assert report["engine_version"] == "3.9.1"
        recipe = settings(json.loads((out / "settings.json").read_bytes()), compiled, local=True)
        assert recipe == report["settings"] and digest(recipe) == report["settings_sha256"]
        assert set(recipe["views"]) == set(expected_views)
        assert list(dimensions(recipe)) == report["dimensions"]
        assert allow_preview or recipe["quality"] != "preview"
        assert report["variant"] in {"cuda_ad_rgb", "scalar_rgb"}
        assert report["denoiser"] == ("OptiX" if report["variant"] == "cuda_ad_rgb" else "Open Image Denoise")
        base = Path(__file__).parents[1] / "formamill" / "render"
        assert report["renderer_source_sha256"] == digest({f.name: sha(f) for f in base.glob("*.py")})
        for name, hashed in report["assets"].items():
            assert name == Path(name).name
            if name not in ("artwork", "sample"):
                assert hashed == sha(base / "assets" / name)
    else:
        assert report["engine"] == "Blender Cycles"
        assert report["scene_sha256"] == sha(out / "scene.blend")
    assert set(report["views"]) == set(expected_views)
    expected = {r["part_id"] for r in boards(compiled) if not (recipe and recipe["isolate"])
                or recipe["focus"] in (r["part_id"], r["module_id"])}
    assert set(report["part_ids"]) == expected and len(report["part_ids"]) == len(expected)
    for name, view in report["views"].items():
        if recipe:
            assert view["file"] == name + ".png" and view["preview"] == name + "-preview.jpg"
            assert sha(out / view["preview"]) == view["preview_sha256"]
            assert (out / view["preview"]).stat().st_size <= 65536
            assert view["samples"] > 0 and view["trace_seconds"] > 0
            with Image.open(out / view["preview"]) as jpg:
                assert jpg.format == "JPEG" and jpg.width <= 640 and jpg.height <= 480
                jpg.verify()
            if recipe["product_mask"]:
                assert view["mask"] == name + "-mask.png" and sha(out / view["mask"]) == view["mask_sha256"]
                with Image.open(out / view["mask"]) as mask:
                    assert mask.mode == "L" and mask.size == dimensions(recipe) and mask.getbbox()
                    if "foreground" in view:
                        assert view["foreground"] == name + "-foreground.png"
                        assert sha(out / view["foreground"]) == view["foreground_sha256"]
                        with Image.open(out / view["foreground"]) as fg:
                            assert fg.mode == "L" and fg.size == mask.size
                            assert not ImageChops.subtract(mask, fg).getbbox()
                            assert ImageChops.subtract(fg, mask).getbbox()
        file = out / view["file"]
        assert view["sha256"] == sha(file)
        assert view["seconds"] > 0
        with Image.open(file) as im:
            if recipe:
                assert im.size == dimensions(recipe) and im.mode == "RGB" and im.format == "PNG"
            else:
                assert im.width >= 1920 and im.height >= 1080
            assert max(ImageStat.Stat(im.convert("RGB")).stddev) > 3.0
    return report


def delta(left, right):
    with Image.open(left) as a, Image.open(right) as b:
        return sum(ImageStat.Stat(ImageChops.difference(a.convert("RGB"), b.convert("RGB"))).mean) / 3


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("projects", type=Path)
    p.add_argument("rendered", type=Path)
    args = p.parse_args()
    reports = {}
    for zone in ("F01", "F05", "F06"):
        reports[zone] = check(args.projects / zone / "bom.json", args.rendered / zone,
                              ["overview", "elevation", "detail"])
    for kind in ("visual", "door"):
        reports[kind] = check(args.rendered / f"{kind}-bom.json", args.rendered / f"F01-{kind}", ["overview"])
    assert reports["F01"]["manufacturing_digest"] == reports["visual"]["manufacturing_digest"]
    assert reports["door"]["manufacturing_digest"] != reports["visual"]["manufacturing_digest"]
    assert reports["door"]["revision"] != reports["visual"]["revision"] != reports["F01"]["revision"]
    assert len(reports["door"]["part_ids"]) != len(reports["visual"]["part_ids"])
    material = delta(args.rendered / "F01" / "overview.png", args.rendered / "F01-visual" / "overview.png")
    door = delta(args.rendered / "F01-visual" / "overview.png", args.rendered / "F01-door" / "overview.png")
    assert material > .1 and door > .05
    report = {"base_views": 9, "changed_views": 2, "mean_absolute_rgb_deltas": {"material": material, "door": door},
              "revisions": {key: r["revision"] for key, r in reports.items()},
              "inventory": {key: len(r["part_ids"]) for key, r in reports.items()}}
    (args.rendered / "readback.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
