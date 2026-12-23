"""Real skin and clothes for San Andreas (plugins/gta_people.py): build, install, remove, restore, refuse.

    python tests/test_gta_people.py

Works on a local fake share. Its materials and textures are generated here with the layout that the recipe expects: no game
files."""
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

from plugins import gta_people as P  # noqa: E402
from plugins import gta_trilogy as T  # noqa: E402
from plugins import ue4pak, ue4pkg, ue4tex  # noqa: E402

GAME = "Games/GTA - The Trilogy - DE/" + T.GAMES["sa"]["dir"]
PLAYER, PEDS = "SanAndreas/Characters/Player/", "SanAndreas/Characters/Peds/"
TEX = f"/Game/{P.PLAYER}"
CJ = PLAYER + "MI_Character_Detail_CJ_P_Base"
SKIN = {"BaseColor": TEX + "T_ped_BC", "Normal": TEX + "T_ped_N", "PackedTexture": TEX + "T_ped_P",
        "NormalDetailRed": TEX + "T_ped_N"}
APART = {"Normal": TEX + "T_leg_N", "Roughness": TEX + "T_leg_R"}
# {material: (parent, scalars, textures)}
MATERIALS = {
    PLAYER + "MI_Character_TripleBlend_CJ_Base": (PLAYER + "M_Character_TripleBlend", {}, {}),
    PEDS + "MI_a_skin": (PEDS + "MI_Character_White_SkinOnly_P_Base", {"Roughness": 1.9}, SKIN),
    PEDS + "MI_b_skin": (PEDS + "MI_Character_White_SkinOnly_P_Base", {}, {"BaseColor": TEX + "T_ped_BC"}),
    PEDS + "MI_a_clothes": (PEDS + "MI_Character_Clothes_P_Base", {"Roughness": 1.0}, {}),
    PEDS + "MI_shiny_clothes": (PEDS + "MI_Character_Clothes_P_Base", {"Roughness": 0.2}, {}),
    PLAYER + "MI_player_face": (CJ, {"Specular": 0.19}, {"Detail Mask": TEX + "T_player_face_M", "PackedTexture": TEX + "T_player_face_P"}),
    PLAYER + "MI_afro": (PLAYER + "MI_Character_Detail_CJ_Base", {},
                         {"Detail Mask": TEX + "T_player_face_M", "Roughness": TEX + "T_player_face_R"}),
    PLAYER + "MI_player_legs": (PLAYER + "MI_Character_Detail_CJ_Base", {"Roughness": 1.0}, APART),
    PLAYER + "MI_player_torso": (PLAYER + "MI_Character_TripleBlend_CJ_Base", {"Roughness": 1.81}, {"Packed": TEX + "T_player_torso_P"}),
    PLAYER + "MI_vest": (CJ, {}, {"Normal": TEX + "T_vest_vest_N"}),
    PLAYER + "MI_hat": (CJ, {}, {"Normal": TEX + "T_ped_N"}),
}
TEXTURES = {"T_player_torso_torso_M": "PF_DXT1", "T_player_face_P": "PF_DXT1", "T_player_torso_P": "PF_DXT1", "T_leg_R": "PF_DXT1",
            "T_player_face1_N": "PF_BC5", "T_player_face_N": "PF_BC5", "T_player_torso_N": "PF_BC5", "T_vest_vest_N": "PF_BC5"}


def package(path, cls):
    """Cooked package with one object of this class; the data follows later because it needs the names."""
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
                      "outer": 0, "name": p.name(path.rsplit("/", 1)[1]), "flags": 0xb, "forced": (0, 0, 0),
                      "guid": bytes(16), "pkgflags": 0, "tail": (1, 1), "deps": [[], [], [], []], "first": 0,
                      "counts": (0, 0, 0, 0), "data": b""})
    return p


def material(path, parent, scalars, textures):
    p = package(path, P.MATERIAL)

    def name(text):
        return struct.pack("<ii", *p.name(text))

    def tag(key, typ, value, extra=b""):
        return name(key) + name(typ) + struct.pack("<ii", len(value), 0) + extra + b"\0" + value

    def structs(key, values):
        items = b"".join(name(k) + b"\x02" + struct.pack("<i", -1) + v + bytes(16) for k, v in values.items())
        head = name(key) + name("StructProperty") + struct.pack("<ii", len(items), 0) + name(key[:-1]) + bytes(17)
        return tag(key, "ArrayProperty", struct.pack("<i", len(values)) + head + items, name("StructProperty"))

    refs = {k: p.import_asset(v, "Texture2D") for k, v in textures.items()}
    used = list(dict.fromkeys(refs.values()))
    data = tag("Parent", "ObjectProperty", struct.pack("<i", p.import_asset("/Game/" + parent, P.MATERIAL)))
    if scalars:
        data += structs(P.SCALAR, {k: struct.pack("<f", v) for k, v in scalars.items()})
    if refs:
        data += structs(P.TEXTURE, {k: struct.pack("<i", v) for k, v in refs.items()})
    data += tag("CachedReferencedTextures", "ArrayProperty", struct.pack(f"<{1 + len(used)}i", len(used), *used), name("ObjectProperty"))
    p.exports[0]["data"] = data + name("None") + bytes(4)
    p.exports[0]["deps"][1] = used
    return p.write()


def texture(path, fmt):
    with contextlib.redirect_stdout(io.StringIO()):
        from test_gta_map import cooked_texture
    p = package(path, "Texture2D")
    none = struct.pack("<ii", *p.name("None"))
    im = Image.new("RGBA", (128, 128), (128, 128, 255, 255) if fmt == "PF_BC5" else (255, 145, 51, 255))
    for size in (0, None):          # the second time with the real size of the header
        if size is None:
            size = len(p.write()[0])
        uexp, ubulk = cooked_texture(im, fmt, inline_max=64, uasset_size=size)
        # the generated texture starts with filler: put a real end of the properties in its place
        p.exports[0]["data"] = none + uexp[8:-4]
    return (*p.write(), ubulk)


def make_share(tmp):
    share, files = Path(tmp) / "share", {}

    def add(path, parts):
        files.update({f"{P.CONTENT}{path}.{ext}": d for ext, d in zip(("uasset", "uexp", "ubulk"), parts)})

    for path, values in MATERIALS.items():
        add(path, material(path, *values))
    for name, fmt in TEXTURES.items():
        add(P.PLAYER + name, texture(P.PLAYER + name, fmt))
    add(P.PORES[6:], texture(P.PORES[6:], "PF_DXT1"))
    d = share / GAME
    (d / T.WIN64).mkdir(parents=True)
    (d / T.WIN64 / T.GAMES["sa"]["exe"]).write_bytes(b"MZ")
    (d / T.MODS).mkdir(parents=True)
    (d / T.BASE_PAK).write_bytes(ue4pak.write_pak(files))
    return share


def pak_files(p):
    with p.open("rb") as h:
        pak = ue4pak.Pak(h, p.stat().st_size)
        return {e.path: pak.read(e.path) for e in pak.entries.values()}


def test_install(c, share):
    url, mods = "/api/gta/people/sa", share / GAME / T.MODS
    target, trial = mods / P.PAK_NAME, mods / P.TRIAL
    assert c.get(url).json() == {"game": T.GAMES["sa"]["name"], "pak": P.PAK_NAME, "installed": False}
    plan = c.post(url + "/install", json={}).json()
    assert plan["dry_run"] and not list(mods.iterdir()), plan
    trial.write_bytes(b"first version")
    assert c.get(url).json()["installed"]
    r = c.post(url + "/install", json={"dry_run": False})
    assert r.status_code == 200 and r.json()["count"] == {"skin": 1, "clothes": 1, "cj": 4}, r.text
    assert target.exists() and not trial.exists(), "the pak takes the place of the first version"
    assert c.post("/api/gta/restore", json={"id": r.json()["backup"], "dry_run": False}).status_code == 200
    assert trial.read_bytes() == b"first version", "the backup holds the first version"
    assert c.post(url + "/install", json={"dry_run": False}).status_code == 200
    first = target.read_bytes()
    check_pak(pak_files(target))
    assert c.post(url + "/install", json={"dry_run": False}).status_code == 200
    assert target.read_bytes() == first, "making it again gives the same pak"
    gone = c.post(url + "/install", json={"remove": True, "dry_run": False}).json()
    assert gone["backup"] and not list(mods.iterdir()) and not c.get(url).json()["installed"]
    assert c.post("/api/gta/restore", json={"id": gone["backup"], "dry_run": False}).status_code == 200
    assert target.read_bytes() == first, "the backup holds the pak"
    assert c.post(url + "/install", json={"remove": True, "dry_run": False}).status_code == 200
    assert c.post(url + "/install", json={"remove": True}).status_code == 404
    print("OK   install, remove and restore")


def check_pak(files):
    """Every package reads back, refers only to what exists and has the values of the recipe."""
    names = {p[len(P.CONTENT):-7] for p in files if p.endswith(".uasset")}
    own = {P.PLAYER + "T_ModLab_Skin_M", P.PLAYER + "T_ModLab_player_legs_P"}
    changed = {PEDS + "MI_a_skin", PEDS + "MI_a_clothes", *(PLAYER + "MI_" + n for n in ("player_face", "afro", "player_legs", "player_torso"))}
    maps = {P.PLAYER + n for n in ("T_player_face1_N", "T_player_face_P", "T_player_face_N", "T_player_torso_N", "T_player_torso_P",
                                   "T_vest_vest_N")}
    assert names == own | changed | maps, names ^ (own | changed | maps)
    found = {}
    for path in names:
        uasset, uexp = files[f"{P.CONTENT}{path}.uasset"], files[f"{P.CONTENT}{path}.uexp"]
        p = ue4pkg.Package(uasset, uexp)
        assert p.write() == (uasset, uexp) and "/Game/" + path in p.names, path
        assert [ue4pkg.name_hashes(n) for n in p.names] == p._hash, path
        if path in changed:
            found[path.rsplit("/", 1)[1]] = m = P.Material(uasset, uexp)
            refs = {struct.unpack_from("<i", raw, P.HEAD)[0] for raw in m.lists[P.TEXTURE].values()}
            assert refs <= set(m.export["deps"][1]), f"{path}: loads its textures first"
    skin, legs, afro, torso, clothes = (found["MI_" + n] for n in ("a_skin", "player_legs", "afro", "player_torso", "a_clothes"))
    for m in (skin, legs, afro, found["MI_player_face"]):
        assert m.path(m.parent) == P.SKIN_PARENT and m.scalar("Mat1Blend", 0) == 1 and m.texture("Roughness Detail Red") == P.PORES
        assert not set(P.UNUSED) & set(m.lists[P.TEXTURE])
    near = lambda m, key, value: abs(m.scalar(key, -1) - value) < 1e-5        # noqa: E731
    assert near(skin, "Roughness", 1.6) and near(skin, "Specular", 0.9) and skin.texture("Packed") == TEX + "T_ped_P"
    assert skin.texture("Detail Mask") == legs.texture("Detail Mask") == P.SKIN_MASK
    assert afro.texture("Detail Mask") == TEX + "T_player_face_M" and afro.texture("Packed") == TEX + "T_player_face_P"
    assert legs.texture("Packed") == TEX + "T_ModLab_player_legs_P"
    assert near(torso, "Roughness", 1.65) and near(torso, "Specular", 0.45)
    assert clothes.parent_name == "MI_Character_Clothes_P_Base" and near(clothes, "Roughness", 1.17) and near(clothes, "Specular", 0.4)

    def shown(name):
        base = f"{P.CONTENT}{P.PLAYER}{name}"
        uexp, ubulk = files[base + ".uexp"], files.get(base + ".ubulk")
        return np.asarray(ue4tex.decode(uexp, ue4tex.parse(uexp, len(ubulk) if ubulk else None), ubulk).convert("RGB"), float)

    assert abs(shown("T_ModLab_Skin_M").mean((0, 1)) - (255, 0, 0)).max() < 1
    assert abs(shown("T_ModLab_player_legs_P").mean((0, 1)) - (255, 167, 80)).max() < 6, "shine and reflection in one texture"
    for name in ("T_player_face1_N", "T_vest_vest_N"):
        relief = shown(name)
        assert relief.shape[0] == 1024 and 2 < relief[..., :2].std() < 40 and abs(relief[..., :2].mean() - 127.5) < 2, name


def test_refused(c, share):
    """Nothing is written while the game runs, or when the game has other materials than the recipe expects."""
    mods, url = share / GAME / T.MODS, "/api/gta/people/sa/install"
    old = T.G.locked
    T.G.locked = lambda f, p: True
    try:
        r = c.post(url, json={"dry_run": False})
    finally:
        T.G.locked = old
    assert r.status_code == 409 and not list(mods.iterdir()), r.text
    base = share / GAME / T.BASE_PAK
    good = pak_files(base)
    skin, mask = P.CONTENT + PEDS + "MI_a_skin.uexp", P.CONTENT + P.PLAYER + "T_player_torso_torso_M.uexp"
    for files in ({k: v for k, v in good.items() if k != mask}, good | {mask: b"\0" * 200}, good | {skin: b"\0" * 200},
                  {k: v for k, v in good.items() if "MI_a_" not in k}):
        base.write_bytes(ue4pak.write_pak(files))
        r = c.post(url, json={"dry_run": False})
        assert r.status_code == 409 and "personages" in r.json()["detail"] and not list(mods.iterdir()), r.text
    print("OK   refused while the game runs or when its materials are different")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        share = make_share(tmp)
        os.environ.update(MODLAB_DATA=str(Path(tmp) / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                          MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
        from fastapi.testclient import TestClient
        import app as modlab
        client = TestClient(modlab.app)
        test_install(client, share)
        test_refused(client, share)
