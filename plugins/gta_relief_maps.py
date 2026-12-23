"""Makes a normal map and a roughness map from a colour texture (no AI), for plugins/gta_relief.py.

Height comes from the brightness: light is high, dark joints and cracks are low. Relief and shine that the game already has
are kept and added to. Normal maps follow DirectX (green points down), like those of the Definitive Edition. In the packed
texture of the game red is metal, green is roughness and blue is specular; only green changes here.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

# kind: (factor on relief that is there already, slope from the colour, spread of the roughness, shift of the roughness)
KINDS = {
    "road": (1.5, .26, .16, -.10), "pavement": (1.5, .26, .12, -.06), "brick": (1.4, .30, .12, -.05),
    "concrete": (1.5, .17, .12, -.06), "wood": (1.4, .34, .12, -.08), "plaster": (1.5, .15, .10, -.04),
    "ground": (1.3, .22, .06, 0.), "metal": (1.3, .22, .14, -.08), "marking": (1.3, .13, .12, -.06),
    "facade": (1.4, .13, .10, -.04)}
# on these, large light and dark patches are dirt, paint or shade and not height
PATCHY = {"road", "wood", "concrete", "plaster", "marking", "facade"}
GOOD_RELIEF = .22       # average slope from which a normal map of the game is left as it is


def blur(a, sigma):
    """Gaussian blur with edges that wrap around, because the textures repeat."""
    fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy)), a.shape).astype(np.float32)


def slopes(normal):
    """(height, width, 2) slopes of a normal map; the rounding of 8 bits around flat counts as flat."""
    v = np.asarray(normal)[..., :2].astype(np.float32) / 127.5 - 1
    v[np.abs(v) < 1.2 / 127.5] = 0
    return v / np.sqrt(np.clip(1 - (v ** 2).sum(-1, keepdims=True), .05, 1))


def has_good_relief(normal) -> bool:
    return bool(np.sqrt((slopes(normal) ** 2).mean()) > GOOD_RELIEF)


def height(colour, patches=1.0):
    """Height from the brightness. Each scale is normalised and limited, so that a painted line does not become a ridge.
    patches below 1 lowers the large scales."""
    light = (np.asarray(colour.convert("RGB"), np.float32) @ np.array([.3, .59, .11], np.float32)) / 255
    unit, h = colour.size[0] / 1024, 0
    for s, weight in ((.8, .30), (2, .55), (5, .9 * (1 + patches) / 2), (12, .8 * patches)):
        band = blur(light, s * unit) - blur(light, 2.5 * s * unit)
        dev = band.std() + .004
        h = h + weight * s * unit * np.tanh(band / (2 * dev)) * min(1, dev / .02)
    return h.astype(np.float32)


def make(colour, normal=None, packed=None, kind="brick", size=None, relief=1.0, shine=1.0):
    """(normal map, packed texture) as uint8 arrays, size pixels wide. normal and packed are what the game has, or None.
    relief and shine: 1 = as designed, 0.5 = half as strong."""
    keep, add, spread, shift = KINDS[kind]
    keep, add = 1 + (keep - 1) * relief, add * relief
    spread, shift = spread * shine, shift * shine
    size = size or max([1024] + [i.size[0] for i in (normal, packed) if i])
    tall = max(4, round(size * colour.size[1] / colour.size[0]))

    def fit(img):
        return img if img.size == (size, tall) else img.resize((size, tall), Image.BICUBIC)

    h = height(fit(colour), .25 if kind in PATCHY else 1.0)
    gx, gy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2
    s = np.stack([-gx, -gy], -1) * (add / (np.sqrt((gx ** 2 + gy ** 2).mean()) + .08))
    if normal is not None:
        old = slopes(fit(normal.convert("RGB")))
        r = np.sqrt((old ** 2).mean())
        s = s * max(.35, 1 - r / (1.6 * add + 1e-6)) + old * (1 + (keep - 1) * np.clip(1 - r / .25, 0, 1))
    steep = np.sqrt((s ** 2).sum(-1, keepdims=True))
    s = s * (1.6 * np.tanh(steep / 1.6) / (steep + 1e-6))
    v = np.concatenate([s, np.ones_like(s[..., :1])], -1)
    v /= np.linalg.norm(v, axis=-1, keepdims=True)
    out_n = np.clip((v + 1) * 127.5 + .5, 0, 255).astype(np.uint8)
    if packed is not None:
        p = np.asarray(fit(packed.convert("RGB")), np.float32) / 255
    else:       # what the material of the game uses without this texture
        p = np.dstack([np.ones_like(h), np.full_like(h, .8), np.ones_like(h)])
    top = blur(h, 1.5 * size / 1024)
    top = np.tanh(top / (1.5 * top.std() + 1e-4))       # high parts are worn smoother
    p[..., 1] = np.clip(p[..., 1] + shift - spread * top, .12, 1)
    return out_n, np.clip(p * 255 + .5, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------------------------- preview
def _sample(img, u, v):
    """Bilinear lookup in a repeating picture; u and v count repeats."""
    tall, wide = img.shape[:2]
    x, y = (u % 1) * wide - .5, (v % 1) * tall - .5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]

    def at(i, j):
        return img[i % tall, j % wide].astype(np.float32)
    return (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy


def scene(road, wall, sun=(.8, -.35, .38), width=720, tall=405):
    """A street with a wall in low sun, to compare textures. road and wall: (colour, normal or None, packed or None, size of
    one repeat in metres). The light is the same for every texture."""
    ss = 2
    w, h = width * ss, tall * ss
    j, i = np.meshgrid(np.arange(w), np.arange(h))
    f = .95 * w
    ray = np.stack([(j - w / 2) / f, np.ones(j.shape), -(i - h * .44) / f], -1).astype(np.float32)
    ray /= np.linalg.norm(ray, axis=-1, keepdims=True)
    eye = np.array([0, 0, 1.5], np.float32)
    to_road = np.where(ray[..., 2] < 0, -eye[2] / np.minimum(ray[..., 2], -1e-5), 1e9)
    to_wall = 9 / ray[..., 1]
    is_road = to_road < to_wall
    pos = eye + ray * np.minimum(to_road, to_wall)[..., None]
    light = np.array(sun, np.float32)
    light /= np.linalg.norm(light)
    sun_c = np.float32([3.4, 2.9, 2.2])
    col = np.zeros((h, w, 3), np.float32)

    def dot(a, b):
        return np.clip((a * b).sum(-1, keepdims=True), 0, 1)

    for mask, (bc, n, p, metres), down, up, axis, rough in (
            (is_road, road, (0, -1, 0), (0, 0, 1), 1, 1.0), (~is_road, wall, (0, 0, -1), (0, -1, 0), 2, .9)):
        q, view = pos[mask], -ray[mask]
        u, v = q[:, 0] / metres, -q[:, axis] / metres
        c = (_sample(np.asarray(bc.convert("RGB")), u, v) / 255) ** 2.2
        pk = _sample(np.asarray(p.convert("RGB")), u, v) / 255 if p is not None else np.tile(np.float32([0, 1, 1]), (len(u), 1))
        s = np.zeros((len(u), 2), np.float32)
        if n is not None:
            e = _sample(np.asarray(n.convert("RGB")), u, v) / 127.5 - 1
            s = e[:, :2] / np.sqrt(np.clip(1 - (e[:, :2] ** 2).sum(-1, keepdims=True), .05, 1))
        nn = np.float32(up) + s[:, :1] * np.float32((1, 0, 0)) + s[:, 1:] * np.float32(down)
        nn /= np.linalg.norm(nn, axis=-1, keepdims=True)
        r = np.clip(pk[:, 1:2] * rough, .05, 1)
        half = light + view
        half /= np.linalg.norm(half, axis=-1, keepdims=True)
        nl, nv, nh, vh = dot(nn, light), dot(nn, view) + 1e-3, dot(nn, half), dot(view, half)
        f0 = .024 * pk[:, 2:3]
        a2, k = r ** 4, (r + 1) ** 2 / 8
        spec = (a2 / (np.pi * ((nh ** 2) * (a2 - 1) + 1) ** 2) / (4 * (nl * (1 - k) + k) * (nv * (1 - k) + k))
                * (f0 + (1 - f0) * 2 ** ((-5.55 * vh - 6.98) * vh)))
        above = .5 + .5 * nn[:, 2:3]
        sky = np.float32([.42, .55, .8]) * above + np.float32([.2, .17, .14]) * (1 - above)
        edge = f0 + (np.maximum(1 - r, f0) - f0) * (1 - nv) ** 5
        col[mask] = c * (sun_c * nl + sky * .75) + sun_c * np.pi * spec * nl + sky * edge
    x = col * .8
    x = (x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14)
    return Image.fromarray((np.clip(x, 0, 1) ** (1 / 2.2) * 255 + .5).astype(np.uint8)).resize((width, tall), Image.LANCZOS)
