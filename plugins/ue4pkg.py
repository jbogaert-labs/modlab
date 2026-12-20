"""Read and write the header (.uasset) of a cooked Unreal 4.26 package, so names, imports and exports can be added.

Only what GTA Trilogy DE and a stock 4.26 cook use: unversioned, editor data filtered out, not compressed. Anything else
raises PackageError. write() of an unchanged package gives back the same bytes (checked on the game's own files).

Layout: summary | names | imports | exports | depends | asset registry data | preload dependencies
"""
from __future__ import annotations

import struct

TAG = 0x9E2A83C1
FILTER_EDITOR_ONLY = 0x80000000
EXPORT = struct.Struct("<4i2iIqq3i16sI2i5i")      # 104 bytes
IMPORT = struct.Struct("<2i2ii2i")                # 28 bytes


class PackageError(Exception):
    pass


def _crc_table(poly):
    out = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
        out.append(c)
    return out


_T = _crc_table(0xEDB88320)


def _deprecated_table():
    out = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if c & 0x80000000 else (c << 1) & 0xFFFFFFFF
        out.append(c)
    return out


_D = _deprecated_table()


def name_hashes(name: str) -> int:
    """The two 16-bit hashes after each name: FCrc::Strihash_DEPRECATED and FCrc::StrCrc32."""
    h = 0
    for ch in name.upper():
        h = ((h >> 8) & 0x00FFFFFF) ^ _D[(h ^ (ord(ch) & 0xFF)) & 0xFF]
    c = 0xFFFFFFFF
    for ch in name:
        v = ord(ch)
        for _ in range(4):
            c = (c >> 8) ^ _T[(c ^ v) & 0xFF]
            v >>= 8
    return (h & 0xFFFF) | (((~c) & 0xFFFF) << 16)


class _R:
    def __init__(self, b, i=0):
        self.b, self.i = b, i

    def take(self, n):
        v = self.b[self.i:self.i + n]
        if n < 0 or len(v) != n:
            raise PackageError("pakket afgekapt")
        self.i += n
        return v

    def i32(self):
        return struct.unpack("<i", self.take(4))[0]

    def fstring(self):
        n = self.i32()
        if n == 0:
            return ""
        if n < 0:
            return self.take(-2 * n)[:-2].decode("utf-16le")
        return self.take(n)[:-1].decode("latin-1")


def _fstring(s):
    if not s:
        return struct.pack("<i", 0)
    try:
        b = s.encode("latin-1") + b"\0"
        return struct.pack("<i", len(b)) + b
    except UnicodeEncodeError:
        b = s.encode("utf-16le") + b"\0\0"
        return struct.pack("<i", -(len(b) // 2)) + b


class Package:
    """names [str], imports [[class package, class, outer, name]] with names as (index, number), exports [dict]."""

    def __init__(self, uasset: bytes, uexp: bytes):
        r = _R(uasset)
        if struct.unpack("<I", r.take(4))[0] != TAG:
            raise PackageError("geen Unreal-pakket")
        self._versions = r.take(16)
        if r.i32():
            raise PackageError("pakket met versienummers: niet ondersteund")
        header = r.i32()
        self._folder = r.fstring()
        self.flags = struct.unpack("<I", r.take(4))[0]
        if not self.flags & FILTER_EDITOR_ONLY or header != len(uasset):
            raise PackageError("niet gecookt")
        nn, no, gc, _go, ec, eo, ic, io_, do = (r.i32() for _ in range(9))
        soft, _softo, _search, _thumb = (r.i32() for _ in range(4))
        if gc or soft:
            raise PackageError("onverwachte kop")
        self.guid = r.take(16)
        self._generations = [(r.i32(), r.i32()) for _ in range(r.i32())]
        self._engine = []
        for _ in range(2):
            self._engine.append((r.take(10), r.fstring()))
        self._compression = r.take(4)
        if r.i32():
            raise PackageError("gecomprimeerd pakket")
        self._source = r.take(4)
        if r.i32():
            raise PackageError("onverwachte kop")
        ao = r.i32()
        bulk = struct.unpack("<q", r.take(8))[0]
        self._world = r.take(4)
        self._chunks = [r.i32() for _ in range(r.i32())]
        pc, po = r.i32(), r.i32()
        self._after = uasset[r.i:no]
        q = _R(uasset, no)
        self.names, self._hash = [], []
        for _ in range(nn):
            self.names.append(q.fstring())
            self._hash.append(struct.unpack("<I", q.take(4))[0])
        self.imports = [list(IMPORT.unpack_from(uasset, io_ + i * 28)) for i in range(ic)]
        preload = struct.unpack_from(f"<{pc}i", uasset, po) if pc > 0 else ()
        self.exports = []
        for i in range(ec):
            v = EXPORT.unpack_from(uasset, eo + i * 104)
            size, offset = v[7], v[8]
            first, counts = v[16], v[17:21]
            deps, at = [], max(first, 0)
            for n in counts:
                n = max(n, 0)
                deps.append(list(preload[at:at + n]))
                at += n
            self.exports.append({"class": v[0], "super": v[1], "template": v[2], "outer": v[3], "name": (v[4], v[5]),
                                 "flags": v[6], "forced": v[9:12], "guid": v[12], "pkgflags": v[13],
                                 "tail": v[14:16], "deps": deps, "first": first, "counts": counts,
                                 "data": uexp[offset - header:offset - header + size]})
        self._raw_depends = uasset[do:ao]
        self._registry = uasset[ao:po]
        self._pc = pc
        self._uexp_tail = uexp[-4:]
        if sum(len(e["data"]) for e in self.exports) + 4 != len(uexp) or bulk != header + len(uexp) - 4:
            raise PackageError("onverwachte indeling van de exports")

    # ------------------------------------------------------------------ editing
    def name(self, s: str, number: int = 0):
        """(index, number) of a name; added when it is not in the table yet."""
        for i, n in enumerate(self.names):
            if n == s:
                return i, number
        self.names.append(s)
        self._hash.append(name_hashes(s))
        return len(self.names) - 1, number

    def text(self, pair) -> str:
        i, n = pair
        return self.names[i] if not n else f"{self.names[i]}_{n - 1}"

    def import_index(self, cls_package, cls, name, outer=0) -> int:
        """Package index (negative) of an import; added when missing. outer = package index."""
        want = [*self.name(cls_package), *self.name(cls), outer, *self.name(name)]
        for i, m in enumerate(self.imports):
            if m == want:
                return -i - 1
        self.imports.append(want)
        return -len(self.imports)

    def import_asset(self, path: str, cls: str, cls_package: str = "/Script/Engine") -> int:
        """Import of an asset by its package path (/Game/.../Name)."""
        pkg = self.import_index("/Script/CoreUObject", "Package", path)
        return self.import_index(cls_package, cls, path.rsplit("/", 1)[-1], pkg)

    # ------------------------------------------------------------------ writing
    def write(self):
        """(uasset, uexp)."""
        names = b"".join(_fstring(n) + struct.pack("<I", h) for n, h in zip(self.names, self._hash))
        imports = b"".join(IMPORT.pack(*m) for m in self.imports)
        depends = self._raw_depends if len(self._raw_depends) == 4 * len(self.exports) else b"\0" * 4 * len(self.exports)
        preload, placed = [], []
        for e in self.exports:
            counts = [len(d) for d in e["deps"]]
            placed.append((len(preload) if sum(counts) else e["first"] if e["first"] < 0 else len(preload), counts))
            for d in e["deps"]:
                preload += d

        def summary(no, io_, eo, do, ao, po, size, bulk):
            return (struct.pack("<I", TAG) + self._versions + struct.pack("<ii", 0, size) + _fstring(self._folder)
                    + struct.pack("<I", self.flags)
                    + struct.pack("<9i", len(self.names), no, 0, 0, len(self.exports), eo, len(self.imports), io_, do)
                    + bytes(16) + self.guid + struct.pack("<i", len(self._generations))
                    + b"".join(struct.pack("<ii", len(self.exports), len(self.names)) for _ in self._generations)
                    + b"".join(a + _fstring(b) for a, b in self._engine) + self._compression + struct.pack("<i", 0)
                    + self._source + struct.pack("<ii", 0, ao) + struct.pack("<q", bulk) + self._world
                    + struct.pack(f"<{1 + len(self._chunks)}i", len(self._chunks), *self._chunks)
                    + struct.pack("<ii", len(preload) if self._pc >= 0 else self._pc, po) + self._after)
        no = len(summary(0, 0, 0, 0, 0, 0, 0, 0))
        io_ = no + len(names)
        eo = io_ + len(imports)
        do = eo + 104 * len(self.exports)
        ao = do + len(depends)
        po = ao + len(self._registry)
        size = po + 4 * len(preload)
        total = sum(len(e["data"]) for e in self.exports)
        exports, offset = b"", size
        for e, (first, counts) in zip(self.exports, placed):
            exports += EXPORT.pack(e["class"], e["super"], e["template"], e["outer"], *e["name"], e["flags"],
                                   len(e["data"]), offset, *e["forced"], e["guid"], e["pkgflags"], *e["tail"],
                                   first, *counts)
            offset += len(e["data"])
        out = (summary(no, io_, eo, do, ao, po, size, size + total) + names + imports + exports + depends
               + self._registry + struct.pack(f"<{len(preload)}i", *preload))
        return out, b"".join(e["data"] for e in self.exports) + self._uexp_tail
