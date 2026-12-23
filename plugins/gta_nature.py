"""Subplugin GTA Trilogy: denser grass, leaves that let light through and sharper water for San Andreas DE.

The game scatters its grass from types (GT_*) with a density per variety. Installing reads these types, the two materials of
the grass, the materials of leaves and the water from the user's own game, changes only the values below and writes one pak
of its own in ~mods. The relief of the waves is calculated here. The game's files stay untouched: removing the pak brings
the original plants and water back. ModLab contains no files of the game.
"""
from __future__ import annotations

import math
import struct
import threading
from contextlib import closing

import numpy as np
from fastapi import HTTPException
from PIL import Image

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins import oodle
from plugins import ue4de
from plugins import ue4pak
from plugins import ue4pkg
from plugins import ue4shader
from plugins import ue4tex

ID = "gta_nature"
NAME = "GTA Natuur"
SCRIPT = ""
OPS = []

PAK_NAME = "984-ModLab-Nature_P.pak"
CONTENT = "Gameface/Content/"
CLUTTER = "SanAndreas/Environment/Clutter/"
FOLIAGE = "SanAndreas/Environment/Foliage/MI_"
DENSITY = {"full": 2.5, "light": 1.5, "same": 1.0}      # times as much grass; "same" leaves the amount alone

# types of ground with grass on them; stones, litter and weeds in cracks keep their amount
GROUND = (
    "Country_Desert_Dry Country_Desert_Grassy Country_FarmField Country_Grass_Dead Country_Grass_Dry "
    "Country_Grass_DryBrown Country_Grass_Nice Country_Grass_Yard_DrkGreen Dirt_Lawn Grass_Dead "
    "Grass_Dead_Brwn Grass_Dry Grass_Dry_Thin Grass_LghtGrn Grass_Nice Grass_Patchy Grass_Yard "
    "Grass_Yard_DrkGreen Vegas_Desert_Dry Vegas_Desert_Grassy Weeds_Dry").split()
GRASS_MATERIALS = ("Common/Materials/MI_Grass_Base", "Common/Materials/MI_Grass_Foliage_Base")
# materials of leaves: how much of the light shines through. The game mostly uses 0.5 or less.
THROUGH, THROUGH_DRY = 1.1, 0.5
LEAVES = (
    "Ash_Branches BambooPalm BlueSpruce CornPlant_Leaf CornPlant_Leaf_NoWind DragonTree_Leaf Elm_Leaves "
    "Fern HangingFerns Hedge HedgeTile Hedge_03 Hedge_04 MarijuanaPlant Monstera PalmFronds "
    "PalmFronds_Plant PalmFronds_nobend PineBranch Plant_Flowerbed Plant_Geranium Plant_GeraniumLeaves "
    "Plant_PinkFlowers Plant_Potted Plant_Potted_Wind Plant_PurpleFlowers Plant_RedFlowers "
    "Plant_RedFlowers_Wind Plant_WhiteFlowers Plant_YellowFlowers Plant_YellowFlowers_NoWind PottedPalm "
    "Prop_Bush_Ivy_Vines_02 Prop_Bush_Ivy_Vines_04 Prop_Plant_01 Prop_Veg_Grass_01 Prop_Veg_Grass_01_Wind "
    "Prop_fan_palm_leaf_im_01c Prop_fan_palm_leaf_im_01c_Bush Prop_fan_palm_leaf_im_01c_Nowind "
    "Prop_fan_palm_leaf_im_05 Prop_fan_palm_leaf_im_05_nowind RSN_AM_Hedge_Leaf4_D Red_Elm_Leaves "
    "Redwood_Branches ShortElm_Leaves Small_Elm_Leaves StarBush T_nxg_im_plants_06c_Des YuccaFlower "
    "YuccaLeaf YuccaLeaf_Nowind hedgefence nxg_im_banana_palm_01 nxg_im_branches_20 nxg_im_branches_27c "
    "nxg_im_branches_30 nxg_im_branches_30_NoWind nxg_im_branches_31 nxg_im_branches_35 "
    "nxg_im_branches_36e nxg_im_branches_43 nxg_im_branches_44 nxg_im_branches_44_nowind nxg_im_joshua_01 "
    "nxg_im_joshua_03 nxg_im_plants_08 nxg_prop_tree_cedar_leaves_new nxg_prop_tree_fallen_shard "
    "nxg_prop_tree_pine_02_leaves1 nxg_prop_veg_tree_leaf_fir_03_new prop_plant_im_02 "
    "prop_plant_im_02_Wind prop_veg_tree_leaf_olive_small2 woodyhedge woodyhedge_bush").split()
DRY_LEAVES = "Hedge_dry MarijuanaPlant_burned MonsteraStem PalmFronds_Dead PalmFronds_Dry".split()
WATER = "SanAndreas/Environment/MI_Water_SA"
WATER_VALUES = {"Roughness": 0.09, "Metallic": 0.2}     # the game: 0.175 and 0.565
WAVES = "Common/Textures/T_Water_N"                     # 256 x 256 in the game
WAVES_SIZE = 2048
WAVES_SLOPE = 0.11                                      # average slope, a quarter more than in the game


# ------------------------------------------------------------------ cooked properties
def _object_name(p, index):
    return p.text(p.imports[-index - 1][5:7]) if index < 0 else ""


def _elements(p, data, tag):
    """The tagged properties of every struct in an array property."""
    _name, _type, _extra, _tag, start, end = tag
    at = start + 4 + 49                                 # count, then the header of the inner struct
    for _ in range(struct.unpack_from("<i", data, start)[0]):
        tags, at = ue4de._tags(data, at, end, p.names)
        yield tags
    if at != end:
        raise ue4pkg.PackageError("onverwachte soorten gras")


def _is_grass(name):
    return name.startswith(("SM_Clutter_Grass", "SM_Clutter_longGrass", "SM_Grass_")) or (
        name.startswith("MI_Clutter") and "Grass" in name and "Weeds" not in name)


def _names(p, data, tags):
    """Names of the models and materials that one variety uses."""
    out = []
    for tag in tags:
        name, typ, extra, _tag, start, end = tag
        if typ == "ObjectProperty":
            out.append(_object_name(p, struct.unpack_from("<i", data, start)[0]))
        elif name == "Procedural":
            out += _names(p, data, ue4de._tags(data, start, end, p.names)[0])
        elif name == "Meshes" and extra == "StructProperty" and struct.unpack_from("<i", data, start)[0]:
            for inner in _elements(p, data, tag):
                out += _names(p, data, inner)
    return out


def denser(files: tuple, times: float) -> tuple:
    """(uasset, uexp) of a type of ground with this many times as much grass."""
    p = ue4pkg.Package(*files)
    export = p.exports[0]
    data = export["data"]
    out, changed = bytearray(data), 0
    varieties = next((t for t in ue4de._tags(data, 0, len(data), p.names)[0] if t[0] == "Varieties"), None)
    for tags in _elements(p, data, varieties) if varieties else ():
        if not any(map(_is_grass, _names(p, data, tags))):
            continue
        for name, _type, _extra, _tag, start, end in tags:
            if name != "Place":
                continue
            for inner in ue4de._tags(data, start, end, p.names)[0]:
                if inner[0] == "GrassDensity" and inner[5] - inner[4] == 8:      # cooked flag, value
                    old = struct.unpack_from("<f", data, inner[5] - 4)[0]
                    if not 0 <= old < 10000:
                        raise ue4pkg.PackageError("onverwachte soorten gras")
                    struct.pack_into("<f", out, inner[5] - 4, old * times)
                    changed += 1
    if not changed:
        raise ue4pkg.PackageError("onverwachte soorten gras")
    export["data"] = bytes(out)
    return p.write()


SCALARS = "ScalarParameterValues"


def _scalars(p, data):
    """({parameter: position of its value}, tag of the array) of a material instance."""
    tag = next((t for t in ue4de._tags(data, 0, len(data), p.names)[0] if t[0] == SCALARS), None)
    if not tag:
        raise ue4pkg.PackageError("materiaal zonder waarden")
    start, end = tag[4] + 53, tag[5]
    count = struct.unpack_from("<i", data, tag[4])[0]
    if end - start != 33 * count:
        raise ue4pkg.PackageError("materiaal zonder waarden")
    return {ue4de._name(data, start + 33 * i, p.names): start + 33 * i + 13 for i in range(count)}, tag


def with_scalars(files: tuple, values: dict, at_least=False) -> tuple:
    """(uasset, uexp) of a material instance with these scalar values. at_least keeps a value that is already higher."""
    p = ue4pkg.Package(*files)
    export = p.exports[0]
    data = bytearray(export["data"])
    have, (_name, _type, _extra, head, start, end) = _scalars(p, bytes(data))
    new = b""
    for name, value in values.items():
        if name in have:
            if at_least:
                value = max(value, struct.unpack_from("<f", data, have[name])[0])
            struct.pack_into("<f", data, have[name], value)
        else:
            new += struct.pack("<ii", *p.name(name)) + b"\x02" + struct.pack("<if", -1, value) + bytes(16)
    if new:
        count = struct.unpack_from("<i", data, start)[0] + len(new) // 33
        data[end:end] = new
        struct.pack_into("<i", data, start, count)
        struct.pack_into("<i", data, start + 20, end - start - 53 + len(new))        # size in the header of the elements
        struct.pack_into("<i", data, head + 16, end - start + len(new))              # size of the property
    export["data"] = bytes(data)
    return p.write()


def see_through(files: tuple) -> tuple:
    """(uasset, uexp) of a material whose own shaders let light through."""
    p = ue4pkg.Package(*files)
    export = p.exports[0]
    export["data"], _count = ue4shader.translucent_material(export["data"])
    return p.write()


# ------------------------------------------------------------------ water
def waves(size=WAVES_SIZE) -> Image.Image:
    """Seamless relief of wind waves: noise shaped by the spectrum of waves at sea, long ones high and short ones low."""
    f = np.fft.fftfreq(size, 1 / size)
    kx, ky = np.meshgrid(f, f)
    k = np.hypot(kx, ky)
    k[0, 0] = 1
    along = np.abs(kx * 0.25 + ky * 0.97) / k           # the wind blows along the texture, as in the game
    power = np.exp(-(3 / k) ** 2) / k ** 4 * (0.12 + 0.88 * along ** 2) * np.exp(-(k / 520) ** 2)
    surface = np.fft.fft2(np.random.default_rng(7).normal(size=(size, size))) * np.sqrt(power)
    surface[0, 0] = 0
    dx, dy = (np.fft.ifft2(2j * math.pi * n * surface).real for n in (kx, ky))
    scale = WAVES_SLOPE / math.sqrt((dx ** 2 + dy ** 2).mean())
    dx, dy = dx * scale, dy * scale
    up = 1 / np.sqrt(1 + dx ** 2 + dy ** 2)
    normal = np.stack([-dx * up, -dy * up, up], -1)
    return Image.fromarray(((normal * 0.5 + 0.5) * 255).round().astype("uint8")).convert("RGBA")


def water_relief(files: tuple) -> tuple:
    """(uasset, uexp, ubulk) of the relief of the water, with the waves of ModLab."""
    uasset, uexp, ubulk = files
    info = ue4tex.parse(uexp, len(ubulk))
    if info["format"] != "PF_BC5":
        raise ue4tex.TexError("onverwachte texture van het water")
    info["uasset_size"] = len(uasset)
    return ue4tex.rebuild(uasset, uexp, info, waves(), ubulk)


def build(pak, density: str) -> dict:
    """{path: bytes} of everything in the pak, from the base pak of the game."""
    def read(path, *extra):
        return tuple(pak.read(f"{CONTENT}{path}.{ext}") for ext in ("uasset", "uexp", *extra))

    out = {}
    if density != "same":
        for name in GROUND:
            path = f"{CLUTTER}LA_Clutter/GT_{name}"
            out[path] = denser(read(path), DENSITY[density])
    for path in GRASS_MATERIALS:
        out[path] = see_through(read(path))
    leaves = {FOLIAGE + n: THROUGH for n in LEAVES} | {FOLIAGE + n: THROUGH_DRY for n in DRY_LEAVES}
    leaves[CLUTTER + "Meshes/MI_DandelionSeeds"] = THROUGH
    for path, value in leaves.items():
        out[path] = with_scalars(read(path), {"Subsurface Intensity": value}, at_least=True)
    out[WATER] = with_scalars(read(WATER), WATER_VALUES)
    out[WAVES] = water_relief(read(WAVES, "ubulk"))
    return {f"{CONTENT}{path}.{ext}": data for path, parts in out.items()
            for ext, data in zip(("uasset", "uexp", "ubulk"), parts) if data}


# ------------------------------------------------------------------ plugin
def register(app, C):
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except (ue4pak.PakError, ue4pkg.PackageError, ue4de.DEError, ue4tex.TexError, ue4shader.ShaderError, struct.error, KeyError, IndexError) as e:
            raise HTTPException(409, f"de planten en het water van deze gameversie passen niet bij ModLab: {str(e)[:200]}") from None
        except Exception as e:  # noqa: BLE001 - share or pak out of reach: readable message
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    @app.get("/api/gta/nature/sa")
    def info():
        def go():
            f = api().fs()
            game = api().game("sa", f)
            return {"game": game["name"], "pak": PAK_NAME,
                    "installed": bool(game["mods"] and f.find(G.join(game["mods"], PAK_NAME)))}
        return wrap(go)

    @app.post("/api/gta/nature/sa/install")
    def install(body: dict):
        """Make the pak and put it in the game, or take it out with remove. density: full, light or same. dry_run is on by
        default. A backup is made first."""
        remove, density = bool(body.get("remove")), body.get("density", "full")
        if density not in list(DENSITY):
            raise HTTPException(400, "onbekende hoeveelheid gras")

        def go():
            a = api()
            f = a.fs()
            game = a.game("sa", f)
            root = a.root(f)
            mods = game["mods"] or G.join(game["path"], T.MODS)
            target = f.find(G.join(mods, PAK_NAME))
            if remove and not target:
                raise HTTPException(404, "deze planten en dit water staan niet in de game")
            plan = {"game": game["name"], "pak": PAK_NAME, "remove": remove, "running": a.running(f, game)}
            if body.get("dry_run", True):
                return {"dry_run": True, **plan}
            a.refuse_if_running(f, game)
            with lock:
                if not remove:
                    if not game["base_pak"]:
                        raise HTTPException(404, "basis-pak niet gevonden")
                    oodle.available()
                    with closing(f.open(game["base_pak"])) as h:
                        blob = ue4pak.write_pak(build(ue4pak.Pak(h, f.size(game["base_pak"])), density))
                a.refuse_if_running(f, game)
                man = a.backup([G.join(mods, PAK_NAME)[len(root):].lstrip("/")], f"{game['name']}: nature")
                if remove:
                    f.remove(target)
                else:
                    target = target or G.join(mods, PAK_NAME)
                    with G.open_write(f, target) as out:
                        out.write(blob)
                    if f.size(target) != len(blob):
                        raise HTTPException(502, f"controle mislukt na het schrijven (terugzetten: back-up {man['id']})")
            return {"dry_run": False, **plan, "backup": man["id"]}
        return wrap(go)
