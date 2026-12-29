"""What a photographer adds after the light is right: a window you can see out of, a glow around lamps, a soft background."""
from __future__ import annotations

import numpy as np

BRIGHT = 2.0                                             # how bright the sky outside is shown, against white paper at about 1
GLOW = .05
LENS = 16                                                # places on the lens for a soft background


def outside(shapes, sky):
    """Sky seen directly or through a clear pane, and nothing else. ``shapes`` come without panes."""
    import mitsuba as mi
    return mi.load_dict({"type": "scene", **shapes, "sky": sky})


def seen(outdoors, camera):
    """Does the view outside show in a small version of the picture? If not, the full pass for it can be left out."""
    from .device import develop
    import mitsuba as mi
    return bool((develop(outdoors, camera, mi.load_dict({"type": "path", "max_depth": 1}), 4, 3) > 0).any())


def window(sky, stops):
    """How much of the view outside to keep, so it is bright but shows its colours. Photographers expose the room and the
    window apart. The light it gives does not change. ``sky`` is the picture of it."""
    level = float(np.median(sky[len(sky) // 5:len(sky) // 2] @ np.array([.2126, .7152, .0722], np.float32))) * 2. ** stops
    return float(np.clip(BRIGHT / max(level, 1e-6), .02, 1))


def _around(image, r):
    """The sum over a square of 2r + 1 pixels."""
    for axis in (0, 1):
        n = image.shape[axis]
        total = np.concatenate([np.zeros_like(np.take(image, [0], axis)), np.cumsum(image, axis=axis, dtype=np.float64)], axis=axis)
        at = np.arange(n)
        image = np.take(total, np.minimum(at + r + 1, n), axis=axis) - np.take(total, np.maximum(at - r, 0), axis=axis)
    return image


def through(pixels, seen):
    """How much of the view outside the panes let through, 0 to 1. Measured in the middle of each pane."""
    level, sky = pixels.mean(axis=2), seen.mean(axis=2)
    full = _around((sky > 0).astype(np.float32), 1) > 8.5
    if not full.any():
        return 1.
    r = max(4, pixels.shape[1] // 90)
    light, whole = _around(np.where(full, level, 0), r), _around(np.where(full, sky, 0), r)
    usual = level[full].sum() / sky[full].sum()
    return np.clip(np.where(whole > 1e-9, light / np.maximum(whole, 1e-9), usual), 0, 1)[..., None].astype(np.float32)


def _soften(image, sigma):
    """A Gaussian along both directions."""
    reach = max(1, int(3 * sigma))
    kernel = np.exp(-.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
    kernel /= kernel.sum()
    for axis in (0, 1):
        n = image.shape[axis]
        size = n + 2 * reach
        padded = np.pad(image, [(reach, reach) if k == axis else (0, 0) for k in range(3)], mode="edge")
        shape = [1, 1, 1]
        full = np.zeros(size, np.float32)
        full[:2 * reach + 1] = kernel
        shape[axis] = -1
        spread = np.fft.irfft(np.fft.rfft(padded, axis=axis) * np.fft.rfft(full).reshape(shape), size, axis=axis)
        image = np.take(spread, np.arange(2 * reach, 2 * reach + n), axis=axis).astype(np.float32)
    return image


def glow(pixels, stops, amount=GLOW):
    """Light that spills over inside a lens, around whatever is much brighter than white paper."""
    if amount <= 0:
        return pixels
    h, w = pixels.shape[:2]
    k = max(1, round(w / 480))
    small = pixels[:h // k * k, :w // k * k].reshape(h // k, k, w // k, k, 3).mean(axis=(1, 3)) * 2. ** stops
    level = small.max(axis=2, keepdims=True)
    bright = small * np.clip((level - 1.6) / np.maximum(level, 1e-6), 0, 1)
    bright = np.minimum(bright, 24)
    if bright.max() <= 0:
        return pixels
    wide = small.shape[1]
    halo = .7 * _soften(bright, wide * .006) + .3 * _soften(bright, wide * .03)
    y, x = (np.clip((np.arange(n) + .5) / k - .5, 0, m - 1) for n, m in ((h, small.shape[0]), (w, small.shape[1])))
    y0, x0 = y.astype(int), x.astype(int)
    y1, x1 = np.minimum(y0 + 1, small.shape[0] - 1), np.minimum(x0 + 1, small.shape[1] - 1)
    out, fx = np.empty_like(pixels), (x - x0)[:, None]
    for row in range(h):                                 # one line at a time, so a 4K photo needs no large copy
        t = y[row] - y0[row]
        line = halo[y0[row]] * (1 - t) + halo[y1[row]] * t
        out[row] = pixels[row] + amount * 2. ** -stops * (line[x0] * (1 - fx) + line[x1] * fx)
    return out


def positions(page, blur, focus):
    """The same view from several places on a lens. What is ``focus`` metres away stays sharp."""
    if not blur or page.get("parallel"):
        return [page]
    eye, target, up = (np.asarray(page[k], float) for k in ("eye", "target", "up"))
    ahead = (target - eye) / np.linalg.norm(target - eye)
    right = np.cross(ahead, up)
    right /= np.linalg.norm(right)
    above, sharp = np.cross(right, ahead), eye + ahead * focus
    size = .035 * blur * min(1., np.tan(np.radians(page["fov"]) / 2) / .47)      # a close-up gets no more blur than a wide view
    result = []
    for n in range(LENS):
        r, a = size * np.sqrt((n + .5) / LENS), n * 2.399963
        result.append({**page, "eye": (eye + r * (np.cos(a) * right + np.sin(a) * above)).tolist(), "target": sharp.tolist()})
    return result
