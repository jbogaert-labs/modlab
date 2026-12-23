"""GTA Trilogy sub-plugin: DLSS in San Andreas DE (page ui/gta-dlss.html).

Two separate parts:
- The add-on (addons/gta-dlss, a ReShade add-on next to dxgi.dll) lets the Quality mode of the game render 80% or 100% (DLAA)
  of the screen instead of 67%. This plugin puts it in the game after a backup, chooses the mode at the start and removes it.
  It only fits one version of the game. A small CLEO Redux script loads it, because the standard version of ReShade does
  not load add-ons by itself.
- The file of DLSS itself, nvngx_dlss.dll. ModLab does not have that file and does not download it: the licence of NVIDIA does
  not allow handing it out separately, and the user accepts that licence at NVIDIA. The user uploads the file, ModLab checks
  that NVIDIA signed it and keeps the old one.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path

from fastapi import File, Form, HTTPException, UploadFile

from plugins import authenticode
from plugins import fh6_gamefiles as G

ID = "gta_dlss"
NAME = "GTA DLSS"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
ADDON = ROOT / "vendor" / "gta-dlss" / "modlab_gta_dlss.addon64"
SCRIPT_SRC = ROOT / "addons" / "gta-dlss" / "cleo" / "modlab-gta-dlss.js"
ADDON_NAME, INI_NAME, LOG_NAME = "modlab_gta_dlss.addon64", "modlab-dlss.ini", "modlab-dlss.log"
BUSY_NAME = "modlab-dlss.busy"
SCRIPT_NAME = "CLEO/modlab-gta-dlss[mem][dll].js"
MODES = {"quality": 0, "high": 1, "dlaa": 2}        # the numbers of addons/gta-dlss/dlss_core.h
GAME_VERSION = "1.0.112.48699928"                   # the addresses in dlss_core.h are of this version

DLL_NAME = "nvngx_dlss.dll"
DLL = "Engine/Plugins/Runtime/Nvidia/DLSS/Binaries/ThirdParty/Win64/" + DLL_NAME
MAX_DLL = 256 << 20


def dotted(version) -> str:
    """(310, 9, 16, 0) -> '310.9.16'"""
    return ".".join(map(str, version[:3] if version[3:] == (0,) else version)) if version else ""


def check_dll(name: str, data: bytes) -> dict:
    """Version and sha256 of a file that NVIDIA made for DLSS. Anything else is refused."""
    if re.split(r"[\\/]", name or "")[-1].lower() != DLL_NAME:
        raise HTTPException(400, f"alleen {DLL_NAME} past hier: kies het bestand met precies die naam")
    try:
        r = authenticode.layout(data[:4096])["rsrc"]
        info = authenticode.version_info(data[r[0]:r[0] + r[1]] if r else b"")
        by = authenticode.signer(data)
    except authenticode.Invalid:
        raise HTTPException(400, f"dit is geen {DLL_NAME} met een geldige handtekening van NVIDIA: download het bestand opnieuw bij NVIDIA") from None
    # the files of ray reconstruction, frame generation and others carry the same signature but another name inside
    if by.lower() != "nvidia corporation" or not info["version"] or not re.fullmatch(r"DLSS(v\d+)?", info["text"].get("InternalName", "")):
        raise HTTPException(400, "dit bestand is niet de DLSS-opschaling van NVIDIA")
    return {"version": dotted(info["version"]), "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}


def register(app, C):
    lock = threading.Lock()

    def place():
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        f = a.fs()
        g = a.game("sa", f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        return a, f, g

    def rel(a, f, p):
        rt = a.root(f)
        return p[len(rt):].lstrip("/") if rt else p

    def read(f, g, name) -> str:
        p = f.find(G.join(g["win64"], name))
        try:
            return f.read_bytes(p).decode("utf-8", "replace") if p and (f.size(p) or 0) < 4 << 20 else ""
        except OSError:                 # the game has it open
            return ""

    def write(f, p, blob):
        with G.open_write(f, p) as out:
            out.write(blob)
        if f.read_bytes(p) != blob:
            raise HTTPException(502, f"controle mislukt: {p}")

    def version(f, p) -> dict:
        try:
            with f.open(p) as file:
                return authenticode.read_version(file)
        except (OSError, authenticode.Invalid):
            return {"version": None, "text": {}}

    def cleo_ready(f, g) -> bool:
        try:
            st = C.gta_menu.win_state(f, g)["cleo"]
            return bool(st.get("asi") and st.get("dylib"))
        except Exception:   # noqa: BLE001
            return False

    # ---- the add-on ---------------------------------------------------------------------------------------------------

    def state(f, g) -> dict:
        names = {e.name.lower() for e in f.listdir(g["win64"])}
        mode = re.search(r"(?m)^mode=(\d+)", read(f, g, INI_NAME))
        number = int(mode[1]) if mode else MODES["quality"]
        # the text, because the numbers in the file are cut off at 16 bits
        found = version(f, g["exe_path"])["text"].get("FileVersion", "") if g.get("exe_path") else ""
        st = {"installed": ADDON_NAME in names, "mode": next((k for k, v in MODES.items() if v == number), "quality"),
              "reshade": "dxgi.dll" in names and any(n.startswith("reshade") for n in names), "cleo": cleo_ready(f, g),
              "game_version": found, "supported": found == GAME_VERSION, "current": False}
        if st["installed"] and ADDON.is_file():
            script = f.find(G.join(g["win64"], SCRIPT_NAME))
            st["current"] = bool(script) and f.read_bytes(script) == SCRIPT_SRC.read_bytes() and \
                f.read_bytes(f.find(G.join(g["win64"], ADDON_NAME))) == ADDON.read_bytes()
        return st

    def last_run(f, g) -> str:
        """What the add-on did in the last session, from its log: skipped, missing (other game version), stopped, menu (the menu of the
        game was not on Quality at the end), working, or '' when it was never loaded."""
        lines = read(f, g, LOG_NAME).splitlines()
        said = lambda words: any(words in x for x in lines)     # noqa: E731
        if said("DLSS: skipped once"):
            return "skipped"
        if said("DLSS: not active"):
            return "missing"
        if said(" stopped: "):
            return "stopped"
        if not said("DLSS: ready"):
            return ""
        change = next((x for x in reversed(lines) if " nothing changed: " in x or "so the game renders" in x), "")
        return "menu" if change.endswith(("not on Quality in the menu", "DLSS off")) else "working"

    def with_mode(text: str, mode: str) -> bytes:
        line = f"mode={MODES[mode]}"
        text, n = re.subn(r"(?m)^mode=[^\r\n]*", line, text)
        return (text if n else f"[dlss]\r\n{line}\r\n" + text.replace("[dlss]", "", 1).lstrip("\r\n")).encode()

    def wanted(body: dict, default=None):
        mode = body.get("mode", default)
        if mode is not None and (not isinstance(mode, str) or mode not in MODES):
            raise HTTPException(400, "onbekende stand")
        return mode

    @app.get("/api/gta/dlss/sa")
    def overview():
        a, f, g = place()
        p = f.find(G.join(g["path"], DLL))
        done = history()
        return {"game": g["name"], **state(f, g), "needs_version": GAME_VERSION, "running": a.running(f, g), "last_run": last_run(f, g),
                "dll": {"found": bool(p), "version": dotted(version(f, p)["version"]) if p else "", "previous": done[-1]["from"] if done else None}}

    @app.post("/api/gta/dlss/sa/install")
    def install(body: dict):
        """Put the add-on in the game, after a backup. dry_run is the default. mode: quality, high or dlaa; without it an update
        keeps the mode that was chosen, and a new install starts with quality. lang: language of the messages in the game."""
        mode = wanted(body)
        if not ADDON.is_file() or not SCRIPT_SRC.is_file():
            raise HTTPException(500, "modlab_gta_dlss.addon64 of het CLEO-script ontbreekt op de server (addons/gta-dlss)")
        a, f, g = place()
        st = state(f, g)
        if not st["supported"]:
            raise HTTPException(409, f"deze versie van de game wordt niet ondersteund: de DLSS-add-on past alleen bij {GAME_VERSION}")
        if not st["reshade"]:
            raise HTTPException(409, "ReShade ontbreekt in deze game: zet eerst ReShade in de game")
        if not st["cleo"]:
            raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
        plan = {"dry_run": True, "update": st["installed"]}
        if body.get("dry_run", True):
            return plan
        a.refuse_if_running(f, g)
        old = read(f, g, INI_NAME)
        ini = with_mode(old or f"[dlss]\r\ndutch={int(body.get('lang') != 'en')}\r\nmode=0\r\n", mode or st["mode"])
        todo = [(INI_NAME, ini), (SCRIPT_NAME, SCRIPT_SRC.read_bytes()), (ADDON_NAME, ADDON.read_bytes())]
        with lock:
            man = a.backup([rel(a, f, G.join(g["win64"], n)) for n, _ in todo], f"DLSS-add-on installeren ({g['name']})")
            try:
                for name, blob in todo:
                    write(f, G.join(g["win64"], name), blob)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
        return dict(plan, dry_run=False, backup=man["id"])

    @app.post("/api/gta/dlss/sa/mode")
    def choose(body: dict):
        """The mode when the game starts. F3 changes it while playing."""
        mode = wanted(body, "")
        a, f, g = place()
        if not state(f, g)["installed"]:
            raise HTTPException(404, "de DLSS-add-on staat niet in de game")
        a.refuse_if_running(f, g)
        with lock:
            write(f, G.join(g["win64"], INI_NAME), with_mode(read(f, g, INI_NAME), mode))
        return {"mode": mode}

    @app.post("/api/gta/dlss/sa/restore")
    def restore():
        """Remove the add-on, its settings and its logs from the game, after a backup. The file of DLSS stays as it is."""
        a, f, g = place()
        a.refuse_if_running(f, g)
        files = [p for n in (ADDON_NAME, INI_NAME, LOG_NAME, LOG_NAME + ".1", BUSY_NAME, SCRIPT_NAME) if (p := f.find(G.join(g["win64"], n)))]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"DLSS-add-on weghalen ({g['name']})")
            for p in files:
                f.remove(p)
        return {"removed": len(files), "backup": man["id"]}

    # ---- the file of DLSS -----------------------------------------------------------------------------------------------

    def memory() -> Path:
        return C.gta.data / "dlss-files.json"

    def history() -> list:
        """The replacements that were not undone yet, oldest first."""
        try:
            return json.loads(memory().read_text())
        except (OSError, ValueError):
            return []

    def remember(items: list):
        p = memory()
        p.parent.mkdir(parents=True, exist_ok=True)
        part = p.with_name(p.name + ".part")
        part.write_text(json.dumps(items, indent=1))
        part.replace(p)

    def dll_place():
        a, f, g = place()
        p = f.find(G.join(g["path"], DLL))
        if not p:
            raise HTTPException(404, f"{DLL_NAME} niet gevonden in deze game")
        return a, f, g, p

    @app.post("/api/gta/dlss/sa/dll")
    def replace_dll(file: UploadFile = File(...), dry_run: bool = Form(True)):
        """Replace nvngx_dlss.dll by the uploaded file, after a backup. dry_run (the default) only checks the file."""
        data = file.file.read(MAX_DLL + 1)
        if len(data) > MAX_DLL:
            raise HTTPException(413, f"bestand groter dan {MAX_DLL >> 20} MB")
        new = check_dll(file.filename, data)
        a, f, g, p = dll_place()
        old = {"version": dotted(version(f, p)["version"]), "sha256": G.sha256_of(f, p)[1]}
        out = {"dry_run": dry_run, "new": new, "old": old, "same": new["sha256"] == old["sha256"]}
        if dry_run or out["same"]:
            return out
        a.refuse_if_running(f, g)
        with lock:
            man = a.backup([rel(a, f, p)], f"DLSS-bestand vervangen ({g['name']})")
            try:
                write(f, p, data)
            except BaseException:
                a.restore(man["id"], False)
                raise
            remember(history() + [{"backup": man["id"], "from": old["version"], "to": new["version"], "at": time.time()}])
        return dict(out, backup=man["id"])

    @app.post("/api/gta/dlss/sa/dll/restore")
    def restore_dll():
        """Undo the last replacement, after a backup of the file that is there now."""
        a, f, g, p = dll_place()
        a.refuse_if_running(f, g)
        with lock:
            done = history()
            if not done:
                raise HTTPException(404, "er is geen vervangen DLSS-bestand om terug te zetten")
            man = a.backup([rel(a, f, p)], f"DLSS-bestand terugzetten ({g['name']})")
            a.restore(done[-1]["backup"], False)
            remember(done[:-1])
        return {"version": dotted(version(f, p)["version"]), "backup": man["id"]}
