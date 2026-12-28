"""From linear light to a picture. NumPy only, so the desktop viewer uses exactly the same curves as the photos."""
from __future__ import annotations

import numpy as np

LUMA = np.array([.2126, .7152, .0722], dtype=np.float32)


def encode(x):
    return np.where(x < .0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - .055)


def curve(rgb, tone="photo"):
    """Scene light to display light. ``photo`` has a soft shoulder. ``true`` keeps a paint chip's colour."""
    if tone == "photo":
        x = rgb * .72
        return (x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14)
    # Khronos PBR Neutral, https://github.com/KhronosGroup/ToneMapping (Apache-2.0)
    start, low = .8 - .04, rgb.min(axis=-1, keepdims=True)
    rgb = rgb - np.where(low < .08, low - 6.25 * low * low, .04)
    peak = rgb.max(axis=-1, keepdims=True)
    room = 1 - start
    new = 1 - room * room / np.maximum(peak + room - start, 1e-6)
    fade = 1 / (.15 * np.maximum(peak - new, 0) + 1)
    return np.where(peak < start, rgb, rgb * new / np.maximum(peak, 1e-6) * fade + new * (1 - fade))


def to_bytes(data, stops=0., tone="photo"):
    image = np.empty(data.shape, dtype=np.uint8)
    for y in range(0, len(data), 256):
        shown = encode(curve(np.maximum(data[y:y + 256] * (2. ** stops), 0), tone))
        image[y:y + 256] = np.rint(255 * np.clip(shown, 0, 1)).astype(np.uint8)
    return image


def meter(pixels, mask=None, target=.27):
    """Exposure in stops from what matters: the product when there is a mask, never the bright window."""
    level = np.asarray(pixels) @ LUMA
    if mask is not None and np.count_nonzero(mask) > .01 * mask.size:
        level = level[mask]
    level = level[np.isfinite(level) & (level > 1e-5)]
    if not level.size:
        return 0.
    # The middle half, so neither a lamp nor a dark doorway decides.
    low, high = np.percentile(level, (25, 75))
    middle = np.clip(level, low, high)
    return float(np.clip(np.log2(target / np.exp(np.log(middle).mean())), -8, 8))
