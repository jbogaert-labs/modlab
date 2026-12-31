"""GTA Trilogy sub-plugin: more mods for San Andreas DE on one page (ui/gta-mods.html).

Build mode, a driving model, police with cameras, fines, a prison, bounty hunters and a corrupt officer, labs, heists, smuggling and a race, fighting styles, cracks in walls, dry under bridges, blood on the ground, a clean
screen, tyre smoke, water behind the wheels, muzzle flashes, the shore, ground, mirrors and engines (gta_scenery.py, gta_mirrors.py), and the eyes and hair of people (gta_looks.py). Some are a script for CLEO Redux (addons/gta-mods/cleo), with
or without a DLL next to it. Others are a pak, made on the spot from the files of the user's own game: with the pictures in
assets/gta-mods, which are calculated by addons/gta-mods/pictures.py, or with other numbers in an effect of the game. The cameras get a list of places, worked out from the roads of that game (gta_roads.py).
ModLab contains no files of the game and changes none: every mod comes with a backup, can be
switched off (.off behind its name) and can be removed.
"""
from __future__ import annotations

import json
import re
import shutil
import struct
import tempfile
import threading
from contextlib import ExitStack, closing
from pathlib import Path

import numpy as np
from fastapi import HTTPException
from PIL import Image

from plugins import fh6_gamefiles as G
from plugins import gta_looks, gta_mirrors, gta_people, gta_roads, gta_scenery, oodle, ue4asset, ue4car, ue4de, ue4fx, ue4pak, ue4pkg, ue4shader, ue4tex
from plugins import gta_trilogy as T

ID = "gta_mods"
NAME = "GTA Meer mods"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "addons" / "gta-mods" / "cleo"
DLLS = ROOT / "vendor" / "gta-mods"
ASSETS = ROOT / "assets" / "gta-mods"
MENU_ADDON = ROOT / "vendor" / "gta-menu" / "modlab_gta_menu.addon64"
MENU_NAME = "modlab_gta_menu.addon64"
CONTENT = "Gameface/Content/"

# menu: needs = does nothing without the F2 menu, uses = the menu adds a line for it; data: a file for the script or the add-on, made here;
# addon: a ReShade add-on next to the game
MODS = {
    "build": {"menu": "needs"},
    "handling": {"menu": "uses", "dll": "modlab_gta_handling.dll",
                 "settings": ("grip", "steering", "brakes", "springs", "drift", "power")},
    "police": {"menu": "uses"},
    "wanted": {"menu": "needs"},
    "cameras": {"menu": "needs", "data": "modlab-gta-cameras.json", "addon": "modlab_gta_flash.addon64"},
    "prison": {"menu": "needs"},
    "officer": {"menu": "needs"},
    "hunters": {"menu": "needs"},
    "business": {"menu": "needs"},
    "phone": {"menu": "needs", "data": "modlab-gta-phone.rgba", "addon": "modlab_gta_phone.addon64"},
    "fight": {"menu": "uses"},
    "impact": {"menu": "uses", "dll": "modlab_gta_impact.dll", "pak": "956-ModLab-Impact_P.pak"},
    "shelter": {"dll": "modlab_gta_shelter.dll"},
    "blood": {"script": False, "pak": "993-ModLab-Blood_P.pak"},
    "smoke": {"script": False, "pak": "983-ModLab-TireSmoke_P.pak"},
    "spray": {"script": False, "pak": "983-ModLab-WheelSpray_P.pak"},
    "flash": {"script": False, "pak": "983-ModLab-MuzzleFlash_P.pak"},
    "shore": {"script": False, "pak": "985-ModLab-Shore_P.pak"},              # after the grass and water of gta_nature.py
    "ground": {"script": False, "pak": "985-ModLab-Ground_P.pak"},
    "mirrors": {"script": False, "pak": "951-ModLab-Mirrors_P.pak"},
    "housings": {"script": False, "pak": "790-ModLab-MirrorHousings_P.pak"},  # before the cars of gta_cars.py: those win
    "engines": {"script": False, "pak": "972-ModLab-Engines_P.pak"},          # after the HD textures, and made from them
    "eyes": {"script": False, "pak": "971-ModLab-Eyes_P.pak"},                # after the HD textures, which have the old eyes and hair
    "hair": {"script": False, "pak": "971-ModLab-Hair_P.pak"},
    "hud": {},
}
SLOW = {"hair": gta_looks.hair_files}       # paks of many minutes and hundreds of megabytes: file by file, while the page shows how far it is
SETTING_MOST = 5            # sliders go from -5 to 5, 0 = as made; the DLL reads them when the game starts

EFFECTS = "Common/Effects/"
HOLES = {"BC": EFFECTS + "Textures/T_BulletHoles_BC", "N": EFFECTS + "Textures/T_BulletHoles_N"}
HOLE = EFFECTS + "BulletHoles/MI_BulletHole_Sand"
CRACKS = ("1a", "1b", "2a", "2b", "3a", "3b")                   # light, medium and heavy, two of each
OWN = "ModLab/Impact/"
TXD = "SanAndreas/Textures/txd/"
POOL = EFFECTS + "Materials/MI_bloodpool_64"
ERRORS = (gta_roads.RoadError, ue4pak.PakError, ue4pkg.PackageError, ue4de.DEError, ue4tex.TexError, ue4asset.AssetError, gta_people.PeopleError,
          ue4shader.ShaderError, ue4car.CarError, struct.error, KeyError, IndexError)


# ------------------------------------------------------------------ paks, from the user's own game
def renamed(files: tuple, path: str) -> tuple:
    """(uasset, uexp) of a package with one object, under another path."""
    p = ue4pkg.Package(*files)
    name = p.text(p.exports[0]["name"])
    old = next((n for n in p.names if n.startswith("/Game/") and n.endswith("/" + name)), None)
    if len(p.exports) != 1 or not old:
        raise ue4pkg.PackageError(f"{name}: onbekende indeling")
    ue4fx.rename_package(p, old, "/Game/" + path)
    return p.write()


def repainted(files: tuple, image) -> tuple:
    """(uasset, uexp, ubulk) of a texture with another picture."""
    uasset, uexp, ubulk = files
    info = ue4tex.parse(uexp, len(ubulk or b""))
    info["uasset_size"] = len(uasset)
    return ue4tex.rebuild(uasset, uexp, info, image, ubulk)


def picture(name: str):
    with Image.open(ASSETS / f"{name}.png") as im:
        return im.convert("RGBA")


def shoe(image):
    """The bloody footprint of the game in the colours of the new pool; its shape stays."""
    a = np.asarray(image.convert("RGBA")).astype(float)
    light = np.clip((a[..., :3].mean(2) - 27) / 28, 0, 1)[..., None]
    colour = np.array([46, 5, 6]) * (1 - light) + np.array([88, 10, 8]) * light
    return Image.fromarray(np.dstack([colour, a[..., 3]]).round().astype(np.uint8), "RGBA")


def packed(path: str, files) -> dict:
    return {f"{CONTENT}{path}.{ext}": data for ext, data in zip(("uasset", "uexp", "ubulk"), files) if data}


def cracks_pak(read) -> dict:
    """Six cracks as new materials, made like the bullet hole of the game. Nothing of the game is replaced."""
    holes, hole, out = {k: read(p, True) for k, p in HOLES.items()}, read(HOLE), {}
    for n in CRACKS:
        name = f"{OWN}T_ModLab_Crack{n}"
        for kind, (uasset, uexp, ubulk) in holes.items():
            out |= packed(f"{name}_{kind}", repainted((*renamed((uasset, uexp), f"{name}_{kind}"), ubulk), picture(f"crack{n}_{kind}")))
        # MaxOffset is 12 cm in the game: a picture that is projected on a wall would be invisible
        material = gta_people.Material(*hole).change({"MaxOffset": 100000.0}, {"ColorMult": (0.8, 0.8, 0.8, 1.0)},
                                                     {"BaseColor": f"/Game/{name}_BC", "Normal": f"/Game/{name}_N"})
        out |= packed(f"{OWN}MI_ModLab_Crack{n}", renamed(material, f"{OWN}MI_ModLab_Crack{n}"))
    return out


def blood_pak(read) -> dict:
    """A darker pool with an edge and drops around it, footprints in the same colour, and less shine."""
    out = {}
    for kind in ("BC", "N"):
        path = f"{TXD}T_bloodpool_64_{kind}"
        out |= packed(path, repainted(read(path, True), picture(f"pool_{kind}")))
    path = TXD + "T_bloodshoe_BC"
    files = read(path, True)
    old = ue4tex.decode(files[1], ue4tex.parse(files[1], len(files[2] or b"")), files[2])
    out |= packed(path, repainted(files, shoe(old)))
    return out | packed(POOL, gta_people.Material(*read(POOL)).change({"Roughness": 0.40, "Specular": 0.18}))


# {effect: {module: {property: {value in the game: new value}}}}. Only numbers change, so the effect keeps its size and its look.
SMOKE = ("FX_tireSmoke", {"GTAPerParticleSpawn": {"SpawnCount": {10: 25}},     # puffs per second and wheel
                          "ParticleModuleLifetime": {"Lifetime": {0.25: 0.4, 1.0: 1.4}}})
SPRAY = ("FX_prt_boatsplash", {"ParticleModuleLifetime": {"Lifetime": {0.25: 0.10, 0.5: 0.18}}, "ParticleModuleSizeScale": {"SizeScale": 0.5}})
FLASH = ("FX_gunflash", {"ParticleModuleLifetime": {"Lifetime": {0.05: 0.11}}})        # longer than one frame at 20 fps


def numbers(fx, module: int, key: str) -> list:
    """Places of all numbers behind a property of a module: one integer, or a distribution with its lookup table."""
    data, package = fx.package.exports[module - 1]["data"], fx.package
    tags = {t[0]: t for t in ue4fx.tags_of(package, data)}
    if tags[key][1] == "IntProperty":
        return [("<i", tags[key][4])]
    inner = {t[0]: t for t in ue4fx.tags_of(package, data, *tags[key][4:6])}
    values = next(t for t in ue4fx.tags_of(package, data, *inner["Table"][4:6]) if t[0] == "Values")
    limits = [inner[k][4:6] for k in ("MinValue", "MaxValue", "MinValueVec", "MaxValueVec") if k in inner]
    return [("<f", at) for start, end in [(values[4] + 4, values[5]), *limits] for at in range(start, end, 4)]


def retimed(recipe: tuple):
    """Pak with one effect of the game, with other numbers in the parts that are switched on."""
    name, modules = recipe
    path = f"{EFFECTS}Cascade/{name}"

    def make(read) -> dict:
        uasset, uexp = read(path)
        fx = ue4fx.Effect(uasset, uexp)
        exports, used, done = fx.package.exports, set(), set()
        for i in range(1, len(exports) + 1):
            if ue4fx.class_of(fx.package, i) == "ParticleLODLevel" and "bEnabled" not in fx.props(i):
                if "bEnabled" not in fx.props(fx.reference(i, "RequiredModule")):       # only written when it is off
                    used |= set(fx.references(i, "Modules"))
        for i in sorted(used):
            kind = ue4fx.class_of(fx.package, i)
            for key, change in modules.get(kind, {}).items():
                data, first = bytearray(exports[i - 1]["data"]), None
                for form, at in numbers(fx, i, key):
                    old = struct.unpack_from(form, data, at)[0]
                    if isinstance(change, dict):
                        new = next((v for k, v in change.items() if abs(old - k) < 1e-4), None)
                        if new is None:
                            raise ue4pkg.PackageError(f"{name}: onverwachte waarde {old:g}")
                    else:               # growth: only what comes on top of the size at the start
                        first = old if first is None else first
                        new = first + (old - first) * change
                    struct.pack_into(form, data, at, new)
                exports[i - 1]["data"] = bytes(data)
                done.add(kind)
        if done != set(modules):
            raise ue4pkg.PackageError(f"{name}: onderdeel niet gevonden")
        return packed(path, fx.package.write())
    return make


def all_packed(files):
    """Pak from a function that gives {path: (uasset, uexp, ubulk)}."""
    def make(read) -> dict:
        out = {}
        for path, found in files(read).items():
            out |= packed(path, found)
        return out
    return make


PAKS = {"impact": cracks_pak, "blood": blood_pak, "smoke": retimed(SMOKE), "spray": retimed(SPRAY), "flash": retimed(FLASH),
        "shore": all_packed(gta_scenery.shore_files), "ground": all_packed(gta_scenery.ground_files),
        "mirrors": all_packed(gta_scenery.mirror_files), "housings": all_packed(gta_mirrors.files),
        "engines": all_packed(gta_scenery.engine_files), "eyes": all_packed(gta_looks.eye_files)}
FROM_MODS = {"engines"}                 # made from what other mods in ~mods show, when there is any


class Files:
    """read(path): the files of a package in the game of the user, without extension and without Gameface/Content."""

    def __init__(self, pak, mods=()):
        self.pak, self.mods = pak, mods          # mods: other paks, the one that wins first
        start = len(CONTENT)
        self.paths = {k[start:-5]: e.path[start:-5] for k, e in pak.entries.items() if k.startswith(CONTENT.lower()) and k.endswith(".uexp")}

    def __call__(self, path, texture=False, mods=False) -> tuple:
        name = f"{CONTENT}{path}"
        pak = next((p for p in self.mods if f"{name}.uexp".lower() in p.entries), self.pak) if mods else self.pak
        out = pak.read(f"{name}.uasset"), pak.read(f"{name}.uexp")
        bulk = f"{name}.ubulk"
        return (*out, pak.read(bulk) if bulk.lower() in pak.entries else None) if texture else out


def build(mod: str, pak, mods=()) -> dict:
    """{path: bytes} of everything in the pak of this mod."""
    return PAKS[mod](Files(pak, mods))


def build_slow(mod: str, pak, folder: Path, progress) -> Path:
    """The pak of a slow mod as a file in `folder`. Only the pictures that are being drawn are in memory."""
    files = {}
    for path, found in SLOW[mod](Files(pak), progress):
        for name, data in packed(path, found).items():
            files[name] = folder / f"{mod}{len(files)}"
            files[name].write_bytes(data)
    out = folder / f"{mod}.pak"
    with out.open("wb") as h:
        ue4pak.write_pak({k: p.read_bytes for k, p in files.items()}, h)
    for p in files.values():
        p.unlink()
    return out


def bare_picture(name: str) -> bytes:
    """Width, height and the pixels, as the add-ons read a picture."""
    im = picture(name)
    return struct.pack("<II", *im.size) + im.tobytes()


def data_of(mod: str, pak) -> bytes:
    """The file that the script or the add-on of this mod reads."""
    return {"cameras": lambda: json.dumps(gta_roads.places(gta_roads.read(pak)), separators=(",", ":")).encode(),
            "phone": lambda: bare_picture("phone")}[mod]()


# ------------------------------------------------------------------ plugin
def script_of(mod: str) -> str | None:
    return None if MODS[mod].get("script") is False else f"CLEO/modlab-gta-{mod}[mem][dll].js"


def leftovers(mod: str) -> list:
    """What a DLL or an add-on writes next to itself."""
    if "addon" in MODS[mod]:
        return [f"{MODS[mod]['addon'].split('.')[0].replace('_gta_', '-')}.log"]
    wheel = ["CLEO/modlab-wheel.ini"] if mod == "handling" else []       # of gta_wheel.py: without the driving model nobody reads it
    return [f"CLEO/modlab-gta-{mod}.{ext}" for ext in ("log", "busy", "skipped", "ini")] + wheel if "dll" in MODS[mod] else []


def settings_file(mod: str) -> str:
    return f"CLEO/modlab-gta-{mod}.ini"


def parsed(mod: str, blob: bytes) -> dict:
    """The sliders in a settings file; what is missing or wrong stands in the middle."""
    out = dict.fromkeys(MODS[mod]["settings"], 0)
    for line in blob.decode("utf-8", "replace").splitlines():
        key, _, value = (p.strip() for p in line.partition("="))
        if key in out and re.fullmatch(r"[+-]?\d{1,4}", value):
            out[key] = max(-SETTING_MOST, min(SETTING_MOST, int(value)))
    return out


def register(app, C):
    lock = threading.Lock()
    job = {"running": False}
    scratch = C.DATA / "gta" / "mods"
    shutil.rmtree(scratch, ignore_errors=True)      # what a restart in the middle of an install left behind

    def place():
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        f = a.fs()
        g = a.game("sa", f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        return a, f, g

    def mods_dir(g):
        return g["mods"] or G.join(g["path"], T.MODS)

    def rel(a, f, p):
        rt = a.root(f)
        return p[len(rt):].lstrip("/") if rt else p

    def switch(g, mod) -> str:
        """The file whose name decides whether the mod is on."""
        script = script_of(mod)
        return G.join(g["win64"], script) if script else G.join(mods_dir(g), MODS[mod]["pak"])

    def sources(g, mod) -> dict:
        """{path in the game: file of ModLab}, without the pak."""
        out = {}
        if "dll" in MODS[mod]:
            out[G.join(g["win64"], "CLEO", MODS[mod]["dll"])] = DLLS / MODS[mod]["dll"]
        if "addon" in MODS[mod]:
            out[G.join(g["win64"], MODS[mod]["addon"])] = DLLS / MODS[mod]["addon"]
        if script_of(mod):
            out[switch(g, mod)] = SCRIPTS / f"modlab-gta-{mod}.js"
        return out

    def made(g, mod) -> list:
        """What ModLab makes from the user's own game: a pak, or a file for the script."""
        out = [G.join(mods_dir(g), MODS[mod]["pak"])] if "pak" in MODS[mod] else []
        return out + ([G.join(g["win64"], "CLEO", MODS[mod]["data"])] if "data" in MODS[mod] else [])

    def every_file(f, g, mod) -> list:
        paths = [switch(g, mod), switch(g, mod) + ".off", *sources(g, mod), *(G.join(g["win64"], n) for n in leftovers(mod)), *made(g, mod)]
        return [p for path in dict.fromkeys(paths) if (p := f.find(path))]

    def same(f, path, source) -> bool:
        p = f.find(path)
        return bool(p) and f.size(p) == source.stat().st_size and f.read_bytes(p) == source.read_bytes()

    def state(f, g, mod) -> dict:
        key = switch(g, mod)
        on, off = bool(f.find(key)), bool(f.find(key + ".off"))
        current = on or off
        if current:
            current = all(same(f, p + ("" if on or p != key else ".off"), src) for p, src in sources(g, mod).items())
            if script_of(mod):
                current = current and all(f.find(p) for p in made(g, mod))
        out = {"id": mod, "installed": on or off, "enabled": on, "current": current, "menu": MODS[mod].get("menu"),
               "cleo": bool(script_of(mod)), "pak": "pak" in MODS[mod]}
        if "settings" in MODS[mod]:
            p = f.find(G.join(g["win64"], settings_file(mod)))
            out["settings"] = parsed(mod, f.read_bytes(p) if p else b"")
        return out

    def around(f, g) -> dict:
        """What the mods lean on: CLEO Redux, and the F2 menu in the version of this ModLab."""
        try:
            st = C.gta_menu.win_state(f, g)
            cleo = bool(st["cleo"].get("asi") and st["cleo"].get("dylib"))
            menu = bool(st["enabled"] and st["cleo"].get("bridge"))
        except Exception:   # noqa: BLE001
            cleo = menu = False
        return {"cleo": cleo, "menu": menu, "menu_current": menu and same(f, G.join(g["win64"], MENU_NAME), MENU_ADDON)}

    def other_paks(f, g, mod, stack) -> list:
        """The other paks in ~mods, the one that wins first."""
        folder, out = f.find(mods_dir(g)), []
        for e in sorted(f.listdir(folder) if folder else [], key=lambda e: e.name.lower(), reverse=True):
            if not e.is_dir and e.name.lower().endswith(".pak") and e.name != MODS[mod]["pak"]:
                try:
                    out.append(ue4pak.Pak(stack.enter_context(closing(f.open(G.join(folder, e.name)))), e.size))
                except ue4pak.PakError:         # not a pak this ModLab can read: then the game's own files
                    continue
        return out

    def chosen(body) -> list:
        ids = body.get("ids")
        if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in MODS for i in ids):
            raise HTTPException(400, "onbekende mod")
        return [m for m in MODS if m in ids]

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except ERRORS as e:
            raise HTTPException(409, f"deze gameversie past niet bij ModLab: {str(e)[:200]}") from None
        except Exception as e:  # noqa: BLE001 - share or pak out of reach: readable message
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    def write(f, path, blob):
        """blob: bytes, or a file of ModLab that is too big for the memory."""
        with G.open_write(f, path) as out:
            if isinstance(blob, Path):
                with blob.open("rb") as h:
                    shutil.copyfileobj(h, out, 4 << 20)
            else:
                out.write(blob)
        if f.size(path) != (blob.stat().st_size if isinstance(blob, Path) else len(blob)):
            raise HTTPException(502, f"controle mislukt: {path}")

    @app.get("/api/gta/mods/sa")
    def overview():
        def go():
            a, f, g = place()
            return {"game": g["name"], "running": a.running(f, g), **around(f, g), "job": dict(job), "mods": [state(f, g, m) for m in MODS]}
        return wrap(go)

    @app.post("/api/gta/mods/sa/install")
    def install(body: dict):
        """Put one or more mods in the game, or update them, after one backup. dry_run is the default. A slow mod goes on in
        the background: then the answer is {"job": true} and /job tells how far it is."""
        ids = chosen(body)
        if job["running"]:
            raise HTTPException(409, "ModLab zet al mods in de game: wacht tot dat klaar is")

        def go(ask=False, progress=None, folder=None):
            a, f, g = place()
            missing = [p.name for m in ids for p in sources(g, m).values() if not p.is_file()]
            if missing:
                raise HTTPException(500, f"bestand van ModLab ontbreekt op de server: {', '.join(missing)}")
            has = around(f, g)
            if not has["cleo"] and any(script_of(m) for m in ids):
                raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
            if not has["menu_current"] and any(MODS[m].get("menu") == "needs" for m in ids):
                raise HTTPException(409, "het nieuwste ModLab-menu ontbreekt: zet het in de game via GTA Menu")
            if ask:
                return {"dry_run": True, "ids": ids}
            a.refuse_if_running(f, g)
            if any(m in SLOW for m in ids) and folder is None:
                return {"dry_run": False, "ids": ids, "job": True}
            with lock:
                todo = {}
                own = [m for m in ids if made(g, m)]
                if own:
                    if not g["base_pak"]:
                        raise HTTPException(404, "basis-pak niet gevonden")
                    oodle.available()
                    with ExitStack() as stack:
                        base = ue4pak.Pak(stack.enter_context(closing(f.open(g["base_pak"]))), f.size(g["base_pak"]))
                        for m in own:
                            if m in SLOW:
                                todo[made(g, m)[0]] = build_slow(m, base, folder, progress)
                                continue
                            mods = other_paks(f, g, m, stack) if m in FROM_MODS else ()
                            todo |= {p: ue4pak.write_pak(build(m, base, mods)) if "pak" in MODS[m] else data_of(m, base) for p in made(g, m)}
                for m in ids:           # the scripts last: without the rest they would only complain
                    todo |= {p: src.read_bytes() for p, src in sources(g, m).items()}
                old = [switch(g, m) + ".off" for m in ids]
                a.refuse_if_running(f, g)
                man = a.backup([rel(a, f, p) for p in [*todo, *old]], f"{g['name']}: mods ({', '.join(ids)})")
                try:
                    for path, blob in todo.items():
                        write(f, f.find(path) or path, blob)
                    for path in old:
                        if p := f.find(path):
                            f.remove(p)
                except BaseException:
                    a.restore(man["id"], False)         # half an install is worse than none
                    raise
            return {"dry_run": False, "ids": ids, "backup": man["id"]}

        def background():
            scratch.mkdir(parents=True, exist_ok=True)
            try:
                with tempfile.TemporaryDirectory(dir=scratch) as folder:
                    job["result"] = wrap(lambda: go(progress=lambda done, total: job.update(done=done, total=total), folder=Path(folder)))
            except HTTPException as e:
                job["error"] = str(e.detail)
            finally:
                job["running"] = False

        out = wrap(lambda: go(ask=body.get("dry_run", True)))
        if out.get("job"):
            job.clear()
            job.update(running=True, ids=ids, done=0, total=0)
            threading.Thread(target=background, daemon=True).start()
        return out

    @app.get("/api/gta/mods/sa/job")
    def job_status():
        """How far a slow install is: {running, done, total}, and afterwards its result or its error."""
        return dict(job)

    @app.post("/api/gta/mods/sa/toggle")
    def toggle(body: dict):
        """On and off: the file stays, but the game no longer reads it."""
        ids = chosen(body)

        def go():
            a, f, g = place()
            want = bool(body.get("enabled"))
            states = {m: state(f, g, m) for m in ids}
            if not all(s["installed"] for s in states.values()):
                raise HTTPException(404, "deze mod staat niet in de game")
            change = [m for m in ids if states[m]["enabled"] != want]
            if change:
                a.refuse_if_running(f, g)
            with lock:
                for m in change:
                    on = switch(g, m)
                    old, new = (on + ".off", on) if want else (on, on + ".off")
                    if p := f.find(new):
                        f.remove(p)
                    f.rename(f.find(old), new)
            return {"ids": ids, "enabled": want}
        return wrap(go)

    @app.post("/api/gta/mods/sa/settings")
    def settings(body: dict):
        """The sliders of one mod, from -5 to 5. The mod reads them when the game starts."""
        mod, values = body.get("id"), body.get("values")
        if not isinstance(mod, str) or "settings" not in MODS.get(mod, {}):
            raise HTTPException(400, "onbekende mod")
        if not isinstance(values, dict) or set(values) != set(MODS[mod]["settings"]) or any(
                type(v) is not int or abs(v) > SETTING_MOST for v in values.values()):
            raise HTTPException(400, "ongeldige instelling")

        def go():
            a, f, g = place()
            if not state(f, g, mod)["installed"]:
                raise HTTPException(404, "deze mod staat niet in de game")
            a.refuse_if_running(f, g)
            path = G.join(g["win64"], settings_file(mod))
            lines = [f"[{mod}]", "; -5 to 5, 0 = as made", *(f"{k}={values[k]}" for k in MODS[mod]["settings"])]
            with lock:
                write(f, f.find(path) or path, ("\r\n".join(lines) + "\r\n").encode())
            return {"id": mod, "settings": values}
        return wrap(go)

    @app.post("/api/gta/mods/sa/remove")
    def remove(body: dict):
        """Take mods out of the game, with their settings and logs, after a backup."""
        ids = chosen(body)

        def go():
            a, f, g = place()
            a.refuse_if_running(f, g)
            files = [p for m in ids for p in every_file(f, g, m)]
            if not files:
                return {"removed": 0, "backup": None}
            with lock:
                man = a.backup([rel(a, f, p) for p in files], f"{g['name']}: mods weg ({', '.join(ids)})")
                for p in files:
                    f.remove(p)
            return {"removed": len(files), "backup": man["id"]}
        return wrap(go)
