"""Gecookte Unreal Engine 4-textures (Texture2D, UE 4.20 t/m 4.27) lezen en op dezelfde grootte herschrijven.

Een gecookte texture bestaat uit <naam>.uasset (namen en export-groottes), <naam>.uexp (eigenschappen en de kleine
mips) en vaak <naam>.ubulk (de grote mips). Deze module heeft de .uasset niet nodig en verandert hem niet: de nieuwe
pixels hebben hetzelfde formaat, dezelfde afmetingen en evenveel mips als de oude, dus .uexp en .ubulk houden exact
dezelfde grootte en alle groottes en offsets in de .uasset blijven kloppen. Zelfde idee als gta_audio (nieuwe .uexp
met dezelfde grootte), maar hier past het altijd: een mip heeft een vaste grootte per formaat en afmeting.

Opbouw van de .uexp (gecontroleerd op echte gecookte 4.27-textures, zie tests/fixtures/ue4tex; 4.26 is gelijk):
  eigenschappen ... | 01 00 01 00 (strip-vlaggen UTexture, UTexture2D) | u32 bCooked = 1
  FName pixelformaat (8) | i64 SkipOffset = grootte van de .uasset + plek van de afsluitende FName in de .uexp
  u32 SizeX | u32 SizeY | u32 PackedData (aantal slices; bit 30 = OptData, bit 31 = cubemap)
  FString pixelformaat ('PF_DXT1', 'PF_BC7', 'PF_B8G8R8A8', ...) | [OptData: 8 bytes] | i32 FirstMip | i32 NumMips
  per mip: u32 bCooked = 1 | u32 bulk-vlaggen | i32 aantal bytes | i32 bytes op schijf | i64 offset
           [de bytes zelf als de mip in de .uexp staat] | i32 breedte | i32 hoogte | i32 diepte
  u32 bIsVirtual = 0 | FName None (8) | pakket-tag C1 83 2A 9E
Bulk-vlaggen: 0x0001 = data niet hier; 0x0100 = in de .ubulk; 0x10000 = offset geldt zoals hij er staat (anders moet
de grootte van .uasset + .uexp erbij); 0x0040 = hier in de .uexp (offset = grootte .uasset + plek in de .uexp).
Blokgecomprimeerde formaten (DXT/BC) houden de kleinste mips op 4x4.

parse() controleert dit alles streng (elke mip moet precies de grootte hebben die bij formaat en afmeting hoort) en
weigert met een duidelijke melding als iets afwijkt: liever geen texture dan een kapotte.
Bron voor de opbouw: Unreal Engine (Texture2D.cpp, TextureDerivedData.cpp) en matyalatte/UE4-DDS-Tools (MIT).
"""
from __future__ import annotations

import re
import struct

TAG = b"\xc1\x83\x2a\x9e"
MAX_SIDE = 16384
# pixelformaat -> Pillow-bcn-nummer + bytes per 4x4-blok, of ruwe kanaalvolgorde + bytes per pixel
FORMATS = {
    "PF_DXT1": {"bcn": 1, "block": 8},
    "PF_DXT3": {"bcn": 2, "block": 16},
    "PF_DXT5": {"bcn": 3, "block": 16},
    "PF_BC4": {"bcn": 4, "block": 8},
    "PF_BC5": {"bcn": 5, "block": 16},
    "PF_BC7": {"bcn": 7, "block": 16},
    "PF_B8G8R8A8": {"raw": "BGRA", "bpp": 4},
    "PF_R8G8B8A8": {"raw": "RGBA", "bpp": 4},
    "PF_G8": {"raw": "L", "bpp": 1},
}
WRITABLE = {"PF_DXT1", "PF_DXT5", "PF_BC4", "PF_BC5", "PF_BC7", "PF_B8G8R8A8", "PF_R8G8B8A8", "PF_G8"}
_FMT_RE = re.compile(rb"PF_[A-Za-z0-9_]{1,40}\x00")

F_AT_END, F_UNUSED, F_SEPARATE, F_OPTIONAL, F_SIZE64, F_NO_FIXUP = 0x1, 0x20, 0x100, 0x800, 0x2000, 0x10000
F_COMPRESSED = 0x2 | 0x10 | 0x200   # zlib / gzip / custom: bulkdata zelf gecomprimeerd (komt bij textures niet voor)


class TexError(Exception):
    pass


def mip_bytes(fmt: str, w: int, h: int) -> int:
    """Aantal bytes van één mip in dit formaat."""
    f = FORMATS[fmt]
    if "block" in f:
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * f["block"]
    return w * h * f["bpp"]


def looks_like_texture(uexp: bytes) -> bool:
    """Snelle voorselectie: heeft dit bestand de pakket-tag en ergens een pixelformaat-naam?"""
    return len(uexp) > 80 and uexp[-4:] == TAG and _FMT_RE.search(uexp) is not None


def parse(uexp: bytes, ubulk_size: int | None = None) -> dict:
    """Leest de texture-kop uit een gecookte .uexp. Gooit TexError als het geen (ondersteunde) Texture2D is.
    -> {'format', 'width', 'height', 'mips': [{'w', 'h', 'size', 'where', 'pos'}], 'uasset_size', 'ubulk_bytes',
        'readable', 'writable', 'reason'}; where = 'uexp' | 'ubulk'; pos = plek van de bytes in dat bestand."""
    if len(uexp) < 80 or uexp[-4:] != TAG:
        raise TexError("geen gecookt Unreal-bestand (pakket-tag aan het einde ontbreekt)")
    last = None
    for m in _FMT_RE.finditer(uexp):
        try:
            return _parse_at(uexp, m.start(), len(m.group(0)), ubulk_size)
        except TexError as e:
            last = e
        except struct.error:
            last = TexError("onbekende opbouw: texture-kop afgekapt")
    raise last or TexError("geen texture (geen pixelformaat gevonden)")


def _parse_at(d: bytes, i: int, n: int, ubulk_size):
    s = i - 32                                            # begin van de FName van het pixelformaat
    if s < 8 or struct.unpack_from("<i", d, i - 4)[0] != n:
        raise TexError("geen texture (naam van het pixelformaat staat niet in een texture-kop)")
    if d[s - 7] or d[s - 5] or d[s - 4:s] != b"\x01\x00\x00\x00":
        raise TexError("onbekende opbouw: strip-vlaggen en bCooked niet gevonden voor de texture-kop")
    skip = struct.unpack_from("<q", d, s + 8)[0]
    w0, h0, packed = struct.unpack_from("<III", d, s + 16)
    fmt = d[i:i + n - 1].decode("ascii")
    if packed & (1 << 31):
        raise TexError("cubemap: niet ondersteund")
    if packed & 0x3FFFFFFF != 1:
        raise TexError("volume- of array-texture: niet ondersteund")
    q = i + n
    if packed & (1 << 30):
        q += 8                                            # OptData (ExtData, NumMipsInTail)
    _first, nmips = struct.unpack_from("<ii", d, q)
    q += 8
    mip_start = q
    if not 1 <= nmips <= 16 or not (0 < w0 <= MAX_SIDE and 0 < h0 <= MAX_SIDE):
        raise TexError("onbekende opbouw: aantal mips of afmetingen kloppen niet")
    end = len(d) - 16                                     # bIsVirtual + FName None + tag
    mips = []
    for k in range(nmips):
        cooked, flags = struct.unpack_from("<II", d, q)
        q += 8
        if cooked != 1:
            raise TexError(f"onbekende opbouw: mip {k} begint niet met bCooked")
        if flags & F_SIZE64:
            count, disk = struct.unpack_from("<qq", d, q)
            q += 16
        else:
            count, disk = struct.unpack_from("<ii", d, q)
            q += 8
        off = struct.unpack_from("<q", d, q)[0]
        q += 8
        if count != disk or count < 0 or flags & F_COMPRESSED:
            raise TexError(f"mip {k}: gecomprimeerde bulkdata wordt niet ondersteund")
        if flags & F_UNUSED:
            where, pos = "none", 0
        elif not flags & F_AT_END:
            where, pos = "uexp", q
            q += count
        elif flags & F_OPTIONAL:
            where, pos = "uptnl", off
        elif flags & F_SEPARATE:
            where, pos = "ubulk", off
        else:
            raise TexError(f"mip {k}: data aan het einde van het pakket wordt niet ondersteund")
        if q + 12 > end:
            raise TexError("onbekende opbouw: mips lopen voorbij het einde van het bestand")
        mw, mh, md = struct.unpack_from("<iii", d, q)
        q += 12
        if md != 1 or not (0 < mw <= MAX_SIDE and 0 < mh <= MAX_SIDE):
            raise TexError(f"onbekende opbouw: afmetingen van mip {k} kloppen niet")
        mips.append({"w": mw, "h": mh, "size": count, "where": where, "pos": pos, "flags": flags, "offset": off})
    if q != end or struct.unpack_from("<I", d, q)[0] != 0:
        raise TexError("onbekende opbouw: einde van de texture-kop niet gevonden (een virtuele texture wordt niet ondersteund)")
    uasset_size = skip - (q + 4)
    if not 0 < uasset_size < (64 << 20):
        raise TexError("onbekende opbouw: SkipOffset klopt niet")
    for k, m in enumerate(mips):
        if m["where"] == "uexp" and m["offset"] != uasset_size + m["pos"]:
            raise TexError(f"onbekende opbouw: offset van mip {k} klopt niet")
        if m["where"] == "ubulk" and not m["flags"] & F_NO_FIXUP:
            m["pos"] = m["offset"] + uasset_size + len(d)   # oudere engines: offset telt vanaf het einde van de .uexp
        if k and (m["w"] > mips[k - 1]["w"] or m["h"] > mips[k - 1]["h"]):
            raise TexError("onbekende opbouw: mips worden niet kleiner")
    info = {"format": fmt, "width": mips[0]["w"], "height": mips[0]["h"], "uasset_size": uasset_size,
            "readable": fmt in FORMATS, "writable": False, "reason": "",
            "layout": {"head": s, "fmt_at": i - 4, "mips_at": mip_start, "end": end,
                       "flags": [m["flags"] for m in mips]}}
    if fmt in FORMATS:
        for k, m in enumerate(mips):
            if m["where"] != "none" and m["size"] != mip_bytes(fmt, m["w"], m["h"]):
                raise TexError(f"mip {k}: {m['size']} bytes, verwacht {mip_bytes(fmt, m['w'], m['h'])}")
    bulk = [m for m in mips if m["where"] == "ubulk"]
    info["ubulk_bytes"] = sum(m["size"] for m in bulk)
    for k, m in enumerate(bulk):
        if m["pos"] < 0 or (ubulk_size is not None and m["pos"] + m["size"] > ubulk_size):
            raise TexError("de .ubulk hoort niet bij deze texture (mip valt buiten het bestand)")
    for a in bulk:
        for b in bulk:
            if a is not b and a["pos"] < b["pos"] + b["size"] and b["pos"] < a["pos"] + a["size"]:
                raise TexError("onbekende opbouw: mips in de .ubulk overlappen")
    if fmt not in FORMATS:
        info["reason"] = f"pixelformaat {fmt} kan ModLab niet lezen"
    elif fmt not in WRITABLE:
        info["reason"] = f"pixelformaat {fmt} kan ModLab niet schrijven"
    elif any(m["where"] in ("uptnl", "none") for m in mips):
        info["reason"] = "texture met optionele of weggelaten mips: niet ondersteund"
    else:
        info["writable"] = True
    info["mips"] = [{k: m[k] for k in ("w", "h", "size", "where", "pos")} for m in mips]
    return info


def mip_data(uexp, info, ubulk, k):
    """De bytes van één mip, zoals ze in het bestand staan."""
    m = info["mips"][k]
    if m["where"] == "uexp":
        return uexp[m["pos"]:m["pos"] + m["size"]]
    if m["where"] == "ubulk":
        if ubulk is None:
            raise TexError("de grote mips van deze texture staan in de .ubulk: die ontbreekt")
        if m["pos"] + m["size"] > len(ubulk):
            raise TexError("de .ubulk hoort niet bij deze texture (mip valt buiten het bestand)")
        return ubulk[m["pos"]:m["pos"] + m["size"]]
    raise TexError("deze mip heeft geen data in de .uexp of .ubulk")


def pick_mip(info: dict, max_side: int | None, have_ubulk: bool = True) -> int:
    """Kleinste mip die nog minstens max_side groot is (None = de grootste), en waarvan we de data hebben."""
    ok = [k for k, m in enumerate(info["mips"]) if m["where"] == "uexp" or (m["where"] == "ubulk" and have_ubulk)]
    if not ok:
        raise TexError("de grote mips van deze texture staan in de .ubulk: die ontbreekt")
    if max_side:
        big = [k for k in ok if max(info["mips"][k]["w"], info["mips"][k]["h"]) >= max_side]
        if big:
            return big[-1]
    return ok[0]


def decode(uexp: bytes, info: dict, ubulk: bytes | None = None, mip: int = 0):
    """-> PIL.Image (RGBA) van één mip."""
    from PIL import Image
    if not info.get("readable"):
        raise TexError(info.get("reason") or "pixelformaat niet leesbaar")
    m = info["mips"][mip]
    raw = bytes(mip_data(uexp, info, ubulk, mip))
    f = FORMATS[info["format"]]
    w, h = m["w"], m["h"]
    if "raw" in f:
        if f["raw"] == "L":
            return Image.frombytes("L", (w, h), raw).convert("RGBA")
        return Image.frombytes("RGBA", (w, h), raw, "raw", f["raw"])
    pw, ph = max(4, (w + 3) // 4 * 4), max(4, (h + 3) // 4 * 4)
    mode = {4: "L", 5: "RGB"}.get(f["bcn"], "RGBA")
    img = Image.frombytes(mode, (pw, ph), raw, "bcn", f["bcn"]).convert("RGBA")
    return img.crop((0, 0, w, h)) if (pw, ph) != (w, h) else img


def encode(img, fmt: str) -> bytes:
    """Eén mip coderen in het formaat van de texture (PIL-afbeelding, wordt RGBA)."""
    import numpy as np
    if fmt not in WRITABLE:
        raise TexError(f"pixelformaat {fmt} kan ModLab niet schrijven")
    f = FORMATS[fmt]
    img = img.convert("RGBA")
    w, h = img.size
    if "raw" in f:
        if f["raw"] == "L":
            return img.convert("L").tobytes()
        return img.tobytes("raw", f["raw"])
    import etcpak
    a = np.asarray(img, dtype=np.uint8)
    pw, ph = max(4, (w + 3) // 4 * 4), max(4, (h + 3) // 4 * 4)
    if (pw, ph) != (w, h):
        a = np.pad(a, ((0, ph - h), (0, pw - w), (0, 0)), mode="edge")
    raw = np.ascontiguousarray(a).tobytes()
    n = f["bcn"]
    if n == 1:
        return etcpak.compress_bc1(raw, pw, ph)
    if n == 3:
        return etcpak.compress_bc3(raw, pw, ph)
    if n == 4:
        return etcpak.compress_bc4(raw, pw, ph)
    if n == 5:
        return etcpak.compress_bc5(raw, pw, ph)
    return etcpak.compress_bc7(raw, pw, ph, None)


def replace(uexp: bytes, info: dict, img, ubulk: bytes | None = None, progress=None):
    """Alle mips vervangen door img (PIL, zelfde afmetingen als mip 0); kleinere mips worden telkens uit de vorige
    verkleind. -> (nieuwe .uexp, nieuwe .ubulk of None), allebei exact even groot als het origineel."""
    from PIL import Image
    if not info.get("writable"):
        raise TexError(info.get("reason") or "deze texture kan ModLab niet schrijven")
    if img.size != (info["width"], info["height"]):
        raise TexError(f"afbeelding moet {info['width']}x{info['height']} zijn (nu {img.size[0]}x{img.size[1]})")
    if info["ubulk_bytes"] and ubulk is None:
        raise TexError("de grote mips van deze texture staan in de .ubulk: die ontbreekt")
    out_x = bytearray(uexp)
    out_b = bytearray(ubulk) if ubulk is not None and info["ubulk_bytes"] else None
    cur = img.convert("RGBA")
    for k, m in enumerate(info["mips"]):
        if cur.size != (m["w"], m["h"]):
            cur = cur.resize((m["w"], m["h"]), Image.LANCZOS)
        data = encode(cur, info["format"])
        if len(data) != m["size"]:
            raise TexError(f"mip {k}: {len(data)} bytes, verwacht {m['size']}")
        tgt = out_x if m["where"] == "uexp" else out_b
        if m["pos"] + m["size"] > len(tgt):
            raise TexError("de .ubulk hoort niet bij deze texture (mip valt buiten het bestand)")
        tgt[m["pos"]:m["pos"] + m["size"]] = data
        if progress:
            progress(k + 1, len(info["mips"]))
    assert len(out_x) == len(uexp) and (out_b is None or len(out_b) == len(ubulk))
    return bytes(out_x), (bytes(out_b) if out_b is not None else None)


def mip_chain(w: int, h: int) -> list[tuple[int, int]]:
    """Afmetingen van alle mips van w x h tot 1 x 1 (zoals de engine ze maakt)."""
    out = [(w, h)]
    while out[-1] != (1, 1):
        a, b = out[-1]
        out.append((max(1, a // 2), max(1, b // 2)))
    return out


def _zero_lod_bias(props: bytearray, names: list) -> bool:
    """LODBias (IntProperty) in de eigenschappen op 0 zetten. De cooker laat de grootste LODBias mips weg; een nieuwe,
    grotere texture moet volledig laden, ook als de engine de bias bij het laden nog eens toepast."""
    try:
        lod, ip = names.index("LODBias"), names.index("IntProperty")
    except ValueError:
        return False
    tag = struct.pack("<iiiiiiB", lod, 0, ip, 0, 4, 0, 0)
    at = props.find(tag)
    if at < 0:
        return False
    struct.pack_into("<i", props, at + len(tag), 0)
    return True


def rebuild(uasset: bytes, uexp: bytes, info: dict, img, ubulk: bytes | None = None, progress=None, *, keep=None, encoder=None,
            shrink=None):
    """Texture op een NIEUWE grootte schrijven (bv. 4 keer zo groot na opschalen), zelfde pixelformaat.

    Anders dan replace() veranderen .uexp en .ubulk hier van grootte, dus ook de .uasset: de grootte van de export
    (SerialSize) en BulkDataStartOffset worden bijgewerkt, net als in ue4de. De mip-indeling volgt het origineel:
    evenveel kleine mips in de .uexp als in de bron, de rest in de .ubulk met dezelfde bulk-vlaggen (had de bron geen
    .ubulk, dan blijft alles in de .uexp). LODBias in de eigenschappen wordt 0 (zie _zero_lod_bias). img = PIL-afbeelding van mip 0 op de nieuwe grootte; kleinere mips worden
    telkens uit de vorige verkleind. -> (nieuwe .uasset, nieuwe .uexp, nieuwe .ubulk of None).
    keep = {(breedte, hoogte): bytes} van mips die al klaar zijn; encoder(img, formaat) en shrink(img, grootte) vervangen
    encode() en LANCZOS (zie gta_texcolour)."""
    from PIL import Image
    from plugins import ue4asset, ue4de
    if not info.get("writable"):
        raise TexError(info.get("reason") or "deze texture kan ModLab niet schrijven")
    lay = info.get("layout")
    if not lay:
        raise TexError("texture-kop zonder indeling: lees hem opnieuw met parse()")
    w, h = img.size
    if not (0 < w <= MAX_SIDE and 0 < h <= MAX_SIDE):
        raise TexError(f"afbeelding {w}x{h} is te groot (hoogstens {MAX_SIDE})")
    try:
        one = ue4de._single_export(uasset, uexp)
    except (ue4de.DEError, ue4asset.AssetError, struct.error) as e:
        raise TexError(f".uasset: {e}")
    if not one:
        raise TexError(".uasset bevat meer dan één export: niet ondersteund")
    names, _cls, _start, _size, header, size_at, bulk_at = one
    if header != info["uasset_size"]:
        raise TexError(".uasset hoort niet bij deze .uexp (kopgrootte verschilt)")
    old = info["mips"]
    flags = lay["flags"]
    inline_n = sum(1 for m in old if m["where"] == "uexp")
    bulk_flag = next((f for f, m in zip(flags, old) if m["where"] == "ubulk"), None)
    inline_flag = next((f for f, m in zip(flags, old) if m["where"] == "uexp"), None)
    if inline_flag is None:
        inline_flag = 0x40                      # BULKDATA_ForceInlinePayload: kleinste mips in de .uexp
    dims = mip_chain(w, h)
    if bulk_flag is None:
        inline_n = len(dims)
    inline_n = min(inline_n, len(dims))
    fmt = info["format"]

    # pixels: elke mip uit de vorige verkleinen
    keep, encoder = keep or {}, encoder or encode
    shrink = shrink or (lambda im, size: im.resize(size, Image.LANCZOS))
    datas, cur = [], img.convert("RGBA")
    for k, (mw, mh) in enumerate(dims):
        if (mw, mh) in keep:
            datas.append(bytes(keep[mw, mh]))
        else:
            if cur.size != (mw, mh):
                cur = shrink(cur, (mw, mh))
            datas.append(encoder(cur, fmt))
        if len(datas[-1]) != mip_bytes(fmt, mw, mh):
            raise TexError(f"mip {k}: verkeerde grootte na coderen")
        if progress:
            progress(k + 1, len(dims))

    d = uexp
    head = lay["head"]
    tail = d[lay["end"]:]                                # bIsVirtual + FName None + pakket-tag
    first_bulk = len(dims) - inline_n

    def build(uexp_len):
        out = bytearray(d[:head + 8])                     # eigenschappen + FName pixelformaat
        _zero_lod_bias(out, names)
        out += struct.pack("<q", 0)                       # SkipOffset, hieronder ingevuld
        packed = struct.unpack_from("<I", d, head + 24)[0]
        out += struct.pack("<III", w, h, packed)
        out += d[head + 28:lay["mips_at"] - 8]            # FString pixelformaat + eventuele OptData
        out += struct.pack("<ii", 0, len(dims))
        bulk = bytearray()
        for k, ((mw, mh), data) in enumerate(zip(dims, datas)):
            fl = bulk_flag if k < first_bulk else inline_flag
            out += struct.pack("<II", 1, fl)
            if fl & F_SIZE64:
                out += struct.pack("<qq", len(data), len(data))
            else:
                out += struct.pack("<ii", len(data), len(data))
            if k < first_bulk:
                pos = len(bulk)
                off = pos if fl & F_NO_FIXUP else pos - header - uexp_len
                out += struct.pack("<q", off)
                bulk += data
            else:
                out += struct.pack("<q", header + len(out) + 8)
                out += data
            out += struct.pack("<iii", mw, mh, 1)
        end = len(out)
        out += tail
        struct.pack_into("<q", out, head + 8, header + end + 4)
        return out, bulk

    new_x, new_b = build(0)
    if bulk_flag is not None and not bulk_flag & F_NO_FIXUP:
        new_x, new_b = build(len(new_x))                # offsets tellen vanaf het einde van de .uexp
    new_u = ue4de._resized(uasset, size_at, bulk_at, header, new_x)
    check = parse(bytes(new_x), len(new_b) if new_b else None)
    if (check["width"], check["height"], len(check["mips"])) != (w, h, len(dims)):
        raise TexError("controle van de nieuwe texture mislukt")
    return new_u, bytes(new_x), (bytes(new_b) if first_bulk else None)
