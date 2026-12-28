"""GTA Trilogy sub-plugin: more mods for San Andreas DE on one page (ui/gta-mods.html).

Build mode, tougher police, fighting styles, cracks in walls, dry under bridges, blood on the ground and a clean screen. Most
are a script for CLEO Redux (addons/gta-mods/cleo), some with a DLL next to it. The cracks and the blood also need a pak: it
is made on the spot from the files of the user's own game and the pictures in assets/gta-mods, which are calculated by
addons/gta-mods/pictures.py. ModLab contains no files of the game and changes none: every mod comes with a backup, can be
switched off (.off behind its name) and can be removed.
"""
from __future__ import annotations

import struct
import threading
from contextlib import closing
from pathlib import Path

import numpy as np
from fastapi import HTTPException
from PIL import Image

from plugins import fh6_gamefiles as G
from plugins import gta_people, oodle, ue4asset, ue4de, ue4fx, ue4pak, ue4pkg, ue4tex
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

# menu: needs = only the F2 menu can switch it on, uses = the menu adds a line for it
MODS = {
    "build": {"menu": "needs"},
    "police": {"menu": "uses"},
    "fight": {"menu": "uses"},
    "impact": {"menu": "uses", "dll": "modlab_gta_impact.dll", "pak": "956-ModLab-Impact_P.pak"},
    "shelter": {"dll": "modlab_gta_shelter.dll"},
    "blood": {"script": False, "pak": "993-ModLab-Blood_P.pak"},
    "hud": {},
}

EFFECTS = "Common/Effects/"
HOLES = {"BC": EFFECTS + "Textures/T_BulletHoles_BC", "N": EFFECTS + "Textures/T_BulletHoles_N"}
HOLE = EFFECTS + "BulletHoles/MI_BulletHole_Sand"
CRACKS = ("1a", "1b", "2a", "2b", "3a", "3b")                   # light, medium and heavy, two of each
OWN = "ModLab/Impact/"
TXD = "SanAndreas/Textures/txd/"
POOL = EFFECTS + "Materials/MI_bloodpool_64"
ERRORS = (ue4pak.PakError, ue4pkg.PackageError, ue4de.DEError, ue4tex.TexError, ue4asset.AssetError, gta_people.PeopleError,
          struct.error, KeyError, IndexError)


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


PAKS = {"impact": cracks_pak, "blood": blood_pak}


def build(mod: str, pak) -> dict:
    """{path: bytes} of everything in the pak of this mod."""
    there = {e.path for e in pak.entries.values()}

    def read(path, texture=False):
        files = (pak.read(f"{CONTENT}{path}.uasset"), pak.read(f"{CONTENT}{path}.uexp"))
        bulk = f"{CONTENT}{path}.ubulk"
        return (*files, pak.read(bulk) if bulk in there else None) if texture else files

    return PAKS[mod](read)


# ------------------------------------------------------------------ plugin
def script_of(mod: str) -> str | None:
    return None if MODS[mod].get("script") is False else f"CLEO/modlab-gta-{mod}[mem][dll].js"


def leftovers(mod: str) -> list:
    """What a DLL writes next to itself."""
    return [f"CLEO/modlab-gta-{mod}.{ext}" for ext in ("log", "busy", "skipped", "ini")] if "dll" in MODS[mod] else []


def register(app, C):
    lock = threading.Lock()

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
        if script_of(mod):
            out[switch(g, mod)] = SCRIPTS / f"modlab-gta-{mod}.js"
        return out

    def every_file(f, g, mod) -> list:
        paths = [switch(g, mod), switch(g, mod) + ".off", *sources(g, mod), *(G.join(g["win64"], n) for n in leftovers(mod))]
        if "pak" in MODS[mod]:
            paths.append(G.join(mods_dir(g), MODS[mod]["pak"]))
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
            if script_of(mod) and "pak" in MODS[mod]:
                current = current and bool(f.find(G.join(mods_dir(g), MODS[mod]["pak"])))
        return {"id": mod, "installed": on or off, "enabled": on, "current": current, "menu": MODS[mod].get("menu"),
                "cleo": bool(script_of(mod)), "pak": "pak" in MODS[mod]}

    def around(f, g) -> dict:
        """What the mods lean on: CLEO Redux, and the F2 menu in the version of this ModLab."""
        try:
            st = C.gta_menu.win_state(f, g)
            cleo = bool(st["cleo"].get("asi") and st["cleo"].get("dylib"))
            menu = bool(st["enabled"] and st["cleo"].get("bridge"))
        except Exception:   # noqa: BLE001
            cleo = menu = False
        return {"cleo": cleo, "menu": menu, "menu_current": menu and same(f, G.join(g["win64"], MENU_NAME), MENU_ADDON)}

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
        with G.open_write(f, path) as out:
            out.write(blob)
        if f.size(path) != len(blob):
            raise HTTPException(502, f"controle mislukt: {path}")

    @app.get("/api/gta/mods/sa")
    def overview():
        def go():
            a, f, g = place()
            return {"game": g["name"], "running": a.running(f, g), **around(f, g), "mods": [state(f, g, m) for m in MODS]}
        return wrap(go)

    @app.post("/api/gta/mods/sa/install")
    def install(body: dict):
        """Put one or more mods in the game, or update them, after one backup. dry_run is the default."""
        ids = chosen(body)

        def go():
            a, f, g = place()
            missing = [p.name for m in ids for p in sources(g, m).values() if not p.is_file()]
            if missing:
                raise HTTPException(500, f"bestand van ModLab ontbreekt op de server: {', '.join(missing)}")
            has = around(f, g)
            if not has["cleo"] and any(script_of(m) for m in ids):
                raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
            if not has["menu_current"] and any(MODS[m].get("menu") == "needs" for m in ids):
                raise HTTPException(409, "de bouwmodus heeft het nieuwste ModLab-menu nodig: zet het in de game via GTA Menu")
            if body.get("dry_run", True):
                return {"dry_run": True, "ids": ids}
            a.refuse_if_running(f, g)
            with lock:
                todo = {}
                paks = [m for m in ids if "pak" in MODS[m]]
                if paks:
                    if not g["base_pak"]:
                        raise HTTPException(404, "basis-pak niet gevonden")
                    oodle.available()
                    with closing(f.open(g["base_pak"])) as h:
                        base = ue4pak.Pak(h, f.size(g["base_pak"]))
                        for m in paks:
                            todo[G.join(mods_dir(g), MODS[m]["pak"])] = ue4pak.write_pak(build(m, base))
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
        return wrap(go)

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
