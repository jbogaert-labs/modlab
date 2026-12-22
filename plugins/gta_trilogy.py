"""Plugin: GTA The Trilogy - The Definitive Edition (hoofdplugin). Bron, games vinden, status en back-ups.

De drie games (GTA III, Vice City, San Andreas) staan elk in een eigen map met dezelfde opbouw (Unreal Engine 4):
  <game>/Gameface/Binaries/Win64/<exe>          exe, ReShade (dxgi.dll), loaders en trainers
  <game>/Gameface/Content/Paks/pakchunk0-...pak  basisdata (handling.cfg e.d. onder OriginalData/<code>/data/)
  <game>/Gameface/Content/Paks/~mods/*_P.pak     pak-mods: worden na de basis geladen en winnen

Bron: dezelfde SMB-share (of lokale map) als Forza Horizon 6, met een eigen pad naar de Trilogy-map vanaf de root van
die share (standaard Games/GTA - The Trilogy - DE). Subplugins (gta_handling, gta_trainer) gebruiken C.gta.
Back-ups gaan naar <ouder van de Trilogy-map>/ModLab-backups/gta-trilogy/<stempel>/ op de game-pc, met manifest.
"""
from __future__ import annotations

import json
import re
import threading
import time

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_trilogy"
NAME = "GTA Trilogy DE"
SCRIPT = ""
OPS = []

DEFAULT_PATH = "Games/GTA - The Trilogy - DE"
BACKUP_DIR = "ModLab-backups/gta-trilogy"
GAMES = {
    "gta3": {"name": "GTA III", "dir": "GTA III - The Definitive Edition", "exe": "LibertyCity.exe", "code": "GTA3"},
    "vc": {"name": "GTA Vice City", "dir": "GTA Vice City - The Definitive Edition", "exe": "ViceCity.exe",
           "code": "ViceCity"},
    "sa": {"name": "GTA San Andreas", "dir": "GTA San Andreas - The Definitive Edition", "exe": "SanAndreas.exe",
           "code": "GTASA"},
}
WIN64 = "Gameface/Binaries/Win64"
PAKS = "Gameface/Content/Paks"
MODS = PAKS + "/~mods"
BASE_PAK = PAKS + "/pakchunk0-WindowsNoEditor.pak"
ID_RE = re.compile(r"\d{8}_\d{6}(_\d+)?")


def clean_path(p):
    if p is not None and not isinstance(p, str):
        raise HTTPException(400, "ongeldig pad")
    parts = [x for x in re.split(r"[\\/]+", p or "") if x and x != "."]
    if any(x == ".." for x in parts):
        raise HTTPException(400, "ongeldig pad")
    return "/".join(parts)


def game_key(k):
    if not isinstance(k, str) or k not in GAMES:
        raise HTTPException(400, f"onbekende game: {k} (kies gta3, vc of sa)")
    return k


def register(app, C):
    base = C.DATA / "gta"
    base.mkdir(parents=True, exist_ok=True)
    CFG = base / "config.json"
    lock = threading.Lock()

    def load_cfg():
        try:
            return json.loads(CFG.read_text())
        except (OSError, ValueError):
            return {}

    def save_cfg(c):
        tmp = CFG.with_suffix(".part")
        tmp.write_text(json.dumps(c, indent=1))
        tmp.replace(CFG)

    def fs():
        if not getattr(C, "share_fs", None):
            raise HTTPException(503, "gedeelde map nog niet ingesteld: stel hem in op de startpagina van ModLab")
        return C.share_fs()

    def root(f=None):
        """Echte pad van de Trilogy-map op de share."""
        f = f or fs()
        want = clean_path(load_cfg().get("path") or DEFAULT_PATH)
        real = f.find(want) if want else ""
        if real is None:
            raise HTTPException(404, f"map niet gevonden op de share: {want} (zoek hem via de startpagina: Gedeelde map → Wijzigen)")
        return real

    def games(f=None, rt=None):
        """{sleutel: {'dir': echt pad, 'exe': echt pad of None, ...}} voor de games die er staan."""
        f = f or fs()
        rt = root(f) if rt is None else rt
        out = {}
        for k, g in GAMES.items():
            d = f.find(G.join(rt, g["dir"]))
            if not d:
                continue
            exe = f.find(G.join(d, WIN64, g["exe"]))
            out[k] = {**g, "key": k, "path": d, "exe_path": exe, "win64": f.find(G.join(d, WIN64)),
                      "mods": f.find(G.join(d, MODS)), "base_pak": f.find(G.join(d, BASE_PAK))}
        return out

    def game(k, f=None):
        gs = games(f)
        if game_key(k) not in gs:
            raise HTTPException(404, f"{GAMES[k]['name']} niet gevonden in de Trilogy-map")
        return gs[k]

    def running(f, g):
        return G.locked(f, g["exe_path"]) if g.get("exe_path") else None

    def refuse_if_running(f, g):
        if running(f, g):
            raise HTTPException(409, f"{g['name']} draait ({g['exe']} is in gebruik). Sluit de game eerst af.")

    # ------------------------------------------------------------------ back-ups op de game-pc
    def backup_root(f, rt):
        parent = rt.rsplit("/", 1)[0] if "/" in rt else ""
        return G.join(parent, BACKUP_DIR)

    def new_id(f, br):
        stamp = time.strftime("%Y%m%d_%H%M%S")
        bid, n = stamp, 1
        while f.find(G.join(br, bid)):
            n += 1
            bid = f"{stamp}_{n}"
        return bid

    def write_json(f, rel, obj):
        with G.open_write(f, rel) as out:
            out.write(json.dumps(obj, indent=1).encode("utf-8"))

    def backup(rels, label):
        """Gerichte back-up van bestanden (paden relatief aan de Trilogy-map). Wat nog niet bestaat komt in 'absent'
        en wordt bij herstel weer verwijderd. Geeft het manifest terug."""
        f = fs()
        rt = root(f)
        br = backup_root(f, rt)
        with lock:
            bid = new_id(f, br)
            man = {"id": bid, "label": label or "", "created": time.time(), "source": f.desc, "root": rt,
                   "files": [], "absent": [], "complete": False, "restores": []}
            for r in dict.fromkeys(clean_path(x) for x in rels):
                if not r:
                    continue
                real = f.find(G.join(rt, r))
                if real:
                    rel = real[len(rt):].lstrip("/") if rt else real
                    n, sha = G.copy(f, real, f, G.join(br, bid, "files", rel))
                    man["files"].append({"rel": rel, "size": n, "sha256": sha})
                else:
                    man["absent"].append(r)
            man["complete"], man["finished"] = True, time.time()
            write_json(f, G.join(br, bid, "manifest.json"), man)
        return man

    def list_backups(f=None):
        f = f or fs()
        br = backup_root(f, root(f))
        real = f.find(br)
        out = []
        if not real:
            return out
        for e in f.listdir(real):
            if e.is_dir and ID_RE.fullmatch(e.name):
                try:
                    m = json.loads(f.read_bytes(G.join(real, e.name, "manifest.json")).decode("utf-8"))
                except Exception:
                    continue
                out.append({"id": m["id"], "label": m.get("label", ""), "created": m.get("created"),
                            "files": len(m.get("files", [])), "absent": len(m.get("absent", [])),
                            "complete": m.get("complete", False), "restores": m.get("restores", [])})
        return sorted(out, key=lambda m: m["id"], reverse=True)

    def restore(bid, dry_run=True):
        if not ID_RE.fullmatch(bid or ""):
            raise HTTPException(400, "ongeldig back-up-id")
        f = fs()
        rt = root(f)
        br = backup_root(f, rt)
        mp = f.find(G.join(br, bid, "manifest.json"))
        if not mp:
            raise HTTPException(404, "back-up niet gevonden")
        man = json.loads(f.read_bytes(mp).decode("utf-8"))
        write, remove = [], []
        for x in man.get("files", []):
            cur = f.find(G.join(rt, x["rel"]))
            if not cur or f.size(cur) != x["size"] or G.sha256_of(f, cur)[1] != x["sha256"]:
                write.append(x["rel"])
        for r in man.get("absent", []):
            if f.find(G.join(rt, r)):
                remove.append(r)
        # het manifest ligt op de game-pc: alleen paden binnen een gamemap terugzetten (nooit elders in de share)
        pres = [g["path"][len(rt):].lstrip("/").lower() + "/" for g in games(f, rt).values()]
        bad = [r for r in write + remove if not any(str(r).lower().startswith(p) for p in pres)]
        if bad:
            raise HTTPException(400, f"back-up {bid} noemt bestanden buiten de gamemappen ({bad[0][:120]}); niet "
                                     f"teruggezet")
        plan = {"id": bid, "label": man.get("label", ""), "write": write, "remove": remove}
        if dry_run:
            return {"dry_run": True, **plan}
        for g in games(f, rt).values():
            pre = g["path"][len(rt):].lstrip("/").lower() + "/"
            if any(r.lower().startswith(pre) for r in write + remove):
                refuse_if_running(f, g)
        with lock:
            for r in write:
                G.copy(f, G.join(br, bid, "files", r), f, f.find(G.join(rt, r)) or G.join(rt, r))
            for r in remove:
                f.remove(f.find(G.join(rt, r)))
            man.setdefault("restores", []).append({"at": time.time(), "written": len(write), "removed": len(remove)})
            write_json(f, mp, man)
        return {"dry_run": False, **plan}

    # gedeeld met de subplugins
    class Api:
        pass
    api = Api()
    api.fs, api.root, api.games, api.game, api.running = fs, root, games, game, running
    api.refuse_if_running, api.backup, api.restore, api.data = refuse_if_running, backup, restore, base
    C.gta = api

    # ------------------------------------------------------------------ endpoints
    @app.get("/api/gta/config")
    def cfg_get():
        return {"path": load_cfg().get("path") or DEFAULT_PATH, "default": DEFAULT_PATH}

    @app.post("/api/gta/config")
    def cfg_set(body: dict):
        c = load_cfg()
        c["path"] = clean_path(body.get("path") or DEFAULT_PATH)
        save_cfg(c)
        return {"path": c["path"]}

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except Exception as e:
            from plugins.fh6_cars import fs_error
            raise fs_error(e)

    @app.get("/api/gta/status")
    def status():
        out = {"path": load_cfg().get("path") or DEFAULT_PATH, "error": None, "games": {}}
        try:
            def go():
                f = fs()
                rt = root(f)
                out["source"] = f.desc
                out["root"] = rt
                for k, g in games(f, rt).items():
                    win = [e.name for e in f.listdir(g["win64"])] if g["win64"] else []
                    low = {n.lower() for n in win}
                    mods = [{"name": e.name, "size": e.size} for e in (f.listdir(g["mods"]) if g["mods"] else [])
                            if not e.is_dir and e.name.lower().endswith((".pak", ".pak.off"))]
                    out["games"][k] = {
                        "name": g["name"], "path": g["path"], "exe": bool(g["exe_path"]),
                        "exe_size": f.size(g["exe_path"]) if g["exe_path"] else None,
                        "running": running(f, g), "reshade": "dxgi.dll" in low and any(n.startswith("reshade")
                                                                                         for n in low),
                        "asi": sorted(n for n in win if n.lower().endswith(".asi")), "mods": mods}
            wrap(go)
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.get("/api/gta/backups")
    def backups():
        return wrap(lambda: {"backups": list_backups()})

    @app.post("/api/gta/restore")
    def restore_ep(body: dict):
        return wrap(lambda: restore(str(body.get("id") or ""), bool(body.get("dry_run", True))))
