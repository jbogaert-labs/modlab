"""Grass, leaves and water for the GTA Trilogy (plugins/gta_nature.py, plugins/ue4shader.py): build, install, remove, restore,
refuse.

    python tests/test_gta_nature.py

Works on a local fake share. Its types of ground, materials, shaders and texture are generated here with the layout that
the recipe expects: no game files."""
import contextlib
import io
import os
import random
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_nature as N  # noqa: E402
from plugins import gta_trilogy as T  # noqa: E402
from plugins import ue4de, ue4pak, ue4pkg, ue4shader, ue4tex  # noqa: E402

GAMES = "Games/GTA - The Trilogy - DE/"
URL = "/api/gta/nature/"


# ------------------------------------------------------------------ generated files
def package(path, cls):
    """Cooked package with one object; its data follows later because it needs the names."""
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
    p.exports.append({"class": p.import_index("/Script/CoreUObject", "Class", cls, engine), "super": 0, "template": 0,
                      "outer": 0, "name": p.name(path.rsplit("/", 1)[1]), "flags": 0xb, "forced": (0, 0, 0), "guid": bytes(16),
                      "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []], "first": 0, "counts": (0, 0, 0, 0), "data": b""})
    return p


class Props:
    """Writes tagged properties the way the cooker does."""
    def __init__(self, p):
        self.p = p
        self.none = self.name("None")

    def name(self, text):
        return struct.pack("<ii", *self.p.name(text))

    def tag(self, name, typ, data, extra=b""):
        return self.name(name) + self.name(typ) + struct.pack("<ii", len(data), 0) + extra + b"\0" + data

    def struct(self, name, kind, data):
        return self.tag(name, "StructProperty", data, self.name(kind) + bytes(16))

    def structs(self, name, kind, items):
        return self.tag(name, "ArrayProperty", struct.pack("<i", len(items)) + self.struct(name, kind, b"".join(items)),
                        self.name("StructProperty"))

    def object(self, name, path):
        return self.tag(name, "ObjectProperty", struct.pack("<i", self.p.import_asset(path, "StaticMesh")))


def ground(path, varieties):
    """Type of ground: [(model, or a material for cards that the game makes itself, density)]."""
    p = package(path, "GTAClutterGrassType")
    w = Props(p)
    items = []
    for what, density in varieties:
        model = f"/Game/Clutter/Meshes/{what}"
        cards = what.startswith("MI_")
        meshes = [] if cards else [w.object("Mesh", model) + w.none]
        items.append(w.structs("Meshes", "GTAMeshVariation", meshes)
                     + (w.struct("Procedural", "GTAGrassProcGeneration", w.object("Material", model) + w.none) if cards else b"")
                     + w.struct("Place", "GTAGrassPlacement", w.struct("GrassDensity", "PerPlatformFloat", struct.pack("<if", 1, density)) + w.none)
                     + w.none)
    p.exports[0]["data"] = w.structs("Varieties", "GTAGrassVariety", items) + w.none + bytes(4)
    return p.write()


def densities(files):
    """The densities in a type of ground, in order."""
    p = ue4pkg.Package(*files)
    d = p.exports[0]["data"]
    tag = ue4de._tags(d, 0, len(d), p.names)[0][0]
    place = [next(t for t in tags if t[0] == "Place") for tags in N._elements(p, d, tag)]
    return [struct.unpack_from("<f", d, ue4de._tags(d, t[4], t[5], p.names)[0][0][5] - 4)[0] for t in place]


def material(path, values, rest=b""):
    p = package(path, "MaterialInstanceConstant")
    w = Props(p)
    items = [w.name(k) + b"\x02" + struct.pack("<if", -1, v) + bytes(16) for k, v in values.items()]
    p.exports[0]["data"] = w.structs("ScalarParameterValues", "ScalarParameterValue", items) + w.none + bytes(4) + rest
    return p.write()


def values_of(files):
    p = ue4pkg.Package(*files)
    d = p.exports[0]["data"]
    assert ue4de._tags(d, 0, len(d), p.names)[1] == len(d) - 4, "everything after the values is still in place"
    return {k: round(struct.unpack_from("<f", d, at)[0], 4) for k, at in N._scalars(p, d)[0].items()}


def number(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def dxbc(code, kind=0):
    """Container with a program of shader model 5 (kind 0 = pixel, 1 = vertex) between two other parts."""
    words = [kind << 16 | 0x50, 0, *code]
    words[1] = len(words)
    parts = [k + struct.pack("<I", len(d)) + d for k, d in (
        (b"RDEF", b"names" * 4), (b"SHEX", struct.pack(f"<{len(words)}I", *words)), (b"STAT", bytes(148)))]
    places, at = [], 32 + 12
    for part in parts:
        places.append(at)
        at += len(part)
    out = struct.pack("<6I", 1, at, 3, *places) + b"".join(parts)
    return b"DXBC" + ue4shader.checksum(bytes(20) + out) + out


COLOUR = [5 << 24 | 54, 0x102072, 3, 0x100246, 2]                             # mov o3.xyz, r2.xyzx
NOTHING = [8 << 24 | 54, 0x1020F2, 4, 0x4002, 0, 0, 0, 0]                     # mov o4.xyzw, 0
RETURN = [1 << 24 | 62]
TABLE = [53, 6, 1, 2, 3, 4]                                                   # constants: the length is in the second word


def model(byte):
    return [5 << 24 | 54, 0x102082, 2, 0x4001, number(byte / 255)]            # mov o2.w, model


def shader_map(archives):
    """The end of a material with shaders of its own."""
    parts = []
    for shaders in archives:
        part = b"header" + bytes(24) + struct.pack("<i", len(shaders)) + bytes(range(20)) * len(shaders) + struct.pack("<i", len(shaders))
        for code, kind in shaders:
            code = b"before" * 9 + code + b"after"
            packed = ue4shader.pack(code)
            part += struct.pack("<i", len(packed)) + packed + struct.pack("<iB", len(code), kind)
        parts.append(part + b"end")
    starts = [sum(map(len, parts[:i])) for i in range(len(parts))]
    return (struct.pack("<i", len(parts)) + b"".join(struct.pack("<IBB", s, i, 0) for i, s in enumerate(starts))
            + struct.pack("<I", sum(map(len, parts))) + b"".join(parts))


LIT = dxbc(TABLE + model(129) + COLOUR + NOTHING + RETURN)
LIT_OTHER = dxbc(model(193) + NOTHING + COLOUR + RETURN)
PLAIN = dxbc(COLOUR + RETURN)
VERTEX = dxbc(model(129) + RETURN, 1)
GRASS = [[(VERTEX, 0), (LIT, 3), (PLAIN, 3), (LIT_OTHER, 3)], [(LIT, 3), (VERTEX, 0)]]


def relief():
    with contextlib.redirect_stdout(io.StringIO()):
        from test_gta_map import cooked_texture
    p = package(N.WAVES, "Texture2D")
    none = Props(p).none
    im = Image.new("RGBA", (256, 256), (128, 128, 255, 255))
    for size in (0, None):              # the second time with the real size of the header
        if size is None:
            size = len(p.write()[0])
        uexp, ubulk = cooked_texture(im, "PF_BC5", inline_max=64, uasset_size=size)
        p.exports[0]["data"] = none + uexp[8:-4]        # the generated texture starts with filler: a real end instead
    return (*p.write(), ubulk)


def game_files(key):
    files, game = {}, N.GAMES[key]

    def add(path, parts):
        files.update({f"{N.CONTENT}{path}.{ext}": d for ext, d in zip(("uasset", "uexp", "ubulk"), parts)})

    for i, path in enumerate(game["ground"]):
        grass = ("MI_Clutter_Grass_Drkgrn", "SM_Clutter_Grass_Dry_01", "MI_Clutter_MessyGrass")[i % 3]
        add(path, ground(path, [("SM_rock5_LG", 50), (grass, 200), ("MI_Clutter_GrassWeeds", 5), (grass, 500), (grass, 900)]))
    for path in game["grass"]:
        add(path, material(path, {"Opacity": 1}, shader_map(GRASS)))
    for i, path in enumerate(game["leaves"] + game["dry"]):
        add(path, material(path, [{"Roughness": 1, "Subsurface Intensity": 0.4}, {"Roughness": 1}, {"Subsurface Intensity": 1.5}][i % 3]))
    for path in game["water"]:
        add(path, material(path, {"Metallic": 0.565, "OpacityFactor": 2}))
    add(N.WAVES, relief())
    return files


def make_share(tmp):
    share = Path(tmp) / "share"
    for key, game in T.GAMES.items():
        d = share / GAMES / game["dir"]
        (d / T.WIN64).mkdir(parents=True)
        (d / T.WIN64 / game["exe"]).write_bytes(b"MZ")
        (d / T.MODS).mkdir(parents=True)
        (d / T.BASE_PAK).write_bytes(ue4pak.write_pak(game_files(key)))
    return share


def pak_files(p):
    with p.open("rb") as h:
        pak = ue4pak.Pak(h, p.stat().st_size)
        return {e.path: pak.read(e.path) for e in pak.entries.values()}


# ------------------------------------------------------------------ tests
def test_lz4():
    pick = random.Random(3)
    for size in [0, 1, 4, 12, 13, 17, 300, 70000, *(pick.randrange(1, 3000) for _ in range(60))]:
        b = bytes(pick.choices(range(pick.choice((1, 2, 5, 256))), k=size))
        assert ue4shader.unpack(ue4shader.pack(b), size) == b, size
    # a block made by hand: 1 literal, a match of 8 that overlaps itself, 5 literals
    assert ue4shader.unpack(b"\x14a\x01\x00\x50bcdef", 14) == b"a" * 9 + b"bcdef"
    for bad, size in ((b"\x14a\x09\x00\x50bcdef", 14), (b"\xf0", 4), (b"\x50bcdef", 9)):
        try:
            ue4shader.unpack(bad, size)
        except ue4shader.ShaderError:
            continue
        raise AssertionError(bad)
    print("OK   LZ4 blocks")


def test_checksum():
    """Fixed answers of the checksum that also matched every original shader of the game, for both ways to end a block."""
    data = bytes(range(256))
    assert ue4shader.checksum(data[:100]).hex() == "faeb9b05484202efb555f0dbe2bc5829"
    assert ue4shader.checksum(data[:140]).hex() == "1af769cf11fae9bd858941b9ca0c1808"


def test_shaders():
    def words(code):
        at = struct.unpack_from("<I", code, 36)[0]
        size = struct.unpack_from("<I", code, at + 4)[0]
        return list(struct.unpack_from(f"<{size // 4}I", code, at + 8))

    sqrt = [5 << 24 | 75, 0x102072, 4, 0x100246, 2]                           # sqrt o4.xyz, r2.xyzx
    one = [5 << 24 | 54, 0x102082, 4, 0x4001, 0x3F800000]                     # mov o4.w, 1
    new = ue4shader.let_light_through(LIT)
    assert new == dxbc(TABLE + model(134) + COLOUR + sqrt + one + RETURN) and words(new)[1] == len(words(new))
    assert ue4shader.let_light_through(LIT_OTHER) == dxbc(model(198) + sqrt + one + COLOUR + RETURN)
    assert ue4shader.let_light_through(PLAIN) is None and ue4shader.let_light_through(VERTEX) is None
    overwritten = [5 << 24 | 54, 0x100072, 2, 0x100246, 5]                    # mov r2.xyz, r5.xyzx
    for code in (model(134) + COLOUR + NOTHING, model(129) + COLOUR, model(129) + COLOUR + overwritten + NOTHING):
        try:
            ue4shader.let_light_through(dxbc(code + RETURN))
        except ue4shader.ShaderError:
            continue
        raise AssertionError("an unknown shader must be refused")
    print("OK   shaders")


def test_waves():
    im = np.asarray(N.waves(512), float)[..., :3] / 127.5 - 1
    assert abs(np.linalg.norm(im, axis=2) - 1).max() < 0.02, "every normal has length 1"
    seam, inside = abs(im[:, 0] - im[:, -1]).mean(), abs(im[:, 1:] - im[:, :-1]).mean()
    assert seam < 1.5 * inside and abs(im[0] - im[-1]).mean() < 1.5 * abs(im[1:] - im[:-1]).mean(), "no seam"
    assert abs(np.sqrt((im[..., :2] ** 2).sum(2).mean()) - N.WAVES_SLOPE) < 0.01
    print("OK   waves without a seam")


def check_pak(files, key, times):
    game = N.GAMES[key]
    names = {p[len(N.CONTENT):-7] for p in files if p.endswith(".uasset")}
    grounds = set(game["ground"]) if times != 1 else set()
    assert names == grounds | {*game["leaves"], *game["dry"], *game["grass"], *game["water"], N.WAVES}, names

    def of(path):
        return files[f"{N.CONTENT}{path}.uasset"], files[f"{N.CONTENT}{path}.uexp"]

    for path in names:
        assert ue4pkg.Package(*of(path)).write() == of(path), path
    for path in grounds:
        assert densities(of(path)) == [50, 200 * times, 5, 750, 900], (path, "only grass gets denser, up to a limit")
    for i, path in enumerate(game["leaves"] + game["dry"]):
        want = N.THROUGH if path in game["leaves"] else N.THROUGH_DRY
        got = values_of(of(path))
        assert got == ({"Subsurface Intensity": 1.5} if i % 3 == 2 else {"Roughness": 1, "Subsurface Intensity": want}), (path, got)
    for path in game["water"]:
        assert values_of(of(path)) == {"Metallic": 0.2, "OpacityFactor": 2, "Roughness": 0.09}
    for path in game["grass"]:
        d = ue4pkg.Package(*of(path)).exports[0]["data"]
        found = ue4shader.archives(d)
        codes = [[(ue4shader._code(d, e)[54:-5], e[3]) for e in group] for group in found]
        assert codes == [[(ue4shader.let_light_through(c) or c if k == 3 else c, k) for c, k in group] for group in GRASS]
        table = ue4shader._table(d, 2, found[0][0][0])
        starts = [struct.unpack_from("<I", d, table + 4 + 6 * i)[0] + table + 20 for i in (0, 1)]
        assert all(d[s:s + 6] == b"header" for s in starts), "the table points at the archives"
    uexp, ubulk = (files[f"{N.CONTENT}{N.WAVES}.{ext}"] for ext in ("uexp", "ubulk"))
    info = ue4tex.parse(uexp, len(ubulk))
    assert (info["width"], info["height"], info["format"]) == (2048, 2048, "PF_BC5")


def test_install(c, share, key):
    mods, url = share / GAMES / T.GAMES[key]["dir"] / T.MODS, URL + key
    target = mods / N.PAK_NAME
    assert c.get(url).json() == {"game": T.GAMES[key]["name"], "pak": N.PAK_NAME, "installed": False}
    plan = c.post(url + "/install", json={}).json()
    assert plan["dry_run"] and not list(mods.iterdir()), plan
    for bad in ("much", 2, None, ["full"]):
        assert c.post(url + "/install", json={"density": bad}).status_code == 400, bad
    for body, times in (({}, 2.5), ({"density": "light"}, 1.5), ({"density": "same"}, 1)):
        r = c.post(url + "/install", json={"dry_run": False, **body})
        assert r.status_code == 200 and r.json()["backup"], r.text
        assert c.get(url).json()["installed"]
        check_pak(pak_files(target), key, times)
    gone = c.post(url + "/install", json={"remove": True, "dry_run": False}).json()
    assert gone["backup"] and not target.exists() and not c.get(url).json()["installed"]
    assert c.post("/api/gta/restore", json={"id": gone["backup"], "dry_run": False}).status_code == 200
    assert target.exists(), "the backup holds the pak"
    assert c.post(url + "/install", json={"remove": True, "dry_run": False}).status_code == 200
    assert c.post(url + "/install", json={"remove": True}).status_code == 404
    print(f"OK   install, remove and restore: {key}")


def test_refused(c, share):
    """Nothing is written while the game runs, or when the game has other files than the recipe expects."""
    assert c.get(URL + "sa2").status_code == 400
    folder, game = share / GAMES / T.GAMES["sa"]["dir"], N.GAMES["sa"]
    mods, url = folder / T.MODS, URL + "sa/install"
    old = T.G.locked
    T.G.locked = lambda f, p: True
    try:
        r = c.post(url, json={"dry_run": False})
    finally:
        T.G.locked = old
    assert r.status_code == 409 and not list(mods.iterdir()), r.text
    base = folder / T.BASE_PAK
    good = pak_files(base)

    def other(path, parts):
        return good | {f"{N.CONTENT}{path}.{ext}": d for ext, d in zip(("uasset", "uexp"), parts)}

    grass, dirt = game["grass"][0], game["ground"][0]
    for files in (other(dirt, ground(dirt, [("SM_rock5_LG", 50)])), other(grass, material(grass, {}, shader_map([[(PLAIN, 3)]]))),
                  other(grass, material(grass, {})), {k: v for k, v in good.items() if k != N.CONTENT + game["water"][0] + ".uexp"},
                  good | {N.CONTENT + N.WAVES + ".uexp": b"\0" * 200}):
        base.write_bytes(ue4pak.write_pak(files))
        r = c.post(url, json={"dry_run": False})
        assert r.status_code == 409 and "planten" in r.json()["detail"] and not list(mods.iterdir()), r.text
    print("OK   refused while the game runs or when its files are different")


if __name__ == "__main__":
    test_lz4()
    test_checksum()
    test_shaders()
    test_waves()
    with tempfile.TemporaryDirectory() as tmp:
        share = make_share(tmp)
        os.environ.update(MODLAB_DATA=str(Path(tmp) / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                          MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
        from fastapi.testclient import TestClient
        import app as modlab
        client = TestClient(modlab.app)
        for key in N.GAMES:
            test_install(client, share, key)
        test_refused(client, share)
