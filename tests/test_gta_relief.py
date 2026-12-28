"""Test for plugins/gta_relief.py and gta_relief_maps.py (relief and shine for the three games): choice of textures, the maps,
materials that get a new slot, making with stop and go on, installing with backup, on/off and removal. All game files are
generated here.

    python tests/test_gta_relief.py"""
import contextlib
import io
import json
import os
import struct
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_ownmap as O, gta_relief as R, gta_relief_maps as M, ue4pak, ue4pkg, ue4tex as X  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    from test_gta_map import cooked_texture  # noqa: E402
    from test_gta_ownmap import material_package, package  # noqa: E402

fails = []
SA = "GTA San Andreas - The Definitive Edition"
PAKS = f"Games/GTA - The Trilogy - DE/{SA}/Gameface/Content/Paks"
TILES, MATS = "/Game/SanAndreas/Textures/gta3/Tilables/", "/Game/SanAndreas/Materials/"
VC, III = "/Game/ViceCity/Textures/Tilables/", "/Game/GTA3/Textures/Tileables/"
WALL, ROAD, SMALL, WINDOW = (TILES + n for n in ("T_brickred2", "T_craproad6_LAe", "T_newall10_seamless", "T_gangwindow1"))


def check(cond, name):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def texture(path, img, fmt):
    """{path in the pak: bytes} of a cooked texture with a real package around it."""
    name = path.rsplit("/", 1)[-1]
    p = package([path, name, "None", "Texture2D"], [], [])
    eng = p.import_index("/Script/CoreUObject", "Package", "/Script/Engine")
    cls = p.import_index("/Script/CoreUObject", "Class", "Texture2D", eng)
    p.exports.append({"class": cls, "super": 0, "template": 0, "outer": 0, "name": p.name(name), "flags": 0xb, "forced": (0, 0, 0),
                      "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []], "first": 0,
                      "counts": (0, 0, 0, 0), "data": b""})
    ux, ub = cooked_texture(img, fmt=fmt, uasset_size=len(p.write()[0]))
    p.exports[0]["data"] = ux[:-4]
    ua, ux = p.write()
    base = "Gameface/Content/" + path[6:]
    return {base + ".uasset": ua, base + ".uexp": ux, **({base + ".ubulk": ub} if ub else {})}


def material(name, colour, parent="M_Environment_P_Inst", normal=None):
    """{path in the pak: bytes} of a material instance with a colour texture and, if wanted, a normal map."""
    ua, ux = O.with_picture(*material_package(name, MATS), colour)
    p = ue4pkg.Package(ua, ux)
    p.import_asset("/Game/Common/Materials/" + parent, "MaterialInstanceConstant")
    ua, ux = p.write()
    if normal:
        ua, ux = R.add_textures(ua, ux, 0, {"Normal": normal})
    base = "Gameface/Content/" + MATS[6:] + name
    return {base + ".uasset": ua, base + ".uexp": ux}


def bricks(size=64, seed=1):
    """Light bricks with dark joints."""
    yy, xx = np.mgrid[0:size, 0:size]
    light = np.where((yy % 16 < 3) | ((xx + (yy // 16) * 16) % 32 < 3), 60, 170) + np.random.default_rng(seed).integers(-12, 12, (size, size))
    return Image.fromarray(np.dstack([light, light * .7, light * .6, np.full_like(light, 255)]).astype(np.uint8))


def add_game(share, name, exe, textures):
    """Another game of the trilogy with these colour textures; the first one has all maps, the others only colour."""
    paks = share / PAKS.replace(SA, name)
    win = paks.parents[1] / "Binaries/Win64"
    win.mkdir(parents=True)
    (win / exe).write_bytes(b"MZgame")
    (paks / "~mods").mkdir(parents=True)
    files = {**texture(textures[0] + "_N", flat(64, (128, 128, 255, 255)), "PF_BC5"),
             **texture(textures[0] + "_P", flat(64, (255, 204, 255, 255)), "PF_DXT1")}
    for i, t in enumerate(textures):
        files.update(texture(t + "_BC", bricks(seed=i), "PF_DXT1"))
        m = material(f"MI_{i}", t + "_BC", parent="MI_Env_P_Base")
        files.update({k.replace("/SanAndreas/", "/" + t.split("/")[2] + "/"): v for k, v in m.items()})
    (paks / "pakchunk0-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(files))
    return paks


def flat(size, colour):
    return Image.new("RGBA", (size, size), colour)


def make_share(tmp):
    share, paks = tmp / "share", tmp / "share" / PAKS
    win = paks.parents[1] / "Binaries/Win64"
    win.mkdir(parents=True)
    (win / "SanAndreas.exe").write_bytes(b"MZgame")
    (paks / "~mods").mkdir(parents=True)
    grey = (255, 204, 255, 255)
    files = {
        **texture(WALL + "_BC", bricks(), "PF_DXT1"), **texture(WALL + "_N", flat(64, (128, 128, 255, 255)), "PF_BC5"),
        **texture(WALL + "_P", flat(64, grey), "PF_DXT1"),
        **texture(ROAD + "_BC", bricks(seed=2), "PF_DXT1"),
        **texture(SMALL + "_BC", bricks(seed=3), "PF_DXT1"), **texture(SMALL + "_N", flat(1024, (128, 128, 255, 255)), "PF_BC5"),
        **texture(WINDOW + "_BC", bricks(seed=4), "PF_DXT1"),
        **material("MI_wall", WALL + "_BC", normal=WALL + "_N"), **material("MI_road", ROAD + "_BC"),
        **material("MI_small", SMALL + "_BC", normal=SMALL + "_N"), **material("MI_window", WINDOW + "_BC"),
        **material("MI_glass", ROAD + "_BC", parent="M_Glass_Inst"),
        "Gameface/Content/OriginalData/GTASA/data/handling.cfg": b"; handling"}
    (paks / "pakchunk0-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(files))
    return share, paks


def maps():
    # one round bump: brighter in the middle, so it must be higher there
    yy, xx = np.mgrid[0:256, 0:256]
    hill = np.exp(-((xx - 128) ** 2 + (yy - 128) ** 2) / 200.)
    img = Image.fromarray((60 + 150 * hill).astype(np.uint8)).convert("RGB")
    n, p = M.make(img, kind="brick", size=256)
    s = M.slopes(n)
    check(s[128, 118, 0] < -.05 and s[128, 138, 0] > .05, "normal map: the left side of a bump points left, the right side right")
    check(s[118, 128, 1] < -.05 and s[138, 128, 1] > .05, "normal map: green points down (DirectX), as in the game")
    check((p[..., 0] == 255).all() and (p[..., 2] == 255).all() and p[128, 128, 1] < p[10, 10, 1],
          "roughness: only green changes, and what is high is smoother")
    n0, p0 = M.make(img, kind="brick", size=256, relief=0, shine=0)
    check(np.abs(M.slopes(n0)).max() < .02 and np.ptp(p0[..., 1]) <= 1, "strength 0 = flat and evenly dull")
    good = Image.fromarray(n)
    own, _ = M.make(img.convert("L").point(lambda v: 90).convert("RGB"), good, None, "brick", 256)
    check(np.corrcoef(M.slopes(own)[..., 0].ravel(), s[..., 0].ravel())[0, 1] > .95, "relief that the game has is kept")
    tiled = M.make(bricks(), size=64)[0].astype(int)
    check(np.abs(tiled[:, 0] - tiled[:, -1]).mean() < 60, "no seam where the texture repeats")

    big = R.maps_for(bricks(64), flat(2048, (128, 128, 255, 255)), flat(1024, (255, 204, 255, 255)), "brick", 1, 1)
    check(big["N"].size == (2048, 2048) and big["P"].size == (1024, 1024), "never smaller than the maps of the game")
    small = R.maps_for(bricks(64), None, None, "brick", 1, 1)
    check(small["N"].size == (512, 512) and small["P"].size == (256, 256), "a small texture gets small maps")
    strip = R.map_sizes(Image.new("RGB", (64, 2048)), None, None)
    check(strip == {"N": (64, 2048), "P": (32, 1024)}, f"a narrow strip stays narrow ({strip})")
    other = R.maps_for(bricks(64).resize((128, 64)), flat(256, (128, 128, 255, 255)), flat(1024, (255, 204, 255, 255)), "brick", 1, 1)
    check(other["P"].size == (1024, 1024) and other["N"].size == (512, 256), "maps with another shape than the colour texture keep theirs")
    length = np.linalg.norm(np.asarray(R.resized(small["N"], (256, 256), normal=True), float) / 127.5 - 1, axis=-1)
    check(np.abs(length - 1).max() < .02, "a smaller normal map keeps its length")
    odd = R.map_sizes(Image.new("RGB", (128, 126)), None, flat(1820, (0, 0, 0, 0)))
    check(odd == {"N": (512, 512), "P": (2048, 2048)}, f"sizes are powers of two ({odd})")
    steep = Image.fromarray(M.make(bricks(256), kind="brick", size=256, relief=2)[0])
    check(M.has_good_relief(steep) and set(R.maps_for(bricks(256), steep, None, "brick", 1, 1)) == {"P"},
          "a normal map that is good already is not replaced")


def choice():
    want = {"T_craproad5_LAe": "road", "T_Newpavement": "pavement", "T_brickred2": "brick", "T_comptwall15": "plaster",
            "T_woodwarewall1": "concrete", "T_crossing_law": "marking", "T_shingles5": "wood", "T_yardgrass2": None,
            "T_gangwin1_LAe": None, "T_T_husdr": None, "T_unknown": None}
    got = {n: R.kind_of(TILES + n + "_BC") for n in want}
    check(got == want, f"kind by name ({ {n: got[n] for n in want if got[n] != want[n]} })")
    check(set(k for k, _ in R.NAMES) | {"facade"} == set(M.KINDS), "every kind has its settings")
    check(R.kind_of("/Game/SanAndreas/Textures/gta3/Buildings/T_shop_BC") == "facade" and
          R.kind_of("/Game/SanAndreas/Textures/gta3/Vehicles/T_metalcar_BC") is None, "other buildings yes, vehicles no")
    other = {VC + "T_new_road": "road", VC + "T_patio_64": "pavement", VC + "T_CJ_WOOD6": None, III + "T_brckwht128": "brick",
             III + "T_tarmac_128H": None, III + "T_tarmac_64HV": "road",
             "/Game/ViceCity/Textures/Misc/T_recordwall_01": None, "/Game/GTA3/Textures/Misc/T_curb_64H": "pavement",
             "/Game/GTA3/Textures/Buildings/Doors/T_shop": None, "/Game/GTA3/Textures/Buildings/T_bank1_64": "facade"}
    got = {n: R.kind_of(n + "_BC") for n in other}
    check(got == other, f"Vice City and GTA III: kind by name ({ {n: got[n] for n in other if got[n] != other[n]} })")


def wait(c, game="sa"):
    for _ in range(2400):
        j = c.get(f"/api/gta/relief/{game}/job").json()
        if not j["running"]:
            return j
        time.sleep(.05)
    raise AssertionError("job did not finish")


def main():
    maps()
    choice()
    tmp = Path(tempfile.mkdtemp(prefix="modlab_relief_"))
    share, paks = make_share(tmp)
    mods = paks / "~mods"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    U = "/api/gta/relief/sa"
    base = (paks / "pakchunk0-WindowsNoEditor.pak").read_bytes()

    st = c.get(U).json()
    check(st["total"] == st["ready"] == 0 and not st["installed"] and st["relief"] == st["shine"] == 1, "nothing made yet")
    check(not (tmp / "data/gta/relief").exists(), "looking changes nothing on the server")
    check(c.post(U + "/install", json={"dry_run": False}).status_code == 409, "install refused while nothing is made")
    check(c.post(U + "/toggle", json={"enabled": False}).status_code == 404 and c.post(U + "/restore").status_code == 404,
          "nothing to switch off or remove")
    for bad in ({"relief": 3}, {"shine": -1}, {"relief": "x"}):
        check(c.post(U + "/make", json=bad).status_code == 400, f"refused: {bad}")
    pic = [Image.open(io.BytesIO(c.get(U + "/preview.jpg", params={"after": a}).content)) for a in ("false", "true")]
    check(pic[0].size == (720, 405) and np.abs(np.asarray(pic[0], int) - np.asarray(pic[1], int)).mean() > 1,
          "preview: a street, and it changes with relief and shine")

    # make
    check(c.post(U + "/make", json={}).status_code == 200, "make started")
    j = wait(c)
    check(j["error"] is None and j["errors"] == 0 and j["done"] == j["total"] == 3, f"three textures made ({j})")
    st = c.get(U).json()
    check(st["ready"] == st["total"] == 3 and st["materials"] == 3, "window and glass left out, three materials get a slot")
    work = tmp / "data/gta/relief/work"
    stamp = {p.name: p.stat().st_mtime_ns for p in work.iterdir()}
    c.post(U + "/make", json={})
    wait(c)
    check(stamp == {p.name: p.stat().st_mtime_ns for p in work.iterdir()}, "again with the same settings: nothing to do")
    index = tmp / "data/gta/relief/made.json"
    check(set(json.loads(index.read_text())) == {WALL + "_BC", ROAD + "_BC", SMALL + "_BC"}, "what is ready is on disk, to go on after a restart")

    # install, next to an earlier trial and a mod that replaces the wall
    trial = mods / R.OLD_PAKS[0]
    trial.write_bytes(b"trial")
    check(c.get(U).json()["old"] == [trial.name], "the earlier trial is reported")
    plan = c.post(U + "/install", json={}).json()
    check(plan["dry_run"] and not (mods / R.PAK).exists(), "dry run writes nothing")
    r = c.post(U + "/install", json={"dry_run": False})
    j = wait(c)
    check(r.status_code == 200 and j["error"] is None and j["errors"] == 0, f"installed ({j})")
    check((mods / R.PAK).is_file() and not trial.exists(), "own pak in ~mods, the earlier trial is gone")
    check(not (tmp / "data/gta/relief/build.pak").exists(), "no copy of the pak left on the server")
    with open(mods / R.PAK, "rb") as h:
        p = ue4pak.Pak(h)
        have = {k for k in p.entries}
        low = "gameface/content/sanandreas/textures/gta3/tilables/"

        def info(name):
            u = p.entries.get(f"{low}{name}.ubulk")
            return X.parse(p.read(p.entries[f"{low}{name}.uexp"].path), u.usize if u else None)
        check(info("t_brickred2_n")["format"] == "PF_BC5" and info("t_brickred2_n")["width"] == 512, "normal map of the wall replaced, same format")
        check(info("t_newall10_seamless_n")["width"] == 1024, "large normal map of the game stays large")
        check(low + "t_craproad6_lae_n.uexp" in have and low + "t_craproad6_lae_p.uexp" in have, "the road gets maps that the game did not have")
        q = ue4pkg.Package(p.read(p.entries[low + "t_craproad6_lae_n.uasset"].path), p.read(p.entries[low + "t_craproad6_lae_n.uexp"].path))
        check(ROAD + "_N" in q.names and not any("brickred2" in n for n in q.names), "a new texture has its own name")
        check(not any("_bc." in k or "window" in k for k in have), "colour textures are not in the pak")
        mat = "gameface/content/sanandreas/materials/mi_"
        q = ue4pkg.Package(p.read(p.entries[mat + "road.uasset"].path), p.read(p.entries[mat + "road.uexp"].path))
        got = {k: R.imported(q, v) for k, v in R.texture_params(q, q.exports[0])[0].items()}
        check(got == {"BaseColor": ROAD + "_BC", "Normal": ROAD + "_N", "PackedTexture": ROAD + "_P"}, f"road material uses them ({got})")
        q = ue4pkg.Package(p.read(p.entries[mat + "wall.uasset"].path), p.read(p.entries[mat + "wall.uexp"].path))
        check(set(R.texture_params(q, q.exports[0])[0]) == {"BaseColor", "Normal", "PackedTexture"}, "wall material only gets what it missed")
        check(mat + "glass.uexp" not in have, "glass is left alone")
    check((paks / "pakchunk0-WindowsNoEditor.pak").read_bytes() == base, "the paks of the game are untouched")
    st = c.get(U).json()
    check(st["installed"] and st["enabled"] and not st["old"] and st["in_game"]["textures"] == 6 and st["in_game"]["materials"] == 3,
          f"status after installing ({st['in_game']})")

    # on, off, back to the trial, remove
    check(not c.post(U + "/toggle", json={"enabled": False}).json()["enabled"] and (mods / (R.PAK + ".off")).is_file(), "switched off")
    check(c.post(U + "/toggle", json={"enabled": 1}).status_code == 400, "enabled must be true or false")
    check(c.post(U + "/toggle", json={"enabled": True}).json()["enabled"] and (mods / R.PAK).is_file(), "switched on")
    c.post("/api/gta/restore", json={"id": j["backup"], "dry_run": False})
    check(trial.read_bytes() == b"trial" and not (mods / R.PAK).exists(), "the backup brings back what was there")

    other = material("MI_road", SMALL + "_BC")
    other.update(texture(WALL + "_N", flat(64, (128, 128, 255, 255)), "PF_BC5"))
    (mods / "500-other_P.pak").write_bytes(ue4pak.write_pak(other))
    c.post(U + "/install", json={"dry_run": False})
    j = wait(c)
    with open(mods / R.PAK, "rb") as h:
        have = set(ue4pak.Pak(h).entries)
    check(j["error"] is None and j["by_mod"] == 1 and low + "t_brickred2_n.uexp" not in have and mat + "road.uexp" not in have
          and low + "t_brickred2_p.uexp" in have, "what another mod replaces is left to that mod")
    check(c.get("/api/gta/hdtex/tex/search", params={"game": "sa"}).json()["mods"] == ["500-other_P.pak"],
          "HD textures: our own pak does not count as another mod")

    # Vice City and GTA III: their own files, next to San Andreas
    check(c.get("/api/gta/relief/vc").status_code == 404 and c.get("/api/gta/relief/x").status_code == 404, "a game that is not there: 404")
    before = c.get(U).json()
    for game, name, exe, folder in (("vc", "GTA Vice City - The Definitive Edition", "ViceCity.exe", VC),
                                    ("gta3", "GTA III - The Definitive Edition", "LibertyCity.exe", III)):
        V, tex = f"/api/gta/relief/{game}", [folder + n for n in ("T_airbrick", "T_newall10_seamless128", "T_Road_1line256HV", "T_new_road")]
        other_paks = add_game(share, name, exe, tex)
        img = Image.open(io.BytesIO(c.get(V + "/preview.jpg").content))
        check(img.size == (720, 405), f"{game}: preview")
        c.post(V + "/make", json={})
        j = wait(c, game)
        c.post(V + "/install", json={"dry_run": False})
        i = wait(c, game)
        st = c.get(V).json()
        check(j["error"] is None and j["game"] == game and i["error"] is None and st["enabled"] and st["in_game"]["textures"] == 8
              and st["in_game"]["materials"] == 4, f"{game}: made and in the game ({j}, {i})")
        with open(other_paks / "~mods" / R.PAK, "rb") as h:
            p = ue4pak.Pak(h)
            low = f"gameface/content{folder[5:].lower()}t_new_road_n"
            q = ue4pkg.Package(p.read(p.entries[low + ".uasset"].path), p.read(p.entries[low + ".uexp"].path))
            check(folder + "T_new_road_N" in q.names and not any("airbrick" in n for n in q.names),
                  f"{game}: a new texture is laid out like one of this game")
    check({**c.get(U).json(), "job": 0} == {**before, "job": 0}, "San Andreas is untouched by the other games")
    low = "gameface/content/sanandreas/textures/gta3/tilables/"

    # the game runs
    from plugins import fh6_gamefiles as G
    locked, G.locked = G.locked, lambda f, rel: True
    try:
        codes = [c.post(U + "/" + a, json=b).status_code for a, b in (("install", {"dry_run": False}), ("toggle", {"enabled": False}), ("restore", {}))]
    finally:
        G.locked = locked
    check(codes == [409] * 3 and (mods / R.PAK).is_file(), f"refused while the game runs ({codes})")
    r = c.post(U + "/restore").json()
    check(not (mods / R.PAK).exists() and (mods / "500-other_P.pak").is_file() and r["backup"], "removed, other mods stay")

    # another strength, stopped halfway
    make_one = R.maps_for

    def slow(*a):
        c.post(U + "/stop")
        return make_one(*a)
    R.maps_for = slow
    c.post(U + "/make", json={"relief": .5, "shine": 1})
    j = wait(c)
    R.maps_for = make_one
    st = c.get(U).json()
    check(j["stopped"] and st["ready"] == 1 and st["relief"] == .5, "stopped after the texture it was working on")
    c.post(U + "/make", json={"relief": .5, "shine": 1})
    wait(c)
    check(c.get(U).json()["ready"] == 3, "goes on where it was")

    # a game update: other paks, so everything is made again
    (paks / "pakchunk1-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(texture(ROAD + "_N", flat(64, (128, 128, 255, 255)), "PF_BC5")))
    c.post(U + "/install", json={"dry_run": False})
    check("bijgewerkt" in (wait(c)["error"] or ""), "after a game update: make it again first")
    c.post(U + "/make", json={"relief": .5, "shine": 1})
    j = wait(c)
    check(j["error"] is None and c.get(U).json()["ready"] == 3, "made again")
    st = c.post(U + "/clear").json()
    check(st["ready"] == 0 and not work.exists(), "work files deleted")
    print("\nALL OK" if not fails else f"\n{len(fails)} FAILED: {fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
