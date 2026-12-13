"""Compare the render worker's startup, geometry and tracing times on two editable examples."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

from formamill.domain import compile_project, encode
from formamill.render.examples import island, island_settings, kitchen
from formamill.storage import save
from tools.verify_render import check


def benchmark(directory, worker, site=None, repeats=3):
    """Use separate processes with identical settings. Exclude verification from elapsed time."""
    root = Path(__file__).resolve().parents[1]
    env = dict(os.environ)
    paths = [str(root)]
    if site:
        paths.insert(0, str(site.resolve()))
    env.update(PYTHONIOENCODING="utf-8", PYTHONNOUSERSITE="1", PYTHONPATH=os.pathsep.join(paths))
    worker = worker.resolve(strict=True)
    baseline = {"views": ["overview"], "angle": -4, "zoom": 115}
    jobs = {
        "preview": ("kitchen-bom.json", "auto", dict(baseline, quality="preview")),
        "standard": ("kitchen-bom.json", "auto", dict(baseline, quality="standard")),
        "cpu": ("kitchen-bom.json", "cpu", dict(baseline, quality="standard")),
        "print": ("island.fmill", "auto", dict(island_settings(), quality="print", product_mask=True)),
    }
    results = {}
    with TemporaryDirectory(dir=directory, prefix="benchmark-") as name:
        scratch = Path(name)
        (scratch / "kitchen-bom.json").write_text(encode(compile_project(kitchen())), encoding="utf-8")
        save(scratch / "island.fmill", island(), expected_revision=None)
        for key, (src, device, options) in jobs.items():
            source = scratch / src
            config = scratch / f"{key}.json"
            config.write_text(encode(options), encoding="utf-8")
            rows = []
            for i in range(repeats):
                output = scratch / f"{key}-{i}"
                cmd = [worker, "-B", "-m", "formamill.render", source, output, "--settings", config, "--device", device]
                start = perf_counter()
                subprocess.run(cmd, cwd=root, env=env, check=True)
                elapsed = round(perf_counter() - start, 3)
                run = check(source, output, ["overview"], allow_preview=True)
                shot = run["views"]["overview"]
                common = {k: run[k] for k in ("engine_version", "variant", "denoiser", "dimensions",
                                               "revision", "manufacturing_digest", "renderer_source_sha256")}
                common.update(samples=shot["samples"], parts=len(run["part_ids"]), settings=options)
                if key not in results:
                    results[key] = common
                if results[key] != common:
                    raise RuntimeError(f"{key} changed device or scene between samples")
                rows.append({"elapsed": elapsed, **run["setup_seconds"], "trace": shot["trace_seconds"],
                             "denoise": shot["denoise_seconds"], "shot": shot["seconds"]})
                print(key, i + 1, elapsed, flush=True)
            results[key]["median"] = {column: median(row[column] for row in rows) for column in rows[0]}
            results[key]["runs"] = rows
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Write a new JSON report, times in seconds.")
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--worker", type=Path, default=Path(sys.executable))
    parser.add_argument("--site", type=Path, help="Directory of the worker's installed packages")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Choose a new report filename.")
    output.parent.mkdir(exist_ok=True, parents=True)
    results = benchmark(output.parent, args.worker, args.site, args.repeats)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(results, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
