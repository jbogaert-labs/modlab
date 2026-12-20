"""Gecookte Unreal 4-pakketten (.uasset/.uexp) lezen, net genoeg voor de automod: namen, imports, het skelet
(botnamen, hiërarchie, rustpose) en de materiaalslots van een auto uit GTA Trilogy DE.

Waarom dit zonder volledige property-parser kan: de game gebruikt 'unversioned properties' (gewone eigenschappen zijn
zonder namen en types opgeslagen), maar het skelet en de materiaalslots schrijft Unreal *daarna* zelf weg, in een vast
binair formaat (USkeletalMesh::Serialize / USkeleton::Serialize, UE 4.26, gecookt zonder editorgegevens):

    SkeletalMesh .uexp:  ... properties ... | Materials | RefSkeleton | ...
    Skeleton     .uexp:  ... properties ... | RefSkeleton | ...

    Materials   = int32 n, n x { int32 MaterialInterface (pakketindex), FName MaterialSlotName,
                                 uint32 bInitialized, uint32 bOverrideDensities, float LocalUVDensities[4] }  (36 bytes)
    RefSkeleton = int32 n, n x { FName Name, int32 ParentIndex }                                              (12 bytes)
                  int32 n, n x FTransform { quat xyzw, vector xyz, scale xyz }  (floats)                      (40 bytes)
                  int32 n, n x { FName, int32 }   (NameToIndexMap)
    FName       = int32 index in de namentabel, int32 nummer (0 = geen achtervoegsel, anders _<nummer-1>)

ModLab zoekt dat blok op zijn vorm (eerste bot heeft ouder -1, alle namen bestaan, ouders wijzen naar eerdere botten,
aantallen kloppen, quaternions zijn eenheidsquaternions) in plaats van door de properties te lopen. Wat niet zeker
is: het exacte formaat bij een andere engineversie; bij twijfel geeft find_ref_skeleton None en meldt de automod dat.
"""
from __future__ import annotations

import math
import struct

TAG = 0x9E2A83C1
VER_UE4_NAME_HASHES_SERIALIZED = 504
VER_UE4_SERIALIZE_TEXT_IN_PACKAGES = 459
VER_UE4_ADDED_PACKAGE_SUMMARY_LOCALIZATION_ID = 516
VER_UE4_426 = 522
PKG_FILTER_EDITOR_ONLY = 0x80000000
MAX_BONES = 1024
MAX_MATERIALS = 128


class AssetError(Exception):
    pass


class _R:
    def __init__(self, b: bytes, i: int = 0):
        self.b, self.i = b, i

    def take(self, n):
        if n < 0 or self.i + n > len(self.b):
            raise AssetError("pakket afgekapt")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def i32(self):
        return struct.unpack("<i", self.take(4))[0]

    def u32(self):
        return struct.unpack("<I", self.take(4))[0]

    def fstring(self):
        n = self.i32()
        if n == 0:
            return ""
        if 0 < n <= 4096:
            return self.take(n)[:-1].decode("utf-8", "replace")
        if -4096 <= n < 0:
            return self.take(-n * 2)[:-2].decode("utf-16-le", "replace")
        raise AssetError("ongeldige tekst in het pakket")


def fname(names, idx, num):
    base = names[idx] if 0 <= idx < len(names) else f"#{idx}"
    return base if num == 0 else f"{base}_{num - 1}"


def read_summary(uasset: bytes) -> dict:
    """Kop van een .uasset: {'version', 'flags', 'names', 'imports': [{class_package, class, outer, name}],
    'export_count'}. Unversioned (FileVersionUE4 == 0) wordt gelezen als UE 4.26."""
    r = _R(uasset)
    if r.u32() != TAG:
        raise AssetError("geen Unreal-pakket (.uasset)")
    legacy = r.i32()
    if legacy > -6 or legacy < -8:
        raise AssetError(f"pakketversie {legacy} wordt niet ondersteund (verwacht Unreal Engine 4)")
    r.i32()                                   # LegacyUE3Version
    ver = r.i32()
    r.i32()                                   # licentienemer
    for _ in range(max(0, r.i32())):          # custom versions: guid + int
        r.take(20)
    ver = ver or VER_UE4_426
    r.i32()                                   # TotalHeaderSize
    r.fstring()                               # FolderName
    flags = r.u32()
    name_count, name_off = r.i32(), r.i32()
    if ver >= VER_UE4_ADDED_PACKAGE_SUMMARY_LOCALIZATION_ID and not flags & PKG_FILTER_EDITOR_ONLY:
        r.fstring()
    if ver >= VER_UE4_SERIALIZE_TEXT_IN_PACKAGES:
        r.i32(), r.i32()
    export_count, _export_off, import_count, import_off = r.i32(), r.i32(), r.i32(), r.i32()
    if not (0 <= name_count <= 200000 and 0 <= import_count <= 100000 and 0 < name_off < len(uasset)):
        raise AssetError("ongeldige kop van het pakket")
    names = []
    nr = _R(uasset, name_off)
    for _ in range(name_count):
        names.append(nr.fstring())
        if ver >= VER_UE4_NAME_HASHES_SERIALIZED:
            nr.take(4)
    imports = []
    ir = _R(uasset, import_off)
    for _ in range(import_count):
        cp, cpn, cn, cnn = ir.i32(), ir.i32(), ir.i32(), ir.i32()
        outer = ir.i32()
        on, onn = ir.i32(), ir.i32()
        imports.append({"class_package": fname(names, cp, cpn), "class": fname(names, cn, cnn), "outer": outer,
                        "name": fname(names, on, onn)})
    return {"version": ver, "flags": flags, "names": names, "imports": imports, "export_count": export_count}


def import_path(imports, index) -> str:
    """Volledig pad van een import (pakketindex < 0), bv. /Game/SanAndreas/Vehicles/MI_pcj600_body."""
    parts, seen = [], set()
    i = -index - 1
    while 0 <= i < len(imports) and i not in seen:
        seen.add(i)
        parts.append(imports[i]["name"])
        o = imports[i]["outer"]
        i = -o - 1 if o < 0 else -1
    parts.reverse()
    if len(parts) >= 2 and parts[0].split("/")[-1] == parts[1]:
        return parts[0]                       # /Game/.../MI_x en het object MI_x: één keer
    return ".".join(parts) if parts else ""


def _unit_quat(q):
    n = math.sqrt(sum(c * c for c in q))
    return 0.98 < n < 1.02 and all(math.isfinite(c) for c in q)


def _try_skeleton(d: bytes, start: int, names):
    """Ref skeleton vanaf start (de int32 met het aantal botten); None als de vorm niet klopt."""
    try:
        r = _R(d, start)
        n = r.i32()
        if not 1 <= n <= MAX_BONES:
            return None
        bones = []
        for j in range(n):
            idx, num, parent = r.i32(), r.i32(), r.i32()
            if not (0 <= idx < len(names)) or not (0 <= num < 10000):
                return None
            if (j == 0 and parent != -1) or (j > 0 and not 0 <= parent < j):
                return None
            bones.append({"name": fname(names, idx, num), "parent": parent})
        if r.i32() != n:
            return None
        for b in bones:
            v = struct.unpack("<10f", r.take(40))
            if not _unit_quat(v[:4]) or not all(math.isfinite(x) and abs(x) < 1e6 for x in v[4:]):
                return None
            b["rotation"], b["translation"], b["scale"] = list(v[:4]), list(v[4:7]), list(v[7:10])
        m = r.i32()
        if m != n:
            return None
        for _ in range(m):
            idx, num, k = r.i32(), r.i32(), r.i32()
            if not (0 <= idx < len(names)) or not 0 <= k < n:
                return None
        if len({b["name"] for b in bones}) != n:
            return None
        return bones, r.i
    except AssetError:
        return None


def find_ref_skeleton(uexp: bytes, names) -> list | None:
    """Botten [{name, parent, rotation, translation, scale}] uit een gecookte Skeleton of SkeletalMesh."""
    pos = uexp.find(b"\xff\xff\xff\xff")
    best = None
    while pos != -1:
        start = pos - 12                      # int32 n, FName (8) van het eerste bot, dan zijn ouder -1
        if start >= 0:
            got = _try_skeleton(uexp, start, names)
            if got and (best is None or len(got[0]) > len(best[0])):
                best = (got[0], start)
        pos = uexp.find(b"\xff\xff\xff\xff", pos + 1)
    if best is None:
        return None
    return best[0]


def find_materials(uexp: bytes, names, imports, skeleton_start: int | None = None) -> list | None:
    """Materiaalslots van een SkeletalMesh: [{slot, material}] (material = pad van de import). Ze staan vlak vóór
    het skelet; zonder skeleton_start wordt het skelet eerst gezocht."""
    if skeleton_start is None:
        pos, skeleton_start = uexp.find(b"\xff\xff\xff\xff"), None
        while pos != -1 and skeleton_start is None:
            if pos >= 12 and _try_skeleton(uexp, pos - 12, names):
                skeleton_start = pos - 12
            pos = uexp.find(b"\xff\xff\xff\xff", pos + 1)
        if skeleton_start is None:
            return None
    for n in range(1, MAX_MATERIALS + 1):
        at = skeleton_start - 4 - 36 * n
        if at < 0:
            break
        if struct.unpack_from("<i", uexp, at)[0] != n:
            continue
        out = []
        for j in range(n):
            mi, idx, num, b1, b2 = struct.unpack_from("<iiiII", uexp, at + 4 + 36 * j)
            if not (0 <= idx < len(names)) or b1 > 1 or b2 > 1 or not (-len(imports) <= mi <= 100000):
                out = None
                break
            out.append({"slot": fname(names, idx, num), "material": import_path(imports, mi) if mi < 0 else ""})
        if out:
            return out
    return None


def skeleton_start(uexp: bytes, names) -> int | None:
    pos = uexp.find(b"\xff\xff\xff\xff")
    while pos != -1:
        if pos >= 12 and _try_skeleton(uexp, pos - 12, names):
            return pos - 12
        pos = uexp.find(b"\xff\xff\xff\xff", pos + 1)
    return None


def find_sockets(uasset: bytes, uexp: bytes) -> list:
    """Sockets of a cooked Skeleton: [{name, bone, location (cm)}] (wheels, seats, lights ...)."""
    from . import ue4de, ue4pkg
    out = []
    p = ue4pkg.Package(uasset, uexp)
    for e in p.exports:
        c = e["class"]
        if c >= 0 or p.text(p.imports[-c - 1][5:7]) != "SkeletalMeshSocket":
            continue
        d = e["data"]
        got = {"name": "", "bone": "", "location": [0.0, 0.0, 0.0]}
        for name, _typ, _extra, _tag, s, _end in ue4de._tags(d, 0, len(d), p.names)[0]:
            if name in ("SocketName", "BoneName"):
                got["name" if name == "SocketName" else "bone"] = p.text(struct.unpack_from("<ii", d, s))
            elif name == "RelativeLocation":
                got["location"] = [float(x) for x in struct.unpack_from("<3f", d, s)]
        out.append(got)
    return out


def move_sockets(uasset: bytes, uexp: bytes, places: dict) -> tuple:
    """(uasset, uexp, [moved]) of a cooked Skeleton with sockets at a new location: {name: [x, y, z] in cm}."""
    from . import ue4de, ue4pkg
    p, done = ue4pkg.Package(uasset, uexp), []
    for e in p.exports:
        c = e["class"]
        if c >= 0 or p.text(p.imports[-c - 1][5:7]) != "SkeletalMeshSocket":
            continue
        d, name, at = e["data"], "", None
        for tag, _typ, _extra, _tag, s, _end in ue4de._tags(d, 0, len(d), p.names)[0]:
            if tag == "SocketName":
                name = p.text(struct.unpack_from("<ii", d, s))
            elif tag == "RelativeLocation":
                at = s
        if name in places and at is not None:
            e["data"] = d[:at] + struct.pack("<3f", *places[name]) + d[at + 12:]
            done.append(name)
    return (*p.write(), done)


def vehicle_info(read, base: str) -> dict:
    """Skelet en materiaalslots van een auto. read(pad) geeft de bytes van een bestand uit de pak (of gooit),
    base = pad zonder extensie, bv. Gameface/Content/SanAndreas/Vehicles/SKR_pcj600.
    Geeft {'bones', 'materials', 'source', 'warnings'}; velden zijn None als ze niet te lezen waren."""
    out = {"bones": None, "materials": None, "source": None, "sockets": [], "warnings": []}
    for suffix in ("_skel", ""):
        try:
            ua, ue = read(base + suffix + ".uasset"), read(base + suffix + ".uexp")
            s = read_summary(ua)
        except Exception as e:  # noqa: BLE001 - doorgeven als waarschuwing
            out["warnings"].append(f"{base.rsplit('/', 1)[-1]}{suffix}: {e}")
            continue
        names = s["names"]
        bones = find_ref_skeleton(ue, names)
        if bones and not out["bones"]:
            out["bones"], out["source"] = bones, base.rsplit("/", 1)[-1] + suffix
        if suffix == "_skel":
            try:
                out["sockets"] = find_sockets(ua, ue)
            except Exception as e:  # noqa: BLE001 - without sockets the car is not fitted, the rest still works
                out["warnings"].append(f"{base.rsplit('/', 1)[-1]}{suffix}: {e}")
        if suffix == "":
            st = skeleton_start(ue, names)
            if st is not None:
                out["materials"] = find_materials(ue, names, s["imports"], st)
            if out["materials"] is None:
                mats = [import_path(s["imports"], -i - 1) for i, im in enumerate(s["imports"])
                        if im["class"] in ("MaterialInstanceConstant", "Material")]
                if mats:
                    out["materials"] = [{"slot": "", "material": m} for m in mats]
                    out["warnings"].append("materiaalslots niet gevonden: alleen de gebruikte materialen")
    if not out["bones"]:
        out["warnings"].append("skelet van de auto niet gevonden in de gecookte bestanden")
    return out
