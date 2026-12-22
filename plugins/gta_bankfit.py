"""Motorgeluid uit een GTA V-.awc omzetten naar de samples van een motorbank van de Trilogy (rekenwerk, geen web).

Het probleem: een motorbank van de Definitive Edition is een handvol korte samples (stationair, een oplopende
toerenhelling, een vaste hoge toon, gas los, ...) die de game zelf hoger en lager afspeelt. GTA V heeft per auto
lange opnames die door de toeren lopen, met een lijst 'korrels': waar elke motorcyclus begint en hoe hoog hij klinkt.

De omzetting, per sample van de bank:
  1. meet het origineel: is er een toonhoogte (anders blijft het sample zoals het is), en hoe loopt die in de tijd
     (vaste toon of helling);
  2. leg de toonhoogtes van de hele bank op het toerenbereik van de GTA V-opname: alle samples met dezelfde factor,
     zodat hun onderlinge verhouding blijft (de game schuift ertussen), het laagste sample onderin het bereik;
  3. bouw het nieuwe sample uit korrels: per motorcyclus de korrel die het dichtst bij de gevraagde toonhoogte ligt,
     precies op lengte gebracht, cyclus na cyclus aan elkaar met een korte overgang. Een vaste toon wordt zo een
     naadloze loop van een geheel aantal cycli; een helling volgt de lijn van het origineel (omhoog uit de
     gas-erop-opname, omlaag uit de gas-los-opname, laag stationair uit de stationair-opname).
Motor en uitlaat (twee lagen in de .awc) worden apart gebouwd en gemengd. Volume en codering doet gta_audio.

Wat ModLab niet kan weten is welke toonhoogte de game bij welk toerental verwacht: daarom is er `semitones` om de
hele bank hoger of lager te leggen, en kun je per sample het toerental zelf opgeven (`rpm`).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from math import gcd
from pathlib import Path

import numpy as np
from scipy import signal

TRACK_RATE = 16000
F_MIN, F_MAX = 12.0, 480.0
BINS_PER_OCT = 30
MIN_SECONDS = 0.12
PITCHED = 0.45          # gemiddelde gelijkenis van cyclus tot cyclus waarboven een sample een toonhoogte heeft
STEADY = 1.08           # verhouding hoog/laag waaronder de toon als vast geldt
LONG_RATE, LONG_SECONDS = 44100, 6.0       # rebuilt sounds: full quality, and a loop that is not one frozen tone
REACH = 1.35            # zoveel mag een korrel hoger/lager gemaakt worden buiten het bereik van de opname


class FitError(Exception):
    pass


# -------------------------------------------------------------------- toonhoogte van een sample volgen
def _resample(x, src, dst):
    if src == dst or not len(x):
        return x.astype(np.float32)
    g = gcd(int(src), int(dst))
    return signal.resample_poly(x, int(dst) // g, int(src) // g).astype(np.float32)


def _resample_loop(x, src, dst):
    """Zoals _resample, maar voor een loop: het filter ziet het einde overlopen in het begin, zodat de naad na het
    omrekenen nog steeds klopt."""
    if src == dst or not len(x):
        return x.astype(np.float32)
    pad = min(len(x), int(src * 0.03) + 64)
    y = _resample(np.concatenate([x[-pad:], x, x[:pad]]), src, dst)
    n = int(round(len(x) * dst / src))
    a = int(round(pad * dst / src))
    return y[a:a + n]


def track_pitch(x: np.ndarray, rate: int, fmin: float = F_MIN, fmax: float = F_MAX, hop: float = 0.02):
    """Herhalingsfrequentie in de tijd: (tijden, Hz, gelijkenis 0-1). Lege rijen als het sample te kort is.
    Per venster de genormaliseerde autocorrelatie, daarna de vloeiendste lijn erdoor (dynamisch programmeren)."""
    y = _resample(np.asarray(x, dtype=np.float32), rate, TRACK_RATE).astype(np.float64)
    y -= y.mean() if len(y) else 0.0
    if len(y) < TRACK_RATE * MIN_SECONDS:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    sos = signal.butter(4, [20.0, 1500.0], btype="band", fs=TRACK_RATE, output="sos")
    y = signal.sosfiltfilt(sos, y) if len(y) > 60 else y
    lmax = int(TRACK_RATE / fmin)
    # korte samples: het venster krimpt mee, en daarmee de laagste toon die te meten is
    W = int(min(0.20 * TRACK_RATE, len(y) // 2))
    lmax = min(lmax, len(y) - W - 1)
    lmin = max(2, int(TRACK_RATE / fmax))
    if W < 64 or lmax <= lmin + 4:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    h = max(1, int(hop * TRACK_RATE))
    starts = np.arange(0, len(y) - W - lmax, h)
    if not len(starts):
        starts = np.array([0])
    nbins = int(np.ceil(np.log2((TRACK_RATE / lmin) / (TRACK_RATE / lmax)) * BINS_PER_OCT)) + 1
    freqs = (TRACK_RATE / lmax) * 2.0 ** (np.arange(nbins) / BINS_PER_OCT)
    lags = TRACK_RATE / freqs
    n = 1 << int(np.ceil(np.log2(2 * (W + lmax))))
    E = np.empty((len(starts), nbins))
    full = []
    csum = np.concatenate([[0.0], np.cumsum(y * y)])
    for i, s in enumerate(starts):
        seg = y[s:s + W + lmax]
        a = np.zeros(n)
        a[:W] = seg[:W]
        r = np.fft.irfft(np.conj(np.fft.rfft(a)) * np.fft.rfft(seg, n), n)[:lmax + 1]
        e0 = csum[s + W] - csum[s]
        el = csum[s + W + np.arange(lmax + 1)] - csum[s + np.arange(lmax + 1)]
        ncc = r / np.sqrt(np.maximum(e0 * el, 1e-18))
        full.append(ncc)
        E[i] = np.interp(lags, np.arange(lmax + 1), ncc)
    # lichte voorkeur voor de hoogste frequentie die past: anders wint een veelvoud van de periode even vaak
    score = E + 0.02 * np.arange(nbins) / BINS_PER_OCT
    K, lam = 6, 0.012
    D = score[0].copy()
    back = np.zeros((len(starts), nbins), dtype=np.int32)
    idx = np.arange(nbins)
    for i in range(1, len(starts)):
        best, arg = np.full(nbins, -np.inf), np.zeros(nbins, dtype=np.int32)
        for k in range(-K, K + 1):
            src = idx - k
            ok = (src >= 0) & (src < nbins)
            v = np.where(ok, D[np.clip(src, 0, nbins - 1)] - lam * abs(k), -np.inf)
            upd = v > best
            best[upd], arg[upd] = v[upd], np.clip(src, 0, nbins - 1)[upd]
        D = best + score[i]
        back[i] = arg
    path = np.zeros(len(starts), dtype=np.int32)
    path[-1] = int(np.argmax(D))
    for i in range(len(starts) - 1, 0, -1):
        path[i - 1] = back[i, path[i]]
    f = np.empty(len(starts))
    strength = np.empty(len(starts))
    for i, b in enumerate(path):       # verfijnen op hele samples rond de gekozen bak
        lo = max(lmin, int(lags[b] / 1.025))
        hi = min(lmax, int(np.ceil(lags[b] * 1.025)))
        j = lo + int(np.argmax(full[i][lo:hi + 1]))
        c = full[i]
        d = 0.0
        if lmin < j < lmax:
            den = c[j - 1] - 2 * c[j] + c[j + 1]
            if abs(den) > 1e-12:
                d = float(np.clip(0.5 * (c[j - 1] - c[j + 1]) / den, -0.5, 0.5))
        f[i], strength[i] = TRACK_RATE / (j + d), c[j]
    times = (starts + W / 2) / TRACK_RATE
    return times, f, strength


def firing_multiple(x: np.ndarray, rate: int, times: np.ndarray, f: np.ndarray, share: float = 0.6) -> int:
    """De tracker vindt de periode waarna de golfvorm zich herhaalt: bij een motor is dat soms één ontsteking en
    soms een hele cyclus (alle cilinders), afhankelijk van het toerental. Voor een vaste maat over de hele bank
    zoeken we de ontstekingsfrequentie: het grootste veelvoud m waarbij de boventonen van m x f nog het grootste deel
    (share) van de energie op de boventonen van f dragen.
    Het sample wordt eerst uitgerekt tot de toon vast is (zo vervagen de lijnen niet bij een helling)."""
    y = _resample(np.asarray(x, dtype=np.float32), rate, TRACK_RATE).astype(np.float64)
    if len(f) < 2 or len(y) < TRACK_RATE * MIN_SECONDS:
        return 1
    sos = signal.butter(4, [20.0, 1200.0], btype="band", fs=TRACK_RATE, output="sos")
    y = signal.sosfiltfilt(sos, y - y.mean())
    t = np.arange(len(y)) / TRACK_RATE
    ft = np.interp(t, times, f)
    phase = np.concatenate([[0.0], np.cumsum(ft[:-1]) / TRACK_RATE])        # aantal perioden sinds het begin
    cycles = int(np.floor(phase[-1]))
    if cycles < 4:
        return 1
    per = int(min(2048, max(32, np.ceil(2.5 * 1200.0 / max(float(np.min(f)), 1.0)))))
    grid = np.arange(cycles * per) / per
    z = np.interp(np.interp(grid, phase, t), t, y)
    S = np.abs(np.fft.rfft(z * np.hanning(len(z)))) ** 2
    top = int(min(len(S) // cycles - 1, 1200.0 / max(float(np.median(f)), 1.0)))    # hoogste orde onder 1200 Hz
    if top < 2:
        return 1
    orders = np.arange(1, top + 1)
    e = np.array([S[max(0, o * cycles - 2):o * cycles + 3].sum() for o in orders])
    total = float(e.sum())
    if total <= 0:
        return 1
    best = 1
    for m in (2, 3, 4, 5, 6, 8):
        if m <= top and float(e[m - 1::m].sum()) / total >= share:
            best = m
    return best


def describe(x: np.ndarray, rate: int) -> dict:
    """Wat voor sample is dit: {'pitched', 'steady', 'f_lo', 'f_hi', 'f_med', 'rising', 'times', 'curve', ...}"""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    dur = len(x) / rate if rate else 0.0
    out = {"duration": round(dur, 3), "pitched": False, "steady": False, "strength": 0.0}
    if dur < MIN_SECONDS:
        out["reason"] = "te kort"
        return out
    if float(np.sqrt(np.mean(x * x))) < 1e-4:
        out["reason"] = "stil"
        return out
    t, f, s = track_pitch(x, rate)
    if not len(f):
        out["reason"] = "te kort om een toonhoogte te meten"
        return out
    out["strength"] = round(float(np.mean(s)), 3)
    if out["strength"] < PITCHED:
        out["reason"] = "geen duidelijke toonhoogte: geen motorgeluid, of te ruizig"
        return out
    if len(f) >= 5:
        f = signal.medfilt(f, 5)
    out["multiple"] = firing_multiple(x, rate, t, f)
    f = f * out["multiple"]
    lo, hi = float(np.percentile(f, 8)), float(np.percentile(f, 92))
    n = max(1, len(f) // 4)
    out.update(pitched=True, steady=hi / lo < STEADY, f_lo=lo, f_hi=hi, f_med=float(np.median(f)),
               rising=float(np.median(f[-n:])) >= float(np.median(f[:n])), times=t, curve=f)
    return out


# -------------------------------------------------------------------- bron: opnames met korrels
class Layer:
    """Eén opname met korrels (bv. motor gas erop). pos = begin van elke korrel, hz = toonhoogte per korrel."""

    def __init__(self, x: np.ndarray, rate: int, pos: np.ndarray, name: str = ""):
        self.x, self.rate, self.name = np.asarray(x, dtype=np.float32), int(rate), name
        pos = np.unique(np.asarray(pos, dtype=np.int64))
        pos = pos[(pos >= 0) & (pos < len(self.x))]
        ln = np.diff(np.append(pos, len(self.x)))
        # de laatste korrel loopt tot het einde van de opname en is zelden een hele cyclus: weg ermee
        keep = np.ones(len(pos), bool)
        if len(pos):
            keep[-1] = False
        keep &= (ln >= self.rate / 500) & (ln <= self.rate / 2)
        self.pos, self.len = pos[keep], ln[keep]
        self.hz = (self.rate / self.len).astype(np.float64) if len(self.len) else np.zeros(0)
        if len(self.hz) >= 5:       # losse uitschieters (een gemiste cyclus) tellen niet mee bij het kiezen
            med = signal.medfilt(self.hz, 5)
            ok = np.abs(np.log(self.hz / np.maximum(med, 1e-9))) < np.log(1.25)
            self.pos, self.len, self.hz = self.pos[ok], self.len[ok], self.hz[ok]
        self.order = np.argsort(self.hz)
        self.sorted = self.hz[self.order]

    @property
    def usable(self) -> bool:
        return len(self.hz) >= 3

    def span(self):
        """Bruikbaar toonbereik (Hz) van deze opname."""
        return float(np.percentile(self.hz, 4)), float(np.percentile(self.hz, 96))

    def near(self, f: float, tol: float = 1.04):
        """Nummers van de korrels binnen tol van f; minstens de drie dichtstbijzijnde."""
        a = np.searchsorted(self.sorted, f / tol)
        b = np.searchsorted(self.sorted, f * tol)
        if b - a < 3:
            c = int(np.clip(np.searchsorted(self.sorted, f), 1, len(self.sorted) - 1))
            a, b = max(0, c - 2), min(len(self.sorted), c + 2)
        return self.order[a:b]


def schedule(curve, duration: float):
    """Begintijden en toonhoogte van elke cyclus voor een lijn f(t): (tijden, Hz, totale duur).
    Minstens één cyclus; een vaste toon eindigt op een hele cyclus (naadloze loop)."""
    t, ts, fs = 0.0, [], []
    while t < duration - 1e-9 or not ts:
        f = float(max(curve(t), 1.0))
        if ts and t + 0.5 / f > duration:
            break
        ts.append(t)
        fs.append(f)
        t += 1.0 / f
        if len(ts) > 20000:
            raise FitError("te veel cycli voor één sample")
    return np.array(ts), np.array(fs), t


def synth(layer: Layer, times: np.ndarray, hz: np.ndarray, total: float, seed: int = 0, loop: bool = True,
          xf_ms: float = 3.0) -> np.ndarray:
    """Bouw geluid op het tempo van `times`/`hz` uit de korrels van één opname (op de samplerate van de opname).
    Opeenvolgende korrels blijven waar het kan op elkaar volgen (zo klinkt het als de opname zelf); bij een sprong
    naar een andere korrel loopt de vorige een paar milliseconden door onder de nieuwe."""
    if not layer.usable:
        raise FitError(f"opname {layer.name}: te weinig korrels")
    rate = layer.rate
    rng = np.random.default_rng(seed)
    n_total = max(1, int(round(total * rate)))
    xf = max(4, int(xf_ms / 1000 * rate))
    out = np.zeros(n_total + xf, dtype=np.float64)
    ramp = np.linspace(0.0, 1.0, xf, endpoint=False)
    starts = np.round(times * rate).astype(np.int64)
    prev = -1
    pos_of = {int(p): i for i, p in enumerate(layer.pos)}
    for k, f in enumerate(hz):
        s0 = int(starts[k])
        s1 = int(starts[k + 1]) if k + 1 < len(starts) else n_total
        n = max(4, s1 - s0)
        cand = layer.near(float(f))
        nxt = pos_of.get(int(layer.pos[prev] + layer.len[prev])) if prev >= 0 else None
        if nxt is not None and nxt in cand:
            g = nxt
        else:
            pool = cand[cand != prev] if len(cand) > 1 else cand
            # begin vooraan in het bandje, dan kan de korrel daarna een tijd gewoon doorlopen
            low = pool[np.argsort(layer.pos[pool])][:max(1, len(pool) // 2)]
            g = int(rng.choice(low))
        a, ln = int(layer.pos[g]), int(layer.len[g])
        ratio = ln / n
        src_n = ln + int(np.ceil(xf * ratio)) + 2
        seg = layer.x[a:a + src_n]
        if len(seg) < src_n:
            seg = np.concatenate([seg, np.zeros(src_n - len(seg), dtype=np.float32)])
        piece = np.interp(np.arange(n + xf) * ratio, np.arange(src_n), seg)
        if k or loop:
            piece[:xf] *= ramp
        piece[n:] *= 1.0 - ramp
        end = min(s0 + n + xf, len(out))
        out[s0:end] += piece[:end - s0]
        prev = g
    if loop:
        out[:xf] += out[n_total:n_total + xf]       # de staart van de laatste cyclus loopt over in de eerste
    return out[:n_total].astype(np.float32)


def render(layers: list, curve, duration: float, out_rate: int, seed: int = 0, loop: bool = True,
           weights=None) -> np.ndarray:
    """Alle lagen (motor, uitlaat) op dezelfde lijn bouwen en mengen, op out_rate. Mono float32."""
    times, hz, total = schedule(curve, duration)
    mix = None
    for i, lay in enumerate(layers):
        y = synth(lay, times, hz, total, seed + i, loop)
        y = (_resample_loop if loop else _resample)(y, lay.rate, out_rate) * (weights[i] if weights else 1.0)
        n = int(round(total * out_rate))
        if len(y) < n:      # een sample te kort door afronden: bij een loop loopt het begin door, anders het einde
            y = np.concatenate([y, y[:n - len(y)] if loop else np.full(n - len(y), y[-1] if len(y) else 0.0,
                                                                         dtype=np.float32)])
        y = y[:n]
        mix = y if mix is None else mix + y
    if mix is None:
        raise FitError("geen bruikbare opname")
    return mix.astype(np.float32)


def source_span(source: dict):
    """Toonbereik (Hz) dat alle gas-erop-lagen delen, of None."""
    acc = [la for la in source.get("accel", []) if la.usable]
    if not acc:
        return None
    lo = max(la.span()[0] for la in acc)
    hi = min(la.span()[1] for la in acc)
    return (lo, hi) if hi > lo * 1.2 else None


# What San Andreas uses each sample of an engine bank for. The numbers are fixed in the game: the player's bank (_P) holds
# acceleration, the top gear and lifting off; the other bank (_D) holds revving and idle, and the player's car idles
# with that one too.
SA_ROLES = {"P": ("accel", "cruise", "decel"), "D": ("rev", "idle")}
SA_NAME = re.compile(r"(?:^|/)S_(\d+)(?:_(?:Start|Loop))?(?:\.uexp)?$", re.I)


@lru_cache(maxsize=1)
def _sa_banks() -> frozenset:
    """The engine banks that a car or bike uses, and the free ones (planes, boats and trains number their sounds differently)."""
    d = json.loads((Path(__file__).resolve().parent / "gta_audio_sa_banks.json").read_text())
    ids = {i for pair in d["models"].values() for i in pair} | {i for _n, *pair in d["free_slots"] for i in pair}
    return frozenset("GENRL/" + d["banks"][str(i)] for i in ids if str(i) in d["banks"])


def sa_role(bank: str, name: str) -> str | None:
    """'accel', 'cruise', 'decel', 'rev' or 'idle' for a sound of a San Andreas engine bank, None when unknown."""
    m = SA_NAME.search(name)
    if not m or bank not in _sa_banks():
        return None
    roles = SA_ROLES.get(bank[-1:], ())
    n = int(m.group(1))
    return roles[n] if n < len(roles) else None


def repeats(role: str | None, name: str) -> bool:
    """Whether the game holds this sound: idle, revving and the top gear. Some originals (idle of the ATV bank) lack the
    loop flag and fall silent after a fraction of a second."""
    return role in ("idle", "rev", "cruise") and not re.search(r"_Start(\.uexp)?$", name)


def level_ref(C, k: str, bank: str, name: str) -> str | None:
    """The sound whose level a new engine sample follows. For a free bank that a car uses as its own: the same sound in
    the bank that car has in the original game, so it stays as loud as the other cars. None: the sound itself."""
    slots = getattr(C, "gta_audioslots", None)
    own = slots.original_bank(k, bank) if slots else None
    if not own:
        return None
    return next((it["path"] for it in C.gta_audio.bank_sounds(k, own) if it["name"] == name and it["readable"]), None)


def full_climb(times: np.ndarray, f: np.ndarray) -> np.ndarray:
    """Pitch line of an acceleration that climbs until the last moment. The game changes gear when the sample ends, so
    a drop before the end is heard as the engine giving up before the shift."""
    if len(f) < 5 or times[-1] <= times[0]:
        return f
    smooth = np.convolve(np.pad(f, 2, mode="edge"), np.ones(5) / 5, mode="valid")
    top = int(np.argmax(smooth))
    if top == len(f) - 1 or float(np.min(smooth[top:])) > smooth[top] * 0.97:
        return f
    span = times[-1] - times[0]
    if times[top] - times[0] < span / 2:            # an early peak: hold it, stretching would make the climb too slow
        return np.maximum.accumulate(smooth)
    return np.interp(times[0] + (times - times[0]) * (times[top] - times[0]) / span, times, smooth)


def wander(f: float, seconds: float):
    """Pitch line of a held engine speed: about one percent up and down, and back at the start after `seconds`."""
    w = 2 * np.pi / seconds
    return lambda t: f * (1 + 0.007 * np.sin(w * t) + 0.004 * np.sin(3 * w * t) + 0.003 * np.sin(7 * w * t))


def transposition(descs: list, span, semitones: float = 0.0) -> float:
    """Eén factor voor de hele bank: toonhoogte in het nieuwe sample = factor x toonhoogte van het origineel."""
    pitched = [d for d in descs if d.get("pitched")]
    if not pitched:
        return 1.0
    fo_lo, fo_hi = min(d["f_lo"] for d in pitched), max(d["f_hi"] for d in pitched)
    lo, hi = span
    so, ss = fo_hi / fo_lo, hi / lo
    if so <= ss:        # past: laagste sample onderin, met een kwart van de vrije ruimte eronder
        c = lo / fo_lo * (ss / so) ** 0.25
    else:               # bank is breder dan de opname: in het midden leggen
        c = np.sqrt(lo * hi) / np.sqrt(fo_lo * fo_hi)
    return float(c * 2.0 ** (semitones / 12.0))


def fit(originals: list, source: dict, semitones: float = 0.0, mix: str = "both", rpm: dict | None = None,
        seed: int = 1, engine_weight: float = 1.0) -> list:
    """originals = [{'key', 'x' (float32, mono of [n, kanalen]), 'rate'}]; source = {'accel': [Layer], 'decel':
    [Layer], 'idle': [Layer]} (elk motor en/of uitlaat). rpm = {key: toerental} om één sample zelf te bepalen.
    Geeft per origineel {'key', 'status' ('ok' of 'skipped'), 'reason', 'audio' (mono float32 op 'rate'), 'rate',
    'f_orig', 'rpm', 'kind' ('steady'/'ramp'), 'layer'}.
    engine_weight: level of the engine layers next to the exhaust layers when both are used (1 = equal; the engine
    layer of a GTA V sound is the intake/mechanical side and often sounds shrill when played higher).
    Optional per original: 'out_rate' (sample rate of the result) and 'seconds' (length of a steady sound that the game
    loops; its pitch then moves a little, so it does not sound like one frozen tone) and 'role' (see sa_role). A sound
    X_Start is built at the engine speed of X_Loop, which follows it without a pause."""
    span = source_span(source)
    if span is None:
        raise FitError("de .awc heeft geen bruikbare engine_accel of exhaust_accel met korrels")

    def pick(names):
        ls = [la for la in source.get(names, []) if la.usable]
        if mix in ("engine", "exhaust"):
            sel = [la for la in ls if la.name.startswith(mix)]
            ls = sel or ls
        return ls

    acc, dec, idle = pick("accel"), pick("decel"), pick("idle")
    idle_hz = float(np.median(np.concatenate([la.hz for la in idle]))) if idle else None
    descs = [describe(o["x"], o["rate"]) for o in originals]
    c = transposition(descs, span, semitones)
    lo, hi = span
    rpm = dict(rpm or {})
    by_key = {o["key"]: d for o, d in zip(originals, descs)}
    for i, o in enumerate(originals):
        m = re.match(r"(.+)_Start(\.uexp)?$", o["key"])
        loop_key = f"{m.group(1)}_Loop{m.group(2) or ''}" if m else None
        loop_d = by_key.get(loop_key)
        if loop_d is None or descs[i].get("reason") == "stil":
            continue
        if loop_key in rpm:
            rpm.setdefault(o["key"], rpm[loop_key])
        elif loop_d.get("pitched") and loop_d["steady"]:
            descs[i] = {**loop_d, "duration": descs[i]["duration"], "strength": descs[i]["strength"]}
    out = []
    for i, (o, d) in enumerate(zip(originals, descs)):
        rate = int(o.get("out_rate") or o["rate"])
        res = {"key": o["key"], "rate": rate, "duration": d["duration"], "strength": d["strength"], "role": o.get("role")}
        want = rpm.get(o["key"])
        role = o.get("role")
        loops = bool(re.search(r"_Loop(\.uexp)?$", o["key"]))
        lift = role == "decel" and bool(dec) and (d["pitched"] or not loops and d.get("reason") not in ("te kort", "stil"))
        if not d.get("pitched") and not want and not lift:
            out.append(dict(res, status="skipped", reason=d.get("reason", "geen toonhoogte")))
            continue
        if lift and not want and not loops and not (d.get("pitched") and not d["steady"] and not d["rising"]):
            # lifting off always runs down, also where the original is too noisy or too short to show it
            top = float(np.clip(c * d["f_hi"], lo * 1.3, hi)) if d.get("pitched") else lo + 0.7 * (hi - lo)
            tt = np.linspace(0.0, d["duration"], 24)
            line = np.maximum(top * 0.55 ** (tt / max(d["duration"], 0.5)), lo / REACH)
            d = {**d, "times": tt, "curve": line / c, "steady": False, "rising": False, "f_med": d.get("f_med")}
        if want:
            f_fix = float(want) / 120.0
            curve, steady, rising, f_ref = (lambda t, v=f_fix: v), True, True, d.get("f_med")
        elif d["steady"]:
            f_fix = float(np.clip(c * d["f_med"], lo / REACH, hi * REACH))
            curve, steady, rising, f_ref = (lambda t, v=f_fix: v), True, True, d["f_med"]
        else:
            tt = d["times"]
            ff = np.clip(c * d["curve"], lo / REACH, hi * REACH)
            if role == "accel" and d["rising"]:
                ff = full_climb(tt, ff)
            curve, steady, rising, f_ref = (lambda t, a=tt, b=ff: float(np.interp(t, a, b))), False, d["rising"], \
                d["f_med"]
        layers, which = acc, "accel"
        if lift:
            layers, which = dec, "decel"
        elif steady and idle and role != "cruise" and (f_fix <= idle_hz * 1.12 or f_fix < lo):
            layers, which = idle, "idle"
        elif not steady and not rising and dec:
            layers, which = dec, "decel"
        try:
            seconds = max(float(o.get("seconds") or 0.0), d["duration"]) if steady else d["duration"]
            if steady and seconds > d["duration"]:
                curve = wander(f_fix, seconds)
            weights = [engine_weight if la.name.startswith("engine") else 1.0 for la in layers]
            y = render(layers, curve, seconds, rate, seed + i, loop=steady, weights=weights)
        except FitError as e:
            out.append(dict(res, status="skipped", reason=str(e)))
            continue
        f_new = f_fix if steady else float(np.median(ff))
        out.append(dict(res, status="ok", audio=y, kind="steady" if steady else "ramp", layer=which,
                        f_orig=None if f_ref is None else round(float(f_ref), 2), rpm=int(round(f_new * 120)),
                        factor=round(c, 4)))
    return out


def crackle(y: np.ndarray, rate: int, amount: float, seed: int = 0) -> np.ndarray:
    """Overrun pops and crackles on an off-throttle sample: short bursts of filtered noise with a low thump, most of
    them early in the sample (just after lifting off). amount 0..1 sets how many and how loud. Mono float32."""
    if amount <= 0 or len(y) < rate // 10:
        return y
    rng = np.random.default_rng(seed)
    out = np.asarray(y, dtype=np.float32).copy()
    dur = len(out) / rate
    # a pop has to stand out above the peaks of the engine itself, not only above its average level
    level = max(float(np.sqrt(np.mean(out ** 2))) * 1.5, float(np.percentile(np.abs(out), 99.5)), 1e-4)
    n = rng.poisson(max(1.0, 7.0 * amount * dur))
    b, a = signal.butter(2, [300 / (rate / 2), min(4500 / (rate / 2), 0.95)], btype="band")
    for _ in range(n):
        t0 = float(rng.beta(1.2, 2.5)) * dur                    # more pops just after lifting off
        ln = int(rate * rng.uniform(0.006, 0.030))
        start = int(t0 * rate)
        if start + ln >= len(out):
            continue
        tt = np.arange(ln) / rate
        env = np.exp(-tt / (ln / rate / 4))
        burst = signal.lfilter(b, a, rng.standard_normal(ln)) * env
        thump = np.sin(2 * np.pi * rng.uniform(55, 110) * tt) * np.exp(-tt / 0.012)
        pop = (burst / (np.abs(burst).max() or 1) + 0.6 * thump) * level * rng.uniform(1.2, 2.6) * (0.4 + amount)
        out[start:start + ln] += pop.astype(np.float32)
    return out
