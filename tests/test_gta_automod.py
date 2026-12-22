"""Test voor de GTA V-automod: plugins/gta5 (rpf, rsc, texture, drawable, awc, meta, dlc, export), gta_bankfit en
gta_automod.

    python tests/test_gta_automod.py

De lezers zijn bij het bouwen gecontroleerd met echte add-on-mods (model, texturen, motorgeluid). In de repo staat
geen game- of mod-data: deze test bouwt zelf een kleine dlc.rpf met een nagemaakt model (.yft), texturen (.ytd), een
.awc met korrels, meta-bestanden en een gxt2, plus een nep-share met de Trilogy (zoals tests/test_gta.py)."""
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_bankfit as B  # noqa: E402
from plugins import ue4pak  # noqa: E402
from plugins.gta5 import awc, dlc, drawable, export, meta, rpf, rsc, texture  # noqa: E402

SYS, GFX = rsc.SYSTEM, rsc.GRAPHICS


# ====================================================================== nagemaakte bestanden
def res_flags(size, nibble):
    """Vlaggen voor een stuk van minstens `size` bytes; nibble = vier bits van de resource-versie."""
    if not size:
        return nibble << 28
    s = 0
    while (0x200 << s) * 15 < size:
        s += 1
    n = -(-size // (0x200 << s))
    f = s | (nibble << 28)
    for bit, shift in ((1, 27), (2, 26), (4, 25), (8, 24)):
        if n & bit:
            f |= 1 << shift
    return f


def make_resource(version, system, graphics=b""):
    sf, gf = res_flags(len(system), version >> 4), res_flags(len(graphics), version & 0xF)
    data = bytes(system) + bytes(rsc.flags_size(sf) - len(system)) + bytes(graphics) \
        + bytes(rsc.flags_size(gf) - len(graphics))
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return b"RSC7" + struct.pack("<III", version, sf, gf) + c.compress(data) + c.flush()


class Seg:
    """Stuk geheugen van een resource in opbouw."""

    def __init__(self, base):
        self.b, self.base = bytearray(), base

    def alloc(self, n, align=16):
        self.b += bytes(-len(self.b) % align)
        off = len(self.b)
        self.b += bytes(n)
        return off

    def put(self, off, fmt, *v):
        struct.pack_into("<" + fmt, self.b, off, *v)

    def add(self, data, align=16):
        off = self.alloc(len(data), align)
        self.b[off:off + len(data)] = data
        return self.base + off

    def text(self, s):
        return self.add(s.encode() + b"\0", 1)


def make_ytd():
    """Texturenwoordenboek: body_d (DXT1 8x8, 2 niveaus, rood), glass (A8R8G8B8 4x4), norm (DXT5 4x4)."""
    s, g = Seg(SYS), Seg(GFX)
    root = s.alloc(0x40)
    red = bytes.fromhex("00f800f800000000")
    blue5 = bytes.fromhex("ffff000000000000") + bytes.fromhex("1f001f0000000000")
    texs = [("body_d", 8, 8, texture.DXT1, 2, red * 4 + red),
            ("glass", 4, 4, texture.A8R8G8B8, 1, bytes([10, 20, 30, 128]) * 16),
            ("norm", 4, 4, texture.DXT5, 1, blue5)]
    ptrs = []
    for name, w, h, fmt, levels, px in texs:
        t = s.alloc(0x90)
        s.put(t + 0x28, "Q", s.text(name))
        s.put(t + 0x50, "HHHHI", w, h, 1, 0, fmt)
        s.put(t + 0x5D, "B", levels)
        s.put(t + 0x70, "Q", g.add(px))
        ptrs.append(SYS + t)
    s.put(root + 0x30, "QHH", s.add(struct.pack(f"<{len(ptrs)}Q", *ptrs)), len(ptrs), len(ptrs))
    return make_resource(13, s.b, g.b)


def box(cx, cy, cz, sx, sy, sz):
    """Doos: (8 punten, 12 driehoeken)."""
    v = [(cx + dx * sx, cy + dy * sy, cz + dz * sz) for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    tri = [i for q in quads for i in (q[0], q[1], q[2], q[0], q[2], q[3])]
    return v, tri


def make_yft(name="testcar"):
    """Voertuig: chassis (doos), deur (doos aan bot door_dside_f), ruit (vlak), één wielmodel voor twee wielen.
    Materialen: lak (vehicle_paint1, lakplek 1, textuur body_d), band (vehicle_tire), glas (vehicle_vehglass)."""
    s = Seg(SYS)
    frag = s.alloc(0x140)
    s.put(frag + 0x58, "Q", s.text("pack:/" + name))

    def texbase(tname):
        t = s.alloc(0x50)
        s.put(t + 0x28, "Q", s.text(tname))
        return SYS + t

    def shader(sname, tname, colour):
        fx = s.alloc(0x30)
        blk = s.alloc(2 * 16 + 16 + 2 * 4)
        s.put(blk, "BBHIQ", 0, 0, 0, 0, texbase(tname))
        s.put(blk + 16, "BBHIQ", 1, 0, 0, 0, SYS + blk + 32)
        s.put(blk + 32, "4f", *colour, 0.0)
        s.put(blk + 48, "II", meta.joaat("DiffuseSampler"), meta.joaat("matDiffuseColor"))
        s.put(fx, "QI", SYS + blk, meta.joaat(sname))
        s.put(fx + 0x10, "B", 2)
        return SYS + fx

    shaders = [shader("vehicle_paint1", "body_d", (2, 1, 1)), shader("vehicle_tire", "tire_d", (2, 5, 5)),
               shader("vehicle_vehglass", "glass", (1, 1, 1))]
    sg = s.alloc(0x40)
    s.put(sg + 0x10, "QH", s.add(struct.pack("<3Q", *shaders)), 3)

    bones = [("chassis", -1, 0, (0, 0, 0)), ("door_dside_f", 0, 100, (-0.9, 0.5, 0.2)),
             ("wheel_lf", 0, 27922, (-0.8, 1.2, -0.3)), ("wheel_rf", 0, 26418, (0.8, 1.2, -0.3))]
    barr = s.alloc(80 * len(bones))
    for i, (bn, parent, tag, tr) in enumerate(bones):
        b = barr + i * 80
        s.put(b, "4f", 0, 0, 0, 1)
        s.put(b + 0x10, "3f", *tr)
        s.put(b + 0x20, "3f", 1, 1, 1)
        s.put(b + 0x32, "h", parent)
        s.put(b + 0x38, "Q", s.text(bn))
        s.put(b + 0x44, "H", tag)
    skel = s.alloc(0x70)
    s.put(skel + 0x20, "Q", SYS + barr)
    s.put(skel + 0x5E, "H", len(bones))
    poses = s.alloc(0x20 + 48 * len(bones))
    s.put(poses + 0x10, "B", len(bones))
    for i, (_bn, _p, _t, tr) in enumerate(bones):
        s.put(poses + 0x20 + i * 48, "12f", 1, 0, 0, tr[0], 0, 1, 0, tr[1], 0, 0, 1, tr[2])
    s.put(frag + 0xA8, "Q", SYS + poses)

    def geometry(verts, tri, skin=None, bone_ids=None):
        """skin = blend-index per punt (dan is het stuk geskind), anders alleen positie/normaal/uv."""
        rows = b""
        for i, (x, y, z) in enumerate(verts):
            n = np.array([x, y, z], dtype=float)
            n = n / (np.linalg.norm(n) or 1.0)
            uv = (0.25 + 0.5 * (i % 2), 0.25 + 0.5 * (i // 2 % 2))
            if skin is None:
                rows += struct.pack("<3f3f2f", x, y, z, *n, *uv)
            else:
                rows += struct.pack("<3f4B4B3f4B2f", x, y, z, 255, 0, 0, 0, skin[i], 0, 0, 0, *n,
                                    255, 255, 255, 255, *uv)
        stride = len(rows) // len(verts)
        decl = s.add(struct.pack("<IHBBQ", 0x49 if skin is None else 0x5F, stride, 0, 3 if skin is None else 6,
                                 0x7755555555996996))
        vb = s.alloc(0x80)
        s.put(vb + 0x8, "H", stride)
        s.put(vb + 0x10, "Q", s.add(rows))
        s.put(vb + 0x18, "I", len(verts))
        s.put(vb + 0x30, "Q", decl)
        ib = s.alloc(0x60)
        s.put(ib + 0x8, "I", len(tri))
        s.put(ib + 0x10, "Q", s.add(struct.pack(f"<{len(tri)}H", *tri)))
        g = s.alloc(0x98)
        s.put(g + 0x18, "Q", SYS + vb)
        s.put(g + 0x38, "Q", SYS + ib)
        if bone_ids:
            s.put(g + 0x68, "Q", s.add(struct.pack(f"<{len(bone_ids)}H", *bone_ids)))
            s.put(g + 0x72, "H", len(bone_ids))
        return SYS + g

    def drawable_of(geoms, mapping, skinned):
        d = s.alloc(0x150)
        m = s.alloc(0x30)
        s.put(m + 0x8, "QH", s.add(struct.pack(f"<{len(geoms)}Q", *geoms)), len(geoms))
        s.put(m + 0x20, "Q", s.add(struct.pack(f"<{len(mapping)}H", *mapping)))
        s.put(m + 0x28, "I", 0x100 if skinned else 0)
        lst = s.alloc(0x10)
        s.put(lst, "QHH", s.add(struct.pack("<Q", SYS + m)), 1, 1)
        s.put(d + 0x50, "Q", SYS + lst)
        return d

    va, ta = box(0, 0, 0.2, 0.9, 2.0, 0.4)                 # chassis
    vd, td = box(-0.95, 0.5, 0.2, 0.05, 0.5, 0.3)          # deur
    body = geometry(va + vd, ta + [i + 8 for i in td], skin=[0] * 8 + [1] * 8, bone_ids=[0, 1])
    glass = geometry([(-0.6, 1.0, 0.6), (0.6, 1.0, 0.6), (0.6, 0.6, 0.9), (-0.6, 0.6, 0.9)], [0, 1, 2, 0, 2, 3],
                     skin=[0] * 4, bone_ids=[0])
    main = drawable_of([body, glass], [0, 2], True)
    s.put(main + 0x10, "QQ", SYS + sg, SYS + skel)
    s.put(frag + 0x30, "Q", SYS + main)

    vw, tw = box(0, 0, 0, 0.1, 0.3, 0.3)                    # wiel, om zijn eigen as
    wheel = drawable_of([geometry(vw, tw)], [1], False)
    children = []
    for tag, dptr in ((27922, SYS + wheel), (26418, 0)):
        c = s.alloc(0xB0)
        s.put(c + 0x12, "H", tag)
        s.put(c + 0xA0, "Q", dptr)
        children.append(SYS + c)
    tr = s.alloc(0x20 + 64 * 2)
    s.put(tr + 0x10, "I", 2)
    for i, pos in enumerate(((-0.8, 1.2, -0.3), (0.8, 1.2, -0.3))):
        s.put(tr + 0x20 + i * 64, "16f", 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *pos, 1)
    lod = s.alloc(0x130)
    s.put(lod + 0xD0, "Q", s.add(struct.pack("<2Q", *children)))
    s.put(lod + 0x100, "Q", SYS + tr)
    s.put(lod + 0x11D, "B", 2)
    grp = s.alloc(0x30)
    s.put(grp + 0x10, "Q", SYS + lod)
    s.put(frag + 0xF0, "Q", SYS + grp)
    return make_resource(162, s.b)


def tone(rate, phase, harmonics):
    """Som van boventonen op een gegeven fase (in perioden)."""
    return sum(a * np.sin(2 * np.pi * h * phase + 0.7 * h) for h, a in harmonics)


def sweep(rate, seconds, f0, f1, seed=0):
    """Motoropname die door de toeren loopt (viercilinder): cyclusfrequentie f0 -> f1 Hz.
    Geeft (int16-samples, korrels [(positie, Hz)])."""
    n = int(rate * seconds)
    t = np.arange(n) / rate
    fc = f0 * (f1 / f0) ** (t / seconds)
    ph = np.concatenate([[0.0], np.cumsum(fc[:-1]) / rate])
    x = tone(rate, 4 * ph, [(1, 1.0), (2, 0.5), (3, 0.3), (4, 0.2)]) + tone(rate, ph, [(1, 0.12), (2, 0.1), (6, 0.08)])
    x += np.random.default_rng(seed).standard_normal(n) * 0.01
    marks = np.searchsorted(ph, np.arange(0, int(ph[-1]) + 1))
    grains = [(int(a), rate / max(1, int(b - a))) for a, b in zip(marks[:-1], marks[1:])]
    return (x / np.abs(x).max() * 20000).astype("<i2"), grains


def make_awc():
    acc_e, g1 = sweep(32000, 6.0, 12, 50, 1)
    acc_x, g2 = sweep(32000, 6.0, 12, 50, 2)
    dec_e, g3 = sweep(32000, 5.0, 50, 12, 3)
    dec_x, g4 = sweep(32000, 5.0, 50, 12, 4)
    idl_e, g5 = sweep(32000, 1.2, 13, 13.2, 5)
    idl_x, g6 = sweep(32000, 1.2, 13, 13.2, 6)
    click = (np.random.default_rng(7).standard_normal(3000) * 3000).astype("<i2")
    return awc.build([("engine_accel", 32000, acc_e, g1), ("exhaust_accel", 32000, acc_x, g2),
                      ("engine_decel", 32000, dec_e, g3), ("exhaust_decel", 32000, dec_x, g4),
                      ("engine_idle", 32000, idl_e, g5), ("exhaust_idle", 32000, idl_x, g6),
                      (0x01234567, 22050, click)])


VEHICLES = """<?xml version="1.0" encoding="UTF-8"?>
<CVehicleModelInfo__InitDataList>
  <residentTxd>vehshare</residentTxd>
  <InitDatas>
    <Item>
      <modelName>TestCar</modelName>
      <txdName>testcar</txdName>
      <handlingId>TESTCAR</handlingId>
      <gameName>TESTCAR</gameName>
      <vehicleMakeName>MODLAB</vehicleMakeName>
      <audioNameHash>TESTSND</audioNameHash>
      <layout>LAYOUT_STANDARD</layout>
      <type>VEHICLE_TYPE_CAR</type>
      <vehicleClass>VC_SPORT</vehicleClass>
      <wheelScale value="0.31" />
      <flags>FLAG_SPORTS FLAG_HAS_LIVERY</flags>
    </Item>
    <Item>
      <modelName>metaonly</modelName>
      <gameName>Ghost & Co</gameName>
      <audioNameHash>ADDER</audioNameHash>
    </Item>
  </InitDatas>
  <txdRelationships>
    <Item><parent>vehicles_shared</parent><child>testcar</child></Item>
  </txdRelationships>
</CVehicleModelInfo__InitDataList>
"""
HANDLING = """<?xml version="1.0" encoding="UTF-16"?>
<CHandlingDataMgr><HandlingData>
 <Item type="CHandlingData">
  <handlingName>TESTCAR</handlingName>
  <fMass value="1500.000000" />
  <vecCentreOfMassOffset x="0.0" y="0.0" z="-0.1" />
  <fInitialDriveForce value="0.300000" />
  <fInitialDriveMaxFlatVel value="150.000000" />
  <fBrakeForce value="0.800000" />
  <fSteeringLock value="38.000000" />
  <nInitialDriveGears value="6" />
  <fDriveBiasFront value="0.000000" />
  <strModelFlags>440010</strModelFlags>
  <SubHandlingData><Item type="CCarHandlingData" /></SubHandlingData>
 </Item>
</HandlingData></CHandlingDataMgr>
"""
VARIATIONS = """<CVehicleModelInfoVariation><variationData><Item><modelName>testcar</modelName>
<colors><Item><indices content="char_array">1 2 3 4</indices></Item>
<Item><indices content="char_array">5 6 7 8</indices></Item></colors>
<kits><Item>0_default_modkit</Item></kits></Item></variationData></CVehicleModelInfoVariation>"""
CONTENT = """<CDataFileMgr__ContentsOfDataFileXml><dataFiles>
<Item><filename>dlc_testcar:/data/vehicles.meta</filename><fileType>VEHICLE_METADATA_FILE</fileType></Item>
<Item><filename>dlc_testcar:/x64/vehicles.rpf</filename><fileType>RPF_FILE</fileType></Item>
</dataFiles></CDataFileMgr__ContentsOfDataFileXml>"""
SETUP = """<SSetupData><deviceName>dlc_testcar</deviceName><nameHash>testcar</nameHash>
<type>EXTRACONTENT_COMPAT_PACK</type><order value="27" /></SSetupData>"""


def make_dlc(audio=True):
    tree = {
        "content.xml": CONTENT.encode(), "setup2.xml": SETUP.encode(),
        "data": {"vehicles.meta": VEHICLES.encode(), "handling.meta": HANDLING.encode(),   # kop zegt UTF-16, is UTF-8
                 "carvariations.meta": VARIATIONS.encode()},
        "x64": {"vehicles.rpf": {"testcar.yft": make_yft(), "testcar_hi.yft": make_yft(), "testcar.ytd": make_ytd()},
                "data": {"lang": {"americandlc.rpf": {"global.gxt2": meta.build_gxt2({
                    "TESTCAR": "Test Car GT", "MODLAB": "ModLab Motors"})}}}},
    }
    if audio:
        tree["x64"]["audio"] = {"sfx": {"dlc_testsnd": {"testsnd.awc": make_awc()}}}
    return rpf.build(tree)


# ====================================================================== 1. archief en resources
def test_rpf():
    for size in (1, 0x2000, 0x2001, 123456, 5 << 20):
        f = res_flags(size, 0xA)
        assert rsc.flags_size(f) >= size and rsc.flags_size(f) < size * 2 + 0x400, (size, rsc.flags_size(f))
    assert rsc.flags_version(res_flags(10, 0xA), res_flags(0, 0x2)) == 162
    blob = make_dlc()
    a = rpf.Archive(io.BytesIO(blob))
    assert a.encryption == rpf.ENC_OPEN
    paths = {e.path: e for e in a.walk()}
    assert paths["x64/vehicles.rpf"].kind == "rpf" and paths["x64/vehicles.rpf/testcar.yft"].kind == "res"
    evil = rpf.Archive(io.BytesIO(rpf.build({"../../x.meta": b"<a/>", "sub\\..\\y.txt": b"y", "..": {"z.txt": b"z"}})))
    assert sorted(e.path for e in evil.walk()) == [".._.._x.meta", "_", "_/z.txt", "sub_.._y.txt"], \
        "een naam uit het archief is nooit een pad"
    assert paths["x64/data/lang/americandlc.rpf/global.gxt2"].kind == "file" and paths["data"].kind == "dir"
    assert a.read(a.find("DATA\\Vehicles.META")) == VEHICLES.encode()          # hoofdletters en \ maken niet uit
    assert a.find("data/nope.meta") is None and [e.name for e in a.glob(".awc")] == ["testsnd.awc"]
    e = a.find("x64/vehicles.rpf/testcar.yft")
    raw = a.read(e)
    assert raw == make_yft() and raw[:4] == b"RSC7"                              # zoals OpenIV uitpakt
    assert a.resource(e).data == rsc.Resource.from_file(raw).data and a.resource(e).version == 162
    assert paths["content.xml"].stored < paths["content.xml"].length             # ingepakt opgeslagen
    assert paths["x64/audio/sfx/dlc_testsnd/testsnd.awc"].length == len(make_awc())
    # resource van 16 MB of meer: de grootte staat dan in de kop van de resource zelf
    rnd = np.random.default_rng(1).integers(0, 256, 17 << 20, dtype=np.uint8).tobytes()
    big = make_resource(13, rnd[:4096], rnd)
    assert len(big) > 0xFFFFFF
    b2 = rpf.Archive(io.BytesIO(rpf.build({"big.ytd": big, "klein.txt": b"hallo"})))
    assert b2.find("big.ytd").size == len(big) and b2.resource(b2.find("big.ytd")).data[:4096] == rnd[:4096]
    assert b2.read(b2.find("klein.txt")) == b"hallo"
    # fouten: geen archief, afgekapt, versleuteld (AES/NG zoals de archieven van de game), kapotte inhoudstabel
    for bad, word in ((b"x" * 100, "RPF7"), (blob[:10], "kort"),
                      (blob[:12] + struct.pack("<I", rpf.ENC_NG) + blob[16:], "versleuteld (NG)"),
                      (blob[:12] + struct.pack("<I", rpf.ENC_AES) + blob[16:], "versleuteld (AES)"),
                      (blob[:4] + struct.pack("<I", 10 ** 6) + blob[8:], "inhoudstabel"),
                      (blob[:600], "afgekapt")):
        try:
            x = rpf.Archive(io.BytesIO(bad))
            x.read(x.find("x64/vehicles.rpf/testcar.ytd") or x.files()[-1])
            raise AssertionError("verwachtte RpfError: " + word)
        except rpf.RpfError as ex:
            assert word in str(ex), (word, str(ex))
    # een versleuteld archief in een open archief: de rest blijft leesbaar, het geneste archief meldt waarom niet
    inner = rpf.build({"a.txt": b"a"}, rpf.ENC_NG)
    mixed = rpf.Archive(io.BytesIO(rpf.build({"x.rpf": inner, "b.txt": b"b" * 50})))
    assert "versleuteld" in mixed.find("x.rpf").error and mixed.read(mixed.find("b.txt")) == b"b" * 50
    try:
        rsc.Resource.from_file(b"RSC7" + struct.pack("<III", 13, res_flags(64, 0), 0) + b"\xff\xff\xff")
        raise AssertionError("verwachtte RscError")
    except rsc.RscError:
        pass
    r = rsc.Resource.from_file(make_ytd())
    for bad_ptr in (0, 0x40000000, SYS + r.sys_size, GFX + r.gfx_size, 0x1_5000_0000):
        assert not r.valid(bad_ptr)
    print("OK   rpf: lezen, genest, resources, 16 MB+, foutgevallen")


# ====================================================================== 2. texturen
def test_texture():
    from PIL import Image
    tex = {t.name: t for t in texture.load_ytd(rsc.Resource.from_file(make_ytd()))}
    assert list(tex) == ["body_d", "glass", "norm"]
    b = tex["body_d"]
    assert (b.width, b.height, b.format_name, b.levels) == (8, 8, "DXT1", 2) and len(b.level(1)) == 8
    im = Image.open(io.BytesIO(b.png()))
    assert im.size == (8, 8) and im.convert("RGB").getpixel((3, 3)) == (255, 0, 0)
    dds = b.dds()
    assert dds[:4] == b"DDS " and len(dds) == 128 + 40 and struct.unpack_from("<I", dds, 28)[0] == 2
    assert Image.open(io.BytesIO(dds)).size == (8, 8)
    assert Image.open(io.BytesIO(tex["glass"].png())).getpixel((0, 0)) == (30, 20, 10, 128)    # BGRA -> RGBA
    assert Image.open(io.BytesIO(tex["norm"].png())).convert("RGB").getpixel((1, 1)) == (0, 0, 255)
    assert Image.open(io.BytesIO(b.png(4))).size == (4, 4)
    try:
        texture.load_ytd(rsc.Resource.from_file(make_yft()))
        raise AssertionError("verwachtte RscError")
    except rsc.RscError as ex:
        assert "geen .ytd" in str(ex)
    print("OK   texturen: DXT1/DXT5/A8R8G8B8 naar PNG en DDS")


# ====================================================================== 3. model
def glb_points(glb):
    """Lees een .glb terug: {nodenaam: punten in GTA-assen}, door de boom van nodes te volgen."""
    assert glb[:4] == b"glTF" and struct.unpack_from("<II", glb, 4) == (2, len(glb))
    jl = struct.unpack_from("<I", glb, 12)[0]
    assert glb[16:20] == b"JSON"
    doc = json.loads(glb[20:20 + jl])
    bl = struct.unpack_from("<I", glb, 20 + jl)[0]
    assert glb[24 + jl:28 + jl] == b"BIN\0" and bl == doc["buffers"][0]["byteLength"] and 28 + jl + bl == len(glb)
    binb = glb[28 + jl:]

    def acc(i):
        a = doc["accessors"][i]
        v = doc["bufferViews"][a["bufferView"]]
        assert v["byteOffset"] % 4 == 0 and v["byteOffset"] + v["byteLength"] <= bl
        dt, n = {5126: ("<f4", 4), 5125: ("<u4", 4)}[a["componentType"]], {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[a["type"]]
        assert a["count"] * n * dt[1] <= v["byteLength"]
        return np.frombuffer(binb, dt[0], a["count"] * n, v["byteOffset"]).reshape(a["count"], n)

    def local(node):
        m = np.eye(4)
        x, y, z, w = node.get("rotation", [0, 0, 0, 1])
        m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
        m[:3, :3] *= np.array(node.get("scale", [1, 1, 1]))
        m[:3, 3] = node.get("translation", [0, 0, 0])
        return m

    out, seen = {}, set()

    def walk(i, parent):
        assert i not in seen, "node hangt aan twee ouders"
        seen.add(i)
        node = doc["nodes"][i]
        world = parent @ local(node)
        if "mesh" in node:
            pts = []
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                p = acc(prim["attributes"]["POSITION"])
                idx = acc(prim["indices"])
                assert idx.max() < len(p) and len(idx) % 3 == 0 and 0 <= prim["material"] < len(doc["materials"])
                a = doc["accessors"][prim["attributes"]["POSITION"]]
                assert np.allclose(a["min"], p.min(0)) and np.allclose(a["max"], p.max(0))
                if "NORMAL" in prim["attributes"]:
                    assert np.allclose(np.linalg.norm(acc(prim["attributes"]["NORMAL"]), axis=1), 1, atol=1e-3)
                w = p @ world[:3, :3].T + world[:3, 3]
                pts.append(np.stack([w[:, 0], -w[:, 2], w[:, 1]], axis=1))       # glTF (y omhoog) -> GTA (z omhoog)
            out[node["name"]] = np.concatenate(pts)
        for c in node.get("children", []):
            walk(c, world)

    for r in doc["scenes"][0]["nodes"]:
        walk(r, np.eye(4))
    return doc, out


def test_model():
    from PIL import Image
    m = drawable.load_yft(rsc.Resource.from_file(make_yft()), "testcar")
    st = m.stats()
    assert st["bones"] == 4 and st["materials"] == 3 and st["wheels"] == 2 and st["triangles"] == 12 * 4 + 2, st
    assert set(m.parts()) == {"chassis", "door_dside_f", "wheel_lf", "wheel_rf"}, m.parts()
    assert m.parts()["chassis"] == 14 and m.parts()["door_dside_f"] == 12
    centre = {p: np.mean([x.positions.mean(0) for x in m.meshes if x.part == p], axis=0) for p in m.parts()}
    assert np.allclose(centre["wheel_lf"], (-0.8, 1.2, -0.3), atol=1e-5), centre
    assert np.allclose(centre["wheel_rf"], (0.8, 1.2, -0.3), atol=1e-5), centre        # gespiegeld op zijn plaats
    assert np.allclose(centre["door_dside_f"], (-0.95, 0.5, 0.2), atol=1e-5)           # geskind: al op zijn plaats
    assert np.allclose(st["size"], [1.9, 4.0, 1.5], atol=1e-3), st["size"]             # breedte, lengte, hoogte
    mats = [x.info() for x in m.materials]
    assert [x["shader"] for x in mats] == ["vehicle_paint1", "vehicle_tire", "vehicle_vehglass"]
    assert [x["kind"] for x in mats] == ["paint", "tire", "glass"] and mats[0]["textures"] == {"diffuse": "body_d"}
    assert [export.paint_slot(x) for x in m.materials] == [1, None, None]
    assert [b.name for b in m.bones] == ["chassis", "door_dside_f", "wheel_lf", "wheel_rf"] and m.bones[2].tag == 27922
    tx = export.texture_index(m.textures, texture.load_ytd(rsc.Resource.from_file(make_ytd())))
    man = export.manifest(m, tx)
    assert {t["name"]: t["found"] for t in man["textures"]} == {"body_d": True, "glass": True, "tire_d": False}
    json.dumps(man)
    # .glb: structuur klopt en elk onderdeel staat (via zijn bot) weer op dezelfde plaats
    doc, pts = glb_points(export.to_glb(m, tx))
    assert set(pts) == set(m.parts()) and len(doc["images"]) == 1 and doc["materials"][2]["alphaMode"] == "BLEND"
    mat0 = doc["materials"][0]
    assert mat0["extras"]["paint"] == 1 and "baseColorTexture" in mat0["pbrMetallicRoughness"]
    for part in pts:
        want = np.concatenate([x.positions for x in m.meshes if x.part == part])
        assert np.allclose(np.sort(pts[part], axis=0), np.sort(want, axis=0), atol=1e-5), part
    door = next(n for n in doc["nodes"] if n["name"] == "door_dside_f")
    assert np.allclose(door["translation"], (-0.9, 0.2, -0.5), atol=1e-6)               # scharnier, in glTF-assen
    # voorbeeldplaatje: de auto staat erop, in de lakkleur (rode textuur x lak)
    im = Image.open(io.BytesIO(export.render_preview(m, tx, width=240, height=135)))
    px = np.asarray(im.convert("RGBA")).reshape(-1, 4).astype(int)
    solid = px[px[:, 3] > 200]
    assert im.size == (240, 135) and 2000 < len(solid) < 240 * 135 * 0.9, len(solid)
    assert (solid[:, 0] > solid[:, 1] + 40).mean() > 0.5, "lak moet rood zijn"
    for bad in (make_ytd(), b"geen resource"):
        try:
            drawable.load_yft(rsc.Resource.from_file(bad))
            raise AssertionError("verwachtte RscError")
        except rsc.RscError:
            pass
    print("OK   model: onderdelen per bot, wielen, materialen, .glb, voorbeeldplaatje")


# ====================================================================== 4. geluid en meta
def adpcm_encode(x):
    """IMA-ADPCM zoals GTA V het opslaat (blokken van 2048 bytes), om de decoder te controleren."""
    step_tab, idx_tab = awc._STEP, awc._INDEX
    out = bytearray()
    for b0 in range(0, len(x), 4088):
        blk = x[b0:b0 + 4088]
        pred, index = int(blk[0]), 30
        nibs = []
        for v in blk:
            step = step_tab[index]
            diff = int(v) - pred
            n = 8 if diff < 0 else 0
            n |= min(7, abs(diff) * 4 // step)
            d = (((n & 7) << 1) + 1) * step >> 3
            pred += -d if n & 8 else d
            index = min(88, max(0, index + idx_tab[n]))
            nibs.append(n)
        nibs += [0] * (4088 - len(nibs))
        out += struct.pack("<BBh", 30, 0, int(blk[0]))
        out += bytes(nibs[i] | (nibs[i + 1] << 4) for i in range(0, 4088, 2))
    return bytes(out)


def test_audio_meta():
    ss = {s.name: s for s in awc.parse(make_awc())}
    assert len(ss) == 7 and "0x01234567" in ss and not ss["0x01234567"].granular
    e = ss["engine_accel"]
    assert e.granular and e.rate == 32000 and abs(e.duration - 6.0) < 0.01 and e.info()["rpm"][0] < 1600 < 5800 < \
        e.info()["rpm"][1]
    pos, hz = e.grains()
    assert len(pos) > 100 and np.all(np.diff(pos) > 0) and 11 < hz[0] < 13 and 48 < hz[-1] < 52
    wav = e.wav()
    assert wav[:4] == b"RIFF" and struct.unpack_from("<I", wav, 24)[0] == 32000 and len(wav) == 44 + e.samples * 2
    t = np.arange(10000)
    x = (np.sin(t / 15) * 12000 + np.sin(t / 3.3) * 3000).astype(np.int16)
    y = awc.decode_adpcm(adpcm_encode(x), len(x)).astype(float)
    err = y - x
    assert len(y) == len(x) and 10 * np.log10((x.astype(float) ** 2).mean() / (err ** 2).mean()) > 25
    for bad, word in ((b"nope" * 8, "geen AWC"), (b"TADA" + bytes(28), "console"), (make_awc()[:60], "afgekapt")):
        try:
            awc.parse(bad)
            raise AssertionError("verwachtte AwcError")
        except awc.AwcError as ex:
            assert word in str(ex), str(ex)
    # meta
    assert meta.joaat("DiffuseSampler") == 4059966321 and meta.joaat("vehicle_paint1.sps") == 3274951810
    v = meta.parse_vehicles(VEHICLES.encode())
    assert [x["modelName"] for x in v] == ["testcar", "metaonly"] and v[0]["audioNameHash"] == "TESTSND"
    assert v[0]["wheelScale"] == 0.31 and v[0]["flags"] == ["FLAG_SPORTS", "FLAG_HAS_LIVERY"]
    assert v[1]["gameName"] == "Ghost & Co"                         # losse & in een mod-bestand
    assert meta.txd_parents(VEHICLES.encode()) == {"testcar": "vehicles_shared"}
    h = meta.parse_handling(HANDLING.encode())["testcar"]           # kop zegt UTF-16, bestand is UTF-8
    assert h["fMass"] == 1500 and h["vecCentreOfMassOffset"] == (0.0, 0.0, -0.1) and h["strModelFlags"] == "440010"
    assert meta.drivetrain(h) == "R" and meta.real_top_speed(h) == 198
    assert meta.trilogy_handling(h) == {"real_kmh": 198.0, "mass": 1500.0, "accel": 26.0, "brake": 10.4, "steer": 38.0}
    assert meta.parse_variations(VARIATIONS.encode())["testcar"] == {"colors": 2, "kits": ["0_default_modkit"]}
    assert meta.parse_setup(SETUP.encode()) == {"device": "dlc_testcar", "name": "testcar",
                                                "type": "EXTRACONTENT_COMPAT_PACK", "order": 27}
    assert meta.parse_content(CONTENT.encode())[1] == {"filename": "dlc_testcar:/x64/vehicles.rpf", "type": "RPF_FILE"}
    g = meta.parse_gxt2(meta.build_gxt2({"A_LABEL": "Tekst één", "B": "x"}))
    assert g[meta.joaat("a_label")] == "Tekst één" and len(g) == 2
    for bad in (b"<!DOCTYPE x [<!ENTITY a 'b'>]><x>&a;</x>", b"<x><y></x>"):
        try:
            meta.xml_root(bad)
            raise AssertionError("verwachtte MetaError")
        except meta.MetaError:
            pass
    # het pakket als geheel
    p = dlc.Package(io.BytesIO(make_dlc()), "dlc.rpf")
    s = p.summary()
    car, ghost = s["cars"]
    assert car["label"] == "Test Car GT" and car["make"] == "ModLab Motors" and car["has_model"]
    assert not ghost["has_model"]
    assert car["files"] == {"yft": "x64/vehicles.rpf/testcar.yft", "yft_hi": "x64/vehicles.rpf/testcar_hi.yft",
                            "ytd": "x64/vehicles.rpf/testcar.ytd"}
    assert car["audio"] == {"hash": "testsnd", "own": True, "files": ["x64/audio/sfx/dlc_testsnd/testsnd.awc"],
                            "engine": "x64/audio/sfx/dlc_testsnd/testsnd.awc"} and not ghost["audio"]["own"]
    assert car["handling"]["real_kmh"] == 198 and car["handling"]["gears"] == 6 and car["handling"]["drive"] == "R"
    assert s["setup"]["device"] == "dlc_testcar" and s["open"] and s["audio"][0]["roles"]["accel"] == [
        "engine_accel", "exhaust_accel"] and s["types"]["yft"] == 2
    # één auto en één motorgeluid onder een andere naam: dat geluid hoort bij die auto; bij twee auto's niet
    solo = re.sub(r"<Item>\s*<modelName>metaonly.*?</Item>", "", VEHICLES, flags=re.S).encode()
    other = {"x64": {"audio": {"sfx": {"dlc_x": {"anders.awc": make_awc(), "anders_npc.awc": make_awc()}}}}}
    one = dlc.Package(io.BytesIO(rpf.build({"data": {"vehicles.meta": solo}, **other}))).cars()
    assert len(one) == 1 and one[0]["audio"] == {
        "hash": "testsnd", "own": True, "guess": True, "engine": "x64/audio/sfx/dlc_x/anders.awc",
        "files": ["x64/audio/sfx/dlc_x/anders.awc", "x64/audio/sfx/dlc_x/anders_npc.awc"]}, one[0]["audio"]
    two = dlc.Package(io.BytesIO(rpf.build({"data": {"vehicles.meta": VEHICLES.encode()}, **other}))).cars()
    assert [c["audio"]["engine"] for c in two] == [None, None] and not two[0]["audio"]["own"]
    lay = p.engine_layers(car["audio"]["engine"])
    assert [len(lay[k]) for k in ("accel", "decel", "idle")] == [2, 2, 2] and lay["accel"][0].usable
    model, tx = p.car_model(car)
    assert model.stats()["wheels"] == 2 and "body_d" in tx
    print("OK   geluid (.awc: PCM, ADPCM, korrels) en meta (vehicles, handling, gxt2, het pakket als geheel)")


# ====================================================================== 5. motorbank vullen
def engine_tone(rate, seconds, f0, f1=None, seed=0):
    """Sample van 'een andere motor': ontstekingsfrequentie f0 (-> f1) Hz."""
    n = int(rate * seconds)
    t = np.arange(n) / rate
    f = np.full(n, float(f0)) if f1 is None else f0 * (f1 / f0) ** (t / seconds)
    ph = np.concatenate([[0.0], np.cumsum(f[:-1]) / rate])
    x = tone(rate, ph, [(1, 1.0), (2, 0.6), (3, 0.25), (5, 0.1)])
    x += np.random.default_rng(seed).standard_normal(n) * 0.01
    return (0.3 * x / np.abs(x).max()).astype(np.float32)


def test_bankfit():
    p = dlc.Package(io.BytesIO(make_dlc()), "dlc.rpf")
    src = p.engine_layers("x64/audio/sfx/dlc_testsnd/testsnd.awc")
    lo, hi = B.source_span(src)
    assert 12 < lo < 16 and 44 < hi < 50, (lo, hi)
    R = 18000
    orig = [{"key": "low", "rate": R, "x": engine_tone(R, 1.6, 70)},
            {"key": "high", "rate": R, "x": engine_tone(R, 1.2, 140)},
            {"key": "up", "rate": R, "x": engine_tone(R, 2.0, 70, 130)},
            {"key": "down", "rate": R, "x": engine_tone(R, 1.5, 130, 75)},
            {"key": "noise", "rate": R, "x": (np.random.default_rng(5).standard_normal(R) * 0.2).astype(np.float32)},
            {"key": "click", "rate": R, "x": np.ones(300, np.float32) * 0.1},
            {"key": "stereo", "rate": R, "x": np.stack([engine_tone(R, 1.0, 100)] * 2, axis=1)}]
    d = B.describe(orig[0]["x"], R)
    assert d["pitched"] and d["steady"] and abs(d["f_med"] - 70) < 2, d
    d = B.describe(orig[2]["x"], R)
    assert d["pitched"] and not d["steady"] and d["rising"] and d["f_lo"] < 80 and d["f_hi"] > 112, d
    res = {r["key"]: r for r in B.fit(orig, src)}
    assert [res[k]["status"] for k in ("low", "high", "up", "down", "stereo")] == ["ok"] * 5, res
    assert res["noise"]["status"] == "skipped" and res["click"]["status"] == "skipped" and res["click"]["reason"]
    assert res["low"]["kind"] == "steady" and res["up"]["kind"] == "ramp" and res["down"]["layer"] == "decel"
    # de verhouding tussen de samples blijft (de game schuift ertussen): hoog klinkt twee keer zo hoog als laag
    assert abs(res["high"]["rpm"] / res["low"]["rpm"] - 2.0) < 0.06, (res["low"]["rpm"], res["high"]["rpm"])
    assert lo * 120 * 0.95 < res["low"]["rpm"] < res["high"]["rpm"] < hi * 120 * 1.05
    for k in ("low", "high", "up", "down"):
        y = res[k]["audio"]
        assert y.ndim == 1 and abs(len(y) / R - res[k]["duration"]) < 0.08 and float(np.abs(y).max()) > 0.05, k
    # nagemeten: de nieuwe samples hebben echt die toonhoogte, en een vaste toon is een naadloze loop
    f_low = B.describe(res["low"]["audio"], R)["f_med"]
    f_high = B.describe(res["high"]["audio"], R)["f_med"]
    assert abs(f_high / f_low - 2.0) < 0.08, (f_low, f_high)
    assert abs(f_low / 4 - res["low"]["rpm"] / 120) < 0.6, (f_low, res["low"]["rpm"])     # viercilinder: 4 per cyclus
    up = B.describe(res["up"]["audio"], R)
    assert up["rising"] and not up["steady"] and up["f_hi"] / up["f_lo"] > 1.5, up
    assert not B.describe(res["down"]["audio"], R)["rising"]
    y = res["low"]["audio"]
    assert abs(float(y[0]) - float(y[-1])) <= np.percentile(np.abs(np.diff(y)), 99.5) + 1e-3, "naad van de loop"
    cyc = len(y) / R * res["low"]["rpm"] / 120
    assert abs(cyc - round(cyc)) < 0.02, cyc                                              # geheel aantal cycli
    # zelf sturen: een hele bank hoger, en één sample op een opgegeven toerental
    up5 = {r["key"]: r for r in B.fit(orig, src, semitones=5)}
    assert abs(up5["low"]["rpm"] / res["low"]["rpm"] - 2 ** (5 / 12)) < 0.03
    own = {r["key"]: r for r in B.fit(orig, src, rpm={"noise": 3000, "low": 2400})}
    assert own["noise"]["status"] == "ok" and own["noise"]["rpm"] == 3000 and own["low"]["rpm"] == 2400
    eng = {r["key"]: r for r in B.fit(orig[:1], src, mix="engine")}
    assert eng["low"]["status"] == "ok"
    # motorlaag zachter naast de uitlaat (0 = alleen uitlaat): ander resultaat, zelfde toonhoogte
    one = {r["key"]: r for r in B.fit(orig[:1], src)}
    soft = {r["key"]: r for r in B.fit(orig[:1], src, engine_weight=0.0)}
    assert soft["low"]["status"] == "ok" and soft["low"]["rpm"] == one["low"]["rpm"]
    # plofjes en knetters bij gas los: korte pieken bovenop, lengte gelijk, niets bij 0
    d0 = res["down"]["audio"]
    assert B.crackle(d0, R, 0.0) is d0
    cr = B.crackle(d0, R, 0.8, seed=3)
    assert len(cr) == len(d0) and np.isfinite(cr).all() and float(np.abs(cr - d0).max()) > 0.05
    try:
        B.fit(orig, {"accel": [], "decel": [], "idle": []})
        raise AssertionError("verwachtte FitError")
    except B.FitError:
        pass
    print("OK   motorbank: toonhoogte volgen, vaste toon en helling uit korrels, verhoudingen blijven, loop sluit")


def test_roles():
    """San Andreas: the number of a sample says what the game uses it for."""
    assert [B.sa_role("GENRL/ATV_P", n) for n in ("S_000", "S_001_Start", "S_001_Loop", "S_002", "S_003")] == \
        ["accel", "cruise", "cruise", "decel", None]
    assert B.sa_role("GENRL/MERC_D", "S_001") == "idle" and B.sa_role("GENRL/BOAT_INBOARD_P", "S_000") is None
    assert [B.repeats(r, n) for r, n in (("idle", "S_001"), ("cruise", "S_001_Start"), ("cruise", "S_001_Loop"), ("accel", "S_000"))] == \
        [True, False, True, False]
    p = dlc.Package(io.BytesIO(make_dlc()), "dlc.rpf")
    src = p.engine_layers("x64/audio/sfx/dlc_testsnd/testsnd.awc")
    R = 18000
    dip = np.concatenate([engine_tone(R, 1.8, 70, 130), engine_tone(R, 0.8, 130, 95)])      # climbs, then drops
    noise = (np.random.default_rng(5).standard_normal(R) * 0.2).astype(np.float32)
    bank = [("S_000", dip), ("S_001_Start", engine_tone(R, 0.6, 64)), ("S_001_Loop", engine_tone(R, 1.2, 128)),
            ("S_002", noise)]
    orig = [{"key": f"P/{n}.uexp", "rate": R, "x": x} for n, x in bank]
    old = {r["key"][2:-5]: r for r in B.fit(orig, src)}
    new = {r["key"][2:-5]: r for r in B.fit([{**o, "role": B.sa_role("GENRL/ATV_P", o["key"])} for o in orig], src)}

    def pitch(r):
        f = B.describe(r["audio"], R)["curve"]
        n = max(3, len(f) // 10)
        return float(np.median(f[-n:])) / float(f.max())
    assert pitch(old["S_000"]) < 0.9 < 0.95 < pitch(new["S_000"]), (pitch(old["S_000"]), pitch(new["S_000"]))
    assert abs(len(new["S_000"]["audio"]) - len(old["S_000"]["audio"])) < R * 0.05, "the length sets the time of a gear"
    assert new["S_001_Start"]["rpm"] == new["S_001_Loop"]["rpm"] == old["S_001_Loop"]["rpm"]
    assert old["S_002"]["status"] == "skipped" and new["S_002"]["status"] == "ok" and new["S_002"]["layer"] == "decel"
    assert not B.describe(new["S_002"]["audio"], R)["rising"]
    own = {r["key"][2:-5]: r for r in B.fit(orig, src, rpm={"P/S_001_Loop.uexp": 3000})}
    assert own["S_001_Start"]["rpm"] == 3000, "the start follows an engine speed set by hand"
    y = new["S_002"]["audio"]
    pops = np.abs(B.crackle(y, R, 0.8, seed=3))
    assert float(pops.max()) > 1.5 * float(np.abs(y).max()), "pops stand out above the engine"
    from plugins import gta_audio as AU
    ref, loud = orig[3]["x"][:, None], B.crackle(y, R, 0.8, seed=3)[:, None]
    lev = AU.level_engine(loud, R, ref, R, 0.0)
    assert 0.7 < AU.loudness(lev, R) / AU.loudness(ref, R) < 1.1 and float(np.abs(lev).max()) <= 0.98, "a pop must not turn the engine down"
    # a deep hum has the same RMS as the original but is hardly heard: level it as the ear does
    t = np.arange(44100) / 44100
    hum = (0.3 * np.sin(2 * np.pi * 142 * t) + 0.02 * np.sin(2 * np.pi * 568 * t)).astype(np.float32)[:, None]
    ref = (0.2 * np.sin(2 * np.pi * 142 * t[::2]) + 0.12 * np.sin(2 * np.pi * 568 * t[::2])).astype(np.float32)[:, None]
    lev = AU.level_engine(hum, 44100, ref, 22050, 9.0)
    assert abs(20 * np.log10(AU.loudness(lev, 44100) / AU.loudness(ref, 22050)) - 9) < 1.5 and np.abs(lev).max() <= 0.98
    print("OK   rol van elk sample: gas erop klimt door, start en loop gelijk, gas los met plofjes, stationair apart")


# ====================================================================== 6. de app
def zlib_pak_v3(files):
    out, idx = io.BytesIO(), io.BytesIO()
    for p, data in files.items():
        comp = zlib.compress(data)
        off = out.tell()
        hdr = 8 + 8 + 8 + 4 + 20 + 4 + 16 + 1 + 4

        def entry(o):
            return (struct.pack("<qqqi", o, len(comp), len(data), 1) + hashlib.sha1(data).digest()
                    + struct.pack("<I", 1) + struct.pack("<qq", off + hdr, off + hdr + len(comp))
                    + struct.pack("<BI", 0, 65536))
        out.write(entry(0))
        out.write(comp)
        idx.write(ue4pak._fstr(p) + entry(off))
    blob = ue4pak._fstr("../../../") + struct.pack("<i", len(files)) + idx.getvalue()
    io_ = out.tell()
    out.write(blob)
    out.write(struct.pack("<IIqq", ue4pak.MAGIC, 3, io_, len(blob)) + hashlib.sha1(blob).digest())
    return out.getvalue()


def sound_uexp(x, rate):
    """Zelfgemaakte SoundWave-.uexp met dezelfde opbouw als in de game (geen echte game-audio in de tests)."""
    ogg = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", "-c:a",
                          "libvorbis", "-q:a", "8", "-f", "ogg", "-"], input=x.astype("<f4").tobytes(),
                         capture_output=True, check=True).stdout
    head = bytearray(219)
    struct.pack_into("<I", head, 80, rate)
    struct.pack_into("<f", head, 138, len(x) / rate)
    struct.pack_into("<IIq", head, 203, len(ogg), len(ogg), 1188)
    return bytes(head) + ogg + bytes(16) + b"\xc1\x83\x2a\x9e"


CFG = ("; GTA SA handling (testkopie)\r\n"
       "INFERNUS 1400.0 2725.3 1.5 0.0 0.0 -0.25 70 0.70 0.80 0.50 5 240.0 30.0 10.0 R P 11.1 0.51 0 30.0 1.2 0.19 0.0 "
       "0.25 -0.10 0.5 0.4 0.37 0.72 95000 40002004 C04000 1 1 1\r\n"
       "ADMIRAL 1650.0 3851.4 2.0 0.0 0.0 0.0 75 0.65 0.90 0.51 5 165.0 22.0 10.0 F P 8.0 0.52 0 30.0 1.0 0.15 0.0 "
       "0.27 -0.20 0.5 0.2 0.24 0.60 35000 0 400000 0 1 0\r\n"
       # opvulling: ModLab herkent een handling.cfg met minder dan 10 autoregels als onleesbaar (Oodle-fout, #14)
       + "".join(f"FILLER{i:02d} 1650.0 3851.4 2.0 0.0 0.0 0.0 75 0.65 0.90 0.51 5 165.0 22.0 10.0 F P 8.0 0.52 0 30.0 "
                 "1.0 0.15 0.0 0.27 -0.20 0.5 0.2 0.24 0.60 35000 0 400000 0 1 0\r\n" for i in range(10)))
BANK = "Gameface/Content/SanAndreas/Audio/SFX/GENRL/PORSCHE_P/"


def make_share(tmp):
    share = tmp / "share"
    game = share / "Games" / "GTA - The Trilogy - DE" / "GTA San Andreas - The Definitive Edition"
    win = game / "Gameface/Binaries/Win64"
    win.mkdir(parents=True)
    (win / "SanAndreas.exe").write_bytes(b"MZgame")
    paks = game / "Gameface/Content/Paks"
    (paks / "~mods").mkdir(parents=True)
    fh = share / "Games/Forza Horizon 6"
    (fh / "media/Audio").mkdir(parents=True)
    (fh / "forzahorizon6.exe").write_bytes(b"MZ")
    veh, R = "Gameface/Content/SanAndreas/Vehicles/", 18000
    (paks / "pakchunk0-WindowsNoEditor.pak").write_bytes(zlib_pak_v3({
        "Gameface/Content/OriginalData/GTASA/data/handling.cfg": CFG.encode(),
        veh + "SKR_infernus.uasset": b"u", veh + "SKR_infernus.uexp": b"e", veh + "SKR_infernus_skel.uasset": b"s",
        veh + "SKR_infernus_Physics.uasset": b"p", veh + "SM_infernus_wheel.uasset": b"w",
        veh + "Materials/MI_infernus_body.uasset": b"m", veh + "Textures/T_infernus_D.uasset": b"t",
        veh + "SKR_admiral.uasset": b"u", veh + "SKR_infernuslong.uasset": b"u",
        BANK + "S_000.uexp": sound_uexp(engine_tone(R, 1.6, 70), R),
        BANK + "S_001.uexp": sound_uexp(engine_tone(R, 1.2, 140), R),
        BANK + "S_002.uexp": sound_uexp(engine_tone(R, 2.0, 70, 130), R),
        BANK + "S_003.uexp": sound_uexp((np.random.default_rng(5).standard_normal(R) * 0.2).astype(np.float32), R)}))
    return share, paks


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_automod_"))
    share, paks = make_share(tmp)
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    from plugins import gta_audio as AU
    c = TestClient(modlab.app)
    A = "/api/gta/automod"
    st = c.get(A + "/status").json()
    assert st["packages"] == [] and st["games"]["sa"]["name"] and st["error"] is None, st
    assert c.get("/gta-automod.html").status_code == 200 and "gta-automod.html" in c.get("/gta.html").text

    # ---- uploaden: geen rpf, versleuteld, leeg archief, zip zonder rpf
    blob = make_dlc()
    def up(name, data):
        return c.post(A + "/upload", files={"file": (name, data, "application/octet-stream")})
    assert up("mod.txt", b"x").status_code == 400
    r = up("dlc.rpf", blob[:12] + struct.pack("<I", rpf.ENC_NG) + blob[16:])
    assert r.status_code == 400 and "versleuteld" in r.json()["detail"], r.text
    r = up("dlc.rpf", rpf.build({"readme.txt": b"niets"}))
    assert r.status_code == 400 and "geen auto's" in r.json()["detail"], r.text
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("readme.txt", "x")
    assert up("mod.zip", z.getvalue()).status_code == 400
    assert not list((tmp / "data/gta/automod/packages").glob("*")), "mislukte uploads laten niets achter"
    # ---- uploaden: dlc.rpf krijgt de naam van de dlc; dezelfde nog eens blijft één pakket; zip met mapnaam
    r = up("dlc.rpf", blob)
    assert r.status_code == 200 and r.json()["saved"] == ["testcar.rpf"], r.text
    assert up("dlc.rpf", blob).json()["saved"] == ["testcar.rpf"]
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("Mijn Mod 1.2/dlcpacks/stil/dlc.rpf", make_dlc(audio=False))
        zf.writestr("Mijn Mod 1.2/readme.txt", "installeer met OpenIV")
    r = up("mijn-mod.zip", z.getvalue())
    assert r.status_code == 200 and r.json()["saved"] == ["stil.rpf"], r.text
    st = c.get(A + "/status").json()
    assert [p["name"] for p in st["packages"]] == ["stil.rpf", "testcar.rpf"]
    pk = st["packages"][1]
    assert pk["cars"][0]["label"] == "Test Car GT" and pk["cars"][0]["audio"]["own"] and pk["size"] == len(blob)
    assert not st["packages"][0]["cars"][0]["audio"]["own"]

    # ---- bekijken en uitpakken (zoals OpenIV)
    P = A + "/package/testcar.rpf"
    d = c.get(P).json()
    tree = {e["path"]: e for e in d["tree"]}
    assert tree["x64/vehicles.rpf/testcar.yft"]["kind"] == "res" and tree["data/vehicles.meta"]["ext"] == "meta"
    r = c.get(P + "/file", params={"path": "x64/vehicles.rpf/testcar.ytd"})
    assert r.status_code == 200 and r.content == make_ytd() and "testcar.ytd" in r.headers["content-disposition"]
    inner = c.get(P + "/file", params={"path": "x64/vehicles.rpf"}).content    # het geneste archief als geheel
    assert [e.path for e in rpf.open_archive(io.BytesIO(inner)).files()] == [
        "testcar.yft", "testcar.ytd", "testcar_hi.yft"]
    assert c.get(P + "/file", params={"path": "../../etc/passwd"}).status_code == 404
    assert c.get(A + "/package/..%2Fx.rpf").status_code == 404 and c.get(A + "/package/nope.rpf").status_code == 404
    assert "<modelName>TestCar</modelName>" in c.get(P + "/text", params={"path": "data/vehicles.meta"}).json()["text"]
    assert c.get(P + "/text", params={"path": "x64/vehicles.rpf/testcar.ytd"}).status_code == 400
    tl = c.get(P + "/textures", params={"path": "x64/vehicles.rpf/testcar.ytd"}).json()["textures"]
    assert [t["name"] for t in tl] == ["body_d", "glass", "norm"] and tl[0]["format"] == "DXT1"
    assert all(t["supported"] for t in tl) and (tl[0]["width"], tl[0]["levels"]) == (8, 2), tl
    assert c.get(P + "/textures", params={"path": "x64/vehicles.rpf/testcar.yft"}).json()["textures"] == []
    r = c.get(P + "/texture", params={"path": "x64/vehicles.rpf/testcar.ytd", "texture_name": "BODY_D"})
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n" and r.headers["content-type"] == "image/png"
    r = c.get(P + "/texture", params={"path": "x64/vehicles.rpf/testcar.ytd", "texture_name": "glass", "fmt": "dds"})
    assert r.content[:4] == b"DDS " and "glass.dds" in r.headers["content-disposition"]
    r = c.get(P + "/texture", params={"path": "x64/vehicles.rpf/testcar.ytd", "texture_name": "x"})
    assert r.status_code == 404
    # miniaturen: bij de eerste vraag voor het hele bestand gemaakt, daarna van schijf
    tq = {"path": "x64/vehicles.rpf/testcar.ytd", "size": 160}
    r = c.get(P + "/texture", params={**tq, "texture_name": "Body_D"})
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    thumbs = list((tmp / "data/gta/automod/cache/testcar/tex").glob("*/*.png"))
    assert len(thumbs) == 3 and c.get(P + "/texture", params={**tq, "texture_name": "glass"}).content[:4] == b"\x89PNG"
    assert c.get(P + "/texture", params={**tq, "texture_name": "x"}).status_code == 404
    assert c.get(P + "/texture", params={"path": "data/vehicles.meta", "size": 160, "texture_name": "x"}).status_code == 400
    awc_path = "x64/audio/sfx/dlc_testsnd/testsnd.awc"
    al = c.get(P + "/audio", params={"path": awc_path}).json()["streams"]
    assert len(al) == 7 and al[0]["name"] == "engine_accel" and al[0]["granular"] and al[0]["rpm"][1] > 5000
    r = c.get(P + "/audio.wav", params={"path": awc_path, "stream": "exhaust_idle"})
    assert r.status_code == 200 and r.content[:4] == b"RIFF" and r.headers["content-type"] == "audio/wav"
    assert c.get(P + "/audio.wav", params={"path": awc_path, "stream": "0x01234567"}).status_code == 200
    assert c.get(P + "/audio.wav", params={"path": awc_path, "stream": "nope"}).status_code == 404
    assert c.get(P + "/audio", params={"path": "data/vehicles.meta"}).status_code == 400

    # ---- de auto: details, plaatje, .glb, alles als zip
    car = c.get(P + "/car/TestCar").json()
    assert car["real"] == "ModLab Motors Test Car GT" and car["model"]["model"]["wheels"] == 2
    assert car["description"] == {"nl": "198 km/u, 1500 kg, achterwielaandrijving, 6 versnellingen",
                                  "en": "198 km/h, 1500 kg, rear-wheel drive, 6 gears"}
    assert car["model"]["parts"]["chassis"] == 14 and car["model"]["materials"][0]["paint"] == 1
    assert c.get(P + "/car/metaonly").json()["model"] is None and c.get(P + "/car/nope").status_code == 404
    r = c.get(P + "/car/testcar/preview.png")
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert c.get(P + "/car/testcar/preview.png", params={"view": "rear"}).status_code == 200
    assert c.get(P + "/car/testcar/preview.png", params={"view": "x"}).status_code == 400
    assert c.get(P + "/car/metaonly/preview.png").status_code == 400
    r = c.get(P + "/car/testcar/model.glb")
    assert r.status_code == 200 and set(glb_points(r.content)[1]) == {"chassis", "door_dside_f", "wheel_lf", "wheel_rf"}
    r = c.get(P + "/car/testcar/export.zip")
    names = set(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    assert {"testcar-export/model.glb", "testcar-export/manifest.json", "testcar-export/textures/body_d.png",
            "testcar-export/vehicles.meta", "testcar-export/handling.meta",
            "testcar-export/audio/engine_accel.wav"} <= names, names
    assert c.get(P + "/car/metaonly/export.zip").status_code == 400

    # ---- doelauto's van de game
    tg = c.get(A + "/targets/sa").json()
    assert [x["model"] for x in tg["cars"]] == ["admiral", "infernus", "infernuslong"]
    assert tg["banks"]["GENRL/PORSCHE_P"] == {"sounds": 4, "readable": 4}
    assert c.get(A + "/targets/xx").status_code == 400

    # ---- plan: verandert niets, meet het geluid door
    body = {"package": "testcar.rpf", "model": "testcar", "game": "sa", "target": "infernus", "analyse": True,
            "parts": {"audio": {"bank": "GENRL/PORSCHE_P"}}}
    p = c.post(A + "/plan", json=body).json()
    assert p["dry_run"] and not p["errors"] and p["info"]["real"] == "ModLab Motors Test Car GT", p
    assert p["handling"]["suggest"]["real_kmh"] == 198 and p["handling"]["in_cfg"] is True
    assert p["model"]["target_assets"] == sorted(
        "Gameface/Content/SanAndreas/Vehicles/" + x for x in (
            "Materials/MI_infernus_body.uasset", "SKR_infernus.uasset", "SKR_infernus.uexp",
            "SKR_infernus_Physics.uasset", "SKR_infernus_skel.uasset", "SM_infernus_wheel.uasset",
            "Textures/T_infernus_D.uasset")), p["model"]["target_assets"]
    fit = {s["name"]: s for s in p["audio"]["fit"]["sounds"]}
    assert [fit[n]["status"] for n in ("S_000", "S_001", "S_002", "S_003")] == ["ok", "ok", "ok", "skipped"], fit
    assert abs(fit["S_001"]["rpm"] / fit["S_000"]["rpm"] - 2.0) < 0.08 and fit["S_002"]["kind"] == "ramp"
    assert c.get("/api/gta/audio/sa/sounds").json()["sounds"][0]["replaced"] is False, "plan mag niets veranderen"
    assert c.get("/api/gta/carlist/sa").json()["cars"][1].get("real", "") == ""
    # klank: FH6-uitlaatstijl (motorlaag zacht, brom, gil dempen, gas los luider + plofjes)
    fh6 = {"bank": "GENRL/PORSCHE_P", "engine_mix": 0.35, "bass_db": 8, "tame_db": 10, "quiet_db": 6, "crackle": 0.8}
    pf = c.post(A + "/plan", json={**body, "parts": {"audio": fh6}}).json()
    assert not pf["errors"] and pf["audio"]["fit"]["sound"] == {
        "engine_mix": 0.35, "bass_db": 8.0, "tame_db": 10.0, "quiet_db": 6.0, "crackle": 0.8}, pf
    assert pf["audio"]["fit"]["replaced"] == p["audio"]["fit"]["replaced"]
    assert p["audio"]["fit"]["sound"]["engine_mix"] == 1.0 and p["audio"]["fit"]["sound"]["crackle"] == 0.0
    for bad in ({"crackle": 2}, {"engine_mix": -1}, {"bass_db": "veel"}):
        pb = c.post(A + "/plan", json={**body, "parts": {"audio": {"bank": "GENRL/PORSCHE_P", **bad}}}).json()
        assert pb["errors"], (bad, pb)
    # zonder bank en zonder eigen geluid: een waarschuwing in het plan, een fout bij toepassen
    p2 = c.post(A + "/plan", json={**body, "parts": {}}).json()
    assert p2["audio"]["fit"] is None and any("motorbank" in w for w in p2["warnings"]), p2["warnings"]
    r = c.post(A + "/apply", json={**body, "parts": {"audio": True}})
    assert r.status_code == 400 and "motorbank" in r.json()["detail"]
    r = c.post(A + "/apply", json={"package": "stil.rpf", "model": "testcar", "game": "sa", "target": "infernus",
                                   "parts": {"audio": {"bank": "GENRL/PORSCHE_P"}}})
    assert r.status_code == 400 and "geen eigen motorgeluid" in r.json()["detail"], r.text
    assert c.post(A + "/apply", json={**body, "target": "banshee"}).status_code == 400
    assert c.post(A + "/apply", json={**body, "parts": {}}).status_code == 400
    assert c.post(A + "/apply", json={**body, "model": "metaonly", "parts": {"model": True}}).status_code == 400
    assert c.post(A + "/plan", json={**body, "target": "../x"}).status_code == 400
    # een fout in één onderdeel houdt alles tegen: er wordt niets half toegepast
    r = c.post(A + "/apply", json={**body, "parts": {"info": True, "handling": {"mass": "zwaar"}}})
    assert r.status_code == 400 and "handling: mass" in r.json()["detail"], r.text
    assert c.post(A + "/apply", json={**body, "parts": {"info": True, "handling": {"real_kmh": 5000}}}).status_code == 400
    r = c.post(A + "/apply", json={**body, "parts": {"info": True, "audio": {"bank": "GENRL/NOPE"}}})
    assert r.status_code == 400 and "leesbare geluiden" in r.json()["detail"], r.text
    r = c.post(A + "/apply", json={**body, "parts": {"info": True, "audio": {"bank": "GENRL/PORSCHE_P;x"}}})
    assert r.status_code == 400 and "motorbank" in r.json()["detail"]
    assert c.post(A + "/apply", json={**body, "parts": {"info": False, "model": 0}}).status_code == 400
    assert c.get("/api/gta/carlist/sa").json()["cars"][1].get("real", "") == ""
    assert "INFERNUS" not in c.get("/api/gta/handling/sa").json()["edits"]["cars"]
    assert c.get("/api/gta/audio/sa/sounds").json()["sounds"][0]["replaced"] is False

    # ---- los .awc (bv. met OpenIV uit de game gehaald): een pakket met alleen geluid, bruikbaar als bron voor een
    # auto zonder eigen motorgeluid
    assert up("kapot.awc", b"nope" * 8).status_code == 400
    r = up("Mijn Motor.awc", make_awc())
    assert r.status_code == 200 and r.json()["saved"] == ["mijn_motor.rpf"], r.text
    snd = r.json()["packages"][0]
    assert snd["cars"] == [] and snd["audio"][0]["engine"] and snd["audio"][0]["path"] == "mijn_motor.awc"
    quiet = {"package": "stil.rpf", "model": "testcar", "game": "sa", "target": "infernus", "analyse": True}
    p3 = c.post(A + "/plan", json={**quiet, "parts": {"audio": {
        "bank": "GENRL/PORSCHE_P", "source_package": "mijn_motor.rpf", "source": "mijn_motor.awc"}}}).json()
    assert not p3["errors"] and p3["audio"]["fit"]["replaced"] == 3, p3["errors"]
    assert p3["audio"]["fit"]["source_package"] == "mijn_motor.rpf" and p3["audio"]["source"] == "mijn_motor.awc"
    p3 = c.post(A + "/plan", json={**quiet, "parts": {"audio": {
        "bank": "GENRL/PORSCHE_P", "source_package": "nope.rpf", "source": "mijn_motor.awc"}}}).json()
    assert p3["errors"] == ["pakket niet gevonden"], p3["errors"]
    assert c.post(A + "/package/delete", json={"name": "mijn_motor.rpf"}).json()["deleted"] == "mijn_motor.rpf"
    assert not list((tmp / "data/gta/automod/packages").glob(".*")), "geen tijdelijke bestanden na uploads"

    # ---- toepassen: gegevens, handling, geluid, model-export, en meteen installeren
    r = c.post(A + "/apply", json={**body, "install": True, "parts": {
        "info": {"description": "Eigen tekst"}, "handling": {"real_kmh": 198, "mass": 1500, "accel": 26.0},
        "audio": {"bank": "GENRL/PORSCHE_P", "semitones": 0}, "model": True}})
    assert r.status_code == 200, r.text
    a = r.json()
    assert set(a["done"]) == {"info", "handling", "audio", "model"} and a["done"]["audio"]["replaced"] == 3, a["done"]
    assert a["installed"]["handling"]["ok"] and a["installed"]["audio"]["ok"], a["installed"]
    cl = {x["model"]: x for x in c.get("/api/gta/carlist/sa").json()["cars"]}["infernus"]
    assert cl["label"] == "Test Car GT" and cl["real"] == "ModLab Motors Test Car GT" and cl["description"] == "Eigen tekst"
    assert cl["audio_bank"] == "GENRL/PORSCHE_P"
    hd = c.get("/api/gta/handling/sa").json()
    inf = hd["edits"]["cars"]["INFERNUS"]
    # de echte topsnelheid staat in de edits als GTA-waarde (km/u × factor), zoals bij Auto's vervangen
    assert inf["mass"] == 1500 and inf["accel"] == 26.0 and abs(inf["maxvel"] - 198 * hd["edits"]["factor"]) < 0.06, inf
    assert a["done"]["handling"] == inf and set(inf) == {"mass", "accel", "maxvel"}
    snd = {s["name"]: s for s in c.get("/api/gta/audio/sa/sounds").json()["sounds"]}
    assert [snd[n]["replaced"] for n in ("S_000", "S_001", "S_002", "S_003")] == [True, True, True, False]
    rep = c.get("/api/gta/audio/sa/replacement.ogg", params={"path": BANK + "S_000.uexp"})
    assert rep.status_code == 200 and AU.ogg_info(rep.content)[:2] == (1, 18000)
    mods = sorted(x.name for x in (paks / "~mods").iterdir())
    assert len(mods) == 2 and all(m.endswith("_P.pak") or m.endswith("_p.pak") for m in mods), mods
    exp_zip = c.get(a["done"]["model"])
    man = json.loads(zipfile.ZipFile(io.BytesIO(exp_zip.content)).read("infernus/manifest.json"))
    assert man["target"]["model"] == "infernus" and len(man["target"]["assets"]) == 7
    assert man["bone_map"] == {"chassis": "chassis", "door_dside_f": "door_lf_dummy", "wheel_lf": "wheel_lf_dummy",
                               "wheel_rf": "wheel_rf_dummy"} and man["source"]["package"] == "testcar.rpf"
    st = c.get(A + "/status").json()
    assert st["applied"]["sa"]["infernus"]["package"] == "testcar.rpf" and st["applied"]["sa"]["infernus"]["parts"] == [
        "audio", "handling", "info", "model"]
    cars = c.get(A + "/targets/sa").json()["cars"]
    assert [x["label"].lower() for x in cars] == sorted(x["label"].lower() for x in cars)
    assert any((x["automod"] or {}).get("model") == "testcar" for x in cars)
    assert c.get(A + "/export/sa/admiral.zip").status_code == 404
    # true = doen met wat de mod zelf aangeeft: handling alleen topsnelheid en massa, tekst in de gevraagde taal
    r = c.post(A + "/apply", json={**body, "target": "admiral", "lang": "nl", "parts": {"info": True, "handling": True}})
    assert r.status_code == 200 and set(r.json()["done"]) == {"info", "handling"}, r.text
    assert set(r.json()["done"]["handling"]) == {"maxvel", "mass"} and r.json()["done"]["info"] == {
        "label": "Test Car GT", "real": "ModLab Motors Test Car GT",
        "description": "198 km/u, 1500 kg, achterwielaandrijving, 6 versnellingen"}
    r = c.post(A + "/apply", json={**body, "target": "admiral", "parts": {"info": {"label": "Mijn auto"}}})
    assert r.json()["done"]["info"]["description"] == "198 km/h, 1500 kg, rear-wheel drive, 6 gears"

    # ---- opruimen
    assert c.post(A + "/forget", json={"game": "sa", "target": "infernus"}).json()["removed"] is True
    assert c.post(A + "/package/delete", json={"name": "stil.rpf"}).json()["deleted"] == "stil.rpf"
    assert c.post(A + "/package/delete", json={"name": "stil.rpf"}).status_code == 404
    assert [p["name"] for p in c.get(A + "/status").json()["packages"]] == ["testcar.rpf"]
    print("OK   app: uploaden (rpf en zip), bekijken en uitpakken, auto (plaatje, glb, zip), plan, toepassen en "
          "installeren, opruimen")


if __name__ == "__main__":
    test_rpf()
    test_texture()
    test_model()
    test_audio_meta()
    test_bankfit()
    test_roles()
    test_app()
    print("alles OK")
