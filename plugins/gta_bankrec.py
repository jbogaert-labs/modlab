"""Subplugin GTA Trilogy: een hele motorbank vullen uit één eigen opname (wav, mp3, flac, m4a of een video).

Een motorbank van de Definitive Edition (bv. GENRL/PORSCHE_P) is een handvol korte samples die de game zelf hoger en
lager afspeelt (zie gta_bankfit). GTA V-automods vullen zo'n bank al uit de korrels van een .awc. Dit doet hetzelfde
met een gewone opname van een echte auto, met de audiokern die ook FH6 Audio gebruikt:

  1. toerental volgen over de hele opname (audiocore.rpmtrack.curve2) en daarin stationair, gas erop en gas los
     vinden (detect_regions2), of de stukken gebruiken die je zelf aangeeft;
  2. elk stuk in motorcycli delen (segment_auto): dat zijn de 'korrels' die gta_bankfit nodig heeft;
  3. gta_bankfit.fit bouwt elk sample van de bank uit die korrels (vaste toon = naadloze loop, helling volgt het
     origineel), gta_audio codeert binnen de grootte van het origineel en zet het in de geluid-pak.

Eerst bekijken (preview: wat er met elk sample gebeurt, verandert niets), dan toepassen. Opnames worden alleen
tijdelijk bewaard (in <data>/gta/bankrec) en na een dag opgeruimd.

Automatisch (zoals de automatische audiomod van FH6, zelfde zoek- en scoreregels): naam van de echte auto ->
YouTube zoeken (stock, juiste model/uitvoering, 1-15 min) -> de beste 2 video's ophalen en scoren -> het beste stuk
stationair, gas erop en gas los over die video's heen -> bank vullen (en desgewenst de bank van de andere auto's, _D
naast _P). Er wordt niets in de game geschreven: installeren gebeurt in GTA Geluid, met back-up.
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from fastapi import File, Form, HTTPException, UploadFile

from plugins import datafiles
from plugins import gta_trilogy as T
from plugins.audio_core import ffsafe as _ffsafe
from plugins.gta_bankfit import LONG_RATE, LONG_SECONDS, level_ref, repeats

FF_IN = _ffsafe.INPUT  # vóór elke -i: alleen lokale bestanden, geen playlists of netwerkprotocollen

ID = "gta_bankrec"
NAME = "GTA Bank uit opname"
SCRIPT = ""
OPS = []

RATE = 48000                 # audiocore rekent op 48 kHz
MAX_UPLOAD = 300 << 20
MAX_SECONDS = 600
KEEP_SECONDS = 24 * 3600
ENGINES = ("petrol", "diesel", "highrev")
ROLES = ("idle", "accel", "decel")
FH6_ROLE = {"idle": "Idle", "accel": "Acc", "decel": "Dec"}
AUTO_VIDEOS = 2
MIN_REGION = 0.35            # seconden
TONE_LIMITS = {"bass_db": 12.0, "tame_db": 18.0, "quiet_db": 12.0, "crackle": 1.0}
BASS_HZ = 220.0              # kantelpunt van de bas-plank (in het sample, voor de game het optrekt)
TAME_OVER = 6.0              # pieken die meer dan zoveel dB boven hun omgeving uitsteken worden gedempt


class RecError(Exception):
    pass


def _peak_cuts(db: np.ndarray, fr: np.ndarray, over: float, most: float, width: float = 0.35) -> np.ndarray:
    """Demping (dB, <= 0) per bin: elke spectrale piek die meer dan 'over' dB boven de mediaan van de andere pieken
    binnen +-width (relatief) uitsteekt, wordt tot 'most' dB gedempt (samen met zijn flanken)."""
    cut = np.zeros_like(db)
    pk = np.where((db[1:-1] > db[:-2]) & (db[1:-1] >= db[2:]))[0] + 1
    if len(pk) < 4:
        return cut
    pf, pd = fr[pk], db[pk]
    for i, j in enumerate(pk):
        near = (np.abs(pf - pf[i]) <= pf[i] * width) & (np.arange(len(pk)) != i)
        if near.sum() < 2:
            continue
        excess = pd[i] - float(np.median(pd[near])) - over
        if excess > 0:
            c = -min(excess, most)
            lo, hi = max(j - 2, 0), min(j + 3, len(cut))
            cut[lo:hi] = np.minimum(cut[lo:hi], c)
    return cut


def tone(x: np.ndarray, rate: int, bass_db: float = 0.0, tame_db: float = 0.0, loop: bool = False) -> np.ndarray:
    """Klank bijsturen: bas-plank onder BASS_HZ (+bass_db) en smalle pieken die boven hun omgeving uitsteken
    (zoemende tonen) tot tame_db dempen. Met loop=True circulair gefilterd, zodat een naadloze loop naadloos blijft.
    Het volume wordt daarna door GTA Geluid weer gelijk aan het origineel gezet."""
    if (bass_db <= 0 and tame_db <= 0) or len(x) < 256:
        return x
    y = np.asarray(x, dtype=np.float64)
    pad = 0 if loop else min(len(y) - 1, rate // 4)
    if pad:
        y = np.concatenate([y[pad:0:-1], y, y[-2:-pad - 2:-1]])
    n = len(y)
    fr = np.fft.rfftfreq(n, 1 / rate)
    gain = np.zeros_like(fr)
    if bass_db > 0:
        gain += bass_db / (1 + (fr / BASS_HZ) ** 2)
    if tame_db > 0:
        seg = min(4096, 1 << int(np.log2(len(x))))
        hop = seg // 2
        win = np.hanning(seg)
        frames = [np.abs(np.fft.rfft(y[i:i + seg] * win)) ** 2 for i in range(0, n - seg + 1, hop)] or \
            [np.abs(np.fft.rfft(np.resize(y, seg) * win)) ** 2]
        sf = np.fft.rfftfreq(seg, 1 / rate)
        db = 10 * np.log10(np.mean(frames, axis=0) + 1e-12)
        band = (sf >= 60) & (sf <= min(6000, rate / 2 * 0.9))
        cut = np.zeros_like(sf)
        if band.sum() > 8:
            cut[band] = _peak_cuts(db[band], sf[band], TAME_OVER, tame_db)
        gain += np.interp(fr, sf, cut)
    z = np.fft.irfft(np.fft.rfft(y) * 10 ** (gain / 20), n)
    if pad:
        z = z[pad:pad + len(x)]
    return z.astype(np.float32)


def decode48(path: str, seconds: float = MAX_SECONDS) -> np.ndarray:
    """Audio of het geluid van een video -> mono float32 op 48 kHz (hoogstens `seconds`)."""
    r = subprocess.run(["ffmpeg", "-v", "error", *FF_IN, "-i", path, "-t", str(seconds), "-vn", "-ac", "1", "-ar", str(RATE),
                        "-f", "f32le", "-"], capture_output=True, timeout=300)
    if r.returncode != 0 or not r.stdout:
        raise RecError("opname niet te lezen: " + r.stderr.decode("utf-8", "replace")[-200:])
    x = np.frombuffer(r.stdout, dtype="<f4").astype(np.float32)
    if len(x) < RATE:
        raise RecError("opname is korter dan één seconde")
    return x


def find_regions(x: np.ndarray, cyl: int, engine: str = "petrol", rpm_max: int | None = None) -> dict:
    """Toerentalcurve en de stukken stationair / gas erop / gas los: {'curve': {times, rpms}, 'idle', 'accel',
    'decel'} met per stuk {start, end, rpm of rpm_start/rpm_end, conf} (tijden in seconden), of None."""
    from plugins import audio_core as AC
    AC.ensure()
    rt = AC.rpmtrack
    try:
        c = rt.curve2(x, cyl, engine, rpm_max)
    except ValueError as e:
        raise RecError(f"toerental niet te volgen: {e}") from None
    t, r = np.asarray(c["times"], float), np.asarray(c["rpms"], float)
    conf = c.get("conf")
    reg = rt.detect_regions2(t, r, conf, rt.level_at(x, t), engine)
    step = max(1, len(t) // 400)          # genoeg punten voor een grafiek
    return {"curve": {"times": [round(float(v), 3) for v in t[::step]], "rpms": [round(float(v)) for v in r[::step]]},
            "idle": reg.get("idle"), "accel": reg.get("acc"), "decel": reg.get("dec"), "_t": t, "_r": r}


def layers_from_clips(clips: dict, cyl: int, engine: str = "petrol") -> tuple:
    """({'accel': [Layer], 'decel': [...], 'idle': [...]}, info per stuk) uit knipsels per rol:
    clips[role] = {'x': mono float32 op 48 kHz, 'rpm' (idle) of 'rpm_start'/'rpm_end' (optioneel), 'guide'
    (optioneel: (tijden vanaf het begin van x, rpms)), 'start'/'end' en 'source' (alleen ter info)}."""
    from plugins import audio_core as AC
    from plugins import gta_bankfit as B
    AC.ensure()
    rt = AC.rpmtrack
    src, info = {k: [] for k in ROLES}, {}
    for role in ROLES:
        c = clips.get(role)
        if not c:
            info[role] = {"status": "missing"}
            continue
        seg = np.asarray(c["x"], dtype=np.float32)
        if len(seg) < MIN_REGION * RATE:
            info[role] = {"status": "skipped", "reason": f"stuk korter dan {MIN_REGION} s"}
            continue
        if role == "idle":
            rs = re_ = c.get("rpm")
        else:
            rs, re_ = c.get("rpm_start"), c.get("rpm_end")
        guide = c.get("guide")
        try:
            offs, _sc, sinfo = rt.segment_auto(seg, cyl, rs, re_, engine, guide=guide, compare=guide is None)
        except ValueError as ex:
            info[role] = {"status": "skipped", "reason": str(ex)}
            continue
        layer = B.Layer(seg, RATE, np.asarray(offs[:-1]), f"engine_{role}")
        if not layer.usable:
            info[role] = {"status": "skipped", "reason": "te weinig bruikbare motorcycli"}
            continue
        lo, hi = layer.span()
        src[role].append(layer)
        info[role] = {"status": "ok", "start": c.get("start"), "end": c.get("end"), "cycles": int(len(layer.hz)),
                      "rpm_lo": int(round(lo * 120)), "rpm_hi": int(round(hi * 120)), "ncc": sinfo.get("ncc"),
                      **({"source": c["source"]} if c.get("source") else {})}
    if not src["accel"]:
        raise RecError("geen bruikbaar stuk 'gas erop' in de opname: neem een stuk op waarin het toerental "
                       "duidelijk stijgt (bv. stationair naar hoog toerental), of kies het stuk zelf")
    return src, info


def layers_from_regions(x: np.ndarray, cyl: int, regions: dict, engine: str = "petrol") -> tuple:
    """Zoals layers_from_clips, voor stukken (start/end in seconden) uit één opname x; regions['_t'/'_r'] = de
    toerentalcurve van de hele opname (uit find_regions) dient als gids."""
    clips = {}
    for role in ROLES:
        reg = regions.get(role)
        if not reg:
            continue
        s, e = float(reg["start"]), float(reg["end"])
        c = {k: reg[k] for k in ("rpm", "rpm_start", "rpm_end") if reg.get(k) is not None}
        c.update(x=x[int(max(0.0, s) * RATE):int(min(len(x) / RATE, e) * RATE)], start=round(s, 2), end=round(e, 2))
        if regions.get("_t") is not None:
            t, r = regions["_t"], regions["_r"]
            m = (t >= s) & (t <= e)
            if m.sum() >= 2:
                c["guide"] = (t[m] - s, r[m])
        clips[role] = c
    return layers_from_clips(clips, cyl, engine)


def sibling(bank: str) -> str | None:
    """San Andreas: PORSCHE_P (speler) <-> PORSCHE_D (andere auto's)."""
    if len(bank) > 2 and bank[-2] == "_" and bank[-1] in "PD":
        return bank[:-1] + ("D" if bank[-1] == "P" else "P")
    return None


def car_terms(name: str, make: str = "", wish: str = ""):
    """(merk, merkwoorden, zoekopdrachten, controle-context, stock gewenst) met de regels van de FH6-automod."""
    from plugins.fh6audio import autoaudio as AA
    name = " ".join(name.split())[:100]
    make = (make or name.split(" ")[0]).strip()
    mw = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9-]+", make)] or [make.lower()]
    mw += [a for w in list(mw) for a in AA.MAKE_ALIAS.get(w, [])]
    ym = re.search(r"\b((?:19|20)\d\d)\b", name)
    year = int(ym.group(1)) if ym else None
    trim = AA.trim_context(name, "", wish, "")
    ctx = AA.car_context(mw, name, "", wish, "", year, None, trim)
    return make, mw, AA.rule_queries(make, name, wish), ctx, AA.stock_wanted(wish), year, trim


def _regions_from_body(raw) -> dict:
    """Zelf gekozen stukken (JSON): {'idle': {start, end, rpm?}, 'accel': {start, end, rpm_start?, rpm_end?}, ...}."""
    if not raw:
        return {}
    try:
        d = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise HTTPException(400, "stukken: geen geldige JSON") from None
    if not isinstance(d, dict):
        raise HTTPException(400, "stukken: verwacht een object")
    out = {}
    for role in ROLES:
        v = d.get(role)
        if not isinstance(v, dict):
            continue
        try:
            s, e = float(v["start"]), float(v["end"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, f"stuk {role}: start en end moeten getallen zijn") from None
        if not 0 <= s < e <= MAX_SECONDS:
            raise HTTPException(400, f"stuk {role}: begin moet voor het einde liggen, binnen {MAX_SECONDS} s")
        r = {"start": s, "end": e}
        for key in ("rpm", "rpm_start", "rpm_end"):
            if v.get(key) not in (None, ""):
                try:
                    val = float(v[key])
                except (TypeError, ValueError):
                    raise HTTPException(400, f"stuk {role}: {key} moet een getal zijn") from None
                if not 300 <= val <= 16000:
                    raise HTTPException(400, f"stuk {role}: {key} moet tussen 300 en 16000 liggen")
                r[key] = val
        out[role] = r
    return out


# ------------------------------------------------------------------ plugin
def register(app, C):
    root = C.DATA / "gta" / "bankrec"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    cache = {}       # id -> (tijd, opname, gevonden stukken); één of twee opnames tegelijk is genoeg

    def audio():
        if not getattr(C, "gta_audio", None):
            raise HTTPException(503, "GTA Geluid-plugin niet geladen")
        return C.gta_audio

    def cleanup():
        now = time.time()
        for p in root.iterdir():
            try:
                if now - p.stat().st_mtime > KEEP_SECONDS:
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
            except OSError:
                pass
        for rid in [r for r, v in cache.items() if now - v[0] > 3600]:
            cache.pop(rid, None)

    def rec_dir(rid):
        if not (isinstance(rid, str) and len(rid) == 16 and rid.isalnum()):
            raise HTTPException(404, "opname niet gevonden")
        d = root / rid
        if not (d / "rec.f32").is_file():
            raise HTTPException(404, "opname niet gevonden (verlopen na een dag: upload hem opnieuw)")
        return d

    def load(rid):
        with lock:
            if rid in cache:
                return cache[rid][1]
        d = rec_dir(rid)
        x = np.fromfile(d / "rec.f32", dtype="<f4")
        with lock:
            cache.clear()
            cache[rid] = (time.time(), x, None)
        return x

    def opts(body):
        try:
            cyl = int(body.get("cylinders") or 0)
        except (TypeError, ValueError):
            cyl = 0
        if not 1 <= cyl <= 16:
            raise HTTPException(400, "aantal cilinders moet tussen 1 en 16 liggen")
        engine = str(body.get("engine") or "petrol")
        if engine not in ENGINES:
            raise HTTPException(400, "motortype moet petrol, diesel of highrev zijn")
        rpm_max = body.get("rpm_max")
        try:
            rpm_max = int(rpm_max) if rpm_max not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(400, "maximaal toerental moet een getal zijn") from None
        if rpm_max is not None and not 1500 <= rpm_max <= 16000:
            raise HTTPException(400, "maximaal toerental moet tussen 1500 en 16000 liggen")
        try:
            semi = float(body.get("semitones") or 0.0)
        except (TypeError, ValueError):
            raise HTTPException(400, "halve tonen moet een getal zijn") from None
        if not -24 <= semi <= 24:
            raise HTTPException(400, "halve tonen moet tussen -24 en 24 liggen")
        return cyl, engine, rpm_max, semi

    def tone_opts(body):
        out = {}
        for key, top in TONE_LIMITS.items():
            try:
                v = float(body.get(key) or 0.0)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{key} moet een getal zijn") from None
            if not 0 <= v <= top:
                raise HTTPException(400, f"{key} moet tussen 0 en {top:g} liggen")
            out[key] = v
        return out

    def analyse(rid, cyl, engine, rpm_max):
        x = load(rid)
        key = (cyl, engine, rpm_max)
        with lock:
            hit = cache.get(rid)
            if hit and hit[2] and hit[2][0] == key:
                return x, hit[2][1]
        try:
            reg = find_regions(x, cyl, engine, rpm_max)
        except RecError as e:
            raise HTTPException(400, str(e)) from None
        with lock:
            cache[rid] = (time.time(), x, (key, reg))
        return x, reg

    def fit_src(k, bank, src, semi, tn=None, long=False):
        """(rijen, {pad: resultaat met audio}) voor één bank uit de lagen src. Verandert niets."""
        from plugins import gta_audio as GA
        from plugins import gta_bankfit as B
        a = audio()
        sounds = [it for it in a.bank_sounds(k, bank) if it["readable"]]
        if not sounds:
            raise HTTPException(404, f"motorbank {bank} heeft geen leesbare geluiden in deze game")
        originals, rows = [], []
        for it in sounds:
            try:
                y, rate, _ch = a.original_audio(k, it["path"])
            except HTTPException as e:          # a bank also holds small assets without sound (S_001 next to S_001_Loop)
                rows.append({"path": it["path"], "bank": bank, "name": it["name"], "status": "skipped", "duration": None,
                             "reason": str(e.detail), "kind": None, "layer": None, "rpm": None})
                continue
            o = {"key": it["path"], "x": y, "rate": rate, "role": B.sa_role(bank, it["name"]) if k == "sa" else None}
            if long:
                o["out_rate"] = LONG_RATE
                if B.repeats(o["role"], it["name"]) or a.looping(k, it["path"]):
                    o["seconds"] = LONG_SECONDS
            originals.append(o)
        if not originals:
            raise HTTPException(404, f"motorbank {bank} heeft geen leesbare geluiden in deze game")
        try:
            res = B.fit(originals, src, semi, "both")
        except B.FitError as e:
            raise HTTPException(400, str(e)) from None
        names = {it["path"]: it["name"] for it in sounds}
        out = {}
        for r in res:
            rows.append({"path": r["key"], "bank": bank, "name": names.get(r["key"], ""), "status": r["status"],
                         "duration": r.get("duration"), "reason": r.get("reason"), "kind": r.get("kind"),
                         "layer": r.get("layer"), "rpm": r.get("rpm")})
            if r["status"] == "ok":
                if tn and (tn["bass_db"] or tn["tame_db"]):
                    r["audio"] = tone(r["audio"], r["rate"], tn["bass_db"], tn["tame_db"], loop=r.get("kind") == "steady")
                if tn and tn.get("crackle") and r.get("layer") == "decel":
                    before = GA.loudness(r["audio"], r["rate"]) or 1e-9
                    r["audio"] = B.crackle(r["audio"], r["rate"], tn["crackle"], seed=len(out))
                    r["crackle_db"] = 20 * float(np.log10((GA.loudness(r["audio"], r["rate"]) or 1e-9) / before))
                out[r["key"]] = r
        return rows, out

    def commit(k, rows, out, label, extra_key, tn=None, long=False):
        a = audio()
        for row in rows:
            r = out.get(row["path"])
            if r is None:
                continue
            try:
                quiet = ((tn or {}).get("quiet_db", 0.0) if r.get("layer") == "decel" or
                         "idle" in (r.get("layer"), r.get("role")) else 0.0) + \
                    r.get("crackle_db", 0.0)        # pops come on top: the engine itself keeps its level
                st = a.replace_samples(k, row["path"], r["audio"], label, gain_db=quiet,
                                       extra={extra_key: {"rpm": r["rpm"], "kind": r["kind"], **(tn or {})}},
                                       rate=LONG_RATE if long else None, engine=True,
                                       ref_path=level_ref(C, k, row["bank"], row["name"]),
                                       loop=long and repeats(r.get("role"), row["name"]))
                row.update(bytes=st["bytes"], max=st["max"], quality=st["quality"])
            except HTTPException as e:
                row.update(status="skipped", reason=str(e.detail))
        return sum(1 for r in rows if r["status"] == "ok")

    def fit_bank(k, body):
        """(overzicht, {pad: resultaat met audio}) voor deze bank uit deze opname. Verandert niets."""
        k = T.game_key(k)
        bank = str(body.get("bank") or "")
        cyl, engine, rpm_max, semi = opts(body)
        a = audio()
        sounds = [it for it in a.bank_sounds(k, bank) if it["readable"]]
        if not sounds:
            raise HTTPException(404, f"motorbank {bank} heeft geen leesbare geluiden in deze game")
        x, found = analyse(str(body.get("id") or ""), cyl, engine, rpm_max)
        own = _regions_from_body(body.get("regions"))
        regions = {"_t": found["_t"], "_r": found["_r"]}
        for role in ROLES:
            regions[role] = own.get(role) or found.get(role)
        try:
            src, used = layers_from_regions(x, cyl, regions, engine)
        except RecError as e:
            raise HTTPException(400, str(e)) from None
        tn = tone_opts(body)
        rows, out = fit_src(k, bank, src, semi, tn, bool(body.get("long")))
        summary = {"bank": bank, "cylinders": cyl, "engine": engine, "semitones": semi, "tone": tn, "long": bool(body.get("long")), "regions": used,
                   "found": {r: found.get(r) for r in ROLES}, "curve": found["curve"], "sounds": rows,
                   "replaced": len(out), "skipped": len(rows) - len(out)}
        return summary, out

    @app.post("/api/gta/bankrec/upload")
    def upload(file: UploadFile = File(...)):
        cleanup()
        rid = secrets.token_hex(8)
        d = root / rid
        d.mkdir()
        try:
            with tempfile.NamedTemporaryFile(dir=d, suffix=".in", delete=False) as f:
                n = 0
                while chunk := file.file.read(1 << 20):
                    n += len(chunk)
                    if n > MAX_UPLOAD:
                        raise HTTPException(413, "bestand is groter dan 300 MB")
                    f.write(chunk)
            try:
                x = decode48(f.name)
            except RecError as e:
                raise HTTPException(400, str(e)) from None
            finally:
                Path(f.name).unlink(missing_ok=True)
            x.astype("<f4").tofile(d / "rec.f32")
            datafiles.write_text(d / "meta.json", json.dumps({"name": (file.filename or "")[-120:], "at": time.time()}))
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise
        return {"id": rid, "name": (file.filename or "")[-120:], "seconds": round(len(x) / RATE, 2)}

    @app.post("/api/gta/bankrec/analyse")
    def analyse_ep(body: dict):
        """Toerentalcurve en voorgestelde stukken van een geüploade opname (voor de grafiek en het kiezen)."""
        cyl, engine, rpm_max, _ = opts(body)
        _x, reg = analyse(str(body.get("id") or ""), cyl, engine, rpm_max)
        return {"curve": reg["curve"], **{r: reg.get(r) for r in ROLES}}

    @app.post("/api/gta/bankrec/{k}/preview")
    def preview(k: str, body: dict):
        return fit_bank(k, body)[0]

    @app.post("/api/gta/bankrec/{k}/apply")
    def apply(k: str, body: dict):
        """Bank vullen: elk gelukt sample wordt een vervanging in GTA Geluid (installeren gebeurt daar)."""
        fit, out = fit_bank(k, body)
        meta = {}
        try:
            meta = json.loads((rec_dir(str(body.get("id"))) / "meta.json").read_text())
        except (OSError, ValueError):
            pass
        label = f"Opname: {meta.get('name') or 'eigen opname'}"
        fit["replaced"] = commit(T.game_key(k), fit["sounds"], out, label, "bankrec", fit["tone"], bool(body.get("long")))
        fit["skipped"] = len(fit["sounds"]) - fit["replaced"]
        return fit

    C.gta_bankrec = type("GtaBankrecApi", (), {})()
    C.gta_bankrec.analyse, C.gta_bankrec.opts = analyse, opts
    C.gta_bankrec.youtube_videos = lambda *a: youtube_videos(*a)
    C.gta_bankrec.youtube_fetch = lambda *a: youtube_fetch(*a)
    C.gta_bankrec.generation = lambda j: generation(j)

    # ------------------------------------------------------------------ automatisch: van autonaam tot gevulde bank
    jobs = {}

    def fn(path, method="POST"):
        for r in app.routes:
            if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
                return r.endpoint
        raise HTTPException(503, f"{path} niet beschikbaar")

    def youtube_videos(j, step, count, shortest=None):
        """Search YouTube for the car of this job (name, make, wish, cylinders, engine): the `count` videos whose titles fit
        best, best first. step(nl, en) reports progress. Sets j['videos']. 'generation' = the engine of the generation in
        the title (S55 for a BMW M4 F82), or None. shortest = the least number of seconds, normally that of the FH6 audio mod."""
        from plugins.fh6audio import autoaudio as AA
        shortest = AA.MIN_DUR if shortest is None else shortest
        make, mw, queries, ctx, stock, year, trim = car_terms(j["name"], j["make"], j["wish"])
        step("zoekt: " + " | ".join(queries), "searching: " + " | ".join(queries))
        yt = fn("/api/youtube/search", "GET")
        seen, results = set(), []
        for q in queries + AA.fallback_queries(make, j["name"]):
            if len([r for r in results if r["check"] == "ok" and r["total"] >= 3]) >= count * 2:
                break
            try:
                hits = yt(q=q, n=10).get("results") or []
            except HTTPException as e:
                step(f"zoeken '{q}' mislukt: {e.detail}", f"search '{q}' failed: {e.detail}")
                continue
            for r in hits:
                if r["id"] in seen or (r.get("dur") and not shortest <= r["dur"] <= AA.MAX_DUR):
                    continue
                seen.add(r["id"])
                r["total"] = AA.title_score({**r, "dur": None}, mw, j["wish"], year, trim, stock, ctx)
                AA.classify(r, AA.title_check(r.get("title"), ctx, stock))
                if r["check"] != "ok":
                    r["total"] = min(r["total"], 2.9 if r["check"] != "weg" else 0.0)
                r["generation"] = AA.title_engine(r.get("title"), ctx)
                results.append(r)
        results.sort(key=lambda r: -r["total"])
        pick = [r for r in results if r["check"] == "ok" and r["total"] >= 3][:count] or \
            [r for r in results if r["check"] != "weg"][:1]
        j["videos"] = [{x: r.get(x) for x in ("id", "title", "channel", "dur", "total", "check")} for r in results[:8]]
        if not pick:
            raise RecError(f"geen bruikbare video's gevonden voor '{j['name']}': geef een gangbare naam "
                           "(merk, model, motor), bv. 'Mercedes-Benz E350 W213'")
        return pick

    def generation(j):
        """The engine of the generation in the name the user gave (S55 for "BMW M4 F82"), or None."""
        from plugins.fh6audio import autoaudio as AA
        return AA.title_engine(j["name"], car_terms(j["name"], j["make"], j["wish"])[3])

    def youtube_fetch(r, step):
        """Download the sound of one video of youtube_videos: {'path', 'title'}, or None (reported) when that fails."""
        title = (r.get("title") or "")[:70]
        step(f"downloaden: {title}", f"downloading: {title}")
        try:
            return fn("/api/youtube/fetch")({"id": r["id"]})
        except HTTPException as e:
            step(f"overgeslagen: {e.detail}", f"skipped: {e.detail}")
            return None

    def youtube_clips(j, step):
        """Fetch the best videos of the car of this job and pick the best part per role: {role: clip} for layers_from_clips."""
        from plugins.fh6audio import autoaudio as AA
        cyl, engine = j["cylinders"], j["engine"]
        pick, score = youtube_videos(j, step, AUTO_VIDEOS), fn("/api/recsearch/score")
        scores = []
        for r in pick:
            got = youtube_fetch(r, step)
            if not got:
                continue
            try:
                res = score({"path": got["path"], "cyl": cyl, "engine": engine})
            except HTTPException as e:
                step(f"overgeslagen: {e.detail}", f"skipped: {e.detail}")
                continue
            scores.append({"path": got["path"], "res": res, "title": got.get("title") or r.get("title"),
                           "total": r["total"]})
        if not scores:
            raise RecError("geen enkele video kon worden opgehaald en gescoord")
        segs = AA.pick_segments(scores, cyl)
        clips = {}
        for role in ROLES:
            for cand in segs.get(FH6_ROLE[role]) or []:
                try:
                    x = decode48(cand["path"], seconds=MAX_SECONDS)
                except RecError:
                    continue
                a_, b_ = int(cand["start"] * RATE), int(cand["end"] * RATE)
                c = {"x": x[a_:b_], "start": round(cand["start"], 2), "end": round(cand["end"], 2),
                     "source": (cand.get("title") or "")[:90]}
                c.update({kk: cand[kk] for kk in ("rpm", "rpm_start", "rpm_end") if cand.get(kk)})
                clips[role] = c
                break
        step("knipsels: " + ", ".join(f"{r} {c['start']}-{c['end']} s" for r, c in clips.items()),
             "clips: " + ", ".join(f"{r} {c['start']}-{c['end']} s" for r, c in clips.items()))
        return clips

    def auto_run(j):
        def step(nl, en):
            if j.get("cancel"):
                raise RecError("geannuleerd")
            j["log"].append({"t": time.time(), "nl": nl, "en": en})

        try:
            k, cyl, engine = j["game"], j["cylinders"], j["engine"]
            clips = youtube_clips(j, step)
            src, used = layers_from_clips(clips, cyl, engine)
            j["regions"] = used
            banks = [j["bank"]] + ([sibling(j["bank"])] if j["both"] and sibling(j["bank"]) else [])
            label = f"Auto: {j['name']}"
            j["sounds"], j["replaced"] = [], 0
            for bank in banks:
                if not audio().bank_sounds(k, bank):
                    continue
                step(f"bank {bank} vullen", f"filling bank {bank}")
                rows, out = fit_src(k, bank, src, j["semitones"], j["tone"], j["long"])
                j["replaced"] += commit(k, rows, out, label, "bankrec", j["tone"], j["long"])
                j["sounds"] += rows
            j["state"] = "done"
            step(f"klaar: {j['replaced']} samples vervangen; installeer in GTA Geluid",
                 f"done: {j['replaced']} samples replaced; install in GTA Sound")
        except (RecError, HTTPException) as e:
            j["state"], j["error"] = "error", str(getattr(e, "detail", e))
        except Exception as e:   # noqa: BLE001 - de taak mag de server niet laten vallen
            j["state"], j["error"] = "error", f"{type(e).__name__}: {e}"

    @app.post("/api/gta/bankrec/{k}/auto")
    def auto_start(k: str, body: dict):
        """Automatisch: echte auto opzoeken op YouTube en de bank ermee vullen (achtergrondtaak)."""
        k = T.game_key(k)
        cyl, engine, _rpm_max, semi = opts(body)
        tn = tone_opts(body)
        name = " ".join(str(body.get("name") or "").split())[:100]
        if len(name) < 3:
            raise HTTPException(400, "geef de naam van de echte auto (merk, model, motor)")
        bank = str(body.get("bank") or "")
        if not audio().bank_sounds(k, bank):
            raise HTTPException(404, f"motorbank {bank} niet gevonden in deze game")
        with lock:
            if any(j["state"] == "running" for j in jobs.values()):
                raise HTTPException(409, "er loopt al een automatische audiomod: wacht tot die klaar is")
            jid = secrets.token_hex(6)
            j = jobs[jid] = {"id": jid, "game": k, "bank": bank, "name": name,
                             "make": " ".join(str(body.get("make") or "").split())[:40],
                             "wish": " ".join(str(body.get("wish") or "").split())[:200], "cylinders": cyl,
                             "engine": engine, "semitones": semi, "tone": tn, "long": bool(body.get("long")), "both": bool(body.get("both", True)),
                             "state": "running", "log": [], "started": time.time()}
        threading.Thread(target=auto_run, args=(j,), daemon=True).start()
        return {"id": jid}

    @app.get("/api/gta/bankrec/auto/{jid}")
    def auto_status(jid: str):
        j = jobs.get(jid)
        if not j:
            raise HTTPException(404, "taak niet gevonden")
        return j

    @app.post("/api/gta/bankrec/auto/{jid}/cancel")
    def auto_cancel(jid: str):
        j = jobs.get(jid)
        if not j:
            raise HTTPException(404, "taak niet gevonden")
        j["cancel"] = True
        return {"ok": True}
