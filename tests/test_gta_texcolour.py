"""Test for plugins/gta_texcolour.py: colours of the game in an upscaled texture. Every picture is generated here.

    python tests/test_gta_texcolour.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_texcolour as K  # noqa: E402
from plugins import ue4tex as X  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    from test_ue4tex_resize import cooked  # noqa: E402

rng = np.random.default_rng(5)


def rgb(im):
    return np.asarray(im.convert("RGB"), np.float32)


def picture(a, alpha=255):
    a = np.dstack([a, np.broadcast_to(np.float32(alpha), a.shape[:2])])
    return Image.fromarray(a.round().clip(0, 255).astype(np.uint8), "RGBA")


def scene(n=64):
    """A wall that tiles: broad shades with soft detail."""
    y, x = np.mgrid[0:n, 0:n] * 2 * np.pi / n
    base = np.dstack([150 + 40 * np.sin(x) + 8 * np.sin(6 * x + y), 120 + 30 * np.cos(y), 90 + 25 * np.sin(x + y)])
    return base.astype(np.float32)


def small(im, size):
    return np.dstack([np.asarray(Image.fromarray(c).resize(size, Image.BOX)) for c in np.moveaxis(rgb(im), 2, 0)])


def test_restore():
    was = picture(scene(), 40)
    big = was.convert("RGB").resize((256, 256), Image.BICUBIC)
    edge = np.zeros((256, 256, 3), np.float32)
    edge[:, 128:130] = 60                                     # sharp detail of the model
    drift = picture(rgb(big) + (15 + 10 * np.sin(np.arange(256) * np.pi / 128))[None, :, None] * np.array([1, .3, .8]) + edge, 77)
    fixed = K.restore(drift, was, (True, True))
    off = [np.abs(small(im, was.size) - rgb(was)).mean() for im in (drift, fixed)]
    assert off[1] < 1.5 and off[0] > 9, off
    line = rgb(fixed)[:, 126:132].mean((0, 2))
    assert line[2] - line[0] > 40, line
    assert fixed.size == (256, 256) and set(fixed.getchannel("A").tobytes()) == {77}
    seam = np.abs(rgb(fixed)[:, 0] - rgb(fixed)[:, -1]).mean()
    assert seam < 4, seam
    black = K.restore(Image.new("RGB", (64, 64), (30, 0, 0)), Image.new("RGB", (16, 16), (0, 0, 0)))
    assert rgb(black).max() <= 1 and K.restore(Image.new("RGB", (8, 8)), Image.new("RGB", (2, 2))).size == (8, 8)
    print("OK   broad colour back, sharp detail and alpha stay")


def test_grain():
    was = picture(scene() + rng.normal(0, 9, (64, 64, 1)))
    flat = picture(scene()).resize((256, 256), Image.BICUBIC)
    left = [K._grain(small(im, was.size)) / K._grain(rgb(was)) for im in (flat, K.restore(flat, was, (True, True)))]
    assert left[0] < .3 and left[1] > .75, left
    print("OK   grain that the model made flat comes back")


def shown(raw, size, n):
    return Image.frombytes("RGBA", size, raw, "bcn", n)


def test_encode():
    for colour in ((201, 187, 143), (12, 90, 33), (255, 255, 255), (0, 0, 0), (128, 127, 126)):
        im = Image.new("RGBA", (64, 64), (*colour, 255))
        off = [np.abs(rgb(shown(e(im, "PF_DXT1"), im.size, 1)) - colour).mean() for e in (X.encode, K.encode)]
        assert off[1] <= off[0] + 1e-3 and off[1] < 1.2, (colour, off)
    im = picture(scene() + rng.normal(0, 6, (64, 64, 3)), 90)
    error = [((rgb(shown(e(im, "PF_DXT1"), im.size, 1)) - rgb(im)) ** 2).mean() for e in (X.encode, K.encode)]
    assert error[1] < error[0], error
    both = shown(K.encode(im, "PF_DXT5"), im.size, 3)
    assert abs(np.asarray(both.getchannel("A"), float) - 90).max() < 3
    assert ((rgb(both) - rgb(im)) ** 2).mean() < error[0]
    for size in ((1, 1), (2, 1), (6, 10), (130, 68)):
        for fmt in ("PF_DXT1", "PF_DXT5", "PF_B8G8R8A8"):
            assert len(K.encode(Image.new("RGBA", size), fmt)) == X.mip_bytes(fmt, *size), (size, fmt)
    print("OK   blocks keep the average colour")


def test_rebuild():
    """Alpha 0 with a colour under it, as walls and windows of the game have: no size may turn black."""
    for fmt in ("PF_DXT1", "PF_DXT5"):
        for new, sizes in ((256, 9), (64, 7)):
            uasset, uexp, ubulk, _, _ = cooked(picture(scene()), fmt, inline_max=16)
            info = X.parse(uexp, len(ubulk))
            if fmt == "PF_DXT5":                              # alpha blocks of zeros, the colours stay
                files = {"uexp": bytearray(uexp), "ubulk": bytearray(ubulk)}
                for m in info["mips"]:
                    for at in range(m["pos"], m["pos"] + m["size"], 16):
                        files[m["where"]][at:at + 8] = bytes(8)
                uexp, ubulk = map(bytes, files.values())
            img = picture(rgb(picture(scene()).resize((new, new), Image.BICUBIC)), 0)
            _, nx, nb = K.rebuild(uasset, uexp, info, img, ubulk)
            now = X.parse(nx, len(nb))
            assert len(now["mips"]) == sizes and now["width"] == new
            for k, m in enumerate(now["mips"]):
                seen = rgb(X.decode(nx, now, nb, k)).mean((0, 1))
                assert m["w"] < 4 or np.abs(seen - scene().mean((0, 1))).max() < 4, (fmt, m, seen)
                if new == 256 and k >= 2 and m["w"] >= 4:
                    assert X.mip_data(nx, now, nb, k) == X.mip_data(uexp, info, ubulk, k - 2), (fmt, m)
    print("OK   sizes of the game copied, colour kept where alpha is 0")


if __name__ == "__main__":
    test_restore()
    test_grain()
    test_encode()
    test_rebuild()
    print("all passed")
