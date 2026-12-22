"""Independent checks on an engine recording, without the rpm curve of the analysis (rpmtrack / curve2).

Why (FH6 audio mods, December 2026): a build used rpm labels that were 3-4x too low (RS5), pulls that ran on past
the rev limiter or a gear change (LC 500: the last 0.5 s labelled ~7000 rpm while the engine had dropped to ~5400),
clipped source audio, and an idle loop cut from a stretch with background music. Each of these was audible in the
game. The functions here measure them from the audio itself:

  * track():  the firing line. A four-stroke engine fires cyl/2 times per crank revolution, so its firing
              frequency is rpm * cyl / 120 Hz (V8: rpm / 15). The line is followed with a Viterbi path over a
              harmonic sum (1st-4th harmonic), so it cannot jump between lines from frame to frame.
  * check():  compares that line with an rpm label (start/end or a guide curve). Engines often have a strong line
              at half the firing frequency (cross-plane V8, flat-six in the cabin), so a ratio near 0.5 counts as
              consistent too. Also finds where the rpm falls back after its peak (gear change, limiter cut).
  * beat():   periodic onsets 0.3-1.5 s apart that are not a multiple of the engine cycle: music, or a loop that
              repeats a short pattern.
  * clipped(): samples at full scale.

numpy/scipy only; works on float audio in int16 scale (as core.load_audio returns it) or in -1..1.
"""
import math

import numpy as np

CONSISTENT = ((0.85, 1.18), (0.42, 0.59))   # line / label: firing line, or the half-firing line
DROP = 0.10                                 # a fall of at least 10 % after the peak = gear change or limiter cut


def firing_hz(rpm, cyl):
    return np.asarray(rpm, float) * cyl / 120.0


def track(x, sr, cyl, f_lo=25.0, f_hi=900.0, hop_s=0.02, n_fft=8192, max_step=1.10, local=False):
    """(times in s, rpm per frame) of the strongest continuous firing-related line. rpm = line * 120 / cyl.
    local=True also returns a third array: per frame the strongest line within -40/+15 % of that path, without the
    path's smoothing (median over 5 frames). The path smooths over a sudden drop (limiter cut, gear change); the
    local line follows it."""
    from scipy.signal import stft
    x = np.asarray(x, float)
    if len(x) < n_fft:
        x = np.pad(x, (0, n_fft - len(x)))
    hop = max(64, int(hop_s * sr))
    f, t, Z = stft(x, sr, nperseg=n_fft, noverlap=n_fft - hop)
    P = np.abs(Z) ** 0.5
    cand = np.geomspace(f_lo, f_hi, 300)
    df = f[1] - f[0]
    S = np.zeros((P.shape[1], len(cand)))
    for h in (1, 2, 3, 4):
        idx = np.clip(np.round(cand * h / df).astype(int), 0, len(f) - 1)
        S += P[idx, :].T / h
    S = S / (S.max(1, keepdims=True) + 1e-12)
    step = math.log(cand[1] / cand[0])
    mj = max(1, int(math.ceil(math.log(max_step) / step)))
    cost = -np.log(S[0] + 1e-6)
    back = np.zeros(S.shape, int)
    ar = np.arange(len(cand))
    for k in range(1, len(S)):
        best = np.full(len(cand), np.inf)
        arg = np.zeros(len(cand), int)
        for d in range(-mj, mj + 1):
            sh = np.roll(cost, d) + 0.3 * abs(d)
            if d > 0:
                sh[:d] = np.inf
            elif d < 0:
                sh[d:] = np.inf
            m = sh < best
            best[m] = sh[m]
            arg[m] = (ar - d)[m]
        cost = best - np.log(S[k] + 1e-6)
        back[k] = arg
    path = [int(np.argmin(cost))]
    for k in range(len(S) - 1, 0, -1):
        path.append(int(back[k][path[-1]]))
    pidx = np.array(path[::-1])
    line = cand[pidx]
    if not local:
        return t, line * 120.0 / cyl
    from scipy.ndimage import median_filter
    # kortere vensters voor de lokale lijn: een begrenzer of schakelmoment valt dan niet weg in de uitsmering
    n2 = n_fft // 2
    f2, t2, Z2 = stft(x, sr, nperseg=n2, noverlap=n2 - hop)
    P2 = np.abs(Z2) ** 0.5
    df2 = f2[1] - f2[0]
    S2 = np.zeros((P2.shape[1], len(cand)))
    for h in (1, 2, 3, 4):
        idx = np.clip(np.round(cand * h / df2).astype(int), 0, len(f2) - 1)
        S2 += P2[idx, :].T / h
    path_at = np.interp(t2, t, line)
    loc2 = np.empty(len(t2))
    for k in range(len(t2)):
        m = (cand >= path_at[k] * 0.6) & (cand <= path_at[k] * 1.15)
        loc2[k] = cand[m][np.argmax(S2[k][m])] if m.any() else path_at[k]
    loc = np.interp(t, t2, loc2)
    loc = median_filter(loc, size=5, mode="nearest")
    return t, line * 120.0 / cyl, loc * 120.0 / cyl


def fall_back(t, rpm, drop=DROP, min_peak_frac=0.97, hold_s=0.2, edge_s=0.25):
    """First time (s) after which the rpm falls at least `drop` below the highest value so far, within ~0.1 s, and
    stays down (median) for hold_s: a gear change or a limiter cut (which bounces, hence the median). The last edge_s of the audio does not count (the analysis
    window runs out there). None if the line keeps rising."""
    if len(t) < 4:
        return None
    r = np.convolve(rpm, np.ones(3) / 3, "same")
    dt = max(t[1] - t[0], 1e-3)
    n = max(2, int(round(0.1 / dt)))
    hold = max(1, int(round(hold_s / dt)))
    last = len(r) - max(1, int(round(edge_s / dt)))
    peak = -np.inf
    for k in range(1, last - n - hold):
        peak = max(peak, r[k])
        if r[k] >= peak * min_peak_frac and r[k + n] < r[k] * (1 - drop) \
                and np.median(r[k + n:k + n + hold]) < r[k] * (1 - drop):
            return float(t[k])
    return None


def check(x, sr, cyl, label_t, label_r):
    """Compare the firing line with an rpm label. label_t/label_r: guide curve (s from the start of x, rpm) or two
    points. Returns {ratio, kind ('firing'|'half'|'wrong'), line_lo, line_hi, fall_back_s}."""
    t, r, loc = track(x, sr, cyl, local=True)
    lab = np.interp(t, np.asarray(label_t, float), np.asarray(label_r, float))
    ok = lab > 0
    ratio = float(np.median(r[ok] / lab[ok])) if ok.any() else 0.0
    kind = "wrong"
    for (lo, hi), name in zip(CONSISTENT, ("firing", "half")):
        if lo <= ratio <= hi:
            kind = name
    fb = fall_back(t, loc, hold_s=0.15, edge_s=0.1)
    # only a fall-back near the top counts (a pull through one gear); the start of a pull can wobble
    if fb is not None and loc[:max(1, int(np.searchsorted(t, fb)))].max() < 0.8 * loc.max():
        fb = None
    return {"ratio": round(ratio, 3), "kind": kind, "line_lo": round(float(np.percentile(r, 5))),
            "line_hi": round(float(np.percentile(r, 95))), "fall_back_s": None if fb is None else round(fb, 2)}


def beat(x, sr, rpm=None, lo=0.3, hi=1.5, env_s=0.05):
    """(period s, strength 0..1) of periodic onsets lo..hi s apart. The envelope is smoothed over env_s, so the
    individual firing pulses do not count. With rpm, lags right at a multiple of the engine cycle (120/rpm s) are left
    out: that rhythm belongs to the engine itself."""
    x = np.asarray(x, float)
    w = max(16, int(env_s * sr))
    env = np.sqrt(np.convolve(x ** 2, np.ones(w) / w, "same"))[::max(1, w // 2)]
    fe = sr / max(1, w // 2)
    de = np.maximum(np.diff(env), 0)
    de = de - de.mean()
    if len(de) < 4 or not np.any(de):
        return 0.0, 0.0
    ac = np.correlate(de, de, "full")[len(de) - 1:]
    ac = ac / (ac[0] + 1e-12)
    lag = np.arange(len(ac)) / fe
    m = (lag > lo) & (lag < hi)
    if rpm:
        cyc = 120.0 / float(rpm)
        m &= np.abs(lag / cyc - np.round(lag / cyc)) > 0.1
    if not m.any():
        return 0.0, 0.0
    k = int(np.argmax(np.where(m, ac, -np.inf)))
    return round(float(lag[k]), 3), round(float(ac[k]), 3)


def clipped(x, full=None, frac=0.998):
    """Number of samples at full scale (int16 scale if the audio is larger than 1.5, else -1..1)."""
    x = np.asarray(x, float)
    full = full or (32767.0 if np.max(np.abs(x)) > 1.5 else 1.0)
    return int(np.sum(np.abs(x) >= full * frac))


def read_segment(path, start, end):
    """(audio -1..1, sr) of start..end s of a PCM16 WAV, reading only that part."""
    import wave
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("geen PCM16")
        sr, ch = w.getframerate(), w.getnchannels()
        a = max(0, int(float(start) * sr))
        n = max(0, int((float(end) - float(start)) * sr))
        w.setpos(min(a, w.getnframes()))
        v = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        v = v.reshape(-1, ch).mean(axis=1)
    return v, sr

