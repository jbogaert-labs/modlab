"""Test voor GTA Kaart: plugins/ue4tex.py (gecookte Unreal-textures) en plugins/gta_map.py.

    python tests/test_gta_map.py

Geen game en geen netwerk nodig: een lokale nep-share (MODLAB_GAME_REF) met een Trilogy-map, een zelfgemaakte kaart-pak
als drager (modellen en materialen zijn opvulling, de kaart-texture is een echte gecookte opbouw) en een
luchtfoto-bibliotheek met zelfgemaakte stukjes. ue4tex wordt ook gecontroleerd op een echte gecookte 4.27-texture
(tests/fixtures/ue4tex, zie SOURCE.md daar)."""
import hashlib
import io
import json
import os
import struct
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import gta_map as M  # noqa: E402
from plugins import satmap as S  # noqa: E402
from plugins import ue4pak  # noqa: E402
from plugins import ue4tex as X  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "ue4tex"
UI = "Gameface/Content/SanAndreas/UI/Radar/"
UASSET_SIZE = 713


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print("ok ", msg)


def cooked_texture(img, fmt="PF_DXT1", inline_max=64, uasset_size=UASSET_SIZE, mips=True, old_offsets=False):
    """Zelfgemaakte gecookte Texture2D (.uexp, .ubulk of None) met de opbouw van de engine (zie plugins/ue4tex.py):
    mips groter dan inline_max gaan naar de .ubulk, de rest staat in de .uexp."""
    block = "block" in X.FORMATS[fmt]
    w, h = img.size
    dims = [(w, h)]
    while mips and max(dims[-1]) > 1:
        dims.append((max(1, dims[-1][0] // 2), max(1, dims[-1][1] // 2)))
    if block:
        dims = [(max(4, a), max(4, b)) for a, b in dims]
    name = fmt.encode() + b"\0"
    d = bytearray(b"\x05" * 57 + b"\x01\x00\x01\x00" + struct.pack("<I", 1))        # eigenschappen, strip, bCooked
    d += struct.pack("<ii", 11, 0)                                                   # FName pixelformaat
    skip_at = len(d)
    d += struct.pack("<qIII", 0, w, h, 1) + struct.pack("<i", len(name)) + name + struct.pack("<ii", 0, len(dims))
    bulk = bytearray()
    cur = img.convert("RGBA")
    fix = []
    for mw, mh in dims:
        if cur.size != (mw, mh):
            cur = cur.resize((mw, mh), Image.LANCZOS)
        data = X.encode(cur, fmt)
        d += struct.pack("<I", 1)
        if max(mw, mh) > inline_max:
            if old_offsets:                       # engines voor 4.26: offset telt vanaf het einde van .uasset + .uexp
                fix.append((len(d) + 12, len(bulk)))
                d += struct.pack("<Iiiq", 0x0501, len(data), len(data), 0)
            else:
                d += struct.pack("<Iiiq", 0x10501, len(data), len(data), len(bulk))
            bulk += data
        else:
            d += struct.pack("<Iiiq", 0x48, len(data), len(data), uasset_size + len(d) + 20) + data
        d += struct.pack("<iii", mw, mh, 1)
    d += struct.pack("<I", 0)
    struct.pack_into("<q", d, skip_at, uasset_size + len(d))
    d += struct.pack("<ii", 3, 0) + X.TAG
    for at, off in fix:
        struct.pack_into("<q", d, at, off - uasset_size - len(d))
    return bytes(d), (bytes(bulk) if bulk else None)


def drawn_map(size=512):
    """Getekende kaart: zee, groen land, grijze stad, zandkleurige woestijn, lichte wegen."""
    img = Image.new("RGB", (size, size), (70, 120, 170))
    dr = ImageDraw.Draw(img)
    s = size / 512
    dr.polygon([(40 * s, 60 * s), (470 * s, 40 * s), (480 * s, 440 * s), (60 * s, 470 * s)], fill=(60, 120, 55))
    dr.rectangle((90 * s, 100 * s, 230 * s, 240 * s), fill=(150, 150, 150))
    dr.rectangle((280 * s, 280 * s, 450 * s, 420 * s), fill=(190, 160, 110))
    for k in range(5):
        dr.line((90 * s, (110 + 28 * k) * s, 230 * s, (110 + 28 * k) * s), fill=(235, 235, 235), width=max(1, int(2 * s)))
    dr.line((60 * s, 260 * s, 470 * s, 250 * s), fill=(235, 235, 235), width=max(1, int(3 * s)))
    return img


def oodle_pak(files):
    """Pak v3 waarin elk bestand als 'Oodle' (methode 4) gemarkeerd staat: ModLab moet die weigeren."""
    out, idx = io.BytesIO(), io.BytesIO()
    for p, data in files.items():
        off = out.tell()
        hdr = 8 + 8 + 8 + 4 + 20 + 4 + 16 + 1 + 4

        def entry(o):
            return (struct.pack("<qqqi", o, len(data), len(data), 4) + hashlib.sha1(data).digest() + struct.pack("<I", 1)
                    + struct.pack("<qq", off + hdr, off + hdr + len(data)) + struct.pack("<BI", 0, 65536))
        out.write(entry(0))
        out.write(data)
        idx.write(ue4pak._fstr(p) + entry(off))
    blob = ue4pak._fstr("../../../") + struct.pack("<i", len(files)) + idx.getvalue()
    io_ = out.tell()
    out.write(blob)
    out.write(struct.pack("<IIqq", ue4pak.MAGIC, 3, io_, len(blob)) + hashlib.sha1(blob).digest())
    return out.getvalue()


def test_ue4tex_real():
    uexp, ubulk = (FIX / "T_Worm_D.uexp").read_bytes(), (FIX / "T_Worm_D.ubulk").read_bytes()
    info = X.parse(uexp, len(ubulk))
    check(info["format"] == "PF_DXT1" and (info["width"], info["height"]) == (256, 256) and len(info["mips"]) == 9,
          "echte 4.27-texture: PF_DXT1 256x256 met 9 mips")
    check(info["uasset_size"] == 687 and info["ubulk_bytes"] == len(ubulk) == 40960 and info["writable"],
          "grootte van de .uasset afgeleid uit de .uexp (687), .ubulk = de twee grootste mips")
    check([m["where"] for m in info["mips"]] == ["ubulk"] * 2 + ["uexp"] * 7 and
          [(m["w"], m["h"]) for m in info["mips"]][-3:] == [(4, 4)] * 3, "mips: 2 in de .ubulk, kleinste blijven 4x4")
    img = X.decode(uexp, info, ubulk, 0)
    a = np.asarray(img.convert("RGB")).astype(int)
    check(img.size == (256, 256) and a.std() > 20 and a[200:, :].mean() < a[:100, :].mean(),
          "decoderen: tekening bovenaan, donker onderaan")
    try:
        X.decode(uexp, info, None, 0)
        raise AssertionError("zonder .ubulk moet de grote mip een fout geven")
    except X.TexError as e:
        check(".ubulk" in str(e), "zonder .ubulk: duidelijke fout voor de grote mip")
    k = X.pick_mip(info, 64, have_ubulk=False)
    check(X.decode(uexp, info, None, k).size == (64, 64), "kleine mip leesbaar zonder .ubulk")
    new = Image.fromarray((255 - a).astype(np.uint8)).convert("RGBA")
    nx, nb = X.replace(uexp, info, new, ubulk)
    first = min(m["pos"] for m in info["mips"] if m["where"] == "uexp")
    check(len(nx) == len(uexp) and len(nb) == len(ubulk) and X.parse(nx, len(nb)) == info and nx[:first] == uexp[:first]
          and nx[-16:] == uexp[-16:], "vervangen: zelfde groottes, kop en staart byte voor byte gelijk")
    back = np.asarray(X.decode(nx, info, nb, 0).convert("RGB")).astype(int)
    check(np.abs(back - (255 - a)).mean() < 12 and np.abs(back - a).mean() > 20, "nieuwe pixels staan erin")
    for bad, why in ((b"x" * 300, "geen tag"), (b"x" * 300 + X.TAG, "geen texture"), (uexp[:300] + X.TAG, "afgekapt"),
                     (uexp[:2000] + uexp[2100:], "stuk eruit")):
        try:
            X.parse(bad)
            raise AssertionError(f"verwachtte TexError ({why})")
        except X.TexError:
            pass
    try:
        X.parse(uexp, 1000)
        raise AssertionError("te kleine .ubulk moet een fout geven")
    except X.TexError:
        pass
    check(True, "beschadigde en vreemde bestanden worden geweigerd")


def test_ue4tex_formats():
    src = drawn_map(256)
    for fmt, tol in (("PF_DXT1", 14), ("PF_DXT5", 14), ("PF_BC7", 14), ("PF_B8G8R8A8", 0.01), ("PF_R8G8B8A8", 0.01)):
        uexp, ubulk = cooked_texture(src, fmt)
        info = X.parse(uexp, len(ubulk) if ubulk else None)
        assert info["format"] == fmt and info["writable"] and info["uasset_size"] == UASSET_SIZE, info
        assert (info["mips"][-1]["w"] == 4) == ("block" in X.FORMATS[fmt]), info["mips"][-1]
        got = np.asarray(X.decode(uexp, info, ubulk, 0).convert("RGB")).astype(int)
        assert np.abs(got - np.asarray(src).astype(int)).mean() < tol, (fmt, np.abs(got - np.asarray(src)).mean())
        flip = src.transpose(Image.FLIP_LEFT_RIGHT).convert("RGBA")
        nx, nb = X.replace(uexp, info, flip, ubulk)
        assert len(nx) == len(uexp) and (nb is None) == (ubulk is None) and X.parse(nx) == X.parse(uexp)
        got = np.asarray(X.decode(nx, info, nb, 0).convert("RGB")).astype(int)
        assert np.abs(got - np.asarray(flip.convert("RGB")).astype(int)).mean() < tol, fmt
        small = X.decode(nx, info, nb, 2)
        assert small.size == (64, 64)
    check(True, "DXT1, DXT5, BC7, BGRA en RGBA: lezen, vervangen op dezelfde grootte, alle mips")
    uexp, ubulk = cooked_texture(src, "PF_DXT1", old_offsets=True)
    info = X.parse(uexp, len(ubulk))
    got = np.asarray(X.decode(uexp, info, ubulk, 0).convert("RGB")).astype(int)
    check(info["mips"][0]["pos"] == 0 and np.abs(got - np.asarray(src).astype(int)).mean() < 14,
          "oudere engines (offset in de .ubulk met correctie) worden ook goed gelezen")
    one, none = cooked_texture(src, "PF_BC7", inline_max=4096, mips=False)
    info = X.parse(one)
    check(none is None and len(info["mips"]) == 1 and info["ubulk_bytes"] == 0, "texture met één mip, alles in de .uexp")
    try:
        X.replace(one, info, src.resize((128, 128)))
        raise AssertionError("verkeerde afmetingen moeten geweigerd worden")
    except X.TexError as e:
        check("256x256" in str(e), "afbeelding met andere afmetingen wordt geweigerd")
    odd, _ = cooked_texture(src, "PF_DXT1")
    odd = odd.replace(b"PF_DXT1\0", b"PF_ASTC\0")
    info = X.parse(odd)
    check(not info["readable"] and not info["writable"] and "PF_ASTC" in info["reason"], "onbekend pixelformaat: herkend, niet bewerkbaar")


def fake_library(folder):
    """Luchtfoto-bibliotheek met zelfgemaakte stukjes (geen netwerk in de tests)."""
    folder.mkdir(parents=True, exist_ok=True)
    r = np.random.default_rng(3)
    for cls in S.CLASSES:
        p = (r.normal(110, 28, (6, S.PATCH, S.PATCH, 3))).clip(0, 255).astype(np.uint8)
        np.savez_compressed(folder / f"{cls}.npz", p=p)
    lib = S.Library(folder)
    lib.load()
    return lib


def test_look():
    with tempfile.TemporaryDirectory() as d:
        lib = fake_library(Path(d))
        o = M.style_opts({})
        check(o["preset"] == "satelliet-foto" and o["photo"] == 1.0, "standaardstijl: satelliet (foto)")
        try:
            M.style_opts({"preset": "nope"})
            raise AssertionError("onbekende stijl")
        except Exception as e:
            assert getattr(e, "status_code", 0) == 400
        check(M.style_opts({"photo": 9, "water": "x"})["photo"] == 2 and M.style_opts({"water": "x"})["water"] == 0.6,
              "schuiven worden begrensd, onzin valt terug op de stijl")
        src = np.asarray(drawn_map(512))
        out = M.look(src, 0, 0, lib, o, 1.0)
        land, sea = (slice(300, 420), slice(100, 220)), (slice(0, 30), slice(0, 500))
        check(out.shape == src.shape and out[land].std() > src[land].std() + 1.0, "land krijgt echte structuur")
        check(out[sea].mean() < src[sea].mean() - 15 and out[sea][..., 2].mean() > out[sea][..., 0].mean(),
              "zee wordt donker en blijft blauw")
        same = M.look(src, 0, 0, None, M.style_opts({"preset": "eigen-beeld"}), 1.0)
        check(np.array_equal(same, src), "'eigen beeld' laat de pixels ongemoeid")
        col = M.look(src, 0, 0, None, M.style_opts({"preset": "satelliet-kleur"}), 1.0)
        check(not np.array_equal(col, src) and col[land].std() < out[land].std(), "'satelliet (kleur)': kleuren, geen structuur")
        # naadloos: de kaart in stukken geeft hetzelfde als één stuk, ook over de grens van een stuk heen
        big = np.asarray(drawn_map(512).resize((M.TILE + 300, M.TILE + 200)))
        steps = []
        whole = M.render_all(big, lib, o, 1.0, lambda n, t: steps.append((n, t)))
        check(steps[-1] == (4, 4) and whole.shape == big.shape, "kaart van 1324x1224 in 4 stukken")
        ref = M.look(big, 0, 0, lib, o, 1.0)
        d0 = np.abs(whole.astype(int) - ref.astype(int))
        check(d0.mean() < 3.0, f"in stukken = in één keer (gem. verschil {d0.mean():.2f})")
        a = whole.astype(int)
        seam = np.abs(a[:, M.TILE] - a[:, M.TILE - 1]).mean()
        near = np.mean([np.abs(a[:, x] - a[:, x - 1]).mean() for x in range(M.TILE - 40, M.TILE + 40) if x != M.TILE])
        check(seam < near * 1.6 + 1, f"geen zichtbare naad tussen de stukken ({seam:.2f} tegen {near:.2f})")
        buf = np.zeros(big.shape[:2] + (4,), np.uint8)
        M.render_all(big, lib, o, 1.0, out=buf)
        check(np.array_equal(buf[..., :3], whole) and not buf[..., 3].any(), "render_all schrijft in een eigen RGBA-buffer")
    check(M.map_scale(2048, 2048) == 2.0 and M.map_scale(4096, 4096) == 1.0, "kleine kaart-texture krijgt fijnere structuur")
    try:
        M.fit_image(Image.new("RGB", (400, 300)), 512, 512)
        raise AssertionError("verkeerde verhouding")
    except Exception as e:
        assert getattr(e, "status_code", 0) == 400 and "verhouding" in e.detail
    check(M.fit_image(Image.new("RGB", (1024, 1024)), 512, 512).size == (512, 512), "eigen kaartbeeld wordt op maat gebracht")


def carrier_files(tex=None, fmt="PF_DXT1"):
    uexp, ubulk = cooked_texture(tex or drawn_map(512), fmt)
    icon, _ = cooked_texture(Image.new("RGBA", (32, 32), (255, 0, 0, 255)), "PF_B8G8R8A8", mips=False)
    return {
        UI + "SM_RadarMap.uasset": b"mesh-header" * 20, UI + "SM_RadarMap.uexp": os.urandom(4000) + X.TAG,
        UI + "M_RadarMap.uasset": b"material-header" * 10, UI + "M_RadarMap.uexp": os.urandom(900) + X.TAG,
        UI + "T_RadarMap.uasset": bytes(UASSET_SIZE), UI + "T_RadarMap.uexp": uexp, UI + "T_RadarMap.ubulk": ubulk,
        UI + "T_RadarIcon.uasset": bytes(UASSET_SIZE), UI + "T_RadarIcon.uexp": icon,
    }


def make_share(tmp):
    share = tmp / "share"
    tri = share / "Games" / "GTA - The Trilogy - DE"
    for d, exe in (("GTA San Andreas - The Definitive Edition", "SanAndreas.exe"),
                   ("GTA Vice City - The Definitive Edition", "ViceCity.exe")):
        win = tri / d / "Gameface/Binaries/Win64"
        win.mkdir(parents=True)
        (win / exe).write_bytes(b"MZgame")
        (tri / d / "Gameface/Content/Paks/~mods").mkdir(parents=True)
    sa = tri / "GTA San Andreas - The Definitive Edition"
    base = {
        "Gameface/Content/OriginalData/GTASA/data/handling.cfg": b"; handling",
        "Gameface/Content/SanAndreas/Vehicles/SKR_infernus.uasset": b"u",
        "Gameface/Content/SanAndreas/Maps/SanAndreas.umap": b"level",
        UI + "SM_Radar_SA_Land.uasset": b"a" * 100, UI + "SM_Radar_SA_Land.uexp": b"b" * 5000,
        UI + "MI_RadarRender_SA.uasset": b"a" * 80, UI + "MI_RadarRender_SA.uexp": b"b" * 300,
        "Gameface/Content/Common/UI/HUD/T_MapIcons.uasset": b"a" * 60, "Gameface/Content/Common/UI/HUD/T_MapIcons.uexp": b"b" * 700,
    }
    (sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(base))
    (sa / "Gameface/Content/Paks/~mods/900-Other_P.pak").write_bytes(
        ue4pak.write_pak({"Gameface/Content/OriginalData/GTASA/data/weapon.dat": b"w"}))
    return share, sa


def wait_job(c, what):
    for _ in range(600):
        j = c.get("/api/gta/map/job").json()
        if not j.get("running"):
            return j
        time.sleep(0.05)
    raise AssertionError(f"taak niet klaar: {what}")


def png(r):
    assert r.status_code == 200 and r.headers["content-type"] == "image/png", (r.status_code, r.text[:200])
    return Image.open(io.BytesIO(r.content))


def test_game_textures():
    """Drager uit de game: kaart- en radar-textures uit een basis-pak halen (gewoon en met Oodle)."""
    files = carrier_files()
    base = {**files, "Gameface/Content/OriginalData/GTASA/data/handling.cfg": b"; handling",
            "Gameface/Content/SanAndreas/Vehicles/T_Infernus.uexp": files[UI + "T_RadarIcon.uexp"]}
    found, errs = M.game_textures(ue4pak.Pak(io.BytesIO(ue4pak.write_pak(base))))
    names = {t["stem"].rsplit("/", 1)[-1]: t for t in found}
    check(set(names) == {"T_RadarMap", "T_RadarIcon"} and not errs, "alleen kaart- en radar-textures, geen autotexture")
    check(sorted(p.rsplit(".", 1)[1] for p in names["T_RadarMap"]["paths"]) == ["uasset", "ubulk", "uexp"]
          and names["T_RadarMap"]["width"] == 512, "met .uasset, .uexp en .ubulk")
    found, errs = M.game_textures(ue4pak.Pak(io.BytesIO(oodle_pak(files))))
    check(found == [] and sum(errs.values()) >= 2, "onleesbare (Oodle-)bestanden worden geteld, niet stil overgeslagen")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtamap_"))
    share, sa = make_share(tmp)
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    fake_library(tmp / "data" / "satmap" / "gsi")
    mods = sa / "Gameface/Content/Paks/~mods"
    B = "/api/gta/map/sa"

    st = c.get(B + "/status").json()
    check(st["error"] is None and st["carrier"] is None and st["staged"] is None and not st["mod"]["installed"]
          and st["library_ready"] and "satelliet-foto" in st["presets"] and st["mods"][0]["name"] == "900-Other_P.pak",
          "status zonder drager: niets klaargezet, andere paks in ~mods zichtbaar")
    check(c.get("/api/gta/map/nope/status").status_code == 400, "onbekende game geweigerd")
    check(c.get(B + "/preview.png").status_code == 409 and c.post(B + "/stage", json={}).status_code == 409
          and c.post(B + "/install", json={}).status_code == 409, "zonder drager: voorbeeld, klaarzetten en installeren geweigerd")

    r = c.post(B + "/carrier/from-game")
    check(r.status_code == 409 and "geen kaart- of radar-texture" in r.json()["detail"],
          "drager uit de game: basis-pak zonder kaart-texture geeft een duidelijke uitleg")
    r = c.post(B + "/carrier", files={"file": ("900-Other_P.pak", (mods / "900-Other_P.pak").read_bytes(), "x")})
    check(r.status_code == 400 and "Drager uit de game maken" in r.json()["detail"],
          "data-mod als drager geweigerd, met verwijzing naar de automatische drager")

    # ---------------- drager uploaden
    files = carrier_files()
    pak = ue4pak.write_pak(files)
    up = lambda name, data, game="sa": c.post(f"/api/gta/map/{game}/carrier", files={"file": (name, data, "application/octet-stream")})
    check(up("kaart.zip", pak).status_code == 400 and up("kaart.pak", b"geen pak" * 50).status_code == 400,
          "verkeerde naam en kapotte pak geweigerd")
    r = up("leeg.pak", ue4pak.write_pak({UI + "SM_RadarMap.uexp": os.urandom(500) + X.TAG}))
    check(r.status_code == 400 and "texture" in r.json()["detail"], "pak zonder texture geweigerd")
    r = up("oodle.pak", oodle_pak(files))
    check(r.status_code == 400 and "Oodle" in r.json()["detail"], "pak met Oodle-compressie geweigerd, met uitleg")
    r = up("kaart.pak", pak, "vc")
    check(r.status_code == 400 and "San Andreas" in r.json()["detail"], "pak voor een andere game geweigerd")
    r = up("HD Map (4K)_P.pak", pak)
    assert r.status_code == 200, r.text
    car = r.json()
    tex = {t["name"]: t for t in car["textures"]}
    check(set(tex) == {"T_RadarMap", "T_RadarIcon"} and car["files"] == 9 and car["games"] == ["sa"],
          "drager: 9 bestanden, twee textures gevonden")
    check(car["selected"] == UI + "T_RadarMap.uexp" and tex["T_RadarMap"]["format"] == "PF_DXT1"
          and (tex["T_RadarMap"]["width"], tex["T_RadarMap"]["mips"]) == (512, 10) and tex["T_RadarMap"]["writable"],
          "de grootste texture is de kaart (PF_DXT1 512x512, 10 mips)")
    check(not (tmp / "data/gta/map/sa/carrier.upload").exists() and (tmp / "data/gta/map/sa/carrier.pak").is_file(),
          "drager bewaard op de server")

    # ---------------- voorbeelden
    orig = png(c.get(B + "/texture.png", params={"max": 256}))
    check(orig.size == (256, 256), "texture uit de drager als voorbeeld")
    check(png(c.get(B + "/texture.png", params={"path": UI + "T_RadarIcon.uexp"})).size == (32, 32)
          and c.get(B + "/texture.png", params={"path": UI + "nope.uexp"}).status_code == 404, "andere texture op pad, onbekend pad = 404")
    style = json.dumps({"preset": "satelliet-foto"})
    a0 = png(c.get(B + "/preview.png", params={"view": "all"}))
    a1 = png(c.get(B + "/preview.png", params={"view": "all", "style": style}))
    z0 = png(c.get(B + "/preview.png", params={"view": "0.5,0.5", "max": 512}))
    z1 = png(c.get(B + "/preview.png", params={"view": "0.5,0.5", "max": 512, "style": style}))
    check(a0.size == (512, 512) and np.abs(np.asarray(a0).astype(int) - np.asarray(a1).astype(int)).mean() > 3,
          "voorbeeld hele kaart: met stijl anders dan zonder")
    check(z1.size == (512, 512) and np.asarray(z1).astype(int).std() != np.asarray(z0).astype(int).std(),
          "voorbeeld uitsnede met stijl")
    check(c.get(B + "/preview.png", params={"view": "2,2"}).status_code == 400
          and c.get(B + "/preview.png", params={"style": "{geen json"}).status_code == 400, "ongeldige view of stijl = 400")
    check((tmp / "data/gta/map/sa/src.npy").is_file(), "de kaart is één keer gedecodeerd en bewaard")

    # ---------------- klaarzetten
    check(c.get(B + "/staged.png").status_code == 404, "nog niets klaargezet")
    r = c.post(B + "/stage", json={"preset": "satelliet-foto", "photo": 1.2})
    assert r.status_code == 200 and r.json()["width"] == 512, r.text
    j = wait_job(c, "klaarzetten")
    check(j["state"] == "klaar" and j["done"] == j["total"] == 1 + 10, f"klaargezet (1 stuk + 10 mips): {j}")
    st = c.get(B + "/status").json()
    check(st["staged"]["texture"] == UI + "T_RadarMap.uexp" and st["staged"]["style"]["photo"] == 1.2
          and st["staged"]["source"] == "carrier", "status toont wat klaarstaat")
    sp = png(c.get(B + "/staged.png", params={"max": 512}))
    d_new = np.abs(np.asarray(sp.convert("RGB")).astype(int) - np.asarray(drawn_map(512)).astype(int)).mean()
    check(sp.size == (512, 512) and d_new > 8, f"klaargezette texture is echt anders dan de getekende kaart ({d_new:.1f})")
    check(not list(mods.glob("970-*")), "klaarzetten schrijft niets naar de game")

    # ---------------- installeren
    (mods / "500-HDMap_P.pak").write_bytes(pak)                      # de drager stond al als mod in de game
    plan = c.post(B + "/install", json={}).json()
    check(plan["dry_run"] and plan["pak"] == M.PAK_NAME and plan["files"] == 9 and plan["size"] == "512x512"
          and [x["file"] for x in plan["conflicts"]] == ["500-HDMap_P.pak"] and plan["conflicts"][0]["shared"] == 9
          and plan["disable"] == ["500-HDMap_P.pak"] and not (mods / M.PAK_NAME).exists(),
          "plan: de pak met dezelfde bestanden wordt gevonden en gaat uit")
    r = c.post(B + "/install", json={"dry_run": False})
    assert r.status_code == 200, r.text
    res = r.json()
    out = ue4pak.Pak(io.BytesIO((mods / M.PAK_NAME).read_bytes()))
    check(sorted(out.entries) == sorted(p.lower() for p in files) and res["bytes"] == (mods / M.PAK_NAME).stat().st_size,
          "pak in ~mods met dezelfde 9 bestanden als de drager")
    same = [p for p in files if "T_RadarMap.u" not in p or p.endswith(".uasset")]
    check(all(out.read(p) == files[p] for p in same) and len(same) == 7,
          "modellen, materialen en de .uasset van de texture zijn byte voor byte gelijk")
    nx, nb = out.read(UI + "T_RadarMap.uexp"), out.read(UI + "T_RadarMap.ubulk")
    ox, ob = files[UI + "T_RadarMap.uexp"], files[UI + "T_RadarMap.ubulk"]
    info = X.parse(nx, len(nb))
    check(len(nx) == len(ox) and len(nb) == len(ob) and nx != ox and nb != ob and info == X.parse(ox, len(ob)),
          "nieuwe .uexp en .ubulk: exact even groot, zelfde kop, andere pixels")
    got = np.asarray(X.decode(nx, info, nb, 0).convert("RGB")).astype(int)
    check(np.abs(got - np.asarray(sp.convert("RGB")).astype(int)).mean() < 0.01, "in de pak staat wat het voorbeeld toonde")
    check(not (mods / "500-HDMap_P.pak").exists() and (mods / "500-HDMap_P.pak.off").read_bytes() == pak
          and res["disabled"] == ["500-HDMap_P.pak"] and (mods / "900-Other_P.pak").is_file(),
          "de oude kaart-pak staat uit (.off), andere mods blijven")
    man = json.loads((share / "Games/ModLab-backups/gta-trilogy" / res["backup"] / "manifest.json").read_text())
    check(man["absent"] and not man["files"] and "kaart" in man["label"], "back-up op de game-pc (er stond nog geen kaart-pak)")
    st = c.get(B + "/status").json()
    check(st["mod"] == {"installed": True, "enabled": True, "file": M.PAK_NAME} and st["installed"]["carrier"] == "HD Map (4K)_P.pak"
          and all(m["name"] != M.PAK_NAME for m in st["mods"]), "status: kaart-mod staat aan")
    check(not (tmp / "data/gta/map/sa/build.pak").exists(), "tijdelijke pak op de server opgeruimd")

    # ---------------- aan/uit
    check(c.post(B + "/toggle", json={"enabled": False}).json()["enabled"] is False and (mods / (M.PAK_NAME + ".off")).is_file()
          and not (mods / M.PAK_NAME).exists(), "uitzetten = hernoemen naar .off")
    check(c.post(B + "/toggle", json={"enabled": True}).json()["enabled"] is True and (mods / M.PAK_NAME).is_file(), "weer aan")

    # ---------------- eigen kaartbeeld
    own = io.BytesIO()
    Image.new("RGB", (1024, 1024), (200, 40, 40)).save(own, "PNG")
    path = c.post("/api/uploads", files={"file": ("eigen.png", own.getvalue(), "image/png")}).json()["path"]
    r = c.post(B + "/stage", json={"preset": "eigen-beeld", "image": path})
    assert r.status_code == 200, r.text
    j = wait_job(c, "eigen beeld")
    check(j["state"] == "klaar" and c.get(B + "/status").json()["staged"]["source"] == "image", "eigen kaartbeeld klaargezet")
    px = np.asarray(png(c.get(B + "/staged.png", params={"max": 512})).convert("RGB")).astype(int).reshape(-1, 3).mean(0)
    check(abs(px[0] - 200) < 8 and abs(px[1] - 40) < 8, f"eigen beeld staat er ongewijzigd in ({px.round()})")
    bad = io.BytesIO()
    Image.new("RGB", (800, 400)).save(bad, "PNG")
    bpath = c.post("/api/uploads", files={"file": ("breed.png", bad.getvalue(), "image/png")}).json()["path"]
    c.post(B + "/stage", json={"preset": "eigen-beeld", "image": bpath})
    j = wait_job(c, "verkeerde verhouding")
    check(j["state"] == "fout" and "verhouding" in j["error"], "kaartbeeld met een andere verhouding: duidelijke fout")
    check(c.post(B + "/stage", json={"image": "/etc/passwd"}).status_code == 400, "pad buiten de datamap geweigerd")
    check(c.get(B + "/status").json()["staged"]["source"] == "image", "een mislukte poging laat staan wat klaarstond")
    r = c.post(B + "/install", json={"dry_run": False})
    assert r.status_code == 200 and r.json()["conflicts"] == [] and r.json()["mod"]["enabled"], r.text
    out = ue4pak.Pak(io.BytesIO((mods / M.PAK_NAME).read_bytes()))
    nx, nb = out.read(UI + "T_RadarMap.uexp"), out.read(UI + "T_RadarMap.ubulk")
    got = np.asarray(X.decode(nx, X.parse(nx), nb, 0).convert("RGB")).astype(int).reshape(-1, 3).mean(0)
    check(abs(got[0] - 200) < 8 and len(nx) == len(ox), "opnieuw installeren vervangt de kaart-pak")

    # ---------------- verwijderen
    plan = c.post(B + "/uninstall", json={}).json()
    check(plan["dry_run"] and plan["remove"] == M.PAK_NAME and plan["enable"] == ["500-HDMap_P.pak"], "plan voor verwijderen")
    r = c.post(B + "/uninstall", json={"dry_run": False})
    assert r.status_code == 200, r.text
    check(not (mods / M.PAK_NAME).exists() and (mods / "500-HDMap_P.pak").read_bytes() == pak
          and not (mods / "500-HDMap_P.pak.off").exists(), "kaart-pak weg, de oude kaart-pak staat weer aan")
    man = json.loads((share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").read_text())
    check(len(man["files"]) == 1 and man["files"][0]["rel"].endswith(M.PAK_NAME), "de verwijderde pak zit in de back-up")
    check(c.post(B + "/toggle", json={"enabled": True}).status_code == 404
          and c.post(B + "/uninstall", json={"dry_run": False}).json()["removed"] is None, "niets meer te doen")

    # ---------------- andere texture kiezen, drager uit ~mods, drager wissen
    check(c.post(B + "/carrier/select", json={"path": UI + "nope.uexp"}).status_code == 404, "onbekende texture = 404")
    r = c.post(B + "/carrier/select", json={"path": UI + "T_RadarIcon.uexp"})
    check(r.status_code == 200 and r.json()["selected"].endswith("T_RadarIcon.uexp") and c.get(B + "/status").json()["staged"] is None,
          "andere texture gekozen: voor die texture staat nog niets klaar")
    check(png(c.get(B + "/preview.png", params={"view": "all"})).size == (32, 32), "voorbeeld volgt de gekozen texture")
    c.post(B + "/stage", json={"preset": "satelliet-kleur"})
    check(wait_job(c, "tweede texture")["state"] == "klaar", "tweede texture (radar) klaargezet")
    st = c.get(B + "/status").json()
    check(sorted(x["texture"].rsplit("/", 1)[-1] for x in st["staged_all"]) == ["T_RadarIcon.uexp", "T_RadarMap.uexp"]
          and st["staged"]["texture"].endswith("T_RadarIcon.uexp"), "kaart én radar staan samen klaar")
    plan = c.post(B + "/install", json={}).json()
    check(sorted(x.rsplit("/", 1)[-1] for x in plan["textures"]) == ["T_RadarIcon.uexp", "T_RadarMap.uexp"],
          "installeren neemt alle klaargezette textures mee")
    r = c.post(B + "/install", json={"dry_run": False})
    assert r.status_code == 200, r.text
    out = ue4pak.Pak(io.BytesIO((mods / M.PAK_NAME).read_bytes()))
    check(out.read(UI + "T_RadarMap.uexp") == nx and out.read(UI + "T_RadarIcon.uexp") != files[UI + "T_RadarIcon.uexp"],
          "in de pak: de eerder klaargezette kaart én de nieuwe radar")
    c.post(B + "/uninstall", json={"dry_run": False})
    r = c.post(B + "/carrier/from-mod", json={"file": "500-HDMap_P.pak"})
    check(r.status_code == 200 and r.json()["name"] == "500-HDMap_P.pak" and r.json()["selected"].endswith("T_RadarMap.uexp"),
          "pak uit ~mods als drager")
    check(c.post(B + "/carrier/from-mod", json={"file": "../x.pak"}).status_code == 400
          and c.post(B + "/carrier/from-mod", json={"file": "nope.pak"}).status_code == 404
          and c.post(B + "/carrier/from-mod", json={"file": "900-Other_P.pak"}).status_code == 400,
          "ongeldige naam, onbekende pak en pak zonder texture geweigerd")
    check(c.get(B + "/status").json()["carrier"]["name"] == "500-HDMap_P.pak", "een geweigerde pak laat de drager staan")
    # BC7-drager met de texture helemaal in de .uexp
    big, _ = cooked_texture(drawn_map(256), "PF_BC7", inline_max=4096, mips=False)
    r = up("bc7.pak", ue4pak.write_pak({UI + "T_Map.uasset": bytes(UASSET_SIZE), UI + "T_Map.uexp": big}))
    assert r.status_code == 200 and r.json()["textures"][0]["format"] == "PF_BC7", r.text
    c.post(B + "/stage", json={"preset": "satelliet-kleur"})
    check(wait_job(c, "bc7")["state"] == "klaar" and png(c.get(B + "/staged.png")).size == (256, 256), "BC7 zonder .ubulk klaargezet")
    check(c.post(B + "/carrier/delete").json()["deleted"] and c.get(B + "/status").json()["carrier"] is None
          and not (tmp / "data/gta/map/sa/carrier.pak").exists(), "drager gewist")

    # ---------------- hoe zit de kaart in deze game
    sc = c.get(B + "/scan").json()
    paths = {x["path"].rsplit("/", 1)[-1]: x for x in sc["items"]}
    check(set(paths) == {"SM_Radar_SA_Land", "MI_RadarRender_SA", "T_MapIcons"} and sc["count"] == 3 and not sc["truncated"],
          "scan: alleen kaart- en radarbestanden uit de basis-pak")
    check(paths["SM_Radar_SA_Land"]["kind"] == "model" and paths["MI_RadarRender_SA"]["kind"] == "materiaal"
          and paths["T_MapIcons"]["kind"] == "texture" and paths["SM_Radar_SA_Land"]["size"] == 5100
          and paths["SM_Radar_SA_Land"]["ext"] == ["uasset", "uexp"] and sc["kinds"] == {"model": 1, "materiaal": 1, "texture": 1},
          "scan: soort, grootte en bestanden per pakket")
    check([x["name"] for x in sc["paks"]] == ["pakchunk0-WindowsNoEditor.pak"] and sc["paks"][0]["error"] is None,
          "scan: alleen de paks van de game zelf, niet ~mods")
    check(c.get(B + "/scan").json() == sc and (tmp / "data/gta/map/sa/scan.json").is_file(), "scan wordt bewaard")
    extra = sa / "Gameface/Content/Paks/pakchunk1-WindowsNoEditor.pak"
    extra.write_bytes(ue4pak.write_pak({UI + "T_RadarDisc.uasset": b"a" * 50, UI + "T_RadarDisc.uexp": b"b" * 950}))
    (sa / "Gameface/Content/Paks/kapot.pak").write_bytes(b"geen pak" * 40)
    sc2 = c.get(B + "/scan").json()
    check(sc2["count"] == 4 and any(x["path"].endswith("T_RadarDisc") for x in sc2["items"])
          and [bool(x["error"]) for x in sc2["paks"]] == [True, False, False],
          "scan: een tweede pak telt mee, een onleesbare pak wordt gemeld en overgeslagen")
    extra.unlink()
    (sa / "Gameface/Content/Paks/kapot.pak").unlink()
    check(c.get("/api/gta/map/vc/scan").status_code == 404, "game zonder basis-pak: duidelijke 404")

    # ---------------- pagina's
    # ---------------- drager uit de game (de kaart-textures staan in een tweede pak van de game)
    (sa / "Gameface/Content/Paks/pakchunk1-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(carrier_files()))
    check(c.post(B + "/carrier/delete").status_code == 200, "drager gewist")
    r = c.post(B + "/carrier/from-game")
    assert r.status_code == 200, r.text
    car = r.json()
    check(car["name"].startswith("uit de game") and car["selected"] == UI + "T_RadarMap.uexp" and car["files"] == 5
          and car["games"] == ["sa"], "drager automatisch uit de game: 2 textures (5 bestanden), kaart gekozen")
    check(png(c.get(B + "/preview.png", params={"view": "all"})).size == (512, 512), "voorbeeld werkt met die drager")

    page = c.get("/gta-map.html")
    check(page.status_code == 200 and "/api/gta/map/" in page.text and "gta-map.html" in c.get("/gta.html").text,
          "pagina bestaat en staat op de GTA-pagina")
    check("gta_map" in [p["ID"] for p in c.get("/api/plugins").json()], "plugin geregistreerd")


if __name__ == "__main__":
    test_ue4tex_real()
    test_ue4tex_formats()
    test_look()
    test_game_textures()
    test_app()
    print("alles OK")
