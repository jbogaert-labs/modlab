"""GTA Kaart, Vice City: een satellietlook die op Miami lijkt (voor gta_map, game-sleutel 'vc').

De gewone satellietlook (satmap) is gemaakt voor groen land met bos en akkers, met fijne structuur uit Japanse
luchtfoto's, en maakt water donker blauwgroen. Vice City is Miami: turquoise ondiep water met zandbanken, witte
stranden, palmen, pastelkleurige art-deco daken, golfbanen en moerasland. Deze module geeft daarom een eigen look:
  1. classify(): per pixel zacht gewicht voor water, zand, groen (palmen, parken, moeras), gazon (golfbanen) en stad,
     afgestemd op de kleuren van een getekende Vice City-kaart (licht turquoise water telt mee als water, wit en
     zandkleur worden strand, geen sneeuw);
  2. prepare(): één keer per kaart een grof overzicht met de afstand tot de kust (water -> land en land -> water) in
     meters; daarmee wordt water vlak bij de kust licht turquoise en verder weg diepblauw, en zand vlak bij het water
     wit strand. Het overzicht ligt op globale kaartcoördinaten, dus stukken die naast elkaar liggen sluiten aan;
  3. look(): kleuren uit een Miami-palet met procedurele structuur (zandbanken, golfjes, korrel, boomkruinen, daken in
     pastel met straten en hier en daar een zwembad), alles op globale coördinaten (naadloos). Met 'structuur' > 0
     komt er ook fijne structuur uit de luchtfoto-bibliotheek van satmap bij (alleen helderheid, geen kleur).
Schaal: de radar van Vice City beslaat 8 x 8 tegels van 500 eenheden (radar00 t/m radar63, -2000..2000), ongeveer
4 km; WORLD_M zet kaartpixels om naar meters. Aangenomen is dat de kaart-texture van de drager die hele wereld toont.

Koppeling met gta_map (kleine haken): PRESETS komen bij gta_map.PRESETS (met 'for_game' en 'palette'), gta_map.look()
geeft een stijl met palette 'vc' door aan look() hier, en render_all() / het voorbeeld roepen prepare() aan.
Nog niet in de game getest.
"""
from __future__ import annotations

import hashlib
import threading

import numpy as np

from plugins import satmap as S

WORLD_M = 4000.0        # breedte van de wereld op de Vice City-kaart in meters (zie boven)
COARSE = 1024           # grof overzicht voor de afstand tot de kust
PALETTE = "vc"

# Zelfde schuiven als de andere stijlen (gta_map.LIMITS); 'water' = hoe sterk ondiep/diep water ingekleurd wordt,
# 'photo' = fijne luchtfoto-structuur bovenop de procedurele structuur.
PRESETS = {
    "vice-satelliet": {"for_game": "vc", "palette": PALETTE, "photo": 0.0, "grade": 1.0, "lines": 0.8, "water": 1.0,
                       "variation": 0.5, "saturation": 1.0, "contrast": 1.0, "brightness": 1.0},
    "vice-satelliet-foto": {"for_game": "vc", "palette": PALETTE, "photo": 0.7, "grade": 1.0, "lines": 0.8,
                            "water": 1.0, "variation": 0.5, "saturation": 1.0, "contrast": 1.0, "brightness": 1.0},
}

# kleuren (sRGB 0..1)
WATER_RAMP = (            # afstand tot het land (m) -> kleur: zand door ondiep water, turquoise, diepblauw
    (0, (0.72, 0.86, 0.80)), (15, (0.50, 0.83, 0.79)), (70, (0.24, 0.70, 0.72)), (250, (0.11, 0.53, 0.63)),
    (600, (0.06, 0.37, 0.53)), (1400, (0.03, 0.22, 0.40)))
SAND = np.array([0.87, 0.80, 0.64], np.float32)
BEACH = np.array([0.95, 0.92, 0.84], np.float32)
WET_SAND = np.array([0.78, 0.74, 0.64], np.float32)
PALM = np.array([0.22, 0.37, 0.18], np.float32)
SWAMP = np.array([0.29, 0.34, 0.21], np.float32)
SWAMP_WATER = np.array([0.17, 0.29, 0.28], np.float32)
LAWN = np.array([0.45, 0.65, 0.31], np.float32)
STREET = np.array([0.56, 0.55, 0.53], np.float32)
ASPHALT = np.array([0.38, 0.38, 0.40], np.float32)
POOL = np.array([0.35, 0.80, 0.88], np.float32)
ROOFS = np.array([      # pastel art-deco, met genoeg wit, grijs en terracotta om geloofwaardig te blijven
    (0.94, 0.79, 0.79), (0.79, 0.91, 0.85), (0.96, 0.86, 0.71), (0.93, 0.92, 0.89), (0.93, 0.92, 0.89),
    (0.77, 0.85, 0.93), (0.94, 0.91, 0.71), (0.81, 0.78, 0.87), (0.70, 0.69, 0.67), (0.78, 0.56, 0.46)], np.float32)

_cache: dict = {}
_lock = threading.Lock()


# ---------------------------------------------------------------------- ruis op globale coördinaten
def _hash(ix, iy, seed):
    """Vast willekeurig getal (0..1) per roosterpunt."""
    n = ix.astype(np.uint32) * np.uint32(2654435761) + iy.astype(np.uint32) * np.uint32(2246822519) \
        + np.uint32((seed * 3266489917) & 0xFFFFFFFF)
    n = (n ^ (n >> np.uint32(15))) * np.uint32(2246822519)
    n = (n ^ (n >> np.uint32(13))) * np.uint32(3266489917)
    n = n ^ (n >> np.uint32(16))
    return (n & np.uint32(0xFFFFFF)).astype(np.float32) / float(0xFFFFFF)


def _axes(h, w, x0, y0, zoom):
    """Globale kaartcoördinaten (kaartpixels, midden van elke pixel) van de kolommen en rijen van dit stuk."""
    gx = (x0 + np.arange(w, dtype=np.float64) + 0.5) * zoom
    gy = (y0 + np.arange(h, dtype=np.float64) + 0.5) * zoom
    return gx, gy


def noise(gx, gy, cell_x, cell_y, seed, zoom=1.0):
    """Waardenruis (-1..1, H,W) met cellen van cell_x x cell_y kaartpixels. Cellen kleiner dan een paar pixels van
    dit beeld vervagen naar 0 (anders flikkert het in een verkleind overzicht)."""
    fx_, fy_ = gx / cell_x, gy / cell_y
    ix, iy = np.floor(fx_).astype(np.int64), np.floor(fy_).astype(np.int64)
    fx, fy = (fx_ - ix).astype(np.float32), (fy_ - iy).astype(np.float32)
    sx, sy = (fx * fx * (3 - 2 * fx))[None, :], (fy * fy * (3 - 2 * fy))[:, None]
    a = _hash(ix[None, :], iy[:, None], seed)
    b = _hash(ix[None, :] + 1, iy[:, None], seed)
    c = _hash(ix[None, :], iy[:, None] + 1, seed)
    d = _hash(ix[None, :] + 1, iy[:, None] + 1, seed)
    v = (a * (1 - sx) + b * sx) * (1 - sy) + (c * (1 - sx) + d * sx) * sy
    fade = float(np.clip(min(cell_x, cell_y) / max(zoom, 1e-6) / 2 - 0.5, 0, 1))
    return (v * 2 - 1) * fade


def fbm(gx, gy, cell, seed, zoom=1.0, octaves=3, stretch=1.0):
    out, amp, tot = 0.0, 1.0, 0.0
    for k in range(octaves):
        c = cell / (2 ** k)
        out = out + amp * noise(gx, gy, c * stretch, c, seed + 31 * k, zoom)
        tot += amp
        amp *= 0.5
    return out / tot


def _ramp(d, stops):
    """Kleur (H,W,3) uit een reeks (waarde, kleur)-stops, lineair ertussen."""
    xs = np.array([s[0] for s in stops], np.float32)
    cs = np.array([s[1] for s in stops], np.float32)
    return np.stack([np.interp(d, xs, cs[:, k]) for k in range(3)], -1).astype(np.float32)


def _smooth(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------------- klassen
def classify(rgb):
    """Zachte gewichten (H,W) voor een getekende Vice City-kaart (rgb float 0..1): water, sand, green, lawn, town.
    Som = 1. Anders dan satmap.classify: licht turquoise is water, wit is strand (geen sneeuw), onduidelijk is stad."""
    h, s, v = S._hsv(rgb)

    def plateau(c, full, zero):
        d = np.abs((h - c + 180) % 360 - 180)
        return np.clip((zero - d) / (zero - full), 0, 1)

    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    water = plateau(205, 40, 60) * np.clip((s - 0.10) / 0.10, 0, 1)
    water = np.maximum(water, np.clip((b - np.maximum(r, g) + 0.01) / 0.05, 0, 1) * np.clip((s - 0.12) / 0.1, 0, 1))
    green = plateau(110, 40, 60) * np.clip((s - 0.12) / 0.10, 0, 1) * (1 - water)
    lawn = green * np.clip((v - 0.55) / 0.12, 0, 1) * np.clip((s - 0.35) / 0.12, 0, 1)
    green = green - lawn
    white = np.clip((v - 0.82) / 0.08, 0, 1) * np.clip((0.14 - s) / 0.08, 0, 1)
    sand = plateau(40, 18, 32) * np.clip((s - 0.12) / 0.08, 0, 1) * np.clip((v - 0.45) / 0.15, 0, 1)
    sand = np.maximum(sand, white) * (1 - water) * (1 - green - lawn)
    town = np.clip(1 - water - green - lawn - sand, 0, 1)
    w = {"water": water, "sand": sand, "green": green, "lawn": lawn, "town": town}
    tot = sum(w.values()) + 1e-6
    return {k: x / tot for k, x in w.items()}


# ---------------------------------------------------------------------- afstand tot de kust (hele kaart)
def _context(coarse, full_h, full_w):
    """Grof overzicht (uint8 h,w,3) van een kaart van full_h x full_w -> afstanden in meters (float32, grof raster)."""
    from scipy.ndimage import distance_transform_edt
    ch, cw = coarse.shape[:2]
    sea = classify(coarse.astype(np.float32) / 255)["water"] > 0.5
    m_per_cell = WORLD_M / max(full_w, full_h) * max(full_w / cw, full_h / ch)
    far = np.float32(10 * WORLD_M)
    to_land = distance_transform_edt(sea).astype(np.float32) * m_per_cell if (sea.any() and not sea.all()) else \
        np.full((ch, cw), far if sea.all() else 0, np.float32)
    to_sea = distance_transform_edt(~sea).astype(np.float32) * m_per_cell if (sea.any() and not sea.all()) else \
        np.full((ch, cw), 0 if sea.all() else far, np.float32)
    return {"H": int(full_h), "W": int(full_w), "sx": full_w / cw, "sy": full_h / ch, "to_land": to_land,
            "to_sea": to_sea}


def prepare(src, o):
    """Voor gta_map.render_all en het voorbeeld: stijl o + het overzicht van de hele kaart src (H,W,>=3; mag een
    memmap zijn). Stijlen zonder palette 'vc' komen ongewijzigd terug. Gecachet per kaart."""
    if not o or o.get("palette") != PALETTE:
        return o
    h, w = src.shape[:2]
    st = max(1, -(-max(h, w) // COARSE))
    coarse = np.ascontiguousarray(src[::st, ::st, :3])
    key = (h, w, hashlib.sha1(coarse.tobytes()).hexdigest())
    with _lock:
        ctx = _cache.get(key)
    if ctx is None:
        ctx = _context(coarse, h, w)
        with _lock:
            if len(_cache) >= 4:
                _cache.pop(next(iter(_cache)))
            _cache[key] = ctx
    return {**o, "_vc": ctx}


def _sample(field, gx, gy, sx, sy):
    from scipy.ndimage import map_coordinates
    cx = (gx / sx - 0.5).astype(np.float32)
    cy = (gy / sy - 0.5).astype(np.float32)
    yy, xx = np.broadcast_arrays(cy[:, None], cx[None, :])
    return map_coordinates(field, [yy, xx], order=1, mode="nearest").astype(np.float32)


def gsi_scale(full_w, full_h):
    """Luchtfoto-pixels (~1 m) per kaartpixel, afgerond op 0.5, 1, 2 of 4 (stukken sluiten dan exact aan)."""
    want = WORLD_M / max(full_w, full_h, 1)
    return float(min((0.5, 1.0, 2.0, 4.0), key=lambda c: abs(np.log2(c / want))))


# ---------------------------------------------------------------------- daken
def roofs(gx, gy, cell, zoom):
    """Stad van bovenaf (H,W,3): kavels met pastelkleurige daken, straten tussen de blokken, bomen en zwembaden.
    cell = grootte van een kavel in kaartpixels. Te klein om te zien -> de gemiddelde kleur."""
    fx_, fy_ = gx / cell, gy / cell
    ix, iy = np.floor(fx_).astype(np.int64), np.floor(fy_).astype(np.int64)
    fx, fy = (fx_ - ix).astype(np.float32)[None, :], (fy_ - iy).astype(np.float32)[:, None]
    I, J = ix[None, :], iy[:, None]
    pick = _hash(I, J, 11)
    col = ROOFS[np.minimum((pick * len(ROOFS)).astype(np.int64), len(ROOFS) - 1)]
    col = col * (0.92 + 0.16 * _hash(I, J, 12))[..., None]
    col = col * 0.8 + STREET * 0.2                           # van boven gezien: daken met schaduw en stof, minder fel
    gap_x = (fx < 0.14) & (_hash(I, J, 13) < 0.6)          # niet elke kavel heeft een eigen rand: grotere gebouwen
    gap_y = (fy < 0.14) & (_hash(I, J, 14) < 0.6)
    out = np.where((gap_x | gap_y)[..., None], STREET * 0.9, col)
    tree = _hash(I, J, 15) < 0.24
    out = np.where(tree[..., None], PALM * (0.85 + 0.3 * _hash(np.floor(gx / (cell / 3)).astype(np.int64)[None, :],
                                                               np.floor(gy / (cell / 3)).astype(np.int64)[:, None],
                                                               16))[..., None], out)
    pool = (_hash(I, J, 17) < 0.06) & (fx > 0.55) & (fx < 0.85) & (fy > 0.5) & (fy < 0.8)
    out = np.where(pool[..., None], POOL, out)
    bx, by = gx / (cell * 6), gy / (cell * 5)               # blokken van een paar kavels, met straten ertussen
    street = ((bx - np.floor(bx)) < 0.09)[None, :] | ((by - np.floor(by)) < 0.10)[:, None]
    out = np.where(street[..., None], STREET, out)
    mean = ROOFS.mean(0) * 0.7 + STREET * 0.2 + PALM * 0.1
    vis = float(np.clip((cell / max(zoom, 1e-6) - 2) / 4, 0, 1))
    return (out * vis + mean * (1 - vis)).astype(np.float32)


# ---------------------------------------------------------------------- de look
def look(rgb, x0, y0, lib, o, scale=1.0, zoom=1.0):
    """Eén stuk kaart (uint8 H,W,3) op globale positie (x0, y0) -> Miami-satellietlook (uint8 H,W,3). Zelfde
    aanroep als gta_map.look. Zonder overzicht van prepare() geldt dit stuk als de hele kaart (zoals het overzicht
    'hele kaart'). scale wordt niet gebruikt: de schaal volgt uit WORLD_M en de maat van de kaart."""
    src = rgb.astype(np.float32) / 255
    h, w = src.shape[:2]
    ctx = o.get("_vc") or _context(rgb, h * zoom, w * zoom)
    px_m = max(ctx["W"], ctx["H"]) / WORLD_M               # kaartpixels per meter
    gx, gy = _axes(h, w, x0, y0, zoom)
    to_land = _sample(ctx["to_land"], gx, gy, ctx["sx"], ctx["sy"])
    to_sea = _sample(ctx["to_sea"], gx, gy, ctx["sx"], ctx["sy"])
    wts = classify(src)
    hh, ss, vv = S._hsv(src)
    M = lambda m: m * px_m                                   # noqa: E731  meters -> kaartpixels

    # water: afstand tot het land -> diepte, met zandbanken (uitgerekte vlekken) en wat de kaart zelf al aangeeft
    bars = fbm(gx, gy, M(160), 21, zoom, 3, stretch=1.8)
    depth = to_land * np.exp(0.4 * bars)
    flats = _smooth(fbm(gx, gy, M(70), 22, zoom, 3, stretch=2.0), 0.3, 0.75) * _smooth(-to_land, -180, -30)
    depth = depth * (1 - 0.6 * flats)
    cyan = np.clip(1 - np.abs((hh - 178 + 180) % 360 - 180) / 22, 0, 1) * np.clip((ss - 0.15) / 0.1, 0, 1) \
        * np.clip((vv - 0.5) / 0.2, 0, 1)
    depth = depth * (1 - 0.7 * cyan)
    water = _ramp(depth, WATER_RAMP)
    water = water * (1 + 0.035 * noise(gx, gy, M(4), M(2.5), 23, zoom)[..., None])
    k = float(o.get("water", 1.0))
    water = src * (1 - k) + water * k

    # zand: wit strand vlak bij het water, natte rand langs de waterlijn, korrel
    beach = _smooth(-to_sea, -90, -25)[..., None]
    sand = SAND * (1 - beach) + BEACH * beach
    sand = sand + (WET_SAND - sand) * _smooth(-to_sea, -8, -2)[..., None] * 0.8
    sand = sand * (1 + 0.04 * noise(gx, gy, M(2), M(2), 24, zoom) + 0.04 * fbm(gx, gy, M(60), 25, zoom, 2))[..., None]

    # groen: palmen en parken (boomkruinen), moeras vlak bij het water (donkerder, met plassen)
    crowns = np.clip(noise(gx, gy, M(6), M(6), 26, zoom) * 1.6, -1, 1)
    palms = PALM * (0.82 + 0.28 * crowns)[..., None]
    palms = palms * (1 + fbm(gx, gy, M(120), 30, zoom, 2)[..., None] * np.array([0.18, 0.08, -0.05], np.float32))
    wet = _smooth(-to_sea, -260, -30) * np.clip((0.55 - vv) / 0.25 + 0.5, 0, 1)
    puddle = _smooth(noise(gx, gy, M(14), M(10), 27, zoom), 0.35, 0.6)[..., None]
    swamp = SWAMP * (0.85 + 0.25 * crowns)[..., None] * (1 - puddle) + SWAMP_WATER * puddle
    green = palms * (1 - wet[..., None]) + swamp * wet[..., None]

    # gazon en golfbanen: lichter, egaler, met grote vlakken (fairways) en zachte maaistroken
    lawn = LAWN * (1 + 0.07 * fbm(gx, gy, M(70), 28, zoom, 2) + 0.025 * noise(gx, gy, M(9), M(400), 29, zoom))[..., None]

    # stad: daken in pastel; de getekende helderheid stuurt mee (donkere vlakken = dichter, lichte = open)
    town = roofs(gx, gy, M(18), zoom)
    town = town * (0.85 + 0.3 * vv)[..., None]

    out = (water * wts["water"][..., None] + sand * wts["sand"][..., None] + green * wts["green"][..., None]
           + lawn * wts["lawn"][..., None] + town * wts["town"][..., None])

    # fijne structuur uit echte luchtfoto's (alleen de hoge frequenties van de helderheid)
    detail = float(o.get("photo", 0))
    if detail > 0 and lib is not None and zoom <= 1.0:
        from scipy.ndimage import gaussian_filter
        gs = gsi_scale(ctx["W"], ctx["H"])
        det = np.zeros((h, w), np.float32)
        for i, (cls, lc) in enumerate((("town", "town"), ("green", "forest"), ("lawn", "field"), ("sand", "bare"))):
            if float(wts[cls].max()) < 0.02 or lc not in lib.p:
                continue
            t = S._texture(lib.p[lc], h, w, x0, y0, gs, seed=2000 + i).mean(-1)
            hp = t - gaussian_filter(t, 2.0)
            hp /= max(float(hp.std()), 1e-3)
            det += hp * S.DETAIL[lc] * wts[cls]
        out = out * (1 + 0.12 * detail * det)[..., None]

    # wegen uit de getekende kaart: asfalt, niet op het water
    if o.get("lines", 1.0) > 0:
        m = (S.lines(src, o["lines"]) * (1 - wts["water"]) * _smooth(to_sea, 3, 8))[..., None]
        out = out * (1 - m) + ASPHALT * (0.9 + 0.2 * src.mean(-1, keepdims=True)) * m

    # grote, zachte verschillen in het land
    var = float(o.get("variation", 0))
    if var > 0:
        land = (1 - wts["water"]) * var
        out = out * (1 + 0.08 * land * fbm(gx, gy, M(380), 31, zoom, 2))[..., None]
        tint = (fbm(gx, gy, M(300), 32, zoom, 2) * land)[..., None]
        out = out * (1 + tint * np.array([0.03, 0.0, -0.03], np.float32))

    if o.get("saturation", 1) != 1:
        lum = (out * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
        out = lum + (out - lum) * o["saturation"]
    if o.get("contrast", 1) != 1:
        out = (out - 0.5) * o["contrast"] + 0.5
    if o.get("brightness", 1) != 1:
        out = out * o["brightness"]
    return (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
