"""satmap: een getekende gamekaart omzetten naar een echte satellietlook, game-onafhankelijk.

Een echte satellietfoto past niet op een gamekaart (verzonnen/verkleinde wereld: kust, steden en wegen liggen anders).
Daarom behoudt satmap de VORM van de gamekaart en vervangt het de OPPERVLAKKEN door echte luchtfoto-textuur:
  1. classify(): per pixel zacht gewicht voor bos, veld, stad, water, sneeuw, kaal (kleur/HSV van de getekende kaart);
  2. lines(): wegen, rivieren en randen (dunne lijnen) uit de originele kaart, die later weer bovenop komen;
  3. textuur per klasse uit een bibliotheek met echte luchtfoto-stukjes (Library), deterministisch gelegd op GLOBALE
     kaartcoördinaten: aangrenzende tegels sluiten naadloos aan;
  4. reliëf (schaduw van bergen) uit de originele kaart erover, dan de lijnen erbovenop.

Bron van de textuur (standaard): GSI Japan, naadloze luchtfoto (seamlessphoto), vrij te gebruiken met bronvermelding
(国土地理院 / GSI Japan). Andere games/landen: andere SPOTS of een eigen bron (fetch-functie) meegeven.

Gebruik door een game (zie fh6_map): lib = Library(dir, fetch); lib.ensure(); img = render(tile_rgb, x0, y0, scale,
lib). Voor een kaart met zoomniveaus: alleen het fijnste niveau renderen, de grovere niveaus daaruit verkleinen.
"""
from __future__ import annotations

import io
import math
from pathlib import Path

import numpy as np

ATTRIBUTION = "Luchtfoto-textuur: 国土地理院 (GSI Japan), seamlessphoto"
GSI_URL = "https://cyberjapandata.gsi.go.jp/xyz/seamlessphoto/{z}/{x}/{y}.jpg"
ZOOM = 17
PATCH = 128
CLASSES = ("forest", "field", "town", "bare")
# Plekken (lat, lon) waar ModLab stukjes zoekt; per plek een blok tegels rond het punt. Alleen stukjes die aan de
# test van de klasse voldoen (groen genoeg, egaal genoeg, ...) komen in de bibliotheek.
SPOTS = {
    "forest": [(34.30, 136.00), (33.75, 133.60), (33.85, 135.80)],
    "field": [(35.95, 139.95), (38.30, 140.95), (36.30, 139.90)],
    "town": [(37.86, 138.96), (35.34, 139.49)],
    "bare": [(36.30, 139.90), (35.95, 139.95)],
}
GRID = 3          # 3x3 tegels per plek


def tile_xy(lat, lon, z=ZOOM):
    n = 2 ** z
    return int((lon + 180) / 360 * n), int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n)


def gsi_fetch(z, x, y):
    import requests
    r = requests.get(GSI_URL.format(z=z, x=x, y=y), timeout=20, headers={"User-Agent": "ModLab"})
    return r.content if r.status_code == 200 else None


def _hsv(rgb):
    """rgb float 0..1 (H,W,3) -> h (graden), s, v."""
    mx, mn = rgb.max(-1), rgb.min(-1)
    d = mx - mn + 1e-6
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    h = np.where(mx == r, ((g - b) / d) % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return h, np.where(mx > 0, (mx - mn) / (mx + 1e-6), 0), mx


def patch_ok(cls, p):
    """Is dit luchtfoto-stukje (float 0..1) een goed voorbeeld van de klasse?"""
    h, s, v = _hsv(p)
    lum = p.mean(-1)
    gy, gx = np.gradient(lum)
    edges = float((np.hypot(gx, gy) > 0.12).mean())
    green = float(((p[..., 1] > p[..., 0] + 0.02) & (p[..., 1] > p[..., 2] + 0.02)).mean())
    dark = float((lum < 0.08).mean())
    if dark > 0.05 or float(lum.mean()) > 0.85:
        return False
    if cls == "forest":
        return green > 0.65 and edges < 0.10
    if cls == "field":
        return 0.25 < green < 0.95 and edges < 0.03 and float(lum.std()) < 0.10
    if cls == "town":
        return green < 0.25 and edges > 0.10
    if cls == "bare":
        return green < 0.15 and edges < 0.03 and float(lum.std()) < 0.08
    return False


class Library:
    """Echte luchtfoto-stukjes per klasse, bewaard in dir/<klasse>.npz (uint8, N x PATCH x PATCH x 3)."""

    def __init__(self, folder: Path, fetch=gsi_fetch, spots=None):
        self.dir = Path(folder)
        self.fetch = fetch
        self.spots = spots or SPOTS
        self.p = {}

    def ready(self):
        return all((self.dir / f"{c}.npz").is_file() for c in CLASSES)

    def ensure(self, log=lambda m: None):
        from PIL import Image
        self.dir.mkdir(parents=True, exist_ok=True)
        for cls in CLASSES:
            f = self.dir / f"{cls}.npz"
            if f.is_file():
                continue
            keep = []
            for la, lo in self.spots[cls]:
                x0, y0 = tile_xy(la, lo)
                for dy in range(-(GRID // 2), GRID // 2 + 1):
                    for dx in range(-(GRID // 2), GRID // 2 + 1):
                        raw = self.fetch(ZOOM, x0 + dx, y0 + dy)
                        if not raw:
                            continue
                        a = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"))
                        for py in range(0, a.shape[0] - PATCH + 1, PATCH // 2):
                            for px in range(0, a.shape[1] - PATCH + 1, PATCH // 2):
                                p = a[py:py + PATCH, px:px + PATCH]
                                if patch_ok(cls, p.astype(np.float32) / 255):
                                    keep.append(p)
            log(f"{cls}: {len(keep)} stukjes")
            if not keep:
                raise RuntimeError(f"geen bruikbare luchtfoto-stukjes gevonden voor {cls}")
            np.savez_compressed(f, p=np.stack(keep))
        self.load()

    def load(self):
        for cls in CLASSES:
            self.p[cls] = np.load(self.dir / f"{cls}.npz")["p"].astype(np.float32) / 255


def classify(rgb):
    """Zachte gewichten per klasse (H,W) voor een getekende kaart (rgb float 0..1). Som = 1."""
    h, s, v = _hsv(rgb)

    def band(c, w):
        return np.clip(1 - np.abs((h - c + 180) % 360 - 180) / w, 0, 1)

    bluish = np.clip((rgb[..., 2] - rgb[..., 1] + 0.02) / 0.06, 0, 1)        # blauw >= groen: water, geen bos
    water = np.maximum(band(200, 60) * np.clip((s - 0.06) / 0.12, 0, 1), bluish * np.clip((s - 0.1) / 0.1, 0, 1))
    water *= np.clip((0.75 - v) / 0.15, 0, 1)
    snow = np.clip((v - 0.80) / 0.12, 0, 1) * np.clip((0.20 - s) / 0.15, 0, 1)
    field = band(65, 28) * np.clip((s - 0.30) / 0.2, 0, 1) * np.clip((v - 0.40) / 0.2, 0, 1)
    town = np.clip((0.22 - s) / 0.15, 0, 1) * np.clip((v - 0.45) / 0.2, 0, 1) * (1 - snow)
    bare = band(35, 25) * np.clip((s - 0.15) / 0.2, 0, 1)
    forest = np.clip(band(100, 55) * np.clip(s / 0.2, 0, 1), 0, 1)
    w = {"water": water, "snow": snow, "field": field * (1 - water), "town": town * (1 - water),
         "bare": bare * (1 - field), "forest": forest * (1 - field) * (1 - water)}
    tot = sum(w.values()) + 1e-6
    rest = np.clip(1 - tot, 0, 1)                       # onduidelijk: als bos (meeste van de kaart), behalve blauwig
    w["forest"] = w["forest"] + rest * (1 - bluish)
    w["water"] = w["water"] + rest * bluish
    tot = sum(w.values())
    return {k: x / tot for k, x in w.items()}


def lines(rgb, strength=1.0):
    """Masker (H,W 0..1) van dunne lijnen: wegen, rivieren, randen. Lichte/grijze lijnen die afwijken van de omgeving."""
    from scipy.ndimage import gaussian_filter
    lum = rgb.mean(-1)
    hp = lum - gaussian_filter(lum, 3)
    _, s, _ = _hsv(rgb)
    road = np.clip((np.abs(hp) - 0.04) / 0.08, 0, 1) * np.clip((0.35 - s) / 0.25, 0, 1)
    return np.clip(road * strength, 0, 1)


def _texture(patches, h, w, x0, y0, scale, seed):
    """Textuur (h,w,3) op globale coördinaten: stukjes op een raster met zachte overlap, keuze per rastercel vast
    (afhankelijk van celnummer), dus naadloos over tegels heen."""
    P = patches.shape[1]
    step = P * 3 // 4
    out = np.zeros((h, w, 3), np.float32)
    wsum = np.zeros((h, w, 1), np.float32)
    win1 = np.sin(np.linspace(0, np.pi, P)) + 1e-3
    win = (win1[:, None] * win1[None, :])[..., None].astype(np.float32)
    # globale pixelcoördinaten (in luchtfoto-pixels) van deze tegel
    gx0, gy0 = x0 * scale, y0 * scale
    gw, gh = w * scale, h * scale
    cx0, cy0 = int(gx0 // step) - 1, int(gy0 // step) - 1
    cx1, cy1 = int((gx0 + gw) // step) + 1, int((gy0 + gh) // step) + 1
    canvas_w, canvas_h = (cx1 - cx0 + 1) * step + P, (cy1 - cy0 + 1) * step + P
    can = np.zeros((canvas_h, canvas_w, 3), np.float32)
    cw = np.zeros((canvas_h, canvas_w, 1), np.float32)
    for cy in range(cy0, cy1 + 1):
        for cx in range(cx0, cx1 + 1):
            r = np.random.default_rng((seed, cx & 0xFFFFFFFF, cy & 0xFFFFFFFF))
            p = patches[r.integers(len(patches))]
            k = int(r.integers(4))
            p = np.rot90(p, k)
            if r.integers(2):
                p = p[:, ::-1]
            oy, ox = (cy - cy0) * step, (cx - cx0) * step
            can[oy:oy + P, ox:ox + P] += p * win
            cw[oy:oy + P, ox:ox + P] += win
    can /= np.maximum(cw, 1e-6)
    # stuk dat bij deze tegel hoort, terugschalen naar tegelpixels
    from PIL import Image
    sx, sy = gx0 - cx0 * step, gy0 - cy0 * step
    crop = can[int(sy):int(sy + gh), int(sx):int(sx + gw)]
    img = Image.fromarray((crop.clip(0, 1) * 255).astype(np.uint8)).resize((w, h), Image.LANCZOS)
    del out, wsum
    return np.asarray(img).astype(np.float32) / 255


def grade(rgb_img, k=1.0):
    """Kleurcorrectie richting echte satellietbeelden (PIL RGB -> PIL RGB): felle geelgroene velden gedempt, bos
    dieper groen, cyaan water donker blauwgroen, steden grijzer, lichte waas. Zelfde formule voor elke tegel."""
    from PIL import Image
    x = np.asarray(rgb_img).astype(np.float32) / 255.0
    h, sat, v = _hsv(x)

    def band(c, w):
        d = np.abs((h - c + 180.0) % 360.0 - 180.0)
        return np.clip(1.0 - d / w, 0.0, 1.0)

    lime = band(70, 30) * np.clip((sat - 0.25) / 0.35, 0, 1) * np.clip((v - 0.35) / 0.3, 0, 1)
    green = band(105, 40)
    cyan = band(190, 35) * np.clip((sat - 0.15) / 0.3, 0, 1)
    grey = np.clip((0.18 - sat) / 0.18, 0, 1) * np.clip((v - 0.55) / 0.3, 0, 1)
    out = x.copy()
    vv = v[..., None]
    out += (np.array([0.45, 0.48, 0.33]) * (0.55 + 0.6 * vv) - out) * (0.75 * k * lime)[..., None]
    out += (np.array([0.17, 0.27, 0.16]) * (0.6 + 0.9 * vv) - out) * (0.45 * k * green * (1 - lime))[..., None]
    out += (np.array([0.10, 0.20, 0.27]) * (0.7 + 0.6 * vv) - out) * (0.7 * k * cyan)[..., None]
    out += (np.array([0.62, 0.60, 0.56]) * (0.7 + 0.35 * vv) - out) * (0.4 * k * grey)[..., None]
    out = out * (1 - 0.06 * k) + np.array([0.55, 0.58, 0.62]) * (0.06 * k)
    return Image.fromarray((out.clip(0, 1) * 255 + 0.5).astype(np.uint8), "RGB")


# hoeveel echte fijne detail (boomkruinen, gewasrijen, daken) per klasse
DETAIL = {"forest": 1.4, "field": 1.2, "town": 1.2, "bare": 0.9}


def render(rgb_u8, x0, y0, lib: Library, scale=1.0, season="Summer", line_strength=1.0, detail=1.0):
    """Getekende kaarttegel (uint8 H,W,3) op globale positie (x0, y0) in kaartpixels -> satellietlook (uint8).
    Kleur en vorm komen van de gamekaart (met grade()), de fijne structuur uit echte luchtfoto's (alleen de hoge
    frequenties, zodat stukjes onderling niet als vlekken opvallen). scale = luchtfoto-pixels per kaartpixel."""
    from PIL import Image
    from scipy.ndimage import gaussian_filter
    rgb = rgb_u8.astype(np.float32) / 255
    h, w = rgb.shape[:2]
    wts = classify(rgb)
    base = np.asarray(grade(Image.fromarray(rgb_u8))).astype(np.float32) / 255
    sig = 2.0
    det = np.zeros((h, w), np.float32)
    detail = detail * min(1.0, 2.0 / max(scale, 1e-3))     # grof zoomniveau: minder fijne structuur
    for i, cls in enumerate(CLASSES):
        if float(wts[cls].max()) < 0.02:
            continue
        t = _texture(lib.p[cls], h, w, x0, y0, scale, seed=1000 + i).mean(-1)
        hp = t - gaussian_filter(t, sig)
        hp /= max(float(hp.std()), 1e-3)
        det += hp * DETAIL[cls] * wts[cls]
    # water: fijne golfjes
    rng = np.random.default_rng((7, int(x0) & 0xFFFF, int(y0) & 0xFFFF))
    rip = gaussian_filter(rng.standard_normal((h, w)).astype(np.float32), 0.8)
    det += rip / max(float(rip.std()), 1e-3) * 0.25 * wts["water"]
    # detail is relatief tot de helderheid (donker bos: kleine absolute verschillen)
    lum = base.mean(-1)
    out = base * (1 + (0.16 * detail) * det)[..., None]
    out += (0.02 * detail * det * (1 - lum))[..., None]
    if season == "Autumn":
        out *= 1 + (np.array([0.10, -0.03, -0.12], np.float32) * wts["forest"][..., None])
    m = lines(rgb, line_strength)[..., None]
    out = out * (1 - m) + base * m
    return (out.clip(0, 1) * 255 + 0.5).astype(np.uint8)
