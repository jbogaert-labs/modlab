"""Subplugin GTA Trilogy: eigen motorgeluid per auto in San Andreas DE (zoals de eigen kopie per auto in FH6).

San Andreas koppelt elk voertuigmodel aan een motorbank voor de speler (_P) en een voor andere auto's (_D), bv. de Admiral
aan GENRL/MERC_P/_D samen met de Sentinel, de taxi en de politie. Die koppeling zit niet in de pak maar in een tabel in
het geheugen van de game (gevonden met de ModLab-probe, gegevens in gta_audio_sa_banks.json).

Een eigen geluid per auto:
  - ModLab geeft de auto een vrij slot: een motorbank die in de game zit maar door geen enkel voertuig gebruikt wordt
    (COUPE, DODGE, FORD_T, HONDA, MONSTER, PADDY, SALOON, SPORT, ATV);
  - dat slot vul je zoals elke bank in GTA Geluid (eigen opname of automatisch uit YouTube, gta_bankrec);
  - 'Installeren' zet modlab_gta_audio.dll, het CLEO Redux-script modlab-gta-audio[mem][dll].js en de lijst
    modlab-gta-audio.txt in Gameface/Binaries/Win64/CLEO (met back-up). Bij het starten van de game wijst het script de
    auto's naar hun slot, alleen als de tabel nog de verwachte originele banken heeft (addons/gta-audio). Het exe-bestand
    verandert niet; zonder het script heeft de game weer de originele koppeling.
Auto's die al rondrijden voor het script draait houden hun oude geluid tot ze opnieuw verschijnen.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G
from plugins import gta_names
from plugins import gta_trilogy as T

ID = "gta_audioslots"
NAME = "GTA Eigen geluid per auto"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = Path(__file__).resolve().parent / "gta_audio_sa_banks.json"
DLL = ROOT / "vendor" / "gta-audio" / "modlab_gta_audio.dll"
SCRIPT_SRC = ROOT / "addons" / "gta-audio" / "cleo" / "modlab-gta-audio.js"
CLEO_DIR = "CLEO"
DLL_NAME = "modlab_gta_audio.dll"
SCRIPT_NAME = "modlab-gta-audio[mem][dll].js"
LIST_NAME = "modlab-gta-audio.txt"
GAMES = ("sa",)


def load_data() -> dict:
    d = json.loads(DATA_FILE.read_text())
    d["models"] = {int(k): v for k, v in d["models"].items()}
    d["banks"] = {int(k): v for k, v in d["banks"].items()}
    return d


def list_text(assigned: dict, data: dict) -> str:
    """Inhoud van modlab-gta-audio.txt: per auto 'model bank_p bank_d orig_p orig_d'."""
    slots = {s[0]: s for s in data["free_slots"]}
    lines = ["# ModLab GTA audio: own engine bank per car (model new_player new_dummy original_player original_dummy)"]
    for model, slot in sorted(assigned.items(), key=lambda kv: int(kv[0])):
        m = int(model)
        s = slots.get(slot)
        if not s or m not in data["models"]:
            continue
        op, od = data["models"][m]
        lines.append(f"{m} {s[1]} {s[2]} {op} {od}")
    return "\n".join(lines) + "\n"


def register(app, C):
    root = C.DATA / "gta" / "audioslots"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    data = load_data()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def game(k):
        k = T.game_key(k)
        if k not in GAMES:
            raise HTTPException(400, "eigen geluid per auto kan alleen in San Andreas")
        return k

    def state_file(k):
        return root / f"{k}.json"

    def assigned(k) -> dict:
        try:
            d = json.loads(state_file(k).read_text())
            return {str(m): s for m, s in d.get("assigned", {}).items()}
        except (OSError, ValueError):
            return {}

    def save(k, a):
        tmp = state_file(k).with_suffix(".part")
        tmp.write_text(json.dumps({"assigned": a}, indent=1))
        tmp.replace(state_file(k))

    def names(k, f, g):
        """{model-id: modelnaam} uit vehicles.ide (via het modmenu), leeg als dat niet lukt."""
        menu = getattr(C, "gta_menu", None)
        if not menu or not getattr(menu, "ide_info", None):
            return {}
        try:
            return {int(i): n for i, n, *_ in menu.ide_info(f, g, k).get("cars", [])}
        except Exception:   # noqa: BLE001 - namen zijn alleen ter info
            return {}

    def files_state(f, g):
        win = g.get("win64")
        out = {"script": False, "dll": False, "list": False, "cleo": False}
        if not win:
            return out
        menu = getattr(C, "gta_menu", None)
        if menu:
            try:
                st = menu.win_state(f, g)["cleo"]
                out["cleo"] = bool(st.get("asi") and st.get("dylib"))
            except Exception:   # noqa: BLE001
                pass
        cleo = f.find(G.join(win, CLEO_DIR))
        if cleo:
            inner = {e.name.lower() for e in f.listdir(cleo)}
            out.update(script=SCRIPT_NAME.lower() in inner, dll=DLL_NAME.lower() in inner, list=LIST_NAME.lower() in inner)
        return out

    def bank_name(i):
        return "GENRL/" + data["banks"].get(i, f"#{i}")

    def overview(k):
        a = api()
        f = a.fs()
        g = a.game(k, f)
        nm = names(k, f, g)
        asg = assigned(k)
        share = {}
        for m, (p, _d) in data["models"].items():
            share.setdefault(p, []).append(m)
        readable = {}
        aud = getattr(C, "gta_audio", None)
        slots = []
        for name, p, d in data["free_slots"]:
            n = 0
            if aud:
                try:
                    n = sum(1 for it in aud.bank_sounds(k, bank_name(p)) if it["readable"])
                except HTTPException:
                    n = 0
            readable[name] = n
            used = [int(m) for m, s in asg.items() if s == name]
            slots.append({"name": name, "bank_p": bank_name(p), "bank_d": bank_name(d), "sounds": n,
                          "car": used[0] if used else None, "car_name": gta_names.name(k, nm[used[0]]) if used and nm.get(used[0]) else ""})
        cars = []
        for m, (p, d) in sorted(data["models"].items()):
            cars.append({"model": m, "name": nm.get(m, ""), "label": gta_names.name(k, nm[m]) if nm.get(m) else "",
                         "bank_p": bank_name(p), "bank_d": bank_name(d),
                         "shared_with": [x for x in share.get(p, []) if x != m], "slot": asg.get(str(m))})
        return {"game": g["name"], "cars": cars, "slots": slots, "assigned": asg, "files": files_state(f, g),
                "running": a.running(f, g)}

    def original_bank(k, bank):
        """The bank that the car with this slot has in the original game (same side, _P or _D), or None."""
        if k not in GAMES:
            return None
        for name, *pair in data["free_slots"]:
            for side, i in enumerate(pair):
                if bank_name(i) == bank:
                    model = next((int(m) for m, s in assigned(k).items() if s == name), None)
                    return bank_name(data["models"][model][side]) if model in data["models"] else None
        return None

    C.gta_audioslots = type("GtaAudioSlotsApi", (), {"original_bank": staticmethod(original_bank)})()

    @app.get("/api/gta/audioslots/{k}")
    def get_overview(k: str):
        return overview(game(k))

    @app.post("/api/gta/audioslots/{k}/assign")
    def assign(k: str, body: dict):
        """Geef een auto een eigen slot (het eerste vrije met leesbare geluiden, of het gekozen slot)."""
        k = game(k)
        try:
            m = int(body.get("model"))
        except (TypeError, ValueError):
            raise HTTPException(400, "model moet een model-ID zijn (400-631)") from None
        if m not in data["models"]:
            raise HTTPException(404, f"model {m} heeft geen motorgeluid in San Andreas")
        ov = overview(k)
        with lock:
            asg = assigned(k)
            if str(m) in asg:
                return {"model": m, "slot": asg[str(m)], "overview": ov}
            want = str(body.get("slot") or "")
            eng = getattr(C, "gta_engine", None)
            silent = eng.silent_slot() if eng else None         # the bank that the engine synth made silent
            free = [s for s in ov["slots"] if s["car"] is None and s["sounds"] > 0 and s["name"] != silent]
            if want:
                free = [s for s in free if s["name"] == want]
                if not free:
                    raise HTTPException(409, f"slot {want} is niet vrij of heeft geen leesbare geluiden")
            if not free:
                raise HTTPException(409, "geen vrij slot meer: geef eerst een andere auto zijn gedeelde bank terug")
            asg[str(m)] = free[0]["name"]
            save(k, asg)
        return {"model": m, "slot": free[0]["name"], "overview": overview(k)}

    @app.post("/api/gta/audioslots/{k}/release")
    def release(k: str, body: dict):
        k = game(k)
        with lock:
            asg = assigned(k)
            asg.pop(str(body.get("model")), None)
            save(k, asg)
        return overview(k)

    @app.post("/api/gta/audioslots/{k}/install")
    def install(k: str, body: dict):
        """Script, DLL en lijst in de CLEO-map zetten (of weghalen als geen enkele auto een slot heeft). dry_run standaard."""
        k = game(k)
        if not DLL.is_file() or not SCRIPT_SRC.is_file():
            raise HTTPException(500, "modlab_gta_audio.dll of het CLEO-script ontbreekt op de server (addons/gta-audio)")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        asg = assigned(k)
        text = list_text(asg, data)
        fs = files_state(f, g)
        remove = not asg
        plan = {"dry_run": True, "cars": len(asg), "remove": remove, "files": fs, "list": text,
                "warnings": [] if fs["cleo"] else [{
                    "nl": "CLEO Redux (met de Dylib-plugin) ontbreekt: installeer het bij Benodigdheden, anders doet het "
                          "script niets.",
                    "en": "CLEO Redux (with the Dylib plugin) is missing: install it under Prerequisites, otherwise the "
                          "script does nothing."}]}
        if body.get("dry_run", True):
            return plan
        a.refuse_if_running(f, g)
        cleo = f.find(G.join(g["win64"], CLEO_DIR)) or G.join(g["win64"], CLEO_DIR)
        rt = a.root(f)
        rel = lambda name: G.join(cleo, name)[len(rt):].lstrip("/") if rt else G.join(cleo, name)   # noqa: E731
        with lock:
            man = a.backup([rel(n) for n in (SCRIPT_NAME, DLL_NAME, LIST_NAME)],
                           (f"Eigen geluid per auto verwijderen ({g['name']})" if remove
                            else f"Eigen geluid per auto installeren ({g['name']})"))
            if remove:
                for n in (SCRIPT_NAME, DLL_NAME, LIST_NAME):
                    real = f.find(G.join(cleo, n))
                    if real:
                        f.remove(real)
            else:
                for n, blob in ((DLL_NAME, DLL.read_bytes()), (SCRIPT_NAME, SCRIPT_SRC.read_bytes()),
                                (LIST_NAME, text.encode())):
                    target = G.join(cleo, n)
                    with G.open_write(f, target) as out:
                        out.write(blob)
                    if f.size(target) != len(blob):
                        raise HTTPException(502, f"controle mislukt: {target}")
        return dict(plan, dry_run=False, backup=man["id"], files=files_state(f, g))
