"""New explosions for the three games (plugins/gta_explosions.py, plugins/ue4fx.py): build, install, remove, restore, refuse.

    python tests/test_gta_explosions.py

Works on a local fake share. Its particle systems, materials and texture are generated here with the layout that the
recipe expects: no game files."""
import contextlib
import io
import os
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_explosions as E  # noqa: E402
from plugins import gta_trilogy as T  # noqa: E402
from plugins import ue4fx, ue4pak, ue4pkg, ue4tex  # noqa: E402

TRILOGY = "Games/GTA - The Trilogy - DE"


def package(path, objects):
    """Cooked package with these objects: [(class, name)]; the data follows later because it needs the names."""
    p = object.__new__(ue4pkg.Package)
    p._versions = struct.pack("<4i", -7, 0, 0, 0)
    p._folder, p.flags, p.guid = "None", 0x80000000, bytes(16)
    p._generations, p._engine = [(1, 1)], [(bytes(10), ""), (bytes(10), "")]
    p._compression = p._source = p._world = bytes(4)
    p._chunks, p._after, p._registry, p._raw_depends = [], b"", bytes(4), bytes(4)
    p._pc, p._uexp_tail = 0, b"\xc1\x83\x2a\x9e"
    p.names, p._hash, p.imports, p.exports = [], [], [], []
    p.name("/Game/" + path)
    engine = p.import_index("/Script/CoreUObject", "Package", "/Script/Engine")
    for cls, name, number in objects:
        p.exports.append({"class": p.import_index("/Script/CoreUObject", "Class", cls, engine), "super": 0, "template": 0,
                          "outer": 0, "name": p.name(name, number), "flags": 0xb, "forced": (0, 0, 0), "guid": bytes(16),
                          "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []], "first": 0, "counts": (0, 0, 0, 0),
                          "data": b""})
    return p


def loader(p):
    """An Effect around a package that is already open."""
    fx = object.__new__(ue4fx.Effect)
    ue4fx.Props.__init__(fx, p)
    return fx


def effect(name, classes, emitters, system):
    """Particle system with modules at the numbers in `classes`. emitters: {emitter: (LOD level, spawn module, switched on)}."""
    size = max([*classes, system, *(x for v in emitters.values() for x in v[:2])])
    kinds = {i: "ParticleModuleLODPlaceholder" for i in range(1, size + 1)} | classes | {system: "ParticleSystem"}
    for level, spawn, _on in emitters.values():
        kinds |= {level: "ParticleLODLevel", spawn: "ParticleModuleSpawn"}
    p = package(E.EFFECTS + name, [(kinds[i], name if i == system else kinds[i], 0 if i == system else i + 1) for i in range(1, size + 1)])
    w = ue4fx.Props(p)
    none = w.name("None") + bytes(4)
    data = {i: none for i in kinds}
    for i, kind in kinds.items():
        if kind == "ParticleModuleSpawn":
            burst = w.int("Count", 8) + w.int("CountLow", -1) + w.float("Time", 0) + w.name("None")
            data[i] = w.structs("BurstList", "ParticleBurst", [burst]) + w.fixed("BurstScale", 1) + none
        elif kind == "ParticleModuleRequired":
            data[i] = (w.object("Material", 0) + w.object("CutoutTexture", 0) + w.name("None") + struct.pack("<3i", 0, 1, 1) + bytes(8))
    for emitter, (level, spawn, on) in emitters.items():
        data[emitter] = w.objects("LODLevels", [level]) + none
        data[level] = (w.object("SpawnModule", spawn) + (b"" if on else w.bool("bEnabled", False))
                       + w.int("PeakActiveParticles", 8) + none)
    data[system] = w.objects("Emitters", list(emitters)) + none
    fx = loader(p)
    for i, d in data.items():
        p.exports[i - 1]["data"] = d
        fx.preload(i)
    return p.write()


def material(name):
    p = package(E.MATERIALS + name, [("MaterialInstanceConstant", name, 0)])
    w = ue4fx.Props(p)
    old = p.import_asset("/Game/Common/Textures/Effects/T_old", "Texture2D")
    head = lambda n: w.name(n) + b"\x02" + struct.pack("<i", -1)      # noqa: E731
    p.exports[0]["data"] = (
        w.structs("ScalarParameterValues", "ScalarParameterValue", [head("ColorMult") + struct.pack("<f", 9) + bytes(16)])
        + w.structs("VectorParameterValues", "VectorParameterValue", [head("EmissiveMult") + struct.pack("<4f", 1, 1, 1, 1) + bytes(16)])
        + w.structs("TextureParameterValues", "TextureParameterValue", [head("BaseColor") + struct.pack("<i", old) + bytes(16)])
        + w.name("None") + bytes(4))
    p.exports[0]["deps"][1] = [old]
    return p.write()


def template():
    """The texture whose header is used: 128 x 128 with the larger sizes in the .ubulk."""
    with contextlib.redirect_stdout(io.StringIO()):
        from test_gta_map import cooked_texture
    p = package(E.SHEET, [("Texture2D", E.SHEET.rsplit("/", 1)[1], 0)])
    none = ue4fx.Props(p).name("None")
    im = Image.new("RGBA", (128, 128), (200, 90, 20, 255))
    for size in (0, None):          # the second time with the real size of the header
        if size is None:
            size = len(p.write()[0])
        uexp, ubulk = cooked_texture(im, "PF_DXT5", inline_max=64, uasset_size=size)
        # the generated texture starts with filler: put a real end of the properties in its place
        p.exports[0]["data"] = none + uexp[8:-4]
    return (*p.write(), ubulk)


def make_share(tmp):
    share, files = Path(tmp) / "share", {}

    def add(path, parts):
        files.update({f"{E.CONTENT}{path}.{ext}": d for ext, d in zip(("uasset", "uexp", "ubulk"), parts)})

    car = {106: (110, 89, True), 108: (111, 91, True)}
    add(E.EFFECTS + "FX_splode_car", effect("FX_splode_car", E.CAR, car, 109))
    for name in E.DEBRIS:
        road = name == "FX_debris_road"
        emitters = {47: (50, 39, True), 48: (51, 52, True), 49: (53, 54, False)} if road else {1: (2, 3, True), 4: (5, 6, False)}
        add(E.EFFECTS + name, effect(name, E.ROAD if road else {}, emitters, 60 if road else 7))
    for name in ("MI_explosion_molotov_fireball6", "MI_tank_fire_smoke", "MI_carExhaust_distortion"):
        add(E.MATERIALS + name, material(name))
    add(E.SHEET, template())
    for game in T.GAMES.values():
        d = share / TRILOGY / game["dir"]
        (d / T.WIN64).mkdir(parents=True)
        (d / T.WIN64 / game["exe"]).write_bytes(b"MZ")
        (d / T.MODS).mkdir(parents=True)
        (d / T.BASE_PAK).write_bytes(ue4pak.write_pak(files))
    return share


def pak_files(p):
    with p.open("rb") as h:
        pak = ue4pak.Pak(h, p.stat().st_size)
        return {e.path: pak.read(e.path) for e in pak.entries.values()}


def test_assets():
    for name in E.SHEETS.values():
        with Image.open(E.ASSETS / name) as im:
            assert im.size == (4096, 4096) and im.mode == ("RGB" if name.startswith("fire") else "RGBA"), name
            if im.mode == "RGBA":
                alpha = np.asarray(im)[..., 3]
                edges = np.concatenate([alpha[::512].ravel(), alpha[511::512].ravel(), alpha[:, ::512].ravel(), alpha[:, 511::512].ravel()])
                assert edges.max() < 24, f"{name}: a picture touches the edge of its square"
    with Image.open(E.ASSETS / "preview.jpg") as im:
        assert im.width / im.height == 1600 / 450
    print("OK   the pictures are there, with empty edges between them")


def test_install(c, share, k):
    url, mods = "/api/gta/explosions/" + k, share / TRILOGY / T.GAMES[k]["dir"] / T.MODS
    target = mods / E.PAK_NAME
    assert c.get(url).json() == {"game": T.GAMES[k]["name"], "pak": E.PAK_NAME, "installed": False}
    plan = c.post(url + "/install", json={}).json()
    assert plan["dry_run"] and not list(mods.iterdir()), plan
    r = c.post(url + "/install", json={"dry_run": False})
    assert r.status_code == 200 and r.json()["backup"], r.text
    assert c.get(url).json()["installed"]
    check_pak(pak_files(target))
    gone = c.post(url + "/install", json={"remove": True, "dry_run": False}).json()
    assert gone["backup"] and not target.exists() and not c.get(url).json()["installed"]
    assert c.post("/api/gta/restore", json={"id": gone["backup"], "dry_run": False}).status_code == 200
    assert target.exists(), "the backup holds the pak"
    assert c.post(url + "/install", json={"remove": True, "dry_run": False}).status_code == 200
    assert c.post(url + "/install", json={"remove": True}).status_code == 404
    assert c.get(url + "/preview.jpg").headers["content-type"] == "image/jpeg"
    print(f"OK   install, remove and restore in {T.GAMES[k]['name']}")


def check_pak(files):
    """Every package reads back, refers only to what exists and loads what it refers to first."""
    names = {p[len(E.CONTENT):-7] for p in files if p.endswith(".uasset")}
    assert names == ({E.EFFECTS + n for n in (*E.SIZES, *E.DEBRIS)}
                     | {f"{E.OWN}{kind}" for n in (*E.SHEETS, "Shock") for kind in (f"MI_ML_{n}", f"T_ML_{n}_BC")}), names
    for path in names:
        uasset, uexp = files[f"{E.CONTENT}{path}.uasset"], files[f"{E.CONTENT}{path}.uexp"]
        p = ue4pkg.Package(uasset, uexp)
        assert p.write() == (uasset, uexp) and "/Game/" + path in p.names, path
        assert [ue4pkg.name_hashes(n) for n in p.names] == p._hash, path
        own = {p.text(m[5:7]) for m in p.imports if p.text(m[5:7]).startswith("/Game/" + E.OWN)}
        assert all(o[6:] in names for o in own), own
        if "/T_ML_" in path:
            ubulk = files[f"{E.CONTENT}{path}.ubulk"]
            info = ue4tex.parse(uexp, len(ubulk))
            side = 512 if "Shock" in path else 4096
            assert (info["width"], info["height"]) == (side, side) and b"NeverStream\0" in uasset, path
            continue
        ids = [(e["outer"], e["name"]) for e in p.exports]
        assert len(set(ids)) == len(ids), path
        for i, e in enumerate(p.exports, 1) if "/FX_" in path else ():
            before = e["deps"][1]
            loader(p).preload(i)
            assert e["deps"][1] == before and all(-len(p.imports) <= r <= len(p.exports) for r in before), (path, i)

    def effect_of(name):
        return ue4fx.Effect(files[f"{E.CONTENT}{E.EFFECTS}{name}.uasset"], files[f"{E.CONTENT}{E.EFFECTS}{name}.uexp"])

    def bursts(fx, system):
        levels = [fx.references(e, "LODLevels")[0] for e in fx.references(system, "Emitters")]
        return [fx.burst_count(fx.reference(x, "SpawnModule")) for x in levels]

    assert bursts(effect_of("FX_splode_car"), 109) == [1, 1, 1, 1, 1, 1, 187, 33, 1]
    assert bursts(effect_of("FX_splode_small"), 109) == [1, 1, 1, 1, 1, 1, 85, 15, 1]
    assert bursts(effect_of("FX_debris_road"), 60) == [24, 12, 8], "switched off stays as it was"
    assert bursts(effect_of("FX_debris_mud"), 7) == [12, 8]
    smoke = files[f"{E.CONTENT}{E.OWN}T_ML_Smoke_BC.uexp"], files[f"{E.CONTENT}{E.OWN}T_ML_Smoke_BC.ubulk"]
    shown = np.asarray(ue4tex.decode(smoke[0], ue4tex.parse(smoke[0], len(smoke[1])), smoke[1], 2), float)
    with Image.open(E.ASSETS / "smoke.webp") as im:
        want = np.asarray(im.resize((1024, 1024), Image.LANCZOS), float)
    assert abs(shown[..., 3] - want[..., 3]).mean() < 3, "the smoke in the pak is the smoke of ModLab"


def test_refused(c, share):
    """Nothing is written while the game runs, or when the game has other explosions than the recipe expects."""
    game = share / TRILOGY / T.GAMES["sa"]["dir"]
    mods, url = game / T.MODS, "/api/gta/explosions/sa/install"
    old = T.G.locked
    T.G.locked = lambda f, p: True
    try:
        r = c.post(url, json={"dry_run": False})
    finally:
        T.G.locked = old
    assert r.status_code == 409 and not list(mods.iterdir()), r.text
    base = game / T.BASE_PAK
    good = pak_files(base)
    car = E.CONTENT + E.EFFECTS + "FX_splode_car"
    other = dict(zip((car + ".uasset", car + ".uexp"),
                     effect("FX_splode_car", E.CAR | {78: "ParticleModuleRotation"}, {106: (110, 89, True)}, 109)))
    for files in (good | other, {k: v for k, v in good.items() if k != car + ".uexp"},
                  good | {E.CONTENT + E.SHEET + ".uexp": b"\0" * 200}):
        base.write_bytes(ue4pak.write_pak(files))
        r = c.post(url, json={"dry_run": False})
        assert r.status_code == 409 and "ontploffingen" in r.json()["detail"] and not list(mods.iterdir()), r.text
    assert c.get("/api/gta/explosions/gta5").status_code == 400
    assert c.post("/api/gta/explosions/gta5/install", json={}).status_code == 400
    print("OK   refused while the game runs or when its explosions are different")


if __name__ == "__main__":
    test_assets()
    with tempfile.TemporaryDirectory() as tmp:
        share = make_share(tmp)
        os.environ.update(MODLAB_DATA=str(Path(tmp) / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                          MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
        from fastapi.testclient import TestClient
        import app as modlab
        client = TestClient(modlab.app)
        for key in T.GAMES:
            test_install(client, share, key)
        test_refused(client, share)
