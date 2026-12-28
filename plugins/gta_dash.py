"""GTA Trilogy sub-plugin: the ModLab speedometer in San Andreas DE (page ui/gta-dash.html).

The add-on (addons/gta-dash, a ReShade add-on next to dxgi.dll) draws a dial with speed, engine speed and gear while the player
drives. No file of the game changes. This plugin puts the add-on in the game after a backup, switches it off and on (.off
behind its name), sets unit and size and removes it again. A small CLEO Redux script loads it and reports the vehicle.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_dash"
NAME = "GTA Snelheidsmeter"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-dash" / "modlab_gta_dash.addon64"
SCRIPT_SRC = ROOT / "addons" / "gta-dash" / "cleo" / "modlab-gta-dash.js"
ADDON_NAME, INI_NAME, LOG_NAME = "modlab_gta_dash.addon64", "modlab-dash.ini", "modlab-dash.log"
SCRIPT_NAME = "CLEO/modlab-gta-dash[mem][dll].js"
OFF = ADDON_NAME + ".off"
SIZE = (60, 160)                    # percent; same as in addons/gta-dash/modlab_gta_dash.cpp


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
        text = read(f, g, INI_NAME)
        num = lambda key, d: int(m[1]) if (m := re.search(rf"(?m)^{key}=(\d{{1,4}})\s*$", text)) else d     # noqa: E731
        st = {"installed": on or off, "enabled": on, "shown": num("on", 1) != 0, "mph": num("mph", 0) == 1,
              "size": max(SIZE[0], min(SIZE[1], num("size", 100))),
              "reshade": "dxgi.dll" in names and any(n.startswith("reshade") for n in names), "cleo": cleo_ready(f, g), "current": False}
        if st["installed"] and ADDON.is_file():
            script = f.find(G.join(g["win64"], SCRIPT_NAME))
            st["current"] = bool(script) and f.read_bytes(script) == SCRIPT_SRC.read_bytes() and \
                f.read_bytes(f.find(G.join(g["win64"], ADDON_NAME if on else OFF))) == ADDON.read_bytes()
        return st

    def with_values(text: str, **values) -> bytes:
        for key, v in values.items():
            text, n = re.subn(rf"(?m)^{key}=[^\r\n]*", f"{key}={int(v)}", text)
            if not n:
                text = f"[dash]\r\n{key}={int(v)}\r\n" + text.replace("[dash]", "", 1).lstrip("\r\n")
        return text.encode()

    def wanted(body: dict) -> dict:
        """The settings in a request, checked: {mph, size}."""
        out = {}
        if (mph := body.get("mph")) is not None:
            if not isinstance(mph, bool):
                raise HTTPException(400, "mph moet true of false zijn")
            out["mph"] = mph
        if (size := body.get("size")) is not None:
            if isinstance(size, bool) or not isinstance(size, int) or not SIZE[0] <= size <= SIZE[1]:
                raise HTTPException(400, f"grootte moet tussen {SIZE[0]} en {SIZE[1]} liggen")
            out["size"] = size
        return out

    @app.get("/api/gta/dash/sa")
    def overview():
        a, f, g = place()
        return {"game": g["name"], **state(f, g), "running": a.running(f, g)}

    @app.post("/api/gta/dash/sa/install")
    def install(body: dict):
        """Put the add-on in the game, after a backup. dry_run is the default. An update keeps the unit and size that
        were chosen. mph, size: see settings. lang: language of the texts in the game."""
        values = wanted(body)
        if not ADDON.is_file() or not SCRIPT_SRC.is_file():
            raise HTTPException(500, "modlab_gta_dash.addon64 of het CLEO-script ontbreekt op de server (addons/gta-dash)")
        a, f, g = place()
        st = state(f, g)
        if not st["reshade"]:
            raise HTTPException(409, "ReShade ontbreekt in deze game: zet eerst ReShade in de game")
        if not st["cleo"]:
            raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
        plan = {"dry_run": True, "update": st["installed"]}
        if body.get("dry_run", True):
            return plan
        a.refuse_if_running(f, g)
        ini = with_values(read(f, g, INI_NAME), dutch=body.get("lang") != "en", on=True, **values)
        todo = [(INI_NAME, ini), (SCRIPT_NAME, SCRIPT_SRC.read_bytes()), (ADDON_NAME, ADDON.read_bytes())]
        with lock:
            man = a.backup([rel(a, f, G.join(g["win64"], n)) for n in (ADDON_NAME, OFF, INI_NAME, SCRIPT_NAME)], f"Snelheidsmeter installeren ({g['name']})")
            try:
                for name, blob in todo:
                    write(f, g, name, blob)
                if p := f.find(G.join(g["win64"], OFF)):
                    f.remove(p)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
        return dict(plan, dry_run=False, backup=man["id"])

    @app.post("/api/gta/dash/sa/settings")
    def settings(body: dict):
        """Unit (mph: true or false) and size in percent. The F2 menu changes them while playing."""
        values = wanted(body)
        a, f, g = place()
        if not state(f, g)["installed"]:
            raise HTTPException(404, "de snelheidsmeter staat niet in de game")
        a.refuse_if_running(f, g)
        with lock:
            write(f, g, INI_NAME, with_values(read(f, g, INI_NAME), **values))
        st = state(f, g)
        return {"mph": st["mph"], "size": st["size"]}

    @app.post("/api/gta/dash/sa/toggle")
    def toggle(body: dict):
        """On and off. Switching on also shows a dial that was hidden in the F2 menu."""
        a, f, g = place()
        st = state(f, g)
        if not st["installed"]:
            raise HTTPException(404, "de snelheidsmeter staat niet in de game")
        want = bool(body.get("enabled"))
        if want and not st["shown"]:
            a.refuse_if_running(f, g)
            with lock:
                write(f, g, INI_NAME, with_values(read(f, g, INI_NAME), on=True))
        if want != st["enabled"]:
            a.refuse_if_running(f, g)
            old, new = (OFF, ADDON_NAME) if want else (ADDON_NAME, OFF)
            with lock:
                if p := f.find(G.join(g["win64"], new)):
                    f.remove(p)
                f.rename(f.find(G.join(g["win64"], old)), G.join(g["win64"], new))
        return {"installed": True, "enabled": want}

    @app.post("/api/gta/dash/sa/restore")
    def restore():
        """Remove the add-on, its settings and its log from the game, after a backup."""
        a, f, g = place()
        a.refuse_if_running(f, g)
        files = [p for n in (ADDON_NAME, OFF, INI_NAME, LOG_NAME, SCRIPT_NAME) if (p := f.find(G.join(g["win64"], n)))]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"Snelheidsmeter weghalen ({g['name']})")
            for p in files:
                f.remove(p)
        return {"removed": len(files), "backup": man["id"]}
