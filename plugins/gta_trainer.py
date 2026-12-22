"""Subplugin GTA Trilogy: trainer / modmenu installeren en beheren, plus een lijst met cheatcodes.

ModLab draait als server en bereikt de game via de share: het grijpt niet zelf in het spelgeheugen in. Het zet een
trainer of modmenu dat jij uploadt op de juiste plek, met back-up, aan/uit en een versiecontrole tegen de exe:
  - ASI-modmenu (.asi, eventueel met loader-dll en ini's): naar Gameface/Binaries/Win64 van de gekozen game(s).
    ReShade gebruikt daar dxgi.dll: een loader met die naam wordt geweigerd tenzij hij een andere naam krijgt
    (Ultimate ASI Loader werkt ook als version.dll, winmm.dll of dinput8.dll).
  - Losse trainer (.exe, start je zelf naast de game): naar <Trilogy-map>/ModLab-Trainers/<naam>/.
  - Overige pakketten (bv. UE4SS: dwmapi.dll + ue4ss/): bestanden zoals ze in de zip staan naar Win64.
Bestaande bestanden die niet van ModLab zijn worden alleen vervangen als je dat aanvinkt (ze gaan in de back-up).
De game-exe, steam_api64.dll en socialclub.dll worden nooit overschreven.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import threading
import time
import zipfile

from fastapi import File, HTTPException, UploadFile

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins.inputs import listed

ID = "gta_trainer"
NAME = "GTA Trainer & modmenu"
SCRIPT = ""
OPS = []

MAX_UPLOAD = 300 << 20
MAX_UNPACKED = 1 << 30
TRAINER_DIR = "ModLab-Trainers"
PROTECTED = {"libertycity.exe", "vicecity.exe", "sanandreas.exe", "steam_api64.dll", "socialclub.dll"}
LOADER_NAMES = ("version.dll", "winmm.dll", "dinput8.dll")
KNOWN_LOADERS = set(LOADER_NAMES) | {"dsound.dll", "xinput1_3.dll", "wininet.dll", "d3d11.dll"}
SKIP_EXT = (".txt", ".md", ".url", ".pdf", ".png", ".jpg", ".jpeg", ".html", ".nfo")
PKG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,80}")
NAME_OK = re.compile(r"[A-Za-z0-9 ._()+\-]{1,120}")

# PC-cheats: typ ze tijdens het spelen (geen menu open). Cheats kunnen prestaties uitschakelen; sommige blijven in
# een opgeslagen spel hangen, dus sla bij twijfel niet op na een cheat.
CHEATS = {
    "gta3": [("GUNSGUNSGUNS", "alle wapens", "all weapons"), ("IFIWEREARICHMAN", "geld", "money"),
             ("GESUNDHEIT", "volle gezondheid", "full health"), ("TORTOISE", "volle bepantsering", "full armour"),
             ("NOPOLICEPLEASE", "politie-ster weg", "lower wanted level"),
             ("MOREPOLICEPLEASE", "meer politie-sterren", "raise wanted level"),
             ("GIVEUSATANK", "tank (Rhino)", "tank (Rhino)"), ("BANGBANGBANG", "alle auto's ontploffen",
                                                               "blow up all cars"),
             ("CORNERSLIKEMAD", "betere wegligging", "better handling"),
             ("CHITTYCHITTYBB", "vliegende auto's", "flying cars"), ("SKINCANCERFORME", "zonnig", "sunny weather"),
             ("ILOVESCOTLAND", "regen", "rain"), ("PEASOUP", "mist", "fog")],
    "vc": [("THUGSTOOLS", "wapenset 1", "weapon set 1"), ("PROFESSIONALTOOLS", "wapenset 2", "weapon set 2"),
           ("NUTTERTOOLS", "wapenset 3", "weapon set 3"), ("ASPIRINE", "volle gezondheid", "full health"),
           ("PRECIOUSPROTECTION", "volle bepantsering", "full armour"),
           ("LEAVEMEALONE", "geen politie-sterren", "clear wanted level"),
           ("YOUWONTTAKEMEALIVE", "meer politie-sterren", "raise wanted level"), ("PANZER", "tank (Rhino)",
                                                                                   "tank (Rhino)"),
           ("GETTHEREFAST", "Sabre Turbo", "Sabre Turbo"), ("BIGBANG", "alle auto's ontploffen", "blow up all cars"),
           ("COMEFLYWITHME", "vliegende auto's", "flying cars"), ("SEAWAYS", "auto's rijden over water",
                                                                  "cars drive on water"),
           ("APLEASANTDAY", "zonnig", "sunny weather"), ("CATSANDDOGS", "regen", "rain")],
    "sa": [("HESOYAM", "gezondheid, bepantsering en geld", "health, armour and money"),
           ("LXGIWYL", "wapenset 1", "weapon set 1"), ("PROFESSIONALSKIT", "wapenset 2", "weapon set 2"),
           ("UZUMYMW", "wapenset 3", "weapon set 3"), ("FULLCLIP", "oneindig munitie", "infinite ammo"),
           ("BAGUVIX", "oneindig gezondheid", "infinite health"), ("ASNAEB", "geen politie-sterren",
                                                                    "clear wanted level"),
           ("AEZAKMI", "nooit gezocht", "never wanted"), ("AIWPRTON", "tank (Rhino)", "tank (Rhino)"),
           ("ROCKETMAN", "jetpack", "jetpack"), ("JUMPJET", "Hydra", "Hydra"), ("OHDUDE", "Hunter", "Hunter"),
           ("CPKTNWT", "alle auto's ontploffen", "blow up all cars"), ("RIPAZHA", "vliegende auto's", "flying cars"),
           ("SPEEDITUP", "spel sneller", "faster gameplay"), ("SLOWITDOWN", "spel trager", "slower gameplay")],
}


def read_package(data: bytes, filename: str):
    """{'kind': 'asi'|'exe'|'files', 'files': {doelpad: (bron in zip of None, grootte)}} voor een zip, .asi, .dll of
    .exe. Een gemeenschappelijke bovenmap en Gameface/Binaries/Win64/-voorvoegsels worden weggehaald."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    low = name.lower()
    if low.endswith((".asi", ".dll", ".exe", ".ini")):
        if not NAME_OK.fullmatch(name):
            raise HTTPException(400, "ongeldige bestandsnaam")
        files = {name: (None, len(data))}
    else:
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise HTTPException(400, "geen geldige zip (of .asi, .dll, .exe)")
        infos = [i for i in z.infolist() if not i.is_dir()]
        if sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise HTTPException(400, "zip pakt uit tot meer dan 1 GB")
        paths = {}
        for i in infos:
            p = i.filename.replace("\\", "/")
            parts = [x for x in p.split("/") if x]
            if not parts or any(x in ("..", ".") for x in parts) or p.startswith("/") or ":" in parts[0]:
                raise HTTPException(400, f"ongeldig pad in zip: {i.filename}")
            paths["/".join(parts)] = i
        # voorvoegsels weg: Gameface/Binaries/Win64/ of één gemeenschappelijke bovenmap
        def strip(ps):
            for pre in ("gameface/binaries/win64/",):
                for p in list(ps):
                    k = p.lower().find(pre)
                    if k >= 0:
                        return {p[p.lower().find(pre) + len(pre):]: i for p, i in ps.items()
                                if pre in p.lower()}
            tops = {p.split("/", 1)[0] for p in ps}
            if len(tops) == 1 and all("/" in p for p in ps):
                return {p.split("/", 1)[1]: i for p, i in ps.items()}
            return ps
        prev = None
        while prev != set(paths):
            prev = set(paths)
            paths = strip(paths)
        files = {p: (i.filename, i.file_size) for p, i in paths.items()
                 if not p.lower().endswith(SKIP_EXT) or "/" in p}
    if not files:
        raise HTTPException(400, "geen bruikbare bestanden in het pakket")
    lows = [p.lower() for p in files]
    if any(p.endswith(".asi") for p in lows):
        kind = "asi"
    elif all(p.endswith(".exe") or p.endswith(SKIP_EXT) or p.endswith(".ini") for p in lows) and \
            any(p.endswith(".exe") for p in lows):
        kind = "exe"
    else:
        kind = "files"
    return {"kind": kind, "files": files}


def register(app, C):
    root = C.DATA / "gta" / "trainers"
    root.mkdir(parents=True, exist_ok=True)
    state_file = C.DATA / "gta" / "trainer-state.json"
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def load_state():
        try:
            return json.loads(state_file.read_text())
        except (OSError, ValueError):
            return {}

    def save_state(s):
        tmp = state_file.with_suffix(".part")
        tmp.write_text(json.dumps(s, indent=1))
        tmp.replace(state_file)

    def pkg_file(name):
        if not PKG_RE.fullmatch(name or "") or not (root / name).is_file():
            raise HTTPException(404, "pakket niet gevonden")
        return root / name

    def packages():
        out = []
        for p in sorted(root.iterdir()):
            if not p.is_file():
                continue
            try:
                info = read_package(p.read_bytes(), p.name)
            except HTTPException:
                continue
            out.append({"name": p.name, "size": p.stat().st_size, "kind": info["kind"],
                        "files": sorted(info["files"])})
        return out

    def blob_of(data, pkg_name, src):
        if src is None:
            return data
        return zipfile.ZipFile(io.BytesIO(data)).read(src)

    @app.post("/api/gta/trainer/upload")
    def upload(file: UploadFile = File(...)):
        data = file.file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(400, "pakket is groter dan 300 MB")
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not PKG_RE.fullmatch(name):
            name = "pakket-" + hashlib.sha256(data).hexdigest()[:10] + ".zip"
        info = read_package(data, name)
        (root / name).write_bytes(data)
        return {"saved": name, "kind": info["kind"], "files": sorted(info["files"])}

    @app.post("/api/gta/trainer/package/delete")
    def package_delete(body: dict):
        pkg_file(str(body.get("name") or "")).unlink()
        return {"deleted": body.get("name")}

    @app.get("/api/gta/trainer/cheats")
    def cheats():
        return {k: [{"code": c, "nl": nl, "en": en} for c, nl, en in v] for k, v in CHEATS.items()}

    # ------------------------------------------------------------------ status
    def game_status(f, rt, k, g, st):
        inst = (st.get(k) or {})
        win = {e.name.lower(): e.name for e in f.listdir(g["win64"])} if g.get("win64") else {}
        reshade = "dxgi.dll" in win and any(n.startswith("reshade") for n in win)
        loaders = sorted(win[n] for n in KNOWN_LOADERS if n in win)
        warn = []
        if inst and inst.get("exe_size") and g.get("exe_path") and f.size(g["exe_path"]) != inst["exe_size"]:
            warn.append({"nl": "De game-exe is veranderd sinds de installatie (update?): controleer of de trainer "
                               "nog bij deze versie past.",
                         "en": "The game exe changed since installing (update?): check that the trainer still "
                               "matches this version."})
        return {"name": g["name"], "installed": inst or None, "reshade": reshade, "loaders": loaders,
                "asi": sorted(n for lo, n in win.items() if lo.endswith(".asi") or lo.endswith(".asi.off")),
                "running": api().running(f, g), "warnings": warn}

    @app.get("/api/gta/trainer/status")
    def status():
        out = {"packages": packages(), "error": None, "games": {}}
        try:
            a = api()
            f = a.fs()
            rt = a.root(f)
            st = load_state()
            for k, g in a.games(f, rt).items():
                out["games"][k] = game_status(f, rt, k, g, st)
            out["trilogy"] = st.get("trilogy")
        except HTTPException as e:
            out["error"] = e.detail
        return out

    # ------------------------------------------------------------------ installeren
    def plan_for(f, rt, k, g, info, loader_name, st):
        """[(doel t.o.v. Trilogy-map, bron in zip, grootte, bestaat, van modlab)] + fouten/waarschuwingen."""
        rel_game = g["path"][len(rt):].lstrip("/")
        win = {e.name.lower() for e in f.listdir(g["win64"])} if g.get("win64") else set()
        reshade = "dxgi.dll" in win and any(n.startswith("reshade") for n in win)
        mine = {r.lower() for r in ((st.get(k) or {}).get("files") or {})}
        items, errors, warnings = [], [], []
        for dest, (src, size) in sorted(info["files"].items()):
            d = dest
            low = d.lower()
            if "/" not in d and low.endswith(".dll") and low in ("dxgi.dll", "dinput8.dll") and loader_name:
                d = loader_name
                low = d.lower()
            if info["kind"] == "exe":
                rel = G.join(TRAINER_DIR, info["stem"], d)
            else:
                rel = G.join(rel_game, T.WIN64, d)
            base = low.rsplit("/", 1)[-1]
            if base in PROTECTED and info["kind"] != "exe":
                errors.append({"nl": f"{d} is een bestand van de game zelf: wordt nooit overschreven",
                               "en": f"{d} is a file of the game itself: never overwritten"})
                continue
            if low == "dxgi.dll" and reshade and info["kind"] != "exe":
                errors.append({"nl": "Het pakket bevat dxgi.dll, maar daar staat ReShade. Kies een andere naam voor "
                                     "de loader (version.dll, winmm.dll of dinput8.dll).",
                               "en": "The package contains dxgi.dll, but ReShade lives there. Pick another name for "
                                     "the loader (version.dll, winmm.dll or dinput8.dll)."})
                continue
            real = f.find(G.join(rt, rel))
            items.append({"rel": rel, "src": src, "size": size, "exists": bool(real),
                          "mine": rel.lower() in mine})
        if info["kind"] == "asi":
            has_loader = any(i["rel"].rsplit("/", 1)[-1].lower() in KNOWN_LOADERS | {"dxgi.dll"} for i in items) \
                or bool(win & KNOWN_LOADERS)
            if not has_loader:
                warnings.append({"nl": "Geen ASI-loader gevonden: een .asi doet niets zonder loader. Voeg Ultimate ASI "
                                       "Loader toe aan het pakket (als version.dll, winmm.dll of dinput8.dll).",
                                 "en": "No ASI loader found: an .asi does nothing without a loader. Add Ultimate ASI "
                                       "Loader to the package (as version.dll, winmm.dll or dinput8.dll)."})
        return items, errors, warnings

    @app.post("/api/gta/trainer/install")
    def install(body: dict):
        """package, games (lijst), loader_name (optioneel), replace_foreign, dry_run (standaard true)."""
        p = pkg_file(str(body.get("package") or ""))
        keys = [T.game_key(k) for k in listed(body.get("games"), "games")]
        if not keys:
            raise HTTPException(400, "kies minstens één game")
        loader = body.get("loader_name") or None
        if loader and loader.lower() not in LOADER_NAMES:
            raise HTTPException(400, "loader-naam moet version.dll, winmm.dll of dinput8.dll zijn")
        data = p.read_bytes()
        info = read_package(data, p.name)
        info["stem"] = re.sub(r"[^A-Za-z0-9._-]+", "_", p.stem)[:60]
        a = api()
        f = a.fs()
        rt = a.root(f)
        gs = a.games(f, rt)
        st = load_state()
        plans = {}
        for k in keys:
            if k not in gs:
                raise HTTPException(404, f"{T.GAMES[k]['name']} niet gevonden in de Trilogy-map")
            items, errors, warnings = plan_for(f, rt, k, gs[k], info, loader, st)
            foreign = [i["rel"] for i in items if i["exists"] and not i["mine"]]
            plans[k] = {"items": items, "errors": errors, "warnings": warnings, "foreign": foreign,
                        "running": a.running(f, gs[k])}
            if info["kind"] == "exe":
                break  # losse trainer: één keer in de Trilogy-map
        out = {"package": p.name, "kind": info["kind"], "plans": plans}
        if body.get("dry_run", True):
            return {"dry_run": True, **out}
        for k, pl in plans.items():
            if pl["errors"]:
                raise HTTPException(400, T.GAMES[k]["name"] + ": " + pl["errors"][0]["nl"])
            if pl["foreign"] and not body.get("replace_foreign"):
                raise HTTPException(409, f"{T.GAMES[k]['name']}: er staan al bestanden met dezelfde naam die niet van "
                                         f"ModLab zijn ({', '.join(x.rsplit('/', 1)[-1] for x in pl['foreign'])}); "
                                         f"vink 'vervangen' aan (ze gaan in de back-up)")
        log = []
        with lock:
            for k in plans:
                if info["kind"] != "exe":
                    a.refuse_if_running(f, gs[k])
            rels = [i["rel"] for pl in plans.values() for i in pl["items"]]
            man = a.backup(rels, f"Trainer {p.name} installeren")
            log.append(f"back-up op de game-pc: {man['id']}")
            for k, pl in plans.items():
                done = {}
                for i in pl["items"]:
                    blob = blob_of(data, p.name, i["src"])
                    target = f.find(G.join(rt, i["rel"])) or G.join(rt, i["rel"])
                    off = f.find(target + ".off")
                    with G.open_write(f, target) as w:
                        w.write(blob)
                    if f.size(target) != len(blob):
                        raise HTTPException(502, f"controle mislukt: {i['rel']} (terugzetten: back-up {man['id']})")
                    if off:
                        f.remove(off)
                    done[i["rel"]] = {"size": len(blob), "sha256": hashlib.sha256(blob).hexdigest()}
                skey = "trilogy" if info["kind"] == "exe" else k
                prev = (st.get(skey) or {}).get("files") or {}
                st[skey] = {"package": p.name, "kind": info["kind"], "at": time.time(), "backup": man["id"],
                            "enabled": True, "files": {**prev, **done},
                            "exe_size": f.size(gs[k]["exe_path"]) if gs[k].get("exe_path") else None}
                log.append(f"{T.GAMES[k]['name'] if skey != 'trilogy' else 'Trilogy'}: {len(done)} bestand(en) "
                           f"geschreven")
            save_state(st)
        return {"dry_run": False, **out, "backup": man["id"], "log": log}

    def installed_files(f, rt, key):
        st = load_state()
        inst = st.get(key)
        if not inst:
            raise HTTPException(404, "niets geïnstalleerd voor deze game")
        return st, inst

    @app.post("/api/gta/trainer/toggle")
    def toggle(body: dict):
        """Aan/uit: .asi- en .dll-bestanden van de installatie krijgen er .off bij (of verliezen dat)."""
        key = str(body.get("game") or "")
        if key != "trilogy":
            T.game_key(key)
        want = bool(body.get("enabled"))
        a = api()
        f = a.fs()
        rt = a.root(f)
        st, inst = installed_files(f, rt, key)
        if key in T.GAMES:
            a.refuse_if_running(f, a.game(key, f))
        n = 0
        for rel in inst["files"]:
            if not rel.lower().endswith((".asi", ".dll")):
                continue
            on, off = f.find(G.join(rt, rel)), f.find(G.join(rt, rel + ".off"))
            if want and off and not on:
                f.rename(off, G.join(rt, rel))
                n += 1
            elif not want and on and not off:
                f.rename(on, on + ".off")
                n += 1
        inst["enabled"] = want
        save_state(st)
        return {"enabled": want, "renamed": n}

    @app.post("/api/gta/trainer/uninstall")
    def uninstall(body: dict):
        key = str(body.get("game") or "")
        if key != "trilogy":
            T.game_key(key)
        a = api()
        f = a.fs()
        rt = a.root(f)
        st, inst = installed_files(f, rt, key)
        remove = []
        for rel, meta in inst["files"].items():
            for cand in (rel, rel + ".off"):
                real = f.find(G.join(rt, cand))
                if real and f.size(real) == meta["size"]:
                    remove.append(real[len(rt):].lstrip("/") if rt else real)
        if body.get("dry_run", True):
            return {"dry_run": True, "remove": remove}
        if key in T.GAMES:
            a.refuse_if_running(f, a.game(key, f))
        with lock:
            man = a.backup(remove, f"Trainer verwijderen ({key})") if remove else None
            for r in remove:
                f.remove(G.join(rt, r))
            st.pop(key, None)
            save_state(st)
        return {"dry_run": False, "remove": remove, "backup": man["id"] if man else None}
