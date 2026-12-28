"""Files for the tests of the shore, ground, mirrors and engines: generated shaders, a small car and textures in the layout
that gta_scenery.py and gta_mirrors.py read. No game files."""
import struct

import numpy as np
from PIL import Image

from plugins import gta_mirrors, gta_scenery, ue4car, ue4fx, ue4shader
from test_gta_explosions import package
from test_gta_map import cooked_texture
from test_gta_nature import dxbc, material, shader_map

A = ue4shader.assemble
RETURN = [1 << 24 | 62]


def temps(n):
    return [2 << 24 | ue4shader.TEMPS, n]


def picture(slot, to="r0.xyzw", where="r1.xyxx"):
    """sample_indexable(texture2d)"""
    return [11 << 24 | 1 << 31 | ue4shader.SAMPLE, 0x800000C2, 0x00155543, *ue4shader.target(to), *ue4shader.source(where), 0x00107E46, slot, 0x00106000, 0]


def shader(*instructions):
    """Pixel shader of 4 registers; the recipes below count its instructions, and the first one gives the registers."""
    return dxbc(sum((temps(4), *instructions, RETURN), []))


EDGE = A("mad_sat r3.xy, r3.xyxx, l(5,5,0,0), l(-4,-4,0,0)")
SHORE = shader(picture(1), A("mov r3.x, r0.x"), A("mov r2.w, r0.y"), picture(2), picture(3), A("mov r3.xyz, r0.xyzx"), EDGE, EDGE)
GROUND = shader(picture(1), picture(2, "r2.xy"), picture(3, "r3.xyz"), A("mul r3.xyz, r3.xyzx, l(2)"))
GLASS = shader(picture(1, "r3.xyz"), A("add_sat r3.xyz, r3.xyzx, l(1)"))
RECIPES = {
    "shore": {ue4shader.name_of(SHORE): {"depth": 1, "behind": [2, "r3.x"], "cover": [3, "r2.w"], "colour": "r3", "metal": "r3.x", "rough": "r3.y",
                                         "noise": 4, "froth": 5, "screen": [6, "r3"], "edges": [7, 8]}},
    "ground": {ue4shader.name_of(GROUND): {"noise": 1, "world": "r1.xyxx", "position": "v0", "normal": "r2",
                                           "layers": [[2, 3, "r1.xyxx", "r2", "xy", "r3"]]}},
    "glass": {ue4shader.name_of(GLASS): {"image": [1, "r3"], "colour": 2, "light": "r2"}},
}


def use_recipes():
    """The lists of shaders for these files instead of those of the game."""
    gta_scenery.recipes = lambda: RECIPES


def shaded(path, archives, values=None):
    return material(path, values or {}, shader_map(archives))


def texture(path, image, fmt="PF_DXT1"):
    p = package(path, [("Texture2D", path.rsplit("/", 1)[1], 0)])
    none = ue4fx.Props(p).name("None")
    for head in (0, None):          # the second time with the real size of the header
        uexp, ubulk = cooked_texture(image, fmt, inline_max=64, uasset_size=len(p.write()[0]) if head is None else 0)
        p.exports[0]["data"] = none + uexp[8:-4]
    return (*p.write(), ubulk)


def plain(path, data):
    p = package(path, [("Object", path.rsplit("/", 1)[1], 0)])
    p.exports[0]["data"] = data
    return p.write()


# ------------------------------------------------------------------ a car
BONES = ["chassis", "door_rf_ok", "door_rf_dam"]
MATERIALS = ["MI_VehicleGrunge1", "MI_VehicleGeneric_Chrome", gta_mirrors.GLASS]
CORNERS = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
SIDES = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
FAR = 12                                # triangles of the chrome bumper, which has to stay chrome


def box(low, high, bone=0):
    return CORNERS * (np.array(high) - low) + low, SIDES, bone


# per section: material and boxes, whole parts first
SECTIONS = [
    (0, [box((-90, -200, 0), (90, 200, 60)), box((-90, -60, 20), (90, -20, 58))]),
    (1, [box((-80, -230, 0), (80, -210, 20)), box((96, -62, 38), (116, -48, 54), 1), box((97, -61, 39), (115, -49, 53), 2)]),
    (2, [box((98, -47.5, 40), (114, -47, 52), 1), box((-10, 0, 50), (10, 1, 58))]),
]


def car(name, sections=SECTIONS, slots=None):
    p = package(gta_mirrors.FOLDER + name, [("SkeletalMesh", "SKR_" + name, 0), (ue4car.USER_DATA, ue4car.USER_DATA, 1)])
    refs = [p.import_asset("/Game/Common/Materials/" + n, "MaterialInstanceConstant") for n in MATERIALS]
    p.exports[0]["deps"][1] = list(refs)
    i4, bulk = lambda *v: struct.pack(f"<{len(v)}i", *v), lambda size, raw: struct.pack("<ii", size, len(raw) // size) + raw       # noqa: E731
    out = ue4car._nm(p, "None") + bytes(34) + i4(len(MATERIALS))
    for n, r in zip(slots or MATERIALS, refs):
        out += i4(r, *p.name(n)) + bytes(28)
    out += i4(len(BONES)) + b"".join(i4(*p.name(b), -1) for b in BONES) + i4(len(BONES)) + bytes(40 * len(BONES)) + i4(0) + bytes(4) + i4(2)
    damage = []
    for detail in range(2):
        points, triangles, weights, records, whole = [], [], [], b"", []
        base = first = 0
        for m, boxes in sections:
            start, ok = first, 0
            for corners, sides, bone in boxes:
                points.append(corners)
                triangles.append(sides + first)
                weights += [[bone, 0, 0, 0, 255, 0, 0, 0]] * 8
                ok += 0 if bone == 2 else len(sides)
                first += 8
            n = sum(len(s) for _, s, _ in boxes)
            records += (bytes(2) + struct.pack("<H", m) + i4(base, n) + bytes(9) + i4(start, 0, 3) + struct.pack("<3H", 0, 1, 2)
                        + i4(first - start) + bytes(26) + i4(0) + i4(0) + bytes(4))
            whole.append((ok, n))
            base += 3 * n
        points = np.concatenate(points).astype("<f4")
        # every triangle of paint sees a large part of the picture
        uv = np.stack([points[:, 1] / 500 + .5, points[:, 2] / 80, points[:, 0] * 0 + .25, points[:, 0] * 0 + .75], 1).astype("<f2")
        out += (bytes(10) + i4(0) + i4(len(sections)) + records + i4(0) + bytes(6) + b"\2" + bulk(2, np.concatenate(triangles).astype("<u2").tobytes())
                + bytes(8) + bulk(12, points.tobytes()) + bytes(18) + bulk(8, bytes(8 * len(points))) + bulk(4, uv.tobytes()) + bytes(22)
                + bulk(8, np.array(weights, "u1").tobytes()) + bytes(6) + i4(4, 0) + bytes(4))
        damage.append({"NumTrianglesOk": [k for k, _ in whole], "NumTriangles": [n for _, n in whole]})
    p.exports[0]["data"] = out + bytes(4)
    p.exports[1]["data"] = car_damage(p, damage)
    return p.write()


def car_damage(p, lods):
    """The list of damaged parts as the cooker writes it: an array of structs."""
    n = lambda s: struct.pack("<ii", *p.name(s))      # noqa: E731
    body = b"".join(b"".join(ue4car._ints(p, k, v) for k, v in lod.items()) + n("None") for lod in lods)
    data = (struct.pack("<i", len(lods)) + n("SectionDamageData") + n("StructProperty") + struct.pack("<ii", len(body), 0)
            + n("VehicleSectionDamageData") + bytes(16) + b"\0" + body)
    return ue4car._tag(p, "SectionDamageData", "ArrayProperty", data, n("StructProperty")) + n("None") + bytes(4)


# ------------------------------------------------------------------ everything
def striped():
    """A paint picture: fine stripes on the left, even paint on the right."""
    a = np.full((256, 256, 4), 200, np.uint8)
    a[:, :128, :3] = np.where(np.arange(128) % 16 < 8, 60, 240)[None, :, None]
    a[..., 3] = 255
    return Image.fromarray(a, "RGBA")


def parts_picture(side, seed=1):
    a = np.random.default_rng(seed).integers(40, 160, (side // 16, side // 16, 3), np.uint8)
    return Image.fromarray(a, "RGB").resize((side, side), Image.BICUBIC).convert("RGBA")


def game_files():
    """{path: (uasset, uexp[, ubulk])}"""
    pixels = lambda n: b"\x04" + bytes(8) + struct.pack("<i", n)      # noqa: E731
    out = {gta_scenery.WATER: shaded(gta_scenery.WATER, [[(SHORE, 3)] * 14] * 2, {"Metallic": 0.565, "OpacityFactor": 2}),
           gta_scenery.GLASS: shaded(gta_scenery.GLASS, [[(GLASS, 3)] * 10])}
    out |= {p: shaded(p, [[(GROUND, 3)] * 16]) for p in gta_scenery.GROUND}
    out |= {p: plain(p, b"head" + (pixels(old) + b"x") * times) for p, (old, _new, times) in gta_scenery.PICTURES.items()}
    out |= {p: plain(p, b"head" + struct.pack("<f", gta_scenery.SIGHT[0]) + b"end.") for p in gta_scenery.CAMERAS}
    folder = "SanAndreas/Textures/gta3/Vehicles/"
    out[folder + "T_vehiclegrunge256_BC"] = texture(folder + "T_vehiclegrunge256_BC", striped())
    for kind, fmt in (("BC", "PF_DXT1"), ("N", "PF_BC5"), ("P", "PF_DXT1")):
        path = f"{gta_scenery.PARTS}_{kind}"
        out[path] = texture(path, parts_picture(256), fmt)
    out[gta_mirrors.FOLDER + "testcar"] = car("testcar")
    out[gta_mirrors.FOLDER + "nomirror"] = plain(gta_mirrors.FOLDER + "nomirror", b"no car at all")
    return out
