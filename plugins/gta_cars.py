"""Subplugin GTA Trilogy: auto's vervangen. Kant-en-klare auto-paks installeren in Content/Paks/~mods.

Een auto in de Definitive Edition bestaat uit gecookte Unreal-bestanden onder Gameface/Content/<map>/Vehicles/:
SKR_<naam> (model), SKR_<naam>_skel, SKR_<naam>_Physics, SM_<naam>_wheel, plus materialen (MI_) en texturen (T_).
<map> is GTA3, ViceCity of SanAndreas. Een vervangende pak bevat dezelfde paden; ModLab leest uit de index welke
auto('s) hij vervangt, controleert dat die auto in de gekozen game bestaat, ziet conflicten met andere paks en
installeert met back-up, aan/uit en verwijderen.

ModLab levert zelf geen modellen: je uploadt een pak die je zelf gemaakt hebt (bv. via de Unreal-plugin) of die je
mag gebruiken. Koppeling met handling: per vervangen auto kun je de echte topsnelheid invullen; die gaat naar de
handling-instellingen (GTA-waarde = echte km/u × factor) en wordt meegenomen bij de volgende handling-build.
"""
from __future__ import annotations

import io
import json
import re
import threading
import time

from fastapi import File, HTTPException, UploadFile

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins import ue4pak

ID = "gta_cars"
NAME = "GTA Auto's vervangen"
SCRIPT = ""
OPS = []

MAX_UPLOAD = 2 << 30
ROOTS = {"GTA3": "gta3", "ViceCity": "vc", "SanAndreas": "sa"}
CAR_RE = re.compile(r"^Gameface/Content/(GTA3|ViceCity|SanAndreas)/Vehicles/SKR_([A-Za-z0-9]+)\.uasset$", re.I)
PKG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.pak")
PREFIX = "800-ModLab-Car-"
# welke inhoudsmappen een game laadt (Vice City gebruikt ook een paar auto's uit de SanAndreas-map)
GAME_ROOTS = {"gta3": {"gta3"}, "vc": {"vicecity", "sanandreas"}, "sa": {"sanandreas"}}


def read_car_pak(f, size=None):
    """{'cars': [(map, naam)], 'files': n, 'roots': {...}} uit de index van een pak."""
    p = ue4pak.Pak(f, size)
    cars = []
    for e in p.entries.values():
        m = CAR_RE.match(e.path)
        if m and not m.group(2).lower().endswith(("_skel", "_physics")):
            cars.append((m.group(1), m.group(2).lower()))
    roots = sorted({r for r, _ in cars})
    return {"cars": sorted(set(cars)), "files": len(p.entries), "roots": roots,
            "games": sorted({ROOTS[next(k for k in ROOTS if k.lower() == r.lower())] for r in roots})}


def mod_name(pkg):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", pkg[:-4])[:60]
    return f"{PREFIX}{stem}_P.pak"


def register(app, C):
    root = C.DATA / "gta" / "cars"
    root.mkdir(parents=True, exist_ok=True)
    cache = C.DATA / "gta" / "vehicles.json"
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def pkg_path(name):
        if not PKG_RE.fullmatch(name or "") or not (root / name).is_file():
            raise HTTPException(404, "pakket niet gevonden")
        return root / name

    def packages():
        out = []
        for p in sorted(root.glob("*.pak")):
            try:
                with open(p, "rb") as h:
                    info = read_car_pak(h)
            except ue4pak.PakError as e:
                info = {"cars": [], "files": 0, "roots": [], "games": [], "error": str(e)}
            out.append({"name": p.name, "size": p.stat().st_size, **info,
                        "cars": [n for _, n in info["cars"]]})
        return out

    def base_vehicles(f, g):
        """Modelnamen van auto's in de basis-pak van deze game (gecachet per pakgrootte)."""
        bp = g.get("base_pak")
        if not bp:
            return None
        size = f.size(bp)
        try:
            c = json.loads(cache.read_text())
        except (OSError, ValueError):
            c = {}
        hit = c.get(g["key"])
        if hit and hit.get("size") == size:
            return set(hit["cars"])
        with f.open(bp) as h:
            info = read_car_pak(h, size)
        cars = sorted({n for _, n in info["cars"]})
        c[g["key"]] = {"size": size, "cars": cars}
        tmp = cache.with_suffix(".part")
        tmp.write_text(json.dumps(c))
        tmp.replace(cache)
        return set(cars)

    def installed(f, g):
        """[{file, enabled, cars}] voor ModLab-auto-paks in ~mods, plus andere paks die auto's vervangen."""
        mine, others = [], []
        if not g.get("mods"):
            return mine, others
        for e in f.listdir(g["mods"]):
            low = e.name.lower()
            if e.is_dir or not (low.endswith(".pak") or low.endswith(".pak.off")):
                continue
            rel = G.join(g["mods"], e.name)
            try:
                with f.open(rel) as h:
                    cars = [n for _, n in read_car_pak(h, e.size)["cars"]]
            except Exception:
                cars = []
            item = {"file": e.name, "enabled": low.endswith(".pak"), "cars": cars, "size": e.size}
            (mine if e.name.startswith(PREFIX) else others).append(item)
        return mine, others

    C.gta_cars = type("GtaCarsApi", (), {})()
    C.gta_cars.base_vehicles = base_vehicles
    C.gta_cars.installed = installed

    @app.post("/api/gta/cars/upload")
    async def upload(file: UploadFile = File(...)):
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not PKG_RE.fullmatch(name):
            raise HTTPException(400, "bestandsnaam moet op .pak eindigen en mag alleen letters, cijfers, punt, liggend streepje en koppelteken bevatten")
        dest = root / name
        tmp = dest.with_suffix(".part")
        n = 0
        with open(tmp, "wb") as out:
            while True:
                b = await file.read(1 << 20)
                if not b:
                    break
                n += len(b)
                if n > MAX_UPLOAD:
                    out.close()
                    tmp.unlink()
                    raise HTTPException(400, "pak is groter dan 2 GB")
                out.write(b)
        try:
            with open(tmp, "rb") as h:
                info = read_car_pak(h)
        except ue4pak.PakError as e:
            tmp.unlink()
            raise HTTPException(400, f"geen bruikbare pak: {e}")
        if not info["cars"]:
            tmp.unlink()
            raise HTTPException(400, "deze pak vervangt geen auto (geen Vehicles/SKR_<naam>.uasset gevonden)")
        tmp.replace(dest)
        return {"saved": name, "cars": [c for _, c in info["cars"]], "games": info["games"]}

    @app.post("/api/gta/cars/package/delete")
    def package_delete(body: dict):
        pkg_path(str(body.get("name") or "")).unlink()
        return {"deleted": body.get("name")}

    @app.get("/api/gta/cars/status")
    def status():
        out = {"packages": packages(), "games": {}, "error": None}
        try:
            a = api()
            f = a.fs()
            for k, g in a.games(f).items():
                mine, others = installed(f, g)
                out["games"][k] = {"name": g["name"], "installed": mine,
                                   "others": [o for o in others if o["cars"]], "running": a.running(f, g)}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/cars/install")
    def install(body: dict):
        """package, game, handling ({MODEL: {'real_kmh': getal}}, optioneel), dry_run (standaard true)."""
        p = pkg_path(str(body.get("package") or ""))
        k = T.game_key(str(body.get("game") or ""))
        a = api()
        f = a.fs()
        g = a.game(k, f)
        with open(p, "rb") as h:
            info = read_car_pak(h)
        cars = [n for _, n in info["cars"]]
        warnings, errors = [], []
        if not {r.lower() for r in info["roots"]} <= GAME_ROOTS[k]:
            errors.append({"nl": f"Deze pak is voor {', '.join(T.GAMES[x]['name'] for x in info['games']) or '?'}, "
                                 f"niet voor {g['name']}.",
                           "en": f"This pak is for {', '.join(T.GAMES[x]['name'] for x in info['games']) or '?'}, "
                                 f"not for {g['name']}."})
        known = base_vehicles(f, g)
        if known is not None:
            unknown = [c for c in cars if c not in known]
            if unknown:
                errors.append({"nl": f"Deze auto's bestaan niet in {g['name']}: {', '.join(unknown)}",
                               "en": f"These cars do not exist in {g['name']}: {', '.join(unknown)}"})
        mine, others = installed(f, g)
        target = mod_name(p.name)
        clash = [{"file": o["file"], "cars": sorted(set(o["cars"]) & set(cars))}
                 for o in mine + others if o["file"].lower() not in (target.lower(), target.lower() + ".off")
                 and set(o["cars"]) & set(cars) and o["enabled"]]
        if clash:
            warnings.append({"nl": "Andere paks vervangen dezelfde auto: maar één ervan wint. Zet de andere uit.",
                             "en": "Other paks replace the same car: only one of them wins. Disable the others."})
        plan = {"package": p.name, "game": k, "cars": cars, "target": target, "errors": errors,
                "warnings": warnings, "conflicts": clash, "running": a.running(f, g)}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if errors:
            raise HTTPException(400, errors[0]["nl"])
        rt = a.root(f)
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        rel_mods = mods[len(rt):].lstrip("/")
        with lock:
            a.refuse_if_running(f, g)
            olds = [G.join(rel_mods, o["file"]) for o in mine if o["file"].lower() == target.lower() + ".off"]
            man = a.backup([G.join(rel_mods, target)] + olds, f"{g['name']}: auto {', '.join(cars)} installeren")
            n = G.copy(_LocalFile(p), "", f, G.join(mods, target))[0]
            for o in olds:
                f.remove(G.join(rt, o))
        if getattr(C, "gta_menu", None):
            try:
                C.gta_menu.refresh(k)       # modmenu: 'vervangen door' bijwerken als het menu er staat
            except Exception:
                pass
        hl = body.get("handling") or {}
        if hl and getattr(C, "gta_handling", None):
            C.gta_handling.set_real_speeds(k, {m: v.get("real_kmh") for m, v in hl.items() if v})
        return {"dry_run": False, **plan, "backup": man["id"], "bytes": n}

    C.gta_cars.install = install
    C.gta_cars.root = root

    @app.post("/api/gta/cars/toggle")
    def toggle(body: dict):
        k = T.game_key(str(body.get("game") or ""))
        name = str(body.get("file") or "")
        if not name.startswith(PREFIX):
            raise HTTPException(400, "alleen auto-paks van ModLab kunnen hier aan/uit")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        a.refuse_if_running(f, g)
        on = name[:-4] if name.endswith(".off") else name
        cur = f.find(G.join(g["mods"], name))
        if not cur:
            raise HTTPException(404, "bestand niet gevonden in ~mods")
        want = bool(body.get("enabled"))
        f.rename(cur, G.join(g["mods"], on if want else on + ".off"))
        return {"enabled": want}

    @app.post("/api/gta/cars/uninstall")
    def uninstall(body: dict):
        k = T.game_key(str(body.get("game") or ""))
        name = str(body.get("file") or "")
        if not name.startswith(PREFIX):
            raise HTTPException(400, "alleen auto-paks van ModLab kunnen hier verwijderd worden")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        cur = f.find(G.join(g["mods"], name)) if g.get("mods") else None
        if not cur:
            raise HTTPException(404, "bestand niet gevonden in ~mods")
        if body.get("dry_run", True):
            return {"dry_run": True, "remove": name}
        a.refuse_if_running(f, g)
        rt = a.root(f)
        man = a.backup([cur[len(rt):].lstrip("/")], f"{g['name']}: auto-pak {name} verwijderen")
        f.remove(cur)
        return {"dry_run": False, "removed": name, "backup": man["id"]}


class _LocalFile:
    """Kleine adapter zodat G.copy een lokaal bestand als bron kan gebruiken."""

    def __init__(self, path):
        self.path = path

    def open(self, rel):
        return open(self.path, "rb")
