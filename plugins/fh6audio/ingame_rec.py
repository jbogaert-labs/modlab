"""Analyse van een in-game geluidsopname van het FH6-menu (modlab-audio\\rec_*.wav + .csv).

Het menu neemt het geluid van FH6 op en schrijft ernaast per ~33 ms de telemetrie (positie, snelheid, RPM als dat
adres gevonden is, Data Out van de game als die er is) op dezelfde klok. Hier wordt dat per toerental- of
snelheidsband samengevat, apart voor gas geven (acc) en gas los (dec), zodat een audiomod met wat de game er echt van
maakt kan worden vergeleken:
  - luidheid (RMS dBFS) en klankkleur (spectrale centroïde) per band;
  - gaten (stilte terwijl de auto rijdt), clipping, sprongen in luidheid tussen naburige banden (slechte overgang
    tussen granules), en het verschil tussen gas geven en gas los;
  - compare(): twee opnames (bv. origineel en mod) band per band.
Zonder RPM-adres en zonder Data Out wordt de snelheid (km/h) gebruikt.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re

import numpy as np
from scipy.io import wavfile

WIN_S = 0.1            # analysevenster
SILENT_DB = -60.0      # onder deze RMS: stil
GAP_MIN_S = 0.3        # zo lang stil terwijl de auto rijdt = gat
MOVING_MS = 3.0        # m/s
ACC_MS2 = 0.5          # lengteversnelling: boven = gas geven, onder -ACC = gas los
RPM_BAND = 500
SPEED_BAND = 20        # km/h
JUMP_DB = 6.0          # sprong tussen naburige banden
DEC_GAP_DB = (2.0, 8.0)  # gas los hoort zoveel dB onder gas geven te liggen (bouwregel: minstens 4 dB)


def read_wav(data: bytes):
    """-> (mono float32 in -1..1, samplerate)."""
    sr, x = wavfile.read(io.BytesIO(data))
    x = np.asarray(x)
    if x.dtype == np.int16:
        x = x.astype(np.float32) / 32768.0
    elif x.dtype == np.int32:
        x = x.astype(np.float32) / 2147483648.0
    elif x.dtype == np.uint8:
        x = (x.astype(np.float32) - 128.0) / 128.0
    else:
        x = x.astype(np.float32)
    if x.ndim == 2:
        x = x.mean(axis=1)
    return x, int(sr)


def read_csv(text: str):
    """-> dict kolom -> numpy-array (float)."""
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        return {}
    out = {}
    for k in rows[0]:
        try:
            out[k] = np.array([float(r.get(k) or 0) for r in rows], dtype=np.float64)
        except ValueError:
            continue
    return out


def _pedals(tel):
    """True als gas of rem ergens in de opname ingedrukt was."""
    return any(k in tel and tel[k].max() > 0 for k in ("throttle", "brake"))


def _phase(tel, tc, acc_long):
    """acc/dec/steady per venster: uit de gasknop als die er is (GTA), anders uit de lengteversnelling (FH6, en GTA met
    het toetsenbord: daar blijven gas en rem de hele opname 0)."""
    if _pedals(tel):
        thr = np.interp(tc, tel["t"], tel["throttle"])
        brk = np.interp(tc, tel["t"], tel.get("brake", np.zeros(len(tel["t"]))))
        return np.where(thr >= 128, "acc", np.where((thr < 30) & (brk < 128), "dec", "steady"))
    return np.where(acc_long > ACC_MS2, "acc", np.where(acc_long < -ACC_MS2, "dec", "steady"))


def _axis(tel):
    """Welke grootheid de banden bepaalt: ('rpm', waarden) of ('speed_kmh', waarden)."""
    n = len(tel.get("t", []))
    if n and tel.get("game_tele", np.zeros(n)).mean() > 0.5 and tel.get("game_rpm", np.zeros(n)).max() > 0:
        return "rpm", tel["game_rpm"]
    if n and tel.get("rpm_ok", np.zeros(n)).mean() > 0.5:
        return "rpm", tel["rpm"]
    sp = tel.get("game_speed") if n and tel.get("game_tele", np.zeros(n)).mean() > 0.5 else tel.get("speed")
    return "speed_kmh", (sp if sp is not None else np.zeros(n)) * 3.6


def windows(x, sr, win_s=WIN_S):
    """Per venster: begintijd, RMS dBFS, piek, spectrale centroïde (Hz)."""
    n = max(1, int(sr * win_s))
    k = len(x) // n
    if k == 0:
        return np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0)
    w = x[:k * n].reshape(k, n)
    rms = np.sqrt(np.mean(w * w, axis=1)) + 1e-12
    db = 20 * np.log10(rms)
    peak = np.abs(w).max(axis=1)
    S = np.abs(np.fft.rfft(w * np.hanning(n), axis=1))
    f = np.fft.rfftfreq(n, 1.0 / sr)
    cen = (S * f).sum(axis=1) / (S.sum(axis=1) + 1e-12)
    return np.arange(k) * win_s, db, peak, cen


def analyze(wav_bytes: bytes, csv_text: str):
    x, sr = read_wav(wav_bytes)
    tel = read_csv(csv_text)
    t0, db, peak, cen = windows(x, sr)
    if not len(t0) or "t" not in tel or len(tel["t"]) < 2:
        return {"ok": False, "error": {"nl": "opname te kort of zonder telemetrie", "en": "recording too short or without telemetry"}}
    tc = t0 + WIN_S / 2
    axis, av = _axis(tel)
    val = np.interp(tc, tel["t"], av)
    zeros = np.zeros(len(tel["t"]))
    game = tel.get("game_tele", zeros).mean() > 0.5
    speed = np.interp(tc, tel["t"], tel.get("game_speed", zeros) if game else tel.get("speed", zeros))
    acc = np.interp(tc, tel["t"], tel.get("acc_long", zeros))
    moving = speed > MOVING_MS
    if "in_car" in tel:
        moving &= np.interp(tc, tel["t"], tel["in_car"]) > 0.5
    loud = db > SILENT_DB
    phase = _phase(tel, tc, acc)
    step = RPM_BAND if axis == "rpm" else SPEED_BAND
    band = (np.floor(val / step) * step).astype(int)

    bands = []
    for b in sorted(set(band[loud & (moving | (axis == "rpm"))].tolist())):
        row = {"from": b, "to": b + step}
        for ph in ("acc", "dec", "steady"):
            m = (band == b) & (phase == ph) & loud
            if m.sum() >= 3:
                row[ph] = {"n": int(m.sum()), "db": round(float(np.median(db[m])), 1),
                           "db_p90": round(float(np.percentile(db[m], 90)), 1),
                           "centroid_hz": round(float(np.median(cen[m])))}
        if len(row) > 2:
            bands.append(row)

    findings = []
    if not val.any():
        findings.append({"kind": "no_telemetry",
                         "nl": "geen snelheid of toerental in de opname: alleen het geluid is bruikbaar, niet de banden",
                         "en": "no speed or rpm in the recording: only the sound is usable, not the bands"})
    elif "throttle" in tel and not _pedals(tel):
        findings.append({"kind": "no_pedals",
                         "nl": "gas en rem niet gemeten (toetsenbord?): gas geven en gas los zijn uit de snelheid afgeleid",
                         "en": "throttle and brake not measured (keyboard?): on and off throttle are derived from the speed"})
    # gaten: stil terwijl de auto rijdt
    gap_s, gaps = 0.0, []
    for i in range(len(tc)):
        if moving[i] and not loud[i]:
            gap_s += WIN_S
        else:
            if gap_s >= GAP_MIN_S:
                gaps.append({"at_s": round(float(tc[i] - gap_s), 1), "len_s": round(gap_s, 1), axis: round(float(val[i - 1]))})
            gap_s = 0.0
    if gaps:
        findings.append({"kind": "gap", "count": len(gaps), "items": gaps[:20],
                         "nl": f"{len(gaps)} keer stilte terwijl de auto reed (ontbrekende granules of een te stil kanaal)",
                         "en": f"{len(gaps)} silences while the car was moving (missing granules or a channel too quiet)"})
    clip = float((peak >= 0.999).mean())
    if clip > 0.005:
        findings.append({"kind": "clipping", "share": round(clip, 3),
                         "nl": f"clipping in {clip:.1%} van de opname: versterking omlaag",
                         "en": f"clipping in {clip:.1%} of the recording: lower the gain"})
    for ph in ("acc", "dec"):
        seq = [(r["from"], r[ph]["db"]) for r in bands if ph in r]
        for (a, da), (b, dbb) in zip(seq, seq[1:]):
            if b - a == step and abs(dbb - da) >= JUMP_DB:
                findings.append({"kind": "jump", "phase": ph, "from": a, "to": b + step, "db": round(dbb - da, 1),
                                 "nl": f"{ph}: sprong van {dbb - da:+.1f} dB tussen {a} en {b + step} {axis}",
                                 "en": f"{ph}: jump of {dbb - da:+.1f} dB between {a} and {b + step} {axis}"})
    diffs = [r["acc"]["db"] - r["dec"]["db"] for r in bands if "acc" in r and "dec" in r]
    if diffs:
        d = float(np.median(diffs))
        if not DEC_GAP_DB[0] <= d <= DEC_GAP_DB[1]:
            findings.append({"kind": "dec_level", "db": round(d, 1),
                             "nl": f"gas los ligt {d:.1f} dB onder gas geven (doel {DEC_GAP_DB[0]:.0f}-{DEC_GAP_DB[1]:.0f} dB)",
                             "en": f"off-throttle is {d:.1f} dB below on-throttle (target {DEC_GAP_DB[0]:.0f}-{DEC_GAP_DB[1]:.0f} dB)"})
    return {"ok": True, "axis": axis, "band": step, "duration_s": round(len(x) / sr, 1), "samplerate": sr,
            "peak_dbfs": round(20 * math.log10(float(peak.max()) + 1e-12), 1),
            "loud_db_median": round(float(np.median(db[loud])), 1) if loud.any() else None,
            "moving_share": round(float(moving.mean()), 2), "bands": bands, "findings": findings,
            "tele_source": "game" if game else "menu"}


def compare(a: dict, b: dict):
    """Band per band: b min a (luidheid in dB, centroïde als verhouding). a = referentie (bv. origineel)."""
    if a.get("axis") != b.get("axis"):
        return {"ok": False, "error": {"nl": "opnames gebruiken een andere as (RPM of snelheid)",
                                       "en": "recordings use a different axis (RPM or speed)"}}
    ref = {r["from"]: r for r in a.get("bands", [])}
    rows = []
    for r in b.get("bands", []):
        o = ref.get(r["from"])
        if not o:
            continue
        row = {"from": r["from"], "to": r["to"]}
        for ph in ("acc", "dec", "steady"):
            if ph in r and ph in o:
                row[ph] = {"db": round(r[ph]["db"] - o[ph]["db"], 1),
                           "centroid": round(r[ph]["centroid_hz"] / max(1, o[ph]["centroid_hz"]), 2)}
        if len(row) > 2:
            rows.append(row)
    return {"ok": True, "axis": a["axis"], "bands": rows}


# ------------------------------------------------------------------------------------------------ opnames op de game-pc
# Gedeeld door FH6 Menu en GTA Menu: de map modlab-audio naast de add-on, via de bestandstoegang van ModLab (SMB/lokaal).
REC_DIR = "modlab-audio"
REC_RE = re.compile(r"rec_\d{8}_\d{6}")
REC_MAX = 400 * 1024 * 1024        # ~35 min stereo 48 kHz 16 bit; de menu's stoppen zelf na 10 min


class RecError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail["en"])
        self.status, self.detail = status, detail


def rec_name(name):
    name = str(name or "").removesuffix(".wav")
    if not REC_RE.fullmatch(name):
        raise RecError(400, {"nl": "ongeldige opname", "en": "invalid recording"})
    return name


def _join(*parts):
    return "/".join(p.strip("/") for p in parts if p and p.strip("/"))


def list_recordings(f, addon_dir, cache):
    try:
        ents = f.listdir(_join(addon_dir, REC_DIR))
    except Exception:
        ents = []
    names = {e.name for e in ents}
    out = []
    for e in ents:
        n = e.name.removesuffix(".wav")
        if e.name.endswith(".wav") and REC_RE.fullmatch(n):
            out.append({"name": n, "csv": f"{n}.csv" in names, "analyzed": (cache / f"{n}.json").is_file()})
    return sorted(out, key=lambda r: r["name"], reverse=True)


def report(f, addon_dir, name, cache):
    """Analyse van een opname (gecachet als <cache>/<naam>.json)."""
    name = rec_name(name)
    cache.mkdir(parents=True, exist_ok=True)
    cached = cache / f"{name}.json"
    if cached.is_file():
        return json.loads(cached.read_text())
    d = _join(addon_dir, REC_DIR)
    wav, csvp = _join(d, f"{name}.wav"), _join(d, f"{name}.csv")
    if f.find(wav) is None or f.find(csvp) is None:
        raise RecError(404, {"nl": "opname niet gevonden", "en": "recording not found"})
    if (f.size(wav) or 0) > REC_MAX:
        raise RecError(413, {"nl": "opname te groot", "en": "recording too large"})
    rep = analyze(f.read_bytes(wav), f.read_bytes(csvp).decode("utf-8", "replace"))
    rep["name"] = name
    if rep.get("ok"):
        cached.write_text(json.dumps(rep))
    return rep


def analyze_request(f, addon_dir, body, cache):
    """{"name": ...} -> {"report"}; met "ref" ook {"ref", "compare"} (ref = bv. het originele geluid)."""
    rep = report(f, addon_dir, body.get("name"), cache)
    out = {"report": rep}
    if body.get("ref") and rep.get("ok"):
        ref = report(f, addon_dir, body.get("ref"), cache)
        out["ref"] = ref
        out["compare"] = compare(ref, rep) if ref.get("ok") else None
    return out
