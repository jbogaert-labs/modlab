"""Subplugin GTA Trilogy: geluidspakket voor San Andreas DE. Deel 2: een pakket als concept.

Een pakket is een naam met een lijst vervangingen, los van wat er in GTA Geluid klaarstaat. Pas bij 'Toepassen' gaan de
geluiden naar GTA Geluid; installeren in de game blijft de bestaande stap daar, met back-up.

  <data>/gta/soundpack/<game>/packs/<id>/
    pack.json   naam, bestanden, koppelingen (units), motorbanken (engines) en volume per groep
    src/<id>    de bestanden zoals ze zijn geüpload (nodig om opnieuw te bewerken)
    out/<x>.ogg het geluid zoals het in de game komt; dit is ook wat je beluistert, en Toepassen neemt het letterlijk over
    out/<x>.npy motorsample vóór het volume, zodat het volume later nog kan veranderen

Losse geluiden: één koppeling (unit) is één geluid, of links en rechts van hetzelfde schot. Die twee krijgen dezelfde
knip en dezelfde versterking. Of een geluid een loop is bepaalt de game, niet de gebruiker:
  - eenmalig: stilte vooraan weg, de aanslag op dezelfde plek als in het origineel, korte fade achteraan;
  - loop: stille randen weg en naadloos met gta_audio.make_loop.
Het volume volgt het origineel zoals het oor het hoort: bij een eenmalig geluid het luidste stukje, bij een loop het geheel.

Motorbanken: gta_bankrec maakt de samples, één bank tegelijk uit een wachtrij, en geeft ze via put() aan dit concept.

Toepassen verandert een bestaande vervanging alleen als de gebruiker dat voor die koppeling of motorbank aanvinkt. Een
koppeling of bank gaat altijd in zijn geheel of helemaal niet: een half vervangen motor of schot klinkt verkeerd.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath

import numpy as np
from fastapi import File, HTTPException, UploadFile
from fastapi.responses import Response

from plugins import gta_audio as A
from plugins import gta_bankfit as B
from plugins.gta_bankrec import ENGINES, TONE_LIMITS as TONE, RecError, _regions_from_body, sibling

ID = "gta_soundpack_draft"
NAME = "GTA Geluidspakket maken"
SCRIPT = ""
OPS = []

RATE = 44100
PACK_VERSION = 1
MAX_FILE = 100 << 20
MAX_FILES = 1000                # bestanden in één pakket
MAX_TOTAL = 4 << 30             # bytes in één pakket
MAX_PACKS = 100
MAX_LOOSE = 120.0               # seconden van een bestand voor een los geluid
AUDIO_EXT = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus", ".aif", ".aiff", ".wma"}
ROUND_DB = 6.0                  # zoveel mogen korte pieken afgerond worden om op volume te komen
MIN_SECONDS = 0.06
SIDES = {"l": "l", "left": "l", "links": "l", "r": "r", "right": "r", "rechts": "r"}


# ------------------------------------------------------------------ geluid bewerken
def read_audio(path, seconds: float = MAX_LOOSE) -> np.ndarray:
    """Bestand -> float32 [samples, 2] op 44,1 kHz, hoogstens `seconds`."""
    r = subprocess.run(["ffmpeg", "-v", "error", *A.FF_IN, "-i", str(path), "-t", str(seconds), "-vn", "-ac", "2", "-ar",
                        str(RATE), "-f", "f32le", "-"], capture_output=True, timeout=120)
    if r.returncode != 0 or len(r.stdout) < 8 * 32:
        raise A.WaveError("audio niet te lezen: " + r.stderr.decode("utf-8", "replace")[-200:].replace(str(path), "").strip())
    return np.frombuffer(r.stdout, dtype="<f4").reshape(-1, 2).copy()


def onset(x: np.ndarray, part: float = 0.02) -> int:
    """Eerste sample van het geluid zelf (standaard boven -34 dB van de piek)."""
    e = np.max(np.abs(x), axis=1)
    top = float(e.max()) if len(e) else 0.0
    return int(np.argmax(e > top * part)) if top > 1e-6 else 0


def attack(x: np.ndarray) -> int:
    """Plek van de aanslag: een kwart van de piek. Ogg Vorbis laat vlak voor een aanslag zacht geruis horen (pre-echo), dus
    de eerste hoorbare sample is daarvoor niet nauwkeurig genoeg."""
    return onset(x, 0.25)


def _ending(x: np.ndarray) -> int:
    """Einde van het geluid: na het laatste sample boven -60 dB van de piek."""
    e = np.max(np.abs(x), axis=1)
    top = float(e.max()) if len(e) else 0.0
    return len(x) - int(np.argmax(e[::-1] > top * 0.001)) if top > 1e-6 else len(x)


def one_shot(x: np.ndarray, lead: float, fade: bool = True) -> np.ndarray:
    """Stilte vooraan weg, met de aanslag op `lead` seconden (de plek in het origineel), en een korte fade achteraan."""
    hit, b, at = attack(x), _ending(x), int(round(lead * RATE))
    a = max(onset(x), hit - at)                     # wat er voor de aanslag klinkt, voor zover daar plaats voor is
    y = x[a:max(b, hit + 1)].copy()
    n = min(hit - a, int(0.002 * RATE))
    if n:                                           # geen tik waar het geluid begint
        y[:n] *= np.linspace(0, 1, n, endpoint=False, dtype=np.float32)[:, None]
    if fade:
        n = min(int(0.03 * RATE), len(y) // 4)
        if n:
            y[-n:] *= (0.5 + 0.5 * np.cos(np.linspace(0, np.pi, n, dtype=np.float32)))[:, None]
    y = np.concatenate([np.zeros((at - (hit - a), y.shape[1]), np.float32), y])
    short = int(MIN_SECONDS * RATE) - len(y)
    return np.concatenate([y, np.zeros((short, y.shape[1]), np.float32)]) if short > 0 else y


def seamless(x: np.ndarray, xf_ms: float) -> np.ndarray:
    """Naadloze loop zonder de stille randen."""
    y = x[onset(x):_ending(x)]
    if len(y) < int(0.1 * RATE):
        raise A.WaveError("stuk is korter dan 100 ms: te kort voor een loop")
    return A.make_loop(y, RATE, min(xf_ms, 1000 * len(y) / RATE / 4))


def heard(x: np.ndarray, rate: int, loop: bool) -> float:
    """Volume zoals het oor het hoort: van een loop het geheel, van een eenmalig geluid het luidste achtste van een seconde
    (anders telt een lange uitklank als 'stiller')."""
    out = []
    n = rate // 8
    for c in range(x.shape[1]):
        y = x[:, c]
        if loop:
            out.append(A.loudness(y, rate))
            continue
        if len(y) < n:
            y = np.concatenate([y, np.zeros(n - len(y), y.dtype)])
        out.append(max(A.loudness(y[i:i + n], rate) for i in range(0, len(y) - n + 1, max(1, n // 2))))
    return float(np.sqrt(np.mean(np.square(out))))


def match_level(x: np.ndarray, want: float, gain_db: float, loop: bool) -> tuple:
    """(geluid, tekort in dB): alle kanalen met dezelfde versterking naar het gewenste volume. Pieken worden hoogstens
    ROUND_DB afgerond; past het dan nog niet, dan blijft het geluid zachter."""
    have = heard(x, RATE, loop)
    if have < 1e-7:
        raise A.WaveError("dit geluid is stil")
    g = (want if want > 1e-6 else have) * 10 ** (gain_db / 20) / have
    peak = float(np.max(np.abs(x))) * g
    room = 0.98 * 10 ** (ROUND_DB / 20)
    lack = max(0.0, 20 * float(np.log10(peak / room))) if peak > 0 else 0.0
    y = x * g * 10 ** (-lack / 20)
    if float(np.max(np.abs(y))) > 0.98:
        over = np.abs(y) > 0.7
        y = np.where(over, np.sign(y) * (0.7 + 0.28 * np.tanh((np.abs(y) - 0.7) / 0.28)), y)
    return y.astype(np.float32), round(lack, 1)


# ------------------------------------------------------------------ bestandsnaam -> geluid
def tokens(name: str) -> list:
    name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    return [SIDES.get(w, w) for w in re.findall(r"[a-z]+|\d+", name.lower())]


def split_side(words: list) -> tuple:
    """(woorden zonder kant, 'l', 'r' of ''): alleen een kant aan het einde telt."""
    return (words[:-1], words[-1]) if len(words) > 1 and words[-1] in ("l", "r") else (words, "")


def pairs(sounds: list) -> dict:
    """{pad links: pad rechts} voor geluiden van één bank die alleen in 'l' en 'r' verschillen."""
    by = {}
    for s in sounds:
        words, side = split_side(s["label"].split())
        if side:
            by.setdefault((s["group"], " ".join(words)), {})[side] = s["path"]
    return {v["l"]: v["r"] for v in by.values() if len(v) == 2}


def _similar(a: list, b: list) -> float:
    if not a or not b:
        return 0.0
    rest, hit = list(b), 0
    for w in a:
        if w in rest:
            rest.remove(w)
            hit += len(w)
    return 2 * hit / (sum(map(len, a)) + sum(map(len, b)))


def suggest(files: list, sounds: list, taken=()) -> list:
    """Voorstel per bestand: [{file, file_right, path, path_right, score}]. files = [{id, name}]. Een nummer (S_012, met de
    banknaam als er meer banken zijn) wint van een naam; elk geluid wordt één keer voorgesteld."""
    right = pairs(sounds)
    rows, sides = [], {}
    for f in files:
        words = tokens(PurePosixPath(f["name"]).stem)
        rest, side = split_side(words)
        rows.append({"file": f["id"], "file_right": None, "words": rest, "stem": PurePosixPath(f["name"]).stem, "side": side})
        if side:
            sides.setdefault(tuple(rest), {})[side] = rows[-1]
    for s in sides.values():                                # twee bestanden: links en rechts van hetzelfde geluid
        if len(s) == 2:
            s["l"]["file_right"] = s["r"]["file"]
            rows.remove(s["r"])
    banks = {s["group"] for s in sounds}
    second = set(right.values())
    scored = []
    for i, r in enumerate(rows):
        m = r["number"] = re.search(r"(?<![a-z0-9])s[_ -]?(\d{1,3})(?:[_ -](start|loop))?(?![a-z0-9])", r["stem"].lower())
        for s in sounds:
            if s["path"] in taken or (s["path"] in second and not m):
                continue
            bank = tokens(s["group"].rpartition("/")[2])
            in_bank = len(banks) == 1 or all(w in r["words"] for w in bank)
            if m:
                name = f"s_{int(m.group(1)):03d}" + (f"_{m.group(2)}" if m.group(2) else "")
                score = 1.0 if in_bank and s["name"].lower() == name else 0.0
            else:
                label = split_side(tokens(s["label"]))[0]
                score = max(_similar(r["words"], label), _similar(r["words"], bank + label)) * 0.95
            if score >= 0.6:
                scored.append((-score, i, s["path"]))
    used, got = set(), {}
    for score, i, path in sorted(scored):
        if i not in got and path not in used:
            got[i] = path, -score
            used.add(path)
    by_path = {path: i for i, (path, _s) in got.items()}
    out, merged = [], set()
    for i, r in enumerate(rows):
        path, score = got.get(i, (None, 0))
        other = right.get(path)
        if r["number"] and other:           # een nummer wijst één geluid aan; heeft rechts ook een bestand, dan horen ze samen
            j = by_path.get(other)
            if j is not None and not r["file_right"]:
                r["file_right"] = rows[j]["file"]
                merged.add(j)
            else:
                other = None
        out.append({"file": r["file"], "file_right": r["file_right"], "path": path, "path_right": other, "score": round(score, 2)})
    return [x for i, x in enumerate(out) if i not in merged]


# ------------------------------------------------------------------ voorbeeld van een motor
def varispeed(x: np.ndarray, speed: np.ndarray) -> np.ndarray:
    """Loop x afspelen met een wisselende snelheid (1 = zoals opgenomen), één waarde per uitvoersample."""
    pos = np.concatenate([[0.0], np.cumsum(speed[:-1])]) % len(x)
    return np.interp(pos, np.arange(len(x) + 1), np.append(x, x[0])).astype(np.float32)


def join(parts: list, ms: float = 70.0) -> np.ndarray:
    """Stukken achter elkaar met een korte overgang."""
    out = np.zeros(0, np.float32)
    for p in parts:
        n = min(int(RATE * ms / 1000), len(out) // 2, len(p) // 2)
        if n:
            w = np.sqrt(np.linspace(0, 1, n, dtype=np.float32))
            out = np.concatenate([out[:-n], out[-n:] * w[::-1] + p[:n] * w, p[n:]])
        else:
            out = np.concatenate([out, p])
    return out


def engine_demo(s: dict) -> np.ndarray:
    """Voorbeeld van een motorbank: het toerental loopt op en daalt. s = {'accel', 'cruise', 'decel', 'rev', 'idle'}: mono op
    44,1 kHz (cruise mag (start, loop) zijn). Een benadering: hoe de game de samples precies mengt is niet bekend."""
    def glide(x, *points):
        t = np.arange(int(points[-1][0] * RATE)) / RATE
        return varispeed(x, np.interp(t, [p[0] for p in points], [p[1] for p in points]))
    idle = s.get("idle")
    rest = [glide(idle, (0, 1), (1.5, 1))] if idle is not None else []
    if s.get("accel") is not None:
        accel = s["accel"][:8 * RATE]
        mid = [accel, accel]
        if s.get("cruise") is not None:
            start, loop = s["cruise"] if isinstance(s["cruise"], tuple) else (None, s["cruise"])
            mid += ([start] if start is not None else []) + [glide(loop, (0, 0.97), (2.5, 1.04))]
        if s.get("decel") is not None:
            mid.append(s["decel"][:6 * RATE])
        return join(rest + mid + rest)
    if s.get("rev") is not None:
        return join(rest + [glide(s["rev"], (0, 0.55), (2.2, 1.25), (2.8, 1.25), (5, 0.55))] + rest, 150)
    raise A.WaveError("van deze bank is niet bekend waar de game elk geluid voor gebruikt")


# ------------------------------------------------------------------ plugin
def register(app, C):
    root = C.DATA / "gta" / "soundpack"
    lock = threading.RLock()
    job = {}                    # de laatste taak: losse geluiden bewerken of motorbanken vullen, één tegelijk

    def audio():
        if not getattr(C, "gta_audio", None):
            raise HTTPException(503, "GTA Geluid-plugin niet geladen")
        return C.gta_audio

    def inv():
        if not getattr(C, "gta_soundpack", None):
            raise HTTPException(503, "GTA Geluidspakket-plugin niet geladen")
        return C.gta_soundpack

    # -------------------------------------------------------------- bewaren
    def packs_dir(k):
        d = root / inv().game(k) / "packs"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def pack_dir(k, pid):
        d = packs_dir(k) / pid if re.fullmatch(r"[0-9a-f]{12}", str(pid)) else None
        if not d or not (d / "pack.json").is_file():
            raise HTTPException(404, "pakket niet gevonden")
        return d

    def load(k, pid):
        return json.loads((pack_dir(k, pid) / "pack.json").read_text(encoding="utf-8"))

    def save(k, p):
        p["changed"] = time.time()
        f = packs_dir(k) / p["id"] / "pack.json"
        tmp = f.with_suffix(".part")
        tmp.write_text(json.dumps(p, indent=1), encoding="utf-8")
        tmp.replace(f)

    def out_file(k, pid, path, ext=".ogg"):
        return packs_dir(k) / pid / "out" / (hashlib.sha1(path.encode()).hexdigest()[:16] + ext)

    def busy(pid=None):
        return job.get("state") == "running" and pid in (None, job["pack"])

    def refuse_busy(pid=None):
        if busy(pid):
            raise HTTPException(409, "er loopt al een taak voor een geluidspakket: wacht tot die klaar is of stop hem")

    def clean_name(v):
        name = " ".join(str(v or "").split())[:80]
        if not name:
            raise HTTPException(400, "geef het pakket een naam")
        return name

    def number(v, lo, hi, what, default=0.0):
        try:
            x = float(default if v in (None, "") else v)
        except (TypeError, ValueError):
            raise HTTPException(400, f"{what} moet een getal zijn") from None
        if not lo <= x <= hi:
            raise HTTPException(400, f"{what} moet tussen {lo:g} en {hi:g} liggen")
        return x

    def drop_sound(k, p, path):
        for ext in (".ogg", ".npy"):
            out_file(k, p["id"], path, ext).unlink(missing_ok=True)

    def drop_unit(k, p, uid):
        for t in p["units"].pop(uid)["targets"]:
            drop_sound(k, p, t["path"])

    def group_gain(p, group):
        return float(p["gains"].get(group, 0.0))

    def public_job():
        return {x: job[x] for x in ("state", "kind", "pack", "done", "total", "errors", "error", "now", "log")} if job else None

    # -------------------------------------------------------------- losse geluiden bewerken
    def loops(k, path):
        if path.lower().endswith("_loop.uexp"):
            return True
        try:
            return bool(audio().looping(k, path))
        except HTTPException:
            raise
        except Exception:   # noqa: BLE001 - onbekende opbouw: dan is ook vervangen niet mogelijk, en dat geeft de melding
            return False

    def make_unit(k, p, u):
        """Bewerk één koppeling en bewaar het resultaat in out/. Verandert u (state, why, en per doel de gegevens)."""
        a = audio()
        orig = [a.original_audio(k, t["path"]) for t in u["targets"]]
        kinds = {loops(k, t["path"]) for t in u["targets"]}
        if len(kinds) > 1:
            raise A.WaveError("links en rechts zijn niet allebei een loop: koppel ze apart")
        loop = kinds.pop()
        src = {f: read_audio(packs_dir(k) / p["id"] / "src" / f) for f in {t["file"] for t in u["targets"]}}
        cols = []                               # per doel de kanalen, daarna alles samen knippen en versterken
        for t, (_x, _r, ch) in zip(u["targets"], orig):
            x = src[t["file"]]
            if t["channel"] == "mix":
                cols.append(x if ch == 2 else x.mean(axis=1, keepdims=True))
            else:
                cols.append(x[:, [0 if t["channel"] == "left" else 1]])
        n = max(map(len, cols))
        x = np.concatenate([np.pad(c, ((0, n - len(c)), (0, 0))) for c in cols], axis=1)
        s, e = int(u["start"] * RATE), int(u["end"] * RATE) if u["end"] else n
        x = x[s:e]
        if len(x) < RATE // 100:
            raise A.WaveError("het gekozen stuk valt buiten het bestand")
        if loop:
            y = seamless(x, u["xf_ms"])
        else:
            lead = min(attack(o[0]) / o[1] for o in orig)
            y = one_shot(x, lead, fade=not u["targets"][0]["path"].lower().endswith("_start.uexp"))
        want = float(np.sqrt(np.mean([heard(o[0], o[1], loop) ** 2 for o in orig])))
        y, lack = match_level(y, want, u["gain_db"] + group_gain(p, u["group"]), loop)
        at, res = 0, []
        for t, c, (_x, _r, ch) in zip(u["targets"], cols, orig):
            part = y[:, at:at + c.shape[1]]
            at += c.shape[1]
            if part.shape[1] != ch:
                part = np.repeat(part.mean(axis=1, keepdims=True), ch, axis=1)
            ogg, q = a.replace_samples(k, t["path"], part, "", match=False, rate=RATE, render=True)
            res.append((t, ogg, q))
        for t, ogg, q in res:
            f = out_file(k, p["id"], t["path"])
            f.write_bytes(ogg)
            t.update(bytes=len(ogg), quality=q, seconds=round(len(y) / RATE, 3))
        u.update(state="ok", why=None, loop=loop, lack_db=lack)

    def level_take(k, p, bank, path, e, s):
        """Motorsample uit out/<x>.npy op volume brengen en coderen."""
        x = np.load(out_file(k, p["id"], path, ".npy"), allow_pickle=False).astype(np.float32) * s["scale"]
        ogg, q = audio().replace_samples(k, path, x, "", gain_db=s["base_db"] + e["gain_db"] + group_gain(p, "engines"),
                                         rate=RATE, engine=True, ref_path=s["ref"], render=True)
        out_file(k, p["id"], path).write_bytes(ogg)
        s.update(bytes=len(ogg), quality=q, seconds=round(len(x) / RATE, 3))

    def make_run(k, pid, units, banks, j):
        """Taak: koppelingen en het volume van motorbanken (opnieuw) maken."""
        p = load(k, pid)
        todo = [("unit", u) for u in units if u in p["units"]]
        todo += [("bank", b) for b in banks if p["engines"].get(b, {}).get("sounds")]
        j["total"] = len(todo)
        paths = [t["path"] for kind, u in todo if kind == "unit" for t in p["units"][u]["targets"]]
        audio().preload(k, paths)
        for kind, key in todo:
            if j["cancel"]:
                break
            thing = p["units"][key] if kind == "unit" else p["engines"][key]
            try:
                if kind == "unit":
                    j["now"] = p["files"][thing["targets"][0]["file"]]["name"]
                    make_unit(k, p, thing)
                else:
                    j["now"] = key
                    for path, s in thing["sounds"].items():
                        level_take(k, p, key, path, thing, s)
            except Exception as ex:  # noqa: BLE001 - één geluid mag de rest niet stoppen
                why = str(getattr(ex, "detail", "") or ex)[:300] or type(ex).__name__
                j["errors"] += 1
                if kind == "unit":
                    thing.update(state="error", why=why)
                    for t in thing["targets"]:
                        drop_sound(k, p, t["path"])
                else:
                    thing.update(state="error", error=why)
            j["done"] += 1
            with lock:
                save(k, p)

    # -------------------------------------------------------------- motorbanken vullen
    def fill_run(k, pid, banks, j):
        """Taak: de motorbanken in de wachtrij na elkaar. gta_bankrec maakt de samples, wij bewaren ze pas als de hele bank
        gelukt is."""
        rec = getattr(C, "gta_bankrec", None)
        if not rec:
            raise HTTPException(503, "GTA Bank uit opname-plugin niet geladen")
        j["total"] = len(banks)
        for bank in banks:
            if j["cancel"]:
                break
            p = load(k, pid)
            e = p["engines"].get(bank)
            if not e:
                continue
            j["now"] = bank
            e.update(state="running", error=None)
            save(k, p)
            takes, videos = {}, []

            def put(_k, path, x, source, gain_db=0.0, extra=None, ref_path=None, loop=False, **_kw):
                if j["cancel"]:
                    raise RecError("geannuleerd")
                ogg, q = audio().replace_samples(k, path, x, "", gain_db=gain_db + e["gain_db"] + group_gain(p, "engines"),
                                                 rate=RATE, engine=True, ref_path=ref_path, render=True)
                x = np.asarray(x, np.float32)
                scale = (float(np.max(np.abs(x))) or 1.0) / 32767
                takes[path] = ogg, np.round(x / scale).astype("<i2"), {
                    "bytes": len(ogg), "quality": q, "seconds": round(len(x) / RATE, 3), "scale": scale, "base_db": gain_db,
                    "ref": ref_path, "loop": bool(loop), "rpm": ((extra or {}).get("bankrec") or {}).get("rpm")}
                return {"bytes": len(ogg), "max": A.LONG_MAX, "quality": q}
            body = {**{x: e[x] for x in ("cylinders", "engine", "semitones", *TONE)}, "bank": bank, "long": True}
            todo = [bank] + ([sibling(bank)] if e["both"] and sibling(bank) else [])
            try:
                if e["file"]:
                    try:
                        got = rec.add_recording(packs_dir(k) / pid / "src" / e["file"], p["files"][e["file"]]["name"])
                    except RecError as ex:
                        raise HTTPException(400, str(ex)) from None
                    for b in todo:
                        if audio().bank_sounds(k, b):
                            fit = rec.fill(k, {**body, "bank": b, "id": got["id"], "regions": e["regions"]}, put)
                            j["log"] = [{"nl": f"{b}: {fit['replaced']} samples", "en": f"{b}: {fit['replaced']} samples"}]
                else:
                    r = start_when_free(rec, k, {**body, "name": e["name"], "make": e["make"], "wish": e["wish"],
                                                 "both": e["both"]}, put, j)
                    while r["state"] == "running":
                        if j["cancel"]:
                            r["cancel"] = True
                        j["log"] = r["log"][-6:]
                        time.sleep(0.2)
                    videos = [v for v in r.get("videos", []) if v.get("check") == "ok"][:2]
                    if r["state"] != "done":
                        raise HTTPException(400, r.get("error") or "mislukt")
                if j["cancel"]:
                    raise HTTPException(400, "geannuleerd")
                if not any(path.rsplit("/", 1)[0].endswith("/" + bank) for path in takes):
                    raise HTTPException(400, "geen enkel sample van deze bank kon gemaakt worden")
                err = None
            except Exception as ex:  # noqa: BLE001 - de volgende bank gaat gewoon door
                err = str(getattr(ex, "detail", "") or ex)[:300] or type(ex).__name__
                j["errors"] += 1
            with lock:
                p = load(k, pid)
                e = p["engines"].get(bank)
                if e and err:
                    e.update(state="stopped" if j["cancel"] else "error", error=None if j["cancel"] else err)
                elif e:
                    e["videos"] = videos
                    for b in todo:
                        mine = {path: t for path, t in takes.items() if path.rsplit("/", 1)[0].endswith("/" + b)}
                        if not mine:
                            continue
                        for old in p["engines"].get(b, {}).get("sounds", {}):
                            drop_sound(k, p, old)
                        for path, (ogg, raw, _s) in mine.items():
                            out_file(k, pid, path).write_bytes(ogg)
                            np.save(out_file(k, pid, path, ".npy"), raw, allow_pickle=False)
                        p["engines"][b] = {**e, "both": e["both"] and b == bank, "from": None if b == bank else bank,
                                           "state": "ok", "error": None, "sounds": {path: t[2] for path, t in mine.items()}}
                save(k, p)
            j["done"] += 1

    def start_when_free(rec, k, body, put, j):
        """gta_bankrec doet één automatische taak tegelijk; loopt er al een (van de gebruiker), dan wachten we."""
        while True:
            try:
                return rec.start_auto(k, body, put)
            except HTTPException as ex:
                if ex.status_code != 409 or j["cancel"]:
                    raise
            j["log"] = [{"nl": "wacht op een andere automatische audiomod", "en": "waiting for another automatic audio mod"}]
            time.sleep(1.0)

    def start(kind, k, pid, fn, *args):
        """Start een achtergrondtaak; er loopt er hoogstens één."""
        with lock:
            refuse_busy()
            job.clear()
            job.update(state="running", kind=kind, pack=pid, done=0, total=0, errors=0, error=None, now=None, log=[], cancel=False)
        j = job

        def run():
            try:
                fn(k, pid, *args, j)
                j["state"] = "cancelled" if j["cancel"] else "done"
            except Exception as ex:  # noqa: BLE001 - de taak mag de server niet laten vallen
                j["error"] = str(getattr(ex, "detail", "") or ex)[:300] or type(ex).__name__
                j["state"] = "error"
        threading.Thread(target=run, daemon=True).start()

    # -------------------------------------------------------------- overzicht
    def view(k, p):
        """Pakket voor de pagina. Een motorbank die nog in de rij stond toen ModLab stopte, is gestopt."""
        d = packs_dir(k) / p["id"]
        rep = audio().replaced(k)
        info = {x["path"]: x for x in inv().renewable(k)}
        cars = inv().vehicles(k)

        def target(path):
            x = info.get(path)
            return {"path": path, "bank": x["group"] if x else "", "name": x["name"] if x else path.rsplit("/", 1)[-1],
                    "label": x["label"] if x else "", "missing": not x, "replaced": path in rep}
        units = [{**u, "id": uid, "targets": [{**t, **target(t["path"])} for t in u["targets"]]} for uid, u in p["units"].items()]
        units.sort(key=lambda u: (u["group"], u["targets"][0]["path"]))
        engines = []
        for bank, e in sorted(p["engines"].items()):
            state = e["state"] if e["state"] not in ("queued", "running") or busy(p["id"]) else "stopped"
            engines.append({**e, "state": state, "bank": bank, "vehicles": [v["label"] for v in cars.get(bank.upper(), [])],
                            "demo": any(B.sa_role(bank, x.rsplit("/", 1)[-1]) in ("accel", "rev") for x in e["sounds"]),
                            "sounds": [{"path": x, **target(x), "seconds": s["seconds"], "rpm": s["rpm"],
                                        "role": B.sa_role(bank, x.rsplit("/", 1)[-1])} for x, s in sorted(e["sounds"].items())]})
        used = {t["file"] for u in p["units"].values() for t in u["targets"]} | {e["file"] for e in p["engines"].values()}
        return {"id": p["id"], "name": p["name"], "created": p["created"], "changed": p["changed"], "gains": p["gains"],
                "files": [{"id": i, **f, "used": i in used} for i, f in p["files"].items()], "units": units, "engines": engines,
                "bytes": sum(x.stat().st_size for x in d.rglob("*") if x.is_file()), "job": public_job()}

    # -------------------------------------------------------------- endpoints: pakketten en bestanden
    base = "/api/gta/soundpack/{k}/packs"

    @app.get(base)
    def packs(k: str):
        out = []
        for d in packs_dir(k).iterdir():
            try:
                p = json.loads((d / "pack.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            out.append({"id": p["id"], "name": p["name"], "changed": p["changed"], "units": len(p["units"]),
                        "engines": len(p["engines"])})
        return {"packs": sorted(out, key=lambda x: -x["changed"]), "job": public_job()}

    @app.post(base)
    def create(k: str, body: dict):
        name = clean_name(body.get("name"))
        with lock:
            if sum(1 for _ in packs_dir(k).iterdir()) >= MAX_PACKS:
                raise HTTPException(400, f"er zijn al {MAX_PACKS} pakketten: verwijder er eerst een")
            p = {"v": PACK_VERSION, "id": secrets.token_hex(6), "name": name, "created": time.time(), "files": {},
                 "units": {}, "engines": {}, "gains": {}}
            for sub in ("src", "out"):
                (packs_dir(k) / p["id"] / sub).mkdir(parents=True)
            save(k, p)
        return view(k, p)

    @app.get(base + "/{pid}")
    def get_pack(k: str, pid: str):
        return view(k, load(k, pid))

    @app.post(base + "/{pid}/rename")
    def rename(k: str, pid: str, body: dict):
        with lock:
            refuse_busy(pid)
            p = load(k, pid)
            p["name"] = clean_name(body.get("name"))
            save(k, p)
        return view(k, p)

    @app.post(base + "/{pid}/delete")
    def delete(k: str, pid: str):
        with lock:
            refuse_busy(pid)
            shutil.rmtree(pack_dir(k, pid))
        return {"ok": True}

    def keep_file(k, p, stream, name, left):
        """Bewaar één geüpload bestand: {id, name} of {name, why}. left = bytes die nog in het pakket passen."""
        name = PurePosixPath(str(name or "").replace("\\", "/")).name[-120:]
        if PurePosixPath(name).suffix.lower() not in AUDIO_EXT:
            return {"name": name, "why": "geen geluidsbestand"}
        fid, h, n = secrets.token_hex(8), hashlib.sha256(), 0
        dst = packs_dir(k) / p["id"] / "src" / fid
        try:
            with open(dst, "wb") as f:
                while chunk := stream.read(1 << 20):
                    n += len(chunk)
                    if n > MAX_FILE:
                        raise A.WaveError(f"bestand is groter dan {MAX_FILE >> 20} MB")
                    if n > left:
                        raise A.WaveError("het pakket is vol")
                    h.update(chunk)
                    f.write(chunk)
            same = next((i for i, x in p["files"].items() if x["sha256"] == h.hexdigest()), None)
            if same:
                dst.unlink()
                return {"id": same, "name": p["files"][same]["name"], "again": True}
            x = read_audio(dst)
        except (A.WaveError, OSError, RuntimeError, zipfile.BadZipFile, subprocess.SubprocessError, NotImplementedError,
                EOFError, ValueError) as e:
            dst.unlink(missing_ok=True)
            return {"name": name, "why": str(e)[:200] or type(e).__name__}
        p["files"][fid] = {"name": name, "sha256": h.hexdigest(), "bytes": n, "seconds": round(len(x) / RATE, 3),
                           "stereo": bool(np.max(np.abs(x[:, 0] - x[:, 1])) > 1e-4), "at": time.time()}
        return {"id": fid, "name": name}

    @app.post(base + "/{pid}/files")
    def upload(k: str, pid: str, files: list[UploadFile] = File(...)):
        """Een of meer geluidsbestanden, of een zip ermee. Een onleesbaar bestand stopt de rest niet."""
        out = []
        with lock:
            refuse_busy(pid)
            p = load(k, pid)

            def add(stream, name):
                if len(p["files"]) >= MAX_FILES:
                    out.append({"name": str(name)[-120:], "why": f"een pakket kan {MAX_FILES} bestanden bevatten"})
                    return
                out.append(keep_file(k, p, stream, name, MAX_TOTAL - sum(x["bytes"] for x in p["files"].values())))
            for up in files:
                if not (up.filename or "").lower().endswith(".zip"):
                    add(up.file, up.filename)
                    continue
                try:
                    with zipfile.ZipFile(up.file) as z:
                        members = [m for m in z.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/")
                                   and PurePosixPath(m.filename).suffix.lower() in AUDIO_EXT]
                        if not members or len(members) > MAX_FILES:
                            raise A.WaveError("geen geluidsbestanden in deze zip" if not members else
                                              f"meer dan {MAX_FILES} bestanden in deze zip")
                        for m in members:           # alleen de naam telt; het pad uit de zip wordt nergens gebruikt
                            try:
                                with z.open(m) as s:
                                    add(s, m.filename)
                            except (RuntimeError, NotImplementedError, zipfile.BadZipFile) as e:
                                out.append({"name": m.filename[-120:], "why": str(e)[:200]})
                except (zipfile.BadZipFile, A.WaveError) as e:
                    out.append({"name": (up.filename or "")[-120:],
                                "why": str(e) if isinstance(e, A.WaveError) else "geen leesbare zip"})
            save(k, p)
        return {"files": out, "pack": view(k, p)}

    @app.post(base + "/{pid}/files/delete")
    def delete_files(k: str, pid: str, body: dict):
        """Bestanden weghalen die nergens gebruikt worden."""
        with lock:
            refuse_busy(pid)
            p = load(k, pid)
            used = {t["file"] for u in p["units"].values() for t in u["targets"]} | {e["file"] for e in p["engines"].values()}
            for fid in body.get("files") or []:
                if fid in p["files"] and fid not in used:
                    del p["files"][fid]
                    (packs_dir(k) / pid / "src" / fid).unlink(missing_ok=True)
            save(k, p)
        return view(k, p)

    def ogg_response(data):
        return Response(data, media_type="audio/ogg", headers={"Cache-Control": "no-store"})

    @app.get(base + "/{pid}/source.ogg")
    def source_ogg(k: str, pid: str, file: str):
        """De eerste halve minuut van een geüpload bestand."""
        if file not in load(k, pid)["files"]:
            raise HTTPException(404, "bestand niet gevonden")
        try:
            return ogg_response(A.encode_fit(read_audio(packs_dir(k) / pid / "src" / file, 30), RATE, 8 << 20)[0])
        except A.WaveError as e:
            raise HTTPException(400, str(e)) from None

    # -------------------------------------------------------------- endpoints: losse geluiden
    def loose(k, group=None):
        return [x for x in inv().renewable(k) if x["kind"] != "engines" and group in (None, x["kind"])]

    @app.get(base + "/{pid}/targets")
    def targets(k: str, pid: str, group: str):
        """De losse geluiden van een groep waaraan je een bestand kunt koppelen."""
        p, rep = load(k, pid), audio().replaced(k)
        used = {t["path"]: u for u, x in p["units"].items() for t in x["targets"]}
        items = loose(k, group)
        right = pairs(items)
        return {"group": group, "sounds": [
            {"path": x["path"], "bank": x["group"], "name": x["name"], "label": x["label"], "readable": x["readable"],
             "loop": (x["info"] or {}).get("loop"), "seconds": (x["info"] or {}).get("duration"), "right": right.get(x["path"]),
             "unit": used.get(x["path"]), "replaced": x["path"] in rep} for x in items]}

    @app.post(base + "/{pid}/suggest")
    def suggestions(k: str, pid: str, body: dict):
        """Voorstel op bestandsnaam voor de bestanden die nog nergens aan gekoppeld zijn. Verandert niets."""
        p = load(k, pid)
        used = {t["file"] for u in p["units"].values() for t in u["targets"]} | {e["file"] for e in p["engines"].values()}
        want = body.get("files")
        files = [{"id": i, "name": f["name"]} for i, f in p["files"].items() if (i in want if isinstance(want, list) else i not in used)]
        taken = {t["path"] for u in p["units"].values() for t in u["targets"]}
        return {"links": suggest(files, [x for x in loose(k, str(body.get("group") or "")) if x["readable"]], taken)}

    @app.post(base + "/{pid}/link")
    def link(k: str, pid: str, body: dict):
        """Koppel bestanden aan geluiden: links = [{file, path, file_right?, path_right?}]. path_right = het rechterkanaal van
        hetzelfde schot, uit file_right of uit het rechterkanaal van file. Daarna worden ze meteen bewerkt."""
        rows = body.get("links")
        if not isinstance(rows, list) or not rows or len(rows) > MAX_FILES or not all(isinstance(r, dict) for r in rows):
            raise HTTPException(400, "geef een lijst met koppelingen")
        known = {x["path"]: x for x in loose(k)}
        with lock:
            refuse_busy()
            p = load(k, pid)
            new, seen = [], set()
            for r in rows:
                paths = [r.get("path")] + ([r["path_right"]] if r.get("path_right") else [])
                files = [r.get("file")] + ([r["file_right"]] if r.get("file_right") else [])
                if any(not isinstance(x, str) or x not in known for x in paths):
                    raise HTTPException(400, "onbekend geluid, of een geluid dat origineel blijft")
                if any(x not in p["files"] for x in files):
                    raise HTTPException(404, "bestand niet gevonden")
                if len(files) > len(paths):
                    raise HTTPException(400, "bij een rechterbestand hoort ook een rechtergeluid")
                if len(set(paths)) < len(paths) or seen & set(paths):
                    raise HTTPException(400, "een geluid kan maar één bestand krijgen")
                seen |= set(paths)
                chan = ["mix"] * len(paths) if len(files) == len(paths) else ["left", "right"]
                new.append({"group": known[paths[0]]["kind"], "start": 0.0, "end": 0.0, "gain_db": 0.0, "xf_ms": 80.0,
                            "state": "new", "why": None, "loop": None, "lack_db": 0.0,
                            "targets": [{"path": x, "file": files[min(i, len(files) - 1)], "channel": chan[i]}
                                        for i, x in enumerate(paths)]})
            for uid in [u for u, x in p["units"].items() if seen & {t["path"] for t in x["targets"]}]:
                drop_unit(k, p, uid)                # een nieuwe koppeling komt in de plaats van de oude
            ids = []
            for u in new:
                ids.append(secrets.token_hex(6))
                p["units"][ids[-1]] = u
            save(k, p)
            start("sounds", k, pid, make_run, ids, [])
        return view(k, p)

    @app.post(base + "/{pid}/unit")
    def set_unit(k: str, pid: str, body: dict):
        """Knippunten (start, end in s; end 0 = tot het einde), extra volume en de overgang van een loop."""
        with lock:
            refuse_busy()
            p = load(k, pid)
            u = p["units"].get(str(body.get("id")))
            if not u:
                raise HTTPException(404, "koppeling niet gevonden")
            s = number(body.get("start"), 0, MAX_LOOSE, "begin", u["start"])
            e = number(body.get("end"), 0, MAX_LOOSE, "einde", u["end"])
            if e and e <= s:
                raise HTTPException(400, "het begin moet voor het einde liggen")
            u.update(start=s, end=e, gain_db=number(body.get("gain_db"), -24, 24, "volume", u["gain_db"]),
                     xf_ms=number(body.get("xf_ms"), 5, 500, "overgang", u["xf_ms"]))
            save(k, p)
            start("sounds", k, pid, make_run, [str(body["id"])], [])
        return view(k, p)

    @app.post(base + "/{pid}/retry")
    def retry(k: str, pid: str):
        """Koppelingen die nog niet of niet goed bewerkt zijn opnieuw proberen."""
        with lock:
            refuse_busy()
            p = load(k, pid)
            todo = [i for i, u in p["units"].items() if u["state"] != "ok"]
            if not todo:
                raise HTTPException(400, "alles is al bewerkt")
            start("sounds", k, pid, make_run, todo, [])
        return view(k, p)

    @app.post(base + "/{pid}/gain")
    def set_gain(k: str, pid: str, body: dict):
        """Volume van een hele groep bijregelen ten opzichte van het origineel."""
        db = number(body.get("db"), -24, 24, "volume")
        group = str(body.get("group") or "")
        with lock:
            refuse_busy()
            p = load(k, pid)
            units = [i for i, u in p["units"].items() if u["group"] == group]
            banks = [b for b, e in p["engines"].items() if e["sounds"]] if group == "engines" else []
            if not units and not banks:
                raise HTTPException(400, "van deze groep zit nog niets in het pakket")
            p["gains"][group] = db
            save(k, p)
            start("sounds", k, pid, make_run, units, banks)
        return view(k, p)

    @app.post(base + "/{pid}/remove")
    def remove(k: str, pid: str, body: dict):
        """Koppelingen (units) of motorbanken (banks) uit het concept halen."""
        with lock:
            refuse_busy(pid)
            p = load(k, pid)
            for uid in body.get("units") or []:
                if uid in p["units"]:
                    drop_unit(k, p, uid)
            for bank in body.get("banks") or []:
                for path in p["engines"].pop(bank, {}).get("sounds", {}):
                    drop_sound(k, p, path)
            save(k, p)
        return view(k, p)

    # -------------------------------------------------------------- endpoints: motoren
    @app.get(base + "/{pid}/banks")
    def engine_banks(k: str, pid: str):
        """Motorbanken van de game, met wie ze gebruikt."""
        load(k, pid)
        cars, rep = inv().vehicles(k), audio().replaced(k)
        out = {}
        for x in inv().renewable(k):
            if x["kind"] == "engines":
                b = out.setdefault(x["group"], {"bank": x["group"], "replaced": 0,
                                                "vehicles": [v["label"] for v in cars.get(x["group"].upper(), [])]})
                b["replaced"] += x["path"] in rep
        return {"banks": sorted(out.values(), key=lambda b: b["bank"])}

    @app.post(base + "/{pid}/engines")
    def fill_engines(k: str, pid: str, body: dict):
        """Motorbanken na elkaar vullen in het concept: banks = [{bank, cylinders, name of file, ...}]."""
        rows = body.get("banks")
        if not isinstance(rows, list) or not rows or len(rows) > 100 or not all(isinstance(r, dict) for r in rows):
            raise HTTPException(400, "geef een lijst met motorbanken")
        known = {x["group"] for x in inv().renewable(k) if x["kind"] == "engines"}
        asked = [str(r.get("bank") or "") for r in rows]
        if len(set(asked)) < len(asked):
            raise HTTPException(400, "elke motorbank kan maar één keer in de lijst")
        with lock:
            refuse_busy()
            p = load(k, pid)
            for bank, r in zip(asked, rows):
                if bank not in known:
                    raise HTTPException(404, f"motorbank {bank[:60]} niet gevonden in deze game")
                name = " ".join(str(r.get("name") or "").split())[:100]
                fid = r.get("file") or None
                if fid and fid not in p["files"]:
                    raise HTTPException(404, "bestand niet gevonden")
                if not fid and len(name) < 3:
                    raise HTTPException(400, "geef de naam van de echte auto (merk, model, motor) of kies een opname")
                engine = str(r.get("engine") or "petrol")
                if engine not in ENGINES:
                    raise HTTPException(400, "motortype moet petrol, diesel of highrev zijn")
                old = p["engines"].get(bank, {})
                p["engines"][bank] = {
                    "name": name, "file": fid, "make": " ".join(str(r.get("make") or "").split())[:40],
                    "wish": " ".join(str(r.get("wish") or "").split())[:200],
                    "regions": _regions_from_body(r.get("regions")),
                    "cylinders": int(number(r.get("cylinders"), 1, 16, "aantal cilinders")), "engine": engine,
                    "semitones": number(r.get("semitones"), -24, 24, "halve tonen"),
                    **{x: number(r.get(x), 0, top, x) for x, top in TONE.items()},
                    # staat de andere bank van dit paar zelf in de lijst, dan krijgt die zijn eigen auto
                    "both": bool(r.get("both", True)) and sibling(bank) not in asked, "from": None, "gain_db": old.get("gain_db", 0.0),
                    "state": "queued", "error": None, "videos": [], "sounds": old.get("sounds", {})}
            save(k, p)
            start("engines", k, pid, fill_run, asked)
        return view(k, p)

    @app.post(base + "/{pid}/engine-gain")
    def engine_gain(k: str, pid: str, body: dict):
        """Volume van één motorbank bijregelen."""
        with lock:
            refuse_busy()
            p = load(k, pid)
            e = p["engines"].get(str(body.get("bank")))
            if not e or not e["sounds"]:
                raise HTTPException(404, "motorbank niet gevonden in dit pakket")
            e["gain_db"] = number(body.get("gain_db"), -24, 24, "volume")
            save(k, p)
            start("sounds", k, pid, make_run, [], [str(body["bank"])])
        return view(k, p)

    @app.get(base + "/{pid}/job")
    def job_status(k: str, pid: str):
        load(k, pid)
        return {"job": public_job()}

    @app.post(base + "/{pid}/cancel")
    def cancel(k: str, pid: str):
        if not busy(pid):
            raise HTTPException(409, "er loopt geen taak voor dit pakket")
        job["cancel"] = True
        return {"job": public_job()}

    # -------------------------------------------------------------- endpoints: luisteren
    def ready(p):
        """{pad: (sleutel, gegevens)} van alles wat in het concept klaar is."""
        out = {t["path"]: (uid, {**t, "loop": bool(u["loop"])}) for uid, u in p["units"].items() if u["state"] == "ok"
               for t in u["targets"]}
        out.update({path: (bank, s) for bank, e in p["engines"].items() for path, s in e["sounds"].items()})
        return out

    @app.get(base + "/{pid}/sound.ogg")
    def new_sound(k: str, pid: str, path: str):
        """Het nieuwe geluid, precies zoals het in de game komt."""
        f = out_file(k, pid, path)
        if path not in ready(load(k, pid)) or not f.is_file():
            raise HTTPException(404, "dit geluid zit niet in het pakket")
        return ogg_response(f.read_bytes())

    @app.get(base + "/{pid}/engine.ogg")
    def engine_ogg(k: str, pid: str, bank: str, which: str = "new"):
        """Voorbeeld van een motorbank met oplopend en dalend toerental. Wat niet in het pakket zit klinkt origineel."""
        got = ready(load(k, pid))
        parts = {}
        other = sibling(bank)
        for b in [bank] + ([other] if other and bank.endswith("_P") else []):       # stationair van de speler zit in _D
            for it in audio().bank_sounds(k, b):
                role = B.sa_role(b, it["name"])
                if not role or (b != bank and role != "idle") or not it["readable"]:
                    continue
                f = out_file(k, pid, it["path"])
                try:
                    if which == "new" and it["path"] in got and f.is_file():
                        x = A.decode(f.read_bytes(), RATE, 1)[:, 0]
                    else:
                        y, rate, _ch = audio().original_audio(k, it["path"])
                        x = B._resample(y.mean(axis=1), rate, RATE)
                except HTTPException:
                    continue                        # de cue naast S_001_Start en S_001_Loop heeft zelf geen geluid
                part = "start" if it["name"].lower().endswith("_start") else "loop"
                parts.setdefault(role, {})[part] = x
        try:
            y = engine_demo({r: (v["start"], v["loop"]) if r == "cruise" and len(v) == 2 else v.get("loop", v.get("start"))
                             for r, v in parts.items()})
            peak = float(np.max(np.abs(y))) or 1.0
            return ogg_response(A.encode_fit((y * min(1.0, 0.98 / peak))[:, None], RATE, 8 << 20)[0])
        except A.WaveError as e:
            raise HTTPException(400, str(e)) from None

    # -------------------------------------------------------------- endpoints: toepassen
    @app.post(base + "/{pid}/apply")
    def apply(k: str, pid: str, body: dict):
        """Het concept naar GTA Geluid. dry_run (standaard) toont wat er verandert. Bestaande vervangingen blijven staan,
        behalve van de koppelingen en motorbanken in overwrite."""
        with lock:
            refuse_busy(pid)
            p = load(k, pid)
            rep = audio().replaced(k)
            info = {x["path"]: x for x in inv().renewable(k)}
            cars = inv().vehicles(k)
            over = {str(x) for x in body.get("overwrite") or []}
            sets = {}
            for path, (key, s) in ready(p).items():
                sets.setdefault(key, []).append((path, s))
            plan = []
            for key, items in sets.items():
                paths = [x[0] for x in items]
                own = [x for x in paths if x in rep and ((rep[x].get("soundpack") or {}).get("id") == pid)]
                bank = info[paths[0]]["group"] if paths[0] in info else ""
                # van een motorbank tellen ook de samples die dit pakket niet vervangt: half om half klinkt verkeerd
                near = [x for x in rep if x.rsplit("/", 1)[0] == paths[0].rsplit("/", 1)[0]] if key in p["engines"] else paths
                hit = [x for x in near if x in rep and (rep[x].get("soundpack") or {}).get("id") != pid]
                gone = [x for x in paths if x not in info]
                plan.append({"key": key, "bank": bank, "engine": key in p["engines"], "paths": paths,
                             "names": [(info[x]["label"] or info[x]["name"]) if x in info else x.rsplit("/", 1)[-1] for x in paths],
                             "vehicles": [v["label"] for v in cars.get(bank.upper(), [])] if key in p["engines"] else [],
                             "existing": sorted({str(rep[x].get("source") or "") for x in hit}),
                             "state": "missing" if gone else "conflict" if hit and key not in over else "replace" if hit
                             else "update" if own else "new"})
            plan.sort(key=lambda x: (x["state"] != "conflict", not x["engine"], x["bank"], x["paths"]))
            not_ready = [u for u in p["units"].values() if u["state"] != "ok"] + \
                [e for e in p["engines"].values() if not e["sounds"]]
            go = [x for x in plan if x["state"] in ("new", "update", "replace")]
            res = {"dry_run": True, "plan": plan, "sounds": sum(len(x["paths"]) for x in go), "kept": len(plan) - len(go),
                   "not_ready": len(not_ready)}
            if body.get("dry_run", True):
                return res
            if not go:
                raise HTTPException(400, "er is niets om toe te passen")
            audio().preload(k, [path for x in go for path in x["paths"]])
            applied, errors = 0, []
            data = {key: dict(items) for key, items in sets.items()}
            for x in go:
                for path in x["paths"]:
                    s = data[x["key"]][path]
                    src = p["engines"][x["key"]] if x["engine"] else None
                    fid = src["file"] if src else s["file"]
                    label = p["files"][fid]["name"] if fid else src["name"]
                    try:
                        audio().replace_ogg(k, path, out_file(k, pid, path).read_bytes(), s["quality"],
                                            f"{p['name']}: {label}", {"soundpack": {"id": pid, "name": p["name"]}}, bool(s["loop"]))
                        applied += 1
                    except (HTTPException, OSError) as e:
                        errors.append({"path": path, "why": str(getattr(e, "detail", e))[:300]})
            return {**res, "dry_run": False, "applied": applied, "errors": errors}

