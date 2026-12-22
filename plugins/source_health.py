"""Gedeelde bron (SMB-share of lokale map): controle en automatisch zoeken, voor de startpagina.

De SMB-share is de basis van alle mods: ModLab leest en schrijft daarmee de gamebestanden op de game-pc. De instellingen
zelf (server, share, gebruiker, wachtwoord, FH6-map) staan bij fh6_cars (/api/source); het pad naar GTA Trilogy DE bij
gta_trilogy (/api/gta/config). Hier:
  GET  /api/source/health  -> verbinding ok? FH6 gevonden? GTA Trilogy gevonden?
  POST /api/source/detect  -> zoekt op de share (tot 3 mappen diep) naar de FH6-map en de Trilogy-map.
"""
from __future__ import annotations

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

    @app.post("/api/source/detect")
    def detect():
        """Zoekt vanaf de root van de share naar de FH6-map (met forzahorizon6.exe en media/mediapc) en de Trilogy-
        map (met de mappen van de drie games). Tot 3 niveaus diep, systeemmappen overgeslagen."""
        try:
            f = C.share_fs()
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            from plugins.fh6_cars import fs_error
            raise fs_error(e)
        fh6, gta, seen = [], [], 0
        todo = [("", 0)]
        while todo and seen < MAX_DIRS:
            rel, depth = todo.pop(0)
            try:
                ents = f.listdir(rel)
            except Exception:
                continue
            seen += 1
            low = {e.name.lower(): e for e in ents}
            if "forzahorizon6.exe" in low and ("media" in low or "mediapc" in low):
                fh6.append(rel)
            if any(d in low and low[d].is_dir for d in GTA_DIRS):
                gta.append(rel)
            if depth < 3:
                for e in ents:
                    if e.is_dir and e.name.lower() not in SKIP and not e.name.startswith(("$", ".")):
                        todo.append((G.join(rel, e.name), depth + 1))
        return {"fh6": fh6, "gta": gta, "searched": seen, "complete": not todo}
