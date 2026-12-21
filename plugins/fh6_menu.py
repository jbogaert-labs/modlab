"""Plugin: FH6 Menu, eigen modmenu in Forza Horizon 6 als ReShade-add-on. ALLEEN VOOR OFFLINE SPELEN.

Het menu is een ReShade-add-on (addons/fh6-menu, gebouwd als vendor/fh6-menu/modlab_fh6_menu.addon64; CI:
.github/workflows/addons.yml). ReShade met add-on-ondersteuning moet al in de game staan (dxgi.dll naast
forzahorizon6.exe, of de map die bij 'ReShade in-game testen' is ingesteld). F2 (instelbaar) opent het menu met:
  - Live: telemetrie die ModLab via Data Out ontvangt (/api/tele/live?raw=1);
  - Zoeker: vindt zelf positie, RPM en snelheid in het geheugen door te vergelijken met die telemetrie, test de
    positie (auto even omhoog) en zoekt een pointerketen vanaf forzahorizon6.exe; plus een eigen zoekopdracht;
  - Teleport en Waarden (lezen, schrijven, bevriezen) met wat gevonden is.
  - ModLab-telemetrie: stuurt de game geen Data Out, dan bouwt het menu die pakketten zelf uit de gevonden adressen.
  - Geluid opnemen: modlab-audio/rec_*.wav + .csv (telemetrie op dezelfde klok); /api/fh6/menu/recordings leest ze en
    analyseert ze per toerental/snelheid voor audiomods (plugins/fh6audio/ingame_rec.py).
Bewust NIET in het menu: credits, wheelspins, skillpunten, auto's/garage (synchroniseren naar je account) en alles
wat anti-cheat of anti-debug omzeilt.

Installeren vraagt een bevestiging van de banwaarschuwing (ack). ModLab schrijft de add-on en modlab-fh6-menu.txt
(taal, toets, ModLab-adres, ack). Het menu schrijft zelf modlab-fh6-menu-found.txt (pointerketens per gameversie en
opgeslagen locaties); ModLab leest dat terug en bewaart een kopie in data/fh6menu/, zodat verwijderen of een nieuwe
installatie niets kwijtraakt.

De gewone ReShade laadt geen eigen add-ons ("this build of ReShade has only limited add-on functionality" in
ReShade.log). De status leest daarom ReShade.log, en /api/fh6/menu/reshade zet ReShade 6.8.0 "with full add-on support"
(officieel, reshade.me; dezelfde download als GTA Benodigdheden) als dxgi.dll in de map van het menu. De huidige
dxgi.dll gaat eerst naar data/fh6menu/reshade-backup/ op de server; {"restore": true} zet hem terug.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

from fastapi import HTTPException, Request

from plugins import fh6_gamefiles as G
from plugins import gta_prereq as P

ID = "fh6_menu"
NAME = "FH6 Menu"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "fh6-menu" / "modlab_fh6_menu.addon64"
VIGEM_SYS = "Windows/System32/drivers/ViGEmBus.sys"
VIGEM_URL = "https://github.com/nefarius/ViGEmBus/releases/download/v1.22.0/ViGEmBus_1.22.0_x64_x86_arm64.exe"
ADDON_NAME = "modlab_fh6_menu.addon64"
DATA_NAME = "modlab-fh6-menu.txt"
FOUND_NAME = "modlab-fh6-menu-found.txt"
VERSION = "1.0.0"
KEYS = {"F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78,
        "F10": 0x79, "F11": 0x7A}
URL_RE = re.compile(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?")
KINDS = {"pos", "rpm", "speed", "float", "int", "cam"}

WARNING = {
    "nl": "Alleen offline gebruiken. Playground Games bant voor geheugenaanpassingen (anti-cheatgolven sinds "
          "december 2026). Speel je online (Horizon Life, veilinghuis, races), verwijder of schakel het menu dan eerst "
          "uit. Geheugen aanpassen kan de game laten crashen. Credits, auto's en garage zitten bewust niet in het menu.",
    "en": "Offline use only. Playground Games bans for memory changes (anti-cheat waves since December 2026). If you "
          "play online (Horizon Life, auction house, races), remove or disable the menu first. Changing memory can "
          "crash the game. Credits, cars and garage are deliberately not in the menu.",
}


RESHADE = P.ITEMS["reshade"]
RESHADE_NEEDED = {
    "nl": "De ReShade in FH6 is de gewone versie: die laadt geen eigen add-ons, dus het menu verschijnt niet. Installeer "
          "eerst ReShade with full add-on support (knop hieronder).",
    "en": "The ReShade in FH6 is the standard build: it does not load custom add-ons, so the menu does not appear. "
          "Install ReShade with full add-on support first (button below).",
}


def clean(s, n=300):
    return re.sub(r"[\t\r\n]+", " ", str(s or "")).strip()[:n]


def telemetry_port():
    """UDP-poort waarop ModLab Data Out ontvangt (zelfde instelling als FH6 Handling)."""
    try:
        port = int(os.environ.get("MODLAB_TELEMETRY_PORT", "5685") or 0)
    except ValueError:
        port = 5685
    return port if 0 < port < 65536 else 0


def build_data(lang, key, url, ack, dataout=True):
    """Inhoud van modlab-fh6-menu.txt. dataout: het menu stuurt zelf telemetrie (Data Out-formaat) naar ModLab."""
    port = telemetry_port()
    out = [f"# ModLab FH6 menu settings ({time.strftime('%Y-%m-%d %H:%M')})",
           f"version\t{VERSION}", f"lang\t{'en' if lang == 'en' else 'nl'}", f"key\t{int(key)}",
           f"url\t{clean(url, 200)}", f"ack\t{1 if ack else 0}",
           f"dataout\t{1 if dataout and port else 0}", f"dataout_port\t{port or 5685}"]
    return ("\n".join(out) + "\n").encode("utf-8")


def parse_found(text):
    """modlab-fh6-menu-found.txt -> {exe, versions: {exe-id: [{name, kind, chain}]}, locations: [...]}."""
    out = {"exe": None, "versions": {}, "locations": []}
    for line in (text or "").splitlines():
        t = line.rstrip("\r").split("\t")
        if not t or not t[0] or t[0].startswith("#"):
            continue
        if t[0] == "exe" and len(t) >= 2:
            out["exe"] = t[1]
        elif t[0] == "addr" and len(t) >= 6 and t[3] in KINDS:
            offs = [o for o in t[5].split(",") if o]
            chain = f"forzahorizon6.exe+{t[4]}" + "".join(f" > +{o}" for o in offs)
            out["versions"].setdefault(t[1], []).append({"name": t[2], "kind": t[3], "chain": chain})
        elif t[0] == "loc" and len(t) >= 5:
            try:
                out["locations"].append({"name": t[1], "x": float(t[2]), "y": float(t[3]), "z": float(t[4])})
            except ValueError:
                continue
    return out


def register(app, C):
    base = C.DATA / "fh6menu"
    base.mkdir(parents=True, exist_ok=True)
    CFG = base / "menu.json"
    ARCHIVE = base / FOUND_NAME
    lock = threading.Lock()

    def load(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def cfg():
        c = load(CFG, {})
        c.setdefault("lang", "nl")
        c.setdefault("key", "F2")
        c.setdefault("url", "")
        return c

    def save_cfg(c):
        tmp = CFG.with_suffix(".part")
        tmp.write_text(json.dumps(c, indent=1))
        tmp.replace(CFG)

    def game():
        if not getattr(C, "game_fs", None):
            raise HTTPException(503, "game-bron niet beschikbaar (stel eerst de bron in bij FH6 Audio)")
        return C.game_fs()

    def target_dir(f):
        """Map van ReShade: de map uit 'ReShade in-game testen', anders die van forzahorizon6.exe."""
        rcfg = load(C.DATA / "reshade" / "game.json", {})
        d = "/".join(p for p in re.split(r"[\\/]+", rcfg.get("dir", "") or "") if p and p not in (".", ".."))
        if d and f.find(d) is not None:
            return f.find(d)
        exe = f.find(G.GAME_EXE)
        return exe.rsplit("/", 1)[0] if exe and "/" in exe else ""

    def state(f):
        d = target_dir(f)
        try:
            names = {e.name.lower(): e.name for e in f.listdir(d)}
        except Exception:
            names = {}
        on, off = names.get(ADDON_NAME), names.get(ADDON_NAME + ".off")
        return {"dir": d or "/", "reshade": "dxgi.dll" in names or "reshade.ini" in names,
                "reshade_build": reshade_build(f, d, names),
                "installed": bool(on or off), "enabled": bool(on), "file": on or off,
                "data": DATA_NAME in names, "found": names.get(FOUND_NAME)}

    def reshade_build(f, d, names):
        """'absent', 'full' (door ModLab gezet of het log laadde add-ons), 'limited' (gewone ReShade) of 'unknown'."""
        dxgi = names.get("dxgi.dll")
        if not dxgi:
            return "absent"
        rec = cfg().get("reshade") or {}
        try:
            if rec.get("size") and f.size(G.join(d, dxgi)) == rec["size"]:
                return "full"   # door ModLab gezet; het log kan nog van vóór de wissel zijn
        except Exception:       # bv. in gebruik door de draaiende game
            pass
        log = None
        if "reshade.log" in names:
            try:
                log = f.read_bytes(G.join(d, names["reshade.log"]))[-400000:].decode("utf-8", "replace")
            except Exception:
                log = None
        return P.reshade_build(log) or "unknown"

    def default_url(request: Request):
        return str(request.base_url).rstrip("/")

    def write(f, rel, data):
        with G.open_write(f, rel) as out:
            out.write(data)
        if f.size(rel) != len(data):
            raise HTTPException(502, f"controle mislukt: {rel}")

    def read_found(f, st):
        """Leest het bestand van het menu en bewaart een kopie; valt terug op de kopie."""
        text = None
        if st.get("found"):
            try:
                raw = f.read_bytes(G.join(st["dir"].strip("/"), st["found"]))
                text = raw.decode("utf-8", "replace")
                ARCHIVE.write_text(text)
            except Exception:
                text = None
        source = "game"
        if text is None and ARCHIVE.is_file():
            text, source = ARCHIVE.read_text(), "archief"
        return (parse_found(text), source) if text is not None else (None, None)

    # ---------------------------------------------------------------- geluidsopnames van het menu
    REC_DIR = "modlab-audio"
    REC_RE = re.compile(r"rec_\d{8}_\d{6}")
    REC_MAX = 400 * 1024 * 1024        # ~35 min stereo 48 kHz 16 bit; het menu stopt zelf na 10 min
    RECS = base / "recordings"

    def rec_name(name):
        name = str(name or "").removesuffix(".wav")
        if not REC_RE.fullmatch(name):
            raise HTTPException(400, {"nl": "ongeldige opname", "en": "invalid recording"})
        return name

    def rec_report(f, name):
        """Analyse (gecachet in data/fh6menu/recordings/<naam>.json)."""
        from plugins.fh6audio import ingame_rec
        RECS.mkdir(parents=True, exist_ok=True)
        cached = RECS / f"{name}.json"
        if cached.is_file():
            return json.loads(cached.read_text())
        d = G.join(target_dir(f), REC_DIR)
        wav, csvp = G.join(d, f"{name}.wav"), G.join(d, f"{name}.csv")
        if f.find(wav) is None or f.find(csvp) is None:
            raise HTTPException(404, {"nl": "opname niet gevonden", "en": "recording not found"})
        if (f.size(wav) or 0) > REC_MAX:
            raise HTTPException(413, {"nl": "opname te groot", "en": "recording too large"})
        rep = ingame_rec.analyze(f.read_bytes(wav), f.read_bytes(csvp).decode("utf-8", "replace"))
        rep["name"] = name
        if rep.get("ok"):
            cached.write_text(json.dumps(rep))
        return rep

    @app.get("/api/fh6/menu/recordings")
    def recordings():
        f = game()
        try:
            ents = f.listdir(G.join(target_dir(f), REC_DIR))
        except Exception:
            ents = []
        names = {e.name for e in ents}
        out = []
        for e in ents:
            n = e.name.removesuffix(".wav")
            if e.name.endswith(".wav") and REC_RE.fullmatch(n):
                out.append({"name": n, "csv": f"{n}.csv" in names, "analyzed": (RECS / f"{n}.json").is_file()})
        return {"dir": REC_DIR, "recordings": sorted(out, key=lambda r: r["name"], reverse=True)}

    @app.post("/api/fh6/menu/recordings/analyze")
    def recordings_analyze(body: dict):
        """{"name": "rec_..."} -> analyse; met "ref": "rec_..." ook de vergelijking (ref = bv. origineel geluid)."""
        from plugins.fh6audio import ingame_rec
        f = game()
        rep = rec_report(f, rec_name(body.get("name")))
        out = {"report": rep}
        if body.get("ref") and rep.get("ok"):
            ref = rec_report(f, rec_name(body.get("ref")))
            out["ref"] = ref
            out["compare"] = ingame_rec.compare(ref, rep) if ref.get("ok") else None
        return out

    def vigembus():
        """ViGEmBus-driver op de game-pc (virtuele controller waarmee het menu de drone laat stijgen).
        True/False, of None als de share niet de systeemschijf is of niet leesbaar."""
        share = getattr(C, "share_fs", None)
        if not share:
            return None
        try:
            f = share()
            if not f.find("Windows/System32/drivers"):
                return None
            return bool(f.find(VIGEM_SYS))
        except Exception:
            return None

    @app.get("/api/fh6/menu/status")
    def status(request: Request):
        c = cfg()
        out = {"config": c, "default_url": default_url(request), "keys": list(KEYS), "version": VERSION,
               "addon": ADDON.is_file(), "vigem_url": VIGEM_URL, "warning": WARNING, "game": None, "found": None, "error": None}
        if ADDON.is_file():
            out["addon_sha256"] = hashlib.sha256(ADDON.read_bytes()).hexdigest()
        try:
            f = game()
            st = state(f)
            out["game"] = {**st, "running": G.game_running(f), "vigembus": vigembus()}
            found, src = read_found(f, st)
            out["found"] = found and {**found, "source": src}
        except HTTPException as e:
            out["error"] = e.detail
            if ARCHIVE.is_file():
                out["found"] = {**parse_found(ARCHIVE.read_text()), "source": "archief"}
        return out

    @app.post("/api/fh6/menu/config")
    def set_cfg(body: dict):
        c = cfg()
        if "lang" in body:
            c["lang"] = "en" if body["lang"] == "en" else "nl"
        if "key" in body:
            if body["key"] not in KEYS:
                raise HTTPException(400, "toets moet F1 t/m F11 zijn")
            c["key"] = body["key"]
        if "url" in body:
            u = str(body["url"] or "").strip().rstrip("/")
            if u and not URL_RE.fullmatch(u):
                raise HTTPException(400, "ModLab-adres moet beginnen met http:// of https://")
            c["url"] = u
        save_cfg(c)
        return c

    @app.post("/api/fh6/menu/install")
    def install(body: dict, request: Request):
        """ack (verplicht true), dry_run (standaard true). Schrijft add-on + instellingen naast ReShade."""
        f = game()
        st = state(f)
        c = cfg()
        url = c["url"] or default_url(request)
        warnings = []
        if not st["reshade"]:
            warnings.append({"nl": "ReShade (dxgi.dll/ReShade.ini) niet gevonden in deze map: het menu werkt alleen met "
                                   "ReShade met add-on-ondersteuning. Stel de map in bij 'ReShade in-game testen'.",
                             "en": "ReShade (dxgi.dll/ReShade.ini) not found in this folder: the menu only works with "
                                   "ReShade with add-on support. Set the folder in 'ReShade in-game testing'."})
        elif st["reshade_build"] == "limited":
            warnings.append(RESHADE_NEEDED)
        if re.search(r"//(localhost|127\.)", url):
            warnings.append({"nl": f"ModLab-adres {url} werkt niet vanaf de game-pc: vul het LAN-adres van ModLab in.",
                             "en": f"ModLab address {url} does not work from the game PC: enter ModLab's LAN address."})
        plan = {"dir": st["dir"], "state": st, "url": url, "warnings": warnings, "running": G.game_running(f),
                "files": [ADDON_NAME, DATA_NAME]}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan, "warning": WARNING}
        if body.get("ack") is not True:
            raise HTTPException(400, {"nl": "bevestig eerst de waarschuwing (alleen offline)",
                                      "en": "confirm the warning first (offline only)"})
        if not ADDON.is_file():
            raise HTTPException(500, "de add-on ontbreekt op de server: download het CI-artefact of bouw de add-on met build.sh")
        with lock:
            G.refuse_if_running(f)
            d = st["dir"].strip("/")
            if st["file"] and st["file"].endswith(".off"):
                f.remove(G.join(d, st["file"]))
            write(f, G.join(d, ADDON_NAME), ADDON.read_bytes())
            write(f, G.join(d, DATA_NAME), build_data(c["lang"], KEYS[c["key"]], url, True))
            # een eerder bewaard found-bestand terugzetten als het in de game ontbreekt
            if not st["found"] and ARCHIVE.is_file():
                write(f, G.join(d, FOUND_NAME), ARCHIVE.read_bytes())
        return {"dry_run": False, **plan, "state": state(f)}

    RS_BACKUP = base / "reshade-backup"
    RS_CACHE = (C.DATA / "gta" / "downloads", base / "downloads")

    def reshade_setup():
        """De setup-exe van ReShade with full add-on support: uit de cache (ook die van GTA Benodigdheden), anders
        downloaden van reshade.me."""
        for d in RS_CACHE:
            p = d / RESHADE["file"]
            if p.is_file():
                return p.read_bytes()
        fetch = getattr(C, "gta_prereq_fetch", None) or getattr(C, "fh6_menu_fetch", None)
        if not fetch:
            raise HTTPException(503, "downloaden is niet beschikbaar (GTA Benodigdheden niet geladen)")
        blob = fetch(RESHADE["url"])
        RS_CACHE[1].mkdir(parents=True, exist_ok=True)
        (RS_CACHE[1] / RESHADE["file"]).write_bytes(blob)
        return blob

    @app.post("/api/fh6/menu/reshade")
    def reshade(body: dict):
        """ReShade with full add-on support als dxgi.dll in de map van het menu zetten.
        dry_run (standaard true) = alleen het plan; restore = de bewaarde dxgi.dll terugzetten."""
        f = game()
        st = state(f)
        d = st["dir"].strip("/")
        info = {x: RESHADE[x] for x in ("name", "url", "file", "size", "license")}
        backups = sorted(p.name for p in RS_BACKUP.glob("dxgi-*.dll")) if RS_BACKUP.is_dir() else []
        if body.get("dry_run", True):
            return {"dry_run": True, "dir": st["dir"], "reshade_build": st["reshade_build"], "source": info,
                    "backups": backups, "running": G.game_running(f)}
        with lock:
            G.refuse_if_running(f)
            dst = f.find(G.join(d, "dxgi.dll")) or G.join(d, "dxgi.dll")
            if body.get("restore"):
                if not backups:
                    raise HTTPException(404, "geen bewaarde dxgi.dll om terug te zetten")
                old = (RS_BACKUP / backups[-1]).read_bytes()
                write(f, dst, old)
                c = cfg()
                c.pop("reshade", None)
                save_cfg(c)
                return {"dry_run": False, "restored": backups[-1], "state": state(f)}
            dll = P.extract_member(reshade_setup(), RESHADE["member"])
            saved = None
            if st["reshade_build"] != "absent":
                cur = f.read_bytes(dst)
                if cur != dll:
                    RS_BACKUP.mkdir(parents=True, exist_ok=True)
                    saved = f"dxgi-{time.strftime('%Y%m%d_%H%M%S')}.dll"
                    (RS_BACKUP / saved).write_bytes(cur)
            write(f, dst, dll)
            c = cfg()
            c["reshade"] = {"size": len(dll), "sha256": hashlib.sha256(dll).hexdigest(), "at": time.time(),
                            "backup": saved}
            save_cfg(c)
        return {"dry_run": False, "source": info, "backup": saved, "state": state(f)}

    @app.post("/api/fh6/menu/toggle")
    def toggle(body: dict):
        f = game()
        st = state(f)
        if not st["installed"]:
            raise HTTPException(404, "het menu is niet geïnstalleerd")
        want = bool(body.get("enabled"))
        if want != st["enabled"]:
            G.refuse_if_running(f)
            d = st["dir"].strip("/")
            f.rename(G.join(d, st["file"]), G.join(d, ADDON_NAME if want else ADDON_NAME + ".off"))
        return state(f)

    @app.post("/api/fh6/menu/uninstall")
    def uninstall(body: dict):
        """Verwijdert add-on en instellingen; het found-bestand blijft (en staat ook in het archief)."""
        f = game()
        st = state(f)
        files = [x for x in (st["file"], DATA_NAME if st["data"] else None) if x]
        if body.get("dry_run", True) or not files:
            return {"dry_run": True, "remove": files}
        G.refuse_if_running(f)
        read_found(f, st)  # kopie bijwerken
        d = st["dir"].strip("/")
        for x in files:
            real = f.find(G.join(d, x))
            if real:
                f.remove(real)
        return {"dry_run": False, "remove": files, "state": state(f)}
