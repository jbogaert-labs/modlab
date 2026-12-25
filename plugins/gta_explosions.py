"""Subplugin GTA Trilogy: new explosions for GTA III, Vice City and San Andreas DE.

The three games have the same files for explosions, so they share one recipe.

ModLab ships its own fire and smoke in assets/gta-explosions: pictures of a gas simulation made for ModLab, 8 x 8 on a
sheet. Installing reads the explosions (FX_splode_*) and the debris (FX_debris_*) of the user's own game, gives them these
pictures, more sparks and debris, a light and a shock wave, and writes one pak of its own in ~mods. The game's files stay
untouched: removing the pak brings the original explosions back. ModLab contains no files of the game.
"""
from __future__ import annotations

import struct
import threading
from contextlib import closing
from pathlib import Path

import numpy as np
from fastapi import HTTPException
from fastapi.responses import FileResponse
from PIL import Image

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins import oodle
from plugins import ue4de
from plugins import ue4fx
from plugins import ue4pak
from plugins import ue4pkg
from plugins import ue4tex

ID = "gta_explosions"
NAME = "GTA Explosions"
SCRIPT = ""
OPS = []

PAK_NAME = "983-ModLab-Explosions_P.pak"
ASSETS = Path(__file__).resolve().parent.parent / "assets" / "gta-explosions"
CONTENT = "Gameface/Content/"
EFFECTS = "Common/Effects/Explosions/"
MATERIALS = "Common/Effects/Materials/"
SHEET = "Common/Textures/Effects/T_ExplosionSheet_01_VGD_BC"      # template for the header of a new texture
OWN = "Common/Effects/ModLab/"
SHEETS = {"FireA": "fire-a.webp", "FireB": "fire-b.webp", "SootA": "soot-a.webp", "SootB": "soot-b.webp", "Smoke": "smoke.webp"}
SIZES = {"FX_splode_car": (0.75, 220, 0.30), "FX_splode_large": (0.88, 280, 0.33), "FX_splode_small": (0.45, 100, 0.22)}
DEBRIS = ("FX_debris_road", "FX_debris_grass", "FX_debris_mud", "FX_debris_sand")

# modules of FX_splode_car that are copied, by export number
CAR = {16: "GTABounceFloor", 26: "ParticleModuleAccelerationDrag", 32: "ParticleModuleColorOverLife",
       34: "ParticleModuleColorOverLife", 37: "ParticleModuleLifetime", 39: "ParticleModuleLifetime",
       40: "ParticleModuleLight", 45: "ParticleModuleLight", 46: "ParticleModuleLocation", 47: "ParticleModuleLocation",
       54: "ParticleModuleLocationPrimitiveCylinder", 59: "ParticleModuleRequired", 61: "ParticleModuleRequired",
       78: "ParticleModuleSize", 80: "ParticleModuleSize", 82: "ParticleModuleSizeScale", 83: "ParticleModuleSizeScale",
       89: "ParticleModuleSpawn", 91: "ParticleModuleSpawn", 92: "ParticleModuleSubUV", 98: "ParticleModuleVelocity",
       100: "ParticleModuleVelocity", 106: "ParticleSpriteEmitter", 108: "ParticleSpriteEmitter", 109: "ParticleSystem"}
ROAD = {11: "ParticleModuleAccelerationDrag", 20: "ParticleModuleLifetime", 35: "ParticleModuleSize",
        39: "ParticleModuleSpawn", 43: "ParticleModuleVelocity", 44: "ParticleModuleVelocity", 47: "ParticleSpriteEmitter"}
OWNER_SCALE = 82            # keeps an explosion the same size on a small and a large vehicle

STEPS = np.linspace(0, 1, 128)      # points of a curve over the life of a particle
BURN = 2.7                          # seconds until the last picture of the fire
FIRE_LIFE = 3.3
SMOKE_START, SMOKE_LIFE = 1.3, 3.9


def curve(t, values):
    """Values spread evenly over 0..1, read at t."""
    return np.interp(t, np.linspace(0, 1, len(values)), values)


def picture(t):
    """Picture of the fire (0-63) after t seconds: fast at first, then slower."""
    return np.minimum(63 * (1 - (1 - np.minimum(t / BURN, 1)) ** 1.25), 62.99)


def growth(t):
    return 1 + 0.10 * np.minimum(t, BURN) / BURN + np.maximum(t - BURN, 0) * 0.07


# ------------------------------------------------------------------ textures and materials
def ring():
    """The shock wave: a soft ring. Its colour is not used, only where it bends the picture."""
    y, x = np.mgrid[0:512, 0:512].astype(np.float32)
    r = np.hypot(x - 255.5, y - 255.5) / 256
    alpha = np.exp(-((r - 0.82) / 0.055) ** 2) * (r < 0.985)
    return Image.fromarray(np.dstack([np.full((512, 512, 3), 200, np.uint8), (alpha * 255).astype(np.uint8)]), "RGBA")


def texture(template: tuple, path: str, image) -> dict:
    """{extension: bytes} of a new texture /Game/<path>, with the header of the texture `template` (uasset, uexp, ubulk)."""
    uasset, uexp, ubulk = template
    info = ue4tex.parse(uexp, len(ubulk))
    if not info["layout"]["flags"][0] & ue4tex.F_NO_FIXUP:
        raise ue4tex.TexError("onverwachte opslag van de texture")
    package = ue4pkg.Package(uasset, uexp)
    ue4fx.rename_package(package, "/Game/" + SHEET, "/Game/" + path)
    # always fully loaded: an explosion comes without warning
    tag = ue4fx.Props(package).bool("NeverStream", True)
    package.exports[0]["data"] = tag + package.exports[0]["data"]
    new_uasset, new_uexp = package.write()
    # positions in the file moved along with the longer header and the added property
    moved, data = len(new_uasset) - len(uasset) + len(tag), bytearray(new_uexp)
    at = info["layout"]["head"] + len(tag) + 8
    struct.pack_into("<q", data, at, struct.unpack_from("<q", data, at)[0] + moved)
    for mip in info["mips"]:
        if mip["where"] == "uexp":
            at, was = mip["pos"] + len(tag) - 8, info["uasset_size"] + mip["pos"]
            if struct.unpack_from("<q", data, at)[0] != was:
                raise ue4tex.TexError("onverwachte plaats van een mip")
            struct.pack_into("<q", data, at, was + moved)
    data = bytes(data)
    built = ue4tex.rebuild(new_uasset, data, ue4tex.parse(data, len(ubulk)), image, ubulk)
    return {ext: d for ext, d in zip(("uasset", "uexp", "ubulk"), built) if d}


def materials(read) -> dict:
    """{path: (uasset, uexp)} of ModLab's materials: copies of three of the game with other pictures and values."""
    fire = {"ColorMult": 1.0, "DepthFade": 3000.0, "PremultAlpha": 1.4, "RefractionDepthBias": 0.0}
    # the game exposes the night about four times as long as the day: little light of its own keeps smoke dark at night
    smoke = ({"FadeDistance": 100.0, "PremultAlpha": 1.4, "RefractionDepthBias": 0.0},
             {"AlbedoMult": (0.12, 0.12, 0.12, 1.0), "EmissiveMult": (0.012, 0.012, 0.012, 0.0)})
    recipe = {"FireA": ("MI_explosion_molotov_fireball6", fire), "FireB": ("MI_explosion_molotov_fireball6", fire),
              "SootA": ("MI_tank_fire_smoke", *smoke), "SootB": ("MI_tank_fire_smoke", *smoke),
              "Smoke": ("MI_tank_fire_smoke", *smoke),
              "Shock": ("MI_carExhaust_distortion", {"DistortPower": 16.0, "RefractionDepthBias": 0.0})}
    out = {}
    for name, (source, *values) in recipe.items():
        path = f"{OWN}MI_ML_{name}"
        out[path] = ue4fx.material(*read(MATERIALS + source), f"/Game/{MATERIALS}{source}", f"/Game/{path}",
                                   f"/Game/{OWN}T_ML_{name}_BC", *values)
    return out


# ------------------------------------------------------------------ explosions
def explosion(car: tuple, name: str, size: float, sparks: int, light: float) -> tuple:
    """(uasset, uexp) of explosion `name`, built from FX_splode_car. size: 1 = fire of 11.5 metres."""
    fx = ue4fx.Effect(*car)
    fx.expect(CAR)
    whole = dict(DistributeOverNPoints=None, DistributeThreshold=None, bApplyOwnerScale=None)

    def cloud(label, texture_name, width, height, place, life, delay, image, colour, alpha, scale, extra=()):
        """One large animated picture that rises slowly."""
        rectangle = {} if width == height else {"ScreenAlignment": fx.enum("ScreenAlignment", "EParticleScreenAlignment", "PSA_Rectangle")}
        required = fx.required(59, f"/Game/{OWN}MI_ML_{texture_name}", EmitterDelay=fx.float("EmitterDelay", delay), **rectangle)
        modules = [
            fx.new(37, Lifetime=fx.fixed("Lifetime", life)),
            fx.new(78, StartSize=fx.fixed("StartSize", [width * size, height * size, width * size])),
            fx.new(98, StartVelocity=fx.fixed("StartVelocity", [0, 0, 18 * size])),
            fx.new(47, StartLocation=fx.fixed("StartLocation", [v * size for v in place]), **whole),
            fx.new(32, ColorOverLife=fx.fixed("ColorOverLife", colour), AlphaOverLife=fx.over_life("AlphaOverLife", alpha)),
            fx.new(83, SizeScale=fx.over_life("SizeScale", np.repeat(scale[:, None], 3, 1))),
            OWNER_SCALE,
            fx.new(92, SubImageIndex=fx.over_life("SubImageIndex", image)), *extra]
        return fx.emitter(106, label, required, 89, 1, modules)

    def soot(label, texture_name, width, place, delay, gone, extra=()):
        """The dark smoke in the fire. It makes way for the smoke that stays behind."""
        t = STEPS * gone[1]
        alpha = np.clip((gone[1] - t) / (gone[1] - gone[0]), 0, 1)
        return cloud(label, texture_name, width, width, place, gone[1], delay, picture(t), [1, 1, 1], alpha, growth(t), extra)

    def fire(label, texture_name, width, place, delay):
        t = STEPS * FIRE_LIFE
        return cloud(label, texture_name, width, width, place, FIRE_LIFE, delay, picture(t), [2.1, 1.25, 0.68],
                     np.clip((FIRE_LIFE - t) / 0.5, 0, 1), growth(t))

    def smoke():
        """What stays: one sharp cloud that breaks up into shreds."""
        t = STEPS * SMOKE_LIFE
        alpha = np.clip(t / 0.5, 0, 1) * np.clip((SMOKE_LIFE - t) / 1.4, 0, 1)
        image = np.minimum(64 * (1 - (1 - STEPS) ** 1.6), 62.99)
        return cloud("ml_smoke", "Smoke", 1150 * SMOKE_WIDTH, 1150 * SMOKE_HEIGHT, (-30, -20, 485), SMOKE_LIFE, SMOKE_START,
                     image, [1, 1, 1], alpha, growth(t + SMOKE_START))

    def lamp():
        life = 3.0
        t = STEPS * life
        glow = curve(np.minimum(t / 2.8, 1), [1, 0.8, 0.55, 0.42, 0.33, 0.25, 0.18, 0.12, 0.06, 0.02, 0])
        glow = glow * (1 + 0.13 * np.sin(t * 41) * np.sin(t * 23))
        return fx.new(40, bEnabled=None, ColorScaleOverLife=fx.fixed("ColorScaleOverLife", [30, 14, 4.5]),
                      BrightnessOverLife=fx.over_life("BrightnessOverLife", glow * light),
                      RadiusScale=fx.fixed("RadiusScale", 2.6),
                      VolumetricScatteringIntensity=fx.float("VolumetricScatteringIntensity", 5))

    def burst(label, material, life, width, height, colour, alpha, scale=None):
        """A square in the middle that is there for a moment: the flash and the shock wave."""
        modules = [
            fx.new(39, Lifetime=fx.fixed("Lifetime", life)),
            fx.new(80, StartSize=fx.fixed("StartSize", [width * size] * 3)),
            fx.new(47, StartLocation=fx.fixed("StartLocation", [0, 0, height * size]), **whole),
            fx.new(34, ColorOverLife=fx.fixed("ColorOverLife", colour), AlphaOverLife=fx.over_life("AlphaOverLife", alpha))]
        if scale is not None:
            modules.append(fx.new(83, SizeScale=fx.over_life("SizeScale", np.repeat(scale[:, None], 3, 1))))
        return fx.emitter(108, label, fx.required(61, material, ScreenAlignment=None), 91, 1, [*modules, OWNER_SCALE])

    def shower(label, count, thin, long, sideways, up, life, lamps=0.0):
        """Glowing pieces, drawn as lines in the direction they fly, that bounce on the ground."""
        colour = np.c_[curve(STEPS, [15, 12, 9, 5]), curve(STEPS, [7.5, 5, 2.6, 0.9]), curve(STEPS, [2, 0.8, 0.2, 0])]
        modules = [
            fx.new(39, Lifetime=fx.between("Lifetime", *life)),
            fx.new(80, StartSize=fx.between("StartSize", [thin[0], long[0], thin[0]], [thin[1], long[1], thin[1]])),
            fx.new(100, StartVelocity=fx.between("StartVelocity", [-sideways, -sideways, up[0]], [sideways, sideways, up[1]])),
            fx.new(46, StartLocation=fx.between("StartLocation", [-110 * size, -110 * size, 0], [110 * size, 110 * size, 120 * size])),
            fx.new(34, ColorOverLife=fx.over_life("ColorOverLife", colour), AlphaOverLife=fx.over_life("AlphaOverLife", (1 - STEPS) ** 0.7)),
            fx.new(26, DragCoefficientRaw=fx.fixed("DragCoefficientRaw", 0.55))]
        if lamps:
            modules.append(fx.new(45, SpawnFraction=fx.float("SpawnFraction", lamps)))
        return fx.emitter(108, label, fx.required(61, flash_material), 91, count, [*modules, 54, 16])

    flash_material = f"/Game/{MATERIALS}MI_camflash_sphere"
    back, front = (880, (75, 60, 315), 0.1), (1150, (-30, -20, 435), 0.0)
    reach = min(1.15, size ** 0.5)
    # drawn in this order: from the back to the front
    emitters = [
        soot("ml_soot_b", "SootB", *back, (1.4, 2.5)), fire("ml_fire_b", "FireB", *back),
        soot("ml_soot_a", "SootA", *front, (1.4, 2.3), [lamp()]), smoke(), fire("ml_fire_a", "FireA", *front),
        burst("ml_flash", flash_material, 0.16, 1250, 90, [1.5, 1.05, 0.6], [1, 0.8, 0.35, 0]),
        shower("ml_sparks", int(sparks * 0.85), (6, 10), (45, 120), 1500 * reach, (150 * reach, 2100 * reach), (0.7, 3.2), 0.03),
        shower("ml_embers", int(sparks * 0.15), (14, 24), (60, 150), 900 * reach, (300 * reach, 1700 * reach), (1.6, 3.8)),
        burst("ml_shock", f"/Game/{OWN}MI_ML_Shock", 0.5, 3000, 80, [1, 1, 1], 1 - STEPS, 0.05 + 0.95 * STEPS ** 0.85)]
    fx.set(109, Emitters=fx.objects("Emitters", emitters))
    if name != "FX_splode_car":
        ue4fx.rename_package(fx.package, f"/Game/{EFFECTS}FX_splode_car", f"/Game/{EFFECTS}{name}")
    return fx.package.write()


SMOKE_WIDTH, SMOKE_HEIGHT = 0.74, 0.93      # part of the simulated space that smoke.webp shows


def debris(files: tuple, name: str) -> tuple:
    """(uasset, uexp) of a debris effect with half as many pieces again; on a road also dust that rolls away."""
    fx = ue4fx.Effect(*files)
    exports = range(1, len(fx.package.exports) + 1)
    system = next((i for i in exports if ue4fx.class_of(fx.package, i) == "ParticleSystem"), None)
    if not system:
        raise ue4pkg.PackageError(f"{name}: geen deeltjessysteem")
    if name == "FX_debris_road":
        fx.expect(ROAD)
    for emitter in fx.references(system, "Emitters"):
        level = fx.references(emitter, "LODLevels")[0]
        spawn = fx.reference(level, "SpawnModule")
        if "bEnabled" in fx.props(level) or not fx.burst(spawn):        # switched off, or a steady stream
            continue
        count = 28 if name == "FX_debris_road" and emitter == 47 else min(round(fx.burst_count(spawn) * 1.5), 45)
        fx.set_burst(spawn, count)
        fx.set(level, PeakActiveParticles=fx.int("PeakActiveParticles", count * 2))
    if name == "FX_debris_road":
        fx.set(35, StartSize=fx.between("StartSize", [5] * 3, [34] * 3))
        fx.set(44, StartVelocity=fx.between("StartVelocity", [-520, -520, 300], [520, 520, 1300]))
        fx.set(20, Lifetime=fx.between("Lifetime", 2.5, 5))
        fx.set(39, BurstScale=fx.fixed("BurstScale", 1))
        fx.set_burst(39, 24, 0.03)
        fx.set(43, StartVelocity=fx.between("StartVelocity", [-650, -650, 20], [650, 650, 170]))
        fx.set(11, DragCoefficientRaw=fx.fixed("DragCoefficientRaw", 1.5))
    return fx.package.write()


def build(pak) -> dict:
    """{path: bytes} of everything in the pak, from the base pak of the game and the pictures in assets."""
    def read(path):
        return pak.read(f"{CONTENT}{path}.uasset"), pak.read(f"{CONTENT}{path}.uexp")

    packages = materials(read)
    car = read(EFFECTS + "FX_splode_car")
    for name, values in SIZES.items():
        packages[EFFECTS + name] = explosion(car, name, *values)
    for name in DEBRIS:
        packages[EFFECTS + name] = debris(read(EFFECTS + name), name)
    files = {f"{CONTENT}{path}.{ext}": data for path, pair in packages.items() for ext, data in zip(("uasset", "uexp"), pair)}
    template = (*read(SHEET), pak.read(f"{CONTENT}{SHEET}.ubulk"))
    for name in (*SHEETS, "Shock"):
        path = f"{OWN}T_ML_{name}_BC"
        if name in SHEETS:
            with Image.open(ASSETS / SHEETS[name]) as im:
                image = im.convert("RGBA")
        else:
            image = ring()
        files |= {f"{CONTENT}{path}.{ext}": data for ext, data in texture(template, path, image).items()}
    return files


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
        except (ue4pak.PakError, ue4pkg.PackageError, ue4de.DEError, ue4tex.TexError, struct.error, KeyError, IndexError) as e:
            raise HTTPException(409, f"de ontploffingen van deze gameversie passen niet bij ModLab: {str(e)[:200]}") from None
        except Exception as e:  # noqa: BLE001 - share or pak out of reach: readable message
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    @app.get("/api/gta/explosions/{k}")
    def info(k: str):
        T.game_key(k)

        def go():
            f = api().fs()
            game = api().game(k, f)
            return {"game": game["name"], "pak": PAK_NAME,
                    "installed": bool(game["mods"] and f.find(G.join(game["mods"], PAK_NAME)))}
        return wrap(go)

    @app.get("/api/gta/explosions/{k}/preview.jpg")
    def preview(k: str):
        T.game_key(k)
        return FileResponse(ASSETS / "preview.jpg", media_type="image/jpeg")

    @app.post("/api/gta/explosions/{k}/install")
    def install(k: str, body: dict):
        """Make the pak and put it in the game, or take it out with remove. dry_run is on by default. A backup is made
        first."""
        T.game_key(k)
        remove = bool(body.get("remove"))

        def go():
            a = api()
            f = a.fs()
            game = a.game(k, f)
            root = a.root(f)
            mods = game["mods"] or G.join(game["path"], T.MODS)
            target = f.find(G.join(mods, PAK_NAME))
            if remove and not target:
                raise HTTPException(404, "deze ontploffingen staan niet in de game")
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
                        blob = ue4pak.write_pak(build(ue4pak.Pak(h, f.size(game["base_pak"]))))
                a.refuse_if_running(f, game)
                man = a.backup([G.join(mods, PAK_NAME)[len(root):].lstrip("/")], f"{game['name']}: explosions")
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
