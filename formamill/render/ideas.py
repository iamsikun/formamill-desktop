"""Different looks for one design, as settings to draw and commands to apply. No renderer and no Qt here."""
from __future__ import annotations

import random

ROOMS = ("daylight", "boutique", "loft", "studio")
LIGHTS = ("morning", "noon", "evening", "night")
# Finishes that a designer would put together: fronts, body, counter.
SCHEMES = (("walnut", "walnut", "marble"), ("oak", "oak", "marble"), ("ivory", "oak", "marble"), ("sage", "oak", "marble"),
           ("forest", "walnut", "black-marble"), ("navy", "oak", "marble"), ("graphite", "graphite", "black-marble"),
           ("white", "ash", "concrete"), ("terracotta", "ash", "marble"), ("wenge", "wenge", "marble"), ("taupe", "oak", "marble"),
           ("ash", "ash", "black-marble"), ("blush", "white", "marble"), ("graphite", "walnut", "marble"))
SLOTS = ("fronts", "body", "counter")


def propose(count, seed=0, *, slots=SLOTS, rooms=ROOMS):
    """``count`` looks that differ in room, light and finish. The same seed gives the same list."""
    rng = random.Random(seed)
    schemes, result = rng.sample(SCHEMES, len(SCHEMES)), []
    for n in range(count):
        scheme = schemes[n % len(schemes)]
        # Night is rare: it hides the work.
        light = ("noon", "morning", "evening", "noon", "evening", "noon", "morning", "noon", "night")[(n + n // 9) % 9]
        result.append({"room": rooms[(n + seed) % len(rooms)], "light": light,
                       "finishes": {k: v for k, v in zip(SLOTS, scheme) if k in slots}})
    return result


def settings(idea, base=None):
    """Draft render settings for one look, on top of the camera and format already chosen."""
    keep = {k: v for k, v in (base or {}).items() if k in ("aspect", "lens_mm", "angle", "zoom", "focus", "camera", "key", "exposure", "tone")}
    own = {f["target"] for f in (base or {}).get("finishes", [])} & set(idea.get("finishes", {}))
    kept = [f for f in (base or {}).get("finishes", []) if f["target"] not in own]
    finishes = [{"target": k, "finish": v} for k, v in idea.get("finishes", {}).items()]
    return {**keep, "views": ["overview"], "quality": "preview", "facts": True, "preset": idea.get("room", "daylight"),
            "light": idea.get("light", "noon"), "finishes": [*finishes, *kept] if not finishes else finishes}


def commands(idea):
    """The typed edits that make a look the project's own."""
    look = {k: idea[k] for k in ("room", "light") if k in idea}
    return ([{"action": "SetLook", **look}] if look else []) + [
        {"action": "SetFinish", "surface": k, "finish": v} for k, v in sorted(idea.get("finishes", {}).items())]


def combine(ideas, room, light, finish):
    """Light from one, wood from another."""
    return {"room": ideas[room]["room"], "light": ideas[light]["light"], "finishes": ideas[finish]["finishes"]}
