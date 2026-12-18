"""RPF7-archief van GTA V lezen: de inhoud tonen en bestanden uitpakken, zoals OpenIV dat doet.

Opbouw (alles little endian):
  kop      'RPF7', aantal entries, lengte van de namen, soort versleuteling
  entries  16 bytes per stuk: een map (verwijst naar een reeks entries), een gewoon bestand (raw deflate of los) of
           een resource (.yft/.ytd/...: 16 bytes kop + raw deflate, met de twee vlaggen-getallen in de entry)
  namen    teksten met een nul erachter
  data     per bestand op een veelvoud van 512 bytes vanaf het begin van het archief
Een archief in een archief (dlc.rpf/x64/levels/gta5/vehicles.rpf) staat er onverpakt in en wordt meteen meegelezen:
zijn bestanden krijgen het pad van het archief ervoor, bv. 'x64/levels/gta5/vehicles.rpf/auto.yft'.

Lezen werkt op elk bestandsobject met seek/read; alleen de inhoudstabellen en de gevraagde bestanden worden gelezen.
Versleutelde archieven (AES/NG, de archieven van de game zelf) kan ModLab niet lezen: de sleutels zitten in GTA5.exe.
Archieven die met OpenIV gemaakt of bewaard zijn (zoals add-on-mods) zijn niet versleuteld ('OPEN').
"""
from __future__ import annotations

import struct

from . import rsc

MAGIC = 0x52504637
ENC_NONE, ENC_OPEN, ENC_AES, ENC_NG = 0, 0x4E45504F, 0x0FFFFFF9, 0x0FEFFFFF
BLOCK = 512
MAX_ENTRIES = 200_000
MAX_NAMES = 16 << 20
MAX_DEPTH = 6
MAX_READ = 1 << 30


class RpfError(Exception):
    pass


def _safe_name(name: str) -> str:
    """Naam van een entry zonder tekens die er een pad van maken: een naam is altijd één bestand of map."""
    name = "".join("_" if (c in '/\\:' or ord(c) < 32) else c for c in name)
    return name if name.strip(". ") else "_"


class Entry:
    """Eén regel uit de inhoudstabel. kind: 'dir', 'file' (gewoon bestand), 'res' (resource) of 'rpf' (archief)."""
    __slots__ = ("name", "path", "kind", "offset", "size", "usize", "sys_flags", "gfx_flags", "encrypted", "archive",
                 "first", "count", "inner", "error")

    def __init__(self, archive, name, kind):
        self.archive, self.name, self.kind = archive, name, kind
        self.path = ""
        self.offset = self.size = self.usize = self.sys_flags = self.gfx_flags = 0
        self.encrypted = False
        self.first = self.count = 0
        self.inner = None       # Archive, voor een archief in het archief
        self.error = None       # waarom een genest archief niet gelezen kon worden

    @property
    def length(self) -> int:
        """Grootte na uitpakken, in bytes."""
        if self.kind == "res":
            return rsc.flags_size(self.sys_flags) + rsc.flags_size(self.gfx_flags)
        return self.usize or self.size

    @property
    def stored(self) -> int:
        """Bytes die het bestand in het archief inneemt."""
        return self.size or self.usize

    @property
    def ext(self) -> str:
        return self.name.rsplit(".", 1)[-1].lower() if "." in self.name else ""

    def __repr__(self):
        return f"<{self.kind} {self.path}>"


class Archive:
    """Inhoud van één .rpf. f = open bestandsobject (rb, seekbaar); start = positie van het archief daarin."""

    def __init__(self, f, start: int = 0, name: str = "", prefix: str = "", depth: int = 0, file_size=None):
        self.f, self.start, self.name, self.prefix, self.depth = f, start, name, prefix, depth
        if file_size is None:
            f.seek(0, 2)
            file_size = f.tell()
        self.file_size = file_size
        self.entries: list[Entry] = []
        self.encryption = 0
        self._toc()

    # ---------------------------------------------------------------- inhoudstabel
    def _toc(self):
        self.f.seek(self.start)
        head = self.f.read(16)
        if len(head) < 16:
            raise RpfError("geen RPF7-archief: het bestand is te kort")
        magic, count, names_len, enc = struct.unpack("<IIII", head)
        if magic != MAGIC:
            raise RpfError("geen RPF7-archief: alleen archieven van GTA V worden ondersteund")
        self.encryption = enc
        if enc not in (ENC_NONE, ENC_OPEN):
            how = {ENC_AES: "AES", ENC_NG: "NG"}.get(enc, f"0x{enc:X}")
            raise RpfError(f"dit archief is versleuteld ({how}); ModLab leest alleen archieven zonder versleuteling, zoals "
                           f"de dlc.rpf van een add-on-mod")
        if not 0 < count <= MAX_ENTRIES or names_len > MAX_NAMES:
            raise RpfError("ongeldige inhoudstabel in het archief")
        raw = self.f.read(count * 16)
        names = self.f.read(names_len)
        if len(raw) != count * 16 or len(names) != names_len:
            raise RpfError("archief is afgekapt: de inhoudstabel is onvolledig")
        for i in range(count):
            e = self._entry(raw, i * 16)
            end = names.find(b"\0", e[0])
            name = names[e[0]:end if end >= 0 else len(names)][:256].decode("utf-8", "replace")
            self.entries.append(self._make(_safe_name(name) if i else name, e))
        root = self.entries[0]
        if root.kind != "dir":
            raise RpfError("ongeldig archief: de eerste entry is geen map")
        seen = {0}
        stack = [(root, self.prefix)]
        while stack:
            d, base = stack.pop()
            if d.first + d.count > count:
                raise RpfError("ongeldig archief: een map verwijst buiten de inhoudstabel")
            for i in range(d.first, d.first + d.count):
                if i in seen:
                    raise RpfError("ongeldig archief: een entry hoort bij twee mappen")
                seen.add(i)
                e = self.entries[i]
                e.path = base + e.name
                if e.kind == "dir":
                    stack.append((e, e.path + "/"))
        for e in self.entries:
            if e.kind == "file" and e.ext == "rpf" and e.path:
                e.kind = "rpf"
                self._nested(e)

    @staticmethod
    def _entry(raw, o):
        a, b = struct.unpack_from("<II", raw, o)
        if b == 0x7FFFFF00:
            first, cnt = struct.unpack_from("<II", raw, o + 8)
            return a, "dir", first, cnt
        if not b & 0x80000000:
            v, usize, enc = struct.unpack_from("<QII", raw, o)
            return v & 0xFFFF, "file", (v >> 16) & 0xFFFFFF, (v >> 40) & 0xFFFFFF, usize, enc
        name_off, s0, s1, s2, o0, o1, o2, sysf, gfxf = struct.unpack_from("<H6BII", raw, o)
        return name_off, "res", s0 | s1 << 8 | s2 << 16, (o0 | o1 << 8 | o2 << 16) & 0x7FFFFF, sysf, gfxf

    def _make(self, name, e):
        ent = Entry(self, name, e[1])
        if e[1] == "dir":
            ent.first, ent.count = e[2], e[3]
        elif e[1] == "file":
            ent.size, ent.offset, ent.usize, enc = e[2], e[3], e[4], e[5]
            if enc not in (0, 1):
                raise RpfError("ongeldige entry in de inhoudstabel")
            ent.encrypted = bool(enc)
        else:
            ent.size, ent.offset, ent.sys_flags, ent.gfx_flags = e[2], e[3], e[4], e[5]
            ent.encrypted = name.lower().endswith(".ysc")   # scripts zijn altijd versleuteld
            if ent.size == 0xFFFFFF:    # 16 MB of meer: de echte grootte zit in de 16 bytes kop van de resource
                self.f.seek(self.start + ent.offset * BLOCK)
                b = self.f.read(16)
                if len(b) == 16:
                    ent.size = b[7] | b[14] << 8 | b[5] << 16 | b[2] << 24
        return ent

    def _nested(self, e):
        if e.size or e.encrypted:
            e.error = "archief in het archief is ingepakt of versleuteld"
            return
        if self.depth + 1 >= MAX_DEPTH:
            e.error = "archieven te diep in elkaar"
            return
        try:
            e.inner = Archive(self.f, self.start + e.offset * BLOCK, e.name, e.path + "/", self.depth + 1,
                              self.file_size)
        except RpfError as ex:
            e.error = str(ex)

    # ---------------------------------------------------------------- inhoud
    def walk(self):
        """Alle entries (mappen, bestanden en de inhoud van geneste archieven), in volgorde van de inhoudstabel."""
        for e in self.entries[1:]:
            yield e
            if e.inner is not None:
                yield from e.inner.walk()

    def files(self) -> list:
        """Alle bestanden, ook die in geneste archieven (de geneste archieven zelf niet)."""
        return [e for e in self.walk() if e.kind in ("file", "res")]

    def find(self, path: str):
        """Entry met dit pad (hoofdletterongevoelig, '/' of '\\'), of None."""
        want = path.replace("\\", "/").strip("/").lower()
        for e in self.walk():
            if e.path.lower() == want:
                return e
        return None

    def glob(self, suffix: str) -> list:
        """Bestanden waarvan het pad (hoofdletterongevoelig) op suffix eindigt."""
        s = suffix.lower()
        return [e for e in self.files() if e.path.lower().endswith(s)]

    # ---------------------------------------------------------------- lezen
    @staticmethod
    def _raw(e, n):
        if n > MAX_READ:
            raise RpfError(f"{e.path} is te groot om in te lezen")
        a = e.archive
        pos = a.start + e.offset * BLOCK
        if pos + n > a.file_size:
            raise RpfError(f"{e.path}: archief is afgekapt")
        a.f.seek(pos)
        data = a.f.read(n)
        if len(data) != n:
            raise RpfError(f"{e.path}: archief is afgekapt")
        return data

    def read(self, e: Entry) -> bytes:
        """Inhoud van een bestand. Een resource komt terug als los bestand met RSC7-kop (zoals OpenIV uitpakt)."""
        if e.kind == "dir":
            raise RpfError(f"{e.path} is een map")
        if e.encrypted:
            raise RpfError(f"{e.path} is versleuteld: niet ondersteund")
        if e.kind == "res":
            if e.size <= 16:
                raise RpfError(f"{e.path}: lege resource")
            return rsc.header(e.sys_flags, e.gfx_flags) + self._raw(e, e.size)[16:]
        if not e.size:
            return self._raw(e, e.usize)
        if e.usize > MAX_READ:
            raise RpfError(f"{e.path} is te groot om in te lezen")
        try:
            data = rsc.inflate(self._raw(e, e.size), e.usize)
        except rsc.RscError as ex:
            raise RpfError(f"{e.path}: {ex}")
        if len(data) != e.usize:
            raise RpfError(f"{e.path}: verwacht {e.usize} bytes, kreeg {len(data)}")
        return data

    def resource(self, e: Entry) -> rsc.Resource:
        """Uitgepakte resource (.yft, .ytd, ...) om met rsc/texture/drawable te lezen."""
        if e.kind != "res":
            raise RpfError(f"{e.path} is geen resource")
        if e.encrypted or e.size <= 16:
            raise RpfError(f"{e.path} is versleuteld of leeg: niet ondersteund")
        try:
            return rsc.Resource.from_parts(self._raw(e, e.size)[16:], e.sys_flags, e.gfx_flags)
        except rsc.RscError as ex:
            raise RpfError(f"{e.path}: {ex}")


def open_archive(f, name: str = "") -> Archive:
    return Archive(f, 0, name)


# -------------------------------------------------------------------- schrijven (voor tests en kleine archieven)
def build(tree: dict, encryption: int = ENC_OPEN) -> bytes:
    """Maak een RPF7 in het geheugen. tree = {naam: inhoud}; inhoud is bytes (gewoon bestand, ingepakt als dat
    kleiner is), een dict (map), of bytes die met 'RSC7' beginnen (resource, zoals uitgepakt met OpenIV). Een naam
    die op .rpf eindigt met een dict als inhoud wordt een archief in het archief. Zelfde indeling als OpenIV:
    entries per map gesorteerd op naam, data op blokken van 512 bytes."""
    import zlib

    entries = []    # [naam, soort, data/children, first, count]

    def add_dir(children, index):
        names = sorted(children, key=str.lower)
        first = len(entries)
        entries[index][3], entries[index][4] = first, len(names)
        for n in names:
            v = children[n]
            if isinstance(v, dict) and n.lower().endswith(".rpf"):
                entries.append([n, "file", build(v, encryption), 0, 0])
            elif isinstance(v, dict):
                entries.append([n, "dir", v, 0, 0])
            elif v[:4] == rsc.MAGIC:
                entries.append([n, "res", v, 0, 0])
            else:
                entries.append([n, "file", v, 0, 0])
        for i in range(first, first + len(names)):
            if entries[i][1] == "dir":
                add_dir(entries[i][2], i)

    entries.append(["", "dir", tree, 0, 0])
    add_dir(tree, 0)
    names, offs = bytearray(), []
    for e in entries:
        offs.append(len(names))
        names += e[0].encode("utf-8") + b"\0"
    names += bytes(-len(names) % 16)
    head = 16 + len(entries) * 16 + len(names)
    pos = (head + BLOCK - 1) // BLOCK
    toc, blobs = bytearray(), []
    for e, no in zip(entries, offs):
        name, kind, data = e[0], e[1], e[2]
        if kind == "dir":
            toc += struct.pack("<IIII", no, 0x7FFFFF00, e[3], e[4])
            continue
        if kind == "res":
            _, sysf, gfxf = struct.unpack_from("<III", data, 4)
            stored = data
            sz = min(len(stored), 0xFFFFFF)
            if len(stored) >= 0xFFFFFF:
                b = bytearray(stored[:16])
                n = len(stored)
                b[7], b[14], b[5], b[2] = n & 0xFF, (n >> 8) & 0xFF, (n >> 16) & 0xFF, (n >> 24) & 0xFF
                stored = bytes(b) + stored[16:]
            toc += struct.pack("<H", no) + sz.to_bytes(3, "little") + (pos | 0x800000).to_bytes(3, "little") \
                + struct.pack("<II", sysf, gfxf)
        else:
            comp = b""
            if not name.lower().endswith(".rpf") and data:
                c = zlib.compressobj(9, zlib.DEFLATED, -15)
                comp = c.compress(data) + c.flush()
            packed = bool(comp) and len(comp) < len(data) and len(comp) < 0xFFFFFF
            stored = comp if packed else data
            v = no | ((len(comp) if packed else 0) << 16) | (pos << 40)
            toc += struct.pack("<QII", v, len(data), 0)
        blobs.append((pos, stored))
        pos += (len(stored) + BLOCK - 1) // BLOCK
    out = bytearray(struct.pack("<IIII", MAGIC, len(entries), len(names), encryption) + toc + names)
    for p, stored in blobs:
        out += bytes(p * BLOCK - len(out))
        out += stored
    out += bytes(-len(out) % BLOCK)
    return bytes(out)
