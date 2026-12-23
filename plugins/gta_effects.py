"""Subplugin GTA Trilogy: ready-made new sounds for weapons, collisions, impacts and explosions.

ModLab ships the sounds in assets/gta-effects/<game>/<BANK>_<name>.ogg, made from CC0 recordings; sounds.json lists which
sounds belong together, with a name, and where the recordings come from. Installing rebuilds the game's own SoundWave
files with the new Ogg (gta_audio.rebuild_wave) and puts them in one pak of its own in ~mods. The game's files stay
untouched: removing the pak brings the original sounds back.

A sound that somebody replaces by hand in GTA Sound still wins: that pak (990-) loads after this one (982-).

San Andreas DE plays nearly the whole crash sound at every touch, also when you walk into a car. With the collisions a
small CLEO Redux script goes along that stops that (addons/gta-effects/cleo). Without a CLEO folder it is left out.
"""
from __future__ import annotations

import json
import re
import struct
import threading
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse

from plugins import fh6_gamefiles as G
from plugins import gta_audio as A
from plugins import gta_trilogy as T
from plugins import oodle
from plugins import ue4pak
from plugins import ue4pkg

ID = "gta_effects"
NAME = "GTA Effect Sounds"
SCRIPT = ""
OPS = []

PAK_NAME = "982-ModLab-Effects_P.pak"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets" / "gta-effects"
SCRIPT_SRC = ROOT / "addons" / "gta-effects" / "cleo" / "modlab-gta-bumps.js"
SCRIPT_NAME = "modlab-gta-bumps[mem].js"        # [mem]: CLEO Redux lets the script use memory
PART_RE = re.compile(r"(.+)_(Start|Loop)$")


def load_sounds() -> dict:
    return json.loads((ASSETS / "sounds.json").read_text(encoding="utf-8"))


def chosen(game: dict, groups) -> dict:
    """{path in the game's sound folder: file} of the sounds in these groups (None = all)."""
    known = {i["group"] for i in game["items"]}
    if groups is not None and (not isinstance(groups, list) or not groups or not all(isinstance(g, str) and g in known for g in groups)):
        raise HTTPException(400, "kies minstens één groep geluiden")
    return {p: f for i in game["items"] if groups is None or i["group"] in groups for p, f in i["sounds"].items()}


def build(pak, prefix: str, sounds: dict, volume: dict) -> dict:
    """{path: bytes} of the rebuilt sounds, plus the cues that join a _Start and a _Loop. volume: {sound: how many times
    as loud}, for sounds that need more than a file at full scale gives."""
    files, cues = {}, {}
    for rel, name in sounds.items():
        path, new = prefix + rel, (ASSETS / name).read_bytes()
        ua, ue = pak.read(path + ".uasset"), pak.read(path + ".uexp")
        files[path + ".uasset"], files[path + ".uexp"] = A.rebuild_wave(ua, ue, new)
        if rel in volume:
            a, e = files[path + ".uasset"], files[path + ".uexp"]
            files[path + ".uasset"], files[path + ".uexp"] = A.set_volume(a, e, volume[rel])
        if m := PART_RE.match(path):
            _ch, rate, frames = A.ogg_info(new)
            cues.setdefault(m.group(1), {})[path.rsplit("/", 1)[1]] = frames, rate
    for path, lengths in cues.items():
        files[path + ".uasset"], files[path + ".uexp"] = A.rebuild_cue(pak.read(path + ".uasset"), pak.read(path + ".uexp"),
                                                                       lengths)
    return files


# ------------------------------------------------------------------ plugin
def register(app, C):
    sounds = load_sounds()
    lock = threading.Lock()
    status = C.DATA / "gta" / "effects.json"            # which groups are in the game, only for the page

    def game(k):
        if T.game_key(k) not in sounds["games"]:
            raise HTTPException(400, "voor deze game zijn er geen nieuwe effectgeluiden")
        return sounds["games"][k]

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def script_target(k, f, gm):
        """Where the script against crash sounds on foot belongs, or None: other game, or no CLEO folder."""
        cleo = f.find(G.join(gm["win64"], "CLEO")) if k == "sa" and gm.get("win64") else None
        return G.join(cleo, SCRIPT_NAME) if cleo else None

    def load_status():
        try:
            d = json.loads(status.read_text())
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_status(k, groups):
        d = load_status()
        d[k] = groups
        tmp = status.with_suffix(".part")
        tmp.write_text(json.dumps(d))
        tmp.replace(status)

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except (ue4pak.PakError, ue4pkg.PackageError, A.WaveError, struct.error, KeyError) as e:
            raise HTTPException(409, f"een geluid van de game past niet bij deze set: {str(e)[:200]}") from None
        except Exception as e:  # noqa: BLE001 - share or pak out of reach: readable message
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    @app.get("/api/gta/effects/{k}")
    def info(k: str):
        g = game(k)

        def go():
            a = api()
            f = a.fs()
            gm = a.game(k, f)
            mods, script = gm["mods"], script_target(k, f, gm)
            on = bool(mods and f.find(G.join(mods, PAK_NAME)))
            groups = sorted({i["group"] for i in g["items"]})
            return {"game": T.GAMES[k]["name"], "games": list(sounds["games"]), "prefix": g["prefix"], "items": g["items"],
                    "sources": sounds["sources"], "installed": on, "pak": PAK_NAME,
                    "on_foot": None if k != "sa" else "no_cleo" if not script else bool(f.find(script)),
                    "groups": (load_status().get(k) or groups) if on else []}
        return wrap(go)

    @app.get("/api/gta/effects/{k}/sound.ogg")
    def sound(k: str, sound: str):
        name = chosen(game(k), None).get(sound)
        if not name:
            raise HTTPException(404, "geluid niet gevonden in deze set")
        return FileResponse(ASSETS / name, media_type="audio/ogg")

    @app.post("/api/gta/effects/{k}/install")
    def install(k: str, body: dict):
        """Put the sounds of `groups` (all when missing) in the game, or take them out with remove. dry_run is on by
        default. A backup is made first."""
        g = game(k)
        remove = bool(body.get("remove"))
        groups = None if remove else body.get("groups")
        pick = {} if remove else chosen(g, groups)

        def go():
            a = api()
            f = a.fs()
            gm = a.game(k, f)
            rt = a.root(f)
            mods = gm.get("mods") or G.join(gm["path"], T.MODS)
            target = f.find(G.join(mods, PAK_NAME))
            if remove and not target:
                raise HTTPException(404, "deze geluiden staan niet in de game")
            script = script_target(k, f, gm)
            quiet = not remove and (groups is None or "collisions" in groups)       # the script belongs to the collisions
            plan = {"game": gm["name"], "count": len(pick), "pak": PAK_NAME, "remove": remove, "running": a.running(f, gm),
                    "script": bool(script and quiet)}
            if body.get("dry_run", True):
                return {"dry_run": True, **plan}
            a.refuse_if_running(f, gm)
            if not remove:
                if not gm.get("base_pak"):
                    raise HTTPException(404, "basis-pak niet gevonden")
                oodle.available()
                with closing(f.open(gm["base_pak"])) as h:
                    blob = ue4pak.write_pak(build(ue4pak.Pak(h, f.size(gm["base_pak"])), g["prefix"], pick, g["volume"]))
            with lock:
                a.refuse_if_running(f, gm)
                changed = [G.join(mods, PAK_NAME)] + ([script] if script else [])
                man = a.backup([p[len(rt):].lstrip("/") for p in changed], f"{gm['name']}: effect sounds")
                if remove:
                    f.remove(target)
                else:
                    target = target or G.join(mods, PAK_NAME)
                    with G.open_write(f, target) as out:
                        out.write(blob)
                    if f.size(target) != len(blob):
                        raise HTTPException(502, f"controle mislukt na het schrijven (terugzetten: back-up {man['id']})")
                if script and quiet:
                    with G.open_write(f, script) as out:
                        out.write(SCRIPT_SRC.read_bytes())
                elif script and f.find(script):
                    f.remove(script)
                save_status(k, None if remove else groups)
            return {"dry_run": False, **plan, "backup": man["id"]}
        return wrap(go)
