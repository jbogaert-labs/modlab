"""Subplugin GTA Trilogy: benodigdheden automatisch installeren (na bevestiging in een popup).

  - ReShade 6.8.0 "with full add-on support" (officieel, reshade.me): de gewone ReShade laadt alleen erkende
    add-ons ("this build of ReShade has only limited add-on functionality" in ReShade.log), dus het ModLab-modmenu
    niet. ModLab downloadt de setup, haalt ReShade64.dll eruit (de setup bevat een zip) en zet die als dxgi.dll in
    Gameface/Binaries/Win64. ReShade.ini, presets en shaders blijven. Versie 6.8.0 omdat het modmenu daartegen
    gebouwd is (Dear ImGui 1.92.5). Niet bedoeld voor online games met anti-cheat.
  - Ultimate ASI Loader (ThirteenAG, MIT, GitHub): nodig voor .asi-mods. ReShade gebruikt dxgi.dll, dus de loader komt
    als version.dll (of winmm.dll / dinput8.dll).
  - CLEO Redux 1.5.1 x64 portable (cleolibrary, GitHub): scriptruntime voor de drie DE-games, nodig voor het F2-modmenu.
    ModLab zet cleo_redux64.asi en de plugins (CLEO/CLEO_PLUGINS/*.cleo, o.a. dylib64.cleo) in Gameface/Binaries/Win64.
    Werkt alleen samen met de ASI Loader.
Downloaden gebeurt alleen op verzoek (de pagina toont eerst bestandsnaam, bron en grootte). De download wordt op de
server bewaard (data/gta/downloads) met sha256; installeren maakt eerst een back-up op de game-pc.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import threading
import time
import zipfile

from fastapi import HTTPException

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins.inputs import listed

ID = "gta_prereq"
NAME = "GTA Benodigdheden"
SCRIPT = ""
OPS = []

MAX_DOWNLOAD = 60 << 20
ITEMS = {
    "reshade": {
        "name": "ReShade 6.8.0 with full add-on support",
        "url": "https://reshade.me/downloads/ReShade_Setup_6.8.0_Addon.exe",
        "file": "ReShade_Setup_6.8.0_Addon.exe", "size": 4318424, "license": "ReShade (crosire), gratis",
        "member": "ReShade64.dll", "target": "dxgi.dll",
    },
    "asi": {
        "name": "Ultimate ASI Loader v10.1.3 (x64)",
        "url": "https://github.com/ThirteenAG/Ultimate-ASI-Loader/releases/download/v10.1.3/"
               "Ultimate-ASI-Loader-NoPDB_x64.zip",
        "file": "Ultimate-ASI-Loader-NoPDB_x64.zip", "size": 958880, "license": "MIT",
        "sha256": "97b80af427e39ddcebeafdbc476493ffd64b07217be74d165eb85cb524ba11f1",
        "member": "dinput8.dll", "target": "version.dll",
    },
    "cleo": {
        "name": "CLEO Redux 1.5.1 (x64, portable)",
        "url": "https://github.com/cleolibrary/CLEO-Redux/releases/download/1.5.1/cleo_redux_1.5.1.x64.zip",
        "file": "cleo_redux_1.5.1.x64.zip", "size": 3234744, "license": "CLEO Redux EULA (gratis)",
        "sha256": "4205147c6b62a0393e4ed77f0e59cbbf52715601c5a1ec09c755b0a1320185dd",
        # meerdere bestanden: (pad in de zip, doel onder Win64); member = het bestand dat er zeker in moet zitten
        "member": "cleo_redux64.asi", "target": "cleo_redux64.asi",
        "files": [("cleo_redux64.asi", "cleo_redux64.asi")] + [
            (f"CLEO/CLEO_PLUGINS/{n}", f"CLEO/CLEO_PLUGINS/{n}") for n in (
                "dylib64.cleo", "Events64.cleo", "FxtLoader64.cleo", "IdeLoader64.cleo", "IniFiles64.cleo",
                "Input64.cleo", "TextLoader64.cleo")],
    },
}
ASI_NAMES = ("version.dll", "winmm.dll", "dinput8.dll")
LIMITED = "limited add-on functionality"


def extract_member(blob: bytes, member: str) -> bytes:
    """DLL uit een zip, of uit een setup-exe met een zip erin (zipfile vindt de centrale map aan het einde)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise HTTPException(502, f"download bevat geen leesbare zip: {member} niet gevonden")
    for n in z.namelist():
        if n.replace("\\", "/").rsplit("/", 1)[-1].lower() == member.lower():
            data = z.read(n)
            if not data.startswith(b"MZ"):
                raise HTTPException(502, f"{member} in de download is geen Windows-dll")
            return data
    raise HTTPException(502, f"{member} niet gevonden in de download")


def extract_files(blob: bytes, files) -> dict:
    """{doel: bytes} voor elk (pad in de zip, doel). Ontbreekt een bestand, dan een fout (verkeerde download)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise HTTPException(502, "download bevat geen leesbare zip")
    names = {n.replace("\\", "/").lower(): n for n in z.namelist()}
    out = {}
    for member, target in files:
        n = names.get(member.lower())
        if not n:
            raise HTTPException(502, f"{member} niet gevonden in de download")
        out[target] = z.read(n)
    return out


def reshade_build(log_text: str | None):
    """'limited' (gewone ReShade), 'full' (laadde add-ons zonder melding), of None (onbekend)."""
    if not log_text:
        return None
    last = log_text.rfind("Initializing crosire's ReShade")
    part = log_text[last:] if last >= 0 else log_text
    if LIMITED in part:
        return "limited"
    if "Searching for add-ons" in part:
        return "full"
    return None


def register(app, C):
    base = C.DATA / "gta"
    dl = base / "downloads"
    dl.mkdir(parents=True, exist_ok=True)
    STATE = base / "prereq.json"
    lock = threading.Lock()

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def load():
        try:
            return json.loads(STATE.read_text())
        except (OSError, ValueError):
            return {}

    def save(s):
        tmp = STATE.with_suffix(".part")
        tmp.write_text(json.dumps(s, indent=1))
        tmp.replace(STATE)

    def item(key):
        if key not in ITEMS:
            raise HTTPException(400, f"onbekend onderdeel: {key}")
        return ITEMS[key]

    def downloaded(key):
        p = dl / item(key)["file"]
        return p if p.is_file() else None

    def fetch(url):
        """Download (los gezet zodat de tests hem kunnen vervangen)."""
        import requests
        with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "ModLab"}) as r:
            if r.status_code != 200:
                raise HTTPException(502, f"download mislukt: HTTP {r.status_code}")
            buf = io.BytesIO()
            for chunk in r.iter_content(1 << 16):
                buf.write(chunk)
                if buf.tell() > MAX_DOWNLOAD:
                    raise HTTPException(502, "download is groter dan verwacht")
            return buf.getvalue()

    C.gta_prereq_fetch = fetch

    def game_status(f, g, st):
        names = {e.name.lower(): e.name for e in f.listdir(g["win64"])} if g.get("win64") else {}
        log = None
        if "reshade.log" in names:
            try:
                log = f.read_bytes(G.join(g["win64"], names["reshade.log"]))[-400000:].decode("utf-8", "replace")
            except Exception:
                log = None
        inst = st.get("installed", {}).get(g["key"], {})
        dxgi = names.get("dxgi.dll")
        try:
            dxgi_size = f.size(G.join(g["win64"], dxgi)) if dxgi else None
        except Exception:   # bv. in gebruik door de draaiende game (SMB: sharing violation)
            dxgi_size = None
        rs = inst.get("reshade")
        if not dxgi:
            reshade = "absent"
        elif rs and rs.get("size") == dxgi_size:
            reshade = "full"            # door ModLab gezet; het log kan nog van vóór de wissel zijn
        else:
            reshade = reshade_build(log) or "unknown"
        asi = [names[n] for n in ASI_NAMES if n in names]
        return {"name": g["name"], "reshade": reshade, "reshade_ini": any(n == "reshade.ini" for n in names),
                "asi_loader": asi, "asi_modlab": bool(inst.get("asi")) and inst["asi"].get("target", "").lower()
                in [a.lower() for a in asi], "cleo": "cleo_redux64.asi" in names, "running": api().running(f, g)}

    # ------------------------------------------------------------------ endpoints
    @app.get("/api/gta/prereq/status")
    def status():
        st = load()
        out = {"items": {k: {**{x: v[x] for x in ("name", "url", "file", "size", "license")},
                             "downloaded": bool(downloaded(k)),
                             "sha256": st.get("downloads", {}).get(k, {}).get("sha256")} for k, v in ITEMS.items()},
               "games": {}, "error": None}
        try:
            a = api()
            f = a.fs()
            for k, g in a.games(f).items():
                try:
                    out["games"][k] = game_status(f, g, st)
                except HTTPException:
                    raise
                except Exception as e:  # noqa: BLE001 - één game die niet leesbaar is mag de pagina niet breken
                    out["games"][k] = {"name": g["name"], "error": f"{type(e).__name__}: {e}"}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/prereq/download")
    def download(body: dict):
        """Bestand van de officiële bron halen (alleen na bevestiging op de pagina) en controleren."""
        key = str(body.get("item") or "")
        it = item(key)
        blob = C.gta_prereq_fetch(it["url"])
        if it.get("sha256") and hashlib.sha256(blob).hexdigest() != it["sha256"]:
            raise HTTPException(502, f"download van {it['name']} wijkt af van de verwachte controlesom")
        if not it.get("sha256") and it.get("size") and len(blob) != it["size"]:   # zonder controlesom: grootte vast
            raise HTTPException(502, f"download van {it['name']} heeft niet de verwachte grootte")
        dll = extract_member(blob, it["member"])
        if it.get("files"):
            extract_files(blob, it["files"])
        p = dl / it["file"]
        p.write_bytes(blob)
        st = load()
        st.setdefault("downloads", {})[key] = {"sha256": hashlib.sha256(blob).hexdigest(), "size": len(blob),
                                               "dll_size": len(dll), "at": time.time(), "url": it["url"]}
        save(st)
        return {"item": key, **st["downloads"][key]}

    @app.post("/api/gta/prereq/install")
    def install(body: dict):
        """item, games, target (alleen asi: version.dll/winmm.dll/dinput8.dll), dry_run (standaard true).
        Downloadt eerst als dat nog niet gebeurd is (de pagina vraagt daar eerst bevestiging voor)."""
        key = str(body.get("item") or "")
        it = item(key)
        keys = [T.game_key(k) for k in listed(body.get("games"), "games")]
        if not keys:
            raise HTTPException(400, "kies minstens één game")
        target = it["target"]
        if key == "asi" and body.get("target"):
            if str(body["target"]).lower() not in ASI_NAMES:
                raise HTTPException(400, "loader-naam moet version.dll, winmm.dll of dinput8.dll zijn")
            target = str(body["target"]).lower()
        a = api()
        f = a.fs()
        st = load()
        plans = {}
        for k in keys:
            g = a.game(k, f)
            gs = game_status(f, g, st)
            warn = []
            if key == "reshade" and gs["reshade"] == "absent":
                warn.append({"nl": "Er staat nog geen ReShade in deze game: ModLab zet ReShade erin zonder presets.",
                             "en": "There is no ReShade in this game yet: ModLab adds ReShade without presets."})
            if key == "cleo" and not gs["asi_loader"]:
                warn.append({"nl": "Er staat nog geen ASI Loader in deze game: CLEO Redux laadt pas als die er ook is.",
                             "en": "There is no ASI Loader in this game yet: CLEO Redux only loads once it is there too."})
            if key == "asi" and gs["asi_loader"] and not gs["asi_modlab"]:
                warn.append({"nl": f"Er staat al een loader ({', '.join(gs['asi_loader'])}): niet nodig, tenzij die "
                                   f"niet werkt.",
                             "en": f"There already is a loader ({', '.join(gs['asi_loader'])}): not needed unless it "
                                   f"does not work."})
            plans[k] = {"name": g["name"], "status": gs, "target": target, "warnings": warn}
        info = {x: it[x] for x in ("name", "url", "file", "size", "license")}
        if body.get("dry_run", True):
            return {"dry_run": True, "item": key, "source": info, "downloaded": bool(downloaded(key)), "plans": plans}
        p = downloaded(key)
        if not p:
            download({"item": key})
            p = downloaded(key)
        blob = p.read_bytes()
        payload = extract_files(blob, it["files"]) if it.get("files") else {target: extract_member(blob, it["member"])}
        dll = payload.get(target) or next(iter(payload.values()))
        log = []
        with lock:
            for k in keys:
                a.refuse_if_running(f, a.game(k, f))
            rels = []
            for k in keys:
                g = a.game(k, f)
                rt = a.root(f)
                rels += [G.join(g["win64"], t)[len(rt):].lstrip("/") for t in payload]
            man = a.backup(rels, f"Benodigdheid installeren: {it['name']}")
            log.append(f"back-up op de game-pc: {man['id']}")
            st = load()
            for k in keys:
                g = a.game(k, f)
                for t, data in payload.items():
                    dst = f.find(G.join(g["win64"], t)) or G.join(g["win64"], t)
                    with G.open_write(f, dst) as out:
                        out.write(data)
                    if f.size(dst) != len(data):
                        raise HTTPException(502, f"controle mislukt: {dst} (terugzetten: back-up {man['id']})")
                st.setdefault("installed", {}).setdefault(k, {})[key] = {
                    "target": target, "size": len(dll), "sha256": hashlib.sha256(dll).hexdigest(), "at": time.time(),
                    "backup": man["id"]}
                log.append(f"{g['name']}: {', '.join(payload)} geschreven")
            save(st)
        return {"dry_run": False, "item": key, "source": info, "backup": man["id"], "log": log}
