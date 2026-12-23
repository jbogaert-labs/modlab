"""GTA Trilogy sub-plugin: ModLab rain and thunder in GTA III, Vice City and San Andreas DE (page ui/gta-rain.html).

The sound layer addons/gta-ambience is a DLL that a small CLEO Redux script loads. It reads the rain and the lightning from the
running game, plays the sounds of assets/gta-ambience with them and keeps the game's own rain and thunder silent meanwhile. No
file of the game changes. This plugin puts the layer in the game after a backup, switches it off and on, sets its volume and
removes it again.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

from fastapi import HTTPException

from plugins import fh6_gamefiles as G

ID = "gta_rain"
NAME = "GTA Regen en donder"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
DLL = ROOT / "vendor" / "gta-ambience" / "modlab_gta_ambience.dll"
SCRIPT_SRC = ROOT / "addons" / "gta-ambience" / "cleo" / "modlab-gta-ambience.js"
SOUNDS = ROOT / "assets" / "gta-ambience"
DLL_NAME, SCRIPT_NAME = "modlab_gta_ambience.dll", "modlab-gta-ambience[mem][dll].js"
INI_NAME, LOG_NAME, BUSY_NAME = "modlab-ambience.ini", "modlab-gta-ambience.log", "modlab-gta-ambience.busy"
FOLDER, SCENE = "modlab-ambience", "modlab-ambience/scene.txt"
SKY = re.compile(r"\s*(hit\s|loop\s+rain)")       # the lines of the scene that are rain or thunder
VOLUME = range(25, 201)


def register(app, C):
    lock = threading.Lock()

    def place(game):
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        f = a.fs()
        g = a.game(game, f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        return a, f, g

    def at(g, name):
        return G.join(g["win64"], "CLEO", name)

    def rel(a, f, p):
        rt = a.root(f)
        return p[len(rt):].lstrip("/") if rt else p

    def read(f, g, name) -> bytes:
        p = f.find(at(g, name))
        try:
            return f.read_bytes(p) if p and (f.size(p) or 0) < 32 << 20 else b""
        except OSError:                 # the game has it open
            return b""

    def text(f, g, name) -> str:
        return read(f, g, name).decode("utf-8", "replace")

    def write(f, g, name, blob):
        p = at(g, name)
        with G.open_write(f, p) as out:
            out.write(blob)
        if f.read_bytes(p) != blob:
            raise HTTPException(502, f"controle mislukt: {p}")

    def cleo_ready(f, g) -> bool:
        try:
            st = C.gta_menu.win_state(f, g)["cleo"]
            return bool(st.get("asi") and st.get("dylib"))
        except Exception:   # noqa: BLE001
            return False

    def setting(ini: str, key: str, default: int) -> int:
        m = re.search(rf"(?mi)^\s*{key}\s*=\s*(\d+)", ini)
        return int(m[1]) if m else default

    def with_setting(ini: str, **values) -> str:
        for key, v in values.items():
            ini, n = re.subn(rf"(?mi)^\s*{key}\s*=[^\r\n]*", f"{key}={v}", ini)
            if not n:
                ini = f"{ini.rstrip()}\r\n{key}={v}\r\n"
        return ini

    def scene(old: str) -> bytes:
        """The scene of ModLab; other sounds that are already in the scene of the game stay."""
        ours = (SOUNDS / "scene.txt").read_text()
        rest = [ln for ln in old.splitlines() if ln.strip() and not ln.lstrip().startswith("#") and not SKY.match(ln)]
        return (ours.rstrip("\n") + "\n" + "".join(ln + "\n" for ln in rest)).encode()

    def files(f, g) -> dict:
        """Everything of the layer, by its name in the CLEO folder. The script is last: without it nothing is loaded."""
        out = {f"{FOLDER}/{p.name}": p.read_bytes() for p in sorted(SOUNDS.glob("*.ogg"))}
        out[SCENE] = scene(text(f, g, SCENE))
        out[DLL_NAME] = DLL.read_bytes()
        out[SCRIPT_NAME] = SCRIPT_SRC.read_bytes()
        return out

    def state(f, g) -> dict:
        ini = text(f, g, INI_NAME)
        st = {"installed": bool(f.find(at(g, SCRIPT_NAME)) and f.find(at(g, DLL_NAME)) and any(SKY.match(ln) for ln in text(f, g, SCENE).splitlines())),
              "enabled": setting(ini, "rain_thunder", 1) != 0, "volume": setting(ini, "volume", 100), "cleo": cleo_ready(f, g), "current": False}
        st["enabled"] = st["enabled"] and st["installed"]
        if st["installed"] and DLL.is_file():
            # sounds only by size, so opening the page does not read megabytes over the network
            st["current"] = read(f, g, DLL_NAME) == DLL.read_bytes() and read(f, g, SCRIPT_NAME) == SCRIPT_SRC.read_bytes() and \
                read(f, g, SCENE) == scene(text(f, g, SCENE)) and \
                all((q := f.find(at(g, f"{FOLDER}/{p.name}"))) and f.size(q) == p.stat().st_size for p in SOUNDS.glob("*.ogg"))
        return st

    def last_run(f, g) -> str:
        """What the layer did in the last session, from its log: working, skipped, missing (unknown game version) or '' when it
        was never loaded."""
        log = text(f, g, LOG_NAME)
        return next((k for k, w in (("skipped", "skipped this once"), ("missing", "rain and lightning of the game: not found"),
                                    ("working", "rain and lightning of the game: found")) if w in log), "")

    def wanted(body: dict, default=None):
        v = body.get("volume", default)
        if v is not None and (type(v) is not int or v not in VOLUME):
            raise HTTPException(400, "ongeldig volume")
        return v

    def installed(f, g):
        if not state(f, g)["installed"]:
            raise HTTPException(404, "regen en donder van ModLab staan niet in de game")

    @app.get("/api/gta/rain/{game}")
    def overview(game: str):
        a, f, g = place(game)
        return {"game": g["name"], **state(f, g), "running": a.running(f, g), "last_run": last_run(f, g)}

    @app.post("/api/gta/rain/{game}/install")
    def install(game: str, body: dict):
        """Put the layer in the game, after a backup. dry_run is the default. Without volume an update keeps the old one."""
        volume = wanted(body)
        if not DLL.is_file() or not SCRIPT_SRC.is_file() or not (SOUNDS / "scene.txt").is_file():
            raise HTTPException(500, "modlab_gta_ambience.dll, het CLEO-script of de geluiden ontbreken op de server (addons/gta-ambience)")
        a, f, g = place(game)
        st = state(f, g)
        if not st["cleo"]:
            raise HTTPException(409, "CLEO Redux ontbreekt in deze game: zet het erin via GTA Menu")
        plan = {"dry_run": True, "update": st["installed"]}
        if body.get("dry_run", True):
            return plan
        a.refuse_if_running(f, g)
        ini = text(f, g, INI_NAME) or "[ambience]\r\nin_car=100\r\n"
        todo = {INI_NAME: with_setting(ini, volume=volume or st["volume"], rain_thunder=1).encode(), **files(f, g)}
        with lock:
            man = a.backup([rel(a, f, at(g, n)) for n in todo], f"Regen en donder installeren ({g['name']})")
            try:
                for name, blob in todo.items():
                    write(f, g, name, blob)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
        return dict(plan, dry_run=False, backup=man["id"])

    @app.post("/api/gta/rain/{game}/volume")
    def set_volume(game: str, body: dict):
        """Volume in percent, from the next start of the game."""
        volume = wanted(body, 0)
        a, f, g = place(game)
        installed(f, g)
        a.refuse_if_running(f, g)
        with lock:
            write(f, g, INI_NAME, with_setting(text(f, g, INI_NAME) or "[ambience]", volume=volume).encode())
        return {"volume": volume}

    @app.post("/api/gta/rain/{game}/toggle")
    def toggle(game: str, body: dict):
        """On and off: when off, the game plays its own rain and thunder."""
        want = bool(body.get("enabled"))
        a, f, g = place(game)
        installed(f, g)
        a.refuse_if_running(f, g)
        with lock:
            write(f, g, INI_NAME, with_setting(text(f, g, INI_NAME) or "[ambience]", rain_thunder=int(want)).encode())
        return {"installed": True, "enabled": want}

    @app.post("/api/gta/rain/{game}/restore")
    def restore(game: str):
        """Remove the layer, its sounds, settings and log from the game, after a backup."""
        a, f, g = place(game)
        a.refuse_if_running(f, g)
        folder = f.find(at(g, FOLDER))
        names = [SCRIPT_NAME, DLL_NAME, INI_NAME, LOG_NAME, BUSY_NAME, *([f"{FOLDER}/{e.name}" for e in f.listdir(folder)] if folder else [])]
        there = [p for n in names if (p := f.find(at(g, n)))]
        if not there:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in there], f"Regen en donder weghalen ({g['name']})")
            for p in there:
                f.remove(p)
            if folder:
                G.rmdir(f, folder)
        return {"removed": len(there), "backup": man["id"]}
