"""GTA Trilogy sub-plugin: removes the ModLab light of version 1.26.0 from San Andreas DE (page ui/gta-light.html).

That version could install a ReShade add-on with extra light. It made the picture flicker, so ModLab no longer offers it. This
plugin only tells whether it is still in the game and takes it out, after a backup.
"""
from __future__ import annotations

import threading

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_light"
NAME = "GTA Licht"
SCRIPT = ""
OPS = []

ADDON_NAME, INI_NAME, LOG_NAME = "modlab_gta_light.addon64", "modlab-light.ini", "modlab-light.log"
BUSY_NAME = "modlab-light.busy"
SCRIPT_NAME = "CLEO/modlab-gta-light[mem][dll].js"
OFF = ADDON_NAME + ".off"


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

    @app.get("/api/gta/light/sa")
    def overview():
        a, f, g = place()
        names = {e.name.lower() for e in f.listdir(g["win64"])}
        return {"game": g["name"], "installed": ADDON_NAME in names or OFF in names, "running": a.running(f, g)}

    @app.post("/api/gta/light/sa/restore")
    def restore():
        """Remove the add-on, its settings and its log from the game, after a backup."""
        a, f, g = place()
        a.refuse_if_running(f, g)
        files = [p for n in (ADDON_NAME, OFF, INI_NAME, LOG_NAME, BUSY_NAME, SCRIPT_NAME) if (p := f.find(G.join(g["win64"], n)))]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"Licht weghalen ({g['name']})")
            for p in files:
                f.remove(p)
        return {"removed": len(files), "backup": man["id"]}
