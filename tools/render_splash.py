"""Render the FormaMill splash screen (1x and @2x) into desktop/FormaMill/assets.

Run once on macOS when the brand changes; the PNGs are committed so packaging needs no fonts."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parents[1] / "desktop" / "FormaMill" / "assets"
GREEN, DEEP, CREAM, CLAY = "#0b3a2e", "#082d24", "#f6e6cc", "#c46a3f"
FONT = "/System/Library/Fonts/Avenir Next.ttc"   # face 2 = Demi Bold, 7 = Regular, 5 = Medium


def font(size, face):
    return ImageFont.truetype(FONT, size, index=face)


def render(scale):
    w, h = 640 * scale, 380 * scale
    s = lambda v: int(v * scale)
    img = Image.new("RGBA", (w, h), GREEN)
    d = ImageDraw.Draw(img)
    # a folded-board band echoing the F mark
    d.polygon([(s(500), 0), (w, 0), (w, h), (s(420), h)], fill=DEEP)
    d.polygon([(s(500), 0), (s(510), 0), (s(430), h), (s(420), h)], fill=CLAY)
    # a faint isometric cabinet line drawing in the band
    line = Image.new("RGBA", (w, h))
    ld = ImageDraw.Draw(line)
    ink, width = (246, 230, 204, 70), max(1, s(1.4))
    def iso(x, y, z):            # cabinet units -> screen, origin near the band's lower middle
        return (s(520 + x * 0.87 - y * 0.6), s(300 - x * 0.35 - y * 0.45 - z))
    W, D, H = 80, 50, 92
    for a, b in [((0,0,0),(W,0,0)), ((0,0,0),(0,0,H)), ((W,0,0),(W,0,H)), ((0,0,H),(W,0,H)),      # front
                 ((0,0,H),(0,D,H)), ((0,D,H),(W,D,H)), ((W,D,H),(W,0,H)),                          # top
                 ((0,0,0),(0,D,0)), ((0,D,0),(0,D,H)),                                              # left side
                 ((W/2,0,6),(W/2,0,H-4)), ((2,0,6),(W-2,0,6)), ((2,0,H-4),(W-2,0,H-4)), ((2,0,6),(2,0,H-4)),
                 ((W-2,0,6),(W-2,0,H-4))]:
        ld.line([iso(*a), iso(*b)], fill=ink, width=width)
    for x in (W/2 - 4, W/2 + 4):
        ld.line([iso(x, 0, 62), iso(x, 0, 74)], fill=(196, 106, 63, 170), width=max(1, s(2)))
    img.alpha_composite(line)
    with Image.open(ASSETS / "formamill.png") as logo:
        mark = logo.convert("RGBA").resize((s(92), s(92)), Image.Resampling.LANCZOS)
    img.alpha_composite(mark, (s(40), s(44)))
    d.text((s(48), s(158)), "FormaMill", font=font(s(54), 2), fill=CREAM)
    d.text((s(50), s(228)), "Cabinet design, cut lists", font=font(s(19), 7), fill=CREAM)
    d.text((s(50), s(254)), "and reference shop outputs", font=font(s(19), 7), fill=CREAM)
    d.text((s(50), s(336)), "Version 0.1.0  ·  Reference preview", font=font(s(12), 5), fill="#b9c7bf")
    return img.convert("RGB")


if __name__ == "__main__":
    render(1).save(ASSETS / "splash.png", optimize=True)
    render(2).save(ASSETS / "splash@2x.png", optimize=True)
