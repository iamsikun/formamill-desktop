"""Read a reference photo's mood into settings anyone can edit: finishes, room and light. It never copies the photo."""
from __future__ import annotations

from ..libraries import ensure

ensure()                                                # the app's own process has these libraries only on demand

import numpy as np

from .palette import SURFACES
from .surfaces import linear

FRONTS = ("oak", "ash", "walnut", "wenge", "white", "ivory", "taupe", "sage", "forest", "graphite", "blue", "navy", "terracotta", "blush")
# Average colours of the pictured woods, in sRGB.
WOODS = {"oak": (185, 141, 98), "ash": (211, 189, 157), "walnut": (111, 77, 56), "wenge": (58, 42, 34)}


def lab(rgb):
    """CIE Lab from linear RGB."""
    xyz = np.asarray(rgb, dtype=float) @ np.array([[.4124, .2126, .0193], [.3576, .7152, .1192], [.1805, .0722, .9505]]) / [.9505, 1, 1.089]
    f = np.where(xyz > .008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], axis=-1)


def palette(pixels, count=6):
    """[(share, Lab)] of the main colours, largest first. ``pixels`` is 8-bit sRGB."""
    points = lab(linear(np.asarray(pixels, dtype=float).reshape(-1, 3) / 255))
    # Spread the starting colours out, then settle. No random numbers, so one photo always gives one answer.
    centres = [np.median(points, axis=0)]
    for _ in range(count - 1):
        gap = np.min([np.sum((points - c) ** 2, axis=1) for c in centres], axis=0)
        centres.append(points[np.argsort(gap)[int(len(gap) * .985)]])
    centres = np.array(centres)
    for _ in range(14):
        near = np.argmin(((points[:, None] - centres[None]) ** 2).sum(axis=2), axis=1)
        centres = np.array([points[near == k].mean(axis=0) if (near == k).any() else centres[k] for k in range(count)])
    share = np.bincount(near, minlength=count) / len(points)
    return sorted(((float(share[k]), centres[k]) for k in range(count) if share[k] > .02), key=lambda r: -r[0])


def read(pixels):
    """{"room", "light", "finishes", "why"} for a photo given as an 8-bit RGB array of any size."""
    pixels = np.asarray(pixels)[..., :3]
    step = max(1, int(np.sqrt(pixels.shape[0] * pixels.shape[1] / 12000)))
    colours = palette(pixels[::step, ::step])
    level = float(sum(s * c[0] for s, c in colours) / sum(s for s, _ in colours))
    warmth = float(sum(s * c[2] for s, c in colours) / sum(s for s, _ in colours))
    chips = {k: lab(linear(np.array(WOODS[k]) / 255) if k in WOODS else np.array(SURFACES[k][0])) for k in FRONTS}

    def nearest(colour, names):
        return min(names, key=lambda k: float(np.sum(((colour - chips[k]) * [.6, 1, 1]) ** 2)))

    # A cabinet colour is a sizeable area with some colour of its own. The largest pale area is usually the wall.
    strong = sorted(((s * (.35 + min(np.hypot(c[1], c[2]), 40) / 40 + (.4 if c[0] < 35 else 0)), c) for s, c in colours), key=lambda r: -r[0])
    fronts = nearest(strong[0][1], FRONTS)
    woods = [c for _, c in strong if 8 < np.hypot(c[1], c[2]) and c[2] > abs(c[1]) * .7 and 15 < c[0] < 82]
    body = nearest(woods[0], tuple(WOODS)) if woods else fronts
    light = "night" if level < 24 else "evening" if level < 44 and warmth > 8 else "morning" if warmth > 14 and level > 60 else "noon"
    room = "boutique" if warmth > 13 and level < 58 else "daylight"
    dark = min(c[0] for _, c in colours)
    return {"room": room, "light": light, "finishes": {"fronts": fronts, "body": body, "counter": "black-marble" if dark < 12 and level < 40 else "marble"},
            "why": {"brightness": round(level), "warmth": round(warmth), "colours": [round(s, 2) for s, _ in colours]}}
