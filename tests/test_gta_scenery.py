"""Shore, ground, mirrors and engines for San Andreas (plugins/gta_scenery.py, plugins/gta_mirrors.py, Program in
plugins/ue4shader.py). No game files, no internet.

    python tests/test_gta_scenery.py"""
import io
import struct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import scenery_files as F  # noqa: E402
from plugins import gta_mirrors as R  # noqa: E402
from plugins import gta_mods as M  # noqa: E402
from plugins import gta_scenery as S  # noqa: E402
from plugins import gta_cars, gta_hdtex, gta_nature, gta_people  # noqa: E402
from plugins import ue4pak, ue4pkg, ue4shader, ue4tex  # noqa: E402


class Files:
    def __init__(self, files, mods=None):
        self.files, self.mods = files, mods or {}
        self.paths = {p.lower(): p for p in files}

    def __call__(self, path, texture=False, mods=False):
        out = self.mods[path] if mods and path in self.mods else self.files[path]
        return (*out, None)[:3] if texture else out[:2]


def refused(fn, *a):
    try:
        fn(*a)
    except M.ERRORS:
        return
    raise AssertionError("this has to be refused")


def programs(files):
    """The instructions of every pixel shader in a material, with the checks that the game does."""
    d, out = ue4pkg.Package(*files).exports[0]["data"], []
    groups = ue4shader.archives(d)
    table = ue4shader._table(d, len(groups), groups[0][0][0])
    body = table + 8 + 6 * len(groups)
    for k, group in enumerate(groups):
        start = struct.unpack_from("<I", d, table + 4 + 6 * k)[0]
        assert d[body + start:body + start + 6] == b"header", "the table points at the start of every archive"
        for entry in group:
            code = ue4shader._code(d, entry)
            at = code.find(b"DXBC")
            dxbc = code[at:at + struct.unpack_from("<I", code, at + 24)[0]]
            assert dxbc[4:20] == ue4shader.checksum(dxbc[:4] + bytes(16) + dxbc[20:]) or dxbc[4:20] == ue4shader.checksum(bytes(20) + dxbc[20:])
            p = ue4shader.Program(dxbc)
            out.append([p.instruction(i) for i in range(len(p.code))])
    return out


def test_assemble():
    def words(line):
        return [hex(w) for w in ue4shader.assemble(line)]

    f = lambda v: hex(struct.unpack("<I", struct.pack("<f", v))[0])      # noqa: E731
    assert words("mov r3.xyz, r2.xyzx") == ["0x5000036", "0x100072", "0x3", "0x100246", "0x2"]
    assert words("mad_sat r0.x, r1.y, l(5), -r2.w") == ["0xa002032", "0x100012", "0x0", "0x10001a", "0x1", "0x4001", f(5), "0x8010003a", "0x41", "0x2"]
    assert words("lt r0.xy, |r1.zzzw|, cb0[66].xyxx") == ["0x9000031", "0x100032", "0x0", "0x80100ea6", "0x81", "0x1", "0x208046", "0x0", "0x42"]
    assert words("sincos r0.x, null, v2.x") == ["0x600004d", "0x100012", "0x0", "0xd000", "0x10100a", "0x2"]
    for bad in ("jump r0.x, r1.x", "mov r0.x, l(1,2)"):
        refused(ue4shader.assemble, bad)
    print("OK   instructions become the words of shader model 5")


def test_shaders(read):
    water = S.shore_files(read)[S.WATER]
    old, new = programs(read(S.WATER)), programs(water)
    own = [line for line in (S.SHORE + S.SCREEN).splitlines() if line.split("//")[0].strip()]
    assert len(new) == 28 and all(n == new[0] for n in new) and len(new[0]) == len(old[0]) + len(own) + 2
    assert new[0][0][1] == 4 + 10, "ten registers more"
    kept = [i for i in old[0][1:] if i != F.EDGE]
    rest = iter(new[0])
    assert all(i in rest for i in kept), "the instructions of the game are still there, in order"
    assert new[0].count(ue4shader.assemble("mad_sat r3.xy, r3.xyxx, l(12,12,0,0), l(-11,-11,0,0)")) == 2 and F.EDGE not in new[0]
    values = gta_people.Material(*water)
    assert abs(values.scalar("Roughness", 0) - .09) < 1e-6 and abs(values.scalar("OpacityFactor", 0) - 2) < 1e-6
    ground = S.ground_files(read)
    assert set(ground) == set(S.GROUND) and all(len(programs(g)) == 16 and programs(g)[0][0][1] == 4 + 8 for g in ground.values())
    d = ue4pkg.Package(*water).exports[0]["data"]
    head = ue4shader.archives(d)[0][0][0] - 8 - 20 * 14
    names = {d[head + 4 + 20 * i:head + 24 + 20 * i] for i in range(14)}
    assert bytes(range(20)) not in names, "a changed shader has a name of its own"
    other = {**read.files, S.WATER: F.shaded(S.WATER, [[(F.SHORE, 3)] * 27 + [(F.GLASS, 3)]])}
    refused(S.shore_files, Files(other))
    print("OK   shore and ground: new instructions in every shader, an unknown shader is refused")


def test_mirrors(read):
    out = S.mirror_files(read)
    assert set(out) == {*S.PICTURES, *S.CAMERAS, S.GLASS}
    for path, (_old, new, times) in S.PICTURES.items():
        assert out[path][1].count(struct.pack("<i", new)) == times and len(out[path][1]) == len(read(path)[1])
    assert all(struct.pack("<f", 10000) in out[p][1] and struct.pack("<f", 5000) not in out[p][1] for p in S.CAMERAS)
    assert all(ue4shader.assemble("mul r4.xyz, r3.xyzx, l(0.85,0.85,0.85,0)") in p for p in programs(out[S.GLASS]))
    refused(S.mirror_files, Files({**read.files, S.CAMERAS[0]: F.plain(S.CAMERAS[0], b"another version")}))
    print("OK   mirrors: larger picture, longer sight, clear glass")


def count(mesh, k=0):
    lod = mesh.lods[k]
    return {mesh.materials[i]: int(n) for i, n in enumerate(np.bincount(R.materials_of(lod), minlength=len(mesh.materials)))}


def test_housings(read):
    out = R.files(read)
    path = R.FOLDER + "testcar"
    assert set(out) == {path}, "only cars with mirrors"
    old, new = R.Mesh(*read(path)), R.Mesh(*out[path])
    assert count(old) == {"MI_VehicleGrunge1": 24, "MI_VehicleGeneric_Chrome": 36, R.GLASS: 24}
    assert count(new) == {"MI_VehicleGrunge1": 48, "MI_VehicleGeneric_Chrome": F.FAR, R.GLASS: 24}, count(new)
    damage = R.Damage(new.package)
    same = lambda t: sorted(tuple(sorted(x)) for x in t.tolist())      # noqa: E731
    for a, b, counts in zip(old.lods, new.lods, damage.lods):
        assert (a["points"] == b["points"]).all() and (a["weights"] == b["weights"]).all() and same(a["triangles"]) == same(b["triangles"])
        at = 0
        for s in sorted(b["sections"], key=lambda s: s["rows"].start):
            assert s["rows"].start == at
            at = s["rows"].stop
        assert at == len(b["triangles"])
        assert counts == {"NumTrianglesOk": [24, 12, 24, 12], "NumTriangles": [24, 12, 24, 24]}, counts
        housing = b["triangles"][b["sections"][3]["rows"]]
        assert (b["weights"][housing[:12], 0] == 1).all() and (b["weights"][housing[12:], 0] == 2).all(), "whole parts before damaged ones"
        u = b["uv"][np.unique(housing), 0]
        assert ((u > .5) & (u < 1)).all(), "colour from the even side of the paint picture"
        others = np.setdiff1d(np.arange(len(a["uv"])), housing)
        assert (a["uv"][others] == b["uv"][others]).all()
    assert R.painted(out[path], "testcar", lambda m: None) is None, "a second time changes nothing"
    phone = F.car("phone", slots=[*F.MATERIALS[:2], R.OLD_GLASS])
    assert R.painted(phone, "phone", lambda m: None) is not None
    refused(R.files, Files({}))
    print("OK   mirror housings: paint of the car, shape and damage stay")


def test_engines(read):
    paths = [f"{S.PARTS}_{k}" for k in ("BC", "N", "P")]
    show = lambda f: np.asarray(ue4tex.decode(f[1], ue4tex.parse(f[1], len(f[2])), f[2]).convert("RGB"), int)      # noqa: E731
    hd = {p: F.texture(p, F.parts_picture(512, 2), fmt) for p, fmt in zip(paths, ("PF_DXT1", "PF_BC5", "PF_DXT1"))}
    for mods, side in (({}, 256), (hd, 512)):
        out = S.engine_files(Files(read.files, mods))
        for p in paths:
            was, now = show((mods or read.files)[p]), show(out[p])
            changed = (was != now).any(-1)
            assert len(now) == side and changed[int(.02 * side):int(.09 * side), int(.52 * side):int(.86 * side)].mean() > .5, p
            assert not changed[:, :side // 2].any() and not changed[side // 2:].any(), "outside the engine nothing changes"
    print("OK   engines: only the engine changes, on the HD picture when there is one")


def test_order():
    """Which pak wins: cars of the user over painted housings, the shore over the older water, engines over HD textures."""
    name = {m: M.MODS[m]["pak"] for m in ("shore", "housings", "engines")}
    assert name["housings"] < gta_cars.PREFIX and name["shore"] > gta_nature.PAK_NAME and name["engines"] > gta_hdtex.OWN_PAK
    files = {f"{M.CONTENT}{p}.{e}": d for p, f in F.game_files().items() for e, d in zip(("uasset", "uexp", "ubulk"), f)}
    pak = ue4pak.write_pak(files)
    base = ue4pak.Pak(io.BytesIO(pak), len(pak))
    read = M.Files(base)
    assert read.paths[S.WATER.lower()] == S.WATER and read(S.WATER) == F.game_files()[S.WATER]
    print("OK   order of the paks")


if __name__ == "__main__":
    F.use_recipes()
    game = Files(F.game_files())
    test_assemble()
    test_shaders(game)
    test_mirrors(game)
    test_housings(game)
    test_engines(game)
    test_order()
    print("all passed")
