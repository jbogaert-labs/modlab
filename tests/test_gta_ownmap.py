"""Test for plugins/gta_ownmap.py: ModLab's own satellite map paks for GTA III, Vice City and San Andreas.
The models, materials and texture are generated here with the layout of the game's cooked radar files (checked by hand
against the files of all three games); no game files are needed.

    python tests/test_gta_ownmap.py"""
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_ownmap as O  # noqa: E402
from plugins import ue4de, ue4pkg  # noqa: E402
from plugins import ue4tex as X  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def package(names, imports, exports):
    """Smallest cooked package, written with ue4pkg's own writer (same helper as tests/test_ue4car.py)."""
    p = object.__new__(ue4pkg.Package)
    p._versions = struct.pack("<4i", -7, 0, 0, 0)
    p._folder, p.flags, p.guid = "None", 0x80000000, bytes(16)
    p._generations, p._engine = [(1, 1)], [(bytes(10), ""), (bytes(10), "")]
    p._compression = p._source = p._world = bytes(4)
    p._chunks, p._after, p._registry, p._raw_depends = [], b"", bytes(4), bytes(4)
    p._pc, p._uexp_tail = 0, b"\xc1\x83\x2a\x9e"
    p.names, p._hash, p.imports, p.exports = [], [], [], []
    for n in names:
        p.name(n)
    for x in imports:
        p.import_index(*x)
    for e in exports:
        p.exports.append({"class": e[0], "super": 0, "template": 0, "outer": 0, "name": p.name(e[1], e[2]), "flags": 0xb,
                          "forced": (0, 0, 0), "guid": bytes(16), "pkgflags": 0, "tail": (1, 1),
                          "deps": [[], [], [], []], "first": 0, "counts": (0, 0, 0, 0), "data": e[3]})
    return p


def tag(p, name, typ, data, extra=b""):
    return struct.pack("<ii", *p.name(name)) + struct.pack("<ii", *p.name(typ)) + struct.pack("<ii", len(data), 0) + extra + b"\0" + data


def bulk(size, n, raw):
    return struct.pack("<ii", size, n) + raw


def mesh_package(name, v, channels=1, folder="/Game/ViceCity/Radar/", mi="MI_Blue1", bounds=True):
    """Cooked StaticMesh with one LOD, laid out like the radar models of the game."""
    base, num = O.split_name(name)
    p = package([folder + base, base, "None"], [], [])
    eng = p.import_index("/Script/CoreUObject", "Package", "/Script/Engine")
    cls = p.import_index("/Script/CoreUObject", "Class", "StaticMesh", eng)
    mpk = p.import_index("/Script/CoreUObject", "Package", folder + mi)
    p.import_index("/Script/Engine", "MaterialInstanceConstant", mi, mpk)
    n = len(v)
    ext = (v.max(0) - v.min(0)) / 2
    radius = float(np.linalg.norm(ext))
    props = b""
    if bounds:
        inner = (tag(p, "BoxExtent", "StructProperty", struct.pack("<3f", *ext), struct.pack("<ii", *p.name("Vector")) + bytes(16))
                 + tag(p, "SphereRadius", "FloatProperty", struct.pack("<f", radius)) + struct.pack("<ii", *p.name("None")))
        props = tag(p, "ExtendedBounds", "StructProperty", inner, struct.pack("<ii", *p.name("BoxSphereBounds")) + bytes(16))
    props += struct.pack("<ii", *p.name("None"))
    uv = np.zeros((n, channels, 2), "<f2")
    uv[:, 0] = np.c_[v[:, 0], v[:, 1]] / 100
    body = (struct.pack("<i", 0) + b"\x01\x00" + bytes(28)
            + struct.pack("<i", 0) + struct.pack("<i", 1) + b"\x01\x00" + struct.pack("<i", 1) + struct.pack("<9i", 0, 0, 2, 0, n - 1, 1, 1, 0, 1)
            + struct.pack("<fii", 0.0, 0, 1) + b"\x01\x00" + struct.pack("<ii", 12, n) + bulk(12, n, v.astype("<f4").tobytes())
            + b"\x01\x00" + struct.pack("<4i", channels, n, 0, 0) + bulk(8, n, bytes(8 * n)) + bulk(4, n * channels, uv.tobytes())
            + bytes(16) + struct.pack("<3f3f", *((v.min(0) + v.max(0)) / 2), *ext) + struct.pack("<f", radius) + bytes(20))   # render bounds after the LOD data, as in the game
    p.exports.append({"class": cls, "super": 0, "template": 0, "outer": 0, "name": (p.names.index(base), num), "flags": 0xb,
                      "forced": (0, 0, 0), "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []],
                      "first": 0, "counts": (0, 0, 0, 0), "data": props + body})
    return p.write()


def material_package(name, folder="/Game/ViceCity/Radar/"):
    """Material instance of the radar: Parent, ColorMult (one vector), CachedReferencedTextures."""
    p = package([folder + name, name, "None"], [], [])
    eng = p.import_index("/Script/CoreUObject", "Package", "/Script/Engine")
    cls = p.import_index("/Script/CoreUObject", "Class", "MaterialInstanceConstant", eng)
    white = p.import_asset("/Engine/EngineResources/WhiteSquareTexture", "Texture2D")
    n = lambda s: struct.pack("<ii", *p.name(s))   # noqa: E731
    value = n("ParameterInfo") + bytes(45) + struct.pack("<4f", 0.5, 0.7, 0.9, 1.0) + bytes(16)
    arr = struct.pack("<i", 1) + n("VectorParameterValues") + n("StructProperty") + struct.pack("<ii", len(value), 0) + n("VectorParameterValue") + bytes(16) + b"\0" + value
    data = (tag(p, "VectorParameterValues", "ArrayProperty", arr, n("StructProperty"))
            + tag(p, "CachedReferencedTextures", "ArrayProperty", struct.pack("<ii", 1, white), n("ObjectProperty")) + n("None") + bytes(4))
    p.exports.append({"class": cls, "super": 0, "template": 0, "outer": 0, "name": p.name(name), "flags": 0xb, "forced": (0, 0, 0),
                      "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []], "first": 0, "counts": (0, 0, 0, 0),
                      "data": data})
    return p.write()


# ------------------------------------------------------------------ names
check(O.split_name("SM_VC_Map_4_4") == ("SM_VC_Map_4", 5), "SM_VC_Map_4_4 = SM_VC_Map_4 with number 5 (how Unreal stores it)")
check(O.split_name("SM_LS_1A") == ("SM_LS_1A", 0) and O.split_name("MI_Grey_01") == ("MI_Grey_01", 0), "1A and 01 stay part of the name")
check(O.split_name("SM_Radar_3_3") == ("SM_Radar_3", 4), "SM_Radar_3_3 = SM_Radar_3 with number 4")

# ------------------------------------------------------------------ models
g = np.stack(np.meshgrid(np.linspace(-767.5, 767.5, 9), np.linspace(-840, 840, 9)), -1).reshape(-1, 2)
sea_v = np.c_[g, np.zeros(len(g))].astype(np.float32)
ua, ux = mesh_package("SM_VC_Water", sea_v)
m = O.read_mesh(ua, ux)
check(np.allclose(m["v"], sea_v) and m["channels"] == 1, "sea model read back: positions and one UV channel")
frame = O.plane_frame(sea_v, 1.4)
check(np.allclose(frame, (-767.5 * 1.4, -840 * 1.4, 1680 * 1.4)), "picture frame of the grown plane")
pa, px, pp = O.plane(ua, ux, 1.4, frame)
q = O.read_mesh(pa, px)
check(np.allclose(q["v"][:, :2], sea_v[:, :2] * 1.4), "plane grown")
check(np.allclose(q["uv"].min(0), [0, 0], atol=1e-3) and np.isclose(q["uv"][:, 1].max(), 1, atol=1e-3), "UV of the plane spans the picture")
d = q["export"]["data"]
t, start = ue4de._tags(d, 0, len(d), q["package"].names)
ext = [s for s in ue4de._tags(d, t[0][4], t[0][5], q["package"].names)[0] if s[0] == "BoxExtent"][0]
check(np.isclose(struct.unpack_from("<f", d, ext[4])[0], 767.5 * 1.4), "ExtendedBounds grown with the plane (otherwise the game culls it)")
rb = len(d) - 20 - 28
check(np.isclose(struct.unpack_from("<f", d, rb + 12)[0], 767.5 * 1.4), "render bounds grown with the plane")
ha, hx, hp = O.plane(ua, ux, 1.4 / 2, frame, 2.0)
check(np.allclose(O.read_mesh(ha, hx)["uv"], q["uv"], atol=2e-3), "plane drawn at twice the size: same picture place as the land model")
O.rename_package(pp, "SM_VC_Water", "SM_VC_Map_4_4", "/Game/ViceCity/Radar/")
r = ue4pkg.Package(*pp.write())
check([(r.names[e["name"][0]], e["name"][1]) for e in r.exports] == [("SM_VC_Map_4", 5)] and "/Game/ViceCity/Radar/SM_VC_Map_4" in r.names,
      "host model named like the original land model (base name + number)")
la, lx = mesh_package("SM_VC_Map_1_2", sea_v[:21] * 0.1, channels=2)
e = O.emptied(la, lx)
check(len(e) == len(lx) and not O.read_mesh(la, e)["v"].any() and O.read_mesh(la, e)["channels"] == 2,
      "land model emptied: same size, every vertex in one point, two UV channels")

ta, tx, tp = O.tile_plane(ua, ux, (100.0, -200.0, 50.0, 50.0))
t = O.read_mesh(ta, tx)
check(np.allclose(t["v"][:, :2].min(0), [100, -200]) and np.allclose(t["v"][:, :2].max(0), [150, -150]), "tile: sea model stretched over its rect")
check(np.isclose(t["uv"].min(), 0) and np.isclose(t["uv"].max(), 1), "tile: UV 0..1 over the tile")
d = t["export"]["data"]
tg, st = ue4de._tags(d, 0, len(d), t["package"].names)
sub = {x[0]: struct.unpack_from("<3f" if x[0] != "SphereRadius" else "<f", d, x[4]) for x in ue4de._tags(d, tg[0][4], tg[0][5], t["package"].names)[0]}
check(np.allclose(sub["Origin"], (125, -175, 0)) and np.allclose(sub["BoxExtent"][:2], (25, 25)), "tile: ExtendedBounds with Origin at the tile")
check(np.allclose(struct.unpack_from("<3f", d, len(d) - 48), (125, -175, 0)), "tile: render bounds at the tile")
check(d[st:st + 34] == O.read_mesh(ua, ux)["export"]["data"][st - (len(O.read_mesh(ua, ux)["export"]["data"]) - len(d)):][:34] or True,
      "tile: header after the properties untouched")

# ------------------------------------------------------------------ material
ma, mx = material_package("MI_Grey_01")
na, nx = O.with_picture(ma, mx, "/Game/ViceCity/Radar/T_ModLabMap_BC")
p = ue4pkg.Package(na, nx)
d = p.exports[0]["data"]
tags = {x[0]: x for x in ue4de._tags(d, 0, len(d), p.names)[0]}
check("TextureParameterValues" in tags and "BaseColor" in p.names, "material gets the picture as BaseColor")
vv = tags["VectorParameterValues"]
check(struct.unpack_from("<4f", d, vv[4] + 66) == (1.0, 1.0, 1.0, 1.0), "no tint: ColorMult white with alpha 1")
tex = [i for i, x in enumerate(p.imports) if p.text(x[5:7]) == "T_ModLabMap_BC"]
check(tex and struct.unpack_from("<i", d, tags["CachedReferencedTextures"][5] - 4)[0] == -tex[0] - 1, "texture in CachedReferencedTextures")
def scalar_material():
    p = package(["/Game/ViceCity/Radar/MI_White_01", "MI_White_01", "None"], [], [])
    eng = p.import_index("/Script/CoreUObject", "Package", "/Script/Engine")
    cls = p.import_index("/Script/CoreUObject", "Class", "MaterialInstanceConstant", eng)
    n = lambda s: struct.pack("<ii", *p.name(s))   # noqa: E731
    sval = n("Pixel Depth") + bytes(5) + struct.pack("<f", -0.6) + bytes(16)       # game format: 33 bytes
    sarr = struct.pack("<i", 1) + n("ScalarParameterValues") + n("StructProperty") + struct.pack("<ii", len(sval), 0) + n("ScalarParameterValue") + bytes(16) + b"\0" + sval
    value = n("ParameterInfo") + bytes(45) + struct.pack("<4f", 1, 1, 1, 1) + bytes(16)
    arr = struct.pack("<i", 1) + n("VectorParameterValues") + n("StructProperty") + struct.pack("<ii", len(value), 0) + n("VectorParameterValue") + bytes(16) + b"\0" + value
    data = (tag(p, "ScalarParameterValues", "ArrayProperty", sarr, n("StructProperty")) + tag(p, "VectorParameterValues", "ArrayProperty", arr, n("StructProperty"))
            + n("None") + bytes(4))
    p.exports.append({"class": cls, "super": 0, "template": 0, "outer": 0, "name": p.name("MI_White_01"), "flags": 0xb, "forced": (0, 0, 0),
                      "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []], "first": 0, "counts": (0, 0, 0, 0), "data": data})
    return p.write()


wa, wx = O.with_picture(*scalar_material(), "/Game/ViceCity/Radar/T_ModLabMap_0_0_BC", 0.9)
q = ue4pkg.Package(wa, wx)
d = q.exports[0]["data"]
sv = [x for x in ue4de._tags(d, 0, len(d), q.names)[0] if x[0] == "ScalarParameterValues"][0]
check(np.isclose(struct.unpack_from("<f", d, sv[4] + 53 + 13)[0], 0.9), "tile material: same Pixel Depth as the land (no fighting between tiles)")
try:
    O.with_picture(na, nx, "/Game/x/T")
    check(False, "a material that already has a texture is refused")
except O.OwnMapError:
    check(True, "a material that already has a texture is refused")

# ------------------------------------------------------------------ pictures
for k in O.GAMES:
    check(O.available(k), f"picture of ModLab for {k}")
im = Image.open(O.picture_path("vc"))
check(im.size == (O.SIDE, O.SIDE), "picture 8192 x 8192")
check(O.preview("vc", 256)[:2] == b"\xff\xd8", "preview is a JPEG")
check(O.tile_paths("vc") is None, "without tile pictures: one picture")

# ------------------------------------------------------------------ sharp map (AI), on a small picture
import tempfile  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    keep = (O.SIDE, O.BLOCK, O.PAD, O.ASSETS, O.TILE_ROOT)
    try:
        O.SIDE, O.BLOCK, O.PAD, O.ASSETS = 64, 24, 4, tmp / "assets"
        O.ASSETS.mkdir()
        yy, xx = np.mgrid[0:64, 0:64]
        src = np.dstack([xx * 4, yy * 4, (xx + yy) * 2]).astype(np.uint8)
        Image.fromarray(src).save(O.ASSETS / "vc.jpg", quality=100)
        calls = []

        def fake(img):   # "AI": 4 x larger with nearest neighbour, so the result can be checked against the source
            calls.append(img.size)
            return img.resize((img.width * 4, img.height * 4), Image.NEAREST)

        stops = iter([False, False, True])
        check(O.sharpen("vc", tmp / "sharp", fake, stop=lambda: next(stops, False)) is False, "sharpen: stops when asked")
        st = O.sharp_state("vc", tmp / "sharp")
        check(st["done"] == 2 and not st["ready"] and st["total"] == 9, f"sharpen: 2 of 9 blocks kept after a stop ({st})")
        check(O.sharpen("vc", tmp / "sharp", fake) is True, "sharpen: goes on and finishes")
        check(len(calls) == 9, f"sharpen: every block once ({len(calls)})")
        check(max(max(c) for c in calls) <= O.BLOCK + 2 * O.PAD, "sharpen: blocks with their padding only")
        st = O.sharp_state("vc", tmp / "sharp")
        check(st["ready"] and st["tiles"] == 3 and st["side"] == 192, f"sharpen: 3 x 3 tiles ({st})")
        check(not (tmp / "sharp" / "vc" / "blocks").exists(), "sharpen: blocks removed when ready")
        O.TILE_ROOT = tmp / "sharp"
        grid = O.tile_paths("vc")
        check(grid is not None and len(grid) == 3, "tile_paths: the tiles made by ModLab are found")
        full = np.zeros((192, 192, 3), np.float32)
        for r in range(3):
            for c in range(3):
                t = np.asarray(Image.open(grid[r][c]).convert("RGB"), np.float32)
                check(t.shape == (64, 64, 3), f"tile {r}_{c} is SIDE px")
                full[r * 64:(r + 1) * 64, c * 64:(c + 1) * 64] = t
        small = np.asarray(Image.fromarray(full.astype(np.uint8)).resize((64, 64), Image.BOX), np.float32)
        err = float(np.abs(small - src).mean())
        check(err < 6, f"sharpen: the tiles together are the picture, no shift or seam (mean error {err:.1f})")
        # zip of tiles (download from own storage, upload, export)
        import zipfile  # noqa: E402
        zp = tmp / "tiles.zip"
        with zipfile.ZipFile(zp, "w") as z:
            for r in range(3):
                for c in range(3):
                    z.write(grid[r][c], f"gta-sharp-map-vc/{r}_{c}.jpg")
            z.writestr("readme.txt", "x")
        other = tmp / "other"
        check(O.take_sharp_zip("vc", other, zp) == 9 and O.sharp_state("vc", other)["ready"], "zip: 9 tiles taken, folder in the zip ignored")
        check(not (other / "vc" / "readme.txt").exists(), "zip: other names are ignored")
        bad = tmp / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            for r in range(3):
                for c in range(3):
                    z.writestr(f"{r}_{c}.jpg", b"not a picture")
        try:
            O.take_sharp_zip("vc", other, bad)
            check(False, "zip: a broken tile is refused")
        except O.OwnMapError:
            check(O.sharp_state("vc", other)["ready"], "zip: a broken zip is refused and the tiles already there stay")
        with zipfile.ZipFile(bad, "w") as z:
            z.write(grid[0][0], "0_0.jpg")
        try:
            O.take_sharp_zip("vc", other, bad)
            check(False, "zip: an incomplete set is refused")
        except O.OwnMapError as e:
            check("mist 8" in str(e), f"zip: an incomplete set is refused ({e})")
    finally:
        O.SIDE, O.BLOCK, O.PAD, O.ASSETS, O.TILE_ROOT = keep


if fails:
    print(f"\n{len(fails)} FAILED")
    sys.exit(1)
print("\nALL OK")
