"""Subplugin GTA Trilogy: geluidspakket voor San Andreas DE. Deel 1: de inventaris (alleen lezen).

Welke geluiden zitten er in de game, per groep (motoren, wapens, botsingen, ...) en per bank, hoe lang zijn ze, op welke
samplerate, herhaalt de game ze, en wat is er al vervangen in GTA Geluid?

  - De lijst met namen en groottes komt uit de pak-index (pak_index, bewaard in index.json) en is er meteen.
  - Niet elk bestand is een geluid: Bank_<naam> en PAK_<naam> zijn lijsten, en S_001 naast S_001_Start/S_001_Loop is een
    cue die die twee na elkaar speelt. Die worden apart geteld (split_files) en nooit gelezen.
  - Samplerate, kanalen, lengte en loop staan in de bestanden zelf. De game heeft er ruim 60.000, vooral stemmen, dus het
    lezen start per groep. Een achtergrondtaak leest ze één voor één uit de basis-pak (één keer geopend, op volgorde
    van plek in de pak) en bewaart het resultaat in
    <data>/gta/soundpack/<game>/scan.json, ook als de taak gestopt wordt: een volgende keer gaat hij verder. Na een
    game-update (andere grootte van de basis-pak) begint hij opnieuw.
  - Er wordt nooit iets naar de game geschreven.

Groepen: de banknamen zijn die van het originele spel, dus de groep volgt uit de naam. Welke missiebanken stemmen
bevatten is afgeleid: alleen de banken in SCRIPT_FX gelden als effecten, elke andere SCRIPT-bank als stem. Stemmen en
radio blijven origineel. Klanknummers krijgen een naam uit gta_sa_sounds.json; dat is een verwachting (zie sound_names).
"""
from __future__ import annotations

import json
import re
import struct
import threading
import time
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import Response

from plugins import gta_audio as A
from plugins import gta_audioslots
from plugins import gta_names
from plugins import gta_trilogy as T
from plugins import i18n_server as L
from plugins import oodle
from plugins import ue4pak
from plugins import ue4pkg

ID = "gta_soundpack"
NAME = "GTA Geluidspakket"
SCRIPT = ""
OPS = []

GAMES = ("sa",)
SCAN_VERSION = 1
SAVE_EVERY = 15.0           # seconden tussen tussentijds bewaren
MAX_LOST = 25               # zoveel leesfouten van de share na elkaar = verbinding weg, taak stopt
NAMES_FILE = Path(__file__).resolve().parent / "gta_sa_sounds.json"
RADIO_RE = re.compile(r"^Gameface/Content/SanAndreas/Audio/(?!SFX/).+\.uexp$", re.I)
LIST_RE = re.compile(r"^(?:Bank|PAK)_", re.I)
SOUND_RE = re.compile(r"^S_(\d+)(?:_(.+))?$", re.I)

# (sleutel, Nederlands, Engels, te vernieuwen)
GROUPS = (
    ("engines", "Motoren", "Engines", True),
    ("weapons", "Wapens", "Weapons", True),
    ("collisions", "Botsingen", "Collisions", True),
    ("impacts", "Inslagen en explosies", "Impacts and explosions", True),
    ("vehicle", "Claxons, sirenes, banden en deuren", "Horns, sirens, tyres and doors", True),
    ("feet", "Voetstappen", "Footsteps", True),
    ("weather", "Weer en water", "Weather and water", True),
    ("transport", "Boten, vliegtuigen en treinen", "Boats, aircraft and trains", True),
    ("interface", "Menu en meldingen", "Menu and notifications", True),
    ("missions", "Missies en minigames", "Missions and minigames", True),
    ("voices", "Stemmen", "Voices", False),
    ("radio", "Radio en andere streams", "Radio and other streams", False),
    ("unknown", "Onbekend", "Unknown", True),
)
RENEWABLE = {g[0]: g[3] for g in GROUPS}

GENRL = {
    "weapons": "WEAPONS CHAINSAW_P",
    "collisions": "COLLISIONS",
    "impacts": "BULLET_HITS BULLET_PASS_1 BULLET_PASS_2 BULLET_PASS_3 BULLET_PASS_4 EXPLOSIONS",
    "vehicle": "HORN VEHICLE_GEN DOORS BICYCLE_D BICYCLE_P SKATEBOARD_P CRANE_P",
    "weather": "RAIN SWIMMING",
    "transport": "AIPROP APACHE APACHE_D BOAT_CRUISER_D BOAT_INBOARD_D BOAT_INBOARD_P BOAT_SPEEDBOAT_D BOAT_V12_D FASTPROP "
                 "FASTPROP_D HOVERCRAFT_D HOVERCRAFT_P MAVERICK R22 RC_HELI_D RC_HELI_P RC_PLANE_D RC_PLANE_P SINGLEPROP "
                 "TRAIN_D TRAIN_P TRAM_D TWINPROP TWINPROP_D",
    "interface": "FRONTEND_GAME FRONTEND_MENU LOADING",
    "missions": "HAIRCUT_V1 HAIRCUT_V2",
}
GENRL_GROUP = {bank: group for group, banks in GENRL.items() for bank in banks.split()}
# banken van missies en minigames met effecten; de andere SCRIPT-banken zijn (voor zover bekend) gesprekken
SCRIPT_FX = set("""
AIR_HORN ARCHITECTURAL_ESPIONAGE ARE_YOU_GOING_TO_SAN_FIERO BACK_TO_SCHOOL BANDIT BARBERS BASKETBALL BEE BIKE_COURIER
BLACK_PROJECT BOAT_SCHOOL BREAKING_THE_BANK BURNING_DESIRE CARGO_PLANE CAT2_BANK DAM_AND_BLAST DA_NANG DECONSTRUCTION
DON_PEYOTE DUALITY END_OF_THE_LINE EXPLOSIVE_SITUATION FREEFALL GATE GOGO GREY_IMPORTS GYM HIJACK HOME_INVASION
HOUSE_PARTY KEYCARD_TO_HER_HEART KEYPAD LOS_SEPULCROS LURE MADD_DOG MAD_DOGGS_RHYMES MANAGEMENT_ISSUES MEAT_BUSINESS
MECHANIC MOUNTAIN_CLOUD_BOY OTB POOL POOL_MINIGAME PUNCTURE_WOUNDS RESTAURANT REUNITING_THE_FAMILIES ROB_GAS_STATION
ROULETTE SHOOTING_RANGE STADIUM_CHEERS STINGER TATTOO TEMPEST THE_JAR_OF_GREEN_GOO UNCLE_SAM UP_UP_AND_AWAY VALET VENDING
VERTICAL_BIRD VIDEO_POKER ZEROING_IN
""".split())


def group_of(bank: str) -> str:
    """Groep van een bank ('GENRL/PORSCHE_P' -> 'engines')."""
    pack, _, name = bank.upper().partition("/")
    if pack == "FEET":
        return "feet"
    if pack.startswith(("SPC_", "PAIN")):
        return "voices"
    if pack == "SCRIPT" and name:
        return "missions" if name in SCRIPT_FX else "voices"
    if pack == "GENRL":
        if name in GENRL_GROUP:
            return GENRL_GROUP[name]
        if A.ENGINE_SA.match(bank + "/"):
            return "engines"
    return "unknown"


def split_files(items: list) -> tuple:
    """(geluiden, cues, lijsten) uit de bestanden van de pak-index, alleen op naam."""
    have = {(x["group"] + "/" + x["name"]).lower() for x in items}
    sounds, cues, lists = [], [], []
    for x in items:
        key = (x["group"] + "/" + x["name"]).lower()
        if LIST_RE.match(x["name"]):
            lists.append(x)
        elif key + "_start" in have or key + "_loop" in have:
            cues.append(x)
        else:
            sounds.append(x)
    return sounds, cues, lists


def load_names() -> dict:
    return json.loads(NAMES_FILE.read_text(encoding="utf-8"))["banks"]


def sound_names(bank: str, names: list, table: dict) -> dict:
    """{'S_000': '9mm1shot l'} voor de geluiden van een bank. De nummering kan bij 0 of 1 beginnen; past de bank niet bij
    de lijst van het originele spel (meer of minder nummers), dan liever geen namen dan verkeerde."""
    known = table.get(bank.upper())
    nums = {n: int(m.group(1)) for n in names if (m := SOUND_RE.match(n))}
    if not known or not nums:
        return {}
    first = min(nums.values())
    if first not in (0, 1) or max(nums.values()) - first + 1 != len(known):
        return {}
    return {n: known[i - first] for n, i in nums.items()}


def read_sound(pak: ue4pak.Pak, path: str) -> dict:
    """Gegevens van één geluid uit de pak. {'state': 'ok', rate, channels, duration, loop} of 'empty' (een klein bestand
    zonder geluid, zoals S_001 naast S_001_Loop) of 'error' met de reden."""
    stem = path[:-len(".uexp")]
    try:
        uexp = pak.read(path)
        if b"OggS" not in uexp:
            if (stem + ".ubulk").lower() in pak.entries:
                return {"state": "error", "why": "het geluid staat in een apart .ubulk-bestand: niet ondersteund"}
            return {"state": "empty"}
        w = A.parse_wave(uexp)
    except (ue4pak.PakError, A.WaveError, struct.error, IndexError, ValueError) as e:
        return {"state": "error", "why": str(e)[:300] or type(e).__name__}
    out = {"state": "ok", "rate": w["rate"], "channels": w["channels"], "duration": round(w["duration"], 3), "loop": None}
    try:
        out["loop"] = A.is_looping(pak.read(stem + ".uasset"), uexp)
    except (ue4pak.PakError, ue4pkg.PackageError, struct.error, IndexError, KeyError, ValueError):
        pass                    # of de game het herhaalt blijft dan onbekend
    return out


def bank_summary(items: list, cues: int, scan: dict, replaced: dict) -> dict:
    """Samenvatting van één bank uit de geluiden (index, zonder cues) en wat de inventaris erover weet."""
    got = [scan[x["path"]] for x in items if x["path"] in scan]
    ok = [g for g in got if g["state"] == "ok"]
    return {"sounds": len(items), "cues": cues, "bytes": sum(x["size"] for x in items), "scanned": len(got),
            "readable": sum(1 for x in items if x["readable"]),
            "errors": sum(1 for g in got if g["state"] == "error"), "empty": sum(1 for g in got if g["state"] == "empty"),
            "rates": sorted({g["rate"] for g in ok}), "channels": sorted({g["channels"] for g in ok}),
            "seconds": round(sum(g["duration"] for g in ok), 2),
            "shortest": min((g["duration"] for g in ok), default=None),
            "longest": max((g["duration"] for g in ok), default=None),
            "loops": sum(1 for g in ok if g["loop"]), "loop_unknown": sum(1 for g in ok if g["loop"] is None),
            "replaced": sum(1 for x in items if x["path"] in replaced)}


def md_cell(v) -> str:
    return str(v).replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")


def to_markdown(rep: dict, lang: str) -> str:
    """Leesbaar rapport van de inventaris in de taal van de gebruiker."""
    def p(nl, en):
        return L.pick(nl, en, lang)

    def seconds(b):
        if b["longest"] is None:
            return "–"
        return f"{b['shortest']:.2f}–{b['longest']:.2f}"
    out = [f"# {p('Geluiden in', 'Sounds in')} {md_cell(rep['game'])}", "",
           p(f"{rep['total']} geluiden, waarvan {rep['scanned']} gelezen. Stemmen en radio blijven origineel.",
             f"{rep['total']} sounds, of which {rep['scanned']} were read. Voices and radio stay original."),
           p(f"Daarnaast {rep['cues']} cues en {rep['lists']} lijsten: bestanden zonder eigen geluid.",
             f"Also {rep['cues']} cues and {rep['lists']} lists: files without sound of their own."), "",
           p("| Groep | Banken | Geluiden | MB | Vervangen |", "| Group | Banks | Sounds | MB | Replaced |"),
           "|---|---:|---:|---:|---:|"]
    for g in rep["groups"]:
        n = "–" if g["sounds"] is None else g["sounds"]
        size = "–" if g["bytes"] is None else f"{g['bytes'] / 1e6:.1f}"
        keep = "" if g["renewable"] else p(" (blijft origineel)", " (stays original)")
        out.append(f"| {p(g['nl'], g['en'])}{keep} | {len(g['banks'])} | {n} | {size} | {g['replaced']} |")
    for g in rep["groups"]:
        if not g["banks"]:
            continue
        out += ["", f"## {p(g['nl'], g['en'])}", "",
                p("| Bank | Geluiden | kB | Hz | Kanalen | Lengte (s) | Loops | Vervangen | Onleesbaar | Voertuigen |",
                  "| Bank | Sounds | kB | Hz | Channels | Length (s) | Loops | Replaced | Unreadable | Vehicles |"),
                "|---|---:|---:|---|---|---|---:|---:|---:|---|"]
        for b in g["banks"]:
            cars = ", ".join(v["label"] for v in b["vehicles"])
            out.append("| " + " | ".join(md_cell(x) for x in (
                b["bank"], b["sounds"], round(b["bytes"] / 1000), ", ".join(map(str, b["rates"])) or "–",
                ", ".join(map(str, b["channels"])) or "–", seconds(b), b["loops"] if b["scanned"] else "–", b["replaced"],
                b["errors"], cars or "–")) + " |")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ plugin
def register(app, C):
    root = C.DATA / "gta" / "soundpack"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    jobs = {}                   # game -> laatste taak
    table = load_names()
    engine = gta_audioslots.load_data()

    def game(k):
        if T.game_key(k) not in GAMES:
            raise HTTPException(400, "het geluidspakket kan alleen voor San Andreas")
        return k

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def audio():
        if not getattr(C, "gta_audio", None):
            raise HTTPException(503, "GTA Geluid-plugin niet geladen")
        return C.gta_audio

    def wrap(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001 - share of pak onbereikbaar: leesbare melding
            from plugins.fh6_cars import fs_error
            raise fs_error(e) from None

    # -------------------------------------------------------------- lijst uit de pak-index
    def pak_index(k, f, g):
        """(alle bestanden onder Audio/SFX, aantal bestanden van radio en andere streams). Bewaard per versie van de game."""
        if not g.get("base_pak"):
            raise HTTPException(404, "basis-pak niet gevonden")
        size = f.size(g["base_pak"])
        cache = root / k / "index.json"
        try:
            d = json.loads(cache.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if d.get("size") != size:
            with closing(f.open(g["base_pak"])) as h:
                entries = list(ue4pak.Pak(h, size).entries.values())
            items = []
            for e in entries:
                m = A.AUDIO_RE.match(e.path)
                if m:
                    group, _, name = m.group(3).rpartition("/")
                    items.append({"path": e.path, "group": group, "name": name, "size": e.usize, "method": e.method})
            items.sort(key=lambda x: x["path"].lower())
            d = {"size": size, "radio": sum(1 for e in entries if RADIO_RE.match(e.path)), "items": items}
            cache.parent.mkdir(exist_ok=True)
            tmp = cache.with_suffix(".part")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            tmp.replace(cache)
        # of Oodle hier werkt weet GTA Geluid: vraag het aan één geluid per compressiemethode
        ok = {}
        for x in d["items"]:
            if x["method"] not in ok:
                ok[x["method"]] = next((y["readable"] for y in audio().bank_sounds(k, x["group"])
                                        if y["path"] == x["path"]), False)
            x["readable"] = ok[x["method"]]
        return d["items"], d["radio"]

    # -------------------------------------------------------------- bewaarde inventaris
    def scan_file(k):
        (root / k).mkdir(exist_ok=True)
        return root / k / "scan.json"

    def load_scan(k, size):
        """Bewaarde inventaris; leeg als hij bij een andere versie van de game hoort."""
        try:
            d = json.loads(scan_file(k).read_text(encoding="utf-8"))
            if d.get("v") == SCAN_VERSION and d.get("size") == size and isinstance(d.get("sounds"), dict):
                return d
        except (OSError, ValueError):
            pass
        return {"v": SCAN_VERSION, "size": size, "at": None, "sounds": {}}

    def save_scan(k, d):
        d["at"] = time.time()
        tmp = scan_file(k).with_suffix(".part")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        tmp.replace(scan_file(k))

    # -------------------------------------------------------------- voertuigen per bank
    def vehicles(k, f, g):
        """{bank: [{model, label, traffic, slot}]}: wie gebruikt welke motorbank, met de eigen slots uit GTA Geluid."""
        names = {}
        menu = getattr(C, "gta_menu", None)
        if menu and getattr(menu, "ide_info", None):
            try:
                names = {int(i): n for i, n, *_ in menu.ide_info(f, g, k).get("cars", [])}
            except Exception:   # noqa: BLE001 - namen zijn alleen ter info
                pass
        try:
            own = json.loads((C.DATA / "gta" / "audioslots" / f"{k}.json").read_text()).get("assigned", {})
        except (OSError, ValueError, AttributeError):
            own = {}
        slots = {s[0]: (s[1], s[2]) for s in engine["free_slots"]}
        out = {}
        for m, pair in sorted(engine["models"].items()):
            slot = slots.get(own.get(str(m)))
            label = gta_names.name(k, names[m]) if m in names else f"#{m}"
            for traffic, bank in enumerate(slot or pair):
                if bank in engine["banks"]:
                    out.setdefault("GENRL/" + engine["banks"][bank], []).append(
                        {"model": m, "label": label, "traffic": bool(traffic), "slot": bool(slot)})
        return out

    def inventory(k):
        a = api()
        f = a.fs()
        g = a.game(k, f)
        files, radio = pak_index(k, f, g)
        items, cues, lists = split_files(files)
        scan = load_scan(k, f.size(g["base_pak"]))
        replaced = audio().replaced(k)
        cars = vehicles(k, f, g)
        banks, cue_count = {}, {}
        for it in items:
            banks.setdefault(it["group"], []).append(it)
        for it in cues:
            banks.setdefault(it["group"], [])
            cue_count[it["group"]] = cue_count.get(it["group"], 0) + 1
        groups = {key: {"key": key, "nl": nl, "en": en, "renewable": ren, "banks": [], "sounds": 0, "bytes": 0, "scanned": 0,
                        "errors": 0, "replaced": 0} for key, nl, en, ren in GROUPS}
        for bank, its in sorted(banks.items(), key=lambda x: x[0].lower()):
            row = {"bank": bank, **bank_summary(its, cue_count.get(bank, 0), scan["sounds"], replaced),
                   "vehicles": cars.get(bank.upper(), [])}
            gr = groups[group_of(bank)]
            gr["banks"].append(row)
            for x in ("sounds", "bytes", "scanned", "errors", "replaced"):
                gr[x] += row[x]
        groups["radio"].update(sounds=radio, bytes=None)     # alleen geteld, staat niet in de lijst
        return {"game": g["name"], "total": len(items), "cues": len(cues), "lists": len(lists),
                "scanned": sum(x["scanned"] for x in groups.values()),
                "scanned_at": scan["at"], "groups": list(groups.values())}

    # voor het concept-pakket (gta_soundpack_draft)
    def renewable(k):
        """Geluiden die je kunt vernieuwen, met naam, groep en wat de inventaris erover weet."""
        def go():
            a = api()
            f = a.fs()
            g = a.game(k, f)
            items = [dict(x, kind=group_of(x["group"])) for x in split_files(pak_index(k, f, g)[0])[0]]
            scan, banks = load_scan(k, f.size(g["base_pak"]))["sounds"], {}
            for x in items:
                banks.setdefault(x["group"], []).append(x["name"])
            names = {b: sound_names(b, n, table) for b, n in banks.items() if b.upper() in table}
            return [dict(x, label=names.get(x["group"], {}).get(x["name"], ""), info=scan.get(x["path"]))
                    for x in items if RENEWABLE[x["kind"]]]
        return wrap(go)

    def bank_vehicles(k):
        def go():
            a = api()
            f = a.fs()
            return vehicles(k, f, a.game(k, f))
        return wrap(go)

    C.gta_soundpack = type("GtaSoundpackApi", (), {})()
    C.gta_soundpack.game = game
    C.gta_soundpack.renewable = renewable
    C.gta_soundpack.vehicles = bank_vehicles

    # -------------------------------------------------------------- achtergrondtaak
    def public(j):
        keys = ("state", "group", "done", "total", "errors", "error", "started", "finished")
        return {x: j[x] for x in keys} if j else None

    def scan_run(k, j):
        d = None
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            files = pak_index(k, f, g)[0]
            size = f.size(g["base_pak"])
            d = load_scan(k, size)
            mine = [it for it in split_files(files)[0] if group_of(it["group"]) == j["group"]]
            if j["fresh"]:
                for it in mine:
                    d["sounds"].pop(it["path"], None)
            want = [it for it in mine                                       # eerdere fouten opnieuw proberen
                    if d["sounds"].get(it["path"], {}).get("state", "error") == "error"]
            if want and not any(it["readable"] for it in want):
                why = oodle.last_error() or "Oodle-bibliotheek niet beschikbaar"
                raise HTTPException(409, f"de geluiden staan met Oodle in de pak en Oodle werkt hier niet ({why})")
            todo = [it["path"] for it in want]
            j["total"] = len(todo)
            saved, lost = time.time(), 0
            with closing(f.open(g["base_pak"])) as h:
                pak = ue4pak.Pak(h, size)
                for path in sorted(todo, key=lambda p: pak.info(p).offset):
                    if j["cancel"]:
                        break
                    try:
                        r = read_sound(pak, path)
                        lost = 0
                    except Exception as e:  # noqa: BLE001 - één geluid mag de rest niet stoppen
                        lost += 1
                        if lost >= MAX_LOST:
                            raise
                        r = {"state": "error", "why": f"{type(e).__name__}: {e}"[:300]}
                    d["sounds"][path] = r
                    j["done"] += 1
                    j["errors"] += r["state"] == "error"
                    if time.time() - saved > SAVE_EVERY:
                        save_scan(k, d)
                        saved = time.time()
            save_scan(k, d)
            j["state"] = "cancelled" if j["cancel"] else "done"
        except Exception as e:  # noqa: BLE001 - de taak mag de server niet laten vallen
            from plugins.fh6_cars import fs_error
            j["error"] = str(fs_error(e).detail)
            if d and d["sounds"]:
                save_scan(k, d)
            j["state"] = "error"
        finally:
            j["finished"] = time.time()

    # -------------------------------------------------------------- endpoints
    @app.get("/api/gta/soundpack/{k}/inventory")
    def get_inventory(k: str):
        k = game(k)
        job = public(jobs.get(k))       # vóór de inventaris: 'klaar' mag nooit bij oude gegevens staan
        return dict(wrap(lambda: inventory(k)), job=job)

    @app.get("/api/gta/soundpack/{k}/groups")
    def get_groups(k: str):
        """De groepen met losse geluiden die je kunt vernieuwen (motoren gaan per bank)."""
        game(k)
        return {"groups": [{"key": key, "nl": nl, "en": en} for key, nl, en, ren in GROUPS if ren and key != "engines"]}

    @app.get("/api/gta/soundpack/{k}/bank")
    def get_bank(k: str, bank: str):
        """De geluiden van één bank."""
        k = game(k)

        def go():
            items = audio().bank_sounds(k, bank)
            if not items:
                raise HTTPException(404, "bank niet gevonden in deze game")
            a = api()
            f = a.fs()
            g = a.game(k, f)
            scan = load_scan(k, f.size(g["base_pak"]))["sounds"]
            replaced = audio().replaced(k)
            cues = {x["path"] for x in split_files(items)[1]}
            items = [x for x in items if not LIST_RE.match(x["name"])]
            names = sound_names(bank, [x["name"] for x in items], table)
            group = group_of(bank)
            return {"bank": bank, "group": group, "renewable": RENEWABLE[group], "sounds": [
                {"path": x["path"], "name": x["name"], "label": names.get(x["name"], ""), "bytes": x["size"],
                 "readable": x["readable"], "replaced": x["path"] in replaced,
                 "info": {"state": "cue"} if x["path"] in cues else scan.get(x["path"])} for x in items]}
        return wrap(go)

    @app.post("/api/gta/soundpack/{k}/scan")
    def scan_start(k: str, body: dict):
        """Samplerate, lengte en loop van elk geluid van één groep lezen (achtergrondtaak). fresh = de hele groep opnieuw
        in plaats van alleen wat nog ontbreekt."""
        k = game(k)
        group = str(body.get("group") or "")
        if group not in RENEWABLE or group == "radio":
            raise HTTPException(400, "kies een groep geluiden om te lezen")
        with lock:
            if jobs.get(k) and jobs[k]["state"] == "running":
                raise HTTPException(409, "de inventaris loopt al")
            j = jobs[k] = {"state": "running", "done": 0, "total": 0, "errors": 0, "error": None, "cancel": False,
                           "group": group, "fresh": bool(body.get("fresh")), "started": time.time(),
                           "finished": None}
        threading.Thread(target=scan_run, args=(k, j), daemon=True).start()
        return public(j)

    @app.get("/api/gta/soundpack/{k}/scan")
    def scan_status(k: str):
        return {"job": public(jobs.get(game(k)))}

    @app.post("/api/gta/soundpack/{k}/scan/cancel")
    def scan_cancel(k: str):
        j = jobs.get(game(k))
        if not j or j["state"] != "running":
            raise HTTPException(409, "er loopt geen inventaris")
        j["cancel"] = True
        return public(j)

    @app.get("/api/gta/soundpack/{k}/report.{fmt}")
    def report(k: str, fmt: str, request: Request):
        """Rapport van de inventaris als JSON (met elk geluid, stemmen alleen per bank) of Markdown (per bank)."""
        k = game(k)
        if fmt not in ("json", "md"):
            raise HTTPException(404, "rapport kan als json of md")
        rep = wrap(lambda: inventory(k))
        if fmt == "md":
            data, mime = to_markdown(rep, L.lang_of(request)), "text/markdown; charset=utf-8"
        else:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            scan = wrap(lambda: load_scan(k, f.size(g["base_pak"])))["sounds"]
            sounds = {}
            for it in split_files(wrap(lambda: pak_index(k, f, g))[0])[0]:
                sounds.setdefault(it["group"], []).append(
                    {"name": it["name"], "path": it["path"], "bytes": it["size"],
                     **(scan.get(it["path"]) or {"state": "unread"})})
            for b in (b for g in rep["groups"] if g["renewable"] for b in g["banks"]):
                its = sounds.get(b["bank"], [])
                names = sound_names(b["bank"], [s["name"] for s in its], table)
                b["items"] = [dict(s, label=names.get(s["name"], "")) for s in its]
            data, mime = json.dumps(rep, indent=1, ensure_ascii=False), "application/json"
        return Response(data, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="modlab-gta-{k}-sounds.{fmt}"', "Cache-Control": "no-store"})
