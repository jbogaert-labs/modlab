"""Surroundings and cars for San Andreas DE: a softer shore, livelier ground, sharp mirrors, mirror housings in the colour of
the car and better engines. Used by gta_mods.py, which reads the files from the user's own game and writes one pak per part.

Shore, ground and mirror glass get extra instructions in the shaders of the game. The instructions are ModLab's own and stand
below as text. gta_scenery_shaders.json tells for every shader, by the start of its SHA-256, where they go and which registers
hold what. A shader that is not in that list means another version of the game: then nothing is written.
"""
from __future__ import annotations

import functools
import json
import struct
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

from plugins import gta_nature, gta_texcolour, ue4pkg, ue4shader, ue4tex

MATERIALS = "Common/Materials/"
WATER = "SanAndreas/Environment/MI_Water_SA"
# rougher than a mirror, and as much metal as the game itself: less than that makes the sea dull
WATER_VALUES = {"Roughness": 0.09, "Metallic": 0.565}
GROUND = tuple(f"{MATERIALS}MI_Terrain_{name}Base" for name in (
    "Blend_WorldWorld_P_", "Blend_TexWorld_P_", "WorldTile_P_", "Blend_WorldWorld_", "Blend_TexWorld_", "WorldTile_"))
GLASS = MATERIALS + "MI_Vehicle_Mirror_Cube_Base"
# the picture in the mirrors: {texture: (pixels in the game, pixels now, how many times it stands in the file)}
PICTURES = {"Common/Textures/RT_DynamicReflectionWarpedPlane": (512, 1024, 2), "Common/Textures/RT_DynamicReflectionCube": (256, 512, 1)}
CAMERAS = ("Common/Blueprints/BP_DynamicReflectionCapture_WarpedPlane", "Common/Blueprints/BP_DynamicReflectionCapture_Cube")
SIGHT = (5000.0, 10000.0)                   # how far the mirrors look, in cm

# the picture that most cars share for engine, tyres and floor
PARTS = "SanAndreas/Textures/gta3/Vehicles/T_VehicleGeneric256"
# where the engine stands in it: left, right, top, bottom, metal, roughness. The rest of the picture stays as it is, byte for byte
ENGINE = ((.502, .872, .003, .103, .95, .30), (.502, .872, .107, .192, .90, .42), (.502, .872, .197, .308, .80, .50),
          (.877, .998, .118, .363, .90, .36), (.502, .680, .318, .495, .85, .50), (.752, .998, .372, .492, .80, .45))


@functools.lru_cache(1)
def recipes() -> dict:
    return json.loads((Path(__file__).with_name("gta_scenery_shaders.json")).read_text(encoding="utf-8"))


def with_shaders(files: tuple, part: str, change, least: int) -> tuple:
    """(uasset, uexp) of a material: change(program, recipe) for every shader that is in the list of this part."""
    known, p = recipes()[part], ue4pkg.Package(*files)

    def one(dxbc):
        recipe = known.get(ue4shader.name_of(dxbc))
        if recipe is None:
            return None
        program = ue4shader.Program(dxbc)
        change(program, recipe)
        return program.dxbc_of()

    export = p.exports[0]
    export["data"], done = ue4shader.changed_material(export["data"], one, fresh=True)
    if done != least:
        raise ue4shader.ShaderError(f"{done} van {least} shaders herkend")
    return p.write()


# ------------------------------------------------------------------ shore
# T0..T7 scratch, T7.x water behind the surface, T7.zw place on the screen. RAY = place seen from the camera, WP = place in
# the world, DIVE = distance through the water. DEPTH reads the depth of the scene, NOISE and FROTH two pictures of the material.
SHORE = """
div T0.w, T7.x, DIVE
mul T1.x, -RAY.z, T0.w
lt T1.y, l(0), -RAY.z
// slope of the bottom over a wider piece of the picture: sand on sand does not flicker, and people, boats and walls do not count
div T2.xyz, RAY.xyzx, DIVE
deriv_rtx_coarse T3.xyz, T2.xyzx
deriv_rty_coarse T4.xyz, T2.xyzx
mul T5.w, cb0[130].x, l(0.012)
mul T3.xyz, T3.xyzx, T5.wwww
mul T4.xyz, T4.xyzx, T5.wwww
// look towards the middle of the screen, then nothing falls outside its edge
add T1.zw, T7.zzzw, -cb0[66].wwwz
// the other side is fine too, except close to the edge: a pole or a swimmer next to it then does not count
mul T9.zw, |cb0[66].xxxy|, l(0.93,0.93,0.93,0.93)
lt T9.zw, |T1.zzzw|, T9.zzzw
lt T1.zw, T1.zzzw, l(0,0,0,0)
movc T1.zw, T1.zzzw, l(1,1,1,1), l(-1,-1,-1,-1)
deriv_rtx_coarse T0.xy, T7.zwzz
deriv_rty_coarse T0.zw, T7.zzzw
mul T0.xyzw, T0.xyzw, T5.wwww
mad T8.xy, -T0.xyxx, T1.zzzz, T7.zwzz
mad T8.zw, -T0.zzzw, T1.wwww, T7.zzzw
DEPTH T9.x, T8.xyxx
DEPTH T9.y, T8.zwzz
mad T8.xy, T9.xyxx, cb0[65].xxxx, cb0[65].yyyy
mad T9.xy, T9.xyxx, cb0[65].zzzz, -cb0[65].wwww
div T9.xy, l(1,1,1,1), T9.xyxx
add T9.xy, T9.xyxx, T8.xyxx
mad T0.xy, T0.xyxx, T1.zzzz, T7.zwzz
mad T0.zw, T0.zzzw, T1.wwww, T7.zzzw
DEPTH T6.x, T0.xyxx
DEPTH T6.y, T0.zwzz
mad T0.xy, T6.xyxx, cb0[65].xxxx, cb0[65].yyyy
mad T6.xy, T6.xyxx, cb0[65].zzzz, -cb0[65].wwww
div T6.xy, l(1,1,1,1), T6.xyxx
add T6.xy, T6.xyxx, T0.xyxx
add T6.z, T7.x, DIVE
mul T0.xyz, T2.xyzx, T6.zzzz
mad T8.xyz, -T3.xyzx, T1.zzzz, T2.xyzx
mad T8.xyz, T8.xyzx, T9.xxxx, -T0.xyzx
mad T3.xyz, T3.xyzx, T1.zzzz, T2.xyzx
mad T3.xyz, T3.xyzx, T6.xxxx, -T0.xyzx
lt T8.w, |T8.z|, |T3.z|
and T8.w, T8.w, T9.z
movc T3.xyz, T8.wwww, T8.xyzx, T3.xyzx
mad T8.xyz, -T4.xyzx, T1.wwww, T2.xyzx
mad T8.xyz, T8.xyzx, T9.yyyy, -T0.xyzx
mad T4.xyz, T4.xyzx, T1.wwww, T2.xyzx
mad T4.xyz, T4.xyzx, T6.yyyy, -T0.xyzx
lt T8.w, |T8.z|, |T4.z|
and T8.w, T8.w, T9.w
movc T4.xyz, T8.wwww, T8.xyzx, T4.xyzx
mul T5.xyz, T3.yzxy, T4.zxyz
mad T5.xyz, T3.zxyz, -T4.yzxy, T5.xyzx
dp3 T5.w, T5.xyzx, T5.xyzx
max T5.w, T5.w, l(1e-12)
rsq T5.w, T5.w
mul T5.z, |T5.z|, T5.w
mad_sat T5.x, T5.z, l(12), l(-10.6)
and T5.x, T5.x, T1.y
mad_sat T1.z, DIVE, l(-0.0000333), l(2)
mul T5.x, T5.x, T1.z
// noise of 5 m and 20 m
mul T2.xy, WP.xyxx, l(0.00022,0.00022,0,0)
NOISE T2.z, T2.xyxx
mul T2.xy, WP.xyxx, l(0.00006,0.00006,0,0)
NOISE T2.w, T2.xyxx
mad_sat T2.z, T2.z, l(1.67), l(-0.33)
// the line of the water: always a bit ragged, and it breathes with the waves; height in cm
mul T3.x, T2.w, l(14)
mad T3.x, TIME, l(0.7), T3.x
sincos T3.x, null, T3.x
mad T3.x, T3.x, l(12), l(12)
mad T3.x, T2.z, l(50), T3.x
add T4.x, T1.x, -T3.x
mad_sat T4.y, T4.x, l(0.1667), l(0)
// rolling lines of foam
mul T3.y, T2.w, l(2)
mad T3.y, T1.x, l(0.016667), T3.y
mad T3.y, TIME, l(0.16), T3.y
frc T3.y, T3.y
add T3.y, -T3.y, l(1)
mul T3.z, T3.y, T3.y
mul T3.y, T3.z, T3.y
mad_sat T3.z, T1.x, l(-0.004), l(1)
mul T3.y, T3.y, T3.z
mad_sat T3.z, T4.x, l(0.1), l(0)
mul T3.y, T3.y, T3.z
// foam at the edge, and a thin rest on the wet sand
mul T3.z, T4.x, l(-0.16)
exp T3.z, T3.z
mad_sat T3.w, T4.x, l(0.0333), l(1)
mul T3.w, T3.w, l(0.32)
lt T4.z, T4.x, l(0)
movc T3.z, T4.z, T3.w, T3.z
mul T3.z, T3.z, l(1.1)
mad_sat T3.z, T3.y, l(1), T3.z
mul T2.xy, WP.xyxx, l(0.0024,0.0024,0,0)
mad T2.xy, TIME, l(0.004,0.007,0,0), T2.xyxx
FROTH T1.w, T2.xyxx
mad T4.w, T3.z, l(1.25), T1.w
mad_sat T4.w, T4.w, l(1.6), l(-1.6)
mad T1.w, T1.w, l(0.6), l(0.4)
mul T4.w, T4.w, T1.w
mul_sat T3.w, T3.z, l(4)
mul T4.w, T4.w, T3.w
// cover: wet sand, clear where it is shallow, foam
mul_sat T6.x, T1.x, l(0.04)
mul T6.x, T6.x, l(0.5)
mad_sat T6.y, T4.x, l(0.00909), l(0)
mad T6.y, T6.y, l(0.55), l(0.45)
mad T6.y, COVER, T6.y, -T6.x
mad T6.x, T4.y, T6.y, T6.x
add T6.y, -T6.x, l(0.92)
mad T6.x, T4.w, T6.y, T6.x
// on poles, legs and walls: half clear just under water
mad_sat T6.y, T1.x, l(0.0125), l(0.25)
add T6.y, T6.y, l(-1)
and T6.z, T1.z, T1.y
mad T6.y, T6.y, T6.z, l(1)
mul T6.y, T6.y, COVER
add T6.x, T6.x, -T6.y
mad_sat COVER, T5.x, T6.x, T6.y
// colour
add T6.xyz, COLOUR.xyzx, l(-0.05,-0.035,-0.022,0)
mad T6.xyz, T4.yyyy, T6.xyzx, l(0.05,0.035,0.022,0)
add T0.xyz, -T6.xyzx, l(0.88,0.90,0.90,0)
mad T6.xyz, T4.wwww, T0.xyzx, T6.xyzx
add T6.xyz, T6.xyzx, -COLOUR.xyzx
mad_sat COLOUR.xyz, T5.xxxx, T6.xyzx, COLOUR.xyzx
// metal and roughness
add T6.x, -T4.w, l(1)
mul T6.x, T6.x, T4.y
mad T6.x, METAL, T6.x, -METAL
mad_sat METAL, T5.x, T6.x, METAL
add T6.x, ROUGH, l(-0.22)
mad T6.x, T4.y, T6.x, l(0.22)
add T6.y, -T6.x, l(0.7)
mad T6.x, T4.w, T6.y, T6.x
add T6.x, T6.x, -ROUGH
mad_sat ROUGH, T5.x, T6.x, ROUGH
"""
# the reflection of the sky on the water turned purple: green follows red and blue
SCREEN = """
min T6.x, IMAGE.x, IMAGE.z
add T6.x, T6.x, -IMAGE.y
max T6.x, T6.x, l(0)
mad IMAGE.y, T6.x, l(0.9), IMAGE.y
"""


def filled(text: str, words: dict) -> str:
    """The text with the registers of one shader."""
    for word, register in words.items():
        text = text.replace(word, register)
    return text


def shore(program, recipe):
    program.reserve(10)
    text = filled(SHORE, {"RAY": "r1", "WP": "r2", "DIVE": "r0.w", "TIME": "cb0[142].z", "COVER": recipe["cover"][1],
                          "COLOUR": recipe["colour"], "METAL": recipe["metal"], "ROUGH": recipe["rough"]})
    pictures = {"NOISE": (recipe["noise"], "y"), "FROTH": (recipe["froth"], "y"), "DEPTH": (recipe["depth"], "x")}
    words = []
    for line in text.splitlines():
        name = line.split(" ", 1)[0]
        if name in pictures:
            index, channel = pictures[name]
            to, where = line[len(name):].split(",")
            words += program.sample(index, to.strip(), where.strip(), one=channel)
        else:
            words += program.lines(line)
    program.after(recipe["depth"] - 1, program.lines("mov T7.zw, r0.xxxy"))
    program.after(recipe["behind"][0], program.lines(f"mov T7.x, {recipe['behind'][1]}"))
    program.after(recipe["cover"][0], words)
    at, image = recipe["screen"]
    program.after(at, program.lines(filled(SCREEN, {"IMAGE": image})))
    # reflections stop closer to the edge of the screen instead of fading over a fifth of it
    if sum(program.change(i, {5: 12, -4: -11}) for i in recipe["edges"]) != 8:
        raise ue4shader.ShaderError("onverwachte shader")


# ------------------------------------------------------------------ grass, sand, earth and rock
# T4 = (drift of the colour, where the second picture shows); per layer T6 = (natural, mix, grass, average light) and
# T7 = (place of the turned picture, place of the coarse one). Only what is yellow or green by itself is touched.
NOISES = ((.28444, "x", "T4.y", "0.13,0.71"), (.06244, "y", "T0.w", "0.31,0.17"), (.0148, "x", "T1.w", "0.77,0.43"), (.1113, "x", "T2.w", "0.53,0.29"))
DRIFT = """
mul T4.x, T4.y, l(0.35)
mad T4.x, T0.w, l(0.8), T4.x
mad T4.x, T1.w, l(0.7), T4.x
mad T4.x, T2.w, l(0.6), T4.x
mad T4.x, T4.x, l(6.5), l(-7.592)
mad_sat T4.y, T4.y, l(8.3333), l(-3.6667)
mad T4.z, T4.y, l(-2), l(3)
mul T4.y, T4.y, T4.y
mul T4.y, T4.y, T4.z
mad_sat T4.z, POSITION.w, l(-0.0000125), l(1.5)
mul T4.x, T4.x, T4.z
mul T4.z, NORMAL.z, NORMAL.z
mad_sat T4.z, T4.z, l(5), l(-0.5)
mul T4.y, T4.y, T4.z
"""
KIND = """
max T0.w, T0.x, T0.y
max T0.w, T0.w, l(0.0001)
min T1.x, T0.x, T0.y
add T1.x, T1.x, -T0.z
div T1.x, T1.x, T0.w
mad_sat T1.x, T1.x, l(20), l(-1.8)
mad T1.y, T1.x, l(-2), l(3)
mul T1.x, T1.x, T1.x
mul KINDS.x, T1.x, T1.y
add T1.x, T0.y, -T0.x
div T1.x, T1.x, T0.w
mad_sat T1.x, T1.x, l(6.6667), l(0.2)
mad T1.y, T1.x, l(-2), l(3)
mul T1.x, T1.x, T1.x
mul KINDS.z, T1.x, T1.y
mul KINDS.y, T4.y, KINDS.x
dp3 KINDS.w, T0.xyzx, l(0.3,0.59,0.11,0)
max KINDS.w, KINDS.w, l(0.0001)
// turned by the angle of a 3-4-5 triangle, and once nine times as large
dp2 PLACES.x, PLACE, l(0.8,-0.6,0,0)
dp2 PLACES.y, PLACE, l(0.6,0.8,0,0)
add PLACES.xy, PLACES.xyxx, l(0.37,0.61,0,0)
dp2 PLACES.z, PLACE, l(0.066,-0.088,0,0)
dp2 PLACES.w, PLACE, l(0.088,0.066,0,0)
"""
RELIEF = """
dp2 T1.x, T0.xyxx, l(0.8,0.6,0,0)
dp2 T1.y, T0.xyxx, l(-0.6,0.8,0,0)
add T1.xy, T1.xyxx, l(-0.2,0.4,0,0)
mul T1.xy, T1.xyxx, KINDS.yyyy
add T1.z, -KINDS.y, l(1)
mad BUMPS.PARTS, BUMPS.xyzw, T1.zzzz, T1.ORDER
"""
TINT = """
add T0.xyz, T0.xyzx, -COLOUR.xyzx
mad COLOUR.xyz, T0.xyzx, KINDS.yyyy, COLOUR.xyzx
dp3 T1.x, T1.xyzx, l(0.3,0.59,0.11,0)
div T1.x, T1.x, KINDS.w
max T1.x, T1.x, l(0.5)
min T1.x, T1.x, l(1.7)
add T1.x, T1.x, l(-1)
mul T1.y, KINDS.x, l(0.45)
mad T1.x, T1.x, T1.y, l(1)
mul COLOUR.xyz, COLOUR.xyzx, T1.xxxx
// grass drier or fuller, sand lighter or darker
mul_sat T0.x, T4.x, l(1)
mul_sat T0.y, -T4.x, l(1)
mul T2.xyz, T0.xxxx, l(0.17,0.16,0.14,0)
mad T2.xyz, T0.yyyy, l(-0.20,-0.225,-0.25,0), T2.xyzx
mul T3.xyz, T0.xxxx, l(0.40,0.20,0.10,0)
mad T3.xyz, T0.yyyy, l(-0.24,-0.16,-0.20,0), T3.xyzx
add T3.xyz, T3.xyzx, -T2.xyzx
mad T2.xyz, T3.xyzx, KINDS.zzzz, T2.xyzx
mul T2.xyz, T2.xyzx, KINDS.xxxx
add T2.xyz, T2.xyzx, l(1,1,1,0)
mul COLOUR.xyz, COLOUR.xyzx, T2.xyzx
"""


def ground(program, recipe):
    program.reserve(6 + 2 * len(recipe["layers"]))
    drift = []
    for scale, channel, to, shift in NOISES:
        drift += program.lines(f"mad T3.xy, {recipe['world']}, l({scale},{scale},0,0), l({shift},0,0)")
        drift += program.sample(recipe["noise"], "T3.xyz", "T3.xyxx", bias=0) + program.lines(f"mov {to}, T3.{channel}")
    drift += program.lines(filled(DRIFT, {"POSITION": recipe["position"], "NORMAL": recipe["normal"]}))
    for i, (relief, colour, place, bumps, parts, base) in enumerate(recipe["layers"]):
        kinds, places = f"T{6 + 2 * i}", f"T{7 + 2 * i}"
        words = {"PLACES": places, "KINDS": kinds, "PLACE": place, "BUMPS": bumps, "PARTS": parts, "COLOUR": base,
                 "ORDER": "".join("xy"[parts.index(c)] if c in parts else "x" for c in "xyzw")}
        program.after(relief, (drift if i == 0 else []) + program.sample(colour, "T0.xyz", place, level=14)
                      + program.lines(filled(KIND, words)) + program.sample(relief, "T0.xy", f"{places}.xyxx")
                      + program.lines(filled(RELIEF, words)))
        program.after(colour, program.sample(colour, "T0.xyz", f"{places}.xyxx") + program.sample(colour, "T1.xyz", f"{places}.zwzz")
                      + program.lines(filled(TINT, words)))


# ------------------------------------------------------------------ mirrors
def glass(program, recipe):
    """The picture goes to the light of the glass itself, without a tint; the glass below it is almost black."""
    program.reserve(1)
    at, image = recipe["image"]
    program.after(at, program.lines(f"mul T0.xyz, {image}.xyzx, l(0.85,0.85,0.85,0)"))
    program.after(recipe["colour"], program.lines(f"mov {recipe['light']}.xyz, T0.xyzx\nmul {image}.xyz, {image}.xyzx, l(0.02,0.02,0.02,0)"))


def swapped(files: tuple, old: bytes, new: bytes, times: int) -> tuple:
    uasset, uexp = files
    if uexp.count(old) != times:
        raise ue4pkg.PackageError("de spiegels hebben een onbekende indeling")
    return uasset, uexp.replace(old, new)


# ------------------------------------------------------------------ engines
def engine_pictures(colour, relief, shine) -> tuple:
    """The three pictures as arrays, with the engine as metal: lighter, deeper relief, clean edges and dirt in the corners."""
    colour, relief, shine = (np.array(a, np.float32) for a in (colour, relief, shine))
    n = len(colour)
    size = n / 2048                             # the recipe was made on the HD version
    grain = np.random.default_rng(5).normal(size=(n, n))
    fine, spots = (gaussian_filter(grain, sigma * size, mode="wrap") for sigma in (1.1, 12))
    fine, spots = fine / fine.std(), spots / spots.std()
    for left, right, top, bottom, metal, rough in ENGINE:
        at = slice(int(top * n), int(bottom * n)), slice(int(left * n), int(right * n))
        light = colour[at][..., :3].mean(-1) / 255

        def soft(sigma, light=light):
            return gaussian_filter(light, sigma * size, mode="nearest")

        edge, dirt = soft(1.2) - soft(10), np.clip((soft(30) - soft(6)) * 3, 0, 1)
        a = (colour[at][..., :3] / 255) ** .72
        a = (a + (edge * .35)[..., None] * (.4 + a)) * (1 - .35 * dirt[..., None])
        colour[at][..., :3] = np.clip(a * (1 + .05 * fine[at] + .03 * spots[at])[..., None], 0, 1) * 255
        down, across = np.gradient(soft(1.3) * 1.3 + soft(5) * 1.6 + fine[at] * .007)
        slope = (relief[at][..., :2] / 127.5 - 1) * 2 - np.stack([across, down], -1) * 3.5 * size
        steep = np.linalg.norm(slope, axis=-1, keepdims=True)
        relief[at][..., :2] = (slope * np.minimum(1, .8 / np.maximum(steep, 1e-6)) + 1) * 127.5
        shine[at][..., 0] = metal * 255 * np.clip(.55 + light * 2, 0, 1)
        dark = np.clip(.15 - light, 0, 1)
        shine[at][..., 1] = np.clip(rough + .35 * dirt - .3 * edge + .04 * spots[at] + .02 * fine[at] + dark, .18, .95) * 255
    return colour, relief, shine


def only_engine(files: tuple, info: dict, picture) -> tuple:
    """(uasset, uexp, ubulk) with the new picture on the places of the engine; every other block is copied."""
    uasset, uexp, ubulk = files
    out = {"uexp": bytearray(uexp), "ubulk": bytearray(ubulk or b"")}
    image = Image.fromarray(np.clip(picture + .5, 0, 255).astype(np.uint8), "RGBA")
    block = ue4tex.mip_bytes(info["format"], 4, 4)
    for k, m in enumerate(info["mips"]):
        w, h = m["w"], m["h"]
        if min(w, h) < 16:
            break
        if image.size != (w, h):
            image = gta_texcolour.smaller(image, (w, h))
        new = np.frombuffer(gta_texcolour.encode(image, info["format"]), np.uint8).reshape(h // 4, w // 4, block)
        old = np.frombuffer(ue4tex.mip_data(uexp, info, ubulk, k), np.uint8).reshape(new.shape).copy()
        for left, right, top, bottom, *_ in ENGINE:
            at = slice(int(top * h) // 4, -(-int(bottom * h) // 4)), slice(int(left * w) // 4, -(-int(right * w) // 4))
            old[at] = new[at]
        out[m["where"]][m["pos"]:m["pos"] + m["size"]] = old.tobytes()
    return uasset, bytes(out["uexp"]), bytes(out["ubulk"]) or None


# ------------------------------------------------------------------ paks: {path: (uasset, uexp, ubulk)}
def shore_files(read) -> dict:
    return {WATER: gta_nature.with_scalars(with_shaders(read(WATER), "shore", shore, 28), WATER_VALUES)}


def ground_files(read) -> dict:
    return {path: with_shaders(read(path), "ground", ground, 16) for path in GROUND}


def mirror_files(read) -> dict:
    def pixels(n):                          # an enum of one byte and its flag stand before the size
        return b"\x04" + bytes(8) + struct.pack("<i", n)

    out = {path: swapped(read(path), pixels(old), pixels(new), times) for path, (old, new, times) in PICTURES.items()}
    out |= {path: swapped(read(path), *(struct.pack("<f", v) for v in SIGHT), 1) for path in CAMERAS}
    return out | {GLASS: with_shaders(read(GLASS), "glass", glass, 10)}


def engine_files(read) -> dict:
    """The best version there is: an HD pack in the game goes before the picture of the game itself."""
    paths = [read.paths[f"{PARTS}_{kind}".lower()] for kind in ("BC", "N", "P")]
    files = [read(path, True, mods=True) for path in paths]
    infos = [ue4tex.parse(f[1], len(f[2]) if f[2] else None) for f in files]
    if any(not i.get("writable") or i["width"] != i["height"] or i["width"] % 16 for i in infos):
        raise ue4tex.TexError("de motorplaat heeft een onbekende indeling")
    side = infos[0]["width"]
    images = [ue4tex.decode(f[1], i, f[2]).convert("RGBA") for f, i in zip(files, infos)]
    new = engine_pictures(*(im if im.width == side else im.resize((side, side), Image.LANCZOS) for im in images))
    out = {}
    for path, f, i, a in zip(paths, files, infos, new):
        if i["width"] != side:
            image = Image.fromarray(np.clip(a + .5, 0, 255).astype(np.uint8), "RGBA").resize((i["width"], i["height"]), Image.LANCZOS)
            a = np.asarray(image, np.float32)
        out[path] = only_engine(f, i, a)
    return out
