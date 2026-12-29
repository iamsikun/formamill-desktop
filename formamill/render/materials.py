"""Small offline material library. All colour constants are linear RGB unless marked sRGB."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

import mitsuba as mi
import numpy as np
from PIL import Image, ImageOps

from ..domain import DesignError
from .palette import FABRICS, RELIEF, SURFACES, TEXTURES
from .surfaces import ASSETS, Surface, finish, linear, named, texture_uv  # noqa: F401 (re-exported)


PICTURES = {"print": "persimmons.jpg", "garden": "courtyard.jpg"}


def rgb(value):
    return {"type": "rgb", "value": [float(x) for x in value]}


def weave(edge=96, threads=4):
    """A plain weave: warp over weft, then under."""
    t = (np.arange(edge) + .5) / edge * threads
    x, y = np.meshgrid(t, t)
    over = (np.floor(x) + np.floor(y)) % 2
    ridge = np.where(over, np.sin(np.pi * (x % 1)), np.sin(np.pi * (y % 1)))
    dip = np.where(over, np.sin(np.pi * (y % 1)), np.sin(np.pi * (x % 1)))
    return (.75 * ridge + .25 * dip).astype(np.float32)


def speckle(edge=256):
    """Seamless soft noise for plaster and concrete. Fixed seed, so every render is the same."""
    noise = np.fft.fft2(np.random.default_rng(12).standard_normal((edge, edge)))
    f = np.hypot(np.fft.fftfreq(edge)[:, None], np.fft.fftfreq(edge)[None]) * edge
    band = np.where(f > 0, 1 / np.maximum(f, 1) ** 1.2, 0) * np.exp(-(f / 60) ** 2)
    field = np.fft.ifft2(noise * band).real
    return ((field - field.min()) / np.ptp(field)).astype(np.float32)


class Materials:
    def __init__(self, artwork=None, sample=None, sample_width_mm=None, *, relief=True):
        self.relief = relief             # costs a processor up to 70% more time
        self.files = {"persimmons.jpg": artwork, "sample": sample}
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
            key = "artwork" if filename == "persimmons.jpg" and self.files[filename] else filename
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
    def made(surface):
        from .dress import from_recipe
        return from_recipe(json.loads(surface.recipe))

    @staticmethod
    def bitmap(data):
        # Mitsuba refuses a read-only array, and pictures that are shared between materials are read-only.
        return {"type": "bitmap", "bitmap": mi.Bitmap(np.require(data, np.float32, ["C", "W"])),
                "raw": True, "wrap_mode": "repeat"}

    def paint(self, surface):
        """(colour, roughness, metal) as renderer inputs."""
        if surface.recipe:
            own = self.made(surface)
            return self.bitmap(own.pixels) if own.pixels is not None else rgb(own.color), own.rough, own.metal
        name = surface.name
        base, rough, metal = SURFACES[name]
        rough = surface.roughness or rough
        colour = rgb(surface.color or base)
        if name in PICTURES:
            colour = self.bitmap(linear(self._read(PICTURES[name], "RGB")))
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
            colour = self.bitmap(np.clip(albedo * surface.shade, 0, .98))
        return colour, rough, metal

    def bsdf(self, surface):
        if surface.name == "glass":
            return mi.load_dict({"type": "thindielectric", "int_ior": 1.39,
                                 "specular_transmittance": rgb(SURFACES["glass"][0])})
        if surface.recipe:
            return mi.load_dict(worn(self.made(surface), relief=self.relief))
        colour, rough, metal = self.paint(surface)
        spec = {"type": "principled", "base_color": colour, "roughness": rough, "metallic": metal}
        if surface.name in FABRICS:
            spec.update(sheen=.4, specular=.2)
        return mi.load_dict(self._relief(surface.name, spec))

    def _relief(self, name, spec):
        """Fine height detail, taken from the roughness pictures we already ship or worked out for a weave."""
        if not self.relief:
            return spec
        if name in TEXTURES and name in RELIEF:
            prefix = TEXTURES[name][0]
            height, scale = self._read(prefix + "-Rough.jpg", "L"), None
        elif name in RELIEF:
            height, scale = weave() if name in FABRICS else speckle(), 1 / FABRICS.get(name, .6)
        else:
            return spec
        bitmap = self.bitmap(height[..., None])
        if scale:
            bitmap["to_uv"] = mi.ScalarTransform3f.scale([scale, scale])
        # Heights are per metre of texture coordinate, so a tiled map needs its own size back.
        return {"type": "bumpmap", "height": bitmap, "scale": RELIEF[name], "bsdf": spec}


def worn(own, override=None, relief=True):
    """A finished surface (``dress.Dress``) as renderer input. ``override`` is one flat colour instead of its picture."""
    colour = rgb(override) if override is not None else rgb(own.color) if own.pixels is None else Materials.bitmap(own.pixels)
    spec = {"type": "principled", "base_color": colour, "roughness": own.rough if own.gloss is None else Materials.bitmap(own.gloss[..., None]),
            "metallic": own.metal, "specular": own.specular}
    if own.height is None or not relief:                 # relief costs a processor up to 70% more time
        return spec
    return {"type": "bumpmap", "height": Materials.bitmap(own.height[..., None]), "scale": 1., "bsdf": spec}
