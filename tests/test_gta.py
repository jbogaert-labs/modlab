"""Test voor de GTA Trilogy DE-plugins: plugins/ue4pak.py, gta_trilogy.py, gta_handling.py en gta_trainer.py.

    python tests/test_gta.py

Gebruikt een lokale nep-share (MODLAB_GAME_REF) met een Trilogy-map en zelfgemaakte paks."""
import io
import json
import os
import struct
import sys
import tempfile
import zipfile
import zlib
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import ue4pak  # noqa: E402
from plugins import gta_handling as H  # noqa: E402
from plugins import gta_trainer as TR  # noqa: E402

SA_HEADER = "; GTA SA handling (testkopie)\r\n; A B C ...\r\n"
SA_ROWS = [
    # id mass turn drag comx comy comz sub tmult tloss tbias gears maxvel accel inertia drive eng brake bbias abs steer
    # sforce sdamp shigh supper slower sbias santi seat dmg value mflags hflags fl rl anim
    "LANDSTAL 1700.0 5008.3 2.5 0.0 0.0 -0.3 85 0.75 0.85 0.5 5 160.0 25.0 20.0 4 D 6.2 0.60 0 35.0 2.4 0.08 0.0 0.35 "
    "-0.18 0.5 0.0 0.44 0.30 25000 20 500002 0 1 0",
    "INFERNUS 1400.0 2725.3 1.5 0.0 0.0 -0.25 70 0.70 0.80 0.50 5 240.0 30.0 10.0 R P 11.1 0.51 0 30.0 1.2 0.19 0.0 "
    "0.25 -0.10 0.5 0.4 0.37 0.72 95000 40002004 C04000 1 1 1",
    "ADMIRAL 1650.0 3851.4 2.0 0.0 0.0 0.0 75 0.65 0.90 0.51 5 165.0 22.0 10.0 F P 8.0 0.52 0 30.0 1.0 0.15 0.0 "
    "0.27 -0.20 0.5 0.2 0.24 0.60 35000 0 400000 0 1 0",
]
VC_ROW = ("INFERNUS 1500.0 2.2 4.6 1.3 0.0 0.0 -0.25 70 0.70 0.80 0.50 5 240.0 35.0 R P 11.1 0.51 0 30.0 1.2 0.19 0.0 "
          "0.37 0.72 95000 0.25 -0.10 0.5 0.4 40002004 1 1")
BIKE = "! FREEWAY 0.01 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0 0.0"
CFG = SA_HEADER + "\r\n".join(SA_ROWS + [BIKE]) + "\r\n" + \
    "\r\n".join(f"CAR{i:02d} 1000.0 2000.0 2.0 0.0 0.0 0.0 75 0.7 0.8 0.5 5 {150 + i}.0 20.0 10.0 F P 8.0 0.5 0 30.0 1.0 "
                f"0.1 0.0 0.3 -0.2 0.5 0.0 0.3 0.6 20000 0 0 0 1 0" for i in range(10)) + "\r\n"
INNER = "Gameface/Content/OriginalData/GTASA/data/handling.cfg"


def zlib_pak_v3(files):
    """Pak v3 met zlib (één blok per bestand) om de lezer op gecomprimeerde data te testen."""
    out, idx = io.BytesIO(), io.BytesIO()
    for p, data in files.items():
        comp = zlib.compress(data)
        off = out.tell()
        hdr = 8 + 8 + 8 + 4 + 20 + 4 + 16 + 1 + 4

        def entry(o):
            return (struct.pack("<qqqi", o, len(comp), len(data), 1) + hashlib.sha1(data).digest()
                    + struct.pack("<I", 1) + struct.pack("<qq", off + hdr, off + hdr + len(comp)) + struct.pack("<BI", 0, 65536))
        out.write(entry(0))
        out.write(comp)
        idx.write(ue4pak._fstr(p) + entry(off))
    blob = ue4pak._fstr("../../../") + struct.pack("<i", len(files)) + idx.getvalue()
    io_ = out.tell()
    out.write(blob)
    out.write(struct.pack("<IIqq", ue4pak.MAGIC, 3, io_, len(blob)) + hashlib.sha1(blob).digest())
    return out.getvalue()


def test_pak():
    data = {INNER: CFG.encode(), "Gameface/Content/OriginalData/GTASA/data/weapon.dat": b"w" * 100}
    p = ue4pak.Pak(io.BytesIO(ue4pak.write_pak(data)))
    assert p.version == 3 and p.mount == "../../../Gameface/Content/OriginalData/GTASA/data/", p.mount
    assert p.find("handling.cfg") == [INNER] and p.read(INNER) == CFG.encode()
    z = ue4pak.Pak(io.BytesIO(zlib_pak_v3({INNER: CFG.encode()})))
    assert z.info(INNER).method == "Zlib" and z.read(INNER) == CFG.encode()
    try:
        ue4pak.Pak(io.BytesIO(b"x" * 100))
        raise AssertionError("verwachtte PakError")
    except ue4pak.PakError:
        pass
    print("OK   pak lezen (geen compressie, zlib) en schrijven")


def oodle_pak_v3(files, compress, block=4096, skew=0, stored_block=None):
    """Pak v3 met methode 4 (Oodle) en meerdere blokken van 'block' bytes; compress(bytes) maakt één blok.
    skew = de blokposities in de index zoveel bytes te vroeg (zoals een afwijkende kopgrootte)."""
    out, idx = io.BytesIO(), io.BytesIO()
    for p, data in files.items():
        parts = [compress(data[i:i + block]) for i in range(0, len(data), block)]
        off = out.tell()
        hdr = 8 + 8 + 8 + 4 + 20 + 4 + 16 * len(parts) + 1 + 4
        comp = b"".join(parts)

        def entry(o):
            b, pos = b"", off + hdr
            for c in parts:  # v3: absolute blokposities
                b += struct.pack("<qq", pos - skew, pos - skew + len(c))
                pos += len(c)
            return (struct.pack("<qqqi", o, len(comp), len(data), 4) + hashlib.sha1(data).digest()
                    + struct.pack("<I", len(parts)) + b + struct.pack("<BI", 0, stored_block or block))
        out.write(entry(0))
        out.write(comp)
        idx.write(ue4pak._fstr(p) + entry(off))
    blob = ue4pak._fstr("../../../") + struct.pack("<i", len(files)) + idx.getvalue()
    io_ = out.tell()
    out.write(blob)
    out.write(struct.pack("<IIqq", ue4pak.MAGIC, 3, io_, len(blob)) + hashlib.sha1(blob).digest())
    return out.getvalue()


def test_pak_oodle():
    """Oodle-entries: blokken worden per stuk uitgepakt (nep-Oodle op basis van zlib, zodat de test geen bibliotheek
    nodig heeft) en een fout van de bibliotheek wordt een PakError."""
    from plugins import oodle
    data = CFG.encode() * 3  # meer dan één blok
    real = oodle.decompress
    try:
        fake = lambda b: b"\x8c\x06" + zlib.compress(b)   # nep-Oodle: echte Oodle-kop (Kraken) + zlib
        oodle.decompress = lambda b, n: zlib.decompress(b[2:])[:n]
        p = ue4pak.Pak(io.BytesIO(oodle_pak_v3({INNER: data}, fake)))
        e = p.info(INNER)
        assert e.method == "Oodle" and len(e.blocks) > 1 and p.read(INNER) == data
        # blokposities 3 bytes naast de echte data: read() vindt de Oodle-kop terug
        p2 = ue4pak.Pak(io.BytesIO(oodle_pak_v3({INNER: data}, fake, skew=3)))
        assert p2.read(INNER) == data, "Oodle-kop niet teruggevonden"
        # één blok met een afgeronde blokgrootte in de index (zoals de DE: 63488 voor een groter bestand)
        one = CFG.encode() * 3   # 6141 bytes: in de index afgerond tot 4096
        seen = []
        oodle.decompress = lambda b, n: (seen.append(n), zlib.decompress(b[2:]))[1][:n]
        p3 = ue4pak.Pak(io.BytesIO(oodle_pak_v3({INNER: one}, fake, block=len(one), stored_block=len(one) // 2048 * 2048)))
        assert p3.read(INNER) == one and seen == [len(one)], f"één blok: uitpakken tot de hele bestandsgrootte ({seen})"

        def boom(b, n):
            raise oodle.OodleError("Oodle-bibliotheek laden mislukt: test")
        oodle.decompress = boom
        try:
            p.read(INNER)
            raise AssertionError("verwachtte PakError")
        except ue4pak.PakError as ex:
            assert "Oodle" in str(ex)
    finally:
        oodle.decompress = real
    # downloaden uitgezet en geen bibliotheek: duidelijke fout, geen crash
    os.environ["MODLAB_OODLE_DOWNLOAD"] = "0"
    oodle.configure(tempfile.mkdtemp(prefix="modlab_oodle_"))
    try:
        oodle.decompress(b"x", 1)
        raise AssertionError("verwachtte OodleError")
    except oodle.OodleError as ex:
        assert "MODLAB_OODLE_DOWNLOAD" in str(ex) and not oodle.available()
    finally:
        os.environ.pop("MODLAB_OODLE_DOWNLOAD")
    print("OK   pak lezen met Oodle (meerdere blokken, foutmeldingen)")


def test_parse_apply():
    cars = H.parse(CFG)
    ids = [c["id"] for c in cars]
    assert ids[:3] == ["LANDSTAL", "INFERNUS", "ADMIRAL"] and "FREEWAY" not in ids and len(cars) == 13, ids
    inf = cars[1]
    assert inf["maxvel"] == 240.0 and inf["accel"] == 30.0 and inf["traction"] == 0.70 and inf["brake"] == 11.1
    assert inf["steer"] == 30.0 and inf["mass"] == 1400.0 and inf["drive"] == "R" and inf["gears"] == 5
    vc = H.parse(VC_ROW)[0]
    assert vc["maxvel"] == 240.0 and vc["accel"] == 35.0 and vc["brake"] == 11.1 and vc["steer"] == 30.0, vc
    assert 0.2 <= inf["damage"] <= 5 and vc["damage"] is None, (inf["damage"], vc["damage"])
    hit, hc = H.apply(CFG + VC_ROW, {"global": {"damage": 1.5}, "cars": {"INFERNUS": {"damage": 1.6}}})
    assert {c["id"]: c for c in H.parse(hit)}["INFERNUS"]["damage"] == 1.6 and VC_ROW in hit
    assert {x["field"] for x in hc} == {"damage"}
    new, ch = H.apply(CFG, {"global": {"traction": 1.5}, "cars": {"infernus": {"maxvel": 144}}})
    after = {c["id"]: c for c in H.parse(new)}
    assert after["INFERNUS"]["maxvel"] == 144.0 and after["INFERNUS"]["traction"] == 1.05
    assert after["LANDSTAL"]["traction"] == 1.12 or after["LANDSTAL"]["traction"] == 1.13
    assert after["LANDSTAL"]["maxvel"] == 160.0
    assert new.count("\r\n") == CFG.count("\r\n") and BIKE in new and new.startswith(SA_HEADER)
    line = new.split("\r\n")[SA_HEADER.count("\r\n") + 1]
    assert line.split()[12] == "144.0" and len(line.split()) == len(SA_ROWS[1].split()), line
    _, ch2 = H.apply(CFG, {"global": {"maxvel": 100}})
    assert all(c["new"] <= 1000 for c in ch2), "grenzen"
    print("OK   handling.cfg herkennen (SA en VC) en aanpassen, opmaak blijft")


def test_package():
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("Menu v1/Gameface/Binaries/Win64/menu.asi", b"asi")
        w.writestr("Menu v1/Gameface/Binaries/Win64/dinput8.dll", b"loader")
        w.writestr("Menu v1/Gameface/Binaries/Win64/menu.ini", b"[x]")
        w.writestr("Menu v1/README.txt", b"r")
    info = TR.read_package(z.getvalue(), "menu.zip")
    assert info["kind"] == "asi" and set(info["files"]) == {"menu.asi", "dinput8.dll", "menu.ini"}, info
    assert TR.read_package(b"MZ", "Trainer.exe")["kind"] == "exe"
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as w:
        w.writestr("../evil.dll", b"x")
    try:
        TR.read_package(bad.getvalue(), "x.zip")
        raise AssertionError("pad met .. moet geweigerd worden")
    except Exception as e:
        assert "ongeldig pad" in str(getattr(e, "detail", e))
    print("OK   trainerpakket lezen")


def synth_uexp(rate=15000, seconds=2.0, freq=220.0):
    """Zelfgemaakte SoundWave-.uexp met dezelfde opbouw als in de game (geen echte game-audio in de tests)."""
    import subprocess
    import numpy as np
    t = np.arange(int(rate * seconds)) / rate
    pcm = (0.4 * np.sin(2 * np.pi * freq * t)).astype("<f4").tobytes()
    ogg = subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-", "-c:a",
                          "libvorbis", "-q:a", "8", "-f", "ogg", "-"], input=pcm, capture_output=True, check=True).stdout
    head = bytearray(219)
    struct.pack_into("<I", head, 80, rate)
    struct.pack_into("<f", head, 138, int(rate * seconds) / rate)
    struct.pack_into("<IIq", head, 203, len(ogg), len(ogg), 1188)
    return bytes(head) + ogg + bytes(16) + b"\xc1\x83\x2a\x9e"


def make_share(tmp):
    share = tmp / "share"
    tri = share / "Games" / "GTA - The Trilogy - DE"
    for key, d, exe in (("sa", "GTA San Andreas - The Definitive Edition", "SanAndreas.exe"),
                        ("vc", "GTA Vice City - The Definitive Edition", "ViceCity.exe")):
        win = tri / d / "Gameface/Binaries/Win64"
        win.mkdir(parents=True)
        (win / exe).write_bytes(b"MZgame")
        (win / "dxgi.dll").write_bytes(b"reshade")
        (win / "ReShade.ini").write_text("[GENERAL]")
        (win / "steam_api64.dll").write_bytes(b"steam")
        paks = tri / d / "Gameface/Content/Paks"
        (paks / "~mods").mkdir(parents=True)
    fh = share / "Games/Forza Horizon 6"
    (fh / "media/Audio").mkdir(parents=True)
    (fh / "forzahorizon6.exe").write_bytes(b"MZ")
    (tri / "GTA San Andreas - The Definitive Edition/Gameface/Binaries/Win64/ReShade.log").write_text(
        "Initializing crosire's ReShade version '6.8.0'\nSearching for add-ons\nWARN | Skipped loading add-on from 'x' "
        "because this build of ReShade has only limited add-on functionality.\n")
    sa_paks = tri / "GTA San Andreas - The Definitive Edition/Gameface/Content/Paks"
    veh = "Gameface/Content/SanAndreas/Vehicles/"
    (sa_paks / "pakchunk0-WindowsNoEditor.pak").write_bytes(zlib_pak_v3({
        INNER: CFG.encode(), veh + "SKR_infernus.uasset": b"u", veh + "SKR_infernus_skel.uasset": b"s",
        veh + "SKR_admiral.uasset": b"u",
        # model-ID's voor het F2-modmenu (trein wordt overgeslagen) en een wapenmodel
        "Gameface/Content/OriginalData/GTASA/data/vehicles.ide":
            b"# test\ncars\n411, infernus, infernus, car, INFERNUS, INFERNUS, null, ignition, 5, 0, 0, -1, 0.7, 0.7, -1\n"
            b"445, admiral, admiral, car, ADMIRAL, ADMIRAL, null, executive, 10, 0, 0, -1, 0.68, 0.68, 0\n"
            b"449, tram, tram, train, TRAM, TRAM, null, ignore, 1, 0, 0, -1, 1.0, 1.0, -1\nend\n",
        "Gameface/Content/OriginalData/GTASA/data/default.ide": b"weap\n348, desert_eagle, desert_eagle, colt45, 1, 50, 0\nend\n",
        "Gameface/Content/SanAndreas/Audio/SFX/GENRL/PORSCHE_P/S_000.uexp": synth_uexp(18000, 3.0),
        "Gameface/Content/SanAndreas/Audio/SFX/GENRL/PORSCHE_P/S_002.uexp": synth_uexp(18000, 1.0, 330),
        "Gameface/Content/SanAndreas/Audio/SFX/GENRL/WEAPONS/S_001.uexp": synth_uexp(22050, 0.5, 440)}))
    (sa_paks / "~mods/900-Other_p.pak").write_bytes(
        ue4pak.write_pak({"Gameface/Content/OriginalData/GTASA/data/weapon.dat": b"w"}))
    return share, tri


def test_audio_oodle():
    """Geluiden die met Oodle in de pak staan: leesbaar zodra Oodle werkt (nep-Oodle op basis van zlib), anders niet
    leesbaar met een duidelijke reden, en de lijst springt mee zodra de bibliotheek wel werkt."""
    import types
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from plugins import gta_audio as AU, oodle
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gta_oodle_"))
    snd = "Gameface/Content/SanAndreas/Audio/SFX/GENRL/PORSCHE_P/S_001.uexp"
    pak = tmp / "base.pak"
    pak.write_bytes(oodle_pak_v3({snd: synth_uexp(18000, 1.0)}, lambda b: b"\x8c\x06" + zlib.compress(b)))

    class FS:
        def open(self, rel):
            return open(tmp / rel, "rb")

        def size(self, rel):
            return (tmp / rel).stat().st_size

        def listdir(self, rel):
            return []

    gta = types.SimpleNamespace(fs=FS, game=lambda k, f: {"name": "GTA San Andreas", "base_pak": "base.pak", "mods": ""},
                                running=lambda f, g: False)
    app = FastAPI()
    real = (oodle.decompress, oodle.available)
    try:
        oodle.available = lambda load=True: False
        AU.register(app, types.SimpleNamespace(DATA=tmp / "data", gta=gta))
        c = TestClient(app)
        r = c.get("/api/gta/audio/sa/sounds").json()
        assert r["count"] == 1 and r["readable"] == 0 and r["sounds"][0]["method"] == "Oodle", r
        r = c.get("/api/gta/audio/sa/original.ogg", params={"path": snd})
        assert r.status_code == 409 and "Oodle" in r.text, r.text
        # bibliotheek werkt (weer): zelfde (gecachete) lijst, nu leesbaar en af te spelen
        oodle.available = lambda load=True: True
        oodle.decompress = lambda b, n: zlib.decompress(b[2:])[:n]
        r = c.get("/api/gta/audio/sa/sounds").json()
        assert r["readable"] == 1, r
        o = c.get("/api/gta/audio/sa/original.ogg", params={"path": snd})
        assert o.status_code == 200 and o.content.startswith(b"OggS"), o.text
    finally:
        oodle.decompress, oodle.available = real
    print("OK   geluid met Oodle in de pak: leesbaar zodra Oodle werkt")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gta_"))
    share, tri = make_share(tmp)
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    sa = tri / "GTA San Andreas - The Definitive Edition"

    st = c.get("/api/gta/status").json()
    assert st["error"] is None and set(st["games"]) == {"sa", "vc"}, st
    assert st["games"]["sa"]["reshade"] and st["games"]["sa"]["mods"][0]["name"] == "900-Other_p.pak"

    # ---------------- handling
    h = c.get("/api/gta/handling/sa").json()
    assert not h["needs_upload"] and h["source"]["source"] == "pak" and len(h["cars"]) == 13, h
    assert h["edits"]["factor"] == 0.6 and not h["mod"]["installed"] and h["conflicts"] == []
    v = c.get("/api/gta/handling/vc").json()
    assert v["needs_upload"], v
    assert "Pro (sim)" in json.dumps(c.get("/api/gta/handling-presets").json())
    r = c.post("/api/gta/handling/sa/edits", json={"preset": "pro", "cars": {"INFERNUS": {"maxvel": 186}}})
    assert r.status_code == 200 and r.json()["global"]["traction"] == 0.82, r.text
    plan = c.post("/api/gta/handling/sa/install", json={}).json()
    assert plan["dry_run"] and plan["count"] > 10 and not (sa / "Gameface/Content/Paks/~mods" / H.PAK_NAME).exists()
    r = c.post("/api/gta/handling/sa/install", json={"dry_run": False})
    assert r.status_code == 200, r.text
    pak = sa / "Gameface/Content/Paks/~mods" / H.PAK_NAME
    p = ue4pak.Pak(io.BytesIO(pak.read_bytes()))
    got = {x["id"]: x for x in H.parse(p.read(INNER).decode())}
    assert got["INFERNUS"]["maxvel"] == 186.0 and got["ADMIRAL"]["traction"] == round(0.65 * 0.82, 2)
    bid = r.json()["backup"]
    man = json.loads((share / "Games/ModLab-backups/gta-trilogy" / bid / "manifest.json").read_text())
    assert man["absent"] and not man["files"], man
    # aan/uit
    assert c.post("/api/gta/handling/sa/toggle", json={"enabled": False}).json()["enabled"] is False
    assert (pak.parent / (H.PAK_NAME + ".off")).is_file() and not pak.exists()
    assert c.post("/api/gta/handling/sa/toggle", json={"enabled": True}).json()["enabled"] is True
    # conflict-detectie: een andere mod met handling.cfg
    (pak.parent / "500-Fast_P.pak").write_bytes(ue4pak.write_pak({INNER: CFG.encode()}))
    assert c.get("/api/gta/handling/sa").json()["conflicts"] == ["500-Fast_P.pak"]
    (pak.parent / "500-Fast_P.pak").unlink()
    # back-up terugzetten haalt de mod weer weg (hij stond er toen nog niet)
    rp = c.post("/api/gta/restore", json={"id": bid}).json()
    assert rp["remove"] == [f"GTA San Andreas - The Definitive Edition/Gameface/Content/Paks/~mods/{H.PAK_NAME}"], rp
    assert c.post("/api/gta/restore", json={"id": bid, "dry_run": False}).status_code == 200 and not pak.exists()
    # upload voor VC: te weinig regels geweigerd, goede kopie aanvaard
    assert c.post("/api/gta/handling/vc/upload", files={"file": ("handling.cfg", b"nope", "text/plain")}).status_code == 400
    vc_cfg = "\n".join([VC_ROW.replace("INFERNUS", f"CAR{i}") for i in range(12)])
    r = c.post("/api/gta/handling/vc/upload", files={"file": ("handling.cfg", vc_cfg.encode(), "text/plain")})
    assert r.status_code == 200 and r.json()["cars"] == 12, r.text
    assert not c.get("/api/gta/handling/vc").json()["needs_upload"]

    # ---------------- trainer
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as w:
        w.writestr("menu.asi", b"asi-bytes")
        w.writestr("dxgi.dll", b"asi-loader")
        w.writestr("menu.ini", b"[menu]")
    r = c.post("/api/gta/trainer/upload", files={"file": ("menu.zip", z.getvalue(), "application/zip")})
    assert r.status_code == 200 and r.json()["kind"] == "asi", r.text
    plan = c.post("/api/gta/trainer/install", json={"package": "menu.zip", "games": ["sa"]}).json()
    assert plan["plans"]["sa"]["errors"], "dxgi.dll naast ReShade moet een fout geven"
    r = c.post("/api/gta/trainer/install", json={"package": "menu.zip", "games": ["sa"], "dry_run": False})
    assert r.status_code == 400 and "ReShade" in r.json()["detail"]
    r = c.post("/api/gta/trainer/install", json={"package": "menu.zip", "games": ["sa", "vc"],
                                                 "loader_name": "version.dll", "dry_run": False})
    assert r.status_code == 200, r.text
    win = sa / "Gameface/Binaries/Win64"
    assert (win / "version.dll").read_bytes() == b"asi-loader" and (win / "dxgi.dll").read_bytes() == b"reshade"
    assert (win / "menu.asi").is_file() and (tri / "GTA Vice City - The Definitive Edition/Gameface/Binaries/Win64/menu.asi").is_file()
    st = c.get("/api/gta/trainer/status").json()
    assert st["games"]["sa"]["installed"]["package"] == "menu.zip" and "version.dll" in st["games"]["sa"]["loaders"]
    # aan/uit
    assert c.post("/api/gta/trainer/toggle", json={"game": "sa", "enabled": False}).json()["renamed"] == 2
    assert (win / "menu.asi.off").is_file() and not (win / "menu.asi").exists()
    assert c.post("/api/gta/trainer/toggle", json={"game": "sa", "enabled": True}).json()["renamed"] == 2
    # versiecontrole: exe veranderd
    (win / "SanAndreas.exe").write_bytes(b"MZgame-updated")
    assert c.get("/api/gta/trainer/status").json()["games"]["sa"]["warnings"]
    # vreemd bestand met dezelfde naam: weigeren zonder replace_foreign
    (tri / "GTA Vice City - The Definitive Edition/Gameface/Binaries/Win64/menu.ini").write_text("eigen")
    c.post("/api/gta/trainer/uninstall", json={"game": "vc", "dry_run": False})
    r = c.post("/api/gta/trainer/install", json={"package": "menu.zip", "games": ["vc"], "loader_name": "winmm.dll",
                                                 "dry_run": False})
    assert r.status_code == 409, r.text
    # beschermde bestanden
    r = c.post("/api/gta/trainer/upload", files={"file": ("steam_api64.dll", b"x", "application/octet-stream")})
    plan = c.post("/api/gta/trainer/install", json={"package": "steam_api64.dll", "games": ["sa"]}).json()
    assert plan["plans"]["sa"]["errors"] and (win / "steam_api64.dll").read_bytes() == b"steam"
    # verwijderen
    r = c.post("/api/gta/trainer/uninstall", json={"game": "sa", "dry_run": False})
    assert r.status_code == 200 and not (win / "menu.asi").exists() and not (win / "version.dll").exists(), r.text
    assert (win / "dxgi.dll").read_bytes() == b"reshade"
    # losse trainer-exe naar ModLab-Trainers
    c.post("/api/gta/trainer/upload", files={"file": ("Trainer.exe", b"MZtrainer", "application/octet-stream")})
    r = c.post("/api/gta/trainer/install", json={"package": "Trainer.exe", "games": ["sa"], "dry_run": False})
    assert r.status_code == 200 and (tri / "ModLab-Trainers/Trainer/Trainer.exe").is_file(), r.text
    assert c.get("/api/gta/trainer/status").json()["trilogy"]["package"] == "Trainer.exe"
    assert len(c.get("/api/gta/trainer/cheats").json()["sa"]) > 10
    # ---------------- auto's vervangen
    veh = "Gameface/Content/SanAndreas/Vehicles/"
    carpak = ue4pak.write_pak({veh + "SKR_infernus.uasset": b"new", veh + "SKR_infernus.uexp": b"x" * 50,
                               veh + "SKR_infernus_skel.uasset": b"sk", veh + "SM_infernus_wheel.uasset": b"w"})
    r = c.post("/api/gta/cars/upload", files={"file": ("ferrari.pak", carpak, "application/octet-stream")})
    assert r.status_code == 200 and r.json()["cars"] == ["infernus"] and r.json()["games"] == ["sa"], r.text
    assert c.post("/api/gta/cars/upload", files={"file": ("leeg.pak", ue4pak.write_pak({"a/b.txt": b"x"}),
                                                            "application/octet-stream")}).status_code == 400
    assert c.post("/api/gta/cars/upload", files={"file": ("x.zip", b"x", "application/zip")}).status_code == 400
    plan = c.post("/api/gta/cars/install", json={"package": "ferrari.pak", "game": "vc"}).json()
    assert plan["errors"] == [], plan  # VC laadt ook de SanAndreas-map; zonder basis-pak alleen die controle
    plan = c.post("/api/gta/cars/install", json={"package": "ferrari.pak", "game": "sa"}).json()
    assert plan["dry_run"] and not plan["errors"] and plan["cars"] == ["infernus"], plan
    # onbekende auto in deze game
    bad = ue4pak.write_pak({veh + "SKR_nietbestaand.uasset": b"x"})
    c.post("/api/gta/cars/upload", files={"file": ("bad.pak", bad, "application/octet-stream")})
    p2 = c.post("/api/gta/cars/install", json={"package": "bad.pak", "game": "sa"}).json()
    assert p2["errors"] and "nietbestaand" in p2["errors"][0]["nl"], p2
    assert c.post("/api/gta/cars/install", json={"package": "bad.pak", "game": "sa", "dry_run": False}).status_code == 400
    # een andere mod vervangt ook de infernus -> waarschuwing
    other = sa / "Gameface/Content/Paks/~mods/700-Other-Infernus_P.pak"
    other.write_bytes(ue4pak.write_pak({veh + "SKR_infernus.uasset": b"o"}))
    plan = c.post("/api/gta/cars/install", json={"package": "ferrari.pak", "game": "sa"}).json()
    assert plan["conflicts"] and plan["conflicts"][0]["file"] == other.name, plan
    other.unlink()
    r = c.post("/api/gta/cars/install", json={"package": "ferrari.pak", "game": "sa", "dry_run": False,
                                              "handling": {"infernus": {"real_kmh": 340}}})
    assert r.status_code == 200, r.text
    inst = sa / "Gameface/Content/Paks/~mods/800-ModLab-Car-ferrari_P.pak"
    assert inst.read_bytes() == carpak
    ed = c.get("/api/gta/handling/sa").json()["edits"]["cars"]
    assert ed["INFERNUS"]["maxvel"] == round(340 * 0.6, 1), ed
    st = c.get("/api/gta/cars/status").json()
    assert st["games"]["sa"]["installed"][0]["cars"] == ["infernus"], st
    assert c.post("/api/gta/cars/toggle", json={"game": "sa", "file": inst.name, "enabled": False}).status_code == 200
    assert (inst.parent / (inst.name + ".off")).is_file() and not inst.exists()
    assert c.post("/api/gta/cars/toggle", json={"game": "sa", "file": "900-Other_p.pak", "enabled": False}).status_code == 400
    r = c.post("/api/gta/cars/uninstall", json={"game": "sa", "file": inst.name + ".off", "dry_run": False})
    assert r.status_code == 200 and not (inst.parent / (inst.name + ".off")).exists(), r.text

    # ---------------- modmenu (ReShade-add-on)
    from plugins import gta_menu as MN
    st = c.get("/api/gta/menu/status").json()
    assert st["addon"] and st["games"]["sa"]["reshade"] and not st["games"]["sa"]["installed"], st
    assert c.post("/api/gta/menu/install", json={"games": []}).status_code == 400
    assert c.post("/api/gta/menu/config", json={"key": "F12"}).status_code == 400
    assert c.post("/api/gta/menu/config", json={"key": "F2", "lang": "nl"}).status_code == 400   # F2 = modmenu
    assert c.post("/api/gta/menu/config", json={"key": "F3", "lang": "nl"}).json()["key"] == "F3"
    assert st["games"]["sa"]["cleo"] == {"asi": False, "dylib": False, "bridge": False}, st["games"]["sa"]
    assert st["ide"]["sa"]["cars"] == 2 and st["ide"]["sa"]["error"] is None, st["ide"]
    r = c.post("/api/gta/menu/descriptions/sa", json={"infernus": {"label": "Ferrari F40", "description": "Twin-turbo V8\tmet tab"},
                                                      "../x": {"label": "x"}})
    assert r.status_code == 400
    r = c.post("/api/gta/menu/descriptions/sa", json={"infernus": {"label": "Ferrari F40", "description": "Twin-turbo V8\tmet tab"}})
    assert r.status_code == 200
    plan = c.post("/api/gta/menu/install", json={"games": ["sa"]}).json()
    warns = plan["plans"]["sa"]["warnings"]
    assert plan["dry_run"] and len(warns) == 1 and "CLEO Redux" in warns[0]["nl"] and not (win / MN.ADDON_NAME).exists()
    r = c.post("/api/gta/menu/install", json={"games": ["sa", "vc"], "dry_run": False})
    assert r.status_code == 200, r.text
    assert (win / MN.ADDON_NAME).read_bytes() == MN.ADDON.read_bytes()
    data = (win / MN.DATA_NAME).read_text(encoding="utf-8")
    lines = [l.split("\t") for l in data.splitlines() if not l.startswith("#")]
    assert ["key", "114"] in lines and ["modkey", "113"] in lines and ["game", "GTA San Andreas"] in lines
    assert (win / MN.BRIDGE_DIR / MN.BRIDGE_NAME).read_bytes() == MN.BRIDGE.read_bytes()      # CLEO-brug mee
    assert ["weapon", "24", "348", "Desert Eagle"] in lines and ["weapon", "22", "0", "Pistool"] in lines
    assert ["weather", "8", "Regen (SF)"] in lines
    assert ["cheat", "HESOYAM", "gezondheid, bepantsering en geld", "health, armour and money"] in lines
    cars = {l[1]: l for l in lines if l[0] == "car"}
    assert set(cars) == {"infernus", "admiral"}, cars        # modellen uit de basis-pak van de test
    assert cars["infernus"][2] == "Ferrari F40" and cars["infernus"][3] == "Twin-turbo V8 met tab", cars["infernus"]
    assert all(len(l) == 8 for l in cars.values())
    assert cars["infernus"][6:] == ["411", "car"] and cars["admiral"][6:] == ["445", "car"], cars
    # rhino staat niet in de test-pak: geen spawnknop voor een auto die er niet is
    assert "rhino" not in cars and all(l[4] == "" for l in cars.values())
    vcwin = tri / "GTA Vice City - The Definitive Edition/Gameface/Binaries/Win64"
    assert (vcwin / MN.ADDON_NAME).is_file() and "game\tGTA Vice City" in (vcwin / MN.DATA_NAME).read_text()
    # auto-pak installeren -> gegevens van het menu automatisch bijgewerkt ('vervangen door')
    r = c.post("/api/gta/cars/install", json={"package": "ferrari.pak", "game": "sa", "dry_run": False})
    assert r.status_code == 200, r.text
    assert "800-ModLab-Car-ferrari_P.pak" in (win / MN.DATA_NAME).read_text()
    # spawn-cheat alleen als het model bestaat
    assert MN.build_data("X", "en", 0x70, [("A", "a", "b")], [{"model": "rhino", "spawn": "AIWPRTON"}]).decode().count("AIWPRTON") == 1
    assert c.post("/api/gta/menu/toggle", json={"game": "sa", "enabled": False}).json()["enabled"] is False
    assert (win / (MN.ADDON_NAME + ".off")).is_file() and not (win / MN.ADDON_NAME).exists()
    r = c.post("/api/gta/menu/install", json={"games": ["sa"], "dry_run": False})   # opnieuw installeren zet hem aan
    assert r.status_code == 200 and (win / MN.ADDON_NAME).is_file() and not (win / (MN.ADDON_NAME + ".off")).exists()
    assert c.get("/api/gta/menu/preview/sa").json()["text"].startswith("# ModLab GTA menu")
    r = c.post("/api/gta/menu/uninstall", json={"game": "sa", "dry_run": False})
    assert r.status_code == 200 and not (win / MN.ADDON_NAME).exists() and not (win / MN.DATA_NAME).exists(), r.text
    assert not (win / MN.BRIDGE_DIR / MN.BRIDGE_NAME).exists()
    assert (win / "dxgi.dll").read_bytes() == b"reshade"
    c.post("/api/gta/cars/uninstall", json={"game": "sa", "file": "800-ModLab-Car-ferrari_P.pak", "dry_run": False})

    # ---------------- geluid
    from plugins import gta_audio as AU
    snd = c.get("/api/gta/audio/sa/sounds").json()
    assert snd["total"] == 3 and snd["count"] == 2 and snd["readable"] == 2, snd   # alleen motorgeluid
    assert c.get("/api/gta/audio/sa/sounds?engine=0").json()["count"] == 3
    path = "Gameface/Content/SanAndreas/Audio/SFX/GENRL/PORSCHE_P/S_000.uexp"
    inf = c.get("/api/gta/audio/sa/info", params={"path": path}).json()
    assert inf["rate"] == 18000 and inf["channels"] == 1 and abs(inf["duration"] - 3.0) < 0.01, inf
    o = c.get("/api/gta/audio/sa/original.ogg", params={"path": path})
    assert o.status_code == 200 and o.content.startswith(b"OggS") and o.headers["content-type"] == "audio/ogg"
    assert c.get("/api/gta/audio/sa/info", params={"path": "x/../y.uexp"}).status_code == 404
    # eigen opname (stereo wav, 44,1 kHz) -> mono 18 kHz, geknipt, loop, binnen de grootte
    import io as _io, wave as _wave
    import numpy as np
    buf = _io.BytesIO()
    with _wave.open(buf, "wb") as wv:
        wv.setnchannels(2); wv.setsampwidth(2); wv.setframerate(44100)
        tt = np.arange(44100 * 4) / 44100
        sig = (np.sin(2 * np.pi * 150 * tt) * 12000).astype("<i2")
        wv.writeframes(np.stack([sig, sig], 1).tobytes())
    r = c.post("/api/gta/audio/sa/replace", data={"path": path, "start": "0.5", "end": "2.5", "loop_ms": "40",
                                                   "match": "true"}, files={"file": ("mijn.wav", buf.getvalue(), "audio/wav")})
    assert r.status_code == 200, r.text
    rr = r.json()
    assert rr["bytes"] <= rr["max"] and 1.9 < rr["duration"] < 2.0 and rr["rate"] == 18000, rr
    rep = c.get("/api/gta/audio/sa/replacement.ogg", params={"path": path})
    assert rep.status_code == 200 and AU.ogg_info(rep.content)[:2] == (1, 18000)
    assert c.get("/api/gta/audio/sa/sounds").json()["sounds"][0]["replaced"]
    bad = c.post("/api/gta/audio/sa/replace", data={"path": path}, files={"file": ("x.wav", b"geen audio", "audio/wav")})
    assert bad.status_code == 400
    assert c.post("/api/gta/audio/sa/replace", data={"path": path, "loop_ms": "900"},
                  files={"file": ("mijn.wav", buf.getvalue(), "audio/wav")}).status_code == 400
    # installeren: pak met alleen de vervangen .uexp, zelfde grootte als het origineel, duur bijgewerkt
    plan = c.post("/api/gta/audio/sa/install", json={}).json()
    assert plan["dry_run"] and plan["count"] == 1 and plan["sounds"] == [path]
    r = c.post("/api/gta/audio/sa/install", json={"dry_run": False})
    assert r.status_code == 200, r.text
    apak = sa / "Gameface/Content/Paks/~mods" / AU.PAK_NAME
    pp = ue4pak.Pak(io.BytesIO(apak.read_bytes()))
    new = pp.read(path)
    orig = ue4pak.Pak(io.BytesIO((sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak").read_bytes())).read(path)
    assert len(new) == len(orig) and new != orig and list(pp.entries) == [path.lower()]
    w = AU.parse_wave(new)
    assert w["rate"] == 18000 and 1.9 < w["duration"] < 2.0 and new[:w["duration_at"]] == orig[:w["duration_at"]]
    assert c.post("/api/gta/audio/sa/toggle", json={"enabled": False}).json()["enabled"] is False
    assert (apak.parent / (AU.PAK_NAME + ".off")).is_file()
    # origineel terug + opnieuw installeren -> mod weg
    assert c.post("/api/gta/audio/sa/restore", json={"path": path}).json()["removed"]
    r = c.post("/api/gta/audio/sa/install", json={"dry_run": False}).json()
    assert r["removed"] and not apak.exists() and not (apak.parent / (AU.PAK_NAME + ".off")).exists(), r
    # te lang voor de beschikbare ruimte -> duidelijke fout
    long = _io.BytesIO()
    with _wave.open(long, "wb") as wv:
        wv.setnchannels(1); wv.setsampwidth(2); wv.setframerate(44100)
        wv.writeframes((np.random.default_rng(1).standard_normal(44100 * 60) * 8000).astype("<i2").tobytes())
    r = c.post("/api/gta/audio/sa/replace", data={"path": "Gameface/Content/SanAndreas/Audio/SFX/GENRL/PORSCHE_P/S_002.uexp",
                                                   "match": "false"}, files={"file": ("ruis.wav", long.getvalue(), "audio/wav")})
    assert r.status_code == 400 and "korter" in r.json()["detail"], r.text

    # ---------------- autolijst
    cl0 = c.get("/api/gta/carlist/sa").json()
    cars = {x["model"]: x for x in cl0["cars"]}
    assert set(cars) == {"infernus", "admiral"} and "GENRL/PORSCHE_P" in cl0["banks"], cl0
    assert cars["admiral"]["model_status"] == "stock" and cars["admiral"]["audio_status"] == "unknown"
    assert cars["infernus"]["label"] == "Ferrari F40"            # gedeeld met het modmenu
    assert cars["infernus"]["handling_status"] == "car" and cars["admiral"]["handling_status"] == "level"
    assert c.post("/api/gta/carlist/sa", json={"Infernus!": {}}).status_code == 400
    assert c.post("/api/gta/carlist/sa", json={"admiral": {"audio_bank": "x;rm"}}).status_code == 400
    r = c.post("/api/gta/carlist/sa", json={"infernus": {"real": "Lamborghini Diablo", "audio_bank": "GENRL/PORSCHE_P"},
                                            "admiral": {"audio_bank": "GENRL/PORSCHE_P"}})
    assert r.status_code == 200
    import json as _json
    desc = _json.loads((Path(os.environ["MODLAB_DATA"]) / "gta/car-descriptions.json").read_text())["sa"]["infernus"]
    assert desc["label"] == "Ferrari F40" and desc["description"].startswith("Twin-turbo") and desc["real"] == "Lamborghini Diablo"
    # geluid in de bank vervangen, auto-pak erbij -> statussen
    r = c.post("/api/gta/audio/sa/replace", data={"path": path, "end": "1.5"}, files={"file": ("mijn.wav", buf.getvalue(), "audio/wav")})
    assert r.status_code == 200, r.text
    cars = {x["model"]: x for x in c.get("/api/gta/carlist/sa").json()["cars"]}
    assert cars["infernus"]["audio_status"] == "ready" and cars["infernus"]["audio_replaced"] == 1
    assert c.post("/api/gta/audio/sa/install", json={"dry_run": False}).status_code == 200
    assert c.post("/api/gta/cars/install", json={"package": "ferrari.pak", "game": "sa", "dry_run": False}).status_code == 200
    other = sa / "Gameface/Content/Paks/~mods/700-Other-Infernus_P.pak"
    other.write_bytes(ue4pak.write_pak({veh + "SKR_infernus.uasset": b"o"}))
    cl1 = c.get("/api/gta/carlist/sa").json()
    cars = {x["model"]: x for x in cl1["cars"]}
    assert cars["infernus"]["audio_status"] == "modlab" and cars["infernus"]["real"] == "Lamborghini Diablo"
    assert cars["infernus"]["model_status"] == "modlab" and cars["infernus"]["conflict"], cars["infernus"]
    assert cars["admiral"]["model_status"] == "stock" and cars["admiral"]["audio_status"] == "modlab"
    other.unlink()
    c.post("/api/gta/cars/uninstall", json={"game": "sa", "file": "800-ModLab-Car-ferrari_P.pak", "dry_run": False})
    c.post("/api/gta/audio/sa/restore", json={"path": path})
    c.post("/api/gta/audio/sa/install", json={"dry_run": False})
    assert c.post("/api/gta/carlist/sa", json={"admiral": {"audio_bank": ""}}).status_code == 200
    assert {x["model"]: x for x in c.get("/api/gta/carlist/sa").json()["cars"]}["admiral"]["audio_status"] == "unknown"

    # ---------------- benodigdheden (ReShade add-on-build, ASI-loader): download nagebootst
    from plugins import gta_prereq as PQ
    def zipped(name, data, prefix=b""):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr(zipfile.ZipInfo(name), data)   # fixed timestamp: the checksum must not depend on the clock
        return prefix + b.getvalue()
    fetched = []
    def fake_fetch(url):
        fetched.append(url)
        if "reshade.me" in url:
            return zipped("ReShade64.dll", b"MZreshade-addon", prefix=b"MZsetup-stub" * 100)   # setup-exe met zip erin
        if "CLEO-Redux" in url:
            return CLEO_ZIP
        return zipped("x64/dinput8.dll", b"MZasiloader")
    cz = io.BytesIO()
    with zipfile.ZipFile(cz, "w") as z:
        z.writestr("cleo_redux64.asi", b"MZcleo")
        for member, _ in PQ.ITEMS["cleo"]["files"][1:]:
            z.writestr(member, b"MZplugin-" + member.encode())
    CLEO_ZIP = cz.getvalue()
    # vaste controlesommen/groottes van de echte downloads vervangen door die van de nagebootste bestanden
    for k in ("reshade", "asi"):
        blob = fake_fetch(PQ.ITEMS[k]["url"])
        PQ.ITEMS[k]["size"] = len(blob)
        if PQ.ITEMS[k].get("sha256"):
            PQ.ITEMS[k]["sha256"] = hashlib.sha256(blob).hexdigest()
    fetched.clear()
    modlab.C.gta_prereq_fetch = lambda url: b"MZtampered" * 10
    r = c.post("/api/gta/prereq/install", json={"item": "reshade", "games": ["sa"], "dry_run": False})
    assert r.status_code >= 400 and "verwachte" in r.text, r.text      # download met andere grootte geweigerd
    modlab.C.gta_prereq_fetch = fake_fetch
    st = c.get("/api/gta/prereq/status").json()
    assert st["games"]["sa"]["reshade"] == "limited" and st["games"]["vc"]["reshade"] == "unknown", st["games"]
    assert st["items"]["reshade"]["url"].startswith("https://reshade.me/") and not st["items"]["reshade"]["downloaded"]
    plan = c.post("/api/gta/prereq/install", json={"item": "reshade", "games": ["sa"]}).json()
    assert plan["dry_run"] and plan["source"]["file"] == "ReShade_Setup_6.8.0_Addon.exe" and not fetched
    assert c.post("/api/gta/prereq/install", json={"item": "nope", "games": ["sa"]}).status_code == 400
    r = c.post("/api/gta/prereq/install", json={"item": "reshade", "games": ["sa"], "dry_run": False})
    assert r.status_code == 200, r.text
    assert (win / "dxgi.dll").read_bytes() == b"MZreshade-addon" and (win / "ReShade.ini").read_text() == "[GENERAL]"
    assert c.get("/api/gta/prereq/status").json()["games"]["sa"]["reshade"] == "full"
    man = json.loads((share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").read_text())
    assert any(x["rel"].endswith("Win64/dxgi.dll") for x in man["files"]), "oude ReShade in de back-up"
    r = c.post("/api/gta/prereq/install", json={"item": "asi", "games": ["sa"], "target": "winmm.dll", "dry_run": False})
    assert r.status_code == 200 and (win / "winmm.dll").read_bytes() == b"MZasiloader", r.text
    assert c.post("/api/gta/prereq/install", json={"item": "asi", "games": ["sa"], "target": "dxgi.dll"}).status_code == 400
    st = c.get("/api/gta/prereq/status").json()["games"]["sa"]
    assert st["asi_loader"] == ["winmm.dll"] and st["asi_modlab"]
    try:
        PQ.extract_member(zipped("a.txt", b"x"), "ReShade64.dll")
        raise AssertionError("ontbrekende dll moet een fout geven")
    except Exception as e:
        assert "niet gevonden" in str(getattr(e, "detail", e))
    # CLEO Redux: meerdere bestanden uit één zip, met sha256-controle
    real_sha = PQ.ITEMS["cleo"]["sha256"]
    plan = c.post("/api/gta/prereq/install", json={"item": "cleo", "games": ["sa"]}).json()
    assert plan["dry_run"] and plan["plans"]["sa"]["warnings"] == [], plan     # winmm.dll staat er nog
    assert c.post("/api/gta/prereq/install", json={"item": "cleo", "games": ["sa"], "dry_run": False}).status_code == 502
    PQ.ITEMS["cleo"]["sha256"] = hashlib.sha256(CLEO_ZIP).hexdigest()
    r = c.post("/api/gta/prereq/install", json={"item": "cleo", "games": ["sa"], "dry_run": False})
    assert r.status_code == 200, r.text
    assert (win / "cleo_redux64.asi").read_bytes() == b"MZcleo"
    assert (win / "CLEO/CLEO_PLUGINS/dylib64.cleo").read_bytes().startswith(b"MZplugin-")
    assert c.get("/api/gta/prereq/status").json()["games"]["sa"]["cleo"] is True
    assert c.get("/api/gta/menu/status").json()["games"]["sa"]["cleo"]["dylib"] is True
    PQ.ITEMS["cleo"]["sha256"] = real_sha
    (win / "winmm.dll").unlink()

    # ---------------- gedeelde map: controle en zoeken (startpagina)
    h = c.get("/api/source/health").json()
    assert h["configured"] and h["ok"] and h["gta"]["ok"] and len(h["gta"]["games"]) == 2, h
    # mod-lader van FH6: ontbreekt in de nep-game, daarna wel aanwezig
    ref, fh6_dir = c.get("/api/source").json()["local_path"], share / "Games/Forza Horizon 6"
    assert h["fh6"]["loader"] is None, h["fh6"]
    c.post("/api/source", json={"mode": "local", "local_path": str(fh6_dir)})
    f = c.get("/api/source/health").json()["fh6"]
    assert f["ok"] and f["loader"] == {"dll": False, "manifest": False}, f
    for name in ("wevtapi.dll", "zipmanifest.user.xml"):
        (fh6_dir / name).write_bytes(b"x")
    assert c.get("/api/source/health").json()["fh6"]["loader"] == {"dll": True, "manifest": True}
    c.post("/api/source", json={"mode": "local", "local_path": ref})
    d = c.post("/api/source/detect").json()
    assert d["gta"] == ["Games/GTA - The Trilogy - DE"] and d["fh6"] == ["Games/Forza Horizon 6"], d
    assert "srcPanel" in c.get("/").text and c.get("/source-setup.js").status_code == 200

    for page in ("/gta.html", "/gta-handling.html", "/gta-trainer.html", "/gta-cars.html", "/gta-menu.html", "/gta-audio.html", "/gta-carlist.html"):
        assert c.get(page).status_code == 200
    assert c.get("/api/gta/backups").json()["backups"]
    print("OK   app: status, handling (pak, niveaus, aan/uit, conflict, herstel, upload), trainer, auto's vervangen, modmenu, geluid, autolijst, benodigdheden, gedeelde map")


if __name__ == "__main__":
    test_pak()
    test_pak_oodle()
    test_parse_apply()
    test_package()
    test_audio_oodle()
    test_app()
    print("alles OK")
