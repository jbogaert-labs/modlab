"""Subplugin GTA Trilogy: echte satellietkaart, opgenomen in de game zelf.

Zo worden satellietkaarten van GTA-werelden gemaakt: niet getekend, maar de 3D-wereld van de game recht van boven
gefotografeerd, vak per vak, en aan elkaar gezet. ModLab doet dat met het F2-modmenu (addons/gta-menu):
  1. In de game: F2 > Satellietkaart opnemen. De CLEO Redux-brug hangt de camera boven elk vak van een raster (middag,
     zonnig, geen HUD, radar of verkeer), de add-on maakt per vak een screenshot, snijdt het midden uit en schrijft
     Gameface/Binaries/Win64/modlab-satmap/tile_<rij>_<kolom>.bmp (rij 0 = noord) plus satmap.txt met het raster.
     Het raster en de camera komen uit de 'satmap'-regel in modlab-gta-menu.txt (plugins/gta_menu.py, SATMAP).
  2. Hier: ModLab haalt de tegels op (alleen nieuwe of veranderde), meet met fasecorrelatie hoeveel pixels één stap van
     het raster is (de overlap tussen buren), en zet de tegels op dat rooster aan elkaar. Van elke tegel wordt alleen het
     midden gebruikt, zodat gebouwen zo weinig mogelijk 'scheef' staan. Resultaat: satmap.jpg (+ voorbeeld).
  3. Dat beeld kan op de kaartpagina als 'eigen kaartbeeld' gebruikt worden, of gedownload.

Alleen de beelden van de eigen game van de gebruiker; ModLab levert zelf geen kaartbeelden mee.
"""
from __future__ import annotations

import io
import re
import threading
import time
from pathlib import Path

import numpy as np
from fastapi import HTTPException
from fastapi.responses import FileResponse

from plugins import datafiles
from plugins import fh6_gamefiles as G
from plugins import ue4pak
from plugins import gta_trilogy as T

ID = "gta_satmap"
NAME = "GTA Satellietkaart"
SCRIPT = ""
OPS = []

DIR_NAME = "modlab-satmap"
TILE_RE = re.compile(r"tile_(\d{3})_(\d{3})\.bmp$", re.I)
MAX_TILE = 32 << 20          # 4K-stand: 2160 x 2160 x 3 = 14 MB per vak
MAX_SIDE = 8192          # grootste kant van de samengestelde kaart
PREVIEW = 1024
MIN_PAIRS = 3


# ---------------------------------------------------------------------------------------------- aan elkaar zetten
def read_index(text: str) -> dict:
    """satmap.txt (tab-gescheiden 'sleutel waarde') -> dict met getallen waar mogelijk."""
    out = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or "\t" not in line:
            continue
        k, v = line.split("\t", 1)
        try:
            out[k] = float(v) if "." in v else int(v)
        except ValueError:
            out[k] = v
    return out


def _gray(img) -> np.ndarray:
    a = np.asarray(img, dtype=np.float32)
    return a[..., :3].mean(axis=2) if a.ndim == 3 else a


def _phase(a: np.ndarray, b: np.ndarray):
    """Verschuiving (dy, dx) zodat a(y, x) ~ b(y - dy, x - dx), plus de sterkte van de piek (0..1)."""
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1])).astype(np.float32)
    fa = np.fft.rfft2((a - a.mean()) * win)
    fb = np.fft.rfft2((b - b.mean()) * win)
    r = fa * np.conj(fb)
    r /= np.abs(r) + 1e-9
    c = np.fft.irfft2(r, s=a.shape)
    i = int(np.argmax(c))
    dy, dx = divmod(i, a.shape[1])
    if dy > a.shape[0] // 2:
        dy -= a.shape[0]
    if dx > a.shape[1] // 2:
        dx -= a.shape[1]
    return dy, dx, float(c.flat[i])


def pair_shift(a: np.ndarray, b: np.ndarray, axis: int):
    """Stap in pixels van tegel a naar buur b (axis 1 = b ligt oostelijk, axis 0 = b ligt zuidelijk), met de kleine
    verschuiving dwars daarop en de sterkte. Vergelijkt de rechter/onderste helft van a met de linker/bovenste helft
    van b; werkt voor een overlap tot 50 %. None als een van de twee bijna vlak is (zee, lucht)."""
    n = a.shape[axis]
    half = n // 2
    if axis == 1:
        sa, sb = a[:, n - half:], b[:, :half]
    else:
        sa, sb = a[n - half:, :], b[:half, :]
    if sa.std() < 2 or sb.std() < 2:
        return None
    dy, dx, peak = _phase(sa, sb)
    along, across = (dx, dy) if axis == 1 else (dy, dx)
    along %= half                       # de stap ligt tussen de helft en het geheel van de tegel
    return n - half + along, across, peak


def lattice(tiles: dict, rows: int, cols: int, out: int, fallback: float):
    """Stapvectoren (in pixels) voor één kolom verder (hx, hy) en één rij verder (vx, vy): de mediaan van alle
    betrouwbare buurparen. Te weinig goede paren -> de schatting 'fallback' (rechte stap)."""
    hor, ver = [], []
    for (r, c), a in tiles.items():
        for (dr, dc, axis, bucket) in ((0, 1, 1, hor), (1, 0, 0, ver)):
            b = tiles.get((r + dr, c + dc))
            if b is None:
                continue
            s = pair_shift(a, b, axis)
            # ruis geeft pieken rond 0,01; en een stap van meer dan 93 % van de tegel (bijna geen overlap) is niet te
            # vertrouwen
            if s and s[2] > 0.02 and s[0] <= 0.93 * out:   # ruis geeft pieken rond 0,01; echte overlap duidelijk hoger
                bucket.append(s)

    def med(xs, i, default):
        return float(np.median([x[i] for x in xs])) if len(xs) >= MIN_PAIRS else default
    h = (med(hor, 0, fallback), med(hor, 1, 0.0))
    v = (med(ver, 1, 0.0), med(ver, 0, fallback))
    return {"hx": h[0], "hy": h[1], "vx": v[0], "vy": v[1], "pairs": [len(hor), len(ver)],
            "measured": len(hor) >= MIN_PAIRS and len(ver) >= MIN_PAIRS}


def compose(tiles: dict, rows: int, cols: int, lat: dict, out: int, max_side: int = MAX_SIDE):
    """Tegels op het rooster plaatsen; van elke tegel alleen het midden (een stap breed/hoog, iets ruimer om naden te
    vermijden). Geeft een PIL-beeld (RGB) en de schaal die gebruikt is."""
    from PIL import Image
    hx, hy, vx, vy = lat["hx"], lat["hy"], lat["vx"], lat["vy"]
    w = (cols - 1) * hx + abs(vx) * (rows - 1) + out
    h = (rows - 1) * vy + abs(hy) * (cols - 1) + out
    scale = min(1.0, max_side / max(w, h))
    W, H = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    cw, ch = min(out, int(round(hx)) + 4), min(out, int(round(vy)) + 4)
    x0, y0 = (out - cw) // 2, (out - ch) // 2
    ox = abs(vx) * (rows - 1) if vx < 0 else 0
    oy = abs(hy) * (cols - 1) if hy < 0 else 0
    for (r, c), img in sorted(tiles.items()):
        # rand van het raster: de tegel tot aan zijn kant gebruiken, zodat de kaart geen zwarte rand krijgt
        left, top = (0 if c == 0 else x0), (0 if r == 0 else y0)
        right, bottom = (out if c == cols - 1 else x0 + cw), (out if r == rows - 1 else y0 + ch)
        part = img.crop((left, top, right, bottom))
        px = ox + c * hx + r * vx + left
        py = oy + c * hy + r * vy + top
        if scale < 1:
            part = part.resize((max(1, int(round(part.width * scale))), max(1, int(round(part.height * scale)))),
                               Image.LANCZOS)
        canvas.paste(part, (int(round(px * scale)), int(round(py * scale))))
    lat["ox"], lat["oy"] = ox, oy
    return canvas, scale


def flat_field(images: dict, size: int = 128):
    """Helderheidspatroon van het scherm zelf (vignet, water dat recht onder de camera lichter lijkt dan aan de rand):
    het gemiddelde van alle tegels, elk eerst gedeeld door zijn eigen gemiddelde, verkleind tot size x size (zo telt
    de inhoud niet mee, alleen wat op elke tegel op dezelfde plek terugkomt). None bij te weinig tegels."""
    from PIL import Image
    if len(images) < 9:
        return None
    acc = np.zeros((size, size, 3), np.float64)
    n = 0
    for im in images.values():
        a = np.asarray(im.convert("RGB").resize((size, size), Image.BILINEAR), np.float64)
        m = a.mean(axis=(0, 1))
        if (m < 8).any():       # (bijna) zwart: niet meetellen
            continue
        acc += a / m
        n += 1
    if n < 9:
        return None
    flat = acc / n
    return np.clip(flat / flat.mean(axis=(0, 1)), 0.5, 2.0)


def apply_flat(im, flat):
    """Tegel delen door het helderheidspatroon (opgeschaald naar de tegelmaat)."""
    from PIL import Image
    if flat is None:
        return im.convert("RGB")
    w, h = im.size
    f = np.stack([np.asarray(Image.fromarray(flat[..., c].astype(np.float32), "F").resize((w, h), Image.BICUBIC))
                  for c in range(3)], axis=2)
    a = np.asarray(im.convert("RGB"), np.float32) / np.maximum(f, 0.2)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def auto_color(img, low=0.5, high=99.5, strength=0.55):
    """Nevel en kleurzweem weg: per kleur de donkerste en lichtste 0,5 % naar zwart en wit rekken (zoals 'auto-niveaus'),
    maar maar voor een deel (strength), anders worden de kleuren schreeuwerig. Vanaf 950 m kijkt de camera door veel
    lucht: alles wordt blauwgroen en flets."""
    from PIL import Image
    a = np.asarray(img.convert("RGB"))
    step = max(1, int((a.shape[0] * a.shape[1] / 2_000_000) ** 0.5))
    sample = a[::step, ::step].reshape(-1, 3)
    sample = sample[sample.sum(axis=1) > 15]          # zwarte randen niet meetellen
    if len(sample) < 1000:
        return img
    lut = []
    for c in range(3):
        lo, hi = np.percentile(sample[:, c], [low, high])
        hi = max(hi, lo + 8)
        x = np.arange(256, dtype=np.float64)
        full = np.clip((x - lo) * 255.0 / (hi - lo), 0, 255)
        lut += list(np.clip(x + (full - x) * strength, 0, 255).astype(np.uint8))
    return img.convert("RGB").point(lut)


def stitch(images: dict, rows: int, cols: int, step_m: float, above_m: float, fov: float, max_side: int = MAX_SIDE,
           color: bool = True):
    """images = {(rij, kolom): PIL-beeld (vierkant, allemaal even groot)} -> (beeld, info).
    color = helderheidspatroon van het scherm wegwerken en kleuren automatisch corrigeren."""
    if not images:
        raise ValueError("geen tegels")
    out = next(iter(images.values())).width
    grays = {k: _gray(v) for k, v in images.items()}
    # schatting als meten niet lukt: met bekende FOV de echte dekking, anders ~20 % overlap
    fallback = out / 1.25
    if fov:
        import math
        cover = 2 * above_m * math.tan(math.radians(fov) / 2)
        fallback = max(out * 0.5, min(out, out * step_m / max(cover, 1)))
    lat = lattice(grays, rows, cols, out, fallback)
    flat = flat_field(images) if color else None
    img, scale = compose({k: apply_flat(v, flat) for k, v in images.items()}, rows, cols, lat, out, max_side)
    if color:
        img = auto_color(img)
    m_per_px = step_m / lat["hx"] / scale if lat["hx"] else None
    return img, {**lat, "scale": scale, "width": img.width, "height": img.height, "tiles": len(images),
                 "m_per_px": m_per_px, "color": bool(color), "flat": flat is not None, "out": out}


def to_px(info: dict, x, y):
    """Wereldcoördinaten (meter, noorden = +y) -> pixel in de samengestelde kaart. info = result.json (x0/y0 =
    midden van de tegel linksboven, step, hx/hy/vx/vy, ox/oy, out, scale). Werkt ook met numpy-arrays."""
    c = (np.asarray(x, np.float64) - info["x0"]) / info["step"]
    r = (info["y0"] - np.asarray(y, np.float64)) / info["step"]
    half = info["out"] / 2
    px = (info.get("ox", 0) + c * info["hx"] + r * info["vx"] + half) * info["scale"]
    py = (info.get("oy", 0) + c * info["hy"] + r * info["vy"] + half) * info["scale"]
    return px, py


def has_geo(info) -> bool:
    return bool(info) and all(info.get(k) is not None for k in ("x0", "y0", "step", "hx", "hy", "vx", "vy", "out",
                                                                 "scale"))


# ---------------------------------------------------------------------------------------------- water
WATER_MAX = 2 << 20


def parse_water(text: str) -> list:
    """water.dat -> lijst veelhoeken [(x, y), ...] in wereldmeters.
    San Andreas: per regel 3 of 4 hoekpunten van 7 getallen (x y z, stroming x/y, onbekend, golfhoogte) en een vlag.
    Vice City / III: rechthoeken 'niveau xLinks yOnder xRechts yBoven'. Commentaar (; #) en 'processed' tellen niet."""
    polys = []
    for line in text.splitlines():
        line = line.split(";")[0].split("#")[0].strip()
        if not line or line.lower().startswith("processed"):
            continue
        try:
            nums = [float(x) for x in line.replace(",", " ").split()]
        except ValueError:
            continue
        if len(nums) in (21, 22, 28, 29):
            n = len(nums) // 7
            pts = [(nums[i * 7], nums[i * 7 + 1]) for i in range(n)]
            if n == 4:      # SA-volgorde: linksonder, rechtsonder, linksboven, rechtsboven -> rondgang
                pts = [pts[0], pts[1], pts[3], pts[2]]
            polys.append(pts)
        elif len(nums) == 5:
            _lvl, x1, y1, x2, y2 = nums
            polys.append([(x1, y1), (x2, y1), (x2, y2), (x1, y2)])
    return [p for p in polys if all(abs(v) < 20000 for xy in p for v in xy)]


def water_mask(img, info: dict, polys: list, max_side: int = 2048):
    """Waar op de satellietkaart water is: de vlakken uit water.dat (die lopen vaak een stuk onder de kust door)
    verfijnd met de kleur van het water zelf. -> ('L'-beeld op de maat van img, 0..255, zachte rand; aandeel water)."""
    from PIL import Image, ImageDraw
    from scipy import ndimage as nd
    k = min(1.0, max_side / max(img.size))
    w, h = max(1, int(round(img.width * k))), max(1, int(round(img.height * k)))
    geo = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(geo)
    for pts in polys:
        xs, ys = to_px(info, [p[0] for p in pts], [p[1] for p in pts])
        dr.polygon([(float(a) * k, float(b) * k) for a, b in zip(xs, ys)], fill=255)
    rough = np.asarray(geo) > 0
    if rough.mean() < 0.002:
        return None, 0.0
    # buiten de wereld (voorbij de buitenste watervlakken) is het ook open zee
    allx = [p[0] for pts in polys for p in pts]
    ally = [p[1] for pts in polys for p in pts]
    bx, by = to_px(info, [min(allx), max(allx)], [max(ally), min(ally)])
    yy, xx = np.mgrid[0:h, 0:w]
    outside = (xx < bx[0] * k) | (xx > bx[1] * k) | (yy < by[0] * k) | (yy > by[1] * k)
    m_px = (info.get("m_per_px") or 1.0) / k              # meter per pixel op werkmaat
    a = np.asarray(img.convert("RGB").resize((w, h), Image.BILINEAR), np.float32)
    deep = nd.binary_erosion(rough, iterations=max(1, int(120 / m_px)))
    if deep.sum() < 200:
        deep = rough
    ref = a[deep]
    med = np.median(ref, axis=0)
    mad = np.median(np.abs(ref - med), axis=0) * 1.4826 + 4
    dist = (np.abs(a - med) / (3.5 * mad)).max(axis=2)
    near = nd.binary_dilation(rough, iterations=max(1, int(60 / m_px))) | outside
    water = near & (dist < 1.0)
    water |= deep & (dist < 2.5)            # open zee: golven, glinsteringen en schaduw van wolken horen erbij
    water = nd.binary_opening(water, iterations=1, border_value=1)   # de beeldrand is geen kust
    water = nd.binary_closing(water, iterations=2, border_value=1)
    lab, n = nd.label(water)
    if n:
        sizes = nd.sum(water, lab, range(1, n + 1))
        keep = np.zeros(n + 1, bool)
        keep[1:] = sizes >= max(30, (40 / m_px) ** 2)    # plasjes kleiner dan ~40 x 40 m: geen water op de kaart
        water = keep[lab]
    soft = Image.fromarray((water * 255).astype(np.uint8)).resize(img.size, Image.BILINEAR)
    return soft, float(water.mean())


SHALLOW = (86, 176, 168)        # ondiep, vlak bij de kust: turkoois
MID = (30, 104, 150)            # een eind uit de kust
DEEP = (14, 52, 96)             # open zee: diep blauw


def style_water(img, mask, m_per_px: float, deep=DEEP, depth_m: float = 600.0, detail: float = 0.25, max_side=2048):
    """Water op de kaart inkleuren als een satellietfoto: turkoois bij de kust, verder uit de kust donkerder tot
    diep blauw. Buiten het beeld telt als open zee (geen kust aan de rand). De golfjes van de opname blijven
    zichtbaar (detail); boten en pieren horen niet bij het masker. img = RGBA of RGB, mask = 'L' op dezelfde maat."""
    from PIL import Image, ImageFilter
    from scipy import ndimage as nd
    base = img.convert("RGBA")
    k = min(1.0, max_side / max(base.size))
    w, h = max(1, int(round(base.width * k))), max(1, int(round(base.height * k)))
    m = np.asarray(mask.resize((w, h), Image.BILINEAR)) > 127
    if not m.any():
        return base
    pad = int(depth_m / (m_per_px / k)) + 2
    mp = np.pad(m, pad, constant_values=True)                      # rondom = open zee
    dist = nd.distance_transform_edt(mp)[pad:-pad, pad:-pad] * (m_per_px / k)    # meter tot de kust
    t = np.clip(dist / depth_m, 0, 1) ** 0.8
    stops = np.array([SHALLOW, MID, deep], np.float32)
    seg = np.where(t < 0.3, t / 0.3, 1 + (t - 0.3) / 0.7)          # turkoois -> blauw binnen ~30 % van de afstand
    i = np.minimum(seg.astype(int), 1)
    f = np.clip(seg - i, 0, 1)[..., None]
    col = stops[i] * (1 - f) + stops[i + 1] * f
    colimg = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)).resize(base.size, Image.BICUBIC)
    rgb = np.asarray(base.convert("RGB"), np.float32)
    lum = rgb.mean(axis=2)
    blur = nd.gaussian_filter(lum, 3)
    out = np.asarray(colimg, np.float32) + ((lum - blur) * detail)[..., None]
    wgt = np.asarray(mask.filter(ImageFilter.GaussianBlur(1.5)), np.float32)[..., None] / 255
    res = rgb * (1 - wgt) + np.clip(out, 0, 255) * wgt
    o = Image.fromarray(np.clip(res, 0, 255).astype(np.uint8)).convert("RGBA")
    o.putalpha(base.getchannel("A"))
    return o


def place_gray(gray, size, fit: dict, fill: int = 0):
    """Een grijsbeeld (masker, reliëf) volgens fit op een vlak van size leggen; erbuiten 'fill'."""
    from PIL import Image
    w, h = max(1, int(round(fit["w"]))), max(1, int(round(fit["h"])))
    out = Image.new("L", size, fill)
    out.paste(gray.convert("L").resize((w, h), Image.BILINEAR), (int(round(fit["x"])), int(round(fit["y"]))))
    return out


# ---------------------------------------------------------------------------------------------- op een kaart leggen
FIT_MIN_SCORE = 0.05     # onder deze piek past de opname niet op de kaart-texture (geen ander stuk wereld)


def _edges(img, width: int) -> np.ndarray:
    """Randensterkte (wegen, kust) van een beeld op deze breedte: kleuren en belichting tellen niet mee, zodat een
    satellietfoto en een getekende kaart van dezelfde plek toch op elkaar vallen."""
    from PIL import Image, ImageFilter
    h = max(8, int(round(img.height * width / img.width)))
    a = np.asarray(img.convert("L").resize((width, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1)),
                   np.float32)
    gx = np.zeros_like(a)
    gy = np.zeros_like(a)
    gx[:, 1:-1] = a[:, 2:] - a[:, :-2]
    gy[1:-1] = a[2:] - a[:-2]
    e = np.hypot(gx, gy)
    return e / (e.mean() + 1e-6)


def _shift(a: np.ndarray, b: np.ndarray):
    """Verschuiving (dy, dx) die b op a legt, met de piekhoogte (0..1) als maat voor hoe goed het past."""
    hh = 1 << int(np.ceil(np.log2(max(a.shape[0], b.shape[0]) * 2)))
    ww = 1 << int(np.ceil(np.log2(max(a.shape[1], b.shape[1]) * 2)))
    fa = np.fft.rfft2(a - a.mean(), s=(hh, ww))
    fb = np.fft.rfft2(b - b.mean(), s=(hh, ww))
    r = fa * np.conj(fb)
    r /= np.abs(r) + 1e-9
    c = np.fft.irfft2(r, s=(hh, ww))
    i = int(np.argmax(c))
    dy, dx = divmod(i, ww)
    if dy > hh // 2:
        dy -= hh
    if dx > ww // 2:
        dx -= ww
    return dy, dx, float(c.flat[i])


def align(img, ref, lo: float = 0.5, hi: float = 2.0) -> dict:
    """Waar de opname op de kaart-texture valt: img (onze satellietkaart) met breedte sx·ref.breedte en hoogte
    sy·ref.hoogte op (x, y) in pixels van ref. Zoekt grof over schaal lo..hi, daarna fijner met de verhouding erbij.
    score = piekhoogte; onder FIT_MIN_SCORE toont de opname niet hetzelfde stuk wereld."""
    def search(work, scales, aspects):
        a = _edges(ref, work)
        top = None
        for s in scales:
            for q in aspects:
                bw = max(8, int(round(work * s)))
                bh = max(8, int(round(bw * img.height / img.width * q)))
                b = _edges(img.resize((bw, bh)), bw)
                dy, dx, p = _shift(a, b)
                if top is None or p > top[0]:
                    top = (p, float(s), float(q), dy, dx, bw, bh)
        return top

    best = search(256, np.geomspace(lo, hi, 41), [1.0])
    for work, d, rounds in ((512, 0.03, 2), (1024, 0.008, 3)):
        for _ in range(rounds):     # opnieuw rond het beste punt zolang dat op de rand van het zoekvenster ligt
            s0, q0 = best[1], best[2]
            scales = np.linspace(s0 * (1 - d), s0 * (1 + d), 7)
            aspects = np.linspace(q0 * (1 - d), q0 * (1 + d), 5)
            best = search(work, scales, aspects)
            if best[1] not in (scales[0], scales[-1]) and best[2] not in (aspects[0], aspects[-1]):
                break
    p, s, q, dy, dx, bw, bh = best
    k = ref.width / 1024
    return {"x": dx * k, "y": dy * k, "w": bw * k, "h": bh * k, "score": p,
            "ok": p >= FIT_MIN_SCORE, "work": 1024}


def place(img, ref, fit: dict, feather: float = 0.01, margin: float = 0.0):
    """img volgens fit op ref leggen; waar de opname de texture niet dekt, blijft ref staan (zachte overgang).
    margin = deel van de rand waar ref blijft (zacht overlopend): de maker van de drager laat de kaart daar meestal in
    de kleur van het water rondom overgaan, zodat er in de game geen naad is. RGBA op de maat van ref, alfa van ref."""
    from PIL import Image
    w, h = max(1, int(round(fit["w"])) ), max(1, int(round(fit["h"])))
    x, y = int(round(fit["x"])), int(round(fit["y"]))
    big = img.convert("RGB").resize((w, h), Image.LANCZOS)
    base = ref.convert("RGBA")
    out = base.copy()
    f = max(1, int(round(min(ref.size) * feather)))
    m = np.zeros((h, w), np.float32)
    m[:] = 1.0
    ramp = np.minimum(np.arange(1, f + 1, dtype=np.float32) / f, 1.0)
    if h > 2 * f and w > 2 * f:
        m[:f] *= ramp[:, None]
        m[-f:] *= ramp[::-1, None]
        m[:, :f] *= ramp[None, :]
        m[:, -f:] *= ramp[None, ::-1]
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    layer.paste(big.convert("RGBA"), (x, y))
    mask = Image.new("L", base.size, 0)
    mask.paste(Image.fromarray((m * 255).astype(np.uint8)), (x, y))
    if margin > 0:
        mg = max(1.0, min(ref.size) * margin)
        yy = np.arange(ref.height, dtype=np.float32)[:, None]
        xx = np.arange(ref.width, dtype=np.float32)[None, :]
        edge = np.minimum(np.minimum(xx, ref.width - 1 - xx), np.minimum(yy, ref.height - 1 - yy))
        keep = np.clip(edge / mg - 1, 0, 1)                     # binnenste helft van de rand: zacht naar de drager
        mask = Image.fromarray((np.asarray(mask, np.float32) * keep).astype(np.uint8))
    out.paste(layer, (0, 0), mask)
    out.putalpha(base.getchannel("A"))
    return out


def fit_cover(fit: dict, ref_size) -> float:
    """Welk deel van de texture de opname dekt (0..1)."""
    rw, rh = ref_size
    x0, y0 = max(0.0, fit["x"]), max(0.0, fit["y"])
    x1, y1 = min(rw, fit["x"] + fit["w"]), min(rh, fit["y"] + fit["h"])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0) / (rw * rh)


# ---------------------------------------------------------------------------------------------- plugin
def register(app, C):
    root = C.DATA / "gta" / "satmap"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    job = {"running": False, "game": None, "step": "", "done": 0, "total": 0, "error": None, "result": None}

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def gdir(k):
        d = root / T.game_key(k)
        (d / "tiles").mkdir(parents=True, exist_ok=True)
        return d

    def tile_dir(f, g):
        if not g.get("win64"):
            return None
        return f.find(G.join(g["win64"], DIR_NAME))

    def game_tiles(f, g):
        d = tile_dir(f, g)
        if not d:
            return d, [], None
        names, index = [], None
        for e in f.listdir(d):
            if TILE_RE.fullmatch(e.name):
                names.append((e.name, e.size))
            elif e.name.lower() == "satmap.txt":
                with f.open(G.join(d, e.name)) as h:
                    index = read_index(h.read(65536).decode("utf-8", "replace"))
        return d, names, index

    def result_info(k):
        d = gdir(k)
        p = d / "result.json"
        if not p.is_file():
            return None
        import json
        try:
            info = json.loads(p.read_text())
        except ValueError:
            return None
        info["image"] = str(d / "satmap.jpg")
        return info

    @app.get("/api/gta/satmap/{k}/status")
    def status(k: str):
        T.game_key(k)
        out = {"settings": None, "game_tiles": 0, "index": None, "cached": 0, "result": result_info(k),
               "menu": None, "job": dict(job) if job["game"] == k else None}
        out["cached"] = len(list((gdir(k) / "tiles").glob("tile_*.bmp")))
        if getattr(C, "gta_menu", None):
            out["settings"] = C.gta_menu.satmap(k)
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            _d, names, index = game_tiles(f, g)
            out["game_tiles"], out["index"] = len(names), index
            if getattr(C, "gta_menu", None):
                st = C.gta_menu.win_state(f, g)
                out["menu"] = {"installed": st["installed"], "bridge": st["cleo"]["bridge"]}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/satmap/{k}/quality")
    def quality(k: str, body: dict):
        T.game_key(k)
        if not getattr(C, "gta_menu", None):
            raise HTTPException(503, "modmenu-plugin niet geladen")
        res = body.get("res")
        s = C.gta_menu.set_satmap_quality(k, str(body.get("quality") or ""), None if res is None else str(res))
        refreshed = False
        try:
            refreshed = C.gta_menu.refresh(k)   # het menu leest het raster uit modlab-gta-menu.txt
        except HTTPException:
            pass
        return {"settings": s, "refreshed": refreshed}

    def read_water(k, f, g):
        """water.dat uit de basis-pak (Gameface/Content/OriginalData/<code>/data/water.dat), bewaard per pak-grootte.
        -> (tekst of None, reden)."""
        import json
        d = gdir(k)
        cache, meta_p = d / "water.dat", d / "water.json"
        if not g.get("base_pak"):
            return None, "basis-pak niet gevonden"
        size = f.size(g["base_pak"])
        try:
            meta = json.loads(meta_p.read_text()) if meta_p.is_file() else {}
        except ValueError:
            meta = {}
        if cache.is_file() and meta.get("base_pak_size") == size:
            return cache.read_bytes().decode("latin-1"), "bewaard"
        h = f.open(g["base_pak"])
        try:
            p = ue4pak.Pak(h, size)
            hits = [x for x in p.find("water.dat") if "/originaldata/" in x.lower()
                    and f"/{str(g.get('code', '')).lower()}/" in x.lower()] or \
                [x for x in p.find("water.dat") if "/originaldata/" in x.lower()]
            if not hits:
                return None, "water.dat niet gevonden in de basis-pak"
            raw = p.read(hits[0], limit=WATER_MAX)
        except ue4pak.PakError as e:
            return None, f"water.dat niet leesbaar: {e}"
        finally:
            h.close()
        cache.write_bytes(raw)
        meta_p.write_text(json.dumps({"base_pak_size": size, "path": hits[0]}))
        return raw.decode("latin-1"), "uit de basis-pak"

    def make_water(k, img, info, f, g):
        """Watermasker naast de satellietkaart bewaren (water.png). -> info over het water (of de reden waarom niet)."""
        d = gdir(k)
        (d / "water.png").unlink(missing_ok=True)
        if not has_geo(info):
            return {"ok": False, "reason": "positie van de tegels onbekend"}
        text, why = read_water(k, f, g)
        if text is None:
            return {"ok": False, "reason": why}
        polys = parse_water(text)
        if not polys:
            return {"ok": False, "reason": "geen watervlakken herkend in water.dat"}
        mask, share = water_mask(img, info, polys)
        if mask is None:
            return {"ok": False, "reason": "de watervlakken vallen buiten de opname", "polys": len(polys)}
        mask.save(d / "water.png")
        return {"ok": True, "polys": len(polys), "share": round(share, 3), "source": why}

    def run(k, color=True):
        from PIL import Image
        d = gdir(k)
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            src, names, index = game_tiles(f, g)
            if not names:
                raise HTTPException(404, "geen tegels in de game: neem eerst op met het modmenu (Satellietkaart opnemen)")
            if not index or not index.get("rows") or not index.get("cols"):
                raise HTTPException(409, "satmap.txt ontbreekt of is onvolledig: neem opnieuw op")
            job.update(step="tegels ophalen", done=0, total=len(names))
            # nieuwe opname (ander 'run'-nummer in satmap.txt): oude kopieën weg, ook als de bestanden even groot zijn
            run_file = d / "tiles" / "run.txt"
            run_id = str(index.get("run") or "")
            if not run_id or not run_file.is_file() or run_file.read_text().strip() != run_id:
                for old in (d / "tiles").glob("tile_*.bmp"):
                    old.unlink()
            if run_id:
                run_file.write_text(run_id)
            keep = set()
            for name, size in names:
                local = d / "tiles" / name.lower()
                keep.add(local.name)
                if not (local.is_file() and local.stat().st_size == size) and size and size <= MAX_TILE:
                    with f.open(G.join(src, name)) as h:
                        data = h.read(MAX_TILE + 1)
                    tmp = local.with_suffix(".part")
                    tmp.write_bytes(data)
                    tmp.replace(local)
                job["done"] += 1
            for old in (d / "tiles").glob("tile_*.bmp"):   # tegels van een vorig raster weg
                if old.name not in keep:
                    old.unlink()
            job.update(step="aan elkaar zetten", done=0, total=0)
            images = {}
            rows, cols = int(index["rows"]), int(index["cols"])
            for p in sorted((d / "tiles").glob("tile_*.bmp")):
                m = TILE_RE.fullmatch(p.name)
                if int(m.group(1)) >= rows or int(m.group(2)) >= cols:
                    continue    # tegel van een vorige, grotere opname: hoort niet bij dit raster
                try:
                    im = Image.open(p)
                    im.load()
                except Exception:
                    continue
                if im.width == im.height:
                    images[(int(m.group(1)), int(m.group(2)))] = im
            sizes = {im.width for im in images.values()}
            if not images or len(sizes) != 1:
                raise HTTPException(409, "de tegels zijn niet allemaal even groot: neem opnieuw op")
            img, info = stitch(images, int(index["rows"]), int(index["cols"]), float(index.get("step") or 200),
                               float(index.get("above") or 500), float(index.get("fov") or 0), color=color)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=92, optimize=False)
            (d / "satmap.part").write_bytes(buf.getvalue())
            (d / "satmap.part").replace(d / "satmap.jpg")
            pv = img.copy()
            pv.thumbnail((PREVIEW, PREVIEW))
            pv.save(d / "preview.jpg", "JPEG", quality=88)
            import json
            info.update(at=time.time(), rows=int(index["rows"]), cols=int(index["cols"]),
                        x0=index.get("x0"), y0=index.get("y0"), step=index.get("step"),
                        missing=int(index["rows"]) * int(index["cols"]) - len(images))
            job.update(step="water zoeken")
            try:
                info["water"] = make_water(k, img, info, f, g)
            except Exception as e:  # noqa: BLE001 - water is een extraatje: de kaart zelf is gelukt
                info["water"] = {"ok": False, "reason": f"{type(e).__name__}: {e}"}
            datafiles.write_text(d / "result.json", json.dumps(info, indent=1))
            job["result"] = info
        except HTTPException as e:
            job["error"] = e.detail
        except Exception as e:  # noqa: BLE001 - melding naar de pagina, details in de crashlog
            job["error"] = f"{type(e).__name__}: {e}"
        finally:
            job.update(running=False, step="")

    @app.post("/api/gta/satmap/{k}/stitch")
    def stitch_ep(k: str, body: dict | None = None):
        """body.color (standaard true): helderheidspatroon wegwerken en kleuren automatisch corrigeren."""
        T.game_key(k)
        color = (body or {}).get("color", True) is not False
        with lock:
            if job["running"]:
                raise HTTPException(409, "er loopt al een satellietkaart")
            job.update(running=True, game=k, step="starten", done=0, total=0, error=None, result=None)
        threading.Thread(target=run, args=(k, color), daemon=True).start()
        return {"started": True}

    @app.get("/api/gta/satmap/job")
    def job_status():
        return dict(job)

    @app.get("/api/gta/satmap/{k}/{name}")
    def image(k: str, name: str):
        T.game_key(k)
        if name not in ("satmap.jpg", "preview.jpg"):
            raise HTTPException(404, "onbekend bestand")
        p = gdir(k) / name
        if not p.is_file():
            raise HTTPException(404, "nog geen satellietkaart: zet de tegels eerst aan elkaar")
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "no-store"},
                            filename=f"{k}-satmap.jpg" if name == "satmap.jpg" else None)
