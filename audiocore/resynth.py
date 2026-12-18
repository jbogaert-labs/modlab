"""Hersynthese: zelf motorgeluid maken met een model dat uit een echte opname gemeten is.

Waarom: knippen uit een opname levert alleen wat er letterlijk in zit. Een YouTube-video haalt zelden het hele
toerentalbereik, heeft wind, stemmen of muziek, en elke granule draagt die vervuiling mee. Hier wordt de opname
niet geknipt maar *gemeten*, en met die maten wordt nieuw geluid gemaakt, op elk toerental dat de game vraagt.

Het model (per toerentalvak, vakken ~6 % breed):
  * per motorcyclus (720 graden) wordt de opname herbemonsterd op vaste krukashoek: S punten per cyclus. Elke
    component die met het toerental meeschuift (ontsteking, uitlaatpulsen, inlaat) valt dan op een vaste orde k
    (orde 1 = rpm / 120 Hz);
  * de cycli in een vak worden op elkaar uitgelijnd (circulaire kruiscorrelatie) en coherent gemiddeld: M[k],
    amplitude en fase per orde. Dat is de vaste "vorm" van een cyclus: de klank van de motor. Wind, stemmen en
    muziek liggen niet vast ten opzichte van de krukas en middelen weg;
  * wat per cyclus afwijkt van M is de variatie: sd[k] (ruwheid, ontstekingsspreiding, stromingsruis). Die maakt
    een echte motor levendig in plaats van een zoemende synthesizer. Met `roughness` is ze te schalen (lager bij
    een opname met veel achtergrondgeluid, want dat telt hier mee).

Synthese: per cyclus een spectrum M(rpm) + sd(rpm) x complexe ruis, terug naar een golfvorm van 1 cyclus en met
overlap-add (Hann over 2 cycli, stap 1 cyclus) langs elk gewenst toerentalverloop gelegd. Tussen vakken wordt
geïnterpoleerd; buiten het gemeten bereik (max. x1,6 erboven en x0,6 eronder) wordt de spectrale omhullende vast
in frequentie gehouden (resonanties van uitlaat en inlaat schuiven niet mee met het toerental), met de fase van
het randvak. Zo ontstaan Acc- en Dec-sweeps en een idle die de gewone bouwketen ingaan (core.Channel knipt ze
zoals elke opname).

Controle: `selfcheck` meet de gesynthetiseerde sweep opnieuw met dezelfde analyse en vergelijkt per vak het
ordespectrum (dB) met het model: zo is te zien of het resultaat klinkt als de opname waar het uit komt.

Alleen numpy/scipy; geen AI nodig. Schrijft zelf niets weg.
"""
import math

import numpy as np

SR = 48000
S = 8192                # punten per motorcyclus in het hoekdomein
K = S // 2 + 1          # aantal ordes (0 .. S/2)
LPF_HZ = 14000.0        # boven deze frequentie telt de opname niet mee (en geen aliasing tot ~350 rpm)
BIN_RATIO = 1.06        # breedte van een toerentalvak
MIN_CYCLES = 10         # minimum aantal cycli per vak
KERNEL = 1.5            # breedte van het gewicht over naburige vakken (in vakbreedtes)
EXTRAP_HI = 1.6
EXTRAP_LO = 0.6
MAX_SECONDS = 180.0
VERSION = 1


class ResynthError(ValueError):
    pass


# ----------------------------------------------------------------------------- hulpjes
def _lowpass(x, fc=LPF_HZ, sr=SR):
    from scipy.signal import butter, sosfiltfilt
    sos = butter(6, fc, btype="low", fs=sr, output="sos")
    return sosfiltfilt(sos, x)


def _highpass(x, fc=20.0, sr=SR):
    from scipy.signal import butter, sosfiltfilt
    sos = butter(2, fc, btype="high", fs=sr, output="sos")
    return sosfiltfilt(sos, x)


def _theta(rate_cps, sr=SR):
    """Cycli sinds het begin, per sample (rate in cycli per seconde)."""
    th = np.empty(len(rate_cps) + 1)
    th[0] = 0.0
    np.cumsum(rate_cps / sr, out=th[1:])
    return th[:-1]


def _align_shift(X, T):
    """Circulaire verschuiving (in hoekpunten) waarbij cyclus X het best op sjabloon T past."""
    c = np.fft.irfft(X * np.conj(T), n=S)
    return int(np.argmax(c))


def _shift(X, s):
    """x[n] -> x[n + s] in het spectrum."""
    k = np.arange(X.shape[-1])
    return X * np.exp(2j * np.pi * k * s / S)


def _smooth_db(mag, width=9):
    from scipy.ndimage import uniform_filter1d
    return uniform_filter1d(20 * np.log10(np.abs(mag) + 1e-12), max(1, int(width)), mode="nearest")


# ----------------------------------------------------------------------------- analyse
def track_curve(x, cyl, engine="petrol", rpm_max=None, octave="auto", rpm_start=None, rpm_end=None):
    """Toerentalcurve met de bestaande volger (rpmtrack.curve2): (tijden, rpm, zekerheid, info).

    rpm_start/rpm_end (optioneel, wat de gebruiker bij het stuk invulde): ligt de gevolgde curve een vaste factor
    (x1/4 .. x4, zoals de RPM-schaal in de webinterface) naast die waarden, dan wordt hij met die factor geschaald.
    Kleine verschillen (< 25 %) blijven: dan vertrouwt de analyse de curve meer dan een schatting."""
    import rpmtrack
    out = rpmtrack.curve2(np.asarray(x, dtype=float), cyl, engine=engine, rpm_max=rpm_max, octave=octave or "auto")
    info = {k: out.get(k) for k in ("octave_confidence", "octave_note", "margin")}
    t, r, c = np.asarray(out["times"], float), np.asarray(out["rpms"], float), np.asarray(out["conf"], float)
    f = scale_to_hint(t, r, rpm_start, rpm_end)
    if f != 1.0:
        r = r * f
        info["rescaled"] = f
    return t, r, c, info


def scale_to_hint(t, r, rpm_start=None, rpm_end=None):
    """Factor uit rpmtrack.SCALE_CHOICES die de curve het best bij de opgegeven begin-/eindtoerentallen brengt."""
    import rpmtrack
    pairs = []
    n = len(r)
    if n < 4:
        return 1.0
    q = max(1, n // 10)
    if rpm_start and float(rpm_start) > 0:
        pairs.append((float(np.median(r[:q])), float(rpm_start)))
    if rpm_end and float(rpm_end) > 0:
        pairs.append((float(np.median(r[-q:])), float(rpm_end)))
    if not pairs:
        return 1.0
    ratio = math.exp(np.mean([math.log(b / max(a, 1.0)) for a, b in pairs]))
    best = min(rpmtrack.SCALE_CHOICES, key=lambda c: abs(math.log(ratio / c)))
    if best == 1.0 or abs(math.log(ratio / best)) > math.log(1.25):
        return 1.0
    return float(best)


def cycles_from_curve(x, times, rpms, conf=None, sr=SR, return_times=False):
    """Knip de opname in motorcycli langs de curve, herbemonsterd op S punten per cyclus.

    Geeft (spectra [n, K] complex, rpm per cyclus, gewicht per cyclus) en met return_times ook het midden van elke
    cyclus in seconden."""
    x = np.asarray(x, dtype=float)
    n = len(x)
    if n < sr * 0.5:
        raise ResynthError("opname te kort (minstens 0,5 s nodig)")
    y = _lowpass(_highpass(x - np.mean(x)))
    tt = np.arange(n) / sr
    r = np.interp(tt, times, np.maximum(rpms, 100.0))
    th = _theta(r / 120.0, sr)
    c = np.ones(n) if conf is None else np.interp(tt, times, np.clip(np.nan_to_num(conf), 0, 1))
    k0, k1 = int(math.ceil(th[0])), int(math.floor(th[-1])) - 1
    if k1 - k0 < MIN_CYCLES:
        raise ResynthError(f"te weinig motorcycli in de opname ({max(0, k1 - k0)})")
    idx = np.arange(n, dtype=float)
    specs, rp, wts, tcs = [], [], [], []
    off = np.arange(S) / S
    for a in range(k0, k1, 64):
        ks = np.arange(a, min(k1, a + 64))
        q = ks[:, None] + off[None, :]
        lo = max(0, int(np.searchsorted(th, q[0, 0])) - 2)
        hi = min(n, int(np.searchsorted(th, q[-1, -1])) + 2)
        pos = np.interp(q, th[lo:hi], idx[lo:hi])
        i0 = np.minimum(pos.astype(int), n - 2)
        f = pos - i0
        seg = y[i0] * (1 - f) + y[i0 + 1] * f
        specs.append(np.fft.rfft(seg, axis=1) / S)
        p0, p1 = pos[:, 0].astype(int), np.minimum(pos[:, -1].astype(int), n - 1)
        rp.append(120.0 * sr / np.maximum(p1 - p0, 1))
        wts.append(0.5 * (c[p0] + c[p1]))
        tcs.append(0.5 * (p0 + p1) / sr)
    out = (np.concatenate(specs), np.concatenate(rp), np.concatenate(wts))
    return out + (np.concatenate(tcs),) if return_times else out


def _strong_phase(X, w, smooth=15, k_max=64, low_db=None):
    """(k_f, gladgestreken uitgepakte fase per cyclus) van de sterkste orde tot k_max.

    low_db: kies in plaats daarvan de laagste orde die hoogstens low_db onder de sterkste ligt (een lage orde
    loopt per cyclus minder ver weg, dus geen sprongen van een hele periode bij een grotere curvefout)."""
    from scipy.ndimage import median_filter, uniform_filter1d
    n = len(X)
    P = np.sum(w[:, None] * np.abs(X[:, 1:k_max + 1]) ** 2, axis=0)
    kf = int(np.argmax(P)) + 1
    if low_db is not None:
        kf = int(np.nonzero(P >= P.max() * 10 ** (-low_db / 10))[0][0]) + 1
    ph = np.unwrap(np.angle(X[:, kf]))
    win = max(3, min(int(smooth) | 1, max(3, (n // 2) * 2 - 1)))
    return kf, uniform_filter1d(median_filter(ph, size=win, mode="nearest"), max(1, win // 2), mode="nearest")


def refine_curve(x, times, rpms, conf=None, iters=2, log=None):
    """Toerentalcurve fasevergrendeld bijstellen.

    Klopt de curve op een factor (1 + e) na, dan schuift de fase van orde k elke cyclus 2 pi k e op. Uit de
    gladgestreken fase van de sterkste orde volgt dus e per cyclus, en daarmee het echte toerental. Twee rondes
    halen een fout van een paar procent (die een cyclus uitrekt, wat uitlijnen niet herstelt) bijna helemaal weg.
    Alleen fouten kleiner dan ~1/(2 k_f) per cyclus zijn eenduidig; grotere (octaaffouten) lost rpmtrack op."""
    r = np.asarray(rpms, dtype=float).copy()
    for it in range(max(0, int(iters))):
        X, rp, w, tc = cycles_from_curve(x, times, r, conf, return_times=True)
        if len(X) < MIN_CYCLES:
            break
        kf, ph = _strong_phase(X, np.maximum(w, 0.05), smooth=31, low_db=10.0 if it == 0 else None)
        e = np.gradient(ph) / (2 * np.pi * kf)
        e = np.clip(e, -0.1, 0.1)
        r = r * (1.0 + np.interp(times, tc, e))
        if log:
            log(f"curve bijgesteld: mediaan {np.median(np.abs(e)) * 100:.2f} % (orde {kf})")
    return r


def align_cycles(X, w, smooth=15, k_max=64):
    """Cycli (in tijdvolgorde) op elkaar uitlijnen langs de fase van de sterkste orde.

    Een kleine fout in de toerentalcurve laat de fase van alle ordes langzaam weglopen (een tijdsverschuiving per
    cyclus). Per cyclus wordt de fase van de sterkste orde k_f gemeten, uitgepakt en over `smooth` cycli
    gladgestreken: een echte curvefout drijft langzaam, ruis, stemmen en muziek springen per cyclus en vallen weg.
    Dan schuift elke cyclus zo dat die fase vast staat. (Per cyclus los kruiscorreleren haakt zich bij veel
    achtergrondgeluid aan dat geluid vast; zie tests/test_resynth.py.)"""
    if len(X) < 3:
        return X
    kf, ph = _strong_phase(X, w, smooth, k_max)
    s = -ph * S / (2 * np.pi * kf)
    k = np.arange(X.shape[1])
    return X * np.exp(2j * np.pi * k[None, :] * s[:, None] / S)


def _bin_model(X, w):
    """Coherent middelen van (al uitgelijnde) cycli in één vak: (M, sd, coherentie)."""
    Xa = X
    M = np.sum(w[:, None] * Xa, axis=0) / np.sum(w)
    V = np.sum(w[:, None] * np.abs(Xa - M) ** 2, axis=0) / np.sum(w)
    pm, pv = float(np.sum(np.abs(M[1:]) ** 2)), float(np.sum(V[1:]))
    return M, np.sqrt(V), pm / (pm + pv + 1e-30)


def _bins(x, times, rpms, conf, min_conf):
    """Cycli knippen, uitlijnen en per toerentalvak middelen: (centra, M's, SD's, coherenties, aantallen)."""
    X, rp, w = cycles_from_curve(x, times, rpms, conf)
    keep = w >= min_conf
    if keep.sum() < MIN_CYCLES:
        keep = w >= 0
    X, rp, w = X[keep], rp[keep], np.maximum(w[keep], 0.05)
    X = align_cycles(X, w)
    lo, hi = float(np.percentile(rp, 1)), float(np.percentile(rp, 99))
    edges = [lo]
    while edges[-1] < hi:
        edges.append(edges[-1] * BIN_RATIO)
    centers, Ms, SDs, coh, counts = [], [], [], [], []
    for a, b in zip(edges[:-1], edges[1:]):
        sel = (rp >= a) & (rp < b)
        if sel.sum() < MIN_CYCLES:
            continue
        # buren wegen mee (Gauss in log-rpm, sigma = KERNEL vakbreedtes): meer cycli per schatting, dus wat niet met
        # de krukas meedraait (stem, muziek, wind) middelt verder weg; de klank verandert over een vak nauwelijks
        cen = float(np.exp(np.average(np.log(rp[sel]), weights=w[sel])))
        z = np.log(rp / cen) / (KERNEL * math.log(BIN_RATIO))
        near = np.abs(z) < 2.5
        M, sd, ch = _bin_model(X[near], w[near] * np.exp(-0.5 * z[near] ** 2))
        centers.append(cen)
        Ms.append(M); SDs.append(sd); coh.append(ch); counts.append(int(sel.sum()))
    if not centers:
        raise ResynthError("geen enkel toerentalvak met genoeg bruikbare cycli; kies een langer of rustiger stuk")
    return centers, Ms, SDs, coh, counts


def analyze(x, cyl, times=None, rpms=None, conf=None, engine="petrol", rpm_max=None, min_conf=0.2, log=None,
            octave="auto", rpm_start=None, rpm_end=None, refine=2):
    """Meet het motormodel uit een opname (float, 48 kHz). Zonder curve volgt rpmtrack het toerental zelf.
    refine: aantal rondes waarin de curve fasevergrendeld wordt bijgesteld (refine_curve); 0 = curve zoals gegeven.
    Met en zonder bijstelling wordt een model gemaakt; het coherentste blijft (een luide stem of muziek kan de
    bijstelling anders meetrekken)."""
    x = np.asarray(x, dtype=float)
    if len(x) > MAX_SECONDS * SR:
        raise ResynthError(f"opname langer dan {MAX_SECONDS:.0f} s; kies een stuk")
    info = {}
    if times is None or rpms is None:
        times, rpms, conf, info = track_curve(x, cyl, engine=engine, rpm_max=rpm_max, octave=octave,
                                              rpm_start=rpm_start, rpm_end=rpm_end)
    cands = [rpms]
    if refine:
        try:
            cands.append(refine_curve(x, times, rpms, conf, iters=refine))
        except ResynthError:
            pass
    best = None
    for i, rc in enumerate(cands):
        try:
            got = _bins(x, times, rc, conf, min_conf)
        except ResynthError:
            if i == 0 and len(cands) == 1:
                raise
            continue
        q = float(np.median(got[3]))
        if best is None or q > best[0] + 0.01:
            best = (q, got, i)
    if best is None:
        raise ResynthError("geen enkel toerentalvak met genoeg bruikbare cycli; kies een langer of rustiger stuk")
    centers, Ms, SDs, coh, counts = best[1]
    info = dict(info, refined=bool(best[2]))
    # vakken onderling uitlijnen (ketting vanaf het vak met de meeste cycli), zodat interpoleren niet uitdooft
    ref = int(np.argmax(counts))
    for i in range(ref + 1, len(Ms)):
        Ms[i] = _shift(Ms[i], _align_shift(Ms[i], Ms[i - 1]))
    for i in range(ref - 1, -1, -1):
        Ms[i] = _shift(Ms[i], _align_shift(Ms[i], Ms[i + 1]))
    M, SD = np.array(Ms), np.array(SDs)
    pk = float(np.max(np.abs(M))) or 1.0
    model = {"version": VERSION, "cyl": int(cyl), "rpm": np.array(centers), "M": M / pk, "SD": SD / pk,
             "coherence": np.array(coh), "cycles": np.array(counts), "curve": info,
             "rpm_range": (float(centers[0]), float(centers[-1]))}
    if log:
        log(f"model: {len(centers)} vakken, {centers[0]:.0f}-{centers[-1]:.0f} rpm, {int(sum(counts))} cycli, "
            f"coherentie mediaan {np.median(coh):.2f}")
    return model


def merge(models):
    """Meerdere modellen (stukken van dezelfde motor) samenvoegen: per toerental het vak met de hoogste coherentie."""
    ms = [m for m in models if m]
    if not ms:
        raise ResynthError("geen modellen")
    if len(ms) == 1:
        return ms[0]
    rows = []
    for j, m in enumerate(ms):
        for i, r in enumerate(m["rpm"]):
            rows.append((r, m["coherence"][i] * math.log1p(m["cycles"][i]), j, i))
    rows.sort()
    picked = []
    for r, q, j, i in rows:
        if picked and r < picked[-1][0] * (BIN_RATIO ** 0.5):
            if q > picked[-1][1]:
                picked[-1] = (r, q, j, i)
            continue
        picked.append((r, q, j, i))
    out = {"version": VERSION, "cyl": ms[0]["cyl"], "curve": ms[0].get("curve", {})}
    lv = [float(np.sqrt(np.sum(np.abs(m["M"]) ** 2, axis=1)).mean()) for m in ms]
    Ms, SDs = [], []
    for r, q, j, i in picked:
        g = lv[0] / max(lv[j], 1e-12)
        Ms.append(ms[j]["M"][i] * g); SDs.append(ms[j]["SD"][i] * g)
    for i in range(1, len(Ms)):
        Ms[i] = _shift(Ms[i], _align_shift(Ms[i], Ms[i - 1]))
    out.update({"rpm": np.array([p[0] for p in picked]), "M": np.array(Ms), "SD": np.array(SDs),
                "coherence": np.array([ms[p[2]]["coherence"][p[3]] for p in picked]),
                "cycles": np.array([ms[p[2]]["cycles"][p[3]] for p in picked])})
    out["rpm_range"] = (float(out["rpm"][0]), float(out["rpm"][-1]))
    return out


def derive_dec(model, level_db=-9.0, tilt_db_oct=-2.0, rough=1.6):
    """Gas-los-model uit een vol-gas-model: zachter, doffer en onregelmatiger (minder vulling, sleepkoppel)."""
    k = np.arange(K, dtype=float)
    g = np.ones(K)
    g[1:] = 10 ** ((level_db + tilt_db_oct * np.log2(np.maximum(k[1:], 1.0) / 4.0).clip(0, None)) / 20)
    g[0] = 0.0
    out = dict(model)
    out["M"] = model["M"] * g[None, :]
    out["SD"] = model["SD"] * g[None, :] * rough
    out["derived"] = "dec"
    return out


# ----------------------------------------------------------------------------- model op een toerental
def _edge_formant(model, i, rpm):
    """Spectrum van randvak i verplaatst naar rpm.

    Het ordepatroon (welke ordes sterk zijn, met hun fase: het karakter van de motor) hoort bij de orde en blijft;
    de brede omhullende (resonanties van uitlaat en inlaat) hoort bij de frequentie en blijft daar staan. Dus:
    |M(rpm)[k]| = |M0[k]| x omhullende0(f = k x rpm / 120) / omhullende0(k x r0 / 120)."""
    r0 = model["rpm"][i]
    k = np.arange(K, dtype=float)
    M0, SD0 = model["M"][i], model["SD"][i]
    width = 2 * int(model.get("cyl") or 8) + 1   # breder dan het ontstekingspatroon: alleen de omhullende
    env = _smooth_db(M0, width)
    src = k * rpm / r0
    g_db = np.interp(src, k, env, right=env[-1] - 60.0) - env
    g_db += 5.0 * math.log2(rpm / r0) * 0.3      # ~1,5 dB per octaaf luider bij hoger toerental
    g = 10 ** (np.clip(g_db, -80.0, 24.0) / 20)
    return M0 * g, SD0 * g


def spectrum_at(model, rpm):
    """(M, SD) van het model op een toerental: interpolatie in log-rpm, daarbuiten formant-behoudend."""
    R = model["rpm"]
    rpm = float(rpm)
    if rpm <= R[0]:
        if rpm >= R[0] * 0.999:
            return model["M"][0], model["SD"][0]
        return _edge_formant(model, 0, max(rpm, R[0] * EXTRAP_LO))
    if rpm >= R[-1]:
        if rpm <= R[-1] * 1.001:
            return model["M"][-1], model["SD"][-1]
        return _edge_formant(model, len(R) - 1, min(rpm, R[-1] * EXTRAP_HI))
    j = int(np.searchsorted(R, rpm))
    a = (math.log(rpm) - math.log(R[j - 1])) / (math.log(R[j]) - math.log(R[j - 1]))
    return (model["M"][j - 1] * (1 - a) + model["M"][j] * a,
            model["SD"][j - 1] * (1 - a) + model["SD"][j] * a)


# ----------------------------------------------------------------------------- synthese
def synthesize(model, rpm_t, sr=SR, roughness=1.0, seed=1, peak=0.89):
    """Geluid langs een toerentalverloop (rpm per uitvoersample). Overlap-add van cycli, Hann over 2 cycli."""
    rpm_t = np.asarray(rpm_t, dtype=float)
    n = len(rpm_t)
    if n < sr * 0.1:
        raise ResynthError("te kort om te synthetiseren")
    rng = np.random.default_rng(int(seed))
    th = _theta(np.maximum(rpm_t, 100.0) / 120.0, sr)
    ncyc = int(math.floor(th[-1])) + 2
    out = np.zeros(n)
    win = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(2 * S) / (2 * S))   # periodieke Hann: som 1 bij stap S
    k = np.arange(K, dtype=float)
    cache = {}
    starts = np.searchsorted(th, np.arange(ncyc + 1) - 0.5)
    for j in range(ncyc):
        a, b = starts[j], starts[min(j + 2, ncyc)]
        if b <= a:
            continue
        r = float(np.median(rpm_t[a:b]))
        key = round(math.log(r) / math.log(1.005))   # 0,5 %-stappen: interpolatie hoeft niet per cyclus
        if key not in cache:
            cache[key] = spectrum_at(model, r)
            if len(cache) > 4096:
                cache.clear()
        M, SD = cache[key]
        Y = M + SD * roughness * (rng.standard_normal(K) + 1j * rng.standard_normal(K)) / math.sqrt(2)
        f = k * r / 120.0
        Y = Y * np.clip((0.46 * sr - f) / (0.04 * sr), 0.0, 1.0)  # bandbegrenzing onder Nyquist
        Y[0] = 0.0
        cyc = np.fft.irfft(Y * S, n=S)
        frame = np.tile(cyc, 2) * win
        pos = (th[a:b] - (j - 0.5)) * S
        i0 = np.clip(pos.astype(int), 0, 2 * S - 2)
        fr = pos - i0
        out[a:b] += frame[i0] * (1 - fr) + frame[i0 + 1] * fr
    m = float(np.max(np.abs(out))) or 1.0
    return out / m * peak if peak else out


def sweep_curve(r0, r1, seconds, sr=SR, alpha=0.75):
    """Toerentalverloop van r0 naar r1 waarin de tijd per toerentalvak evenredig is met rpm^-alpha.

    alpha 1 = evenveel motorcycli in elk vak (lage toerentallen krijgen dan veel tijd), 0 = exponentiële sweep
    (weinig cycli onderin). 0,75 geeft ook onderin genoeg verschillende cycli voor de loops van de bouwketen."""
    n = int(seconds * sr)
    lg = np.linspace(math.log(r0), math.log(r1), 2048)
    dt = np.exp(-alpha * lg)
    tc = np.concatenate([[0.0], np.cumsum(0.5 * (dt[1:] + dt[:-1]))])
    tc /= tc[-1]
    return np.exp(np.interp(np.linspace(0.0, 1.0, n), tc, lg))


def idle_curve(rpm, seconds, sr=SR, wobble=0.012, seed=3):
    """Stationair met een kleine, langzame toerentalschommeling (een echte motor staat nooit helemaal stil)."""
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    t = np.arange(n) / sr
    w = np.zeros(n)
    for f in (0.31, 0.73, 1.9):
        w += np.sin(2 * np.pi * f * t + rng.uniform(0, 2 * np.pi)) / f
    w /= np.max(np.abs(w)) or 1.0
    return rpm * (1.0 + wobble * w)


def render_set(model, rpm_lo, rpm_hi, idle_rpm, dec_model=None, acc_s=14.0, dec_s=14.0, idle_s=8.0,
               roughness=1.0, seed=1):
    """Acc-sweep (laag -> hoog), Dec-sweep (hoog -> laag) en idle als float-arrays (piek 0,89)."""
    if not rpm_lo < rpm_hi:
        raise ResynthError("rpm_lo moet lager zijn dan rpm_hi")
    dm = dec_model or derive_dec(model)
    # de sweeps lopen iets voorbij het gevraagde bereik: de bouwketen gebruikt de eerste en laatste granule van een
    # bron niet (crossfade) en legt de laagste loop soms net onder het opgegeven begin
    a0, a1 = rpm_lo * 0.94, rpm_hi * 1.03
    d0, d1 = rpm_hi * 1.03, rpm_lo * 0.92
    acc = synthesize(model, sweep_curve(a0, a1, acc_s), roughness=roughness, seed=seed)
    dec = synthesize(dm, sweep_curve(d0, d1, dec_s), roughness=roughness, seed=seed + 1)
    idle = synthesize(model, idle_curve(idle_rpm, idle_s), roughness=roughness, seed=seed + 2)
    return {"acc": acc, "dec": dec, "idle": idle,
            "acc_rpm": (float(rpm_lo), float(rpm_hi)), "dec_rpm": (float(rpm_hi), float(rpm_lo)),
            "acc_curve": (a0, a1), "dec_curve": (d0, d1), "idle_rpm": float(idle_rpm)}


# ----------------------------------------------------------------------------- controle
def order_profile(M, n_orders=None):
    """Niveau (dB) per motororde-halve (k = 1..n), het hoorbare skelet van de klank."""
    n = n_orders or 48
    return 20 * np.log10(np.abs(M[1:n + 1]) + 1e-9)


def selfcheck(model, y, rpm_t, sr=SR, n_orders=48):
    """Meet de synthese opnieuw (met de bekende curve) en vergelijk per vak de ordeniveaus met het model.

    Geeft {'bins': n, 'median_db': mediaan absoluut verschil over de sterke ordes, 'score': 0..100}."""
    times = np.arange(0, len(y), sr // 50) / sr
    rr = np.interp(times, np.arange(len(rpm_t)) / sr, rpm_t)
    X, rp, w = cycles_from_curve(y, times, rr)
    X = align_cycles(X, w)
    diffs = []
    for i, r in enumerate(model["rpm"]):
        sel = np.abs(np.log(rp / r)) < math.log(BIN_RATIO) / 2
        if sel.sum() < MIN_CYCLES // 2:
            continue
        M2, _, _ = _bin_model(X[sel], np.ones(int(sel.sum())))
        a, b = order_profile(model["M"][i], n_orders), order_profile(M2, n_orders)
        a, b = a - a.max(), b - b.max()
        strong = a > -30
        diffs.append(float(np.median(np.abs(a[strong] - b[strong]))))
    if not diffs:
        return {"bins": 0, "median_db": None, "score": None}
    md = float(np.median(diffs))
    return {"bins": len(diffs), "median_db": round(md, 2), "score": int(round(max(0.0, 100.0 - 12.0 * md)))}


def summary(model):
    lo, hi = model["rpm_range"]
    coh = float(np.median(model["coherence"]))
    q = "goed" if coh >= 0.5 else ("matig" if coh >= 0.25 else "zwak")
    q_en = {"goed": "good", "matig": "fair", "zwak": "weak"}[q]
    return {"bins": int(len(model["rpm"])), "rpm_lo": round(lo), "rpm_hi": round(hi),
            "cycles": int(np.sum(model["cycles"])), "coherence": round(coh, 2), "quality": q, "quality_en": q_en,
            "derived": model.get("derived")}


# ----------------------------------------------------------------------------- opslaan
def save(model, path):
    np.savez_compressed(path, version=VERSION, cyl=model["cyl"], rpm=model["rpm"], M=model["M"].astype(np.complex64),
                        SD=model["SD"].astype(np.float32), coherence=model["coherence"], cycles=model["cycles"])


def load(path):
    d = np.load(path, allow_pickle=False)
    m = {k: d[k] for k in ("rpm", "coherence", "cycles")}
    m.update({"version": int(d["version"]), "cyl": int(d["cyl"]), "M": d["M"].astype(np.complex128),
              "SD": d["SD"].astype(np.float64), "curve": {}})
    m["rpm_range"] = (float(m["rpm"][0]), float(m["rpm"][-1]))
    return m
