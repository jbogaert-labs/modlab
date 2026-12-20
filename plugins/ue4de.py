"""Convert assets cooked by a stock Unreal 4.26 to the format of GTA Trilogy DE.

The game runs on a modified Unreal 4.26 that stores two things differently. When it reads a stock cooked file it loses
its place in the data: 'Fatal error!' or a hang while loading, just before the player spawns.

1. Material instances: parameters have a binary layout, where a stock Unreal writes tagged properties. Per element:

    ParameterInfo  = FName Name (8), uint8 Association, int32 Index                                (13 bytes)
    ParameterValue = float (4) | FLinearColor (16) | int32 package index of the texture (4)
    ExpressionGUID = 16 bytes                                              (33, 45 and 33 bytes in total)

2. SkeletalMesh: a stock Unreal writes an AdjacencyIndexBuffer per LOD (for tessellation, 12 indices per triangle) after
   the weights and colours. The game has none and reads the next part of the model there.

Checked against the game's own SKR_pcj600 and SKR_nrg500 (read to the last byte) and against what CUE4Parse and
MeshAibRemover (hypermodule) know about this game. fix_pak() rewrites only those parts; the rest of the pak stays the
same byte for byte. Error messages are in Dutch like the rest of the server; ui/i18n-en.js translates them.
"""
from __future__ import annotations

import struct

from plugins import ue4asset, ue4pak

VALUE_SIZE = {"ScalarParameterValue": 4, "VectorParameterValue": 16, "TextureParameterValue": 4}
ASSOCIATION = {"LayerParameter": 0, "BlendParameter": 1, "GlobalParameter": 2}
CLASS = "MaterialInstanceConstant"
MESH = "SkeletalMesh"
READ_LIMIT = 512 << 20


class DEError(Exception):
    pass


def _name(b, i, names):
    idx, num = struct.unpack_from("<ii", b, i)
    if not 0 <= idx < len(names) or num < 0:
        raise DEError(f"ongeldige naam op {i}")
    return names[idx] if not num else f"{names[idx]}_{num - 1}"


def _tags(b, i, end, names):
    """Tagged properties from i: ([(name, type, extra, tag, start, end)], position after 'None')."""
    out = []
    while True:
        tag = i
        name = _name(b, i, names)
        i += 8
        if name == "None":
            return out, i
        typ = _name(b, i, names)
        size, _idx = struct.unpack_from("<ii", b, i + 8)
        i += 16
        extra = ""
        if typ == "StructProperty":
            extra = _name(b, i, names)
            i += 24
        elif typ == "BoolProperty":
            i += 1
        elif typ in ("ByteProperty", "EnumProperty", "ArrayProperty", "SetProperty"):
            extra = _name(b, i, names)
            i += 8
        elif typ == "MapProperty":
            i += 16
        if b[i]:
            i += 16
        i += 1
        if size < 0 or i + size > end:
            raise DEError(f"{name}: ongeldige grootte {size}")
        out.append((name, typ, extra, tag, i, i + size))
        i += size


def _element(b, i, end, names, struct_name):
    """One element of tagged properties -> (binary form, position after it). Missing fields get their default."""
    props, after = _tags(b, i, end, names)
    info_name, assoc, index = None, 2, -1
    value, guid = bytes(VALUE_SIZE[struct_name]), bytes(16)
    for name, _typ, _extra, _tag, s, e in props:
        if name == "ParameterInfo":
            for n2, t2, _x2, _g2, s2, e2 in _tags(b, s, e, names)[0]:
                if n2 == "Name":
                    info_name = b[s2:e2]
                elif n2 == "Association":
                    if t2 == "ByteProperty" and e2 - s2 == 1:
                        assoc = b[s2]
                    else:
                        assoc = ASSOCIATION[_name(b, s2, names).split("::")[-1]]
                elif n2 == "Index":
                    index = struct.unpack_from("<i", b, s2)[0]
        elif name == "ParameterValue":
            value = b[s:e]
        elif name == "ExpressionGUID":
            guid = b[s:e]
    if info_name is None or len(info_name) != 8 or len(value) != VALUE_SIZE[struct_name] or len(guid) != 16:
        raise DEError(f"{struct_name}: onverwachte velden")
    return info_name + struct.pack("<Bi", assoc, index) + value + guid, after


def _summary(u):
    """What we need from the header: names, imports, exports (table position) and where BulkDataStartOffset is."""
    r = ue4asset._R(u)
    if r.u32() != ue4asset.TAG:
        raise DEError("geen Unreal-pakket")
    r.take(16)
    r.take(20 * r.i32())
    header = r.i32()
    r.fstring()
    flags = r.u32()
    if not flags & ue4asset.PKG_FILTER_EDITOR_ONLY:
        raise DEError("niet gecookt")
    nn, no, _gc, _go, ec, eo, ic, io_, _dep = (r.i32() for _ in range(9))
    r.take(16)                                  # soft package references, searchable names, thumbnails
    r.take(16)                                  # guid
    r.take(8 * r.i32())                         # generations
    for _ in range(2):                          # engine versions
        r.take(10)
        r.fstring()
    r.take(4)                                   # compression flags
    if r.i32():
        raise DEError("gecomprimeerd pakket")
    r.take(4)
    for _ in range(r.i32()):
        r.fstring()
    r.take(4)                                   # asset registry
    bulk_at = r.i
    q = ue4asset._R(u, no)
    names = []
    for _ in range(nn):
        names.append(q.fstring())
        q.take(4)
    return header, names, (ec, eo), (ic, io_), bulk_at


def _single_export(uasset, uexp):
    """Package with one export: (names, class, start, end, header size, where its size is, where BulkDataStartOffset is)."""
    header, names, (ec, eo), (ic, io_), bulk_at = _summary(uasset)
    if ec != 1:
        return None
    cls = struct.unpack_from("<i", uasset, eo)[0]
    if not (cls < 0 and -cls <= ic):
        return None
    size, offset = struct.unpack_from("<qq", uasset, eo + 28)
    start = offset - header
    if start != 0 or size + 4 != len(uexp):
        raise DEError("onverwachte indeling van de export")
    if struct.unpack_from("<q", uasset, bulk_at)[0] != header + size:
        raise DEError("onverwachte kop (BulkDataStartOffset)")
    return names, _name(uasset, io_ + 28 * (-cls - 1) + 20, names), 0, size, header, eo + 28, bulk_at


def _resized(uasset, size_at, bulk_at, header, uexp):
    u = bytearray(uasset)
    struct.pack_into("<q", u, size_at, len(uexp) - 4)
    struct.pack_into("<q", u, bulk_at, header + len(uexp) - 4)
    return bytes(u)


def fix_instance(uasset: bytes, uexp: bytes):
    """(uasset, uexp, number of converted lists). Not a material instance or already converted: unchanged, 0."""
    x = _single_export(uasset, uexp)
    if x is None or x[1] != CLASS:
        return uasset, uexp, 0
    names, _cls, start, end, header, size_at, bulk_at = x
    out, done, changed = bytearray(), 0, 0
    for _n, typ, extra, tag, s, e in _tags(uexp, start, end, names)[0]:
        if typ != "ArrayProperty" or extra != "StructProperty":
            continue
        count = struct.unpack_from("<i", uexp, s)[0]
        inner = s + 4                           # element tag: name, type, size, index, struct, guid, flag
        body = inner + 49
        if body > e or _name(uexp, inner + 24, names) not in VALUE_SIZE or not count:
            continue
        sname = _name(uexp, inner + 24, names)
        if struct.unpack_from("<i", uexp, inner + 16)[0] == count * (29 + VALUE_SIZE[sname]):
            continue                            # already in the game's format
        i, els = body, []
        for _ in range(count):
            el, i = _element(uexp, i, e, names, sname)
            els.append(el)
        if i != e:
            raise DEError(f"{_n}: {e - i} bytes over")
        data = b"".join(els)
        new = uexp[s:inner + 16] + struct.pack("<i", len(data)) + uexp[inner + 20:body] + data
        out += uexp[done:tag + 16] + struct.pack("<i", len(new)) + uexp[tag + 20:s] + new
        done = e
        changed += 1
    if not changed:
        return uasset, uexp, 0
    out += uexp[done:]
    return _resized(uasset, size_at, bulk_at, header, out), bytes(out), changed


def _bulk(r):
    """TArray preceded by its element size (BulkSerialize): (size, count)."""
    size, n = r.i32(), r.i32()
    if size < 0 or n < 0:
        raise DEError("ongeldige buffer in het model")
    r.take(size * n)
    return size, n


def _section(r):
    """Skip one FSkelMeshRenderSection; returns its number of triangles."""
    r.take(2 + 2 + 4)                           # strip flags, material, first index
    tris = r.u32()
    r.take(4 + 1 + 4 + 4)                       # tangents, mask, shadow, first vertex
    if r.i32():
        raise DEError("model met stof (cloth): niet ondersteund")
    r.take(2 * r.i32())                         # bones
    r.take(4 + 4 + 2 + 20)                      # vertices, influences, cloth
    r.take(4 * r.i32())                         # duplicated vertices
    r.take(8 * r.i32())
    r.take(4)
    return tris


def fix_mesh(uasset: bytes, uexp: bytes):
    """(uasset, uexp, number of LODs whose AdjacencyIndexBuffer was removed). Not a SkeletalMesh or already fine: 0."""
    x = _single_export(uasset, uexp)
    if x is None or x[1] != MESH:
        return uasset, uexp, 0
    names, _cls, start, end, header, size_at, bulk_at = x
    props, pos = _tags(uexp, start, end, names)
    colors = any(n == "bHasVertexColors" and uexp[tag + 24] for n, _t, _x, tag, _s, _e in props)
    for adjacency in (True, False):             # stock Unreal first, then the game's layout
        try:
            cuts = _lods(uexp, pos, end, colors, adjacency)
            break
        except (DEError, ue4asset.AssetError, struct.error) as e:
            error = e
    else:
        raise DEError(f"indeling van het model niet herkend: {error}")
    if not cuts:
        return uasset, uexp, 0
    out, done = bytearray(), 0
    for size_pos, size, a, b in cuts:           # BuffersSize of the LOD includes the buffer
        out += uexp[done:size_pos] + struct.pack("<I", size - (b - a)) + uexp[size_pos + 4:a]
        done = b
    out += uexp[done:]
    return _resized(uasset, size_at, bulk_at, header, out), bytes(out), len(cuts)


def _lods(uexp, pos, end, colors, adjacency):
    """Read all LODs up to exactly the end of the export: [(position of BuffersSize, BuffersSize, start, end)] for
    every AdjacencyIndexBuffer."""
    r = ue4asset._R(uexp, pos)
    r.take(4 + 2 + 28)                          # guid flag, strip flags, bounds
    r.take(40 * r.i32())                        # material slots
    r.take(12 * r.i32())                        # skeleton: bones, rest pose, names
    r.take(40 * r.i32())
    r.take(12 * r.i32())
    if r.i32() != 1:
        raise DEError("model is niet gecookt")
    cuts = []
    for _ in range(r.i32()):
        r.take(2)
        if r.i32() or not r.i32():
            raise DEError("LOD staat niet in het bestand zelf")
        r.take(2 * r.i32())
        tris = sum(_section(r) for _ in range(r.i32()))
        r.take(2 * r.i32())
        size_pos = r.i
        size = r.u32()
        data = r.i
        strip = r.take(2)
        r.take(1)
        if _bulk(r)[1] != tris * 3:
            raise DEError("aantal indexen klopt niet met de driehoeken")
        r.take(8)
        _bulk(r)                                # positions
        r.take(18)
        _bulk(r), _bulk(r)                      # tangents, UVs
        r.take(22)
        _bulk(r)                                # weights
        r.take(6)
        _bulk(r)
        if colors:
            r.take(6)
            if r.i32():
                _bulk(r)
        if adjacency and not strip[1] & 1:
            a = r.i
            if r.take(1)[0] not in (2, 4) or _bulk(r)[1] not in (0, tris * 12):
                raise DEError("geen AdjacencyIndexBuffer")
            cuts.append((size_pos, size, a, r.i))
        if r.i32() or r.i - data != size:       # weight profiles
            raise DEError("grootte van de LOD klopt niet")
    if end - r.i != 6:
        raise DEError(f"{end - r.i} bytes over")
    return cuts


def fix_pak(src, dst) -> int:
    """Write pak src (path) as dst (path) with converted material instances and models; returns the number of
    converted assets. 0 = nothing to do, dst is not created."""
    with open(src, "rb") as h:
        p = ue4pak.Pak(h)
        paths = {e.path.lower(): e.path for e in p.entries.values()}
        new = {}
        for low, path in paths.items():
            exp = low[:-7] + ".uexp"
            name = low.rsplit("/", 1)[-1]
            fix = fix_instance if name.startswith("mi_") else fix_mesh if name.startswith("skr_") else None
            if not low.endswith(".uasset") or exp not in paths or fix is None:
                continue
            a, b, n = fix(p.read(path), p.read(paths[exp], READ_LIMIT))
            if n:
                new[path], new[paths[exp]] = a, b
        if not new:
            return 0
        files = {path: new[path] if path in new else (lambda q=path: p.read(q, READ_LIMIT)) for path in paths.values()}
        with open(dst, "wb") as out:
            ue4pak.write_pak(files, out)
    return len(new) // 2
