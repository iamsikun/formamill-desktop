"""Small offline material library. All colour constants are linear RGB unless marked sRGB."""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import mitsuba as mi
import numpy as np
from PIL import Image, ImageOps

from ..domain import DesignError
from .palette import SURFACES, TEXTURES
from .surfaces import ASSETS, Surface, finish, linear, named, texture_uv  # noqa: F401 (re-exported)


def rgb(value):
    return {"type": "rgb", "value": [float(x) for x in value]}


class Materials:
    def __init__(self, artwork=None, sample=None, sample_width_mm=None):
        self.files = {"persimmons.png": artwork, "sample": sample}
        self.assets = {}
        self.maps = {}
        self.sample_size = None
        if sample_width_mm is not None:
            if not sample:
                raise DesignError("Attach a local PNG or JPEG material image.")
            h, w, _ = self._read("sample", "RGB").shape
            self.sample_size = np.array([1, h / w]) * (sample_width_mm / 1000)

    def _read(self, filename, mode):
        if filename not in self.maps:
            path = self.files.get(filename) or ASSETS / filename
            key = "artwork" if filename == "persimmons.png" and self.files[filename] else filename
            self.assets[key] = sha256(path.read_bytes()).hexdigest()
            with Image.open(path, formats=("JPEG", "PNG")) as im:
                if im.width * im.height > 24_000_000:
                    raise DesignError("Choose a PNG or JPEG up to 24 megapixels.")
                im.thumbnail((2048, 2048))
                if self.files.get(filename):
                    im = ImageOps.exif_transpose(im)
                    if key == "artwork":
                        im = ImageOps.fit(im, (min(im.width, 1200), round(min(im.width, 1200) * 1.25)))
                self.maps[filename] = np.asarray(im.convert(mode), dtype=np.float32) / 255
        return self.maps[filename]

    @staticmethod
    def bitmap(data):
        return {"type": "bitmap", "bitmap": mi.Bitmap(np.ascontiguousarray(data, dtype=np.float32)),
                "raw": True, "wrap_mode": "repeat"}

    def bsdf(self, surface):
        name = surface.name
        base, rough, metal = SURFACES[name]
        rough = surface.roughness or rough
        colour = rgb(surface.color or base)
        if name == "glass":
            return mi.load_dict({"type": "thindielectric", "int_ior": 1.39, "specular_transmittance": rgb(base)})
        if name == "print":
            colour = self.bitmap(linear(self._read("persimmons.png", "RGB")))
        if name == "garden":
            colour = self.bitmap(linear(self._read("courtyard.png", "RGB")))
        if name in TEXTURES or name == "sample":
            if name == "sample":
                albedo = linear(self._read("sample", "RGB"))
            else:
                prefix = TEXTURES[name][0]
                diffuse, gloss = ("_Color", "_Roughness") if prefix.startswith("Marble") else ("-Diffuse", "-Rough")
                albedo = linear(self._read(prefix + diffuse + ".jpg", "RGB"))
                grain = self._read(prefix + gloss + ".jpg", "L")
                rough = self.bitmap(np.clip(rough + (grain - grain.mean()) * .67, .06, 1.))
            if surface.color is not None:
                albedo = albedo / np.maximum(albedo.mean(axis=(0, 1)), 1e-6) * surface.color
            else:
                albedo = albedo * base
            colour = self.bitmap(np.clip(albedo, 0, .98))
        return mi.load_dict({"type": "principled", "base_color": colour, "roughness": rough, "metallic": metal})
