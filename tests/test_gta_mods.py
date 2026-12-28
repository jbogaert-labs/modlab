"""More mods for San Andreas (plugins/gta_mods.py): paks, install, on/off, update, remove, refuse. No game files, no internet.

    python tests/test_gta_mods.py"""
import json
import os
import re
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_mods as M  # noqa: E402
from plugins import gta_people, ue4fx, ue4pak, ue4pkg, ue4tex  # noqa: E402
import scenery_files  # noqa: E402
import test_gta_looks as looks  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_explosions import package  # noqa: E402
from test_gta_map import cooked_texture  # noqa: E402
from test_gta_roads import nodes  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402

SHOE = (40, 12, 9, 200)


def texture(path, size, colour, fmt="PF_DXT5"):
    """A generated texture with its larger sizes in the .ubulk."""
    p = package(path, [("Texture2D", path.rsplit("/", 1)[1], 0)])
    none, im = ue4fx.Props(p).name("None"), Image.new("RGBA", (size, size), colour)
    for head in (0, None):          # the second time with the real size of the header
        uexp, ubulk = cooked_texture(im, fmt, inline_max=64, uasset_size=len(p.write()[0]) if head is None else 0)
        p.exports[0]["data"] = none + uexp[8:-4]
    return (*p.write(), ubulk)


def material(path, scalars):
    p = package(path, [("MaterialInstanceConstant", path.rsplit("/", 1)[1], 0)])
    w, old = ue4fx.Props(p), p.import_asset("/Game/Common/Textures/T_old", "Texture2D")
    head = lambda n: w.name(n) + b"\x02" + struct.pack("<i", -1)      # noqa: E731
    p.exports[0]["data"] = (
        w.structs("ScalarParameterValues", "ScalarParameterValue", [head(n) + struct.pack("<f", v) + bytes(16) for n, v in scalars.items()])
        + w.structs("TextureParameterValues", "TextureParameterValue", [head("BaseColor") + struct.pack("<i", old) + bytes(16)])
        + w.name("None") + bytes(4))
    p.exports[0]["deps"][1] = [old]
    return p.write()


def effect(name, parts):
    """Particle system with two emitters, one of them switched off; both have the same modules. parts(w): [(class, data)]."""
    kinds = [c for c, _ in parts(ue4fx.Props(package("x", [])))]
    one = ["ParticleLODLevel", "ParticleModuleRequired", *kinds]
    p = package(M.EFFECTS + "Cascade/" + name, [*((c, c, i + 1) for i, c in enumerate(one * 2)), ("ParticleSystem", name, 0)])
    w = ue4fx.Props(p)
    none, off = w.name("None") + bytes(4), w.bool("bEnabled", False)
    for at in (0, len(one)):
        extra = off if at else b""
        level = extra + w.object("RequiredModule", at + 2) + w.objects("Modules", list(range(at + 3, at + 1 + len(one))))
        for i, data in enumerate((level, extra, *(d for _, d in parts(w)))):
            p.exports[at + i]["data"] = data + none
    p.exports[-1]["data"] = none
    return p.write()


def lifetime(low, high):
    return lambda w: ("ParticleModuleLifetime", w.between("Lifetime", low, high))


EFFECTS = {
    "smoke": (M.SMOKE[0], lambda w: [("GTAPerParticleSpawn", w.int("SpawnCount", 10)), lifetime(0.25, 1.0)(w)]),
    "spray": (M.SPRAY[0], lambda w: [("ParticleModuleSizeScale", w.over_life("SizeScale", [[1, 1, 1], [3, 3, 3], [5, 5, 5]])), lifetime(0.25, 0.5)(w)]),
    "flash": (M.FLASH[0], lambda w: [("ParticleModuleLifetime", w.fixed("Lifetime", 0.05)), ("ParticleModuleColor", b""),
                                     ("ParticleModuleLifetime", w.fixed("Lifetime", 0.05))]),
}


def game_files():
    parts = {M.HOLES["BC"]: texture(M.HOLES["BC"], 128, (90, 80, 70, 255)), M.HOLES["N"]: texture(M.HOLES["N"], 128, (128, 128, 255, 255)),
             M.HOLE: material(M.HOLE, {"MaxOffset": 12.0}), M.POOL: material(M.POOL, {"Roughness": 0.1, "Specular": 0.9}),
             M.TXD + "T_bloodpool_64_BC": texture(M.TXD + "T_bloodpool_64_BC", 128, (150, 0, 0, 255)),
             M.TXD + "T_bloodpool_64_N": texture(M.TXD + "T_bloodpool_64_N", 128, (128, 128, 255, 255)),
             M.TXD + "T_bloodshoe_BC": texture(M.TXD + "T_bloodshoe_BC", 128, SHOE)}
    parts |= scenery_files.game_files() | looks.game_files()
    parts |= {f"{M.EFFECTS}Cascade/{name}": effect(name, modules) for name, modules in EFFECTS.values()}
    return nodes() | {path: data for p, files in parts.items() for path, data in M.packed(p, files).items()}


def pak_of(path):
    with path.open("rb") as h:
        pak = ue4pak.Pak(h, path.stat().st_size)
        return {e.path: pak.read(e.path) for e in pak.entries.values()}


def middle(files, path):
    uexp, ubulk = files[f"{M.CONTENT}{path}.uexp"], files.get(f"{M.CONTENT}{path}.ubulk")
    im = ue4tex.decode(uexp, ue4tex.parse(uexp, len(ubulk or b"")), ubulk)
    return im.size, im.getpixel((im.width // 2, im.height // 2))


def test_scripts():
    """Every mod has its files, the image holds them, and the scripts say what the page says."""
    docker = (ROOT / "Dockerfile").read_text()
    assert all(f"COPY {d}/ " in docker for d in ("vendor/gta-mods", "addons/gta-mods/cleo", "assets/gta-mods"))
    for mod, about in M.MODS.items():
        assert not M.script_of(mod) or (M.SCRIPTS / f"modlab-gta-{mod}.js").is_file(), mod
        assert "dll" not in about or (M.DLLS / about["dll"]).read_bytes()[:2] == b"MZ", mod
    assert {p.stem for p in M.SCRIPTS.glob("*.js")} == {f"modlab-gta-{m}" for m in M.MODS if M.script_of(m)}
    page = (ROOT / "ui/gta-mods.html").read_text()
    assert all(f"n_{m}:" in page and f"d_{m}:" in page and f"h_{m}:" in page for m in M.MODS)
    print("OK   every mod has its files and its text")


def test_paks(files):
    cracks = files["impact"]
    assert len(cracks) >= 6 * 6 and all(p.startswith(M.CONTENT + M.OWN) for p in cracks), sorted(cracks)
    for n in M.CRACKS:
        m = gta_people.Material(*(cracks[f"{M.CONTENT}{M.OWN}MI_ModLab_Crack{n}.{e}"] for e in ("uasset", "uexp")))
        assert m.scalar("MaxOffset", 0) == 100000 and m.texture("BaseColor") == f"/Game/{M.OWN}T_ModLab_Crack{n}_BC", n
        assert m.texture("Normal") == f"/Game/{M.OWN}T_ModLab_Crack{n}_N"
        for kind in ("BC", "N"):
            uasset = cracks[f"{M.CONTENT}{M.OWN}T_ModLab_Crack{n}_{kind}.uasset"]
            assert re.search(rb"T_ModLab_Crack" + n.encode(), uasset) and b"BulletHole" not in uasset
            assert middle(cracks, f"{M.OWN}T_ModLab_Crack{n}_{kind}")[0] == (512, 512)
    blood = files["blood"]
    assert {p.rsplit("/", 1)[1].split(".")[0] for p in blood} == {"T_bloodpool_64_BC", "T_bloodpool_64_N", "T_bloodshoe_BC", "MI_bloodpool_64"}
    size, (r, g, b, a) = middle(blood, M.TXD + "T_bloodpool_64_BC")
    assert size[0] == Image.open(M.ASSETS / "pool_BC.png").width and 30 < r < 90 and g < 15 and b < 15 and a > 200, (size, r, g, b, a)
    size, (r, g, b, a) = middle(blood, M.TXD + "T_bloodshoe_BC")
    assert size == (128, 128) and 40 <= r <= 54 and g < 15 and abs(a - SHOE[3]) < 4, (r, g, b, a)
    m = gta_people.Material(*(blood[f"{M.CONTENT}{M.POOL}.{e}"] for e in ("uasset", "uexp")))
    assert abs(m.scalar("Roughness", 0) - 0.4) < 1e-6 and abs(m.scalar("Specular", 0) - 0.18) < 1e-6
    assert ue4pkg.Package(blood[f"{M.CONTENT}{M.POOL}.uasset"], blood[f"{M.CONTENT}{M.POOL}.uexp"])
    print("OK   cracks and blood are made from the files of the game")


def test_effects(files):
    old = game_files()
    for mod, want in (("smoke", {3: [25], 4: [.4, 1.4]}), ("spray", {3: [1, 2, 3], 4: [.1, .18]}), ("flash", {3: [.11], 5: [.11]})):
        path = f"{M.CONTENT}{M.EFFECTS}Cascade/{EFFECTS[mod][0]}"
        now, was = (ue4fx.Effect(d[path + ".uasset"], d[path + ".uexp"]) for d in (files[mod], old))
        assert set(files[mod]) == {path + ".uasset", path + ".uexp"} and files[mod][path + ".uasset"] == old[path + ".uasset"], mod
        for i in range(1, len(now.package.exports) + 1):
            data = now.package.exports[i - 1]["data"]
            if i not in want:
                assert data == was.package.exports[i - 1]["data"], (mod, i)     # what is switched off stays as it is
                continue
            key = "SpawnCount" if (mod, i) == ("smoke", 3) else "SizeScale" if (mod, i) == ("spray", 3) else "Lifetime"
            seen = {round(struct.unpack_from(form, data, at)[0], 4) for form, at in M.numbers(now, i, key)}
            assert seen == set(want[i]), (mod, i, seen)
    print("OK   smoke, spray and flame: other numbers in what is switched on, nothing else")


def test_scenery(files):
    from test_gta_scenery import Files
    read = Files(scenery_files.game_files())
    for mod, make in (("shore", M.gta_scenery.shore_files), ("ground", M.gta_scenery.ground_files), ("mirrors", M.gta_scenery.mirror_files),
                      ("housings", M.gta_mirrors.files), ("engines", M.gta_scenery.engine_files)):
        assert files[mod] == {k: v for p, f in make(read).items() for k, v in M.packed(p, f).items()}, mod
    print("OK   shore, ground, mirrors and engines are in their paks")


def test_settings(c, url, ini, states):
    post = lambda **b: c.post(url + "/settings", json=b)      # noqa: E731
    keys = M.MODS["handling"]["settings"]
    assert states()["handling"]["settings"] == dict.fromkeys(keys, 0) and "settings" not in states()["police"]
    values = {k: n - 3 for n, k in enumerate(keys)}
    assert post(id="handling", values=values).status_code == 200 and states()["handling"]["settings"] == values
    assert b"grip=-3\r\n" in ini.read_bytes()
    for wrong in ({}, None, values | {"x": 1}, values | {"grip": 6}, values | {"grip": "1"}, values | {"grip": True}, values | {"grip": 1.5}):
        assert post(id="handling", values=wrong).status_code == 400, wrong
    assert all(post(id=i, values=values).status_code == 400 for i in ("police", "x", None, []))
    ini.write_bytes(b"grip=99\nbrakes = -2\nsteering=x\n\xff\ndrift")
    assert states()["handling"]["settings"] == dict.fromkeys(keys, 0) | {"grip": 5, "brakes": -2}
    dll = (ROOT / "addons/gta-mods/handling/modlab_gta_handling.cpp").read_text()
    assert "{" + ", ".join(f'"{k}"' for k in keys) + "}" in dll and 'L"modlab-gta-handling.ini"' in dll
    print("OK   sliders of the driving model")


def follow(c, url):
    """Waits for a slow install."""
    end = time.time() + 300
    while (job := c.get(url + "/job").json())["running"]:
        assert time.time() < end, job
        time.sleep(0.2)
    return job


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtamods_"))
    share, tri = make_share(tmp)
    game = tri / SA
    win, mods, cleo = game / "Gameface/Binaries/Win64", game / M.T.MODS, game / "Gameface/Binaries/Win64/CLEO"
    (game / M.T.BASE_PAK).write_bytes(ue4pak.write_pak(game_files()))
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/mods/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p.relative_to(game): p.read_bytes() for p in game.rglob("*") if p.is_file()}      # noqa: E731
    states = lambda: {m["id"]: m for m in c.get(url).json()["mods"]}      # noqa: E731
    everything = list(M.MODS)

    assert not c.get(url).json()["cleo"] and post("/install", ids=["hud"], dry_run=False).status_code == 409      # nothing would load it
    add_cleo(win)
    before = files()
    for mod in ("build", "wanted", "cameras", "prison", "officer", "hunters", "business", "phone"):
        r = post("/install", ids=[mod], dry_run=False)
        assert r.status_code == 409 and "GTA Menu" in r.json()["detail"], r.text
    for wrong in (None, [], "hud", ["../x"], [1], ["hud", {}]):
        assert all(post(p, ids=wrong, dry_run=False).status_code == 400 for p in ("/install", "/toggle", "/remove")), wrong
    assert post("/toggle", ids=["hud"], enabled=True).status_code == 404 and post("/remove", ids=everything).json() == {"removed": 0, "backup": None}
    assert post("/install", ids=["hud"]).json() == {"dry_run": True, "ids": ["hud"]} and files() == before

    (win / M.MENU_NAME).write_bytes(M.MENU_ADDON.read_bytes())      # the F2 menu, as the menu page puts it there
    (cleo / "modlab-menu[mem][dll].js").write_text("menu")
    before = files()
    r = post("/install", ids=everything, dry_run=False)
    assert r.status_code == 200 and r.json()["job"], r.text
    assert post("/install", ids=["hud"], dry_run=False).status_code == 409, "a second install during the first"
    done = follow(c, url)
    assert (done["done"], done["total"]) == (2, 2), done
    assert (share / "Games/ModLab-backups/gta-trilogy" / done["result"]["backup"] / "manifest.json").is_file()
    assert all(s["installed"] and s["enabled"] and s["current"] for s in states().values()), states()
    for mod in filter(M.script_of, everything):
        assert (win / M.script_of(mod)).read_bytes() == (M.SCRIPTS / f"modlab-gta-{mod}.js").read_bytes()
    assert {k: v for k, v in files().items() if k in before} == before, "a file of the game changed"
    places = json.loads((cleo / "modlab-gta-cameras.json").read_text())
    assert places == M.gta_roads.places(dict(enumerate(nodes().values()))) and './modlab-gta-cameras.json"' in (M.SCRIPTS / "modlab-gta-cameras.js").read_text()
    print("OK   everything in the game in one go, with a backup")
    paks = {m: pak_of(mods / M.MODS[m]["pak"]) for m in [*M.PAKS, *M.SLOW]}
    assert middle(paks["hair"], looks.PEDS + "Textures/T_wfyst_hair_BC")[0] == (2048, 2048) and len(paks["hair"]) == 6
    assert middle(paks["eyes"], looks.L.OWN + "T_ModLab_eye_blue_50_BC")[0] == (1024, 1024) and not list((tmp / "data/gta/mods").iterdir())
    test_paks(paks)
    test_effects(paks)
    test_scenery(paks)
    # an HD pack in ~mods: the engines come from its picture, and what cannot be read is left alone
    hd = {k: v for p in (f"{M.gta_scenery.PARTS}_{x}" for x in ("BC", "N", "P")) for k, v in M.packed(
        p, scenery_files.texture(p, scenery_files.parts_picture(512, 2), "PF_BC5" if p.endswith("_N") else "PF_DXT1")).items()}
    (mods / "969-ModLab-HDTextures-Own_P.pak").write_bytes(ue4pak.write_pak(hd))
    (mods / "zzz-broken_P.pak").write_bytes(b"no pak")
    assert post("/install", ids=["engines"], dry_run=False).status_code == 200
    assert middle(pak_of(mods / M.MODS["engines"]["pak"]), f"{M.gta_scenery.PARTS}_BC")[0] == (512, 512)
    for name in ("969-ModLab-HDTextures-Own_P.pak", "zzz-broken_P.pak"):
        (mods / name).unlink()
    print("OK   engines on top of an HD pack")
    test_settings(c, url, cleo / "modlab-gta-handling.ini", states)

    assert post("/toggle", ids=["blood", "hud"], enabled=False).status_code == 200
    assert not (mods / M.MODS["blood"]["pak"]).exists() and (mods / (M.MODS["blood"]["pak"] + ".off")).is_file()
    assert not (win / M.script_of("hud")).exists() and not states()["hud"]["enabled"] and states()["hud"]["current"]
    assert post("/toggle", ids=["hud"], enabled=True).status_code == 200 and states()["hud"]["enabled"]
    (win / M.script_of("police")).write_text("older")
    (cleo / M.MODS["impact"]["dll"]).write_bytes(b"older")
    assert not states()["police"]["current"] and not states()["impact"]["current"] and states()["fight"]["current"]
    assert post("/install", ids=["police", "impact", "blood"], dry_run=False).status_code == 200
    assert all(s["current"] and s["enabled"] for s in states().values()) and not (mods / (M.MODS["blood"]["pak"] + ".off")).exists()
    print("OK   on and off, and an update")

    (win / "modlab-flash.log").write_text("log")
    assert all((win / f"modlab_gta_{n}.addon64").read_bytes()[:2] == b"MZ" for n in ("flash", "phone"))
    bare = (cleo / "modlab-gta-phone.rgba").read_bytes()
    assert struct.unpack("<II", bare[:8]) == (480, 1040) and len(bare) == 8 + 480 * 1040 * 4
    (cleo / "modlab-gta-cameras.json").unlink()
    assert not states()["cameras"]["current"] and states()["officer"]["current"]
    assert post("/install", ids=["cameras"], dry_run=False).status_code == 200 and states()["cameras"]["current"]
    assert post("/remove", ids=["cameras"]).json()["removed"] == 4 and not (cleo / "modlab-gta-cameras.json").exists()
    assert post("/install", ids=["cameras"], dry_run=False).status_code == 200
    print("OK   the places of the cameras come and go with the script")

    (cleo / "modlab-gta-impact.log").write_text("log")
    assert post("/remove", ids=["impact"]).json()["removed"] == 4 and not states()["impact"]["installed"] and states()["police"]["installed"]
    r = post("/remove", ids=everything)
    assert r.status_code == 200 and files() == before, sorted(map(str, set(files()) ^ set(before)))
    assert c.post("/api/gta/restore", json={"id": r.json()["backup"], "dry_run": False}).status_code == 200 and states()["blood"]["installed"]
    post("/remove", ids=everything)
    print("OK   removed without a trace, and back from the backup")

    (game / M.T.BASE_PAK).write_bytes(ue4pak.write_pak({"Gameface/Content/other.txt": b"another version"}))
    before = files()
    (win / M.MENU_NAME).write_bytes(M.MENU_ADDON.read_bytes())
    before = files()
    for ids in (["hud", "blood"], ["cameras"]):
        r = post("/install", ids=ids, dry_run=False)
        assert r.status_code == 409 and "gameversie" in r.json()["detail"] and files() == before, r.text
    assert post("/install", ids=["hair"], dry_run=False).json()["job"]
    assert "gameversie" in follow(c, url)["error"] and files() == before and not c.get(url).json()["job"]["running"]
    print("OK   another game version: refused, nothing written")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    scenery_files.use_recipes()
    test_scripts()
    test_app()
    print("all passed")
