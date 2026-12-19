"""GTA Kaart, GTA III: een eigen satellietlook voor Liberty City (stijlen 'liberty-city' en 'liberty-city-kleur').

Waarom een eigen look: de gewone satellietstijl (satmap) is gemaakt voor groen land met bos en velden (FH6, San
Andreas). Liberty City is een koele, grijze stad naar het voorbeeld van New York: drie eilanden (Portland, Staunton
Island, Shoreside Vale), donker grijsblauw water, dichte daken, havens en industrie, een paar parken en een luchthaven.
Met de gewone herkenning wordt donkergrijze stad 'bos' en wordt zwart water (de klassieke radarkleuren) land.

Daarom hier:
  - classify(): eigen herkenning op de getekende kaart (drager): water (blauw, grijsblauw of bijna zwart), park
    (groen), zand, industrie/haven (bruin, roest, oker), verhard (heel lichtgrijs: landingsbanen, platforms, pleinen)
    en stad (de rest, grijs).
  - per klasse een koel kleurpalet (PALETTE) en een procedurele textuur op GLOBALE wereldcoördinaten: daken met
    schaduw (stad), grote loodsen met golfplaat en roest (industrie), boomkruinen en gazons (park), betonplaten
    (verhard), golfjes en lichter water langs de kust. Naadloos over de stukken van gta_map.render_all, omdat alles van
    de globale positie afhangt en de filters kleiner zijn dan de rand (gta_map.PAD).
  - wegen uit de getekende kaart (satmap.lines) worden asfalt.
  - met 'structuur' > 0 en de luchtfoto-bibliotheek van satmap komt er nog fijne echte structuur bij (zelfde bron en
    bronvermelding als de andere stijlen).

Schaal: de radar en de kaart van GTA III beslaan ongeveer 4 x 4 km (wereldcoördinaten -2000..2000, zoals in het
origineel). o['side'] = de grootste zijde van de kaart-texture in pixels (zet gta_map erin); zo hebben daken in een
kaart van 2048 en van 8192 pixels dezelfde grootte in meters. Kleiner dan een paar pixels -> alleen de gemiddelde kleur.

Alleen numpy/scipy en satmap: geen fastapi, zodat dit los te testen is (tests/test_gta_map_gta3.py).
Nog niet in de game getest.
"""
from __future__ import annotations

import numpy as np

from plugins import satmap as S

GAME = "gta3"
WORLD = 4000.0          # meter die de kaart-texture beslaat (breedte en hoogte)
DEFAULT_SIDE = 4096

# zelfde schuiven als de gewone stijlen (gta_map.LIMITS); photo = fijne luchtfoto-structuur bovenop de eigen textuur
PRESETS = {
    "liberty-city": {"photo": 0.6, "grade": 1.0, "lines": 1.0, "water": 0.7, "variation": 0.5, "saturation": 0.9,
                     "contrast": 1.05, "brightness": 1.0},
    "liberty-city-kleur": {"photo": 0.0, "grade": 1.0, "lines": 1.0, "water": 0.7, "variation": 0.5,
                           "saturation": 0.9, "contrast": 1.05, "brightness": 1.0},
}

# koel en wat somber: grijze daken, donker grijsblauw water, gedempt groen
PALETTE = {
    "water": (0.075, 0.105, 0.135),
    "shore": (0.13, 0.165, 0.185),
    "asphalt": (0.215, 0.225, 0.24),
    "trees": (0.15, 0.205, 0.145),
    "lawn": (0.29, 0.345, 0.225),
    "sand": (0.55, 0.525, 0.46),
    "concrete": (0.50, 0.505, 0.505),
}
# daken van de stad: (kleur, kans); bewust weinig contrast, zoals op echte luchtfoto's van New York
ROOFS = (((0.38, 0.39, 0.41), 0.45), ((0.29, 0.30, 0.32), 0.22), ((0.48, 0.485, 0.48), 0.13),
         ((0.40, 0.355, 0.33), 0.14), ((0.60, 0.61, 0.62), 0.04), ((0.33, 0.40, 0.38), 0.02))
# loodsen in haven en industrie
SHEDS = (((0.46, 0.48, 0.50), 0.35), ((0.43, 0.35, 0.29), 0.20), ((0.52, 0.515, 0.50), 0.25),
         ((0.31, 0.315, 0.32), 0.20))
# containers op de kades
BOXES = (((0.42, 0.29, 0.25), 0.3), ((0.27, 0.33, 0.40), 0.25), ((0.52, 0.52, 0.51), 0.2), ((0.32, 0.37, 0.32), 0.1),
         ((0.50, 0.44, 0.31), 0.15))
# bouwblokken: blok (b x h meter), straatbreedte, gebouwen per blok (kolommen, rijen), hoogste gebouw (m)
CITY = {"bw": 78.0, "bh": 58.0, "street": 11.0, "cols": (2, 6), "rows": (1, 4), "hmax": 55.0, "seed": 11,
        "mean": (0.31, 0.315, 0.325)}
# woonwijken (Shoreside Vale, delen van Portland): kleine huizen met tuinen en bomen
SUBURB = {"bw": 96.0, "bh": 64.0, "street": 9.0, "cols": (4, 7), "rows": (2, 2), "hmax": 9.0, "seed": 17,
          "garden": 3.5, "mean": (0.25, 0.28, 0.24)}
PORT = {"bw": 130.0, "bh": 92.0, "street": 15.0, "cols": (1, 3), "rows": (1, 2), "hmax": 12.0, "seed": 23,
        "mean": (0.40, 0.39, 0.38)}
CLASSES = ("water", "park", "sand", "industry", "paved", "town")


# ------------------------------------------------------------------ hulpjes
def _ramp(x, a, b):
    """0 onder a, 1 boven b, lineair ertussen (a > b mag: dan dalend)."""
    return np.clip((x - a) / (b - a), 0, 1)


def _band(h, c, w):
    """1 rond tint c (graden), naar 0 op w graden afstand; met een vlak stuk in het midden."""
    return np.clip(1.5 * (1 - np.abs((h - c + 180) % 360 - 180) / w), 0, 1)


def _hash(ix, iy, seed):
    """Vast willekeurig getal 0..1 per geheel roosterpunt (ix, iy) en seed."""
    n = (np.asarray(ix).astype(np.int64).astype(np.uint32) * np.uint32(374761393)
         + np.asarray(iy).astype(np.int64).astype(np.uint32) * np.uint32(668265263)
         + np.uint32((seed * 2246822519) & 0xFFFFFFFF))
    n = (n ^ (n >> np.uint32(13))) * np.uint32(1274126177)
    n = n ^ (n >> np.uint32(16))
    return (n & np.uint32(0xFFFFFF)).astype(np.float32) / np.float32(0xFFFFFF)


def _noise(mx, my, cell, seed):
    """Vloeiende ruis 0..1 op wereldcoördinaten (meter); mx (1,W), my (H,1)."""
    gx, gy = mx / cell, my / cell
    ix, iy = np.floor(gx), np.floor(gy)
    fx, fy = (gx - ix).astype(np.float32), (gy - iy).astype(np.float32)
    sx, sy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = _hash(ix, iy, seed), _hash(ix + 1, iy, seed)
    c, d = _hash(ix, iy + 1, seed), _hash(ix + 1, iy + 1, seed)
    return (a * (1 - sx) + b * sx) * (1 - sy) + (c * (1 - sx) + d * sx) * sy


def _pick(u, table):
    """Kleur per pixel uit (kleur, kans)-tabel met u (H,W) in 0..1 -> (H,W,3)."""
    cols = np.array([c for c, _ in table], np.float32)
    edges = np.cumsum([p for _, p in table])
    idx = np.minimum(np.searchsorted(edges / edges[-1], u), len(table) - 1)
    return cols[idx]


def _fade(cell_m, mpp):
    """Hoeveel van een procedurele textuur met cellen van cell_m meter zichtbaar is bij mpp meter per pixel."""
    return float(np.clip((cell_m / mpp - 1.2) / 2.5, 0, 1))


def coords(x0, y0, h, w, side, zoom=1.0):
    """Wereldcoördinaten in meter (mx (1,W), my (H,1)) en meter per beeldpixel voor een stuk op (x0, y0)."""
    mpp = WORLD / float(side or DEFAULT_SIDE) * zoom
    mx = ((x0 + np.arange(w, dtype=np.float64)) * mpp)[None, :]
    my = ((y0 + np.arange(h, dtype=np.float64)) * mpp)[:, None]
    return mx, my, mpp


# ------------------------------------------------------------------ herkenning
def classify(rgb):
    """Zachte gewichten (H,W) per klasse voor een getekende Liberty City-kaart (rgb float 0..1). Som = 1."""
    from scipy.ndimage import gaussian_filter
    h, s, v = S._hsv(rgb)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    blue = _band(h, 212, 52) * np.maximum(_ramp(s, 0.15, 0.30), _ramp(s, 0.08, 0.16) * _ramp(v, 0.45, 0.30))
    bluish = _ramp(b - np.maximum(r, g), 0.01, 0.07) * _ramp(s, 0.15, 0.25)
    dark = _ramp(v, 0.16, 0.09)
    # bijna zwart is water (klassieke radarkleuren), maar alleen als vlak: een dunne zwarte weg niet
    dark_area = dark * np.clip(gaussian_filter(dark, 3.0) * 1.6 - 0.3, 0, 1)
    # blauw pas vanaf wat helderheid: bij bijna zwart zegt de tint niets (dat telt alleen als vlak, hierboven)
    water = np.maximum(np.maximum(blue, bluish) * _ramp(v, 0.08, 0.16), dark_area) * _ramp(v, 0.80, 0.68)
    park = _band(h, 108, 52) * _ramp(s, 0.12, 0.24)
    sand = _band(h, 46, 16) * _ramp(s, 0.22, 0.36) * _ramp(v, 0.48, 0.62)
    industry = _band(h, 24, 26) * _ramp(s, 0.10, 0.20) * _ramp(v, 0.80, 0.68) * (1 - sand)
    grey = _ramp(s, 0.22, 0.12)
    light = _ramp(v, 0.70, 0.82)
    w = {"water": water, "park": park * (1 - water), "sand": sand * (1 - water) * (1 - park),
         "industry": industry * (1 - water) * (1 - park), "paved": grey * light * (1 - water),
         "town": grey * (1 - light) * (1 - water)}
    tot = sum(w.values())
    w["town"] = w["town"] + np.clip(1 - tot, 0, 1)        # onduidelijk = stad (het meeste van Liberty City)
    tot = sum(w.values()) + 1e-6
    return {k: (gaussian_filter(x / tot, 0.6)) for k, x in w.items()}


# ------------------------------------------------------------------ texturen (float H,W,3)
def _buildings(mx, my, P):
    """Bouwblokken met straten ertussen, elk blok in een eigen aantal kolommen en rijen gebouwen (vast per blok).
    -> dict: id (ix, iy) per gebouw, hoogte 0..1 (0 = straat), straat (bool), afstand tot de stoeprand (m),
    positie in het gebouw (u, v 0..1). Alles een functie van de wereldpositie: ook op verschoven punten te vragen
    (voor schaduw)."""
    bw, bh, st, sd = P["bw"], P["bh"], P["street"], P["seed"]
    fx, fy = mx / bw, my / bh
    bx, by = np.floor(fx), np.floor(fy)
    u, v = (fx - bx) * bw, (fy - by) * bh                     # meter in het blok
    edge = np.minimum(np.minimum(u, bw - u) - st / 2, np.minimum(v, bh - v) - st / 2)
    street = edge < 0
    iu = np.clip((u - st / 2) / (bw - st), 0, 0.9999)
    iv = np.clip((v - st / 2) / (bh - st), 0, 0.9999)
    c0, c1 = P["cols"]
    r0, r1 = P["rows"]
    nc = c0 + np.floor(_hash(bx, by, sd + 1) * (c1 - c0 + 1))
    nr = r0 + np.floor(_hash(bx, by, sd + 2) * (r1 - r0 + 1))
    cx, cy = np.floor(iu * nc), np.floor(iv * nr)
    ix, iy = bx * 8 + cx, by * 8 + cy
    district = _noise(mx, my, 340.0, sd + 3)
    hgt = (0.2 + 0.8 * _hash(ix, iy, sd + 4) ** 2) * (0.35 + 0.65 * district)
    hgt = np.where(street, 0.0, hgt).astype(np.float32)
    return {"ix": ix, "iy": iy, "h": hgt, "street": street, "edge": edge.astype(np.float32),
            "u": (iu * nc - cx).astype(np.float32), "v": (iv * nr - cy).astype(np.float32),
            "cw": (bw - st) / nc, "ch": (bh - st) / nr}


def _shadow(mx, my, P, b):
    """Slagschaduw van hogere gebouwen (zon uit het noordwesten, ~45 graden): 0..1."""
    hm = P["hmax"]
    sh = np.zeros(b["h"].shape, np.float32)
    for d in (0.08, 0.2, 0.38, 0.62, 0.9):
        dm = d * hm
        o = _buildings(mx - dm * 0.7, my - dm * 0.7, P)["h"]
        sh = np.maximum(sh, np.clip(((o - b["h"]) * hm - dm) / 4.0, 0, 1))
    return sh


def _blockwork(mx, my, mpp, P, table, ribs=0.0, yards=0.0):
    """Daken, straten met stoep en slagschaduw voor een bouwbloktype; ver weg (grote pixels) alleen de gemiddelde
    kleur."""
    b = _buildings(mx, my, P)
    k = b["ix"], b["iy"]
    col = _pick(_hash(*k, P["seed"] + 5), table) * (0.93 + 0.14 * _hash(*k, P["seed"] + 6))[..., None]
    col = col * (0.96 + 0.1 * b["h"])[..., None]                         # hoge daken vangen meer licht
    # dakrand: smal lichter randje, naad tussen gebouwen donker
    du = np.minimum(b["u"], 1 - b["u"]) * b["cw"]
    dv = np.minimum(b["v"], 1 - b["v"]) * b["ch"]
    rim = np.minimum(du, dv)
    col = col * np.where(rim < 0.5, 0.78, np.where(rim < 1.4, 1.06, 1.0))[..., None]
    if P.get("garden"):
        # huis in het midden van zijn perceel, tuin (gras en bomen) eromheen
        garden = rim < P["garden"]
        col = np.where(garden[..., None], park(mx, my, mpp, P["seed"] + 10) * 1.05, col)
        b["h"] = np.where(garden, 0.0, b["h"])
    if ribs:
        col = col * (1 + ribs * np.sin(mx * (2 * np.pi / 2.2)).astype(np.float32) * _fade(2.2, mpp))[..., None]
    if yards:
        # open kades met rijen containers (sommige 'gebouwen' zijn een kade)
        yard = (_hash(*k, P["seed"] + 7) < yards) & ~b["street"]
        gx, gy = np.floor(mx / 13.0), np.floor(my / 3.0)
        box = _pick(_hash(gx, gy, P["seed"] + 8), BOXES)
        filled = (_hash(gx, gy, P["seed"] + 9) < 0.65) & (np.mod(my, 3.0) > 0.4) & (np.mod(mx, 13.0) > 0.6)
        ground = np.array(PALETTE["concrete"], np.float32) * 0.9
        yc = np.where(filled[..., None], box, ground)
        col = np.where(yard[..., None], yc, col)
        b["h"] = np.where(yard, 0.0, b["h"])
    asphalt = np.array(PALETTE["asphalt"], np.float32)
    walk = np.array(PALETTE["concrete"], np.float32) * 0.8
    road = np.where((b["edge"] > -2.2)[..., None], walk, asphalt)
    col = np.where(b["street"][..., None], road, col)
    col = col * (1 - 0.6 * _shadow(mx, my, P, b))[..., None]
    # gemiddelde kleur (vast, niet per stuk berekend: anders naden) voor als gebouwen kleiner zijn dan een pixel
    mean = np.array(P["mean"], np.float32)
    return mean + (col - mean) * _fade((P["bw"] - P["street"]) / P["cols"][1], mpp)


def town(mx, my, mpp):
    """Stad: meestal dichte bouwblokken (daken in grijs, teer, beton en baksteen, slagschaduw van hogere gebouwen),
    hier en daar een woonwijk met tuinen. Welke wijk waar komt, hangt alleen van de wereldpositie af."""
    dense = _blockwork(mx, my, mpp, CITY, ROOFS)
    sub = _ramp(_noise(mx, my, 650.0, 71), 0.60, 0.70)
    if float(sub.max()) <= 0:
        return dense
    return dense * (1 - sub[..., None]) + _blockwork(mx, my, mpp, SUBURB, ROOFS) * sub[..., None]


def industry(mx, my, mpp):
    """Havens en industrie: grote lage loodsen (golfplaat, roest, beton) en kades met containers."""
    return _blockwork(mx, my, mpp, PORT, SHEDS, ribs=0.04, yards=0.3)


def park(mx, my, mpp, seed=31):
    """Parken: donkere boomkruinen met lichtere gazons ertussen."""
    crown = 0.6 * _noise(mx, my, 4.0, seed) + 0.4 * _noise(mx, my, 11.0, seed + 1)
    lawn = _ramp(_noise(mx, my, 38.0, seed + 2), 0.55, 0.7)
    t, l = np.array(PALETTE["trees"], np.float32), np.array(PALETTE["lawn"], np.float32)
    col = t * (0.75 + 0.5 * crown * _fade(4.0, mpp) + 0.25 * (1 - _fade(4.0, mpp)))[..., None]
    return col * (1 - lawn[..., None]) + l * lawn[..., None] * (0.95 + 0.1 * _noise(mx, my, 6.0, seed + 3))[..., None]


def paved(mx, my, mpp, seed=41):
    """Verhard (landingsbanen, platforms, pleinen): beton met naden en vlekken."""
    c = np.array(PALETTE["concrete"], np.float32)
    joint = ((np.mod(mx, 7.5) < 0.5) | (np.mod(my, 7.5) < 0.5)).astype(np.float32) * _fade(7.5, mpp)
    stain = _noise(mx, my, 22.0, seed) - 0.5
    return c * (1 + 0.10 * stain - 0.10 * joint)[..., None]


def sand(mx, my, mpp, seed=51):
    c = np.array(PALETTE["sand"], np.float32)
    return c * (1 + 0.08 * (_noise(mx, my, 3.0, seed) - 0.5) * _fade(3.0, mpp))[..., None]


def water(mx, my, mpp, shore, seed=61):
    """Donker grijsblauw water, lichter langs de kust, met zachte vlekken en (dichtbij) golfjes."""
    deep, near = np.array(PALETTE["water"], np.float32), np.array(PALETTE["shore"], np.float32)
    col = deep + (near - deep) * shore[..., None]
    big = _noise(mx, my, 260.0, seed) - 0.5
    rip = (_noise(mx, my, 3.0, seed + 1) - 0.5) * _fade(3.0, mpp)
    return col * (1 + 0.12 * big + 0.06 * rip)[..., None]


# ------------------------------------------------------------------ de look
def look(rgb, x0, y0, lib, o, scale=1.0, zoom=1.0):
    """Eén stuk kaart (uint8 H,W,3) op globale positie (x0, y0) in kaartpixels -> Liberty City-satellietlook (uint8).
    Zelfde aanroep als gta_map.look; lib mag None zijn (dan geen luchtfoto-structuur)."""
    from scipy.ndimage import gaussian_filter
    src = rgb.astype(np.float32) / 255
    hh, ww = src.shape[:2]
    mx, my, mpp = coords(x0, y0, hh, ww, o.get("side"), zoom)
    wts = classify(src)
    lum = src.mean(-1)
    landish = 1 - wts["water"]
    # kustzone van ~25 m; sigma begrensd zodat het filter binnen de rand van een stuk blijft (gta_map.PAD)
    shore = np.clip(gaussian_filter(landish, float(np.clip(12.0 / mpp, 0.8, 8.0)), truncate=3.0) * 2.2, 0, 1)
    wk = 1.35 - 0.6 * o["water"]
    make = {"water": lambda: water(mx, my, mpp, shore) * wk, "park": lambda: park(mx, my, mpp),
            "sand": lambda: sand(mx, my, mpp), "industry": lambda: industry(mx, my, mpp),
            "paved": lambda: paved(mx, my, mpp), "town": lambda: town(mx, my, mpp)}
    new = np.zeros((hh, ww, 3), np.float32)
    for c in CLASSES:                       # alleen wat in dit stuk voorkomt (stad en haven kosten de meeste tijd)
        if float(wts[c].max()) > 0.002:
            new += make[c]() * wts[c][..., None]
    new = gaussian_filter(new, (0.55, 0.55, 0), truncate=3.0)      # wat zachter, zoals een echte luchtfoto
    # reliëf en schaduw die de getekende kaart zelf heeft (heuvels van Shoreside Vale): fijne helderheidsverschillen
    relief = lum - gaussian_filter(lum, 6.0, truncate=3.0)
    new = new * (1 + 0.6 * relief * landish)[..., None]
    if o["variation"] > 0:
        land = landish * o["variation"]
        var = _noise(mx, my, 420.0, 3) + 0.5 * _noise(mx, my, 140.0, 4) - 0.75
        new = new * (1 + 0.10 * var * land)[..., None]
        new = new * (1 + (var * land)[..., None] * np.array([0.03, 0.0, -0.025], np.float32))
    if o["photo"] > 0 and lib is not None and getattr(lib, "p", None):
        det = np.zeros((hh, ww), np.float32)
        for i, (cls, ws) in enumerate((("town", wts["town"] + wts["industry"]), ("forest", wts["park"]),
                                       ("bare", wts["paved"] + wts["sand"]))):
            if cls not in lib.p or float(ws.max()) < 0.02:
                continue
            t = S._texture(lib.p[cls], hh, ww, x0, y0, scale, seed=2000 + i).mean(-1)
            hp = t - gaussian_filter(t, 2.0)
            det += hp / max(float(hp.std()), 1e-3) * ws
        new = new * (1 + 0.07 * o["photo"] * det)[..., None]
    # wegen: asfalt, iets lichter of donkerder zoals op de getekende kaart. Brede lichte wegen (op een grote
    # kaart-texture) ziet satmap.lines niet: lichte, smalle stroken (smaller dan ~30 m) zijn ook weg, grote lichte
    # vlakken (landingsbanen, pleinen) niet. Venster begrensd zodat het binnen de rand van een stuk blijft.
    from scipy.ndimage import grey_opening
    _, sat, val = S._hsv(src)
    light = _ramp(val, 0.62, 0.78) * _ramp(sat, 0.22, 0.12)
    k = int(np.clip(30.0 / mpp, 3, 41)) | 1
    wide = np.clip(light - grey_opening(light, size=(k, k)), 0, 1)
    m = (np.maximum(S.lines(src, 1.0), wide) * o["lines"] * landish ** 2).clip(0, 1)[..., None]
    road = np.array(PALETTE["asphalt"], np.float32) * (0.85 + 0.35 * lum)[..., None]
    new = new * (1 - m) + road * m
    out = src + (new - src) * o["grade"]
    if o["saturation"] != 1:
        g = (out * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
        out = g + (out - g) * o["saturation"]
    if o["contrast"] != 1:
        out = (out - 0.5) * o["contrast"] + 0.5
    if o["brightness"] != 1:
        out = out * o["brightness"]
    return (out.clip(0, 1) * 255 + 0.5).astype(np.uint8)
