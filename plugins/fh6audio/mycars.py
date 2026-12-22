"""FH6 Audio, 'Mijn auto's': één overzicht per auto van alle eigen motorgeluiden.

Brengt samen wat ModLab al weet, zonder de game-pc te lezen (dus snel, ook als die uit staat):
  * de bewaarde builds (jobs/<id>/cfg/config.json, buildlog);
  * de installaties en hun back-ups (backups/<moment>/manifest.json);
  * de autolijst (cars/index.json): welke upgrade welke motor gebruikt, volgens de laatste scan of installatie;
  * de controles van een build, als die bewaard zijn (jobs/<id>/cfg/checks.json):
    {"checks": [{"id": "coverage", "step": "source|cut|build|game", "level": "ok|warn|bad", "nl": "", "en": "", "value": 94}]}.

GET /api/fh6audio/cars          alle auto's met een eigen build of installatie
GET /api/fh6audio/cars/{code}   één auto: ook alle builds, de controles en de back-ups om terug te zetten
POST /api/fh6audio/cars/{code}/limiter {"rpm": 7200}   de begrenzer van een auto bewaren (leeg = vergeten); telt vóór
                                die van de build, zodat oude mods zonder begrenzer ook te beoordelen zijn
In de game schrijft deze module niets.
"""
from __future__ import annotations

import json
import os
import re
import threading
from contextlib import closing

from fastapi import HTTPException

from plugins.fh6audio import recsearch as RS
from plugins.fh6audio.sounds import CHANNELS, LEVELS

ID = "fh6_mycars"
NAME = "FH6 Mijn auto's"
OPS = []

PART_CH = {"Exh": "Exhaust", "Eng": "Engine", "Int": "Intake"}
STEPS = ("source", "cut", "build", "game")
RANK = {"ok": 0, "warn": 1, "bad": 2}
GENERIC_RPM = 10000     # staat in elke bank van de game: dat is niet de begrenzer van de auto
COVER_MIN = 70          # onder dit deel van het hoogste toerental stopt het optrekgeluid hoorbaar te vroeg
FIXABLE = {"slow_climb"}  # aan te passen in de bestaande mod; de rest vraagt een nieuwe build
CAR_XML = re.compile(r"/ModularCars/([^/]+)-Engine\.xml$", re.I)
CODE = re.compile(r"[A-Za-z0-9_.\-]{1,120}")
JOB_ID = re.compile(r"[0-9a-f]{12}")


def read_json(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def number(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and abs(f) < 1e9 else None


def main_part(parts):
    """Het onderdeel dat je het meest hoort: de uitlaat, anders het eerste."""
    return "Exh" if "Exh" in parts else next(iter(parts), None)


def acc_top(cfg, log, part):
    """Hoogste toerental met bruikbaar optrekgeluid: gemeten door de bouw (buildlog), anders het einde van de opname."""
    used = [int(m.group(6)) for m in RS.LOG_USE.finditer(log) if m.group(1) == part and m.group(2) == "Acc"]
    if used:
        return max(used)
    acc = ((cfg.get("channels") or {}).get(part) or {}).get("Acc") or {}
    tops = [number(x.get("rpm_end")) for x in [acc, *(acc.get("extra_sweeps") or [])] if isinstance(x, dict)]
    return max((round(t) for t in tops if t), default=None)


def limiter_of(cfg):
    """De begrenzer waarmee de build gemaakt is. Niet MaxRPM uit de bank (altijd 10000) en niet het einde van de eigen
    opname: dan lijkt een mod die veel te vroeg stopt in orde."""
    lim = round(number(cfg.get("limiter_rpm")) or 0)
    return lim if 0 < lim < GENERIC_RPM else None


def clean_checks(raw):
    """Alleen bekende stappen en niveaus, zodat de pagina's niets onverwachts tonen."""
    out = []
    for c in (raw.get("checks") or []) if isinstance(raw.get("checks"), list) else []:
        if isinstance(c, dict) and c.get("step") in STEPS and c.get("level") in RANK and c.get("nl"):
            out.append({"id": str(c.get("id") or ""), "step": c["step"], "level": c["level"], "nl": str(c["nl"])[:400],
                        "en": str(c.get("en") or c["nl"])[:400], "value": number(c.get("value"))})
    return out


def coverage_check(top, limit):
    pct = min(100, round(100 * top / limit))
    level = "ok" if pct >= COVER_MIN else "bad"
    return {"id": "coverage", "step": "build", "level": level, "value": pct,
            "nl": f"Optrekgeluid loopt tot {top} van {limit} toeren ({pct} %)"
                  + ("" if level == "ok" else "; daarboven klinkt het uitgerekt"),
            "en": f"The acceleration sound runs up to {top} of {limit} rpm ({pct} %)"
                  + ("" if level == "ok" else "; above that it sounds stretched")}


def status_of(checks, checked):
    """ok | adjust (bestaande mod aanpassen volstaat) | rebuild (nieuwe build nodig) | unchecked."""
    if any(c["level"] == "bad" and c["id"] not in FIXABLE for c in checks):
        return "rebuild"
    if any(c["level"] != "ok" and c["id"] in FIXABLE for c in checks):
        return "adjust"
    return "ok" if checked else "unchecked"


def register(app, C):
    IDX_FILE, BACKUPS = C.DATA / "cars" / "index.json", C.DATA / "backups"
    LIMITS, limits_lock = C.DATA / "audio-workbench" / "limiters.json", threading.Lock()
    PREFS = C.DATA / "audio-workbench" / "recsearch.json"
    idx = {"mtime": None, "cars": {}}
    facts_cache = {}

    def car_index():
        try:
            mt = IDX_FILE.stat().st_mtime
        except OSError:
            return {}
        if idx["mtime"] != mt:
            cars = read_json(IDX_FILE).get("cars") or []
            idx.update(mtime=mt, cars={str(c.get("code")).lower(): c for c in cars if isinstance(c, dict)})
        return idx["cars"]

    def build_facts(jid):
        """Wat er van een build te weten valt; gecachet tot een van zijn bestanden verandert."""
        d = C.JOBS / jid
        files = (d / "cfg" / "config.json", d / "cfg" / "checks.json", d / "log.txt", LIMITS)
        key = tuple(f.stat().st_mtime_ns if f.is_file() else 0 for f in files)
        hit = facts_cache.get(jid)
        if hit and hit[0] == key:
            return hit[1]
        cfg = read_json(files[0])
        car = cfg.get("car") if isinstance(cfg.get("car"), dict) else {}
        parts = [p for p in (cfg.get("channels") or {}) if p in PART_CH]
        part, name = main_part(parts), str(cfg.get("name") or "")
        try:
            log = files[2].read_text(encoding="utf-8", errors="replace")
        except OSError:
            log = ""
        top = acc_top(cfg, log, part)
        vehicle = cfg.get("vehicle") or re.sub(r"-Engine\.xml$", "", str(car.get("engine_xml") or ""), flags=re.I)
        limit = number(read_json(LIMITS).get(str(vehicle).lower())) or limiter_of(cfg)
        limit = round(limit) if limit else None
        checks = clean_checks(read_json(files[1]))
        checked = bool(checks)
        own = next((c for c in checks if c["id"] == "coverage"), None)
        if top and limit and not own:
            own = coverage_check(top, limit)
            checks.append(own)
        pct = own["value"] if own and own["value"] is not None else min(100, round(100 * top / limit)) if top and limit else None
        plan = car.get("levels_by_channel") if isinstance(car.get("levels_by_channel"), dict) else {}
        want = plan.get(PART_CH.get(part)) or car.get("levels") or []
        out = {"vehicle": vehicle, "name": name, "parts": parts, "cyl": cfg.get("cylinders"), "levels": [lv for lv in LEVELS if lv in want],
               "coverage": pct, "top": top, "limiter": limit,
               "checks": checks, "checked": checked, "status": status_of(checks, checked)}
        facts_cache[jid] = (key, out)
        return out

    def builds():
        with closing(C.db()) as c:
            rows = [dict(r) for r in c.execute(
                "SELECT id, op, created FROM jobs WHERE plugin='audio_workbench' AND op IN "
                "('workbench-build','workbench-clone') AND status='done' ORDER BY created DESC")]
        out = []
        for r in rows:
            f = build_facts(r["id"])
            if f["vehicle"]:
                out.append({"id": r["id"], "created": r["created"], "copy": r["op"] == "workbench-clone", **f})
        return out

    def backups(vehicle_of):
        """Installaties en andere wijzigingen met back-up, nieuwste eerst, met de auto's die erin zitten."""
        out = []
        for f in sorted(BACKUPS.glob("*/manifest.json"), reverse=True):
            man = read_json(f)
            if not man.get("id"):
                continue
            rels = [str(r) for k in ("backed_up", "added", "written") for r in (man.get(k) or [])]
            cars = {m.group(1).lower(): m.group(1) for m in map(CAR_XML.search, rels) if m}
            job = str(man.get("job") or "")
            if not cars and vehicle_of.get(job):
                cars = {vehicle_of[job].lower(): vehicle_of[job]}
            if cars:
                out.append({"id": man["id"], "job": job if JOB_ID.fullmatch(job) else None, "label": man.get("label"),
                            "created": man.get("created"), "restored": bool(man.get("restored")),
                            "error": bool(man.get("error")), "cars": cars})
        return out

    def display_name(code):
        own = ((read_json(PREFS).get("cars") or {}).get(code.lower()) or {}).get("model")
        known = (RS.known_for(RS.load_known(), code)[0] or {}).get("model")
        return own or known or RS.model_from_code(code) or code

    def sounding(car, names):
        """Bij welke upgrades de game volgens de autolijst een van deze motoren gebruikt."""
        names = {n.lower() for n in names}
        return [lv for lv in LEVELS if any(str(car.get(f"{ch}_{lv}") or "").lower() in names for ch in CHANNELS)]

    def summary(code, mine, baks, index):
        car = index.get(code.lower()) or {}
        live = [b for b in baks if not b["restored"] and not b["error"]]
        inst = next((b for b in live if b["job"]), None)
        by_id = {b["id"]: b for b in mine}
        current = by_id.get(inst["job"]) if inst else None
        levels = sounding(car, [f"{b['name']}_{p}" for b in ([current] if current else mine) for p in b["parts"]])
        in_game = bool(inst or levels)
        if current and not levels:
            levels = current["levels"]
        shown = current or (mine[0] if mine else None)
        last = live[0] if live else None
        return {"code": code, "name": display_name(code),
                "engine": {"cyl": (shown or {}).get("cyl"), "layout": str(car.get("layout") or ""),
                           "aspiration": str(car.get("aspiration") or "")},
                "in_game": in_game, "installed": (inst or {}).get("created"), "installed_build": current and current["id"],
                "newer": bool(current and mine[0]["created"] > current["created"]), "builds": len(mine),
                "latest": mine[0]["created"] if mine else None, "levels": levels if in_game else (shown or {}).get("levels", []),
                **{k: (shown or {}).get(k) for k in ("coverage", "top", "limiter")}, "status": (shown or {}).get("status", "unchecked"),
                "attention": sum(1 for c in (shown or {}).get("checks", []) if c["level"] != "ok"),
                "shown_build": shown and shown["id"],
                "restore": last and {"id": last["id"], "created": last["created"], "cars": len(last["cars"])}}

    def collect():
        allb = builds()
        baks = backups({b["id"]: b["vehicle"] for b in allb})
        cars = {}
        for b in allb:
            cars.setdefault(b["vehicle"].lower(), [b["vehicle"], [], []])[1].append(b)
        for k in baks:
            for low, code in k["cars"].items():
                if low in cars or k["job"]:   # losse wijzigingen zonder eigen mod horen bij Geluid per auto
                    cars.setdefault(low, [code, [], []])[2].append(k)
        return cars

    @app.get("/api/fh6audio/cars")
    def my_cars():
        index = car_index()
        rows = [summary(code, mine, baks, index) for code, mine, baks in collect().values()]
        rows.sort(key=lambda r: r["name"].lower())
        return {"indexed": bool(index), "cars": rows}

    @app.post("/api/fh6audio/cars/{code}/limiter")
    def set_limiter(code: str, body: dict):
        if not CODE.fullmatch(code):
            raise HTTPException(400, "ongeldige autocode")
        rpm = number(body.get("rpm")) if body.get("rpm") not in (None, "") else None
        if body.get("rpm") not in (None, "") and not (rpm and 2000 <= rpm <= 20000):
            raise HTTPException(400, "de begrenzer moet tussen 2000 en 20000 toeren liggen")
        with limits_lock:
            data = read_json(LIMITS)
            data.pop(code.lower(), None)
            if rpm:
                data[code.lower()] = round(rpm)
            LIMITS.parent.mkdir(parents=True, exist_ok=True)
            tmp = LIMITS.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, LIMITS)
        return {"code": code, "rpm": round(rpm) if rpm else None}

    @app.get("/api/fh6audio/cars/{code}")
    def my_car(code: str):
        if not CODE.fullmatch(code):
            raise HTTPException(400, "ongeldige autocode")
        index = car_index()
        code, mine, baks = collect().get(code.lower()) or [(index.get(code.lower()) or {}).get("code") or code, [], []]
        return {**summary(code, mine, baks, index), "known": code.lower() in index,
                "build_list": [{k: b[k] for k in ("id", "created", "copy", "name", "parts", "levels", "coverage", "checks",
                                                  "checked", "status")} for b in mine],
                "backups": [{**{k: b[k] for k in ("id", "job", "label", "created", "restored", "error")},
                             "cars": len(b["cars"])} for b in baks]}
