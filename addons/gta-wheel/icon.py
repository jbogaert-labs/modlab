"""Draws modlab_wheel.ico: a steering wheel in ModLab's orange (own work).    python icon.py"""
from pathlib import Path
from PIL import Image, ImageDraw
S = 1024
im = Image.new("RGBA", (S, S))
d = ImageDraw.Draw(im)
d.rounded_rectangle((16, 16, S - 16, S - 16), 200, fill=(27, 25, 36, 255))
o = (255, 122, 60, 255)
d.ellipse((150, 150, S - 150, S - 150), outline=o, width=100)
d.rectangle((200, 470, S - 200, 570), fill=o)
d.rectangle((462, 540, 562, S - 200), fill=o)
d.ellipse((410, 410, 614, 614), fill=o)
im.save(Path(__file__).with_name("modlab_wheel.ico"), sizes=[(n, n) for n in (16, 24, 32, 48, 64, 256)])
