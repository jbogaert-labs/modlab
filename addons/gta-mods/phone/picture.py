"""Draws the phone of modlab_gta_phone: a design of ModLab, no existing make or logo. The little screen itself is drawn by the add-on.

Usage: python addons/gta-mods/phone/picture.py FiraSans-Medium.otf  ->  assets/gta-mods/phone.png
Needs numpy, Pillow and the font Fira Sans (SIL Open Font License). Everything is drawn three times as large and then made smaller.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parents[3] / "assets" / "gta-mods" / "phone.png"
S, WIDE, TALL = 3, 480, 1040
SCREEN = (84, 206, 396, 414)            # LCD in the add-on
LETTERS = ["", "ABC", "DEF", "GHI", "JKL", "MNO", "PQRS", "TUV", "WXYZ", "", "", ""]
canvas = Image.new("RGBA", (WIDE * S, TALL * S), (0, 0, 0, 0))


def font(size):
    return ImageFont.truetype(sys.argv[1], size * S)


def big(*values):
    return [int(v * S) for v in values]


def mask(draw):
    m = Image.new("L", canvas.size, 0)
    draw(ImageDraw.Draw(m))
    return m


def rounded(x0, y0, x1, y1, r):
    return mask(lambda d: d.rounded_rectangle(big(x0, y0, x1, y1), r * S, fill=255))


def fade(top, bottom, y0, y1):
    """A picture that runs from one colour to the other between two heights."""
    t = np.clip((np.arange(TALL * S) / S - y0) / (y1 - y0), 0, 1)[:, None, None]
    a = (1 - t) * np.array(top) + t * np.array(bottom)
    return Image.fromarray(np.broadcast_to(a, (TALL * S, WIDE * S, 3)).astype("uint8"), "RGB")


def lay(colour, m):
    layer = colour.convert("RGBA") if isinstance(colour, Image.Image) else Image.new("RGBA", canvas.size, colour + (255,))
    layer.putalpha(m)
    canvas.alpha_composite(layer)


def soft(m, radius, strength):
    return m.filter(ImageFilter.GaussianBlur(radius * S)).point(lambda v: int(v * strength))


def both(a, b):
    return Image.fromarray(np.minimum(np.asarray(a), np.asarray(b)))


def body(d, inset=0):
    """Wide at the top, a light waist in the middle, round corners."""
    y = np.linspace(80 + inset, 1024 - inset, 260)
    w = 214 - 16 * np.exp(-(((y - 80) / 944 - .56) / .2) ** 2) - inset
    end = np.clip(np.minimum(1, np.minimum((y - 80 - inset) / 90, (1024 - inset - y) / 130)), 0, 1)
    w = w * (1 - (1 - np.sqrt(1 - (1 - end) ** 2.6)) * .55)
    d.polygon([((240 - a) * S, b * S) for a, b in zip(w, y)] + [((240 + a) * S, b * S) for a, b in zip(w[::-1], y[::-1])], fill=255)


def key(x, y, w, h, colour, r=22):
    x0, y0, x1, y1 = x - w / 2, y - h / 2, x + w / 2, y + h / 2
    m = rounded(x0, y0, x1, y1, r)
    lay((0, 0, 0), soft(rounded(x0, y0 + 5, x1, y1 + 5, r), 4, .75))
    lay(fade(colour, tuple(int(k * .68) for k in colour), y0, y1), m)
    lay((255, 255, 255), both(soft(rounded(x0 + 8, y0 + 3, x1 - 8, y0 + 10, 5), 2, .4), m))


def receiver(x, turn):
    im = Image.new("RGBA", (60 * S, 60 * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.arc(big(13, 20, 47, 54), 200, 340, fill="white", width=8 * S)
    for left in (9, 40):
        d.rounded_rectangle(big(left, 28, left + 11, 40), 3 * S, fill="white")
    canvas.alpha_composite(im.rotate(turn, resample=Image.BICUBIC), (int((x - 30) * S), int(492 * S)))


def main():
    lay(fade((70, 76, 88), (34, 38, 46), 10, 150), rounded(338, 12, 392, 170, 20))              # aerial
    whole, inner = mask(body), mask(lambda d: body(d, 9))
    lay((0, 0, 0), soft(whole, 9, .5))
    lay(fade((58, 72, 104), (24, 30, 48), 80, 1024), whole)
    edge = np.clip(np.asarray(whole).astype(int) - np.asarray(inner).astype(int), 0, 255).astype("uint8")
    lay((132, 150, 186), soft(Image.fromarray(edge), 2.5, .55))
    lay((150, 170, 210), both(soft(mask(lambda d: d.ellipse(big(-150, 40, 250, 980), fill=255)), 40, .16), inner))
    for i in range(7):
        lay((8, 10, 16), rounded(180 + i * 18, 124, 190 + i * 18, 144, 5))                      # speaker
    plate = rounded(54, 172, 426, 470, 44)
    lay((0, 0, 0), soft(plate, 5, .6))
    lay(fade((214, 220, 230), (120, 128, 144), 172, 470), plate)
    lay((20, 24, 30), rounded(68, 186, 412, 432, 32))
    lay(fade((150, 176, 92), (134, 160, 80), 206, 414), rounded(*SCREEN, 6))
    ImageDraw.Draw(canvas).text(big(240, 451), "MODLAB", font=font(21), fill=(52, 58, 72, 255), anchor="mm")

    key(108, 524, 92, 54, (74, 158, 88), 26)
    key(372, 524, 92, 54, (184, 66, 58), 26)
    key(240, 530, 134, 74, (196, 203, 216), 34)
    for z in (-1, 1):
        ImageDraw.Draw(canvas).polygon(big(225, 530 + z * 11, 255, 530 + z * 11, 240, 530 + z * 25), fill=(44, 50, 64, 255))
    receiver(108, 45)
    receiver(372, 0)
    for i, c in enumerate("123456789*0#"):
        x, y = 114 + 126 * (i % 3), 626 + 86 * (i // 3) + (6 if i % 3 == 1 else 0)
        key(x, y, 102, 60, (206, 212, 224), 28)
        d = ImageDraw.Draw(canvas)
        d.text(big(x - 20 if LETTERS[i] else x, y + (7 if c == "*" else 0)), c, font=font(35), fill=(30, 36, 52, 255), anchor="mm")
        if LETTERS[i]:
            d.text(big(x + 19, y + 2), LETTERS[i], font=font(15), fill=(66, 76, 98, 255), anchor="mm")
    for i in range(3):
        lay((8, 10, 16), mask(lambda d, x=216 + i * 20: d.ellipse(big(x, 962, x + 8, 970), fill=255)))      # microphone
    canvas.resize((WIDE, TALL), Image.LANCZOS).save(OUT, optimize=True)


if __name__ == "__main__":
    main()
