"""RSC7-resource van GTA V (.yft, .ytd, .ydr, ...): uitpakken en structuren lezen via pointers.

Een resource bestaat uit twee stukken geheugen die achter elkaar in het bestand staan (met raw deflate ingepakt):
  - systeem  (structuren, namen, in een yft ook de punten en driehoeken), pointers 0x5000_0000 + positie
  - grafisch (pixels van texturen),                                       pointers 0x6000_0000 + positie
De grootte van beide stukken zit in twee vlaggen-getallen. Die staan in een los bestand in de kop
('RSC7', versie, systeemvlaggen, grafische vlaggen) en in een RPF-archief in de inhoudstabel.
"""
from __future__ import annotations

import struct
import zlib

MAGIC = b"RSC7"
SYSTEM, GRAPHICS = 0x50000000, 0x60000000
MAX_SIZE = 768 << 20          # grens op wat één resource uitgepakt mag zijn (bescherming tegen een deflate-bom)
# versies van GTA V Legacy; Enhanced (gen9) gebruikt andere structuren
VERSIONS = {"yft": 162, "ytd": 13, "ydr": 165, "ydd": 165}
GEN9 = {"yft": 171, "ytd": 5, "ydr": 159, "ydd": 159}


class RscError(Exception):
    pass


def flags_size(flags: int) -> int:
    """Aantal bytes van een stuk, uit zijn vlaggen."""
    n = ((flags >> 27) & 1) | (((flags >> 26) & 1) << 1) | (((flags >> 25) & 1) << 2) | (((flags >> 24) & 1) << 3)
    n += ((flags >> 17) & 0x7F) << 4
    n += ((flags >> 11) & 0x3F) << 5
    n += ((flags >> 7) & 0xF) << 6
    n += ((flags >> 5) & 0x3) << 7
    n += ((flags >> 4) & 0x1) << 8
    return (0x200 << (flags & 0xF)) * n


def flags_version(sys_flags: int, gfx_flags: int) -> int:
    return (((sys_flags >> 28) & 0xF) << 4) | ((gfx_flags >> 28) & 0xF)


def header(sys_flags: int, gfx_flags: int) -> bytes:
    """Kop van een los resource-bestand, zoals OpenIV die schrijft bij uitpakken."""
    return MAGIC + struct.pack("<III", flags_version(sys_flags, gfx_flags), sys_flags, gfx_flags)


def inflate(comp: bytes, limit: int) -> bytes:
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(comp, limit + 1)
    except zlib.error as e:
        raise RscError(f"resource is niet uit te pakken: {e}")
    if len(out) > limit:
        raise RscError("resource is groter dan zijn kop aangeeft")
    return out


class Resource:
    """Uitgepakte resource. Lezen gaat met pointers (0x5.../0x6...); een ongeldige pointer geeft RscError."""

    def __init__(self, data: bytes, sys_size: int, gfx_size: int, version: int):
        self.data, self.sys_size, self.gfx_size, self.version = data, sys_size, gfx_size, version

    @classmethod
    def from_parts(cls, comp: bytes, sys_flags: int, gfx_flags: int):
        ss, gs = flags_size(sys_flags), flags_size(gfx_flags)
        if ss + gs > MAX_SIZE:
            raise RscError("resource is te groot om in te lezen")
        data = inflate(comp, ss + gs)
        if len(data) < ss:
            raise RscError("resource is afgekapt")
        return cls(data, ss, len(data) - ss, flags_version(sys_flags, gfx_flags))

    @classmethod
    def from_file(cls, raw: bytes):
        """Los bestand met RSC7-kop (uitgepakt met OpenIV of door rpf.Archive.read)."""
        if len(raw) < 16 or raw[:4] != MAGIC:
            raise RscError("geen RSC7-resource: de kop ontbreekt")
        _, sys_flags, gfx_flags = struct.unpack_from("<III", raw, 4)
        return cls.from_parts(raw[16:], sys_flags, gfx_flags)

    # ---------------------------------------------------------------- adressen
    def off(self, ptr: int, n: int = 1) -> int:
        seg, pos = ptr & 0xF0000000, ptr & 0x0FFFFFFF
        if ptr >> 32:
            raise RscError(f"ongeldige pointer 0x{ptr:X}")
        if seg == SYSTEM and pos + n <= self.sys_size:
            return pos
        if seg == GRAPHICS and pos + n <= self.gfx_size:
            return self.sys_size + pos
        raise RscError(f"ongeldige pointer 0x{ptr:X}")

    def valid(self, ptr: int, n: int = 1) -> bool:
        try:
            self.off(ptr, n)
            return True
        except RscError:
            return False

    def bytes(self, ptr: int, n: int) -> bytes:
        o = self.off(ptr, n)
        return self.data[o:o + n]

    def view(self, ptr: int, n: int) -> memoryview:
        o = self.off(ptr, n)
        return memoryview(self.data)[o:o + n]

    def unpack(self, fmt: str, ptr: int):
        return struct.unpack_from("<" + fmt, self.data, self.off(ptr, struct.calcsize("<" + fmt)))

    def u8(self, ptr):
        return self.data[self.off(ptr, 1)]

    def u16(self, ptr):
        return self.unpack("H", ptr)[0]

    def u32(self, ptr):
        return self.unpack("I", ptr)[0]

    def u64(self, ptr):
        return self.unpack("Q", ptr)[0]

    def f32(self, ptr):
        return self.unpack("f", ptr)[0]

    def string(self, ptr: int, limit: int = 256) -> str:
        """Tekst tot de eerste nul; lege tekst bij pointer 0."""
        if not ptr:
            return ""
        o = self.off(ptr)
        end = self.data.find(b"\0", o, o + limit)
        if end < 0:
            end = min(o + limit, len(self.data))
        raw = self.data[o:end]
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:      # namen uit modeltools staan vaak in de Windows-codepagina
            return raw.decode("cp1252", "replace")

    def pointers(self, ptr: int, count: int) -> list:
        """Rij van `count` pointers (u64)."""
        if not ptr or count <= 0:
            return []
        if count > 65536:
            raise RscError("ongeldig aantal in een lijst")
        return list(self.unpack(f"{count}Q", ptr))

    def list64(self, ptr: int):
        """Kop van een lijst op adres ptr: (pointer naar de rij, aantal)."""
        p, count, _cap = self.unpack("QHH", ptr)
        return p, count
