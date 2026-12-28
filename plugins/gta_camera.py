"""GTA Trilogy sub-plugin: ModLab film look in GTA III, Vice City and San Andreas DE (page ui/gta-camera.html).

The add-on (addons/gta-camera, a ReShade add-on next to dxgi.dll) sets the film curve, colours and exposure that Unreal Engine
has in it, per hour of the day, and can soften the far distance. No file of the game changes. This plugin puts the add-on in
the game after a backup, switches it off and on (.off behind its name), chooses the two effects and removes it again. A small
CLEO Redux script loads it, because the standard version of ReShade does not load add-ons by itself.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_camera"
NAME = "GTA Filmkleur"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-camera" / "modlab_gta_camera.addon64"
SCRIPT_SRC = ROOT / "addons" / "gta-camera" / "cleo" / "modlab-gta-camera.js"
ADDON_NAME, INI_NAME, LOG_NAME = "modlab_gta_camera.addon64", "modlab-camera.ini", "modlab-camera.log"
BUSY_NAME = "modlab-camera.busy"
SCRIPT_NAME = "CLEO/modlab-gta-camera[mem][dll].js"
OFF = ADDON_NAME + ".off"
DEFAULTS = {"film": True, "soft": False}      # the film look, and a softer far distance


def register(app, C):
    lock = threading.Lock()

    def place(game):
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        f = a.fs()
        g = a.game(game, f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        return a, f, g

    def rel(a, f, p):
        rt = a.root(f)
        return p[len(rt):].lstrip("/") if rt else p

    def read(f, g, name) -> str:
        p = f.find(G.join(g["win64"], name))
        try:
            return f.read_bytes(p).decode("utf-8", "replace") if p and (f.size(p) or 0) < 4 << 20 else ""
        except OSError:                 # the game has it open
            return ""

    def write(f, g, name, blob):
        p = G.join(g["win64"], name)
        with G.open_write(f, p) as out:
            out.write(blob)
        if f.read_bytes(p) != blob:
            raise HTTPException(502, f"controle mislukt: {p}")

    def cleo_ready(f, g) -> bool:
        try:
            st = C.gta_menu.win_state(f, g)["cleo"]
            return bool(st.get("asi") and st.get("dylib"))
        except Exception:   # noqa: BLE001
            return False

    def state(f, g) -> dict:
        names = {e.name.lower() for e in f.listdir(g["win64"])}
        on, off = ADDON_NAME in names, OFF in names
        ini = read(f, g, INI_NAME)
        st = {"installed": on or off, "enabled": on, **{k: value(ini, k) for k in DEFAULTS},
              "reshade": "dxgi.dll" in names and any(n.startswith("reshade") for n in names), "cleo": cleo_ready(f, g), "current": False}
        if st["installed"] and ADDON.is_file():
            script = f.find(G.join(g["win64"], SCRIPT_NAME))
            st["current"] = bool(script) and f.read_bytes(script) == SCRIPT_SRC.read_bytes() and \
                f.read_bytes(f.find(G.join(g["win64"], ADDON_NAME if on else OFF))) == ADDON.read_bytes()
        return st

    def last_run(f, g) -> str:
        """What the add-on did in the last session, from its log: working (it found the settings of the game and changes them), idle
        (loaded, but it changed nothing), skipped, missing (unknown game version) or '' when it was never loaded."""
        text = read(f, g, LOG_NAME)
        return next((k for k, w in (("skipped", "camera: skipped once"), ("missing", "camera: not active"),
                                    ("working", "working, settings of the game"), ("idle", "camera: ready")) if w in text), "")

    def value(ini: str, key: str) -> bool:
        m = re.search(rf"(?m)^{key}=(\d+)", ini)
        return bool(int(m[1])) if m else DEFAULTS[key]

    def with_values(text: str, values: dict) -> bytes:
        for key, on in values.items():
            line = f"{key}={int(on)}"
            text, n = re.subn(rf"(?m)^{key}=[^\r\n]*", line, text)
            if not n:
                text = f"[camera]\r\n{line}\r\n" + text.replace("[camera]", "", 1).lstrip("\r\n")
        return text.encode()

    def wanted(body: dict) -> dict:
        values = {k: body[k] for k in DEFAULTS if k in body}
        if not all(isinstance(v, bool) for v in values.values()):
            raise HTTPException(400, "film en soft moeten true of false zijn")
        return values

    @app.get("/api/gta/camera/{game}")
    def overview(game: str):
        a, f, g = place(game)
        return {"game": g["name"], **state(f, g), "running": a.running(f, g), "last_run": last_run(f, g)}

    @app.post("/api/gta/camera/{game}/install")
    def install(game: str, body: dict):
        """Put the add-on in the game, after a backup. dry_run is the default. film and soft: the two effects; without them an update
        keeps what was chosen. lang: language of the messages in the game."""
        values = wanted(body)
        if not ADDON.is_file() or not SCRIPT_SRC.is_file():
            raise HTTPException(500, "modlab_gta_camera.addon64 of het CLEO-script ontbreekt op de server (addons/gta-camera)")
        a, f, g = place(game)
        st = state(f, g)
        if not st["reshade"]:
            raise HTTPException(409, "ReShade ontbreekt in deze game: zet eerst ReShade in de game")
        if not st["cleo"]:
            raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
        plan = {"dry_run": True, "update": st["installed"]}
        if body.get("dry_run", True):
            return plan
        a.refuse_if_running(f, g)
        old = read(f, g, INI_NAME) or f"[camera]\r\ndutch={int(body.get('lang') != 'en')}\r\n"
        ini = with_values(old, {k: values.get(k, st[k]) for k in DEFAULTS})
        todo = [(INI_NAME, ini), (SCRIPT_NAME, SCRIPT_SRC.read_bytes()), (ADDON_NAME, ADDON.read_bytes())]
        with lock:
            man = a.backup([rel(a, f, G.join(g["win64"], n)) for n in (ADDON_NAME, OFF, INI_NAME, SCRIPT_NAME)], f"Filmkleur installeren ({g['name']})")
            try:
                for name, blob in todo:
                    write(f, g, name, blob)
                if p := f.find(G.join(g["win64"], OFF)):
                    f.remove(p)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
        return dict(plan, dry_run=False, backup=man["id"])

    @app.post("/api/gta/camera/{game}/settings")
    def choose(game: str, body: dict):
        """Which effects are on when the game starts. F4 and Shift+F4 change them while playing."""
        values = wanted(body)
        if not values:
            raise HTTPException(400, "geef film of soft mee")
        a, f, g = place(game)
        if not state(f, g)["installed"]:
            raise HTTPException(404, "de ModLab-filmkleur staat niet in de game")
        a.refuse_if_running(f, g)
        with lock:
            write(f, g, INI_NAME, with_values(read(f, g, INI_NAME), values))
        st = state(f, g)
        return {k: st[k] for k in DEFAULTS}

    @app.post("/api/gta/camera/{game}/toggle")
    def toggle(game: str, body: dict):
        """On and off: without the add-on the game uses its own colours."""
        a, f, g = place(game)
        st = state(f, g)
        if not st["installed"]:
            raise HTTPException(404, "de ModLab-filmkleur staat niet in de game")
        want = bool(body.get("enabled"))
        if want != st["enabled"]:
            a.refuse_if_running(f, g)
            old, new = (OFF, ADDON_NAME) if want else (ADDON_NAME, OFF)
            with lock:
                if p := f.find(G.join(g["win64"], new)):
                    f.remove(p)
                f.rename(f.find(G.join(g["win64"], old)), G.join(g["win64"], new))
        return {"installed": True, "enabled": want}

    @app.post("/api/gta/camera/{game}/restore")
    def restore(game: str):
        """Remove the add-on, its settings and its log from the game, after a backup."""
        a, f, g = place(game)
        a.refuse_if_running(f, g)
        files = [p for n in (ADDON_NAME, OFF, INI_NAME, LOG_NAME, BUSY_NAME, SCRIPT_NAME) if (p := f.find(G.join(g["win64"], n)))]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"Filmkleur weghalen ({g['name']})")
            for p in files:
                f.remove(p)
        return {"removed": len(files), "backup": man["id"]}
