"""GTA Trilogy sub-plugin: the ModLab engine synth in San Andreas DE (page ui/gta-engine.html).

A car with a sound pack no longer uses the engine sound of the game: addons/gta-engine plays recordings of a real car, one
engine cycle at a time, for the player's car and for the same cars in traffic. This plugin
  - makes a pack per car, from YouTube (the search of plugins.gta_bankrec) or from a recording the user uploads: every
    recording is measured and the calmest parts win (plugins.gta_engine_pick); it is kept in <data>/gta/engine as <model>.mle with <model>.json;
  - or gives every car a sound at once: recipes for free recordings on Freesound, downloaded and cut on the user's own server
    (plugins.gta_engine_library). Those voices are shared by several cars; a sound that the user made for a car wins;
  - plays a short simulated drive in the browser before anything goes into the game;
  - installs all packs with the DLL, the CLEO Redux script and the list of cars whose own sound goes off, after a backup;
  - switches everything on and off (the script gets .off behind its name) and removes everything again in one go.

The game has no 'no sound' for an engine, so the cars are pointed at an engine bank that no vehicle uses and that a small
pak of our own fills with silence. That happens in memory, by the DLL, only while its sound output works; no file of the
game changes. Packs that are in the game but not in ModLab (put there by hand) are taken over.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import tempfile
import threading
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from fastapi import HTTPException, Response

from plugins import fh6_gamefiles as G
from plugins import gta_audio as A
from plugins import gta_audioslots as S
from plugins import gta_engine_library as GL
from plugins import gta_engine_pack as EP
from plugins import gta_engine_pick as PK
from plugins import gta_names
from plugins import gta_trilogy as T
from plugins import ue4pak

ID = "gta_engine"
NAME = "GTA Geluidsmotor"
SCRIPT = ""
OPS = []

ROOT = Path(__file__).resolve().parent.parent
DLL = ROOT / "vendor" / "gta-engine" / "modlab_gta_engine.dll"
TYRES = ROOT / "vendor" / "gta-engine" / "tyres.pcm"       # 16-bit mono, 12 kHz; also inside the DLL
SCRIPT_SRC = ROOT / "addons" / "gta-engine" / "cleo" / "modlab-gta-engine.js"
FLAMES_SRC = SCRIPT_SRC.with_name("modlab-gta-flames.js")
DLL_NAME, SCRIPT_NAME = "modlab_gta_engine.dll", "modlab-gta-engine[mem][dll].js"
FLAMES_NAME, CARS_NAME = "modlab-gta-flames[mem][dll].js", "modlab-engine-cars.txt"
LIST_NAME, INI_NAME, PACKS = "modlab-engine-mute.txt", "modlab-engine.ini", "modlab-engine"
PAK_NAME = "980-ModLab-EngineSilence_P.pak"
TYRE_SOUNDS = ("S_024", "S_025")     # of GENRL/VEHICLE_GEN: the skid on asphalt, for every car of the game
TYRE_PITCH = 1.4                     # the game always plays them this much faster
TYRE_DB = -6.0                       # compared with the original
LIMITS = {"idle_rpm": (400, 2000), "redline": (2500, 15000), "top_speed": (15, 130), "volume_db": (-12, 12), "pops": (0, 1.5)}
# Top speed per gear, as a part of wheel_top. The last gear is a long one, as in a real car: at top speed the engine turns at
# some 70 to 75% of its highest speed. Close to the top a recording has only a few cycles, and those would repeat for as long
# as the car goes flat out.
GEARS = {4: [.33, .55, .84, 1.25], 5: [.28, .45, .64, .86, 1.25], 6: [.24, .37, .51, .67, .86, 1.25], 7: [.2, .31, .43, .56, .7, .86, 1.25]}
MAX_PACK = 64 << 20
VIDEOS, MORE_VIDEOS = 6, 10          # measured for one car; the last ones only while something is missing
SHORTEST = 20                        # seconds; a short video is often one clean pull or a cold start
SPARE_VIDEOS = 6                     # further down the list, only for one with an idle in its title
IDLE_TITLE = re.compile(r"\b(idle|idling|cold[ -]?start|start[ -]?up|warm[ -]?up)\b", re.I)
WARM_IDLE = 900                      # rpm


def mute_text(cars: dict) -> str:
    """Content of the list for the DLL: {model: (silent_p, silent_d, now_p, now_d)}."""
    return "# ModLab engine sound: silent bank per car (model bank_p bank_d now_p now_d)\n" + \
        "".join(f"{m} {' '.join(str(b) for b in v)}\n" for m, v in sorted(cars.items()))


def silent_files(sounds: list, read) -> dict:
    """{path: bytes} of silent versions of these sounds; read(path) returns the original .uexp. A cue has no sound of its own."""
    out = {}
    for path in sounds:
        u = read(path)
        try:
            w = A.parse_wave(u)
        except A.WaveError:
            continue
        ogg, _q = A.encode_fit(np.zeros((max(int(w["duration"] * w["rate"]), w["rate"] // 10), w["channels"]), np.float32), w["rate"], w["size"])
        out[path] = A.replace_wave(u, ogg)
    return out


def tyre_loop(nr: int, ref: np.ndarray, ref_rate: int, rate: int = 22050, seconds: float = 4.0,
              pitch: float = TYRE_PITCH) -> np.ndarray:
    """A seamless loop of squealing, growling and scrubbing rubber for the game itself, made to be played `pitch` times faster and
    TYRE_DB softer than ref.
    The DLL plays the tyres of the player's car by speed and slip; this loop is what other cars have."""
    src = np.frombuffer(TYRES.read_bytes(), "<i2") / 6000.0
    fade = .25
    n = int(rate * (seconds + fade))
    step = .8 / pitch * 12000 / rate               # .8: the pitch at some 20 m/s, see addons/gta-engine/tyres.h
    start = int(len(src) * .45) * nr
    squeal = np.interp(start + np.arange(n) * step, np.arange(len(src)), src)
    deep = np.interp(start + np.arange(n) * step / 2, np.arange(len(src)), src)     # an octave lower: body
    f = np.fft.rfftfreq(n, 1 / rate) * pitch
    noise = np.fft.rfft(np.random.default_rng(nr + 1).standard_normal(n)) / np.sqrt(1 + (f / 1100) ** 4) * (f > 50)
    scrub = np.fft.irfft(noise, n)
    x = A.make_loop(np.tanh(.45 * (.45 * scrub / scrub.std() + .9 * squeal / squeal.std() + .6 * deep / deep.std()))[:, None].astype(np.float32), rate, fade * 1000)
    x = x * (10 ** (TYRE_DB / 20) * A.loudness(ref[:, 0], ref_rate * pitch) / A.loudness(x[:, 0], rate * pitch))
    return (x * min(1.0, .98 / max(float(np.abs(x).max()), 1e-9))).astype(np.float32)


def tyre_files(sounds: list, read) -> dict:
    """{path: bytes} with our tyre loops instead of the skid sounds of the game; read(path, ext) returns the original."""
    out = {}
    for nr, path in enumerate(sounds):
        ua, u = read(path, ".uasset"), read(path, ".uexp")
        w = A.parse_wave(u)
        ref = A.decode(u[w["start"]:w["start"] + w["size"]], w["rate"], w["channels"])
        x, rate = tyre_loop(nr % 2, ref, w["rate"]), 22050
        ogg, _q = A.encode_fit(np.repeat(x, w["channels"], 1), rate, 1 << 20)
        out[path[:-5] + ".uasset"], out[path] = A.rebuild_wave(ua, u, ogg)
    return out


def settings_for(layers: list, top_speed: float, gears: int = 5, redline: float | None = None, engine: str = "petrol") -> dict:
    """First settings of a new pack: engine speeds from the recording, gears from the top speed in the game. A car often idles
    fast in a video because it was just started: then the synth plays that idle up to 15% slower."""
    rpm = {load: np.concatenate([la["rpm"] for la in layers if la["load"] == load] or [np.zeros(0)]) for load in EP.LOADS}
    top = float(redline or np.percentile(rpm["accel"], 99))
    if not redline and len(rpm["decel"]):       # lifting off starts at the top: it often shows more of the range than the pull
        top = max(top, min(float(np.percentile(rpm["decel"], 98)), 1.2 * top))
    idle = float(np.median(rpm["idle"])) if len(rpm["idle"]) else min(900.0, float(rpm["accel"].min()))
    if engine != "highrev" and idle > WARM_IDLE:
        idle = max(float(WARM_IDLE), .85 * idle)
    idle = min(max(idle, 450.0), top / 3)
    return {"idle_rpm": round(idle), "redline": round(top), "launch_rpm": round(idle + .25 * (top - idle)), "top_speed": top_speed,
            "wheel_top": round(top_speed / .89, 2), "ratios": GEARS[gears], "idle_db": -9.0, "decel_db": -5.0}


def next_video(videos: list, takes: dict) -> int:
    """Which of the remaining videos (best first) to measure when something is still missing. When that is only the idle, one
    with an idle in its title goes first."""
    if all(takes.get(("exhaust", load)) for load in ("accel", "decel")):
        return next((i for i, r in enumerate(videos) if IDLE_TITLE.search(r.get("title") or "")), 0)
    return 0


def register(app, C):
    root = C.DATA / "gta" / "engine"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    data = S.load_data()
    job = {}
    demos = {}
    voices = root / "voices"

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def load_json(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def write(p, b: bytes):
        tmp = p.with_name(p.name + ".part")
        tmp.write_bytes(b)
        tmp.replace(p)

    def model_of(v) -> int:
        try:
            m = int(v)
        except (TypeError, ValueError):
            raise HTTPException(400, "model moet een model-ID zijn (400-631)") from None
        if m not in data["models"]:
            raise HTTPException(404, f"model {m} heeft geen motorgeluid in San Andreas")
        return m

    def pack_of(m: int) -> bytes:
        try:
            return (root / f"{m}.mle").read_bytes()
        except OSError:
            raise HTTPException(404, "deze auto heeft nog geen eigen geluid") from None

    def save_pack(m, blob, **meta):
        with lock:
            write(root / f"{m}.mle", blob)
            write(root / f"{m}.json", json.dumps({**load_json(root / f"{m}.json", {}), **meta, "at": time.time()}, indent=1).encode())
            demos.pop(m, None)

    # ------------------------------------------------------------------ a sound for every car
    def ready() -> set:
        """The voices of the library that are made, of the version that this ModLab has."""
        have = load_json(voices / "made.json", {})
        return {v for v in GL.load()["voices"] if have.get(v) == GL.load()["version"] and (voices / f"{v}.mle").is_file()}

    def library_state() -> dict:
        s = load_json(root / "settings.json", {})
        return {"on": bool(s.get("library")), "skip": sorted(m for m in s.get("skip", []) if m in GL.load()["cars"])}

    def shared() -> dict:
        """{model: recipe} of the cars that get a voice of the library: not those with a sound of the user."""
        st, have, own = library_state(), ready(), set(models())
        return {m: c for m, c in GL.load()["cars"].items()
                if st["on"] and c["voice"] in have and m not in own and m not in st["skip"] and m in data["models"]}

    def library_key() -> str:
        return GL.load()["version"] + " " + " ".join(str(m) for m in sorted(shared()))

    def with_speeds(cars: dict, nm: dict) -> dict:
        """The recipes with the top speed that each car has in the user's game."""
        try:
            table = C.gta_handling.all_values("sa")
        except Exception:   # noqa: BLE001 - only the gears are less exact then
            table = {}
        out = {}
        for m, c in cars.items():
            try:
                speed = min(max(float(table[nm[m].upper()]["maxvel"]) * .95 / 3.6, 5.0), 100.0)
            except (KeyError, TypeError, ValueError):
                speed = c["guess"]
            out[m] = {**c, "top": c.get("top") or round(speed, 1)}
        return out

    def make_library(j):
        from plugins import gta_bankrec as BR
        lib, have = GL.load(), ready()
        todo = [v for v in sorted({c["voice"] for c in lib["cars"].values()}) if v not in have]
        wanted = sorted({i for v in todo for i in GL.recordings_of(v)}, key=int)
        lost, done = {}, 0

        def step(nl, en):
            j["log"].append({"nl": nl, "en": en})

        def get(i):
            for again in (0, 2, 6):
                if j.get("cancel"):
                    return
                time.sleep(again)
                try:
                    GL.fetch(i, tmp / i)
                    break
                except (OSError, ValueError) as e:
                    lost[i] = str(e)
            else:
                return
            lost.pop(i, None)
            with lock:
                j["got"] = j.get("got", 0) + 1
            step(f"opgehaald: {lib['recordings'][i]['title'][:80]}", f"downloaded: {lib['recordings'][i]['title'][:80]}")
        try:
            voices.mkdir(exist_ok=True)
            j["total"] = len(wanted) + len(todo)
            step(f"{len(wanted)} opnames ophalen van Freesound", f"downloading {len(wanted)} recordings from Freesound")
            with tempfile.TemporaryDirectory(prefix="modlab-engine-") as folder:
                tmp = Path(folder)
                with ThreadPoolExecutor(4) as pool:
                    list(pool.map(get, wanted))
                for v in todo:
                    if j.get("cancel"):
                        raise BR.RecError("geannuleerd")
                    if any(i in lost for i in GL.recordings_of(v)):
                        continue
                    try:
                        blob = GL.build(v, lambda i: BR.decode48(str(tmp / i), GL.SECONDS))
                    except (BR.RecError, EP.PackError) as e:
                        step(f"overgeslagen: {e}", f"skipped: {e}")
                        continue
                    with lock:
                        write(voices / f"{v}.mle", blob)
                        write(voices / "made.json", json.dumps({**load_json(voices / "made.json", {}), v: lib["version"]}).encode())
                        j["got"] += 1
                    done += 1
                    step(f"geluid {done} van {len(todo)} gemaakt", f"sound {done} of {len(todo)} made")
            if done < len(todo):
                step(f"{len(todo) - done} geluiden ontbreken nog: probeer het later opnieuw, wat klaar is blijft bewaard",
                     f"{len(todo) - done} sounds are still missing: try again later, what is done is kept")
            if todo and not done:
                raise BR.RecError("Freesound is niet bereikbaar vanaf de ModLab-server")
            with lock:
                write(root / "settings.json", json.dumps({**load_json(root / "settings.json", {}), "library": True}).encode())
            j["state"] = "done"
        except (BR.RecError, HTTPException) as e:
            j["state"], j["error"] = "error", str(getattr(e, "detail", e))
        except Exception as e:   # noqa: BLE001 - a job must not take the server down
            j["state"], j["error"] = "error", f"{type(e).__name__}: {e}"

    def models() -> list:
        return sorted(int(p.stem) for p in root.glob("*.mle") if p.stem.isdigit() and int(p.stem) in data["models"])

    def place():
        a = api()
        f = a.fs()
        g = a.game("sa", f)
        if not g.get("win64"):
            raise HTTPException(404, f"{g['name']}: map Gameface/Binaries/Win64 niet gevonden")
        return a, f, g, f.find(G.join(g["win64"], S.CLEO_DIR)) or G.join(g["win64"], S.CLEO_DIR)

    def read(f, p, most=MAX_PACK) -> bytes:
        if (f.size(p) or 0) > most:
            raise HTTPException(400, f"bestand is te groot: {p.rsplit('/', 1)[-1]}")
        return f.read_bytes(p)

    def in_game(f, g, cleo) -> dict:
        names = {e.name.lower(): e.name for e in f.listdir(cleo)} if f.find(cleo) else {}
        folder = f.find(G.join(cleo, PACKS))
        packs = {int(e.name[:-4]): e.name for e in f.listdir(folder) if re.fullmatch(r"\d{3}\.mle", e.name.lower())} if folder else {}
        voiced = {e.name.lower()[:-4]: e.name for e in f.listdir(folder) if e.name.lower()[:-4] in GL.load()["voices"] and e.name.lower().endswith(".mle")} if folder else {}
        on, off = SCRIPT_NAME.lower() in names, (SCRIPT_NAME + ".off").lower() in names
        return {"installed": on or off, "enabled": on, "packs": packs, "voices": voiced, "dll": DLL_NAME.lower() in names,
                "list": LIST_NAME.lower() in names, "ini": INI_NAME.lower() in names, "slots": S.LIST_NAME.lower() in names,
                "pak": bool(g.get("mods") and f.find(G.join(g["mods"], PAK_NAME)))}

    def take_over(f, cleo, st):
        """Packs that were put into the game by hand become packs of ModLab, so that installing keeps them. Not the ones that
        the user just deleted in ModLab: those leave the game with the next install."""
        deleted = load_json(root / "deleted.json", [])
        for m, name in st["packs"].items():
            if m not in data["models"] or m in deleted or (root / f"{m}.mle").is_file():
                continue
            blob = read(f, G.join(cleo, PACKS, name))
            try:
                EP.read_pack(blob)
            except EP.PackError:
                continue
            save_pack(m, blob, name="", source="game", installed=hashlib.sha256(blob).hexdigest())

    def slot_banks(f, cleo, st) -> dict:
        """{model: (p, d)} of the cars that have an own slot in the game (GTA own sound per car)."""
        out = {}
        if st["slots"]:
            for line in read(f, G.join(cleo, S.LIST_NAME), 1 << 20).decode("utf-8", "replace").splitlines():
                v = line.split()
                if len(v) == 5 and all(x.isdigit() for x in v):
                    out[int(v[0])] = (int(v[1]), int(v[2]))
        return out

    def silent_slot():
        """(name, p, d) of the engine bank that gets silent: used by no vehicle, no own slot and no sound of the user."""
        aud = getattr(C, "gta_audio", None)
        if not aud:
            raise HTTPException(503, "GTA Geluid-plugin niet geladen")
        taken = set(load_json(C.DATA / "gta" / "audioslots" / "sa.json", {}).get("assigned", {}).values())
        used = {p.split("/GENRL/")[-1].split("/")[0] for p, r in aud.replaced("sa").items() if not str(r.get("source")).startswith("stil")}
        mine = load_json(root / "settings.json", {}).get("slot")
        for name, p, d in sorted(data["free_slots"], key=lambda s: (s[0] != mine, s[0] != "COUPE")):
            banks = [f"GENRL/{data['banks'][i]}" for i in (p, d)]
            if name in taken or any(b.split("/")[1] in used for b in banks):
                continue
            if all(any(it["readable"] for it in aud.bank_sounds("sa", b)) for b in banks):
                return name, p, d
        raise HTTPException(409, "geen vrije motorbank over om stil te maken: geef eerst een auto met een eigen slot zijn gedeelde bank terug")

    def silence(slot) -> bytes:
        """The pak for the game: the silent engine bank and the tyres. A tyre sound that the user replaced stays as it is."""
        aud = C.gta_audio
        own = aud.replaced("sa")
        tyres = [it["path"] for it in aud.bank_sounds("sa", "GENRL/VEHICLE_GEN")
                 if it["name"] in TYRE_SOUNDS and it["readable"] and it["path"] not in own]
        cache = root / f"silence-{slot[0]}-tyres2{''.join('-' + p[-8:-5] for p in tyres)}.pak"
        if not cache.is_file():
            paths = [it["path"] for i in slot[1:] for it in aud.bank_sounds("sa", f"GENRL/{data['banks'][i]}") if it["readable"]]
            files = silent_files(paths, lambda p: aud.original_uexp("sa", p))
            if not files:
                raise HTTPException(409, "de stille motorbank kon niet gemaakt worden")
            try:
                files.update(tyre_files(tyres, lambda p, ext: aud.original_uexp("sa", p, ext)))
            except A.WaveError:             # another build of the game: it keeps its own tyres
                pass
            write(cache, ue4pak.write_pak(files))
        return cache.read_bytes()

    def names(f, g) -> dict:
        menu = getattr(C, "gta_menu", None)
        try:
            return {int(i): n for i, n, *_ in menu.ide_info(f, g, "sa").get("cars", [])}
        except Exception:   # noqa: BLE001 - the names are only for the page
            return {}

    def handling_speed(m, name) -> float:
        """Top speed in m/s as the game's handling data gives it. Measured cars reach 90 to 102% of that."""
        try:
            car = C.gta_handling.car_values("sa", name)
            return round(min(max(float(car["maxvel"]) * .95 / 3.6, 20.0), 100.0), 1)
        except Exception:   # noqa: BLE001 - only a first guess, the user can change it
            return 45.0

    def volumes() -> dict:
        s = load_json(root / "settings.json", {})
        return {"volume": int(s.get("volume", 100)), "traffic": int(s.get("traffic", 70)), "real_pops": bool(s.get("real_pops", True)),
                "flames": bool(s.get("flames", True))}

    def cleo_ready(f, g) -> bool:
        try:
            st = C.gta_menu.win_state(f, g)["cleo"]
            return bool(st.get("asi") and st.get("dylib"))
        except Exception:   # noqa: BLE001
            return False

    def overview():
        a, f, g, cleo = place()
        st = in_game(f, g, cleo)
        take_over(f, cleo, st)
        nm = names(f, g)
        cars = []
        for m in models():
            try:
                layers, s = EP.read_pack(pack_of(m))
            except EP.PackError:
                continue
            meta = load_json(root / f"{m}.json", {})
            accel = np.concatenate([la["rpm"] for la in layers if la["load"] == "accel"])
            cars.append({"model": m, "name": nm.get(m, ""), "label": gta_names.name("sa", nm[m]) if nm.get(m) else str(m),
                         "sound": meta.get("name", ""), "source": meta.get("source", ""), "videos": meta.get("videos", []),
                         "at": meta.get("at"), "in_game": bool(st["installed"]) and m in st["packs"] and meta.get("installed") == digest(m),
                         "rpm": [round(float(accel.min())), round(float(accel.max()))], "gears": len(s["ratios"]),
                         **{k: s[k] for k in LIMITS}})
        # what is made or changed here since the last install, also a new version of the synth itself
        script = f.find(G.join(cleo, SCRIPT_NAME if st["enabled"] else SCRIPT_NAME + ".off")) if st["installed"] else None
        extra = sorted(m for m in st["packs"] if m not in models())
        old = bool(script) and read(f, script, 1 << 20) != SCRIPT_SRC.read_bytes()
        s = load_json(root / "settings.json", {})
        put = {"volume": 100, "traffic": 70, "real_pops": True, "flames": True, **s.get("installed_volumes", {})}
        lib, have, mine = GL.load(), ready(), shared()
        key = library_key() if mine else ""
        pending = bool(st["installed"] and (old or extra or put != volumes() or s.get("installed_library", "") != key or any(not c["in_game"] for c in cars)))
        used = {c["voice"] for c in lib["cars"].values()}
        every = [{"model": m, "name": nm.get(m, ""), "label": gta_names.name("sa", nm[m]) if nm.get(m) else str(m)} for m in sorted(data["models"])]
        library = {**library_state(), "voices": len(used), "ready": len(used & have), "count": len(mine), "recordings": len(lib["recordings"]),
                   "cars": sorted(({"model": m, "label": gta_names.name("sa", nm[m]) if nm.get(m) else str(m), "ready": c["voice"] in have,
                                    "own": (root / f"{m}.mle").is_file(), "from": lib["recordings"][lib["voices"][c["voice"]]["takes"][0]["id"]]["title"]}
                                   for m, c in lib["cars"].items() if m in data["models"]), key=lambda c: c["label"].lower())}
        return {"game": g["name"], "cars": cars, "library": library, "models": sorted(every, key=lambda c: c["label"].lower()), "mod": {k: st[k] for k in ("installed", "enabled")},
                "pending": pending, "job": job.get("state") == "running", "running": a.running(f, g), "cleo": cleo_ready(f, g), **volumes()}

    def digest(m) -> str:
        return hashlib.sha256(pack_of(m)).hexdigest()

    # ------------------------------------------------------------------ making a pack
    def used_parts(takes) -> list:
        return [{"part": part, "load": load, "source": t.get("title", ""), "start": t["start"], "end": t["end"],
                 "cycles": len(t["rpm"]), "rpm_lo": round(t["lo"]), "rpm_hi": round(t["hi"]), "score": round(t["score"], 2)}
                for (part, load), rows in takes.items() for t in rows]

    def from_youtube(j, step) -> dict:
        """Measures the recordings of the best videos. More videos than VIDEOS only while something is missing."""
        from plugins import gta_bankrec as BR
        records, takes, wanted = [], {}, C.gta_bankrec.generation(j)
        videos = list(C.gta_bankrec.youtube_videos(j, step, MORE_VIDEOS + SPARE_VIDEOS, SHORTEST))
        for n in range(min(len(videos), MORE_VIDEOS)):
            if n >= VIDEOS and PK.complete(takes):
                break
            r = videos.pop(next_video(videos, takes) if n >= VIDEOS else 0)
            got = C.gta_bankrec.youtube_fetch(r, step)
            if not got:
                continue
            title = (got.get("title") or r.get("title") or "")[:90]
            step(f"motorcycli meten: {title}", f"measuring the engine cycles: {title}")
            try:
                x = BR.decode48(got["path"])
            except BR.RecError as e:
                step(f"overgeslagen: {e}", f"skipped: {e}")
                continue
            records.append({"id": r["id"], "title": title, "generation": r.get("generation"), "weight": r.get("total", 10) / 10,
                            "parts": PK.parts(x, j["cylinders"], j["engine"], j["rpm_max"])})
            takes = PK.choose(records, wanted)
        if not records:
            raise BR.RecError("geen enkele video kon worden opgehaald en gemeten")
        if not takes:
            raise BR.RecError("geen bruikbaar stuk met gas erop in de gevonden video's: geef de naam preciezer op of gebruik een eigen opname")
        ids = {t["id"] for rows in takes.values() for t in rows}
        j["used_videos"] = [{"id": r["id"], "title": r["title"]} for r in records if r["id"] in ids]
        for u in used_parts(takes):
            step(f"gekozen: {u['part']} {u['load']} {u['start']}-{u['end']} s, {u['source']}",
                 f"chosen: {u['part']} {u['load']} {u['start']}-{u['end']} s, {u['source']}")
        return takes

    def make(j):
        from plugins import gta_bankrec as BR

        def step(nl, en):
            if j.get("cancel"):
                raise BR.RecError("geannuleerd")
            j["log"].append({"nl": nl, "en": en})

        try:
            if j["source"] == "youtube":
                takes = from_youtube(j, step)
            else:
                step("toerental volgen", "following the engine speed")
                x, found = C.gta_bankrec.analyse(j["recording"], j["cylinders"], j["engine"], j["rpm_max"])
                step("motorcycli meten", "measuring the engine cycles")
                takes = PK.choose([{"id": j["recording"], "parts": PK.parts(x, j["cylinders"], j["engine"], j["rpm_max"])}])
            bright = lambda x, r: BR.tone(x, r, 3, 4)       # noqa: E731
            if takes:
                used = used_parts(takes)
                step("geluid maken", "making the sound")
                layers = EP.from_takes(takes, bright)
            else:                   # an own recording too short to measure: use what there is
                src, used = BR.layers_from_regions(x, j["cylinders"], found, j["engine"])
                step("geluid maken", "making the sound")
                layers = EP.from_recording(src, bright)
            s = settings_for(layers, j["top_speed"], j["gears"], j["rpm_max"], j["engine"])
            blob = EP.write_pack(EP.spread_idle(layers, s["idle_rpm"]), s)
            step("klaar", "done")
            save_pack(j["model"], blob, name=j["name"], source=j["source"], roles=used,
                      videos=j.get("used_videos", []))
            j["roles"], j["state"] = used, "done"
        except (BR.RecError, EP.PackError, HTTPException) as e:
            j["state"], j["error"] = "error", str(getattr(e, "detail", e))
        except Exception as e:   # noqa: BLE001 - a job must not take the server down
            j["state"], j["error"] = "error", f"{type(e).__name__}: {e}"

    @app.get("/api/gta/engine/sa")
    def get_overview():
        return overview()

    @app.post("/api/gta/engine/sa/make")
    def make_ep(body: dict):
        """Make the sound of one car, as a background job. source: 'youtube' (name of the real car) or 'recording' (id of an
        upload to /api/gta/bankrec/upload). Nothing changes in the game."""
        m = model_of(body.get("model"))
        if not getattr(C, "gta_bankrec", None):
            raise HTTPException(503, "GTA Bank uit opname-plugin niet geladen")
        cyl, engine, rpm_max, _semi = C.gta_bankrec.opts(body)
        source = "recording" if body.get("source") == "recording" else "youtube"
        name = " ".join(str(body.get("name") or "").split())[:100]
        if source == "youtube" and len(name) < 3:
            raise HTTPException(400, "geef de naam van de echte auto (merk, model, motor)")
        if source == "recording" and not body.get("id"):
            raise HTTPException(400, "kies eerst een opname")
        gears = int(body["gears"]) if str(body.get("gears")).isdigit() and int(body["gears"]) in GEARS else 5
        _a, f, g, _cleo = place()
        speed = handling_speed(m, names(f, g).get(m, ""))
        with lock:
            if job.get("state") == "running":
                raise HTTPException(409, "er wordt al een geluid gemaakt: wacht tot dat klaar is")
            job.clear()
            job.update(id=secrets.token_hex(6), model=m, name=name, make="", wish=" ".join(str(body.get("wish") or "").split())[:200],
                       cylinders=cyl, engine=engine, rpm_max=rpm_max, gears=gears, source=source, recording=str(body.get("id") or ""),
                       top_speed=speed, state="running", log=[])
            threading.Thread(target=make, args=(job,), daemon=True).start()
        return {"id": job["id"]}

    @app.post("/api/gta/engine/sa/library/make")
    def library_make():
        """Make the sounds for every car, as a background job: downloads what is missing from Freesound. Nothing changes in the game."""
        if not getattr(C, "gta_bankrec", None):
            raise HTTPException(503, "GTA Bank uit opname-plugin niet geladen")
        with lock:
            if job.get("state") == "running":
                raise HTTPException(409, "er wordt al een geluid gemaakt: wacht tot dat klaar is")
            job.clear()
            job.update(id=secrets.token_hex(6), source="library", name="", state="running", log=[], got=0, total=0)
            threading.Thread(target=make_library, args=(job,), daemon=True).start()
        return {"id": job["id"]}

    @app.post("/api/gta/engine/sa/library/set")
    def library_set(body: dict):
        """on: use the sounds for every car or not. model with use: leave one car with the sound of the game."""
        with lock:
            s = load_json(root / "settings.json", {})
            if body.get("on") is not None:
                s["library"] = bool(body["on"])
            if body.get("model") is not None:
                m = model_of(body["model"])
                s["skip"] = sorted({*s.get("skip", [])} - {m} if body.get("use", True) else {*s.get("skip", []), m})
            write(root / "settings.json", json.dumps(s).encode())
        return library_state()

    @app.get("/api/gta/engine/sa/library/credits")
    def library_credits():
        """The recordings with maker and licence. CC BY asks for these names wherever the sounds are shared."""
        return [{"credit": GL.credit(i), **{k: r[k] for k in ("title", "author", "licence", "page")}} for i, r in GL.load()["recordings"].items()]

    @app.get("/api/gta/engine/sa/job")
    def job_ep():
        return {k: v for k, v in job.items() if k in ("id", "model", "name", "source", "state", "log", "error", "roles", "got", "total")}

    @app.post("/api/gta/engine/sa/job/cancel")
    def cancel():
        job["cancel"] = True
        return {"ok": True}

    @app.get("/api/gta/engine/sa/demo.wav")
    def demo(model: int):
        m = model_of(model)
        if m not in demos:
            try:
                c = GL.load()["cars"].get(m)
                f = voices / f"{c['voice']}.mle" if c else None
                if not (root / f"{m}.mle").is_file() and f and f.is_file():
                    y = EP.demo(*GL.demo_of(EP.read_pack(f.read_bytes())[0], c))
                else:
                    y = EP.demo(*EP.read_pack(pack_of(m)))
            except EP.PackError:
                raise HTTPException(409, "het geluid van deze auto is beschadigd: maak het opnieuw") from None
            buf = io.BytesIO()
            with wave.open(buf, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(EP.RATE)
                w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
            while len(demos) > 3:
                demos.pop(next(iter(demos)))
            demos[m] = buf.getvalue()
        return Response(demos[m], media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/api/gta/engine/sa/settings")
    def settings(body: dict):
        """Settings of one car (model, idle_rpm, redline, top_speed in m/s, gears, volume_db, pops), or without a model the
        volume of the player's car and of traffic in percent, and real_pops and flames of sports cars on or off."""
        if body.get("model") is None:
            s = load_json(root / "settings.json", {})
            for k in ("volume", "traffic"):
                if k in body:
                    try:
                        s[k] = min(max(int(body[k]), 0), 200)
                    except (TypeError, ValueError):
                        raise HTTPException(400, f"{k} moet een getal zijn") from None
            for k in ("real_pops", "flames"):
                if k in body:
                    s[k] = bool(body[k])
            with lock:
                write(root / "settings.json", json.dumps(s).encode())
            return volumes()
        m = model_of(body["model"])
        layers, s = EP.read_pack(pack_of(m))
        for k, (lo, hi) in LIMITS.items():
            if body.get(k) is not None:
                try:
                    s[k] = float(body[k])
                except (TypeError, ValueError):
                    raise HTTPException(400, f"{k} moet een getal zijn") from None
                if not lo <= s[k] <= hi:
                    raise HTTPException(400, f"{k} moet tussen {lo:g} en {hi:g} liggen")
        if s["redline"] < 2.5 * s["idle_rpm"]:
            raise HTTPException(400, "het maximale toerental moet minstens 2,5 keer het stationaire toerental zijn")
        if str(body.get("gears")).isdigit() and int(body["gears"]) in GEARS and int(body["gears"]) != len(s["ratios"]):
            s["ratios"] = GEARS[int(body["gears"])]
        if body.get("top_speed") is not None:
            s["wheel_top"] = round(s["top_speed"] / .89, 2)
        if body.get("idle_rpm") is not None:
            layers = EP.spread_idle(layers, s["idle_rpm"])
        if body.get("idle_rpm") is not None or body.get("redline") is not None:
            s["launch_rpm"] = round(s["idle_rpm"] + .25 * (s["redline"] - s["idle_rpm"]))
        save_pack(m, EP.write_pack(layers, s))
        return {"model": m, **{k: s[k] for k in LIMITS}, "gears": len(s["ratios"])}

    @app.post("/api/gta/engine/sa/remove")
    def remove(body: dict):
        """Delete the sound of one car from ModLab. The game follows with the next install."""
        m = model_of(body.get("model"))
        with lock:
            for ext in (".mle", ".json"):
                (root / f"{m}{ext}").unlink(missing_ok=True)
            write(root / "deleted.json", json.dumps(sorted({*load_json(root / "deleted.json", []), m})).encode())
            demos.pop(m, None)
        return {"removed": m}

    # ------------------------------------------------------------------ the game
    def rel(a, f, p):
        rt = a.root(f)
        return p[len(rt):].lstrip("/") if rt else p

    def ours(cleo, g, st) -> list:
        """Every file of the synth in the game, as it is now or will be."""
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        return [G.join(cleo, n) for n in (SCRIPT_NAME, SCRIPT_NAME + ".off", DLL_NAME, LIST_NAME, INI_NAME, FLAMES_NAME, CARS_NAME)] + \
            [G.join(cleo, PACKS, n) for n in [*st["packs"].values(), *st["voices"].values()]] + [G.join(mods, PAK_NAME)]

    @app.post("/api/gta/engine/sa/install")
    def install(body: dict):
        """Put all sounds with the DLL, the script, the list and the silent bank into the game. dry_run is the default."""
        if not DLL.is_file() or not SCRIPT_SRC.is_file() or not FLAMES_SRC.is_file():
            raise HTTPException(500, "modlab_gta_engine.dll of het CLEO-script ontbreekt op de server (addons/gta-engine)")
        a, f, g, cleo = place()
        st = in_game(f, g, cleo)
        take_over(f, cleo, st)
        cars, lib = models(), shared()
        if not cars and not lib:
            raise HTTPException(409, "maak eerst het geluid van minstens één auto")
        use = sorted({c["voice"] for c in lib.values()})
        slot, own = silent_slot(), slot_banks(f, cleo, st)
        plan = {"dry_run": True, "cars": cars, "library": len(lib), "drop": sorted(m for m in st["packs"] if m not in cars), "cleo": cleo_ready(f, g)}
        if body.get("dry_run", True):
            return plan
        a.refuse_if_running(f, g)
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        v = volumes()
        todo = [(G.join(mods, PAK_NAME), silence(slot)), (G.join(cleo, DLL_NAME), DLL.read_bytes()),
                (G.join(cleo, INI_NAME), f"[engine]\r\nvolume={v['volume']}\r\ntraffic={v['traffic']}\r\npops={v['real_pops']:d}\r\nflames={v['flames']:d}\r\n".encode()),
                (G.join(cleo, LIST_NAME), mute_text({m: (*slot[1:], *own.get(m, data["models"][m])) for m in [*cars, *lib]}).encode()),
                (G.join(cleo, CARS_NAME), GL.cars_text(with_speeds(lib, names(f, g))).encode()),
                (G.join(cleo, FLAMES_NAME), FLAMES_SRC.read_bytes())]
        todo += [(G.join(cleo, PACKS, f"{m}.mle"), pack_of(m)) for m in cars] + [(G.join(cleo, PACKS, f"{n}.mle"), (voices / f"{n}.mle").read_bytes()) for n in use]
        todo.append((G.join(cleo, SCRIPT_NAME), SCRIPT_SRC.read_bytes()))       # last: without the script nothing happens
        with lock:
            man = a.backup([rel(a, f, p) for p in dict.fromkeys([p for p, _b in todo] + ours(cleo, g, st))],
                           f"Geluidsmotor installeren ({g['name']})")
            try:
                for p, blob in todo:
                    with G.open_write(f, p) as out:
                        out.write(blob)
                    if f.size(p) != len(blob):
                        raise HTTPException(502, f"controle mislukt: {p}")
                for p in [G.join(cleo, SCRIPT_NAME + ".off")] + [G.join(cleo, PACKS, st["packs"][m]) for m in plan["drop"]] + \
                        [G.join(cleo, PACKS, n) for k, n in st["voices"].items() if k not in use]:
                    if real := f.find(p):
                        f.remove(real)
            except BaseException:
                a.restore(man["id"], False)         # half an install is worse than none
                raise
            write(root / "settings.json", json.dumps({**load_json(root / "settings.json", {}), "slot": slot[0], "installed_volumes": v,
                                                             "installed_library": library_key() if lib else ""}).encode())
            (root / "deleted.json").unlink(missing_ok=True)
            for m in cars:
                write(root / f"{m}.json", json.dumps({**load_json(root / f"{m}.json", {}), "installed": digest(m)}, indent=1).encode())
        return dict(plan, dry_run=False, backup=man["id"])

    @app.post("/api/gta/engine/sa/toggle")
    def toggle(body: dict):
        """On and off: without the script the game uses its own engine sounds."""
        a, f, g, cleo = place()
        st = in_game(f, g, cleo)
        if not st["installed"]:
            raise HTTPException(404, "de geluidsmotor staat niet in de game")
        want = bool(body.get("enabled"))
        if want != st["enabled"]:
            a.refuse_if_running(f, g)
            old, new = (SCRIPT_NAME + ".off", SCRIPT_NAME) if want else (SCRIPT_NAME, SCRIPT_NAME + ".off")
            if real := f.find(G.join(cleo, new)):
                f.remove(real)
            f.rename(f.find(G.join(cleo, old)), G.join(cleo, new))
        return {"installed": True, "enabled": want}

    @app.post("/api/gta/engine/sa/restore")
    def restore():
        """Remove everything of the synth from the game, after a backup. The sounds stay in ModLab."""
        a, f, g, cleo = place()
        take_over(f, cleo, in_game(f, g, cleo))
        a.refuse_if_running(f, g)
        files = [p for p in ours(cleo, g, in_game(f, g, cleo)) + [G.join(cleo, n) for n in ("modlab-gta-engine.log", "modlab-gta-engine.busy")] if f.find(p)]
        if not files:
            return {"removed": 0, "backup": None}
        with lock:
            man = a.backup([rel(a, f, p) for p in files], f"Geluidsmotor weghalen ({g['name']})")
            for p in files:
                f.remove(f.find(p))
        return {"removed": len(files), "backup": man["id"]}

    C.gta_engine = type("GtaEngineApi", (), {"silent_slot": staticmethod(lambda: load_json(root / "settings.json", {}).get("slot"))})()
