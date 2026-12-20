"""Test for plugins/ue4de.py: material instances and models from a stock Unreal 4.26 to the format of GTA Trilogy DE.
All files are generated here.

    python tests/test_ue4de.py"""
import io
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import ue4de, ue4pak  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


NAMES = ["None", "Parent", "ObjectProperty", "ScalarParameterValues", "VectorParameterValues", "TextureParameterValues",
         "ArrayProperty", "StructProperty", "ScalarParameterValue", "VectorParameterValue", "TextureParameterValue",
         "ParameterInfo", "MaterialParameterInfo", "Name", "NameProperty", "Association", "ByteProperty",
         "EMaterialParameterAssociation", "EMaterialParameterAssociation::GlobalParameter", "Index", "IntProperty",
         "ParameterValue", "FloatProperty", "LinearColor", "ExpressionGUID", "Guid", "BaseColor", "Roughness", "ColorMult",
         "MaterialInstanceConstant", "SkeletalMesh", "bHasVertexColors", "BoolProperty", "Texture2D", "/Script/Engine", "Class", "/Script/CoreUObject", "T_x", "MI_x"]


def nm(s):
    return struct.pack("<ii", NAMES.index(s), 0)


def tag(name, typ, data, extra=b""):
    return nm(name) + nm(typ) + struct.pack("<ii", len(data), 0) + extra + b"\0" + data


def struct_tag(name, sname, data):
    return tag(name, "StructProperty", data, nm(sname) + bytes(16))


NONE = nm("None")
GUID = bytes(range(16))


def tagged(param, value):
    info = tag("Name", "NameProperty", nm(param)) + tag(
        "Association", "ByteProperty", nm("EMaterialParameterAssociation::GlobalParameter"),
        nm("EMaterialParameterAssociation")) + tag("Index", "IntProperty", struct.pack("<i", -1)) + NONE
    return struct_tag("ParameterInfo", "MaterialParameterInfo", info) + value + struct_tag("ExpressionGUID", "Guid", GUID) + NONE


def array(name, sname, els):
    body = b"".join(els)
    inner = struct_tag(name, sname, body)
    return tag(name, "ArrayProperty", struct.pack("<i", len(els)) + inner, nm("StructProperty"))


def fstr(s):
    return struct.pack("<i", len(s) + 1) + s.encode() + b"\0"


def package(props, cls="MaterialInstanceConstant", native=b""):
    """Cooked package with one export, as Unreal 4.26 (unversioned) writes it."""
    body = props + NONE + struct.pack("<i", 0) + native
    names = b"".join(fstr(n) + struct.pack("<I", 0) for n in NAMES)
    imports = b"".join(nm(a) + nm(b) + struct.pack("<i", o) + nm(c) for a, b, o, c in (
        ("/Script/CoreUObject", "Class", -2, cls), ("/Script/CoreUObject", "Class", 0, "/Script/Engine"),
        ("/Script/Engine", "Texture2D", 0, "T_x")))

    def head(no, io_, eo, size, bulk):
        engine = struct.pack("<HHHI", 4, 26, 2, 0) + fstr("x")
        return (struct.pack("<I4i", ue4de.ue4asset.TAG, -7, 0, 0, 0) + struct.pack("<ii", 0, size) + fstr("None")
                + struct.pack("<I", 0x80000000) + struct.pack("<9i", len(NAMES), no, 0, 0, 1, eo, 3, io_, 0)
                + bytes(16) + bytes(16) + struct.pack("<3i", 1, 1, len(NAMES)) + engine * 2
                + struct.pack("<I", 0) + struct.pack("<i", 0) + struct.pack("<I", 0) + struct.pack("<i", 0)
                + struct.pack("<i", 0) + struct.pack("<q", bulk) + bytes(16))
    h = len(head(0, 0, 0, 0, 0))
    no, io_ = h, h + len(names)
    eo = io_ + len(imports)
    size = eo + 104
    export = struct.pack("<4i", -1, 0, 0, 0) + nm("MI_x") + struct.pack("<Iqq", 3, len(body), size) + bytes(60)
    return head(no, io_, eo, size, size + len(body)) + names + imports + export, body + b"\xc1\x83\x2a\x9e", eo, size


before = tag("Parent", "ObjectProperty", struct.pack("<i", -3))
scalar = tagged("Roughness", tag("ParameterValue", "FloatProperty", struct.pack("<f", 0.6)))
color = struct.pack("<4f", 1, 0.5, 0.25, 1)
vector = tagged("ColorMult", struct_tag("ParameterValue", "LinearColor", color))
tex = tagged("BaseColor", tag("ParameterValue", "ObjectProperty", struct.pack("<i", -3)))
props = (before + array("ScalarParameterValues", "ScalarParameterValue", [scalar, scalar])
         + array("VectorParameterValues", "VectorParameterValue", [vector])
         + array("TextureParameterValues", "TextureParameterValue", [tex]))
ua, ue, eo, hdr = package(props)
a, b, n = ue4de.fix_instance(ua, ue)
glob = struct.pack("<Bi", 2, -1)
want = (before + array("ScalarParameterValues", "ScalarParameterValue", [nm("Roughness") + glob + struct.pack("<f", 0.6) + GUID] * 2)
        + array("VectorParameterValues", "VectorParameterValue", [nm("ColorMult") + glob + color + GUID])
        + array("TextureParameterValues", "TextureParameterValue", [nm("BaseColor") + glob + struct.pack("<i", -3) + GUID]))
check(n == 3 and b == want + NONE + struct.pack("<i", 0) + b"\xc1\x83\x2a\x9e",
      "scalar, vector and texture binary (33, 45 and 33 bytes per element); the rest unchanged")
check(struct.unpack_from("<q", a, eo + 28)[0] == len(b) - 4 and struct.pack("<q", hdr + len(b) - 4) in a and len(a) == len(ua),
      "export size and BulkDataStartOffset match the new file")
check(ue4de.fix_instance(a, b) == (a, b, 0), "already in the game's format: unchanged")
bare = struct_tag("ParameterInfo", "MaterialParameterInfo", tag("Name", "NameProperty", nm("Roughness")) + NONE) + NONE
ua2, ue2, _, _ = package(array("ScalarParameterValues", "ScalarParameterValue", [bare]))
check(nm("Roughness") + glob + bytes(20) in ue4de.fix_instance(ua2, ue2)[1], "omitted fields get their default")
ot = package(props, "Texture2D")
check(ue4de.fix_instance(ot[0], ot[1])[2] == 0, "other asset types are left alone")
try:
    ue4de.fix_instance(ua, ue[:-20])
    check(False, "truncated file refused")
except ue4de.DEError:
    check(True, "truncated file refused")



def i32(*v):
    return struct.pack(f"<{len(v)}i", *v)


def lod(adjacency, colors=False, tris=2, verts=4):
    """One LOD as Unreal 4.26 writes it (2 sections), with or without AdjacencyIndexBuffer."""
    def sect(n):
        return (b"\1\0" + struct.pack("<HI", 0, 0) + i32(n, 0) + b"\1" + i32(1, 0, 0, 2) + struct.pack("<2H", 0, 1)
                + i32(verts, 1) + struct.pack("<h", -1) + bytes(16) + i32(-1) + i32(1, 7) + i32(1, 1, 0) + i32(0))
    data = (b"\1\0" + b"\2" + i32(2, tris * 3) + bytes(tris * 6) + i32(12, verts, 12, verts) + bytes(12 * verts)
            + b"\1\0" + i32(1, verts, 0, 0) + i32(8, verts) + bytes(8 * verts) + i32(4, verts) + bytes(4 * verts)
            + b"\1\0" + i32(0, 4, verts * 4, verts, 0) + i32(1, verts * 8) + bytes(verts * 8) + b"\1\0" + i32(0, 4, 0))
    if colors:
        data += b"\1\0" + i32(4, verts, 4, verts) + b"c" * (4 * verts)
    if adjacency:
        data += b"\2" + i32(2, tris * 12) + b"a" * (tris * 24)
    data += i32(0)
    return b"\1\0" + i32(0, 1) + i32(1) + b"\0\0" + i32(2) + sect(1) + sect(tris - 1) + i32(1) + b"\0\0" + struct.pack("<I", len(data)) + data


def mesh(*lods, colors=False):
    native = (b"\1\0" + bytes(28) + i32(1) + i32(-3) + nm("T_x") + bytes(28) + i32(1) + nm("MI_x") + i32(-1) + i32(1) + bytes(40)
              + i32(1) + nm("MI_x") + i32(0) + i32(1, len(lods)) + b"".join(lods) + bytes([len(lods)] * 2) + i32(0))
    flag = nm("bHasVertexColors") + nm("BoolProperty") + i32(0, 0) + b"\1\0" if colors else b""
    return package(flag, "SkeletalMesh", native)


for col in (False, True):
    stock, game = mesh(lod(True, col), lod(True, col, 3), colors=col), mesh(lod(False, col), lod(False, col, 3), colors=col)
    got = ue4de.fix_mesh(stock[0], stock[1])
    check(got == (game[0], game[1], 2), f"model: AdjacencyIndexBuffer removed from every LOD, sizes updated (colours: {col})")
    check(ue4de.fix_mesh(game[0], game[1])[2] == 0, f"model already like the game's: unchanged (colours: {col})")
bad = mesh(lod(True) + b"xx")
try:
    ue4de.fix_mesh(bad[0], bad[1])
    check(False, "model with an unknown layout refused")
except ue4de.DEError:
    check(True, "model with an unknown layout refused")

base = "Gameface/Content/SanAndreas/Vehicles/"
files = {base + "ModLab_x/MI_x.uasset": ua, base + "ModLab_x/MI_x.uexp": ue, base + "SKR_x.uasset": stock[0], base + "SKR_x.uexp": stock[1],
         base + "ModLab_x/T_x.ubulk": b"t" * 99}
with tempfile.TemporaryDirectory() as d:
    src, dst = Path(d) / "a.pak", Path(d) / "b.pak"
    src.write_bytes(ue4pak.write_pak(files))
    check(ue4de.fix_pak(src, dst) == 2, "pak: one material and one model converted")
    p = ue4pak.Pak(io.BytesIO(dst.read_bytes()))
    got = {e.path: p.read(e.path) for e in p.entries.values()}
    check(got == {**files, base + "ModLab_x/MI_x.uasset": a, base + "ModLab_x/MI_x.uexp": b,
                  base + "SKR_x.uasset": game[0], base + "SKR_x.uexp": game[1]}, "pak: same paths, rest unchanged")
    check(ue4de.fix_pak(dst, Path(d) / "c.pak") == 0 and not (Path(d) / "c.pak").exists(), "pak already fine: nothing written")

print("\n" + (f"{len(fails)} FAILED" if fails else "ALL OK"))
sys.exit(1 if fails else 0)
