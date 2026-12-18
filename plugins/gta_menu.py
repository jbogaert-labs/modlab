"""Subplugin GTA Trilogy: eigen modmenu in de game (ReShade-add-on), installeren en gegevens bijhouden.

Het menu is een ReShade-add-on (addons/gta-menu, gebouwd als vendor/gta-menu/modlab_gta_menu.addon64). ReShade staat al
in de drie games (dxgi.dll) en laadt *.addon64 uit Gameface/Binaries/Win64. F1 opent het menu met:
  - Cheats: alle codes van de game; klik = het menu typt de code (geen geheugenpatches).
  - Auto's: alle auto's (modelnamen uit de pak), beschrijving, welke ModLab-pak ze vervangt, en 'Spawnen' voor auto's
    met een spawn-cheat.
De gegevens staan in modlab-gta-menu.txt naast de add-on; ModLab schrijft dat bestand (ook na het installeren van een
auto-pak). Beschrijvingen per auto zijn hier in te vullen; later vult de GTA V-automod ze in.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G
from plugins import gta_trainer as TR
from plugins import gta_trilogy as T

ID = "gta_menu"
NAME = "GTA Modmenu"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-menu" / "modlab_gta_menu.addon64"
ADDON_NAME = "modlab_gta_menu.addon64"
DATA_NAME = "modlab-gta-menu.txt"
VERSION = "1.0.0"
KEYS = {"F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78,
        "F10": 0x79, "F11": 0x7A}
# Spawn-cheats per game: code -> modelnaam. Een auto krijgt alleen een spawnknop als het model echt in de game staat.
SPAWN = {
    "gta3": {"GIVEUSATANK": "rhino"},
    "vc": {"PANZER": "rhino", "GETTHEREFAST": "sabretur", "RUBBISHCAR": "trash", "BETTERTHANWALKING": "caddy",
           "THELASTRIDE": "romero", "ROCKANDROLLCAR": "lovefist", "TRAVELINSTYLE": "bloodra",
           "GETTHEREQUICKLY": "bloodrb", "GETTHEREVERYFASTINDEED": "hotrina", "GETTHEREAMAZINGLYFAST": "hotrinb"},
    "sa": {"AIWPRTON": "rhino", "OHDUDE": "hunter", "JUMPJET": "hydra", "KRIJEBR": "stretch", "AQTBCODX": "romero",
           "RZHSUEW": "caddy", "AKJJYGLC": "quad", "EEGCYXT": "dozer", "URKQSRK": "stunt", "VQIMAHA": "vortex",
           "UBHYZHQ": "trash", "CQZIJMB": "bloodra"},
}
MODEL_RE = re.compile(r"[a-z0-9_]{1,32}")


def clean(s, n=300):
    """Tekst voor het tab-gescheiden bestand: geen tabs of regeleinden."""
    return re.sub(r"[\t\r\n]+", " ", str(s or "")).strip()[:n]


def build_data(game_name, lang, key, cheats, cars):
    """Inhoud van modlab-gta-menu.txt. cars = [{model, label, description, spawn, replaced}]."""
    out = [f"# ModLab GTA menu: gegevens, geschreven door ModLab op {time.strftime('%Y-%m-%d %H:%M')}",
           f"version\t{VERSION}", f"game\t{clean(game_name)}", f"lang\t{'en' if lang == 'en' else 'nl'}",
           f"key\t{int(key)}"]
    out += [f"cheat\t{clean(c)}\t{clean(nl)}\t{clean(en)}" for c, nl, en in cheats]
    out += [f"car\t{clean(c['model'], 32)}\t{clean(c.get('label') or c['model'], 60)}\t{clean(c.get('description'))}\t"
            f"{clean(c.get('spawn'), 32)}\t{clean(c.get('replaced'), 120)}" for c in cars]
    return ("\n".join(out) + "\n").encode("utf-8")


def register(app, C):
    base = C.DATA / "gta"
    base.mkdir(parents=True, exist_ok=True)
    DESC = base / "car-descriptions.json"
    CFG = base / "menu.json"
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def load(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def save(p, obj):
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
        tmp.replace(p)

    def cfg():
        c = load(CFG, {})
        c.setdefault("lang", "nl")
        c.setdefault("key", "F1")
        return c

    def addon_bytes():
        if not ADDON.is_file():
            raise HTTPException(500, "modmenu-add-on ontbreekt op de server (vendor/gta-menu): bouw hem met "
                                     "addons/gta-menu/build.sh")
        return ADDON.read_bytes()

    def car_list(f, g, k):
        models = set()
        if getattr(C, "gta_cars", None):
            try:
                models = C.gta_cars.base_vehicles(f, g) or set()
            except Exception:
                models = set()
        replaced = {}
        if getattr(C, "gta_cars", None):
            mine, others = C.gta_cars.installed(f, g)
            for item in mine + others:
                if item["enabled"]:
                    for m in item["cars"]:
                        replaced[m] = item["file"]
        desc = load(DESC, {}).get(k, {})
        spawn = {m: code for code, m in SPAWN.get(k, {}).items()}
        out = []
        for m in sorted(models | set(desc)):
            d = desc.get(m, {})
            out.append({"model": m, "label": d.get("label") or m.capitalize(), "description": d.get("description", ""),
                        "spawn": spawn.get(m, "") if m in models else "", "replaced": replaced.get(m, "")})
        return out

    def data_for(f, g, k):
        c = cfg()
        return build_data(g["name"], c["lang"], KEYS.get(c["key"], 0x70), TR.CHEATS.get(k, []), car_list(f, g, k))

    def win_state(f, g):
        names = {e.name.lower(): e.name for e in f.listdir(g["win64"])} if g.get("win64") else {}
        reshade = "dxgi.dll" in names and any(n.startswith("reshade") for n in names)
        on, off = names.get(ADDON_NAME), names.get(ADDON_NAME + ".off")
        return {"reshade": reshade, "installed": bool(on or off), "enabled": bool(on), "file": on or off,
                "data": bool(names.get(DATA_NAME.lower()))}

    def rel(a, f, *parts):
        rt = a.root(f)
        return G.join(*parts)[len(rt):].lstrip("/") if rt else G.join(*parts)

    def write(f, target, data):
        with G.open_write(f, target) as out:
            out.write(data)
        if f.size(target) != len(data):
            raise HTTPException(502, f"controle mislukt: {target}")

    # ------------------------------------------------------------------ endpoints
    @app.get("/api/gta/menu/status")
    def status():
        out = {"config": cfg(), "keys": list(KEYS), "addon": ADDON.is_file(), "version": VERSION, "games": {},
               "error": None}
        if ADDON.is_file():
            out["addon_sha256"] = hashlib.sha256(ADDON.read_bytes()).hexdigest()
        try:
            a = api()
            f = a.fs()
            for k, g in a.games(f).items():
                out["games"][k] = {"name": g["name"], **win_state(f, g), "running": a.running(f, g)}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/menu/config")
    def set_cfg(body: dict):
        c = cfg()
        if "lang" in body:
            c["lang"] = "en" if body["lang"] == "en" else "nl"
        if "key" in body:
            if body["key"] not in KEYS:
                raise HTTPException(400, "toets moet F1 t/m F11 zijn")
            c["key"] = body["key"]
        save(CFG, c)
        return c

    @app.get("/api/gta/menu/cars/{k}")
    def cars(k: str):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        return {"cars": car_list(f, g, k)}

    @app.post("/api/gta/menu/descriptions/{k}")
    def set_desc(k: str, body: dict):
        """{model: {label, description}}; lege velden = weghalen."""
        T.game_key(k)
        allx = load(DESC, {})
        cur = allx.setdefault(k, {})
        for m, v in (body or {}).items():
            m = str(m).lower()
            if not MODEL_RE.fullmatch(m):
                raise HTTPException(400, f"ongeldige modelnaam: {m}")
            v = v or {}
            entry = dict(cur.get(m, {}))   # andere velden (bv. 'lijkt op' en motorbank van de autolijst) blijven staan
            for kk in ("label", "description"):
                if v.get(kk):
                    entry[kk] = clean(v.get(kk), 60 if kk == "label" else 300)
                else:
                    entry.pop(kk, None)
            if entry:
                cur[m] = entry
            else:
                cur.pop(m, None)
        save(DESC, allx)
        return {"count": len(cur)}

    @app.get("/api/gta/menu/preview/{k}")
    def preview(k: str):
        T.game_key(k)
        a = api()
        f = a.fs()
        return {"text": data_for(f, a.game(k, f), k).decode("utf-8")}

    @app.post("/api/gta/menu/install")
    def install(body: dict):
        """games (lijst), dry_run (standaard true). Schrijft de add-on en het gegevensbestand naar Win64."""
        keys = [T.game_key(k) for k in (body.get("games") or [])]
        if not keys:
            raise HTTPException(400, "kies minstens één game")
        blob = addon_bytes()
        a = api()
        f = a.fs()
        plans = {}
        for k in keys:
            g = a.game(k, f)
            st = win_state(f, g)
            warn = [] if st["reshade"] else [{
                "nl": "ReShade (dxgi.dll) niet gevonden in deze game: het menu werkt alleen met ReShade met add-on-"
                      "ondersteuning.",
                "en": "ReShade (dxgi.dll) not found in this game: the menu only works with ReShade with add-on support."}]
            plans[k] = {"name": g["name"], "state": st, "warnings": warn, "running": a.running(f, g)}
        if body.get("dry_run", True):
            return {"dry_run": True, "plans": plans, "bytes": len(blob)}
        log = []
        with lock:
            for k in keys:
                g = a.game(k, f)
                if not g.get("win64"):
                    raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
                a.refuse_if_running(f, g)
            rels = []
            for k in keys:
                g = a.game(k, f)
                st = win_state(f, g)
                rels += [rel(a, f, g["win64"], ADDON_NAME), rel(a, f, g["win64"], DATA_NAME)]
                if st["file"] and st["file"].endswith(".off"):
                    rels.append(rel(a, f, g["win64"], st["file"]))
            man = a.backup(rels, f"Modmenu installeren ({', '.join(T.GAMES[k]['name'] for k in keys)})")
            log.append(f"back-up op de game-pc: {man['id']}")
            for k in keys:
                g = a.game(k, f)
                st = win_state(f, g)
                if st["file"] and st["file"].endswith(".off"):
                    f.remove(G.join(g["win64"], st["file"]))
                write(f, G.join(g["win64"], ADDON_NAME), blob)
                data = data_for(f, g, k)
                write(f, G.join(g["win64"], DATA_NAME), data)
                log.append(f"{g['name']}: modmenu en gegevens geschreven")
        return {"dry_run": False, "plans": plans, "backup": man["id"], "log": log}

    def refresh(k):
        """Alleen het gegevensbestand opnieuw schrijven (als het menu in deze game staat)."""
        a = api()
        f = a.fs()
        g = a.game(k, f)
        st = win_state(f, g)
        if not st["installed"]:
            return False
        write(f, G.join(g["win64"], DATA_NAME), data_for(f, g, k))
        return True

    C.gta_menu = type("GtaMenuApi", (), {})()
    C.gta_menu.refresh = refresh

    @app.post("/api/gta/menu/refresh")
    def refresh_ep(body: dict):
        keys = [T.game_key(k) for k in (body.get("games") or [])]
        return {"refreshed": [k for k in keys if refresh(k)]}

    @app.post("/api/gta/menu/toggle")
    def toggle(body: dict):
        k = T.game_key(str(body.get("game") or ""))
        a = api()
        f = a.fs()
        g = a.game(k, f)
        st = win_state(f, g)
        if not st["installed"]:
            raise HTTPException(404, "modmenu is niet geïnstalleerd in deze game")
        want = bool(body.get("enabled"))
        if want != st["enabled"]:
            a.refuse_if_running(f, g)
            f.rename(G.join(g["win64"], st["file"]), G.join(g["win64"], ADDON_NAME if want else ADDON_NAME + ".off"))
        return win_state(f, g)

    @app.post("/api/gta/menu/uninstall")
    def uninstall(body: dict):
        k = T.game_key(str(body.get("game") or ""))
        a = api()
        f = a.fs()
        g = a.game(k, f)
        st = win_state(f, g)
        files = [x for x in (st["file"], DATA_NAME if st["data"] else None) if x]
        if body.get("dry_run", True) or not files:
            return {"dry_run": True, "remove": files}
        a.refuse_if_running(f, g)
        man = a.backup([rel(a, f, g["win64"], x) for x in files], f"Modmenu verwijderen ({g['name']})")
        for x in files:
            real = f.find(G.join(g["win64"], x))
            if real:
                f.remove(real)
        return {"dry_run": False, "remove": files, "backup": man["id"]}
