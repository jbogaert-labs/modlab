"""Gedeelde bron (SMB-share of lokale map): controle en automatisch zoeken, voor de startpagina.

De SMB-share is de basis van alle mods: ModLab leest en schrijft daarmee de gamebestanden op de game-pc. De instellingen
zelf (server, share, gebruiker, wachtwoord, FH6-map) staan bij fh6_cars (/api/source); het pad naar GTA Trilogy DE bij
gta_trilogy (/api/gta/config). Hier:
  GET  /api/source/health  -> verbinding ok? FH6 gevonden? GTA Trilogy gevonden?
  POST /api/source/detect  -> zoekt op de share (tot 3 mappen diep) naar de FH6-map en de Trilogy-map;
                              GET /api/source/detect/status = hoeveel mappen al doorzocht zijn.
"""
from __future__ import annotations

import heapq
import re

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "source_health"
NAME = "Bron (SMB)"
SCRIPT = ""
OPS = []

GTA_DIRS = ("gta iii - the definitive edition", "gta vice city - the definitive edition",
            "gta san andreas - the definitive edition")
SKIP = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "system volume information",
        "users", "recovery", "perflogs", "msocache", "intel", "amd", "nvidia", "drivers"}
MAX_DIRS = 1500
MAX_DEPTH = 3
# folders where games usually are: searched first, and the only ones still searched once a game is found
LIKELY = re.compile(r"game|steam|common|epic|xbox|rockstar|forza|gta|grand theft|trilogy", re.I)
# default library folders that are too deep, or inside a skipped system folder: looked up directly
LIBRARIES = {"program files (x86)": "Steam/steamapps/common", "program files": "Epic Games",
             "steamlibrary": "steamapps/common", "steam": "steamapps/common"}
PROGRESS = {"running": False, "searched": 0, "found": 0}


def search(f, full=False, progress=None):
    """Looks for the FH6 folder and the GTA Trilogy folder, likely folders first and then level by level. Every folder costs
    a few round trips to the game PC, so without full=True it stops when both are found, and after the first find it
    only looks in likely folders. Never looks inside a game. stopped = folders were left out because of that."""
    fh6, gta, seen, order, stopped = [], [], 0, 0, False
    todo, queued = [(0, 0, 0, "")], {""}  # heap of (unlikely, depth, order, folder)

    def add(rel, depth, unlikely):
        nonlocal order
        if rel.lower() not in queued:
            queued.add(rel.lower())
            order += 1
            heapq.heappush(todo, (unlikely, depth, order, rel))

    while todo and seen < MAX_DIRS:
        if not full and fh6 and gta:
            stopped = True
            break
        unlikely, depth, _, rel = heapq.heappop(todo)
        if not full and unlikely and (fh6 or gta):
            stopped = True
            continue
        try:
            ents = f.listdir(rel)
        except Exception:  # noqa: BLE001 - no access or gone: the rest of the share still counts
            if not rel:     # the share itself: that is an error, not "no games"
                raise
            continue
        seen += 1
        low = {e.name.lower(): e for e in ents}
        is_fh6 = "forzahorizon6.exe" in low and ("media" in low or "mediapc" in low)
        if is_fh6:
            fh6.append(rel)
        if any(d in low and low[d].is_dir for d in GTA_DIRS):
            gta.append(rel)
        if progress is not None:
            progress.update(searched=seen, found=len(fh6) + len(gta))
        if is_fh6:
            continue
        for e in ents:
            name = e.name.lower()
            if not e.is_dir or name.startswith(("$", ".")) or name in GTA_DIRS:
                continue
            if name in LIBRARIES:
                add(G.join(rel, e.name, LIBRARIES[name]), min(depth + 1, MAX_DEPTH - 1), 0)
            if depth < MAX_DEPTH and name not in SKIP:
                add(G.join(rel, e.name), depth + 1, 0 if LIKELY.search(name) else 1)
    return {"fh6": fh6, "gta": gta, "searched": seen, "complete": not todo or seen < MAX_DIRS, "stopped": stopped}


def register(app, C):
    def cfg():
        try:
            return C.source_public() if getattr(C, "source_public", None) else {}
        except Exception:
            return {}

    @app.get("/api/source/health")
    def health():
        c = cfg()
        configured = bool(c.get("mode") == "local" or (c.get("server") and c.get("share")))
        out = {"configured": configured, "mode": c.get("mode", "smb"), "server": c.get("server", ""),
               "share": c.get("share", ""), "username": c.get("username", ""), "has_password": c.get("has_password"),
               "ok": False, "desc": None, "error": None,
               "fh6": {"path": c.get("game_path", ""), "ok": False, "error": None, "loader": None},
               "gta": {"path": None, "ok": False, "games": [], "error": None}}
        if not configured:
            out["error"] = "nog geen bron ingesteld"
            return out
        try:
            f = C.share_fs()
            f.listdir("")
            out["ok"], out["desc"] = True, f.desc
        except HTTPException as e:
            out["error"] = e.detail
            return out
        except Exception as e:  # noqa: BLE001
            from plugins.fh6_cars import fs_error
            out["error"] = fs_error(e).detail
            return out
        try:
            g = C.game_fs()
            out["fh6"]["ok"] = True
            # zip-mods (motorgeluid, auto-zips) laadt de game alleen met de mod-lader en zijn lijst naast de exe
            names = {e.name.lower() for e in g.listdir("")}
            out["fh6"]["loader"] = {"dll": "wevtapi.dll" in names, "manifest": "zipmanifest.user.xml" in names}
        except HTTPException as e:
            out["fh6"]["error"] = e.detail
        except Exception:  # noqa: BLE001  de maplijst mislukt: dan alleen geen melding over de mod-lader
            pass
        if getattr(C, "gta", None):
            try:
                rt = C.gta.root()
                out["gta"]["path"] = rt
                out["gta"]["games"] = [g["name"] for g in C.gta.games(None, rt).values()]
                out["gta"]["ok"] = bool(out["gta"]["games"])
                if not out["gta"]["ok"]:
                    out["gta"]["error"] = "geen van de drie games gevonden in deze map"
            except HTTPException as e:
                out["gta"]["error"] = e.detail
        return out

    @app.get("/api/source/detect/status")
    def detect_status():
        """Progress of the running search, for the setup dialog."""
        return dict(PROGRESS)

    @app.post("/api/source/detect")
    def detect(body: dict | None = None):
        """Zoekt vanaf de root van de share naar de FH6-map (met forzahorizon6.exe en media/mediapc) en de Trilogy-
        map (met de mappen van de drie games), zie search(). {"full": true} = niet stoppen bij de eerste vondst."""
        try:
            f = C.share_fs()
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            from plugins.fh6_cars import fs_error
            raise fs_error(e)
        PROGRESS.update(running=True, searched=0, found=0)
        try:
            return search(f, full=bool((body or {}).get("full")), progress=PROGRESS)
        except Exception as e:  # noqa: BLE001
            from plugins.fh6_cars import fs_error
            raise fs_error(e)
        finally:
            PROGRESS["running"] = False
