"""GTA Trilogy sub-plugin: ModLab weather in GTA III, Vice City and San Andreas DE (page ui/gta-weather.html).

The add-on (addons/gta-weather, a ReShade add-on next to dxgi.dll) replaces the colours of the sky, the haze, the sun and the
clouds and the order of the weather types while the game runs. No file of the game changes. This plugin puts the add-on in
the game after a backup, switches it off and on (.off behind its name) and removes it again. A small CLEO Redux script
loads it, because the standard version of ReShade does not load add-ons by itself. The sliders are in the game
itself (ReShade, Home key) and are kept in modlab-weather.ini, which an update leaves as it is.
"""
from __future__ import annotations

import threading
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_weather"
NAME = "GTA Weer"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-weather" / "modlab_gta_weather.addon64"
SCRIPT_SRC = ROOT / "addons" / "gta-weather" / "cleo" / "modlab-gta-weather.js"
ADDON_NAME, INI_NAME, LOG_NAME = "modlab_gta_weather.addon64", "modlab-weather.ini", "modlab-weather.log"
BUSY_NAME = "modlab-weather.busy"
SCRIPT_NAME = "CLEO/modlab-gta-weather[mem][dll].js"
OFF = ADDON_NAME + ".off"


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

    def cleo_ready(f, g) -> bool:
        try:
            st = C.gta_menu.win_state(f, g)["cleo"]
            return bool(st.get("asi") and st.get("dylib"))
        except Exception:   # noqa: BLE001
            return False

    def state(f, g) -> dict:
        names = {e.name.lower() for e in f.listdir(g["win64"])}
        on, off = ADDON_NAME in names, OFF in names
        st = {"installed": on or off, "enabled": on, "ini": INI_NAME in names,
              "reshade": "dxgi.dll" in names and any(n.startswith("reshade") for n in names), "cleo": cleo_ready(f, g), "current": False}
        if st["installed"] and ADDON.is_file():
            script = f.find(G.join(g["win64"], SCRIPT_NAME))
            st["current"] = bool(script) and f.read_bytes(script) == SCRIPT_SRC.read_bytes() and \
                f.read_bytes(f.find(G.join(g["win64"], ADDON_NAME if on else OFF))) == ADDON.read_bytes()
        return st

    def rel(a, f, p):
        rt = a.root(f)
        return p[len(rt):].lstrip("/") if rt else p

    def last_run(f, g) -> str:
        """What the add-on did in the last session, from its log: working, off, classic, skipped, missing (unknown game version)
        or '' when it was never loaded."""
        p = f.find(G.join(g["win64"], LOG_NAME))
        try:
            lines = f.read_bytes(p).decode("utf-8", "replace").splitlines() if p and (f.size(p) or 0) < 4 << 20 else []
        except OSError:                 # the game has it open
            lines = []
        said = next((x for x in reversed(lines) if x.startswith("ModLab weather: ")), "")
        return next((k for k, w in (("skipped", "skipped once"), ("missing", "not active"), ("classic", "Classic Lighting"), ("off", "switched off"),
                                    ("working", "working")) if w in said), "")

    def install(game: str, dry_run: bool = True, dutch: bool = True) -> dict:
        if not ADDON.is_file() or not SCRIPT_SRC.is_file():
            raise HTTPException(500, "modlab_gta_weather.addon64 of het CLEO-script ontbreekt op de server (addons/gta-weather)")
        a, f, g = place(game)
        st = state(f, g)
        if not st["reshade"]:
            raise HTTPException(409, "ReShade ontbreekt in deze game: zet eerst ReShade in de game")
        if not st["cleo"]:
            raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
        plan = {"dry_run": True, "update": st["installed"]}
        if dry_run:
            return plan
        a.refuse_if_running(f, g)
        todo = [] if st["ini"] else [(INI_NAME, f"[weather]\r\ndutch={int(dutch)}\r\n".encode())]
        todo += [(SCRIPT_NAME, SCRIPT_SRC.read_bytes()), (ADDON_NAME, ADDON.read_bytes())]
        with lock:
            man = a.backup([rel(a, f, G.join(g["win64"], n)) for n in (ADDON_NAME, OFF, INI_NAME, SCRIPT_NAME)], f"Weer installeren ({g['name']})")
            try:
                for name, blob in todo:
                    p = G.join(g["win64"], name)
                    with G.open_write(f, p) as out:
                        out.write(blob)
                    if f.read_bytes(p) != blob:
                        raise HTTPException(502, f"controle mislukt: {p}")
                if p := f.find(G.join(g["win64"], OFF)):
                    f.remove(p)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
        return dict(plan, dry_run=False, backup=man["id"])

    def restore(game: str) -> dict:
        a, f, g = place(game)
        a.refuse_if_running(f, g)
        files = [p for n in (ADDON_NAME, OFF, INI_NAME, LOG_NAME, BUSY_NAME, SCRIPT_NAME) if (p := f.find(G.join(g["win64"], n)))]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"Weer weghalen ({g['name']})")
            for p in files:
                f.remove(p)
        return {"removed": len(files), "backup": man["id"]}

    @app.get("/api/gta/weather/{game}")
    def overview(game: str):
        a, f, g = place(game)
        return {"game": g["name"], **state(f, g), "running": a.running(f, g), "last_run": last_run(f, g)}

    @app.post("/api/gta/weather/{game}/install")
    def install_ep(game: str, body: dict):
        """Put the add-on in the game, after a backup. dry_run is the default. lang: language of the sliders in the game."""
        return install(game, bool(body.get("dry_run", True)), body.get("lang") != "en")

    @app.post("/api/gta/weather/{game}/toggle")
    def toggle(game: str, body: dict):
        """On and off: without the add-on the game uses its own weather."""
        a, f, g = place(game)
        st = state(f, g)
        if not st["installed"]:
            raise HTTPException(404, "het ModLab-weer staat niet in de game")
        want = bool(body.get("enabled"))
        if want != st["enabled"]:
            a.refuse_if_running(f, g)
            old, new = (OFF, ADDON_NAME) if want else (ADDON_NAME, OFF)
            with lock:
                if p := f.find(G.join(g["win64"], new)):
                    f.remove(p)
                f.rename(f.find(G.join(g["win64"], old)), G.join(g["win64"], new))
        return {"installed": True, "enabled": want}

    @app.post("/api/gta/weather/{game}/restore")
    def restore_ep(game: str):
        """Remove the add-on, its settings and its log from the game, after a backup."""
        return restore(game)

    C.gta_weather = type("GtaWeatherApi", (), {"install": staticmethod(install), "restore": staticmethod(restore),
                                               "overview": staticmethod(overview)})()
