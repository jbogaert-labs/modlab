"""Subplugin GTA Trilogy: handling en topsnelheid als pak-mod.

handling.cfg zit in de basis-pak onder Gameface/Content/OriginalData/<code>/data/. ModLab leest het origineel
automatisch uit de pak (ook met Oodle, zie plugins/oodle.py; na een game-update opnieuw). Alleen als dat niet lukt
(bv. geen internet voor de eenmalige Oodle-download) kan het nog met de hand geüpload worden. ModLab past per auto of voor alle auto's
waarden aan en bouwt een kleine pak (versie 3, ongecomprimeerd, zelfde formaat als bestaande data-mods) in
Content/Paks/~mods. Uitzetten = hernoemen naar .pak.off; verwijderen met back-up.

Kolommen verschillen per game (GTA III, VC en SA hebben elk een eigen indeling). In plaats van vaste posities zoekt
de parser per regel het vaste patroon 'versnellingen (1-6), fMaxVelocity, acceleratie, [SA: inertia], aandrijving
(F/R/4)' en leidt de andere kolommen daarvan af. Regels die niet passen blijven onaangeroerd.

Topsnelheid: de GTA-waarde is geen echte km/u. Standaard geldt GTA-waarde = echte km/u × 0,6 (een auto die echt 200
km/u haalt krijgt 120); de factor is per game aan te passen.
"""
from __future__ import annotations

import json
import re
import threading
import time

from fastapi import File, HTTPException, UploadFile

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins import oodle
from plugins import ue4pak
from plugins.inputs import number, table, text

ID = "gta_handling"
NAME = "GTA Handling & topsnelheid"
SCRIPT = ""
OPS = []

PAK_NAME = "999-ModLab-Handling_P.pak"
DEFAULT_FACTOR = 0.6
MAX_CFG = 2 << 20
LIMITS = {"mass": (50, 100000), "traction": (0.1, 5), "maxvel": (5, 1000), "accel": (0.1, 200), "brake": (0.5, 100),
          "steer": (5, 75), "damage": (0.2, 5)}
OPTIONAL = {"damage"}       # collision damage multiplier: only known for San Andreas
# Niveaus: vermenigvuldigers voor alle auto's (eigen waarden per auto gaan altijd voor). GTA blijft GTA: 'Pro (sim)'
# maakt auto's zwaarder, gripper-gevoeliger en remt minder hard, maar is geen echte simulator.
PRESETS = {
    "beginner": {"nl": "Beginner (arcade)", "en": "Beginner (arcade)",
                 "global": {"traction": 1.35, "brake": 1.3, "steer": 1.1, "accel": 1.1, "mass": 1.0}},
    "casual": {"nl": "Casual", "en": "Casual", "global": {"traction": 1.15, "brake": 1.15, "steer": 1.05}},
    "standard": {"nl": "Standaard (origineel)", "en": "Standard (original)", "global": {}},
    "sport": {"nl": "Sport", "en": "Sport", "global": {"traction": 0.92, "brake": 0.95, "accel": 1.05}},
    "pro": {"nl": "Pro (sim)", "en": "Pro (sim)",
            "global": {"traction": 0.82, "brake": 0.85, "steer": 0.9, "mass": 1.1, "accel": 0.95}},
}
_NUM = re.compile(r"^-?\d+(\.\d*)?$")
_TOK = re.compile(r"\S+")


def _is_int(s, lo, hi):
    return s.isdigit() and lo <= int(s) <= hi


def analyse_line(line):
    """{'id', 'cols': {veld: index}} voor een autoregel, anders None."""
    s = line.strip()
    if not s or not (s[0].isalpha()) or s.startswith(";"):
        return None
    t = s.split()
    if len(t) < 20:
        return None
    for g in range(4, min(len(t) - 6, 20)):
        if not _is_int(t[g], 1, 6) or not _NUM.match(t[g + 1]) or not _NUM.match(t[g + 2]):
            continue
        for d in (g + 3, g + 4):
            if d < len(t) and t[d].upper() in ("F", "R", "4") and d + 5 < len(t):
                cols = {"mass": 1, "traction": g - 3, "maxvel": g + 1, "accel": g + 2, "brake": d + 2, "steer": d + 5,
                        "gears": g, "drive": d}
                # San Andreas (engine inertia between acceleration and drive): collision damage is 9 after the steering lock
                at = d + 14
                if d == g + 4 and len(t) >= d + 19 and _NUM.match(t[at]) and 0 < float(t[at]) <= 5:
                    cols["damage"] = at
                if all(_NUM.match(t[cols[k]]) for k in LIMITS if k not in OPTIONAL):
                    return {"id": t[0], "cols": cols}
    return None


def parse(text):
    """[{'id','line','mass',...,'gears','drive'}] voor alle autoregels."""
    out, seen = [], set()
    for i, line in enumerate(text.splitlines()):
        a = analyse_line(line)
        if not a or a["id"].upper() in seen:
            continue
        seen.add(a["id"].upper())
        t = line.split()
        row = {"id": a["id"], "line": i, "gears": int(t[a["cols"]["gears"]]), "drive": t[a["cols"]["drive"]].upper()}
        for k in LIMITS:
            row[k] = float(t[a["cols"][k]]) if k in a["cols"] else None
        out.append(row)
    return out


def _fmt(v, old):
    """Zelfde stijl als de oude waarde: aantal decimalen behouden (minstens één bij een punt)."""
    if "." not in old:
        return str(int(round(v)))
    dec = max(1, len(old.split(".", 1)[1]))
    return f"{v:.{dec}f}"


def apply(text, edits):
    """Pas edits toe op de tekst van handling.cfg. edits = {'global': {veld: factor}, 'cars': {ID: {veld: waarde}}}.
    Alleen de getallen veranderen; spaties, tabs, commentaar en regeleinden blijven zoals ze waren.
    Geeft (nieuwe tekst, [wijzigingen])."""
    glob = {k: float(v) for k, v in (edits.get("global") or {}).items() if k in LIMITS and v not in (None, "")}
    cars = {k.upper(): v for k, v in (edits.get("cars") or {}).items()}
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    changes = []
    for i, line in enumerate(lines):
        a = analyse_line(line)
        if not a:
            continue
        toks = list(_TOK.finditer(line))
        own = cars.get(a["id"].upper()) or {}
        new = line
        for k in sorted((k for k in LIMITS if k in a["cols"]), key=lambda k: -a["cols"][k]):  # van rechts naar links: posities blijven geldig
            m = toks[a["cols"][k]]
            old = float(m.group())
            if own.get(k) not in (None, ""):
                v = float(own[k])
            elif k in glob and glob[k] != 1.0:
                v = old * glob[k]
            else:
                continue
            lo, hi = LIMITS[k]
            v = min(max(v, lo), hi)
            s = _fmt(v, m.group())
            if float(s) == old:
                continue
            new = new[:m.start()] + s + new[m.end():]
            changes.append({"id": a["id"], "field": k, "old": old, "new": float(s)})
        lines[i] = new
    return nl.join(lines), changes


def decode(raw: bytes):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def register(app, C):
    root = C.DATA / "gta" / "handling"
    oodle.configure(C.DATA)
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def gdir(k):
        d = root / T.game_key(k)
        d.mkdir(exist_ok=True)
        return d

    def load_json(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def save_json(p, obj):
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps(obj, indent=1))
        tmp.replace(p)

    def edits_of(k):
        e = load_json(gdir(k) / "edits.json", {})
        e.setdefault("factor", DEFAULT_FACTOR)
        e.setdefault("global", {})
        e.setdefault("cars", {})
        return e

    def pak_path(f, g):
        """(pad in de pak, Pak of None) voor handling.cfg van deze game."""
        default = f"Gameface/Content/OriginalData/{g['code']}/data/handling.cfg"
        if not g.get("base_pak"):
            return default, None
        h = f.open(g["base_pak"])
        try:
            p = ue4pak.Pak(h, f.size(g["base_pak"]))
        except ue4pak.PakError:
            h.close()
            return default, None
        hits = [x for x in p.find("handling.cfg") if "/originaldata/" in x.lower()] or p.find("handling.cfg")
        return (hits[0] if hits else default), (p, h)

    def original(k, f=None, g=None, try_pak=True):
        """(tekst, bron) of (None, reden). Eerder ingelezen/geüpload, anders automatisch uit de basis-pak. Is de
        basis-pak sinds het inlezen veranderd (game-update), dan wordt hij automatisch opnieuw ingelezen; lukt dat
        niet, dan blijft de vorige versie in gebruik (met 'stale' in de bron)."""
        cache = gdir(k) / "original.cfg"
        meta = load_json(gdir(k) / "original.json", {})
        if cache.is_file():
            if not try_pak or meta.get("source") != "pak":
                return decode(cache.read_bytes()), meta
            f = f or api().fs()
            g = g or api().game(k, f)
            size = f.size(g["base_pak"]) if g.get("base_pak") else None
            if not size or size == meta.get("base_pak_size"):
                return decode(cache.read_bytes()), meta
            text, fresh = read_pak(k, f, g)
            if text is not None:
                return text, fresh
            return decode(cache.read_bytes()), {**meta, "stale": True, "reason": fresh.get("reason")}
        if not try_pak:
            return None, {"reason": "nog niet ingelezen"}
        f = f or api().fs()
        g = g or api().game(k, f)
        return read_pak(k, f, g)

    def read_pak(k, f, g):
        """handling.cfg uit de basis-pak lezen (zlib of Oodle) en bewaren. (tekst, bron) of (None, reden)."""
        path, ph = pak_path(f, g)
        if not ph:
            return None, {"reason": "basis-pak niet leesbaar", "pak_path": path}
        p, h = ph
        try:
            e = p.info(path)
            raw = p.read(path, limit=MAX_CFG)
        except ue4pak.PakError as ex:
            why = {"reason": str(ex), "pak_path": path}
            if e_method(p, path).startswith("oodle"):
                why.update(method="Oodle", oodle_error=oodle.last_error() or str(ex))
            return None, why
        finally:
            h.close()
        if len(parse(decode(raw))) < 10:
            return None, {"reason": "handling.cfg uit de pak herkend als onleesbaar", "pak_path": path}
        meta = {"source": "pak", "pak_path": path, "at": time.time(), "base_pak_size": f.size(g["base_pak"]),
                "method": e.method or "none"}
        (gdir(k) / "original.cfg").write_bytes(raw)
        save_json(gdir(k) / "original.json", meta)
        return decode(raw), meta

    def e_method(p, path):
        try:
            return (p.info(path).method or "").lower()
        except ue4pak.PakError:
            return ""

    def mod_state(f, g):
        mods = g.get("mods")
        names = {e.name.lower(): e.name for e in f.listdir(mods)} if mods else {}
        on, off = names.get(PAK_NAME.lower()), names.get((PAK_NAME + ".off").lower())
        return {"installed": bool(on or off), "enabled": bool(on), "file": on or off,
                "others": [n for lo, n in names.items() if lo.endswith(".pak") and lo != PAK_NAME.lower()]}

    def conflicts(f, g, others):
        """Andere pak-mods in ~mods die ook een handling.cfg hebben."""
        out = []
        for n in others:
            rel = G.join(g["mods"], n)
            if (f.size(rel) or 0) > 512 << 20:
                continue
            try:
                with f.open(rel) as h:
                    if ue4pak.Pak(h, f.size(rel)).find("handling.cfg"):
                        out.append(n)
            except Exception:
                continue
        return out

    def set_real_speeds(k, speeds):
        """{MODEL: echte km/u} -> fMaxVelocity per auto in de edits (GTA-waarde = km/u × factor)."""
        e = edits_of(k)
        for model, kmh in speeds.items():
            try:
                kmh = float(kmh)
            except (TypeError, ValueError):
                continue
            if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", model) or not 10 <= kmh <= 600:
                continue
            e["cars"].setdefault(model.upper(), {})["maxvel"] = round(kmh * float(e["factor"]), 1)
        save_json(gdir(k) / "edits.json", e)
        return e

    def set_car_values(k, model, values):
        """{veld: waarde} voor één auto in de edits (alleen velden uit LIMITS, binnen de grenzen). Lege waarde =
        dat veld weer weg. Andere velden van de auto blijven staan."""
        if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", model or ""):
            raise HTTPException(400, f"ongeldige auto-naam: {model}")
        e = edits_of(k)
        cur = e["cars"].setdefault(model.upper(), {})
        for kk, v in (values or {}).items():
            if kk not in LIMITS:
                continue
            if v in (None, ""):
                cur.pop(kk, None)
                continue
            lo, hi = LIMITS[kk]
            cur[kk] = min(max(float(v), lo), hi)
        if not cur:
            e["cars"].pop(model.upper(), None)
        save_json(gdir(k) / "edits.json", e)
        return e

    def car_ids(k):
        """Auto-namen uit handling.cfg van deze game, of None als die nog niet ingelezen kan worden."""
        try:
            text, _meta = original(k)
        except HTTPException:
            return None
        return None if text is None else {c["id"].upper() for c in parse(text)}

    def car_values(k, model):
        """The values of one car: the original ones with the user's changes, or {} when the car is not known."""
        text, _meta = original(k)
        car = next((c for c in parse(text or "") if c["id"].upper() == model.upper()), {})
        return {**car, **edits_of(k)["cars"].get(model.upper(), {})}

    def all_values(k):
        """car_values of every car at once, by handling name: the game is read only once."""
        text, _meta = original(k)
        edits = edits_of(k)["cars"]
        return {c["id"].upper(): {**c, **edits.get(c["id"].upper(), {})} for c in parse(text or "")}

    C.gta_handling = type("GtaHandlingApi", (), {})()
    C.gta_handling.car_values = car_values
    C.gta_handling.all_values = all_values
    C.gta_handling.set_real_speeds = set_real_speeds
    C.gta_handling.set_car_values = set_car_values
    C.gta_handling.car_ids = car_ids
    C.gta_handling.edits_of = edits_of
    C.gta_handling.install = lambda k, dry_run=True: install(k, {"dry_run": dry_run})

    # ------------------------------------------------------------------ endpoints
    @app.get("/api/gta/handling/{k}")
    def get(k: str):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        text, meta = original(k, f, g)
        st = mod_state(f, g)
        out = {"game": g["name"], "key": k, "source": meta, "edits": edits_of(k), "mod": st,
               "running": a.running(f, g), "conflicts": conflicts(f, g, st["others"]), "cars": [],
               "needs_upload": text is None}
        if text is not None:
            if meta.get("stale"):
                out["stale"] = True  # game bijgewerkt, opnieuw inlezen lukte niet: vorige versie in gebruik
            out["cars"] = parse(text)
        return out

    @app.get("/api/gta/handling-presets")
    def presets():
        return PRESETS

    @app.post("/api/gta/handling/{k}/upload")
    def upload(k: str, file: UploadFile = File(...)):
        T.game_key(k)
        raw = file.file.read(MAX_CFG + 1)
        if len(raw) > MAX_CFG:
            raise HTTPException(400, "bestand is te groot voor een handling.cfg")
        cars = parse(decode(raw))
        if len(cars) < 10:
            raise HTTPException(400, f"dit lijkt geen handling.cfg: maar {len(cars)} autoregels herkend")
        (gdir(k) / "original.cfg").write_bytes(raw)
        save_json(gdir(k) / "original.json", {"source": "upload", "name": file.filename, "at": time.time()})
        return {"cars": len(cars)}

    @app.post("/api/gta/handling/{k}/reset-source")
    def reset_source(k: str):
        for n in ("original.cfg", "original.json"):
            (gdir(k) / n).unlink(missing_ok=True)
        return {"ok": True}

    @app.post("/api/gta/handling/{k}/edits")
    def set_edits(k: str, body: dict):
        T.game_key(k)
        e = edits_of(k)
        if "factor" in body:
            fac = number(body["factor"], "factor")
            if not 0.1 <= fac <= 2:
                raise HTTPException(400, "factor moet tussen 0.1 en 2 liggen")
            e["factor"] = fac
        if body.get("preset"):
            pr = PRESETS.get(text(body["preset"], "preset"))
            if not pr:
                raise HTTPException(400, f"onbekend niveau: {body['preset']}")
            e["global"] = dict(pr["global"])
            e["preset"] = body["preset"]
        elif "global" in body:
            e["preset"] = None
            e["global"] = {kk: number(v, kk) for kk, v in table(body["global"], "global").items()
                           if kk in LIMITS and v not in (None, "") and 0.1 <= number(v, kk) <= 10}
        if "cars" in body:
            cars = {}
            for cid, vals in table(body["cars"], "cars").items():
                if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", cid):
                    raise HTTPException(400, f"ongeldige auto-naam: {cid}")
                v = {kk: number(x, kk) for kk, x in table(vals, cid).items() if kk in LIMITS and x not in (None, "")}
                if v:
                    cars[cid.upper()] = v
            e["cars"] = cars
        save_json(gdir(k) / "edits.json", e)
        return e

    @app.post("/api/gta/handling/{k}/install")
    def install(k: str, body: dict):
        """dry_run (standaard true) = alleen het overzicht van de wijzigingen."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        text, meta = original(k, f, g)
        if text is None:
            raise HTTPException(409, f"handling.cfg nog niet beschikbaar: {meta.get('reason')}")
        new, changes = apply(text, edits_of(k))
        plan = {"changes": changes, "count": len(changes), "pak": PAK_NAME, "running": a.running(f, g)}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if not changes:
            raise HTTPException(400, "geen wijzigingen: pas eerst waarden aan")
        if not g.get("path"):
            raise HTTPException(404, "gamemap niet gevonden")
        inner = meta.get("pak_path") or f"Gameface/Content/OriginalData/{g['code']}/data/handling.cfg"
        enc = "utf-8" if text.encode("cp1252", "ignore").decode("cp1252") != text else "cp1252"
        blob = ue4pak.write_pak({inner: new.encode(enc, "replace")})
        rt = a.root(f)
        rel_game = g["path"][len(rt):].lstrip("/")
        rel = G.join(rel_game, T.MODS, PAK_NAME)
        with lock:
            a.refuse_if_running(f, g)
            st = mod_state(f, g)
            olds = [G.join(rel_game, T.MODS, st["file"])] if st["file"] else []
            man = a.backup([rel] + olds, f"{g['name']}: handling installeren")
            target = G.join(rt, rel)
            with G.open_write(f, target) as out:
                out.write(blob)
            if f.size(target) != len(blob):
                raise HTTPException(502, f"controle mislukt na het schrijven (terugzetten: back-up {man['id']})")
            if st["file"] and st["file"].lower().endswith(".off"):
                f.remove(G.join(g["mods"] or G.join(g["path"], T.MODS), st["file"]))
        return {"dry_run": False, **plan, "backup": man["id"], "bytes": len(blob)}

    @app.post("/api/gta/handling/{k}/toggle")
    def toggle(k: str, body: dict):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        st = mod_state(f, g)
        if not st["installed"]:
            raise HTTPException(404, "handling-mod is niet geïnstalleerd")
        want = bool(body.get("enabled"))
        if want == st["enabled"]:
            return st
        a.refuse_if_running(f, g)
        cur = G.join(g["mods"], st["file"])
        f.rename(cur, G.join(g["mods"], PAK_NAME if want else PAK_NAME + ".off"))
        return mod_state(f, g)

    @app.post("/api/gta/handling/{k}/uninstall")
    def uninstall(k: str, body: dict):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        st = mod_state(f, g)
        if not st["installed"]:
            return {"removed": None}
        if body.get("dry_run", True):
            return {"dry_run": True, "remove": st["file"]}
        a.refuse_if_running(f, g)
        rt = a.root(f)
        rel = G.join(g["mods"][len(rt):].lstrip("/"), st["file"])
        man = a.backup([rel], f"{g['name']}: handling verwijderen")
        f.remove(G.join(g["mods"], st["file"]))
        return {"dry_run": False, "removed": st["file"], "backup": man["id"]}
