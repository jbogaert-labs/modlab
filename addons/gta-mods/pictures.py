"""Paints the pictures of the cracks in walls and of the blood on the ground: calculated here, no picture of any game.

    python addons/gta-mods/pictures.py      writes assets/gta-mods/*.png   (needs numpy, scipy and Pillow)
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as nd

OUTPUT = Path(__file__).resolve().parents[2] / "assets" / "gta-mods"

# ------------------------------------------------------------------ cracks: colour with cover, and relief (DirectX: green down)
S, OUT = 1024, 512


def crack_noise(rng, n, schaal):
    r = np.zeros((n, n)); a = 1.
    while schaal >= 2:
        k = max(2, int(n / schaal)); g = rng.random((k + 3, k + 3))
        r += a * nd.zoom(g, n / k, order=3)[:n, :n]; a *= .55; schaal /= 2
    r -= r.min(); return r / r.max()

def lijn(d, rng, x, y, hoek, lengte, dik, diep=0):
    """Een scheur: kartelig, steeds dunner, met zijtakken."""
    stap, weg, koers = S / 95, 0., hoek
    while weg < lengte:
        koers = hoek + (koers - hoek) * .75 + rng.normal(0, .30)
        s = stap * rng.uniform(.5, 1.6); w = dik * (1 - weg / lengte) ** .7
        nx, ny = x + np.cos(koers) * s, y + np.sin(koers) * s
        d.line([x, y, nx, ny], fill=255, width=max(1, int(round(w * rng.uniform(.65, 1.3)))))
        x, y, weg = nx, ny, weg + s
        if diep < 2 and rng.random() < .10 and weg > lengte * .12:
            lijn(d, rng, x, y, koers + rng.choice([-1, 1]) * rng.uniform(.45, 1.1), (lengte - weg) * rng.uniform(.25, .6), w * .6, diep + 1)

def barst(zaad, kracht):
    """kracht 0..1. Geeft (rgba, normaal) van OUT x OUT."""
    rng = np.random.default_rng(zaad); c = S / 2
    im = Image.new("L", (S, S)); d = ImageDraw.Draw(im)
    n = int(7 + 6 * kracht); start = rng.uniform(0, 6.28); kern = S * (.035 + .085 * kracht)
    hoeken = start + (np.arange(n) + rng.uniform(-.33, .33, n)) * 2 * np.pi / n
    lengtes = S * (.24 + .19 * kracht) * rng.uniform(.5, 1.08, n)
    for h, l in zip(hoeken, lengtes): lijn(d, rng, c + np.cos(h) * kern * .6, c + np.sin(h) * kern * .6, h, l, 4 + 5 * kracht)
    # stukken van ringen tussen twee stralen, zoals bij een klap op steen
    for r in S * np.array([.105, .175, .25])[:1 + int(kracht * 2.4)] * (.8 + .35 * kracht):
        for i in range(n):
            if rng.random() > .42: continue
            a, b = hoeken[i], hoeken[(i + 1) % n]; b += 2 * np.pi * (b < a)
            t = np.linspace(a, b, 6); q = r * rng.uniform(.85, 1.15) * (1 + rng.normal(0, .045, 6))
            d.line([(c + np.cos(u) * v, c + np.sin(u) * v) for u, v in zip(t, q)], fill=255, width=int(2 + 3 * kracht))
    scheur = np.asarray(im, float) / 255
    yy, xx = np.mgrid[:S, :S]; dx, dy = xx - c, yy - c; r = np.hypot(dx, dy)
    # afgebrokkelde kern met een hoekige rand; reikt verder waar een straal loopt
    grof, fijn = crack_noise(rng, S, 150), crack_noise(rng, S, 26)
    hoek = np.arctan2(dy, dx); lob = np.zeros_like(r)
    for h in hoeken: lob = np.maximum(lob, np.exp(-((np.angle(np.exp(1j * (hoek - h)))) / .16) ** 2))
    rand = kern * (.62 + .95 * grof + .32 * lob + .25 * (fijn - .5))
    diepte = np.clip((rand - r) / (kern * .55), 0, 1)
    kuil = diepte * (.65 + .35 * fijn)
    # losse schilfers langs de scheuren
    ver = nd.distance_transform_edt(scheur < .5)
    schilfer = np.clip(1 - ver / (S * .010), 0, 1) * (crack_noise(rng, S, 60) > .66 - .10 * kracht) * (r < S * .36)
    schilfer = nd.gaussian_filter(schilfer, 1.2)
    groef = np.clip(nd.gaussian_filter(scheur, .8), 0, 1)
    hoogte = -(kuil * 34 + diepte * (22 * crack_noise(rng, S, 70) + 9 * crack_noise(rng, S, 20)) + schilfer * 5 + groef * 9) + (fijn - .5) * 7 * (diepte > 0)
    hoogte = nd.gaussian_filter(hoogte, 1)
    # kleur: vers steen in de kuil, donker in de scheuren en diep in de kuil, licht stof eromheen
    korrel = crack_noise(rng, S, 9)
    steen = np.array([150, 145, 137.]); donker = np.array([38, 35, 32.]); stof = np.array([176, 171, 162.])
    schaduw = np.clip(diepte * 1.15 - .35, 0, 1) * (.45 + .75 * crack_noise(rng, S, 90))
    kl = stof[None, None] * (.9 + .2 * korrel[..., None])
    vers = steen * (.62 + .55 * fijn[..., None]) * (1 - .62 * schaduw[..., None])
    m = np.clip(diepte * 5 + schilfer, 0, 1)[..., None]; kl = kl * (1 - m) + vers * m
    g = (groef * (1 - .45 * np.clip(diepte * 3, 0, 1)))[..., None]; kl = kl * (1 - g) + donker * g
    waas = np.exp(-(r / (kern * 2.6)) ** 2) * .34 * (.35 + .65 * grof)
    dek = np.maximum.reduce([np.clip(diepte * 6, 0, 1), groef * .93, np.clip(schilfer * 1.3, 0, .9), waas])
    dek *= np.clip((S * .49 - r) / (S * .05), 0, 1)
    gy, gx = np.gradient(hoogte)
    nv = np.dstack([-gx, -gy, np.full_like(gx, 1.9)]); nv /= np.linalg.norm(nv, axis=2, keepdims=True)
    def klein(a): return np.asarray(a).reshape(OUT, S // OUT, OUT, S // OUT, -1).mean((1, 3))
    A = klein(dek[..., None]); K = klein(kl * dek[..., None]) / np.maximum(A, 1e-4)
    # kleur ook buiten de rand netjes, anders geven de kleine versies een zwarte rand
    leeg = A[..., 0] < .02; idx = nd.distance_transform_edt(leeg, return_distances=False, return_indices=True); K = K[idx[0], idx[1]]
    N = klein(nv); N /= np.linalg.norm(N, axis=2, keepdims=True)
    rgba = np.dstack([np.clip(K, 0, 255), A[..., 0] * 255]).round().astype("uint8")
    return rgba, ((N * .5 + .5) * 255).round().astype("uint8")

# ------------------------------------------------------------------ blood on the ground
def ruis(rng, n, schaal, stappen=4):
    r = np.zeros((n, n)); a = 1.
    for _ in range(stappen):
        if schaal < 2: break
        k = max(2, int(n / schaal)); r += a * nd.zoom(rng.random((k + 3, k + 3)), n / k, order=3)[:n, :n]; a *= .5; schaal /= 2
    r -= r.min(); return r / r.max()
def klein(a, n): s = a.shape[0] // n; return a.reshape(n, s, n, s, -1).mean((1, 3))
def druppel(veld, x, y, r, hoek=0., rek=1., staart=0.):
    """Een druppel in `veld` (grootste waarde wint): rond, of uitgerekt met een staart naar het midden toe."""
    n = veld.shape[0]; w = int(r * rek * (1 + staart) * 1.3 + 4); X0, X1, Y0, Y1 = max(0, int(x) - w), min(n, int(x) + w), max(0, int(y) - w), min(n, int(y) + w)
    if X1 <= X0 or Y1 <= Y0: return
    yy, xx = np.mgrid[Y0:Y1, X0:X1].astype(float); xx -= x; yy -= y; c, s = np.cos(hoek), np.sin(hoek); u, v = (c * xx + s * yy) / r, (-s * xx + c * yy) / r
    L = np.where(u > 0, 1 + (rek - 1) * .35, rek * (1 + staart)); smal = np.where(u < 0, np.clip(1 + u / L * staart / (1 + staart), .05, 1), 1)
    f = 1 - np.sqrt((u / L) ** 2 + (v / smal) ** 2); veld[Y0:Y1, X0:X1] = np.maximum(veld[Y0:Y1, X0:X1], f * r)
def vul(k, a):
    leeg = a < .02; i = nd.distance_transform_edt(leeg, return_distances=False, return_indices=True); return k[i[0], i[1]]
def plas(zaad=11, S=2048, OUT=1024):
    rng = np.random.default_rng(zaad); yy, xx = np.mgrid[:S, :S] / S - .5
    g1, g2, w1, w2 = ruis(rng, S, 620, 2), ruis(rng, S, 210, 3), ruis(rng, S, 330, 3) - .5, ruis(rng, S, 330, 3) - .5
    x, y = xx + w1 * .13, yy + w2 * .13; f = np.full((S, S), -9.)
    # grote plas uit een paar lobben, met enkele uitlopers; vloeistof heeft altijd ronde randen
    for px, py, r in ((-.02, .01, .285), (.13, -.09, .20), (-.15, .10, .19), (.05, .17, .17), (-.13, -.15, .15), (.24, .02, .10), (-.27, .05, .085), (.01, -.29, .075), (.17, .23, .07)):
        q = r * 1.17 - np.hypot(x - px * 1.13, y - py * 1.13); k = .05; h = np.clip(.5 + .5 * (f - q) / k, 0, 1); f = q * (1 - h) + f * h + k * h * (1 - h)
    f = nd.gaussian_filter((f + (g1 - .5) * .05 + (g2 - .5) * .035) * S, 9)
    # losse druppels rond de plas: veel kleine, weinig grote, uitgerekt van het midden weg
    for _ in range(330):
        h = rng.uniform(0, 2 * np.pi); r = S * (.0022 + .0165 * rng.random() ** 5); d = S * (.33 + .14 * rng.random() ** 1.1); 
        if d + r * 3 > S * .475: continue
        rek = 1 + 1.3 * rng.random() ** 2; druppel(f, S / 2 + np.cos(h) * d, S / 2 + np.sin(h) * d, r, h + rng.normal(0, .25), rek, .8 * rng.random() ** 2)
    bin_ = f > 0; dek = klein(np.clip(f + .5, 0, 1)[..., None], OUT)[..., 0]; diep = nd.distance_transform_edt(bin_)
    rand = S * .012; dik = 1 - np.exp(-diep / (S * .034)); bol = np.sqrt(np.clip(1 - (1 - np.clip(diep / rand, 0, 1)) ** 2, 0, 1))
    vlek = ruis(rng, S, 260, 4); fijn = ruis(rng, S, 40, 3)
    dun, vol = np.array([122, 11, 8.]), np.array([60, 5, 6.]); m = np.clip(dik * (.55 + .62 * vlek), 0, 1)[..., None]
    k = dun * (1 - m) + vol * m; k *= (.93 + .14 * fijn)[..., None]
    zoom = np.exp(-(diep / (S * .0022)) ** 2) * bin_; k *= (1 - .22 * zoom)[..., None]        # donkerder ingedroogd randje
    K = vul(klein(k * bin_[..., None], OUT) / np.maximum(klein(bin_[..., None].astype(float), OUT), 1e-4), dek)
    A = dek * (1 - .10 * (1 - klein(dik[..., None], OUT)[..., 0]))
    hg = nd.gaussian_filter(bol * 26 * np.minimum(1, .35 + diep / rand) + (vlek - .5) * 7 * dik, 2); gy, gx = np.gradient(hg)
    N = klein(np.dstack([-gx, -gy, np.full_like(gx, 1.6)]), OUT); N /= np.linalg.norm(N, axis=2, keepdims=True)
    return np.dstack([K, A * 255]).clip(0, 255).round().astype("uint8"), ((N * .5 + .5) * 255).round().astype("uint8")
def donker(img):
    a = np.asarray(img.convert("RGBA")).astype(float); r = a[..., 0]
    a[..., 0] = np.where(r > 60, 52 + (r - 60) * 30 / 62, r * 52 / 60); a[..., 1] *= .4; a[..., 2] *= .4      # rand 122 -> 82, midden 60 -> 52; vorm en doorzicht blijven
    return Image.fromarray(a.clip(0, 255).round().astype("uint8"), "RGBA")

if __name__ == "__main__":
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for i, strength in enumerate((0.12, 0.5, 1.0)):
        for v in range(2):
            for kind, picture in zip(("BC", "N"), barst(100 * i + v + 7, strength)):
                Image.fromarray(picture).save(OUTPUT / f"crack{i + 1}{'ab'[v]}_{kind}.png", optimize=True)
    colour, relief = plas()
    donker(Image.fromarray(colour)).save(OUTPUT / "pool_BC.png", optimize=True)
    Image.fromarray(relief).save(OUTPUT / "pool_N.png", optimize=True)
