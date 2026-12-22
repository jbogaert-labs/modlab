"""Subplugin GTA Trilogy: eigen modmenu in de game (ReShade-add-on), installeren en gegevens bijhouden.

Het menu is een ReShade-add-on (addons/gta-menu, gebouwd als vendor/gta-menu/modlab_gta_menu.addon64). ReShade staat al
in de drie games (dxgi.dll) en laadt *.addon64 uit Gameface/Binaries/Win64.

F2 opent het MODMENU (pijltjes, Enter, Backspace): elke auto spawnen (model-ID's uit vehicles.ide/default.ide in de
basis-pak), mijn voertuig, speler, wapens, wereld, teleport en de cheats. De add-on zet opdrachten in een wachtrij;
het CLEO Redux-script CLEO/modlab-menu[mem][dll].js (addons/gta-menu/cleo/modlab-menu.js, door ModLab mee
geïnstalleerd) voert ze uit met de scriptcommando's van de game. Daarvoor zijn de Ultimate ASI Loader en CLEO Redux
nodig (GTA Benodigdheden). Zonder CLEO Redux werkt alleen het cheatmenu.

F1 opent het CHEATMENU met:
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
from plugins import gta_modmenu_data as MD
from plugins import gta_trainer as TR
from plugins import gta_names
from plugins import gta_trilogy as T
from plugins.inputs import listed, table

ID = "gta_menu"
NAME = "GTA Modmenu"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-menu" / "modlab_gta_menu.addon64"
ADDON_NAME = "modlab_gta_menu.addon64"
DATA_NAME = "modlab-gta-menu.txt"
BRIDGE = ROOT / "addons" / "gta-menu" / "cleo" / "modlab-menu.js"
BRIDGE_DIR = "CLEO"
BRIDGE_NAME = "modlab-menu[mem][dll].js"   # de tokens geven CLEO Redux toestemming voor geheugen en DLL
VERSION = "1.3.2"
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
# Satellietkaart opnemen (F2 > Satellietkaart, zie plugins/gta_satmap.py): raster in wereldmeters, camera 'above' meter
# boven de grond, uitsnede 'crop' promille van de korte kant, tegels van 'out' px, 'settle' ms laden per vak, 'fov' graden
# (0 = die van de game; alleen SA kan hem vastzetten). Overlap tussen vakken ~30-40 %: nodig om ze aan elkaar te zetten
# (met 750 m en 64 % uitsnede bleek in de DE maar ~5 % over te blijven).
SATMAP = {
    "gta3": {"xmin": -2000, "ymin": -2000, "xmax": 2000, "ymax": 2000, "step": 200, "above": 420, "crop": 850, "out": 512,
             "settle": 3000, "fov": 0},
    "vc": {"xmin": -2400, "ymin": -2000, "xmax": 1600, "ymax": 2000, "step": 200, "above": 420, "crop": 850, "out": 512,
           "settle": 3000, "fov": 0},
    "sa": {"xmin": -3000, "ymin": -3000, "xmax": 3000, "ymax": 3000, "step": 200, "above": 950, "crop": 850, "out": 512,
           "settle": 3000, "fov": 30},
}
# kwaliteit: kleinere stap = meer detail (camera zakt mee, zodat de overlap gelijk blijft) en meer vakken
# settle: wachten na elk vak tot de game de scherpe texturen geladen heeft (te kort = wazige vakken)
SATMAP_QUALITY = {"test": {"step": 400, "settle": 2000}, "normal": {"step": 200, "settle": 3000},
                  "high": {"step": 140, "settle": 4000}}
# resolutie per vak: 'standard' verkleint het midden van het scherm naar 512 px (klein en snel); 'fhd' en '4k' bewaren
# het hele vierkant van de korte schermkant (1080 of 2160 px, nooit vergroot: op een kleiner scherm wordt het kleiner).
# De camera zakt mee met de uitsnede, zodat elk vak evenveel grond toont als bij 'standard'.
SATMAP_RES = {"standard": {"crop": 850, "out": 512}, "fhd": {"crop": 1000, "out": 1080},
              "4k": {"crop": 1000, "out": 2160}}


def satmap_settings(k, quality="normal", res="standard"):
    s = dict(SATMAP[k])
    q = SATMAP_QUALITY.get(quality, SATMAP_QUALITY["normal"])
    r = SATMAP_RES.get(res, SATMAP_RES["standard"])
    s["above"] = round(s["above"] * q["step"] / s["step"] * s["crop"] / r["crop"], 1)
    s.update(q)
    s.update(r)
    s["quality"] = quality if quality in SATMAP_QUALITY else "normal"
    s["res"] = res if res in SATMAP_RES else "standard"
    return s


def satmap_line(s):
    return "satmap\t" + "\t".join(f"{x:g}" for x in (s["xmin"], s["ymin"], s["xmax"], s["ymax"], s["step"], s["above"],
                                                      int(s["crop"]), int(s["out"]), int(s["settle"]), int(s["fov"])))


def clean(s, n=300):
    """Tekst voor het tab-gescheiden bestand: geen tabs of regeleinden."""
    return re.sub(r"[\t\r\n]+", " ", str(s or "")).strip()[:n]


def build_data(game_name, lang, key, cheats, cars, modkey=0x71, weapons=(), weathers=(), satmap=None):
    """Inhoud van modlab-gta-menu.txt. cars = [{model, label, description, spawn, replaced, id, kind}],
    weapons = [(WeaponType, model-ID, naam)], weathers = [(WeatherType, naam)]."""
    out = [f"# ModLab GTA menu: data written by ModLab ({time.strftime('%Y-%m-%d %H:%M')})",
           f"version\t{VERSION}", f"game\t{clean(game_name)}", f"lang\t{'en' if lang == 'en' else 'nl'}",
           f"key\t{int(key)}", f"modkey\t{int(modkey)}"]
    out += [f"cheat\t{clean(c)}\t{clean(nl)}\t{clean(en)}" for c, nl, en in cheats]
    out += [f"car\t{clean(c['model'], 32)}\t{clean(c.get('label') or c['model'], 60)}\t{clean(c.get('description'))}\t"
            f"{clean(c.get('spawn'), 32)}\t{clean(c.get('replaced'), 120)}\t{int(c.get('id') or 0)}\t"
            f"{clean(c.get('kind'), 16)}" for c in cars]
    out += [f"weapon\t{int(t)}\t{int(m)}\t{clean(n, 60)}" for t, m, n in weapons]
    out += [f"weather\t{int(t)}\t{clean(n, 60)}" for t, n in weathers]
    if satmap:
        out.append(satmap_line(satmap))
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
        c.setdefault("modkey", "F2")
        return c

    def ide_info(f, g, k):
        """{'cars': [(id, model, soort)], 'models': {naam: id}, 'error': ...} uit de basis-pak, gecachet per pakgrootte."""
        cache = base / f"ide-{k}.json"
        bp = g.get("base_pak")
        size = f.size(bp) if bp else None
        hit = load(cache, {})
        # v2: sinds ue4pak Oodle kan uitpakken; een oude cache (met 'gecomprimeerd met Oodle') wordt opnieuw gelezen
        if hit and hit.get("size") == size and size is not None and hit.get("v") == 2:
            return hit
        if not bp:
            return {"cars": [], "models": {}, "error": "basis-pak niet gevonden"}
        from plugins import ue4pak
        texts, errors = [], []
        try:
            with f.open(bp) as h:
                p = ue4pak.Pak(h, size)
                for name in MD.IDE_FILES.get(k, []):
                    hits = [x for x in p.find(name) if "/originaldata/" in x.lower()]
                    if not hits:
                        continue
                    try:
                        texts.append(p.read(hits[0]).decode("latin-1"))   # zlib of Oodle (plugins/oodle.py)
                    except ue4pak.PakError as ex:
                        errors.append(str(ex))
        except ue4pak.PakError as ex:
            return {"cars": [], "models": {}, "error": str(ex)}
        r = MD.merge_ide(texts)
        out = {"v": 2, "size": size, "cars": r["cars"], "models": r["models"],
               "error": None if r["cars"] else ("; ".join(errors) or "geen voertuigen gevonden in de IDE-bestanden")}
        # ook een fout bewaren (anders leest elke statusvraag de pak opnieuw), behalve een Oodle-fout: die kan bij de
        # volgende poging wel lukken (bv. als de server weer internet heeft voor de eenmalige Oodle-download)
        if not any("oodle" in x.lower() for x in errors):
            save(cache, out)
        return out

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
        ids = {m: (i, kind) for i, m, kind in ide_info(f, g, k).get("cars", [])}
        out = []
        for m in sorted(models | set(desc) | set(ids)):
            d = desc.get(m, {})
            i, kind = ids.get(m, (0, ""))
            out.append({"model": m, "label": d.get("label") or gta_names.name(k, m), "description": d.get("description", ""),
                        "spawn": spawn.get(m, "") if m in models else "", "replaced": replaced.get(m, ""),
                        "id": i, "kind": kind})
        return out

    def data_for(f, g, k):
        c = cfg()
        models = ide_info(f, g, k).get("models", {})
        return build_data(g["name"], c["lang"], KEYS.get(c["key"], 0x70), TR.CHEATS.get(k, []), car_list(f, g, k),
                          KEYS.get(c["modkey"], 0x71), MD.weapons(k, models, c["lang"]), MD.weathers(k, c["lang"]),
                          satmap_settings(k, (c.get("satmap") or {}).get(k, "normal"),
                                          (c.get("satmap_res") or {}).get(k, "standard")))

    def win_state(f, g):
        names = {e.name.lower(): e.name for e in f.listdir(g["win64"])} if g.get("win64") else {}
        reshade = "dxgi.dll" in names and any(n.startswith("reshade") for n in names)
        on, off = names.get(ADDON_NAME), names.get(ADDON_NAME + ".off")
        cleo_dir = names.get(BRIDGE_DIR.lower())
        cleo = {"asi": "cleo_redux64.asi" in names, "dylib": False, "bridge": False}
        if cleo_dir:
            try:
                inner = {e.name.lower() for e in f.listdir(G.join(g["win64"], cleo_dir))}
                cleo["bridge"] = BRIDGE_NAME.lower() in inner
                plug = next((e.name for e in f.listdir(G.join(g["win64"], cleo_dir)) if e.name.lower() == "cleo_plugins"), None)
                if plug:
                    cleo["dylib"] = "dylib64.cleo" in {e.name.lower() for e in f.listdir(G.join(g["win64"], cleo_dir, plug))}
            except Exception:
                pass
        return {"reshade": reshade, "installed": bool(on or off), "enabled": bool(on), "file": on or off,
                "data": bool(names.get(DATA_NAME.lower())), "cleo": cleo,
                "asi_loader": any(n in names for n in ("version.dll", "winmm.dll", "dinput8.dll"))}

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
               "error": None, "ide": {}}
        if ADDON.is_file():
            out["addon_sha256"] = hashlib.sha256(ADDON.read_bytes()).hexdigest()
        try:
            a = api()
            f = a.fs()
            for k, g in a.games(f).items():
                out["games"][k] = {"name": g["name"], **win_state(f, g), "running": a.running(f, g)}
                info = ide_info(f, g, k)
                out["ide"][k] = {"cars": len(info.get("cars", [])), "error": info.get("error")}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/menu/config")
    def set_cfg(body: dict):
        c = cfg()
        if "lang" in body:
            c["lang"] = "en" if body["lang"] == "en" else "nl"
        for field in ("key", "modkey"):
            if field in body:
                if body[field] not in KEYS:
                    raise HTTPException(400, "toets moet F1 t/m F11 zijn")
                c[field] = body[field]
        if c["key"] == c["modkey"]:
            raise HTTPException(400, {"nl": "het cheatmenu en het modmenu hebben elk een eigen toets nodig",
                                      "en": "the cheat menu and the mod menu each need their own key"})
        save(CFG, c)
        return c

    # ------------------------------------------------------------------ geluidsopnames van het menu (audiomods)
    def rec_call(fn, *args):
        from plugins.fh6audio import ingame_rec as IR
        try:
            return getattr(IR, fn)(*args)
        except IR.RecError as e:
            raise HTTPException(e.status, e.detail) from None

    @app.get("/api/gta/menu/recordings/{k}")
    def recordings(k: str):
        """Opnames uit modlab-audio naast de add-on (Gameface/Binaries/Win64) van deze game."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        return {"dir": "modlab-audio", "recordings": rec_call("list_recordings", f, g["win64"], base / "recordings" / k)}

    @app.post("/api/gta/menu/recordings/{k}/analyze")
    def recordings_analyze(k: str, body: dict):
        """{"name": "rec_..."} -> analyse per snelheid, gas/gas los uit de gasknop; met "ref" ook de vergelijking."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        return rec_call("analyze_request", f, g["win64"], body, base / "recordings" / k)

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
            v = table(v, m)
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
        keys = [T.game_key(k) for k in listed(body.get("games"), "games")]
        if not keys:
            raise HTTPException(400, "kies minstens één game")
        blob = addon_bytes()
        if not BRIDGE.is_file():
            raise HTTPException(500, "CLEO-brugscript ontbreekt op de server (addons/gta-menu/cleo/modlab-menu.js): "
                                     "het image is zonder dit bestand gebouwd")
        bridge = BRIDGE.read_bytes()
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
            if not (st["cleo"]["asi"] and st["cleo"]["dylib"] and st["asi_loader"]):
                warn.append({"nl": "CLEO Redux (met de Dylib-plugin) of de ASI Loader ontbreekt: het F2-modmenu toont "
                                   "dan alleen de cheats. Installeer ze bij Benodigdheden.",
                             "en": "CLEO Redux (with the Dylib plugin) or the ASI Loader is missing: the F2 mod menu then "
                                   "only shows the cheats. Install them under Prerequisites."})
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
                rels += [rel(a, f, g["win64"], ADDON_NAME), rel(a, f, g["win64"], DATA_NAME),
                         rel(a, f, g["win64"], BRIDGE_DIR, BRIDGE_NAME)]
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
                cleo = f.find(G.join(g["win64"], BRIDGE_DIR)) or G.join(g["win64"], BRIDGE_DIR)
                write(f, G.join(cleo, BRIDGE_NAME), bridge)
                log.append(f"{g['name']}: modmenu, gegevens en CLEO-brug geschreven")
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

    def set_satmap_quality(k, quality, res=None):
        """quality = test/normal/high (raster); res = standard/fhd/4k (pixels per vak), None = ongewijzigd."""
        if quality not in SATMAP_QUALITY:
            raise HTTPException(400, "onbekende kwaliteit")
        if res is not None and res not in SATMAP_RES:
            raise HTTPException(400, "onbekende resolutie")
        c = cfg()
        c.setdefault("satmap", {})[k] = quality
        if res is not None:
            c.setdefault("satmap_res", {})[k] = res
        save(CFG, c)
        return satmap_settings(k, quality, (c.get("satmap_res") or {}).get(k, "standard"))

    C.gta_menu = type("GtaMenuApi", (), {})()
    C.gta_menu.refresh = refresh
    C.gta_menu.satmap = lambda k: satmap_settings(k, (cfg().get("satmap") or {}).get(k, "normal"),
                                                  (cfg().get("satmap_res") or {}).get(k, "standard"))
    C.gta_menu.set_satmap_quality = set_satmap_quality
    C.gta_menu.win_state = lambda f, g: win_state(f, g)
    C.gta_menu.ide_info = ide_info

    @app.post("/api/gta/menu/refresh")
    def refresh_ep(body: dict):
        keys = [T.game_key(k) for k in listed(body.get("games"), "games")]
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
        if st["cleo"]["bridge"]:
            files.append(f"{BRIDGE_DIR}/{BRIDGE_NAME}")
        if body.get("dry_run", True) or not files:
            return {"dry_run": True, "remove": files}
        a.refuse_if_running(f, g)
        man = a.backup([rel(a, f, g["win64"], x) for x in files], f"Modmenu verwijderen ({g['name']})")
        for x in files:
            real = f.find(G.join(g["win64"], x))
            if real:
                f.remove(real)
        return {"dry_run": False, "remove": files, "backup": man["id"]}
