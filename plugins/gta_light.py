"""GTA Trilogy sub-plugin: ModLab light in GTA III, Vice City and San Andreas DE (page ui/gta-light.html).

The add-on (addons/gta-light, a ReShade add-on next to dxgi.dll) switches on light that Unreal Engine has in it but that the
game leaves off: indirect light, contact shadows, more reflections. No file of the game changes. This plugin puts the add-on
in the game after a backup, switches it off and on (.off behind its name), chooses how heavy it is and removes it again. A
small CLEO Redux script loads it, because the standard version of ReShade does not load add-ons by itself.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_light"
NAME = "GTA Licht"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-light" / "modlab_gta_light.addon64"
SCRIPT_SRC = ROOT / "addons" / "gta-light" / "cleo" / "modlab-gta-light.js"
ADDON_NAME, INI_NAME, LOG_NAME = "modlab_gta_light.addon64", "modlab-light.ini", "modlab-light.log"
BUSY_NAME = "modlab-light.busy"
SCRIPT_NAME = "CLEO/modlab-gta-light[mem][dll].js"
OFF = ADDON_NAME + ".off"
MODES = {"game": 0, "normal": 1, "full": 2, "lite": 3}      # the numbers of addons/gta-light/cvars.h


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
        mode = re.search(r"(?m)^mode=(\d+)", read(f, g, INI_NAME))
        number = int(mode[1]) if mode else MODES["normal"]
        st = {"installed": on or off, "enabled": on, "mode": next((k for k, v in MODES.items() if v == number), "normal"),
              "reshade": "dxgi.dll" in names and any(n.startswith("reshade") for n in names), "cleo": cleo_ready(f, g), "current": False}
        if st["installed"] and ADDON.is_file():
            script = f.find(G.join(g["win64"], SCRIPT_NAME))
            st["current"] = bool(script) and f.read_bytes(script) == SCRIPT_SRC.read_bytes() and \
                f.read_bytes(f.find(G.join(g["win64"], ADDON_NAME if on else OFF))) == ADDON.read_bytes()
        return st

    def last_run(f, g) -> str:
        """What the add-on did in the last session, from its log: working, skipped, missing (unknown game version) or '' when it
        was never loaded."""
        text = read(f, g, LOG_NAME)
        return next((k for k, w in (("skipped", "light: skipped once"), ("missing", "light: not active"), ("working", "light: ready")) if w in text), "")

    def with_mode(text: str, mode: str) -> bytes:
        line = f"mode={MODES[mode]}"
        text, n = re.subn(r"(?m)^mode=[^\r\n]*", line, text)
        return (text if n else f"[light]\r\n{line}\r\n" + text.replace("[light]", "", 1).lstrip("\r\n")).encode()

    def wanted(body: dict, default=None):
        mode = body.get("mode", default)
        if mode is not None and (not isinstance(mode, str) or mode not in MODES):
            raise HTTPException(400, "onbekende stand")
        return mode

    @app.get("/api/gta/light/{game}")
    def overview(game: str):
        a, f, g = place(game)
        return {"game": g["name"], **state(f, g), "running": a.running(f, g), "last_run": last_run(f, g)}

    @app.post("/api/gta/light/{game}/install")
    def install(game: str, body: dict):
        """Put the add-on in the game, after a backup. dry_run is the default. mode: lite, normal or full; without it an update keeps
        the mode that was chosen. lang: language of the messages in the game."""
        mode = wanted(body)
        if not ADDON.is_file() or not SCRIPT_SRC.is_file():
            raise HTTPException(500, "modlab_gta_light.addon64 of het CLEO-script ontbreekt op de server (addons/gta-light)")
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
        old = read(f, g, INI_NAME)
        ini = with_mode(old or f"[light]\r\ndutch={int(body.get('lang') != 'en')}\r\nmode=1\r\n", mode or st["mode"])
        todo = [(INI_NAME, ini), (SCRIPT_NAME, SCRIPT_SRC.read_bytes()), (ADDON_NAME, ADDON.read_bytes())]
        with lock:
            man = a.backup([rel(a, f, G.join(g["win64"], n)) for n in (ADDON_NAME, OFF, INI_NAME, SCRIPT_NAME)], f"Licht installeren ({g['name']})")
            try:
                for name, blob in todo:
                    write(f, g, name, blob)
                if p := f.find(G.join(g["win64"], OFF)):
                    f.remove(p)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
        return dict(plan, dry_run=False, backup=man["id"])

    @app.post("/api/gta/light/{game}/mode")
    def choose(game: str, body: dict):
        """How heavy the light is when the game starts. F8 changes it while playing."""
        mode = wanted(body, "")
        a, f, g = place(game)
        if not state(f, g)["installed"]:
            raise HTTPException(404, "het ModLab-licht staat niet in de game")
        a.refuse_if_running(f, g)
        with lock:
            write(f, g, INI_NAME, with_mode(read(f, g, INI_NAME), mode))
        return {"mode": mode}

    @app.post("/api/gta/light/{game}/toggle")
    def toggle(game: str, body: dict):
        """On and off: without the add-on the game uses its own light."""
        a, f, g = place(game)
        st = state(f, g)
        if not st["installed"]:
            raise HTTPException(404, "het ModLab-licht staat niet in de game")
        want = bool(body.get("enabled"))
        if want != st["enabled"]:
            a.refuse_if_running(f, g)
            old, new = (OFF, ADDON_NAME) if want else (ADDON_NAME, OFF)
            with lock:
                if p := f.find(G.join(g["win64"], new)):
                    f.remove(p)
                f.rename(f.find(G.join(g["win64"], old)), G.join(g["win64"], new))
        return {"installed": True, "enabled": want}

    @app.post("/api/gta/light/{game}/restore")
    def restore(game: str):
        """Remove the add-on, its settings and its log from the game, after a backup."""
        a, f, g = place(game)
        a.refuse_if_running(f, g)
        files = [p for n in (ADDON_NAME, OFF, INI_NAME, LOG_NAME, BUSY_NAME, SCRIPT_NAME) if (p := f.find(G.join(g["win64"], n)))]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"Licht weghalen ({g['name']})")
            for p in files:
                f.remove(p)
        return {"removed": len(files), "backup": man["id"]}
