"""Subplugin GTA Trilogy: autolijst. Alle auto's van een game, live van de share, met per auto:
naam in de game, 'lijkt op' (de echte auto), motorbank, en de status van model/textures, geluid en handling.

Bronnen:
  - auto's: de modelnamen (SKR_<naam>) uit de basis-pak (gta_cars, gecachet per pakgrootte);
  - model en textures: auto-paks in ~mods die de auto vervangen (van ModLab of van iemand anders);
  - geluid: de motorbank die je bij de auto kiest, en of daarin geluiden vervangen zijn (gta_audio). Welke bank bij
    welke auto hoort staat in de exe, niet in leesbare data: daarom kies je hem hier zelf;
  - handling: eigen waarden of een niveau in de handling-instellingen (gta_handling).
Naam, 'lijkt op', beschrijving en motorbank staan in data/gta/car-descriptions.json; het modmenu gebruikt dezelfde
naam en beschrijving. Later vult de GTA V-automod naam, 'lijkt op' en beschrijving in.
"""
from __future__ import annotations

import json
import re

from fastapi import HTTPException

from plugins import gta_names
from plugins import gta_trilogy as T

ID = "gta_carlist"
NAME = "GTA Autolijst"
SCRIPT = ""
OPS = []

MODEL_RE = re.compile(r"[a-z0-9_]{1,32}")
BANK_RE = re.compile(r"[A-Za-z0-9_/]{0,80}")


def clean(s, n):
    return re.sub(r"[\t\r\n]+", " ", str(s or "")).strip()[:n]


def register(app, C):
    DESC = C.DATA / "gta" / "car-descriptions.json"

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def load():
        try:
            return json.loads(DESC.read_text())
        except (OSError, ValueError):
            return {}

    def save(obj):
        DESC.parent.mkdir(parents=True, exist_ok=True)
        tmp = DESC.with_suffix(".part")
        tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
        tmp.replace(DESC)

    C.gta_carlist = type("GtaCarlistApi", (), {})()
    C.gta_carlist.info = lambda k: dict(load().get(k, {}))
    C.gta_carlist.set_info = lambda k, body: set_info(k, body)

    @app.get("/api/gta/carlist/{k}")
    def carlist(k: str):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        models = set()
        replaced = {}
        if getattr(C, "gta_cars", None):
            models = C.gta_cars.base_vehicles(f, g) or set()
            mine, others = C.gta_cars.installed(f, g)
            for item in mine + others:
                for m in item["cars"]:
                    replaced.setdefault(m, []).append({"file": item["file"], "enabled": item["enabled"],
                                                       "modlab": item in mine})
        banks, sounds, amod = {}, {}, None
        if getattr(C, "gta_audio", None):
            try:
                banks = C.gta_audio.engine_banks(k)
                sounds = C.gta_audio.replaced(k)
                amod = C.gta_audio.mod_state(f, g)
            except HTTPException:
                pass
        repl_banks = {}
        for path in sounds:
            m = re.search(r"/Audio/(?:SFX|Sfx)/(.+)/[^/]+\.uexp$", path)
            if m:
                repl_banks[m.group(1)] = repl_banks.get(m.group(1), 0) + 1
        edits = C.gta_handling.edits_of(k) if getattr(C, "gta_handling", None) else {"cars": {}, "global": {}}
        hcars = {x.upper(): v for x, v in (edits.get("cars") or {}).items()}
        hglob = bool(edits.get("global"))
        info = load().get(k, {})
        out = []
        for m in sorted(models | set(info)):
            d = info.get(m, {})
            bank = d.get("audio_bank", "")
            rp = replaced.get(m, [])
            on = [x for x in rp if x["enabled"]]
            if bank and repl_banks.get(bank):
                audio = "modlab" if amod and amod.get("enabled") else "ready"
            else:
                audio = "stock" if bank else "unknown"
            out.append({
                "model": m, "in_game": m in models, "label": d.get("label") or gta_names.name(k, m),
                "real": d.get("real", ""), "description": d.get("description", ""), "audio_bank": bank,
                "model_status": ("modlab" if any(x["modlab"] for x in on) else "other") if on else
                                ("off" if rp else "stock"),
                "model_paks": [x["file"] for x in rp],
                "conflict": len(on) > 1,
                "audio_status": audio, "audio_replaced": repl_banks.get(bank, 0) if bank else 0,
                "handling_status": "car" if m.upper() in hcars else ("level" if hglob else "stock"),
            })
        return {"game": g["name"], "cars": out, "banks": banks, "audio_mod": amod,
                "handling_preset": edits.get("preset"), "count": len(out)}

    @app.post("/api/gta/carlist/{k}")
    def set_info(k: str, body: dict):
        """{model: {label, real, description, audio_bank}}; lege velden = weghalen."""
        T.game_key(k)
        allx = load()
        cur = allx.setdefault(k, {})
        lim = {"label": 60, "real": 80, "description": 300, "audio_bank": 80}
        for m, v in (body or {}).items():
            m = str(m).lower()
            if not MODEL_RE.fullmatch(m):
                raise HTTPException(400, f"ongeldige modelnaam: {m}")
            v = v or {}
            if v.get("audio_bank") and not BANK_RE.fullmatch(str(v["audio_bank"])):
                raise HTTPException(400, "ongeldige motorbank")
            entry = dict(cur.get(m, {}))
            for kk, n in lim.items():
                if kk not in v:
                    continue
                val = clean(v.get(kk), n)
                if val:
                    entry[kk] = val
                else:
                    entry.pop(kk, None)
            if entry:
                cur[m] = entry
            else:
                cur.pop(m, None)
        save(allx)
        if getattr(C, "gta_menu", None):
            try:
                C.gta_menu.refresh(k)   # naam/beschrijving ook in het modmenu
            except Exception:
                pass
        return {"count": len(cur)}
