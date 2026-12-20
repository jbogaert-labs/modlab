"""Test for plugins/ue4tex.rebuild(): a cooked Texture2D written at a new (larger) size, with the .uasset updated.
All files are generated here.

    python tests/test_ue4tex_resize.py"""
import contextlib
import io
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from plugins import ue4de, ue4tex as X  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import test_gta_map as TM          # noqa: E402  (cooked_texture helper)

NAMES = ["None", "Texture2D", "/Script/Engine", "Class", "/Script/CoreUObject", "T_x"]


def nm(s):
    return struct.pack("<ii", NAMES.index(s), 0)


def fstr(s):
    return struct.pack("<i", len(s) + 1) + s.encode() + b"\0"


def package_header():
    """.uasset of a cooked package with one Texture2D export, as Unreal 4.26 (unversioned) writes it (see test_ue4de).
    -> (uasset, offset of the export entry, header size)."""
    names = b"".join(fstr(n) + struct.pack("<I", 0) for n in NAMES)
    imports = b"".join(nm(a) + nm(b) + struct.pack("<i", o) + nm(c) for a, b, o, c in (
        ("/Script/CoreUObject", "Class", -2, "Texture2D"), ("/Script/CoreUObject", "Class", 0, "/Script/Engine")))

    def head(no, io_, eo, size):
        engine = struct.pack("<HHHI", 4, 26, 2, 0) + fstr("x")
        return (struct.pack("<I4i", ue4de.ue4asset.TAG, -7, 0, 0, 0) + struct.pack("<ii", 0, size) + fstr("None")
                + struct.pack("<I", 0x80000000) + struct.pack("<9i", len(NAMES), no, 0, 0, 1, eo, 2, io_, 0)
                + bytes(16) + bytes(16) + struct.pack("<3i", 1, 1, len(NAMES)) + engine * 2
                + struct.pack("<I", 0) + struct.pack("<i", 0) + struct.pack("<I", 0) + struct.pack("<i", 0)
                + struct.pack("<i", 0) + struct.pack("<q", size) + bytes(16))
    h = len(head(0, 0, 0, 0))
    no, io_ = h, h + len(names)
    eo = io_ + len(imports)
    size = eo + 104
    export = struct.pack("<4i", -1, 0, 0, 0) + nm("T_x") + struct.pack("<Iqq", 3, 0, size) + bytes(60)
    return head(no, io_, eo, size) + names + imports + export, eo, size

fails = []


def check(cond, name):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def cooked(img, fmt="PF_DXT1", inline_max=64, old_offsets=False):
    """(.uasset, .uexp, .ubulk) of one Texture2D with a real package header around it."""
    ua, eo, hdr = package_header()
    uexp, ubulk = TM.cooked_texture(img, fmt=fmt, inline_max=inline_max, uasset_size=hdr, old_offsets=old_offsets)
    bulk_at = ue4de._summary(ua)[4]
    return ue4de._resized(ua, eo + 28, bulk_at, hdr, uexp), uexp, ubulk, eo, hdr


def main():
    rng = np.random.default_rng(3)
    yy, xx = np.mgrid[0:64, 0:64]
    small = Image.fromarray(np.dstack([xx * 4, yy * 4, (xx + yy) * 2, 255 - yy * 3]).astype(np.uint8))
    big = small.resize((256, 256), Image.LANCZOS)

    for fmt in ("PF_DXT1", "PF_DXT5", "PF_B8G8R8A8"):
        for old in (False, True):
            ua, ue, ub, eo, hdr = cooked(small, fmt, inline_max=16, old_offsets=old)
            info = X.parse(ue, len(ub) if ub else None)
            nu, nx, nb = X.rebuild(ua, ue, info, big, ub)
            ni = X.parse(nx, len(nb) if nb else None)
            tag = f"{fmt}{' (old offsets)' if old else ''}"
            check((ni["width"], ni["height"], len(ni["mips"])) == (256, 256, 9), f"{tag}: 256x256 with 9 mips")
            check(sum(m["where"] == "uexp" for m in ni["mips"]) == sum(m["where"] == "uexp" for m in info["mips"]),
                  f"{tag}: same number of small mips in the .uexp, the new large mips in the .ubulk")
            check(len(nu) == len(ua) and struct.unpack_from("<q", nu, eo + 28)[0] == len(nx) - 4
                  and struct.pack("<q", hdr + len(nx) - 4) in nu, f"{tag}: .uasset export size and BulkDataStartOffset")
            top = np.asarray(X.decode(nx, ni, nb, 0).convert("RGB"), dtype=np.int16)
            ref = np.asarray(big.convert("RGB"), dtype=np.int16)
            check(np.abs(top - ref).mean() < 12, f"{tag}: mip 0 decodes to the new image")
            low = np.asarray(X.decode(nx, ni, nb, len(ni["mips"]) - 3).convert("RGB"), dtype=np.int16)
            check(low.shape[:2] == (4, 4), f"{tag}: smallest mips still readable")

    # all mips inline (no .ubulk in the source): stays inline
    ua, ue, ub, eo, hdr = cooked(small, "PF_DXT1", inline_max=4096)
    info = X.parse(ue, None)
    nu, nx, nb = X.rebuild(ua, ue, info, big, None)
    ni = X.parse(nx, None)
    check(nb is None and all(m["where"] == "uexp" for m in ni["mips"]) and ni["width"] == 256,
          "source without .ubulk: every mip stays in the .uexp")

    # non-square, same size round trip equals replace()-style output size
    rect = Image.fromarray(rng.integers(0, 255, (32, 128, 4), dtype=np.uint8))
    ua, ue, ub, eo, hdr = cooked(rect, "PF_DXT1", inline_max=16)
    info = X.parse(ue, len(ub) if ub else None)
    nu, nx, nb = X.rebuild(ua, ue, info, rect.resize((512, 128)), ub)
    ni = X.parse(nx, len(nb) if nb else None)
    check((ni["width"], ni["height"]) == (512, 128) and ni["mips"][-1]["w"] == 1, "non-square: 512x128 down to 1x1")

    names = ["None", "LODBias", "IntProperty"]
    props = bytearray(struct.pack("<iiiiiiBi", 1, 0, 2, 0, 4, 0, 0, 1) + struct.pack("<ii", 0, 0))
    check(X._zero_lod_bias(props, names) and struct.unpack_from("<i", props, 25)[0] == 0,
          "LODBias property set to 0 (the cooker dropped that many top mips)")
    check(not X._zero_lod_bias(bytearray(8), names), "no LODBias property: nothing changed")

    try:
        X.rebuild(ua[:40], ue, info, big, ub)
        check(False, "broken .uasset refused")
    except X.TexError:
        check(True, "broken .uasset refused")

    print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
