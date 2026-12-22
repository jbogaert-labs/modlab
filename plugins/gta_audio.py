"""Subplugin GTA Trilogy: geluid (motorgeluid en andere effecten) beluisteren en vervangen, als pak-mod.

Hoe het geluid in de Definitive Edition zit (gelezen uit de pak-index):
  - San Andreas: Gameface/Content/SanAndreas/Audio/SFX/<PAK>/<BANK>/S_<nr>.uasset/.uexp, zoals de oude audiobanks.
    Motorgeluid per motortype in GENRL: PORSCHE_P (speler) en PORSCHE_D (andere auto's), MUSTANG_*, HEAVY_V8_*, ...
  - GTA III en Vice City: Gameface/Content/<GTA3|ViceCity>/Audio/Sfx/<groep>/<naam>.uexp (bv. Sfx/Car/Rev_1).
  - Elk geluid is een Unreal-SoundWave. In de .uexp staan eigenschappen (o.a. samplerate en duur als float), dan de
    geluidsdata als Ogg Vorbis met twee keer de grootte ervoor, dan de pakket-tag. De .uasset (namen, export-groottes)
    is in de pak altijd met Oodle gecomprimeerd en blijft onaangeroerd.
  - Veel .uexp-bestanden staan ook met Oodle in de pak. Dat is alleen compressie van de pak-entry, de inhoud is dezelfde
    SoundWave: ModLab pakt ze uit met plugins/oodle.py (zoals handling.cfg) en schrijft de vervanging ongecomprimeerd.

Vervangen zonder de .uasset te veranderen: de nieuwe .uexp heeft exact dezelfde grootte. De nieuwe Ogg heeft dezelfde
samplerate en hetzelfde aantal kanalen, is niet groter dan de oude (de encoder zakt in kwaliteit tot hij past) en wordt
met nullen aangevuld tot de oude grootte; de duur-eigenschap wordt bijgewerkt. Geluiden die ruw, met zlib of met Oodle in
de pak staan kunnen vervangen worden; Oodle alleen als de Oodle-bibliotheek beschikbaar is (zie plugins/oodle.py).

Een pak-mod (990-ModLab-Audio_P.pak in ~mods) met alleen de vervangen .uexp-bestanden: de game neemt per bestand de
versie met de hoogste prioriteit, de .uasset komt dan nog uit de basis-pak. Of dat in de game zo werkt moet de eerste
in-game test bevestigen.

Herbruikbaar uit FH6: audio inladen en loops maken gebeurt hier met ffmpeg en numpy; voor opnames met wisselend
toerental kan later fh6synth (rpmtrack, build_loop) een stuk op een vast toerental kiezen.
"""
from __future__ import annotations

import hashlib
import json
import re
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from fastapi import File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins import oodle
from plugins import ue4de
from plugins import ue4pak
from plugins import ue4pkg
from plugins.audio_core import ffsafe as _ffsafe

FF_IN = _ffsafe.INPUT  # vóór elke -i (zie audiocore/ffsafe.py)

ID = "gta_audio"
NAME = "GTA Geluid"
SCRIPT = ""
OPS = []

PAK_NAME = "990-ModLab-Audio_P.pak"
MAX_UPLOAD = 100 << 20
AUDIO_RE = re.compile(r"^Gameface/Content/(GTA3|ViceCity|SanAndreas)/Audio/(SFX|Sfx)/(.+)\.uexp$")
ENGINE_SA = re.compile(r"^GENRL/[A-Z0-9_]+_[PD]/", re.I)
ENGINE_OLD = re.compile(r"^Car/", re.I)
OODLE_RETRY = 300       # seconden voor ModLab opnieuw probeert de Oodle-bibliotheek te laden na een fout
QUALITIES = (6, 4, 3, 2, 1, 0, -1)
LONG_MAX = 1 << 20          # bytes of one rebuilt sound


class WaveError(Exception):
    pass


# ------------------------------------------------------------------ SoundWave (.uexp) lezen en vervangen
def ogg_info(ogg: bytes):
    """(kanalen, samplerate, aantal samples) uit een Ogg Vorbis-stream."""
    vi = ogg.find(b"\x01vorbis")
    if vi < 0 or not ogg.startswith(b"OggS"):
        raise WaveError("geen Ogg Vorbis")
    ch = ogg[vi + 11]
    sr = struct.unpack("<I", ogg[vi + 12:vi + 16])[0]
    j = ogg.rfind(b"OggS")
    gran = struct.unpack("<q", ogg[j + 6:j + 14])[0]
    return ch, sr, max(gran, 0)


def parse_wave(uexp: bytes):
    """Plek en eigenschappen van de Ogg-data in een SoundWave-.uexp. Fout als het patroon niet klopt."""
    i = uexp.find(b"OggS")
    if i < 24:
        raise WaveError("geen Ogg-data gevonden in dit geluid")
    n1, n2 = struct.unpack("<II", uexp[i - 16:i - 8])
    if n1 != n2 or i + n1 > len(uexp) - 4:
        raise WaveError("onbekende opbouw (grootte voor de Ogg-data klopt niet)")
    if uexp[-4:] != b"\xc1\x83\x2a\x9e":
        raise WaveError("onbekende opbouw: de pakket-tag aan het einde ontbreekt")
    ogg = uexp[i:i + n1]
    ch, sr, frames = ogg_info(ogg)
    dur = frames / sr if sr else 0.0
    hits = [k for k in range(0, i - 4) if abs(struct.unpack("<f", uexp[k:k + 4])[0] - dur) < 2e-4 and dur > 0]
    if len(hits) != 1:
        raise WaveError("duur-eigenschap niet eenduidig gevonden")
    return {"start": i, "size": n1, "channels": ch, "rate": sr, "frames": frames, "duration": dur,
            "duration_at": hits[0]}


def replace_wave(uexp: bytes, new_ogg: bytes):
    """Nieuwe .uexp met dezelfde grootte: Ogg vervangen (met nullen aangevuld) en de duur bijgewerkt."""
    w = parse_wave(uexp)
    ch, sr, frames = ogg_info(new_ogg)
    if (ch, sr) != (w["channels"], w["rate"]):
        raise WaveError(f"nieuwe Ogg moet {w['channels']} kanaal/kanalen en {w['rate']} Hz zijn")
    if len(new_ogg) > w["size"]:
        raise WaveError(f"nieuwe Ogg is groter ({len(new_ogg)} bytes) dan het origineel ({w['size']} bytes)")
    body = new_ogg + bytes(w["size"] - len(new_ogg))
    out = bytearray(uexp[:w["start"]] + body + uexp[w["start"] + w["size"]:])
    struct.pack_into("<f", out, w["duration_at"], frames / sr)
    assert len(out) == len(uexp)
    return bytes(out)


def is_looping(uasset: bytes, uexp: bytes) -> bool:
    """Whether the game repeats this sound by itself."""
    p = ue4pkg.Package(uasset, uexp)
    d = p.exports[0]["data"]
    for name, _typ, _extra, tag, _s, _end in ue4de._tags(d, 0, len(d), p.names)[0]:
        if name == "bLooping":
            return bool(d[tag + 24])
    return False


def rebuild_wave(uasset: bytes, uexp: bytes, new_ogg: bytes, loop: bool = False) -> tuple:
    """(uasset, uexp) of a SoundWave with another Ogg of any length, size and sample rate. loop: the game repeats it,
    also when it plays the original only once."""
    w = parse_wave(uexp)
    ch, rate, frames = ogg_info(new_ogg)
    if ch != w["channels"]:
        raise WaveError(f"nieuwe Ogg moet {w['channels']} kanaal/kanalen hebben")
    p = ue4pkg.Package(uasset, uexp)
    if len(p.exports) != 1:
        raise WaveError("onbekende opbouw (meer dan één onderdeel)")
    d = bytearray(p.exports[0]["data"])
    if struct.unpack_from("<q", d, w["start"] - 8)[0] != len(uasset) + w["start"]:
        raise WaveError("onbekende opbouw (plek van de Ogg-data klopt niet)")
    at = {x[0]: x[4] for x in ue4de._tags(bytes(d), 0, w["start"], p.names)[0]}
    if not {"SampleRate", "Duration", "TotalSamples"} <= set(at):
        raise WaveError("onbekende opbouw (gegevens over de lengte ontbreken)")
    struct.pack_into("<i", d, at["SampleRate"], rate)
    struct.pack_into("<f", d, at["Duration"], frames / rate)
    struct.pack_into("<f", d, at["TotalSamples"], float(frames))
    struct.pack_into("<II", d, w["start"] - 16, len(new_ogg), len(new_ogg))
    head, tail = bytes(d[:w["start"]]), bytes(d[w["start"] + w["size"]:])
    if loop and not is_looping(uasset, uexp):
        if "bLooping" in {x[0] for x in ue4de._tags(head, 0, len(head), p.names)[0]}:
            raise WaveError("onbekende opbouw (lus staat uitdrukkelijk uit)")
        head = struct.pack("<6i", *p.name("bLooping"), *p.name("BoolProperty"), 0, 0) + b"\1\0" + head
    p.exports[0]["data"] = head + new_ogg + tail
    # the place of the Ogg data counts from the start of the .uasset, which grows with a new name
    p.exports[0]["data"] = head[:-8] + struct.pack("<q", len(p.write()[0]) + len(head)) + new_ogg + tail
    return p.write()


def rebuild_cue(uasset: bytes, uexp: bytes, lengths: dict) -> tuple:
    """(uasset, uexp) of the cue that plays X_Start and then X_Loop, with their new lengths: {name: (frames, rate)}."""
    p = ue4pkg.Package(uasset, uexp)
    found = False
    for e in p.exports:
        d = bytearray(e["data"])
        for name, _typ, _extra, _tag, s, _end in ue4de._tags(bytes(d), 0, len(d), p.names)[0]:
            if name != "SoundWaveAssets":
                continue
            pos, start = s + 4 + 49, 0.0            # number of parts, then the tag of the struct
            for _ in range(struct.unpack_from("<i", d, s)[0]):
                props, pos = ue4de._tags(bytes(d), pos, len(d), p.names)
                at = {x[0]: x[4] for x in props}
                part = p.text(struct.unpack_from("<ii", d, at["SoundAsset"])).rsplit(".", 1)[-1]
                if part not in lengths:
                    raise WaveError(f"onbekend deel {part} in {name}")
                frames, rate = lengths[part]
                struct.pack_into("<f", d, at["Duration"], frames / rate)
                struct.pack_into("<I", d, at["TotalNumFrames"], frames)
                if "ActualStartTime" in at:
                    struct.pack_into("<f", d, at["ActualStartTime"], start)
                start += frames / rate
                found = True
        e["data"] = bytes(d)
    if not found:
        raise WaveError("geen onderdelen gevonden")
    return p.write()


# ------------------------------------------------------------------ audio bewerken (ffmpeg + numpy)
def decode(data: bytes, rate: int, channels: int = 1) -> np.ndarray:
    """Willekeurige audio (wav, mp3, ogg, flac, m4a) -> float32 [samples, kanalen] op `rate` Hz."""
    with tempfile.NamedTemporaryFile(suffix=".in") as f:
        f.write(data)
        f.flush()
        r = subprocess.run(["ffmpeg", "-v", "error", *FF_IN, "-i", f.name, "-ac", str(channels), "-ar", str(rate),
                            "-f", "f32le", "-"], capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        raise WaveError("audio niet te lezen: " + r.stderr.decode("utf-8", "replace")[-200:])
    return np.frombuffer(r.stdout, dtype="<f4").reshape(-1, channels).copy()


def make_loop(x: np.ndarray, rate: int, xf_ms: float) -> np.ndarray:
    """Naadloze loop: het einde loopt over in het begin (crossfade van xf_ms)."""
    n = int(rate * xf_ms / 1000)
    if n <= 0 or len(x) < 3 * n:
        return x
    fade = np.linspace(0.0, 1.0, n, dtype=np.float32)[:, None]
    head, tail = x[:n], x[-n:]
    body = x[n:].copy()
    body[-n:] = tail * (1 - fade) + head * fade
    return body


def rms(x):
    return float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0


def loudness(x: np.ndarray, rate: int) -> float:
    """Level of a sound as the ear weighs it (A-weighting, linear). Plain RMS calls a low hum loud that is hardly heard."""
    x = np.asarray(x, dtype=np.float64)
    if len(x) < 2:
        return 0.0
    f = np.fft.rfftfreq(len(x), 1 / rate)
    w = 1.2589 * 12194 ** 2 * f ** 4 / ((f ** 2 + 20.6 ** 2) * np.sqrt((f ** 2 + 107.7 ** 2) * (f ** 2 + 737.9 ** 2))
                                        * (f ** 2 + 12194 ** 2))
    spec = np.fft.rfft(x, axis=0) * (w if x.ndim == 1 else w[:, None])
    return rms(np.fft.irfft(spec, len(x), axis=0))


def lift_highs(x: np.ndarray, rate: int, db: float) -> np.ndarray:
    """Shelf from about 180 to 400 Hz upwards (circular, so a loop stays seamless)."""
    f = np.fft.rfftfreq(len(x), 1 / rate)
    k = np.clip(np.log(np.maximum(f, 1) / 180) / np.log(400 / 180), 0, 1)
    return np.fft.irfft(np.fft.rfft(x, axis=0) * (10 ** (db * k * k * (3 - 2 * k) / 20))[:, None], len(x), axis=0)


def level_engine(x: np.ndarray, rate: int, ref: np.ndarray | None, ref_rate: int, gain_db: float) -> np.ndarray:
    """Bring an engine sample to the loudness of the original (plus gain_db). When a low hum has no room left for that,
    its higher harmonics are lifted instead. Short peaks such as pops are rounded off, so they do not turn the rest down."""
    want = loudness(ref, ref_rate) if ref is not None else loudness(x, rate)
    if want < 1e-6 or loudness(x, rate) < 1e-6:
        return x
    want *= 10 ** (gain_db / 20)
    for db in range(0, 25, 3):
        y = lift_highs(x, rate, db) if db else x
        y = y * (want / loudness(y, rate))
        body = float(np.percentile(np.abs(y), 99))
        if body <= 0.95:
            break
    y = y * min(1.0, 0.95 / body)
    over = np.abs(y) > 0.7
    return np.where(over, np.sign(y) * (0.7 + 0.28 * np.tanh((np.abs(y) - 0.7) / 0.28)), y)


def prepare(x: np.ndarray, rate: int, start=0.0, end=0.0, loop_ms=0.0, ref: np.ndarray | None = None,
            gain_db=0.0) -> np.ndarray:
    a = int(max(start, 0) * rate)
    b = int(end * rate) if end and end > start else len(x)
    x = x[a:b]
    if len(x) < rate // 20:
        raise WaveError("stuk is korter dan 50 ms")
    if loop_ms:
        x = make_loop(x, rate, loop_ms)
    if ref is not None and rms(x) > 1e-6 and rms(ref) > 1e-6:
        x = x * (rms(ref) / rms(x))
    x = x * (10 ** (gain_db / 20))
    peak = float(np.max(np.abs(x))) if len(x) else 0
    if peak > 0.98:
        x = x * (0.98 / peak)
    return x.astype(np.float32)


def encode_fit(x: np.ndarray, rate: int, max_bytes: int):
    """Ogg Vorbis zo goed mogelijk, maar niet groter dan max_bytes. -> (ogg, kwaliteit)"""
    ch = x.shape[1]
    raw = x.astype("<f4").tobytes()
    last = None
    for q in QUALITIES:
        r = subprocess.run(["ffmpeg", "-v", "error", *FF_IN, "-f", "f32le", "-ar", str(rate), "-ac", str(ch), "-i", "-",
                            "-map_metadata", "-1", "-fflags", "+bitexact", "-flags:a", "+bitexact",
                            "-c:a", "libvorbis", "-q:a", str(q), "-f", "ogg", "-"], input=raw, capture_output=True,
                           timeout=120)
        if r.returncode != 0:
            raise WaveError("Ogg-codering mislukt: " + r.stderr.decode("utf-8", "replace")[-200:])
        last = len(r.stdout)
        if last <= max_bytes:
            return r.stdout, q
    raise WaveError(f"past niet: zelfs op de laagste kwaliteit {last} bytes, het origineel heeft {max_bytes}. "
                    f"Maak het stuk korter.")


# ------------------------------------------------------------------ plugin
def register(app, C):
    root = C.DATA / "gta" / "audio"
    root.mkdir(parents=True, exist_ok=True)
    oodle.configure(C.DATA)
    lock = threading.Lock()
    oodle_tried = [0.0]

    def oodle_ok():
        """Oodle bruikbaar? Laadt (en downloadt de eerste keer) de bibliotheek; na een fout pas na OODLE_RETRY opnieuw."""
        if oodle.available(load=False):
            return True
        if time.time() - oodle_tried[0] < OODLE_RETRY:
            return False
        oodle_tried[0] = time.time()
        return oodle.available()

    def readable(method, ok=None):
        m = (method or "").lower()
        if m in ("", "zlib"):
            return True
        return m.startswith("oodle") and (oodle_ok() if ok is None else ok)

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def gdir(k):
        d = root / T.game_key(k)
        (d / "repl").mkdir(parents=True, exist_ok=True)
        (d / "cache").mkdir(exist_ok=True)
        return d

    def load_json(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def save_json(p, obj):
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps(obj, indent=1))
        tmp.replace(p)

    def open_pak(f, g):
        if not g.get("base_pak"):
            raise HTTPException(404, "basis-pak niet gevonden")
        h = f.open(g["base_pak"])
        return ue4pak.Pak(h, f.size(g["base_pak"])), h

    def index(k, f=None, g=None):
        """[{path, rel, group, name, size, method, readable, engine}] voor alle geluiden van de game (gecachet;
        'readable' wordt elke keer opnieuw bepaald, want of Oodle werkt kan veranderen)."""
        f = f or api().fs()
        g = g or api().game(k, f)
        size = f.size(g["base_pak"]) if g.get("base_pak") else None
        cache = gdir(k) / "index.json"
        c = load_json(cache, {})
        if c.get("size") == size and c.get("items") and all("method" in x for x in c["items"]):
            ok = oodle_ok() if any(x["method"].lower().startswith("oodle") for x in c["items"]) else False
            for x in c["items"]:
                x["readable"] = readable(x["method"], ok)
            return c["items"]
        p, h = open_pak(f, g)
        try:
            items = []
            for e in p.entries.values():
                m = AUDIO_RE.match(e.path)
                if not m:
                    continue
                rel = m.group(3)
                group, _, name = rel.rpartition("/")
                eng = bool(ENGINE_SA.match(rel)) if m.group(1) == "SanAndreas" else bool(ENGINE_OLD.match(rel))
                items.append({"path": e.path, "rel": rel, "group": group, "name": name, "size": e.usize,
                              "method": e.method, "readable": False, "engine": eng})
        finally:
            h.close()
        items.sort(key=lambda x: x["rel"].lower())
        save_json(cache, {"size": size, "items": items})
        ok = oodle_ok() if any(x["method"].lower().startswith("oodle") for x in items) else False
        for x in items:
            x["readable"] = readable(x["method"], ok)
        return items

    known = {}                  # game -> (index.json, moment, {path: item}): the list is large and is asked for every sound

    def item(k, path):
        at = gdir(k) / "index.json"
        stamp = at.stat().st_mtime_ns if at.is_file() else 0
        c = known.get(k)
        if not c or c[0] != stamp or time.time() - c[1] > 15:
            items = {it["path"]: it for it in index(k)}
            c = known[k] = at.stat().st_mtime_ns, time.time(), items
        if path not in c[2]:
            raise HTTPException(404, "geluid niet gevonden in deze game")
        return c[2][path]

    def preload(k, paths):
        """Originals of many sounds at once into the cache: the pak (tens of thousands of entries) is opened only once."""
        want = {p_[:-len(".uexp")] + ext: gdir(k) / "cache" / (hashlib.sha1((p_[:-len(".uexp")] + ext).encode()).hexdigest() + ext)
                for p_ in paths for ext in (".uexp", ".uasset")}
        want = {p_: c for p_, c in want.items() if not c.is_file()}
        if not want:
            return
        a = api()
        f = a.fs()
        p, h = open_pak(f, a.game(k, f))
        try:
            for path, cp in want.items():
                try:
                    data = p.read(path)
                except ue4pak.PakError:
                    continue                    # reading this one sound gives the clear error
                tmp = cp.with_suffix(".part")
                tmp.write_bytes(data)
                tmp.replace(cp)
        finally:
            h.close()

    def original_uasset(k, path):
        """The .uasset next to a sound of the game."""
        return original_uexp(k, path, ".uasset")

    def original_uexp(k, path, ext=".uexp"):
        it = item(k, path)
        path = path[:-len(".uexp")] + ext
        if not it["readable"]:
            why = oodle.last_error() or "Oodle-bibliotheek niet beschikbaar"
            raise HTTPException(409, f"dit geluid staat met Oodle in de pak en Oodle werkt hier niet ({why})")
        cp = gdir(k) / "cache" / (hashlib.sha1(path.encode()).hexdigest() + ext)
        if cp.is_file():
            return cp.read_bytes()
        a = api()
        f = a.fs()
        p, h = open_pak(f, a.game(k, f))
        try:
            data = p.read(path)
        except ue4pak.PakError as e:
            raise HTTPException(409, str(e))
        finally:
            h.close()
        cp.write_bytes(data)
        return data

    def state(k):
        return load_json(gdir(k) / "state.json", {"replaced": {}})

    def mod_state(f, g):
        mods = g.get("mods")
        names = {e.name.lower(): e.name for e in f.listdir(mods)} if mods else {}
        on, off = names.get(PAK_NAME.lower()), names.get((PAK_NAME + ".off").lower())
        return {"installed": bool(on or off), "enabled": bool(on), "file": on or off}

    def wrap(fn):
        try:
            return fn()
        except WaveError as e:
            raise HTTPException(400, str(e))

    def cues(k, st, files):
        """{path: bytes} of the cues that join a rebuilt X_Start and X_Loop: they hold the lengths of both."""
        out = {}
        stems = {m.group(1) for p, r in st.items() if r.get("rebuilt") and (m := re.match(r"(.+)_(?:Start|Loop)\.uexp$", p))}
        known = {it["path"] for it in index(k)}
        for stem in stems:
            if stem + ".uexp" not in known:
                continue
            lengths = {}
            for part in ("_Start", "_Loop"):
                path = stem + part + ".uexp"
                if path in known:
                    u = files.get(path) or original_uexp(k, path)
                    _ch, rate, frames = ogg_info(u[u.find(b"OggS"):])
                    lengths[stem.rsplit("/", 1)[-1] + part] = frames, rate
            out[stem + ".uasset"], out[stem + ".uexp"] = rebuild_cue(
                original_uasset(k, stem + ".uexp"), original_uexp(k, stem + ".uexp"), lengths)
        return out

    def engine_banks(k):
        """{bank: {'sounds': n, 'readable': n}} voor de motorbanks/-groepen van deze game."""
        out = {}
        for it in index(k):
            if it["engine"]:
                b = out.setdefault(it["group"], {"sounds": 0, "readable": 0})
                b["sounds"] += 1
                b["readable"] += it["readable"]
        return out

    def save_replacement(k, path, u, w, x, source, extra=None, rate=None, loop=False, encoded=None):
        """Bewaar x (float32 [samples, kanalen] op de samplerate van het origineel, al geknipt en op volume) als
        vervanging van dit geluid: coderen binnen de grootte van het origineel, .uexp maken, status bijwerken.
        encoded = (ogg, kwaliteit) die al klaar is; x wordt dan niet gebruikt (alleen met rate)."""
        out_rate = rate or w["rate"]
        ua = None
        if rate:                                # a rebuilt file: any length and sample rate
            ogg, qual = encoded or encode_fit(x, rate, LONG_MAX)
            ua, new = rebuild_wave(original_uasset(k, path), u, ogg, loop)
        else:
            ogg, qual = encode_fit(x, w["rate"], w["size"])
            new = replace_wave(u, ogg)
        rid = hashlib.sha1(path.encode()).hexdigest()[:16]
        d = gdir(k) / "repl"
        (d / (rid + ".ogg")).write_bytes(ogg)
        (d / (rid + ".uexp")).write_bytes(new)
        if ua:
            (d / (rid + ".uasset")).write_bytes(ua)
        else:
            (d / (rid + ".uasset")).unlink(missing_ok=True)
        with lock:
            st = state(k)
            st["replaced"][path] = {"id": rid, "source": str(source or "")[:120], "quality": qual,
                                    "bytes": len(ogg), "max": LONG_MAX if rate else w["size"], "rebuilt": bool(rate),
                                    "duration": round(ogg_info(ogg)[2] / out_rate, 3), "at": time.time(),
                                    **(extra or {})}
            save_json(gdir(k) / "state.json", st)
        return {"path": path, **st["replaced"][path], "rate": out_rate, "channels": w["channels"]}

    def original_audio(k, path):
        """(samples float32 [n, kanalen], samplerate, kanalen) van het originele geluid."""
        u = original_uexp(k, path)
        w = wrap(lambda: parse_wave(u))
        return wrap(lambda: decode(u[w["start"]:w["start"] + w["size"]], w["rate"], w["channels"])), w["rate"], \
            w["channels"]

    def replace_samples(k, path, x, source, match=True, gain_db=0.0, extra=None, rate=None, engine=False,
                        ref_path=None, loop=False, render=False):
        """Voor andere plugins (GTA V-automod): vervang dit geluid door samples die al op de samplerate van het
        origineel staan (mono of [n, kanalen]). Volume gelijk aan het origineel als match aan staat.
        engine = motorgeluid: volume zoals het oor het hoort (level_engine) in plaats van gewone RMS.
        ref_path = volume van dit andere geluid van de game volgen; loop = de game laten herhalen (alleen met rate).
        rate = samples op een andere samplerate en van elke lengte: het bestand wordt dan opnieuw opgebouwd.
        render = niets vervangen, alleen (ogg, kwaliteit) teruggeven zoals het zou worden (alleen met rate)."""
        u = original_uexp(k, path)

        def go():
            w = parse_wave(u)
            y = np.asarray(x, dtype=np.float32)
            if y.ndim == 1:
                y = np.repeat(y[:, None], w["channels"], axis=1)
            if y.shape[1] != w["channels"]:
                raise WaveError(f"geluid moet {w['channels']} kanaal/kanalen hebben")
            ref = decode(u[w["start"]:w["start"] + w["size"]], w["rate"], w["channels"]) if match else None
            r, ref_rate = rate or w["rate"], w["rate"]
            if match and ref_path and ref_path != path:
                ref, ref_rate, _ch = original_audio(k, ref_path)
            if engine:
                y = level_engine(prepare(y, r), r, ref, ref_rate, gain_db).astype(np.float32)
            else:
                y = prepare(y, r, 0.0, 0.0, 0.0, ref, gain_db)
            if render:
                return encode_fit(y, r, LONG_MAX)
            return save_replacement(k, path, u, w, y, source, extra,
                                    rate, loop)
        return wrap(go)

    def replace_ogg(k, path, ogg, quality, source, extra=None, loop=False):
        """Vervang dit geluid door een Ogg die al klaar is (uit replace_samples met render), byte voor byte."""
        u = original_uexp(k, path)

        def go():
            _ch, rate, _frames = ogg_info(ogg)
            if len(ogg) > LONG_MAX:
                raise WaveError(f"geluid is groter dan {LONG_MAX >> 20} MB")
            return save_replacement(k, path, u, parse_wave(u), None, source, extra, rate, loop, (ogg, quality))
        return wrap(go)

    C.gta_audio = type("GtaAudioApi", (), {})()
    C.gta_audio.engine_banks = engine_banks
    C.gta_audio.replaced = lambda k: dict(state(k)["replaced"])
    C.gta_audio.mod_state = mod_state
    C.gta_audio.bank_sounds = lambda k, bank: [it for it in index(k) if it["group"] == bank]
    C.gta_audio.original_audio = original_audio
    C.gta_audio.replace_samples = replace_samples
    C.gta_audio.replace_ogg = replace_ogg
    C.gta_audio.preload = preload
    C.gta_audio.looping = lambda k, path: wrap(lambda: is_looping(original_uasset(k, path), original_uexp(k, path)))
    C.gta_audio.install = lambda k, dry_run=True: install(k, {"dry_run": dry_run})

    # ------------------------------------------------------------------ endpoints
    @app.get("/api/gta/audio/{k}/sounds")
    def sounds(k: str, engine: int = 1, q: str = ""):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        items = index(k, f, g)
        st = state(k)["replaced"]
        ql = q.lower().strip()
        out = [dict(x, replaced=x["path"] in st) for x in items
               if (not engine or x["engine"]) and (not ql or ql in x["rel"].lower())]
        return {"game": g["name"], "total": len(items), "count": len(out), "sounds": out[:3000],
                "readable": sum(1 for x in out if x["readable"]), "mod": mod_state(f, g),
                "running": a.running(f, g)}

    def ogg_response(data):
        return Response(data, media_type="audio/ogg", headers={"Cache-Control": "no-store"})

    @app.get("/api/gta/audio/{k}/original.ogg")
    def original_ogg(k: str, path: str):
        T.game_key(k)
        u = original_uexp(k, path)
        w = wrap(lambda: parse_wave(u))
        return ogg_response(u[w["start"]:w["start"] + w["size"]])

    @app.get("/api/gta/audio/{k}/info")
    def info(k: str, path: str):
        T.game_key(k)
        u = original_uexp(k, path)
        w = wrap(lambda: parse_wave(u))
        r = state(k)["replaced"].get(path)
        return {"path": path, **{x: w[x] for x in ("channels", "rate", "duration", "size")}, "replaced": r}

    @app.get("/api/gta/audio/{k}/replacement.ogg")
    def replacement_ogg(k: str, path: str):
        T.game_key(k)
        r = state(k)["replaced"].get(path)
        if not r:
            raise HTTPException(404, "dit geluid is niet vervangen")
        return ogg_response((gdir(k) / "repl" / (r["id"] + ".ogg")).read_bytes())

    @app.post("/api/gta/audio/{k}/replace")
    async def replace(k: str, path: str = Form(...), file: UploadFile = File(...), start: float = Form(0.0),
                      end: float = Form(0.0), loop_ms: float = Form(0.0), match: bool = Form(True),
                      gain_db: float = Form(0.0)):
        """Eigen geluid voor één sample: knippen (start/end in s), optioneel naadloze loop (loop_ms crossfade),
        volume gelijk aan het origineel (match), extra gain; codering past binnen de originele grootte."""
        T.game_key(k)
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(400, "bestand is groter dan 100 MB")
        if not 0 <= loop_ms <= 500 or not -24 <= gain_db <= 24:
            raise HTTPException(400, "loop moet 0-500 ms en gain -24 tot +24 dB zijn")
        u = original_uexp(k, path)

        def go():
            w = parse_wave(u)
            ref = decode(u[w["start"]:w["start"] + w["size"]], w["rate"], w["channels"]) if match else None
            x = prepare(decode(data, w["rate"], w["channels"]), w["rate"], start, end, loop_ms, ref, gain_db)
            return save_replacement(k, path, u, w, x, file.filename)
        return wrap(go)

    @app.post("/api/gta/audio/{k}/restore")
    def restore_one(k: str, body: dict):
        T.game_key(k)
        path = str(body.get("path") or "")
        with lock:
            st = state(k)
            r = st["replaced"].pop(path, None)
            save_json(gdir(k) / "state.json", st)
        if r:
            for ext in (".ogg", ".uexp", ".uasset"):
                (gdir(k) / "repl" / (r["id"] + ext)).unlink(missing_ok=True)
        return {"removed": bool(r)}

    @app.post("/api/gta/audio/{k}/install")
    def install(k: str, body: dict):
        """Alle vervangen geluiden van deze game in één pak-mod (dry_run standaard true). Zonder vervangen geluiden:
        de pak-mod weghalen."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        st = state(k)["replaced"]
        files = {}
        for path, r in st.items():
            files[path] = (gdir(k) / "repl" / (r["id"] + ".uexp")).read_bytes()
            if r.get("rebuilt"):
                files[path[:-len(".uexp")] + ".uasset"] = (gdir(k) / "repl" / (r["id"] + ".uasset")).read_bytes()
        files.update(wrap(lambda: cues(k, st, files)))
        ms = mod_state(f, g)
        plan = {"count": len(st), "pak": PAK_NAME, "mod": ms, "running": a.running(f, g),
                "sounds": sorted(st)}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        rt = a.root(f)
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        rel_mods = mods[len(rt):].lstrip("/")
        with lock:
            a.refuse_if_running(f, g)
            rels = [G.join(rel_mods, PAK_NAME)] + ([G.join(rel_mods, ms["file"])] if ms["file"] else [])
            man = a.backup(rels, f"{g['name']}: geluid ({len(st)} vervangen)")
            if ms["file"] and ms["file"].endswith(".off"):
                f.remove(G.join(mods, ms["file"]))
            if not files:
                if ms["file"] and not ms["file"].endswith(".off"):
                    f.remove(G.join(mods, ms["file"]))
                return {"dry_run": False, **plan, "backup": man["id"], "removed": True}
            blob = ue4pak.write_pak(files)
            target = G.join(mods, PAK_NAME)
            with G.open_write(f, target) as out:
                out.write(blob)
            if f.size(target) != len(blob):
                raise HTTPException(502, f"controle mislukt na het schrijven (terugzetten: back-up {man['id']})")
        return {"dry_run": False, **plan, "backup": man["id"], "bytes": len(blob)}

    @app.post("/api/gta/audio/{k}/toggle")
    def toggle(k: str, body: dict):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        ms = mod_state(f, g)
        if not ms["installed"]:
            raise HTTPException(404, "geluid-mod is niet geïnstalleerd")
        want = bool(body.get("enabled"))
        if want != ms["enabled"]:
            a.refuse_if_running(f, g)
            f.rename(G.join(g["mods"], ms["file"]), G.join(g["mods"], PAK_NAME if want else PAK_NAME + ".off"))
        return mod_state(f, g)
