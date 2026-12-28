"""Keep the colours of the game in an upscaled texture.

An upscaling model shifts colours a little: pale surfaces get lighter or pinker, and fine grain turns into a flat plane. On
one texture nobody sees that, on a street of forty it looks like another game. This module repairs it without a video card:

  restore()  puts the broad colour of the original back, and its grain where the model made it flat
  encode()   DXT1/DXT5 blocks that keep the average colour of a plane (fast encoders round it to one side)
  rebuild()  writes the texture; every size that the game already had is copied from the game, byte for byte

The last one matters for textures with something else than transparency in their alpha channel: making them smaller again
loses the colour where alpha is 0, and walls and windows turn black from a distance.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from plugins import ue4tex as X

FLAT_BLOCK = 24             # blocks with less difference than this get their average colour exactly right
GRAIN_SEEN = 1.5            # an original with less fine contrast than this has no grain to lose
GRAIN_KEPT = 0.6            # less than this part of it left after upscaling: put it back
STRIP = 64                  # rows per go: little memory, and work for more than one core
LEVELS = np.array([31, 63, 31], np.int32)


def _rgb(img):
    return np.asarray(img.convert("RGB"), np.float32)


def _resized(planes, size, how):
    return np.dstack([np.asarray(Image.fromarray(planes[..., c]).resize(size, how)) for c in range(planes.shape[2])])


def _blur(a, sigma, wrap_x, wrap_y):
    """Three box filters, close to a Gaussian. Beyond the edge the picture repeats where it tiles and mirrors where not."""
    n = max(1, round((4 * sigma * sigma + 1) ** 0.5) | 1)
    r = n // 2
    for axis, wrap in ((0, wrap_y), (1, wrap_x)) * 3:
        m = np.moveaxis(a, axis, 0).astype(np.float64)
        size, i = len(m), np.arange(-r - 1, len(m) + r)
        j = i % (2 * size)
        i = i % size if wrap else np.where(j >= size, 2 * size - 1 - j, j)
        c = np.cumsum(m[i], 0)
        a = np.moveaxis((c[n:] - c[:-n]) / n, 0, axis)
    return a.astype(np.float32)


def _enlarged(diff, size, wrap_x, wrap_y, pad=4):
    """A map of differences at the size of the new picture, without a seam at the edges."""
    h, w = diff.shape[:2]
    diff = np.pad(diff, ((0, 0), (pad, pad), (0, 0)), "wrap" if wrap_x else "symmetric")
    diff = np.pad(diff, ((pad, pad), (0, 0), (0, 0)), "wrap" if wrap_y else "symmetric")
    kx, ky = size[0] / w, size[1] / h
    big = _resized(diff, (round((w + 2 * pad) * kx), round((h + 2 * pad) * ky)), Image.BICUBIC)
    x, y = round(pad * kx), round(pad * ky)
    return big[y:y + size[1], x:x + size[0]]


def _grain(a):
    """Contrast of the smallest details: what a 3 x 3 average takes away."""
    grey = a @ np.array([0.299, 0.587, 0.114], np.float32)
    b = grey + np.roll(grey, 1, 0) + np.roll(grey, -1, 0)
    b = (b + np.roll(b, 1, 1) + np.roll(b, -1, 1)) / 9
    return float((grey - b).std())


def restore(new, original, tiled=(False, False)):
    """The upscaled picture with the colours of the original. tiled: does it repeat left-right, top-bottom.
    Sharp detail stays as the model made it, and so does the alpha channel. -> RGBA image."""
    was, now, size = _rgb(original), _rgb(new), new.size
    if min(original.size) < 4:
        return new.convert("RGBA")
    sigma = max(2.0, max(original.size) / 128)

    def missing():
        return was - _resized(now, original.size, Image.BOX)

    for _ in range(2):          # the second time makes up for what was cut off at black or white
        now = np.clip(now + _enlarged(_blur(missing(), sigma, *tiled), size, *tiled), 0, 255)
    grain = _grain(was)
    if grain > GRAIN_SEEN and _grain(_resized(now, original.size, Image.BOX)) < GRAIN_KEPT * grain:
        for _ in range(4):
            now = np.clip(now + _enlarged(missing(), size, *tiled), 0, 255)
    out = Image.fromarray((now + 0.5).clip(0, 255).astype(np.uint8)).convert("RGBA")
    out.putalpha(new.convert("RGBA").getchannel("A"))
    return out


# ------------------------------------------------------------------ DXT1 and DXT5
def _expand(q):
    """5:6:5 levels as the video card shows them."""
    return np.stack([(q[:, 0] << 3) | (q[:, 0] >> 2), (q[:, 1] << 2) | (q[:, 1] >> 4), (q[:, 2] << 3) | (q[:, 2] >> 2)], 1).astype(np.float32)


def _pack(q):
    return (q[:, 0] << 11) | (q[:, 1] << 5) | q[:, 2]


def _unpack(p):
    return np.stack([p >> 11, p >> 5 & 63, p & 31], 1)


def _error(blocks, first, second, choice=None):
    """How far two end colours are off, with this choice per pixel or the best one. -> [error, first, second, choice]"""
    c0, c1 = _expand(_unpack(first)), _expand(_unpack(second))
    palette = np.stack([c0, c1, (2 * c0 + c1) / 3, (c0 + 2 * c1) / 3], 1)
    if choice is None:
        # |pixel - colour|^2 without |pixel|^2, which is the same for all four
        choice = ((palette ** 2).sum(-1)[:, None] - 2 * blocks @ palette.swapaxes(1, 2)).argmin(2)
        choice[first == second] = 0
    off = np.take_along_axis(palette, choice[..., None], 1) - blocks
    # a shift of the whole block shows on a plane, noise within it does not
    return [(off ** 2).sum((1, 2)) + 48 * (off.mean(1) ** 2).sum(1), first, second, choice]


def _fit(blocks, a, b):
    """The same for end colours as levels. The larger number goes first: that makes it a DXT1 block with four colours."""
    pa, pb = _pack(a), _pack(b)
    return _error(blocks, np.maximum(pa, pb), np.minimum(pa, pb))


def _better(best, new, at):
    win = new[0] < best[0][at]
    for old, now in zip(best, new):
        old[at[win]] = now[win]


def _colour_blocks(rows):
    """(h, w, 4) bytes, sides a multiple of 4 -> the colour blocks of DXT1: those of a fast encoder, improved."""
    import etcpak
    h, w = rows.shape[:2]
    out = np.frombuffer(etcpak.compress_bc1(np.ascontiguousarray(rows).tobytes(), w, h),
                        [("a", "<u2"), ("b", "<u2"), ("i", "<u4")]).copy()
    blocks = rows[..., :3].astype(np.float32).reshape(h // 4, 4, w // 4, 4, 3).swapaxes(1, 2).reshape(-1, 16, 3)
    shifts = 2 * np.arange(16, dtype=np.uint32)
    best = _error(blocks, out["a"].astype(np.int32), out["b"].astype(np.int32), (out["i"][:, None] >> shifts & 3).astype(np.int64))
    # least squares: the end colours that suit this choice of pixels best
    s = np.array([1, 0, 2 / 3, 1 / 3], np.float32)[best[3]]
    t = 1 - s
    ss, tt, st = (s * s).sum(1), (t * t).sum(1), (s * t).sum(1)
    at = np.flatnonzero(ss * tt - st * st > 1e-3)
    if len(at):
        ss, tt, st = ss[at, None], tt[at, None], st[at, None]
        sx, tx = (s[at, None] @ blocks[at])[:, 0], (t[at, None] @ blocks[at])[:, 0]
        ends = [(sx * tt - tx * st) / (ss * tt - st * st), (tx * ss - sx * st) / (ss * tt - st * st)]
        _better(best, _fit(blocks[at], *(np.clip(np.round(e / 255 * LEVELS), 0, LEVELS).astype(np.int32) for e in ends)), at)
    # nearly flat blocks: end colours around the average, chosen so that a colour in between lands on it
    at = np.flatnonzero((blocks.max(1) - blocks.min(1)).max(1) < FLAT_BLOCK)
    if len(at):
        _better(best, _fit(blocks[at], *(NEAR[k][blocks[at].mean(1).round().astype(np.int32), [0, 1, 2]] for k in (0, 1))), at)
    out["a"], out["b"] = best[1], best[2]
    out["i"] = (best[3].astype(np.uint32) << shifts).sum(1)
    return out.tobytes()


def _near():
    """Per value 0-255 and channel: two levels, at most three apart, of which 2/3 + 1/3 comes closest to it."""
    first, second = np.zeros((256, 3), np.int32), np.zeros((256, 3), np.int32)
    for c, top in enumerate(LEVELS):
        shown = [(v << 3) | (v >> 2) if top == 31 else (v << 2) | (v >> 4) for v in range(top + 1)]
        for value in range(256):
            low = value * top // 255
            around = [v for v in range(low - 1, low + 3) if 0 <= v <= top]
            first[value, c], second[value, c] = min(((i, j) for i in around for j in around),
                                                    key=lambda p: abs((2 * shown[p[0]] + shown[p[1]]) / 3 - value) + 0.02 * abs(p[0] - p[1]))
    return first, second


NEAR = _near()


def encode(img, fmt: str) -> bytes:
    """As ue4tex.encode, with colour blocks that do not shift. Only DXT1 and DXT5 differ."""
    if fmt not in ("PF_DXT1", "PF_DXT5"):
        return X.encode(img, fmt)
    a = np.asarray(img.convert("RGB").convert("RGBA"))
    a = np.pad(a, ((0, -img.height % 4), (0, -img.width % 4), (0, 0)), "edge")
    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        colour = b"".join(pool.map(_colour_blocks, [a[y:y + STRIP] for y in range(0, len(a), STRIP)]))
    if fmt == "PF_DXT1":
        return colour
    both = np.frombuffer(X.encode(img, fmt), np.uint8).reshape(-1, 16).copy()
    both[:, 8:] = np.frombuffer(colour, np.uint8).reshape(-1, 8)
    return both.tobytes()


# ------------------------------------------------------------------ writing
def smaller(img, size):
    """Averages, each channel by itself: colour stays where alpha is 0."""
    return Image.merge("RGBA", [c.resize(size, Image.BOX) for c in img.convert("RGBA").split()])


def rebuild(uasset: bytes, uexp: bytes, info: dict, img, ubulk: bytes | None = None):
    """As ue4tex.rebuild, for a colour texture that became larger: only the new sizes come from img."""
    keep = {}
    if img.size != (info["width"], info["height"]):
        for k, m in enumerate(info["mips"]):        # the first of each size: some textures end with several of 4 x 4
            keep.setdefault((m["w"], m["h"]), X.mip_data(uexp, info, ubulk, k))
    return X.rebuild(uasset, uexp, info, img, ubulk, keep=keep, encoder=encode, shrink=smaller)
