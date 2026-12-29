"""Draw many small looks of one design, measure each, and keep the best nine. Looks never touch the project."""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from . import SLOTS, boards, slot
from .facts import passes, score
from .ideas import propose, settings


def draw(compiled, ideas, base, output, *, keep=9, progress=print):
    from .engine import render
    rows = []
    for n, idea in enumerate(ideas):
        with TemporaryDirectory(dir=output) as tmp:
            facts = render(compiled, settings(idea, base), Path(tmp))["views"]["overview"]["facts"]
            with Image.open(Path(tmp) / "overview.png") as image:
                image.thumbnail((640, 640), Image.Resampling.LANCZOS)
                image.convert("RGB").save(output / f"{n}.jpg", quality=88)
        rows.append({"file": f"{n}.jpg", "idea": idea, "facts": facts, "passes": passes(facts), "score": round(score(facts), 3)})
        progress(f"progress {n + 1}/{len(ideas)}")
    order = sorted(range(len(rows)), key=lambda k: -rows[k]["score"])
    best = sorted(order[:keep])                          # in the order they were proposed, so neighbours differ
    for k in set(order) - set(best):
        (output / rows[k]["file"]).unlink()
    return [rows[k] for k in best]


def sheet(compiled, spec, output):
    slots = {slot(r) for r in boards(compiled) if r["material"] != "REF_GLASS_6"}
    ideas = spec.get("ideas") or propose(spec.get("count", 9), spec.get("seed", 0), slots=[s for s in SLOTS if s in slots])
    rows = draw(compiled, ideas, spec.get("settings"), output, progress=lambda text: print(text, flush=True))
    (output / "looks.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"looks": len(rows), "tried": len(ideas), "passed": sum(r["passes"] for r in rows)}
