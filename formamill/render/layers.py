"""Add stored light layers into a picture. NumPy only: the desktop viewer, the exporter and the tests share it, and the
browser runs the same sum in ``viewer.html``."""
from __future__ import annotations

import numpy as np

from . import tone as tones

WHITE = .9                               # reflectance of the white pass. Real white paint is not 1


def unpack(data, scale):
    return (np.asarray(data, dtype=np.float32) / 255) ** 2.2 * scale


def weights(layers, lights, choices=None, xray=0.):
    """Colour factor per layer. ``choices`` is {target: ("paint" or "stain", rgb) or ("swap", option number)}."""
    result = []
    choices = choices or {}
    present = {layer.get("target") for layer in layers}
    for layer in layers:
        kind, target = layer["kind"], layer.get("target")
        w = np.ones(3)
        if kind == "base":
            for name, (how, value) in choices.items():
                if name in present:
                    w += np.asarray(value, dtype=float) - 1 if how == "stain" else -1
        elif kind != "xray":
            how, value = choices.get(target, ("none", 0))
            value = np.asarray(value, dtype=float)
            if kind == "swap":
                w = w * float(how == "swap" and layer["option"] == value)
            elif how == "swap":
                w = 0 * w
            elif kind == "black":
                w = {"none": 0 * w, "stain": 1 - value, "paint": 1 - value / WHITE}[how]
            else:
                w = value / WHITE if how == "paint" else 0 * w
        result.append(w * lights.get(layer["group"], 0) * (xray if kind == "xray" else 1 - xray))
    return result


def mix(pictures, layers, lights, choices=None, xray=0., tone="photo"):
    """The picture the browser shows, as 8-bit sRGB."""
    total = 0
    for data, w in zip(pictures, weights(layers, lights, choices, xray)):
        if np.any(w):
            total = total + data * w.astype(np.float32)
    return tones.to_bytes(np.maximum(total, 0), 0., tone)


def pick(option, number):
    """One of a target's choices in the form ``weights`` takes."""
    if option.get("swap"):
        return "swap", number
    if "stain" in option:
        return "stain", option["stain"]
    c = np.array(list(bytes.fromhex(option["paint"][1:]))) / 255
    return "paint", np.where(c < .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
