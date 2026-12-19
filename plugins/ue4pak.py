"""Unreal Engine 4 .pak lezen (versie 3 t/m 11, zonder versleuteling) en kleine pak-mods schrijven.

Gebruikt door de GTA Trilogy DE-plugins: de klassieke datafiles (handling.cfg, weapon.dat, ...) zitten als gewone
bestanden in pakchunk0-WindowsNoEditor.pak. Een mod is een kleine pak met dezelfde paden, met een naam die op _P.pak
eindigt, in Content/Paks/~mods: die wordt na de basis-pak geladen en wint.

Lezen werkt op elk bestandsobject met seek/read (lokaal of SMB): alleen de footer, de index en de gevraagde bestanden
worden gelezen, nooit de hele pak (die is tot 20 GB). Compressie: geen, zlib of Oodle (Oodle via plugins/oodle.py: de
officiële bibliotheek wordt bij het eerste gebruik gedownload en gecontroleerd; lukt dat niet, dan een duidelijke fout).

Schrijven: versie 3, zonder compressie en zonder versleuteling, met de datamap als mount: hetzelfde formaat als
bestaande werkende data-mods voor de Definitive Edition. Grote paks (bv. een kaart-texture van 100 MB) kunnen
streamend naar een bestand: write_pak(files, out=bestand), met per bestand bytes of een functie die de bytes geeft.
"""
from __future__ import annotations

import hashlib
import io
import struct
import zlib

MAGIC = 0x5A6F12E1
MAX_INDEX = 256 << 20


class PakError(Exception):
    pass


class _R:
    """Kleine lezer over bytes."""

    def __init__(self, b: bytes):
        self.b, self.i = b, 0

    def take(self, n):
        if self.i + n > len(self.b):
            raise PakError("index afgekapt")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def u8(self):
        return self.take(1)[0]

    def i32(self):
        return struct.unpack("<i", self.take(4))[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def i64(self):
        return struct.unpack("<q", self.take(8))[0]

    def u64(self):
        return struct.unpack("<Q", self.take(8))[0]

    def fstring(self):
        n = self.i32()
        if n == 0:
            return ""
        if n > 0:
            if n > 65536:
                raise PakError("ongeldige tekst in index")
            return self.take(n)[:-1].decode("utf-8", "replace")
        n = -n
        if n > 65536:
            raise PakError("ongeldige tekst in index")
        return self.take(n * 2)[:-2].decode("utf-16-le", "replace")


# Eerste twee bytes van een Oodle-blok: laagste vier bits 0xC, daarna het type decoder (Kraken 6, Mermaid 10, Selkie 11,
# Leviathan 12, Hydra 5 ...). Daarmee vindt read() de echte start van het blok terug als de kopgrootte afwijkt.
_OODLE_TYPES = {5, 6, 7, 8, 9, 10, 11, 12}


def _oodle_head(b: bytes) -> bool:
    return len(b) >= 2 and (b[0] & 0x0F) == 0x0C and (b[1] & 0x7F) in _OODLE_TYPES


class Entry:
    __slots__ = ("path", "offset", "size", "usize", "method", "blocks", "encrypted", "block_size", "header")

    def __init__(self, path, offset, size, usize, method, blocks, encrypted, block_size, header):
        self.path, self.offset, self.size, self.usize = path, offset, size, usize
        self.method, self.blocks, self.encrypted, self.block_size = method, blocks, encrypted, block_size
        self.header = header  # bytes van de entry-kop in het bestand vóór de data (voor relatieve blokken)


def _entry_header_size(version, compressed, nblocks):
    n = 8 + 8 + 8 + 4 + 20  # offset, size, usize, methode, sha1
    if version >= 3 and compressed:
        n += 4 + 16 * nblocks
    if version >= 3:
        n += 1 + 4  # flags + blokgrootte
    return n


def _read_entry(r: _R, version, methods):
    """Gewone (niet-gecodeerde) FPakEntry; geeft (offset, size, usize, methode, blokken, versleuteld, blokgrootte)."""
    offset, size, usize = r.i64(), r.i64(), r.i64()
    if version >= 8:
        mi = r.u32() if version > 8 else r.u8()
        method = "" if mi == 0 else (methods[mi - 1] if mi - 1 < len(methods) else f"#{mi}")
    else:
        mi = r.i32()
        method = {0: "", 1: "Zlib", 2: "Gzip", 4: "Oodle"}.get(mi, f"#{mi}")
    if version <= 1:
        r.i64()  # timestamp
    r.take(20)
    blocks, enc, bs = [], False, 0
    if version >= 3:
        if method:
            for _ in range(r.u32()):
                blocks.append((r.i64(), r.i64()))
        enc = bool(r.u8() & 1)
        bs = r.u32()
    return offset, size, usize, method, blocks, enc, bs


class Pak:
    """Index van één .pak. f = open bestandsobject (rb, seekbaar). Bestanden lees je met read(pad)."""

    def __init__(self, f, file_size=None):
        self.f = f
        if file_size is None:
            f.seek(0, 2)
            file_size = f.tell()
        self.file_size = file_size
        self.entries: dict[str, Entry] = {}
        self._footer()
        self._index()

    # ---------------------------------------------------------------- footer + index
    def _footer(self):
        # Probeer de footer-maten van nieuw naar oud: v9+ (met frozen-index-byte) heeft 5 methodenamen van 32 bytes.
        for size, has_guid, has_names in ((221, True, True), (222, True, True), (61, True, False), (44, False, False)):
            if self.file_size < size:
                continue
            self.f.seek(self.file_size - size)
            b = self.f.read(size)
            pos = (16 + 1 if has_guid else 0)
            if size == 222:
                pos = 17
            magic, ver, io_, isz = struct.unpack("<IIqq", b[pos:pos + 24])
            if magic != MAGIC:
                continue
            self.version = ver
            self.encrypted_index = bool(b[16]) if has_guid else False
            self.key_guid = b[:16] if has_guid else bytes(16)
            self.index_offset, self.index_size = io_, isz
            self.methods = []
            if has_names:
                start = pos + 24 + 20 + (1 if size == 222 else 0)
                for i in range(5):
                    n = b[start + i * 32:start + (i + 1) * 32].split(b"\0", 1)[0]
                    if n:
                        self.methods.append(n.decode("ascii", "replace"))
            return
        raise PakError("geen geldige .pak (magic niet gevonden)")

    def _index(self):
        if self.encrypted_index:
            raise PakError("de index van deze pak is versleuteld (AES): niet ondersteund")
        if not (0 < self.index_size <= MAX_INDEX) or self.index_offset + self.index_size > self.file_size:
            raise PakError("ongeldige index-positie")
        self.f.seek(self.index_offset)
        r = _R(self.f.read(self.index_size))
        self.mount = r.fstring()
        count = r.i32()
        if self.version < 10:
            for _ in range(count):
                path = r.fstring()
                self._add(path, *_read_entry(r, self.version, self.methods))
            return
        r.u64()  # path hash seed
        if r.i32():
            r.i64(), r.i64(), r.take(20)  # path hash index: niet nodig
        if not r.i32():
            raise PakError("pak heeft geen volledige mapindex: niet ondersteund")
        fdi_off, fdi_size = r.i64(), r.i64()
        r.take(20)
        enc = r.take(r.i32())
        unenc = [_read_entry(r, self.version, self.methods) for _ in range(r.i32())]
        self.f.seek(fdi_off)
        d = _R(self.f.read(fdi_size))
        for _ in range(d.i32()):
            folder = d.fstring()
            for _ in range(d.i32()):
                name = d.fstring()
                loc = d.i32()
                if loc == -2147483648:
                    continue  # geen entry
                if loc < 0:
                    e = unenc[-loc - 1]
                else:
                    e = self._decode(enc, loc)
                self._add((folder + name).lstrip("/"), *e)

    def _decode(self, b: bytes, pos):
        r = _R(b)
        r.i = pos
        v = r.u32()
        bs = v & 0x3F
        bs = r.u32() if bs == 0x3F else bs << 11
        nblocks = (v >> 6) & 0xFFFF
        enc = bool(v & (1 << 22))
        mi = (v >> 23) & 0x3F
        off = r.u32() if v & (1 << 31) else r.i64()
        usize = r.u32() if v & (1 << 30) else r.i64()
        method = "" if mi == 0 else (self.methods[mi - 1] if mi - 1 < len(self.methods) else f"#{mi}")
        size = (r.u32() if v & (1 << 29) else r.i64()) if mi else usize
        blocks = []
        if nblocks:
            hdr = _entry_header_size(self.version, bool(mi), nblocks)
            if nblocks == 1 and not enc:
                blocks = [(hdr, hdr + size)]
            else:
                start = hdr
                for _ in range(nblocks):
                    cs = r.u32()
                    blocks.append((start, start + cs))
                    start += (cs + 15) & ~15 if enc else cs
        return off, size, usize, method, blocks, enc, bs

    def _add(self, path, off, size, usize, method, blocks, enc, bs):
        mount = self.mount.replace("\\", "/")
        if mount.startswith("../../../"):
            mount = mount[9:]
        full = (mount.rstrip("/") + "/" + path).lstrip("/") if mount not in ("", "/") else path
        hdr = _entry_header_size(self.version, bool(method), len(blocks))
        self.entries[full.lower()] = Entry(full, off, size, usize, method, blocks, enc, bs, hdr)

    # ---------------------------------------------------------------- lezen
    def find(self, suffix: str):
        """Alle paden die (hoofdletterongevoelig) op '/'+suffix eindigen of er gelijk aan zijn."""
        s = suffix.lower().lstrip("/")
        return [e.path for k, e in self.entries.items() if k == s or k.endswith("/" + s)]

    def info(self, path) -> Entry:
        e = self.entries.get(path.lower())
        if e is None:
            raise PakError(f"niet in pak: {path}")
        return e

    def _read_at(self, pos, n) -> bytes:
        """Precies n bytes vanaf pos (een netwerkbestand kan minder teruggeven per read)."""
        self.f.seek(pos)
        buf = bytearray()
        while len(buf) < n:
            b = self.f.read(n - len(buf))
            if not b:
                break
            buf += b
        return bytes(buf)

    def _find_oodle(self, pos, around=64):
        """Verschuiving t.o.v. pos waar een Oodle-kop staat (dichtstbij eerst), 0 als er geen is."""
        start = max(0, pos - around)
        win = self._read_at(start, around * 2 + 2)
        for d in sorted(range(-around, around + 1), key=abs):
            j = pos + d - start
            if 0 <= j and _oodle_head(win[j:j + 2]):
                return d
        return 0

    def read(self, path, limit=64 << 20) -> bytes:
        """limit = grootste bestand dat in één keer gelezen mag worden (standaard 64 MB; hoger voor grote textures)."""
        e = self.info(path)
        if e.encrypted:
            raise PakError(f"{e.path} is versleuteld (AES): niet ondersteund")
        if e.usize > limit:
            raise PakError(f"{e.path} is te groot om in te lezen")
        if not e.method:
            data = self._read_at(e.offset + e.header, e.size)
        elif e.method.lower() == "zlib":
            out = bytearray()
            for a, b in e.blocks:
                # v5+: blokposities relatief aan de entry; ouder: absoluut
                base = e.offset if self.version >= 5 else 0
                out += zlib.decompress(self._read_at(base + a, b - a))
            data = bytes(out)
        elif e.method.lower().startswith("oodle"):
            from plugins import oodle
            out = bytearray()
            bs = e.block_size or e.usize
            base = e.offset if self.version >= 5 else 0
            shift = 0
            if len(e.blocks) == 1 or bs * len(e.blocks) < e.usize:
                # één blok = het hele bestand. De blokgrootte in de index is dan vaak afgerond (in v10+ alleen in
                # stappen van 2048 bytes: 64123 bytes wordt 63488), dus die niet gebruiken.
                bs = -(-e.usize // len(e.blocks))
            for i, (a, b) in enumerate(e.blocks):
                # elk blok pakt uit tot blokgrootte, het laatste tot de rest
                raw = min(bs, e.usize - i * bs)
                if raw <= 0:
                    raise PakError(f"{e.path}: ongeldige Oodle-blokken")
                if i == 0 and not _oodle_head(self._read_at(base + a, 2)):
                    # klopt de berekende plek niet precies (andere kopgrootte), zoek de Oodle-kop er vlak rond
                    shift = self._find_oodle(base + a)
                blk = self._read_at(base + a + shift, b - a)
                try:
                    out += oodle.decompress(blk, raw)
                except oodle.OodleError as ex:
                    raise PakError(f"{e.path}: {ex} (blok {i + 1}/{len(e.blocks)} op {base + a + shift}, {b - a} bytes, "
                                   f"begint met {blk[:4].hex()})") from None
            data = bytes(out)
        else:
            raise PakError(f"{e.path} is gecomprimeerd met {e.method}: niet ondersteund")
        if len(data) != e.usize:
            raise PakError(f"{e.path}: verwacht {e.usize} bytes, kreeg {len(data)}")
        return data


# -------------------------------------------------------------------- schrijven
def _fstr(s: str) -> bytes:
    try:
        b = s.encode("ascii") + b"\0"
        return struct.pack("<i", len(b)) + b
    except UnicodeEncodeError:
        b = s.encode("utf-16-le") + b"\0\0"
        return struct.pack("<i", -(len(b) // 2)) + b


def _entry_v3(offset, data):
    # v3-entry: offset, size, usize, methode (i32 0 = geen), sha1, flags (u8), blokgrootte (u32)
    return struct.pack("<qqqi", offset, len(data), len(data), 0) + hashlib.sha1(data).digest() + struct.pack("<BI", 0, 0)


def write_pak(files: dict, out=None):
    """files = {volledig pad zoals in de basis-pak: bytes}, bv. 'Gameface/Content/OriginalData/GTASA/data/handling.cfg'.
    Geeft een versie-3-pak zonder compressie, met de gemeenschappelijke map als mount ('../../../<map>/'): hetzelfde
    formaat als bestaande, werkende data-mods voor de Definitive Edition (bv. weapon.dat-fixes).
    Zonder out: de pak als bytes. Met out (bestand open in 'wb', leeg): de pak wordt daarheen geschreven en de grootte
    komt terug; een waarde in files mag dan ook een functie zonder argumenten zijn die de bytes geeft, zodat er
    maar één bestand tegelijk in het geheugen staat."""
    if not files:
        raise PakError("geen bestanden voor de pak")
    paths = {}
    for path, data in files.items():
        p = path.replace("\\", "/").lstrip("/")
        if not p or ".." in p.split("/") or "" in p.split("/"):
            raise PakError(f"ongeldig pad: {path}")
        paths[p] = data
    dirs = [p.split("/")[:-1] for p in paths]
    common = dirs[0]
    for d in dirs[1:]:
        n = 0
        while n < min(len(common), len(d)) and common[n].lower() == d[n].lower():
            n += 1
        common = common[:n]
    mount = "../../../" + "".join(c + "/" for c in common)
    buf = io.BytesIO() if out is None else out
    index = io.BytesIO()
    pos = 0
    for p, data in paths.items():
        if callable(data):
            data = data()
        head = _entry_v3(0, data)  # kop in het bestand met offset 0, zoals UnrealPak en de bestaande mods
        buf.write(head)
        buf.write(data)
        index.write(_fstr("/".join(p.split("/")[len(common):])) + _entry_v3(pos, data))
        pos += len(head) + len(data)
    idx = _fstr(mount) + struct.pack("<i", len(paths)) + index.getvalue()
    foot = struct.pack("<IIqq", MAGIC, 3, pos, len(idx)) + hashlib.sha1(idx).digest()
    buf.write(idx)
    buf.write(foot)
    return buf.getvalue() if out is None else pos + len(idx) + len(foot)
