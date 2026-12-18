"""Texturen uit een GTA V-texturenwoordenboek (.ytd, of het woordenboek dat in een .yft/.ydr zit) -> DDS en PNG.

Een woordenboek is een lijst van texturen; per textuur: naam, breedte, hoogte, formaat (DXT1/3/5, ATI1/2, BC7 of
onverpakt), aantal mip-niveaus en de pixels van alle niveaus achter elkaar. DDS-uitvoer bevat alle niveaus,
ongewijzigd; PNG wordt uit het grootste niveau gemaakt (met Pillow).
"""
from __future__ import annotations

import io
import struct

from . import rsc

# D3DFORMAT-nummers en FourCC's zoals ze in de textuur staan
A8R8G8B8, X8R8G8B8, A1R5G5B5, A8, A8B8G8R8, L8 = 21, 22, 25, 28, 32, 50
DXT1, DXT3, DXT5 = 0x31545844, 0x33545844, 0x35545844
ATI1, ATI2, BC7 = 0x31495441, 0x32495441, 0x20374342
NAMES = {A8R8G8B8: "A8R8G8B8", X8R8G8B8: "X8R8G8B8", A1R5G5B5: "A1R5G5B5", A8: "A8", A8B8G8R8: "A8B8G8R8", L8: "L8",
         DXT1: "DXT1", DXT3: "DXT3", DXT5: "DXT5", ATI1: "ATI1", ATI2: "ATI2", BC7: "BC7"}
BLOCK = {DXT1: 8, ATI1: 8, DXT3: 16, DXT5: 16, ATI2: 16, BC7: 16}
BPP = {A8R8G8B8: 4, X8R8G8B8: 4, A8B8G8R8: 4, A1R5G5B5: 2, A8: 1, L8: 1}
MAX_DIM = 16384
MAX_TEXTURES = 4096


def level_size(fmt: int, w: int, h: int) -> int:
    if fmt in BLOCK:
        return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * BLOCK[fmt]
    return w * h * BPP[fmt]


class Texture:
    __slots__ = ("name", "width", "height", "format", "levels", "data")

    def __init__(self, name, width, height, fmt, levels, data):
        self.name, self.width, self.height, self.format, self.levels, self.data = name, width, height, fmt, levels, data

    @property
    def format_name(self) -> str:
        return NAMES.get(self.format, f"0x{self.format:X}")

    @property
    def supported(self) -> bool:
        return self.format in NAMES and self.data is not None

    def level(self, i: int = 0) -> bytes:
        """Pixels van één mip-niveau (0 = grootste)."""
        w, h, o = self.width, self.height, 0
        for _ in range(i):
            o += level_size(self.format, w, h)
            w, h = max(1, w // 2), max(1, h // 2)
        return bytes(self.data[o:o + level_size(self.format, w, h)])

    def dds(self, levels=None) -> bytes:
        """Compleet .dds-bestand (alle niveaus, of de eerste `levels`)."""
        if not self.supported:
            raise rsc.RscError(f"textuur {self.name}: formaat {self.format_name} wordt niet ondersteund")
        n = max(1, min(levels or self.levels, self.levels))
        size, w, h = 0, self.width, self.height
        for _ in range(n):
            size += level_size(self.format, w, h)
            w, h = max(1, w // 2), max(1, h // 2)
        fmt = self.format
        flags = 0x1 | 0x2 | 0x4 | 0x1000 | (0x20000 if n > 1 else 0)
        caps = 0x1000 | (0x400008 if n > 1 else 0)
        ext = b""
        if fmt in BLOCK:
            flags |= 0x80000
            pitch = level_size(fmt, self.width, self.height)
            if fmt == BC7:
                pf = struct.pack("<II4sIIIII", 32, 0x4, b"DX10", 0, 0, 0, 0, 0)
                ext = struct.pack("<IIIII", 98, 3, 0, 1, 0)       # DXGI_FORMAT_BC7_UNORM, 2D-textuur
            else:
                pf = struct.pack("<III5I", 32, 0x4, fmt, 0, 0, 0, 0, 0)
        else:
            flags |= 0x8
            pitch = self.width * BPP[fmt]
            masks = {A8R8G8B8: (0x41, 32, 0xFF0000, 0xFF00, 0xFF, 0xFF000000),
                     X8R8G8B8: (0x40, 32, 0xFF0000, 0xFF00, 0xFF, 0),
                     A8B8G8R8: (0x41, 32, 0xFF, 0xFF00, 0xFF0000, 0xFF000000),
                     A1R5G5B5: (0x41, 16, 0x7C00, 0x3E0, 0x1F, 0x8000),
                     A8: (0x2, 8, 0, 0, 0, 0xFF), L8: (0x20000, 8, 0xFF, 0, 0, 0)}[fmt]
            pf = struct.pack("<II4sIIIII", 32, masks[0], b"\0\0\0\0", *masks[1:])
        head = struct.pack("<4sIIIIIII", b"DDS ", 124, flags, self.height, self.width, pitch, 0, n) + bytes(44) \
            + pf + struct.pack("<IIIII", caps, 0, 0, 0, 0)
        return head + ext + bytes(self.data[:size])

    def image(self, max_size=None):
        """Grootste niveau als Pillow-afbeelding (RGBA). max_size: verkleinen tot die langste zijde."""
        from PIL import Image

        if not self.supported:
            raise rsc.RscError(f"textuur {self.name}: formaat {self.format_name} wordt niet ondersteund")
        fmt, w, h = self.format, self.width, self.height
        lvl = 0
        if max_size and fmt in BLOCK:      # voor een kleine voorbeeldweergave volstaat een kleiner mip-niveau
            while lvl + 1 < self.levels and max(w, h) // 2 >= max_size and min(w, h) // 2 >= 4:
                lvl, w, h = lvl + 1, w // 2, h // 2
        px = self.level(lvl)
        if len(px) < level_size(fmt, w, h):
            raise rsc.RscError(f"textuur {self.name}: pixels ontbreken")
        if fmt in BLOCK:
            one = Texture(self.name, w, h, fmt, 1, px)
            try:
                im = Image.open(io.BytesIO(one.dds(1)))
                im.load()
            except Exception as e:  # noqa: BLE001  Pillow kent dit formaat niet in deze versie
                raise rsc.RscError(f"textuur {self.name}: {self.format_name} niet te lezen: {e}")
            im = im.convert("RGBA")
        elif fmt in (A8R8G8B8, X8R8G8B8):
            im = Image.frombuffer("RGBA", (w, h), px, "raw", "BGRA", 0, 1)
            if fmt == X8R8G8B8:
                im.putalpha(255)
        elif fmt == A8B8G8R8:
            im = Image.frombuffer("RGBA", (w, h), px, "raw", "RGBA", 0, 1)
        elif fmt == A1R5G5B5:
            im = Image.frombuffer("RGBA", (w, h), px, "raw", "BGRA;15", 0, 1)
        elif fmt == A8:
            a = Image.frombuffer("L", (w, h), px, "raw", "L", 0, 1)
            im = Image.merge("RGBA", (a.point(lambda _: 255),) * 3 + (a,))
        else:
            im = Image.frombuffer("L", (w, h), px, "raw", "L", 0, 1).convert("RGBA")
        if max_size and max(im.size) > max_size:
            im.thumbnail((max_size, max_size))
        return im

    def png(self, max_size=None) -> bytes:
        out = io.BytesIO()
        self.image(max_size).save(out, "PNG")
        return out.getvalue()

    def info(self) -> dict:
        return {"name": self.name, "width": self.width, "height": self.height, "format": self.format_name,
                "levels": self.levels, "supported": self.supported}


def read_texture(res: rsc.Resource, ptr: int, with_data: bool = True):
    """Eén textuur op adres ptr (of None als daar geen pixels bij horen: een verwijzing op naam)."""
    name = res.string(res.u64(ptr + 0x28))
    w, h, _depth, _stride, fmt = res.unpack("HHHHI", ptr + 0x50)
    levels = res.u8(ptr + 0x5D)
    dp = res.u64(ptr + 0x70)
    if not dp or not w or not h:
        return Texture(name, w, h, fmt, levels, None)
    if w > MAX_DIM or h > MAX_DIM:
        raise rsc.RscError(f"textuur {name}: ongeldige afmetingen")
    data = None
    if with_data and (fmt in BLOCK or fmt in BPP):
        size, lw, lh, n = 0, w, h, 0
        for _ in range(max(1, levels)):
            s = level_size(fmt, lw, lh)
            if not res.valid(dp, size + s):      # mods hebben soms minder niveaus dan de kop zegt
                break
            size, n = size + s, n + 1
            lw, lh = max(1, lw // 2), max(1, lh // 2)
        if n:
            data, levels = res.view(dp, size), n
    return Texture(name, w, h, fmt, max(1, levels), data)


def read_dictionary(res: rsc.Resource, ptr: int = rsc.SYSTEM, with_data: bool = True) -> list:
    """Alle texturen van een woordenboek op adres ptr (standaard: het begin van een .ytd)."""
    tp, count = res.list64(ptr + 0x30)
    if count > MAX_TEXTURES:
        raise rsc.RscError("ongeldig aantal texturen")
    out = []
    for p in res.pointers(tp, count):
        if p:
            out.append(read_texture(res, p, with_data))
    return out


def load_ytd(res: rsc.Resource, with_data: bool = True) -> list:
    if res.version == rsc.GEN9["ytd"]:
        raise rsc.RscError("dit is een .ytd van GTA V Enhanced (gen9): alleen Legacy wordt ondersteund")
    if res.version != rsc.VERSIONS["ytd"]:
        raise rsc.RscError(f"geen .ytd van GTA V: resource-versie {res.version}")
    return read_dictionary(res, rsc.SYSTEM, with_data)
