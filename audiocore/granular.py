"""Granulaire motorgeluid-bouwstenen, spelonafhankelijk (audiocore).

Een motoropname bestaat uit motorcycli (granules: één cyclus = 720 graden krukas). Hiermee:
  * granule_table: tabel van granules uit een of meer bronnen (echte periode, kwaliteit, bruikbaar ja/nee);
  * align_table: alle granules op dezelfde krukashoek laten beginnen, naad op het stilste punt van de cyclus;
  * CycleModel: nieuwe cycli op elk toerental, gemeten uit de echte cycli eromheen;
  * rebuild_sweep / stitch: een strikt oplopende sweep, elke echte cyclus hoogstens één keer, aangevuld met nieuwe;
  * pick_loop_granules / walk_order / loop_fill / build_loop / even_cycles: naadloze loops zonder herhalingspatroon.
Gebruikt door fh6synth/ingame.py (FH6 EngineSynth); bruikbaar voor elke game die motorgeluid uit cycli of loops
opbouwt. Zie fh6synth/INGAME.md voor de metingen achter de keuzes.
"""
import math

import numpy as np
from scipy.signal import resample
from scipy.ndimage import median_filter, uniform_filter1d

import analysis as an

SR = 48000
K = 120 * SR


class GranularError(ValueError):
    """Bronmateriaal onbruikbaar voor de granule-bouw (melding is bedoeld voor de gebruiker)."""


# ----------------------------------------------------------------------------- granules
def _shape(x, s, e, m=512):
    g = x[s:e] - np.mean(x[s:e])
    y = resample(g, m)
    n = np.linalg.norm(y)
    return y / n if n > 0 else y


AS = 2048                 # punten per cyclus voor de uitlijning


def _cycle_spectra(x, s, e, S=AS):
    """Cycli (s..e) herbemonsterd op S punten -> rfft per cyclus (lineaire interpolatie; voor fase van lage ordes)."""
    out = np.empty((len(s), S // 2 + 1), complex)
    u = np.arange(S) / S
    for i, (a, b) in enumerate(zip(s, e)):
        pos = a + u * (b - a)
        i0 = np.minimum(pos.astype(np.int64), len(x) - 2)
        f = pos - i0
        seg = x[i0] * (1 - f) + x[i0 + 1] * f
        out[i] = np.fft.rfft(seg - seg.mean())
    return out


def align_table(t, k_max=32, smooth=15, quiet=True):
    """Laat elke bruikbare granule op dezelfde krukashoek beginnen (in place: t['s'], t['e'], t['sh']).

    Waarom: bij traag optrekken (hoge versnelling) blijft de game rond dezelfde paar granules hangen en springt hij
    er willekeurig tussen (GranularHoldWalk). Granules die naast elkaar in de sweep liggen maar uit verschillende
    opnamestukken komen (of waarvan de cyclusgrens langzaam wegloopt) beginnen op een andere krukashoek; elke sprong
    geeft dan een naad die niet aansluit: geraffel dat alleen bij traag optrekken opvalt.
      1. de fase van de sterkste orde k_f per granule, per bron in tijdsvolgorde uitgepakt en gladgestreken
         (ruis springt, een echte verschuiving loopt langzaam): verschuiving zodat die fase overal 0 is;
      2. per bron één vaste keuze uit de k_f mogelijke posities (een V8 heeft er 4 die op elkaar lijken), tegen
         het gemiddelde van de grootste bron bij hetzelfde toerental;
      3. alles samen een vaste verschuiving zodat de grens op het stilste punt van de cyclus ligt (quiet).
    Een granule verschuift hoogstens een halve cyclus binnen de opname; lukt dat niet (rand van de opname), dan
    blijft hij zoals hij was. Geeft het aantal verschoven granules en de mediane verschuiving (fractie cyclus)."""
    from scipy.ndimage import median_filter, uniform_filter1d
    use = np.flatnonzero(t['use'])
    if len(use) < 6:
        return {'moved': 0}
    x = t['x']
    s0, e0 = t['s'][use].astype(float), t['e'][use].astype(float)
    X = _cycle_spectra(x, s0, e0)
    P = np.sum(np.abs(X[:, 1:k_max + 1]) ** 2, axis=0)
    kf = int(np.argmax(P)) + 1
    shift = np.zeros(len(use))               # in fracties van een cyclus: nieuwe start = oude + shift x lengte
    src = t['src'][use]
    for sid in np.unique(src):
        m = np.flatnonzero(src == sid)
        m = m[np.argsort(s0[m])]
        ph = np.unwrap(np.angle(X[m, kf]))
        if len(m) >= 3:
            w = max(3, min(int(smooth) | 1, max(3, (len(m) // 2) * 2 - 1)))
            ph = uniform_filter1d(median_filter(ph, size=w, mode='nearest'), max(1, w // 2), mode='nearest')
        shift[m] = -ph / (2 * np.pi * kf)   # x[n] -> x[n + s]: fase van orde k_f naar 0
    k = np.arange(X.shape[1])
    rot = lambda Z, sh: Z * np.exp(2j * np.pi * k[None, :] * sh[:, None])
    Xa = rot(X, shift)
    rpm = t['rpm_s'][use]
    sizes = {int(sid): int(np.sum(src == sid)) for sid in np.unique(src)}
    ref = max(sizes, key=sizes.get)
    rm = src == ref
    for sid in sizes:
        if sid == ref:
            continue
        m = src == sid
        lo, hi = np.percentile(rpm[m], [5, 95])
        near = rm & (rpm >= lo * 0.9) & (rpm <= hi * 1.1)
        if near.sum() < 3:
            near = rm & (np.abs(np.log(rpm / np.median(rpm[m]))) <= np.sort(np.abs(np.log(rpm[rm] / np.median(rpm[m]))))[min(19, rm.sum() - 1)])
        T = Xa[near].mean(axis=0)
        A = Xa[m].mean(axis=0)
        cands = np.arange(kf) / kf
        score = [float(np.real(np.sum(A * np.exp(2j * np.pi * k * c) * np.conj(T)))) for c in cands]
        shift[m] += cands[int(np.argmax(score))]
    if quiet:
        Xa = rot(X, shift)
        env = uniform_filter1d(np.abs(np.fft.irfft(Xa, n=AS)).mean(axis=0), AS // 32, mode='wrap')
        shift += float(np.argmin(env)) / AS
    shift = (shift + 0.5) % 1.0 - 0.5
    L = e0 - s0
    d = np.round(shift * L).astype(np.int64)
    ns, ne = t['s'][use] + d, t['e'][use] + d
    ok = (ns >= 0) & (ne + 4 < len(x)) & (np.abs(d) > 0)
    g = use[ok]
    t['s'][g], t['e'][g] = ns[ok], ne[ok]
    for gi in g:
        t['sh'][gi] = _shape(x, int(t['s'][gi]), int(t['e'][gi]))
    return {'moved': int(ok.sum()), 'kf': kf, 'median_shift': round(float(np.median(np.abs(shift))), 3)}


def granule_table(sources, q_min=0.5, loop_srcs=()):
    """Granule-pool uit een of meer bronnen [(x, offs), ...] (bv. sweep + bestaande loops).

    Per granule: begin/eind in de samengevoegde audio, rpm, gladgestreken rpm, kwaliteit (gelijkenis met
    buren in dezelfde bron) en bruikbaar ja/nee. Een verkeerd geknipte granule (geen hele motorcyclus)
    lijkt na resamplen niet op zijn buren.
    loop_srcs: indexen van bronnen die bestaande loops zijn; daar tellen (bijna) gelijke cycli maar één keer.
    Andere bronnen (opnames/sweeps) die te rommelig zijn voor de drempel (bv. Dec met knallen) krijgen hun
    beste helft, per bron, zodat een goede Acc-sweep een slechte Dec-sweep niet maskeert.
    """
    if isinstance(sources, tuple):
        sources = [sources]
    xs, S, E, RPM, RS, Q, U, SRC, OK, SH = [], [], [], [], [], [], [], [], [], []
    FL, HF, DOM, CL, BOUNDS = [], [], [], [], []
    base = 0
    for si, (x, offs) in enumerate(sources):
        offs = np.asarray(offs, dtype=np.int64)
        L = np.diff(offs)
        n = len(L)
        if n < 3:
            BOUNDS.append((base, base + len(x)))
            base += len(x); xs.append(np.asarray(x, float)); continue
        # echte cyclusperiode per granule (NCC met de volgende cyclus, ±6 %): verkeerd gelabelde of
        # verkeerd geknipte granules krijgen hun echte lengte, anders worden ze niet gebruikt
        xn = np.asarray(x, float)
        ends = offs[1:].copy()
        okp = np.zeros(n, bool)
        for i in range(n):
            s0, Li = int(offs[i]), int(L[i])
            lo, hi = int(Li * 0.94), int(Li * 1.06) + 1
            if s0 + hi + Li > len(xn):
                continue
            cs = an._ncc_scan(xn, s0, Li, lo, hi)
            bi = int(np.argmax(cs))
            if cs[bi] >= 0.5 and 0 < bi < len(cs) - 1:
                ends[i] = s0 + lo + bi
                okp[i] = True
        L = ends - offs[:-1]
        rpm = K / L
        sh = np.stack([_shape(x, int(offs[i]), int(ends[i])) for i in range(n)])
        q = np.zeros(n)
        for i in range(n):
            c = [float(sh[i] @ sh[j]) for j in (i - 1, i + 1) if 0 <= j < n]
            q[i] = max(c) if c else 0.0
        size = min(9, n if n % 2 else n - 1)
        rs = median_filter(rpm, size=max(1, size), mode='nearest')
        dev = np.abs(rpm / rs - 1)
        use = (q >= q_min) & (dev < 0.02) & okp
        use[0] = use[-1] = False  # geen bronmateriaal voor de crossfade
        if si in loop_srcs:
            # (bijna) dubbele cycli weg: een loop die uit een paar herhaalde granules bestaat telt maar één keer
            # (in een echte opname zijn gelijke cycli gewoon stabiel, daar niet)
            for i in range(n):
                if use[i] and any(float(sh[i] @ sh[j]) > 0.99 for j in range(max(0, i - 16), i) if use[j]):
                    use[i] = False
        elif use.sum() < max(8, n // 10) and n > 3:
            use = (q >= np.percentile(q, 50)) & (dev < 0.04) & okp
            use[0] = use[-1] = False
        SH.append(sh)
        S.append(offs[:-1] + base); E.append(ends + base); RPM.append(rpm); RS.append(rs)
        Q.append(q); U.append(use); SRC.append(np.full(n, si)); OK.append(okp)
        feats = np.array([cycle_features(xn, int(offs[i]), int(ends[i]), float(rpm[i])) for i in range(n)])
        FL.append(feats[:, 0]); HF.append(feats[:, 1]); DOM.append(feats[:, 2])
        full = 32767.0 if np.max(np.abs(xn)) > 1.5 else 1.0
        CL.append(np.array([int(np.sum(np.abs(xn[int(offs[i]):int(ends[i])]) >= full * 0.998)) for i in range(n)]))
        BOUNDS.append((base, base + len(x)))
        xs.append(np.asarray(x, float)); base += len(x)
    if not S:
        raise GranularError('te weinig granules in de bron (minstens 3 nodig): klopt het toerentalbereik en het aantal cilinders?')
    t = {'x': np.concatenate(xs), 's': np.concatenate(S), 'e': np.concatenate(E), 'rpm': np.concatenate(RPM),
         'rpm_s': np.concatenate(RS), 'q': np.concatenate(Q), 'use': np.concatenate(U), 'src': np.concatenate(SRC), 'okp': np.concatenate(OK), 'sh': np.concatenate(SH),
         'flat': np.concatenate(FL), 'hf_db': np.concatenate(HF), 'dom_hz': np.concatenate(DOM),
         'clip': np.concatenate(CL), 'bounds': BOUNDS}
    return t


# ----------------------------------------------------------------------------- controles per granule
# Gemeten in een in-game opname (december 2026): bovenin elke versnelling ging de spectrale vlakheid van ~0,05 naar
# 0,15-0,23 en het hoog (>3 kHz) van -23 naar -13 dB: wind en rijgeruis die met de granules meekwamen.
NOISE_FLAT = 0.12        # vlakheid boven deze waarde telt als ruisig ...
NOISE_FLAT_X = 2.0       # ... als ze ook minstens zoveel keer de mediaan van de eigen bron is
NOISE_HF_DB = 7.0        # of het hoog ligt zoveel dB boven de mediaan van de eigen bron
NOISE_HF_HZ = 3000.0
OCTAVE_LOG2 = 0.75       # grondtoon meer dan ~1,7x naast die van de omgeving = octaafsprong
OCTAVE_WIN = 31          # granules in het venster voor de grondtoon van de omgeving (per bron, in tijdsvolgorde)


def cycle_features(x, s, e, rpm, f_lo=50.0, f_hi=12000.0, f_noise=NOISE_HF_HZ):
    """(spectrale vlakheid, hoog-aandeel in dB, grondtoon in Hz) van één motorcyclus x[s:e].

    Over precies één cyclus valt elke rfft-bin op een orde (orde 1 = rpm/120 Hz): een motor geeft pieken op de
    ontstekingsordes (vlakheid laag), ruis verdeelt zich over alle ordes (vlakheid hoog). De grondtoon is de
    toonhoogte van het laag: het vermogensgewogen log-gemiddelde van de frequenties onder 1 kHz. Een losse piek die
    van orde wisselt (de 4e of 8e orde is net iets sterker) verschuift dat maar weinig; een cyclus waarvan de hele
    inhoud een octaaf hoger klinkt verdubbelt het."""
    seg = np.asarray(x[s:e], float)
    if len(seg) < 16 or rpm <= 0:
        return 0.0, -120.0, 0.0
    seg = seg - seg.mean()
    P = np.abs(np.fft.rfft(seg)) ** 2
    f = np.arange(len(P)) * rpm / 120.0
    band = (f >= f_lo) & (f <= f_hi)
    if band.sum() < 4 or P[band].sum() <= 0:
        return 0.0, -120.0, 0.0
    pb = P[band] + 1e-20
    flat = float(np.exp(np.mean(np.log(pb))) / np.mean(pb))
    hf = float(10 * np.log10((P[f >= f_noise].sum() + 1e-20) / (P[band].sum() + 1e-20)))
    low = band & (f <= 1000.0)
    dom = float(np.exp(np.sum(P[low] * np.log(f[low])) / np.sum(P[low]))) if low.any() and P[low].sum() > 0 else 0.0
    return flat, hf, dom


def noisy_granules(t, flat_min=NOISE_FLAT, flat_x=NOISE_FLAT_X, hf_db=NOISE_HF_DB):
    """Bruikbare granules waar wind of rijgeruis in zit: vlakheid of hoog duidelijk boven het gewone niveau van
    dezelfde bron (een heldere motor is dus niet 'ruisig', een plotse stijging wel). Geeft een bool-masker."""
    out = np.zeros(len(t['use']), bool)
    if 'flat' not in t:
        return out
    for sid in np.unique(t['src']):
        m = t['use'] & (t['src'] == sid)
        if m.sum() < 8:
            continue
        mf, mh = float(np.median(t['flat'][m])), float(np.median(t['hf_db'][m]))
        out[m] = (t['flat'][m] > max(flat_min, flat_x * mf)) | (t['hf_db'][m] > mh + hf_db)
    return out


def octave_jumps(t, mask=None, limit=OCTAVE_LOG2, win=OCTAVE_WIN):
    """Bruikbare granules waarvan de grondtoon een octaaf naast die van hun omgeving ligt (Dec in een in-game opname:
    heen en weer tussen ~150 en ~350 Hz). Per bron in tijdsvolgorde, tegen de mediaan van het venster eromheen; het
    toerental van de granule zelf telt mee (een verkeerd geknipte cyclus van een halve of dubbele lengte)."""
    out = np.zeros(len(t['use']), bool)
    if 'dom_hz' not in t:
        return out
    base = t['use'] if mask is None else (t['use'] & mask)
    for sid in np.unique(t['src']):
        m = np.flatnonzero(base & (t['src'] == sid))
        if len(m) < 8:
            continue
        m = m[np.argsort(t['s'][m])]
        w = min(win, len(m) if len(m) % 2 else len(m) - 1)
        for key in ('dom_hz', 'rpm'):
            v = np.log2(np.maximum(t[key][m], 1e-6))
            med = median_filter(v, size=max(3, w), mode='nearest')
            out[m] |= np.abs(v - med) > limit
    return out


def covered(t, idx, pool, tol=0.02, need=2):
    """Welke granules uit idx hebben minstens `need` granules uit `pool` (bool-masker) binnen ±tol van hun toerental,
    uit een ANDERE bron. Geeft een bool-array zo lang als idx."""
    idx = np.asarray(idx, int)
    pi = np.flatnonzero(pool)
    if len(idx) == 0 or len(pi) == 0:
        return np.zeros(len(idx), bool)
    pr, ps = t['rpm_s'][pi], t['src'][pi]
    out = np.zeros(len(idx), bool)
    for k, g in enumerate(idx):
        near = (np.abs(pr / t['rpm_s'][g] - 1) <= tol) & (ps != t['src'][g])
        out[k] = int(near.sum()) >= need
    return out


LEVEL_BAND = 0.04        # toerentalvakken van 4 % om het niveau van twee bronnen te vergelijken
LEVEL_MIN_DB = 1.0       # kleinere verschillen niet bijstellen


def granule_levels(t):
    """RMS-niveau (dB) per granule."""
    x = t['x']
    return np.array([20 * np.log10(np.sqrt(np.mean(x[int(a):int(b)] ** 2)) + 1e-9) for a, b in zip(t['s'], t['e'])])


def match_levels(t, ref=None, band=LEVEL_BAND, min_db=LEVEL_MIN_DB):
    """Bronnen even luid maken per toerental vóór het mengen (in place, op t['x'] per bron).

    December 2026 (LC 500): de optreksweep wisselde cycli af uit twee opnames die 8 dB in niveau verschilden; in de
    game klonk dat bovenaan als gekraak. Per bron: het mediane verschil met de referentiebron (standaard de
    hoofdopname, bron 0) in de toerentalvakken die ze allebei hebben; een bron zonder overlap met de referentie
    wordt via een al bijgestelde bron vergeleken. Geeft {bron: toegepaste dB}."""
    if 'bounds' not in t:
        return {}
    use = t['use']
    srcs = [int(sid) for sid in np.unique(t['src'][use])]
    if len(srcs) < 2:
        return {}
    lv = granule_levels(t)
    lr = np.log(t['rpm_s'])
    bins = np.floor(lr / math.log(1 + band)).astype(int)
    if ref is None:   # de hoofdopname (bron 0) als die bruikbaar is, anders de bron met de meeste granules
        ref = 0 if 0 in srcs else max(srcs, key=lambda sid: int(np.sum(use & (t['src'] == sid))))
    done, gains = {ref}, {}
    while True:
        progress = False
        for sid in srcs:
            if sid in done:
                continue
            m = use & (t['src'] == sid)
            diffs = []
            for b in np.unique(bins[m]):
                mine = lv[m & (bins == b)]
                theirs = lv[use & (bins == b) & np.isin(t['src'], list(done))]
                if len(mine) >= 2 and len(theirs) >= 2:
                    diffs.append(float(np.median(mine) - np.median(theirs)))
            if len(diffs) >= 2:
                d = float(np.median(diffs))
                if abs(d) >= min_db:
                    a, b = t['bounds'][sid]
                    t['x'][a:b] = t['x'][a:b] * 10 ** (-d / 20)
                    lv[t['src'] == sid] -= d
                    gains[sid] = round(-d, 1)
                done.add(sid)
                progress = True
        if not progress:
            break
    return gains


def neighbour_jumps(y, dat, rpms, lo_rpm=5000, limit_db=6.0):
    """(aantal, totaal) buren-granules in een sweep vanaf lo_rpm met meer dan limit_db niveauverschil."""
    lv = np.array([20 * np.log10(np.sqrt(np.mean(y[int(dat[i]):int(dat[i + 1])] ** 2)) + 1e-9)
                   for i in range(len(dat) - 1)])
    r = np.asarray(rpms, float)[:len(lv)]
    j = np.abs(np.diff(lv))
    m = r[1:] >= lo_rpm
    return int(np.sum(j[m] > limit_db)), int(m.sum())


def hf_db(y, f_hz=1000.0, sr=SR):
    """Aandeel van de energie boven f_hz, in dB (0 = alles erboven, -40 = bijna niets)."""
    y = np.asarray(y, float)
    if len(y) < 64:
        return -120.0
    P = np.abs(np.fft.rfft((y - y.mean()) * np.hanning(len(y)))) ** 2
    f = np.fft.rfftfreq(len(y), 1 / sr)
    tot = P[f >= 20].sum() + 1e-20
    return float(10 * np.log10((P[f >= f_hz].sum() + 1e-20) / tot))


def usable_range(t, max_gap=0.06):
    """Laagste en hoogste bruikbare toerental. Geen percentielen: aan de lage kant van een sweep liggen weinig
    granules per 100 rpm, daar zou 1 % van de granules al honderden rpm kosten. Alleen een losse granule die
    meer dan max_gap van de rest ligt valt weg."""
    r = np.sort(t['rpm_s'][t['use']])
    if len(r) < 4:
        raise GranularError('te weinig bruikbare granules (opname te rommelig of verkeerde rpm/cilinders?)')
    a, b = 0, len(r) - 1
    while b - a > 3 and r[a + 1] / r[a] - 1 > max_gap:
        a += 1
    while b - a > 3 and r[b] / r[b - 1] - 1 > max_gap:
        b -= 1
    return float(r[a]), float(r[b])


def extend_range(rpms, lo, hi, max_gap=0.06):
    """Verleng [lo, hi] met de toerentallen van andere sweep-stukken zolang die aansluiten (opeenvolgende
    granules hoogstens max_gap uit elkaar). Een gat (bv. 4300 -> 5000 rpm) houdt de verlenging tegen, zodat
    granules nooit ver van hun eigen toerental gerekt worden."""
    r = np.sort(np.asarray(rpms, dtype=float))
    if len(r) < 4:
        return lo, hi
    up = r[r > hi]
    cur = hi
    for v in up:
        if v / cur - 1 > max_gap:
            break
        cur = v
    hi2 = cur
    down = r[r < lo][::-1]
    cur = lo
    for v in down:
        if cur / v - 1 > max_gap:
            break
        cur = v
    return float(cur), float(hi2)


# ----------------------------------------------------------------------------- stitch
def stitch(x, pieces, xf_ms=3.0):
    """Granules (bron s..e) achter elkaar, elk geresampled naar zijn doellengte, met cosinus-crossfades.

    pieces: lijst (s, e, doellengte). Geeft (signaal, dat) met dat = cumulatieve doellengtes (begint op 0).
    """
    xf = max(8, int(SR * xf_ms / 1000))
    lens = [int(p[2]) for p in pieces]
    dat = np.concatenate([[0], np.cumsum(lens)]).astype(np.int64)
    total = int(dat[-1])
    out = np.zeros(total + 4 * xf)
    wsum = np.zeros(total + 4 * xf)
    for k, (s, e, tl) in enumerate(pieces):
        s, e = int(s), int(e)
        ratio = tl / (e - s)
        a, b = max(0, s - xf), min(len(x), e + xf)
        seg = x[a:b]
        nn = max(4, int(round(len(seg) * ratio)))
        seg = resample(seg, nn)
        lead = int(round((s - a) * ratio))
        tail = nn - lead - tl
        w = np.ones(nn)
        if lead > 0:
            m = min(2 * lead, nn)
            w[:m] = 0.5 - 0.5 * np.cos(np.pi * np.arange(m) / m)
        if tail > 0:
            m = min(2 * tail, nn)
            w[nn - m:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(m) / m)
        pos = int(dat[k]) - lead + 2 * xf
        lo = max(0, pos)
        out[lo:pos + nn] += (seg * w)[lo - pos:]
        wsum[lo:pos + nn] += w[lo - pos:]
    y = out / np.maximum(wsum, 1e-6)
    return y[2 * xf:2 * xf + total], dat


FS = 8192                 # punten per cyclus voor nieuwe (gesynthetiseerde) cycli


class CycleModel:
    """Nieuwe motorcycli op elk toerental, gemeten uit de echte (uitgelijnde) granules eromheen.

    Per gevraagd toerental: de dichtstbijzijnde echte cycli (in log-rpm, Gauss-gewicht), herbemonsterd op FS punten
    per cyclus. Het gewogen gemiddelde per orde is de vaste klank van een cyclus, de spreiding per orde de natuurlijke
    variatie; een nieuwe cyclus = gemiddelde + spreiding x ruis (zoals resynth.py, maar lokaal en zonder curve). Omdat
    de granules eerst uitgelijnd zijn (align_table), begint ook de nieuwe cyclus op dezelfde krukashoek."""

    def __init__(self, t, idx, seed=0, nn=12):
        self.t, self.idx = t, np.asarray(idx, int)
        self.lr = np.log(t['rpm_s'][self.idx])
        self.rng = np.random.default_rng(seed + 77)
        self.nn = int(nn)
        self.cache = {}

    def _spec(self, g):
        if g not in self.cache:
            a, b = int(self.t['s'][g]), int(self.t['e'][g])
            self.cache[g] = _cycle_spectra(self.t['x'], [a], [b], FS)[0] / FS
        return self.cache[g]

    def cycle(self, rpm, length):
        d = np.abs(self.lr - math.log(rpm))
        near = np.argsort(d)[:self.nn]
        sig = max(0.01, float(np.sort(d[near])[min(len(near) - 1, self.nn // 2)]))
        w = np.exp(-0.5 * (d[near] / sig) ** 2)
        X = np.array([self._spec(int(self.idx[j])) for j in near])
        M = (w[:, None] * X).sum(0) / w.sum()
        SD = np.sqrt((w[:, None] * np.abs(X - M) ** 2).sum(0) / w.sum())
        k = np.arange(len(M))
        Y = M + SD * (self.rng.standard_normal(len(M)) + 1j * self.rng.standard_normal(len(M))) / math.sqrt(2)
        Y = Y * np.clip((0.46 * SR - k * rpm / 120.0) / (0.04 * SR), 0.0, 1.0)
        Y[0] = 0.0
        c = np.fft.irfft(Y * FS, n=FS)
        return resample(c, int(length))


def rebuild_sweep(t, rpm_lo=None, rpm_hi=None, step=0.0025, seed=0, fill=True, tol=0.006, log=None, exact=False):
    """Nieuwe, strikt oplopende sweep uit de bruikbare granules (gesorteerd op toerental).

    Elke echte cyclus wordt hoogstens één keer gebruikt, op het doel-toerental het dichtst bij zijn eigen toerental
    (binnen tol). Doelen waar geen eigen cyclus meer voor over is: met fill een NIEUWE cyclus uit CycleModel (zelfde
    klank en variatie als de echte cycli eromheen), anders zoals vroeger een nabije echte cyclus nog eens.
    Waarom: bij traag optrekken blijft de game lang rond dezelfde granules; staat daar steeds dezelfde handvol
    cycli, dan hoor je een mechanisch, herhalend patroon. Geeft (y, dat, doelen) en zet t['sweep_info'].
    exact=True: precies rpm_lo..rpm_hi, ook waar geen bruikbare granule meer is (weggelaten ruisige stukken zonder
    andere bron): daar komen dan alleen nieuwe cycli uit het klankmodel (virtueel aanvullen)."""
    rng = np.random.default_rng(seed)
    idx = np.flatnonzero(t['use'])
    rs = t['rpm_s'][idx]
    order = np.argsort(rs, kind='stable')
    idx, rs = idx[order], rs[order]
    if exact and rpm_lo and rpm_hi and fill and len(idx) >= 4:
        lo, hi = float(rpm_lo), float(rpm_hi)
    else:
        lo, hi = usable_range(t)
        lo = max(lo, rpm_lo or lo)
        hi = min(hi, rpm_hi or hi)
    n = int(np.clip(np.log(hi / lo) / np.log(1 + step), 64, 1200))
    targets = lo * (hi / lo) ** (np.arange(n) / max(1, n - 1))
    # strikt oplopend in hele samples: bij een fijne stap geven twee doelen hoog in het bereik soms dezelfde lengte
    Ls = np.round(K / targets).astype(np.int64)
    keep = np.concatenate([[True], np.diff(Ls) < 0])
    targets = K / Ls[keep].astype(float)
    n = len(targets)
    lt = np.log(targets)
    owner = np.full(n, -1)
    # echte cycli eerst: elk op het dichtste vrije doel binnen tol (in volgorde van kwaliteit)
    for j in np.argsort(-t['q'][idx], kind='stable'):
        c = int(np.searchsorted(lt, math.log(rs[j])))
        best = None
        for cc in (c - 1, c, c + 1, c - 2, c + 2, c - 3, c + 3):
            if 0 <= cc < n and owner[cc] < 0 and abs(lt[cc] - math.log(rs[j])) <= tol:
                if best is None or abs(lt[cc] - math.log(rs[j])) < abs(lt[best] - math.log(rs[j])):
                    best = cc
        if best is not None:
            owner[best] = j
    x = t['x']
    extra, pieces, base = [], [], len(x)
    model = CycleModel(t, idx, seed=seed) if fill and len(idx) >= 4 else None
    pos = np.interp(targets, rs, np.arange(len(rs)))
    prev, n_new, n_reuse = -1, 0, 0
    for i, (tr, p) in enumerate(zip(targets, pos)):
        L = int(round(K / tr))
        if owner[i] >= 0:
            g = int(idx[owner[i]])
            pieces.append((t['s'][g], t['e'][g], L))
            prev = owner[i]
            continue
        if model is not None:
            c = model.cycle(tr, L)
            # 3 x dezelfde cyclus als omgeving: stitch neemt er de aanloop en uitloop voor de crossfades uit
            extra.append(np.concatenate([c, c, c]))
            pieces.append((base + L, base + 2 * L, L))
            base += 3 * L
            n_new += 1
            continue
        j = int(np.clip(round(p + rng.uniform(-1.0, 1.0)), 0, len(idx) - 1))
        if j == prev and len(idx) > 1:  # niet twee keer dezelfde granule achter elkaar
            j = j + 1 if j + 1 < len(idx) else j - 1
        prev = j
        g = int(idx[j])
        pieces.append((t['s'][g], t['e'][g], L))
        n_reuse += 1
    xx = np.concatenate([x] + extra) if extra else x
    y, dat = stitch(xx, pieces)
    t['sweep_info'] = {'granules': n, 'echt': int((owner >= 0).sum()), 'nieuw': n_new, 'herhaald': n_reuse}
    return y, dat, targets


# ----------------------------------------------------------------------------- loops
def chain_order(t, idx):
    """Volgorde waarin opeenvolgende cycli zoveel mogelijk op elkaar lijken (gulzige keten), zoals een
    constante opname op de rollenbank: minder ruw/'krassend' dan willekeurige of louter tijdsvolgorde."""
    idx = list(int(i) for i in idx)
    if len(idx) < 3:
        return idx
    sh = t['sh'][idx]
    C = sh @ sh.T
    start = int(np.argmax(C.sum(axis=1)))  # meest 'typische' cyclus eerst
    order, left = [start], set(range(len(idx))) - {start}
    while left:
        cur = order[-1]
        nxt = max(left, key=lambda j: C[cur, j])
        order.append(nxt); left.remove(nxt)
    return [idx[i] for i in order]


def pick_loop_granules(t, rpm, cycles, tol=0.02, seed=0):
    """Granule-volgorde voor een loop: liefst `cycles` verschillende, anders korte runs in willekeurige volgorde."""
    rng = np.random.default_rng(seed)
    use = np.flatnonzero(t['use'])
    rel = np.abs(t['rpm_s'][use] / rpm - 1)
    cand = use[rel <= tol]
    tt = tol
    while len(cand) < min(cycles, 12) and tt < 0.08:
        tt *= 1.5
        cand = use[rel <= tt]
    while len(cand) < min(cycles, 4) and tt < 0.15:
        # een loop uit 1-3 cycli klinkt statisch/zoemend; dan liever wat meer pitch-correctie (max. 15 %)
        tt *= 1.25
        cand = use[rel <= tt]
    if len(cand) == 0:
        cand = use[np.argsort(rel)[:6]]
    cand = np.sort(cand)
    if len(cand) >= cycles:
        # de `cycles` dichtst bij het doel, geordend als vloeiende keten (elke cyclus lijkt op de vorige)
        best = cand[np.argsort(np.abs(t['rpm_s'][cand] / rpm - 1))[:cycles]]
        return chain_order(t, best), float(np.mean(t['rpm_s'][best])), tt
    if len(cand) == 1:
        return [int(cand[0])] * cycles, float(t['rpm_s'][cand[0]]), tt
    # te weinig verschillende cycli: willekeurige wandeling over de keten i.p.v. heen-en-terug (dat gaf een vast
    # patroon met periode 2n-2, hoorbaar als een 'wobbel' van een paar Hz)
    return walk_order(t, cand, cycles, rng), float(np.mean(t['rpm_s'][cand])), tt


def _lag_excess(C, seq, maxlag=12):
    """Zelfde maat als refcompare.cycle_repetition, maar op de vormmatrix: piek-gelijkenis op afstand >= 2 min die
    van buren (circulair, zoals de loop speelt). Geeft (excess, gelijkenis buren)."""
    s = np.asarray(seq)
    lag = [float(np.mean(C[s, np.roll(s, -k)])) for k in range(1, min(maxlag, len(s) - 1) + 1)]
    return (max(lag[1:]) - lag[0] if len(lag) > 1 else 0.0), lag[0]


def _walk_persistent(n, cycles, rng, persist):
    """Elke stap naar een buur in de keten; met kans `persist` dezelfde richting, aan de uiteinden omkeren."""
    pos = int(rng.integers(0, n))
    d = 1 if rng.random() < 0.5 else -1
    seq = [pos]
    for _ in range(cycles - 1):
        if n == 3:
            pos = int(rng.choice([i for i in range(3) if i != pos]))
        else:
            if rng.random() > persist:
                d = -d
            if not 0 <= pos + d < n:
                d = -d
            pos += d
        seq.append(pos)
    return seq


def _walk_sweeps(n, cycles, rng):
    """Eerst de hele keten door (alle cycli gebruikt), daarna heen en weer met keerpunten op een willekeurige plek
    in het buitenste kwart: geen vaste periode, wel elke stap naar een buur."""
    q = max(1, n // 4)
    pos = 0 if rng.random() < 0.5 else n - 1
    d = 1 if pos == 0 else -1
    target = n - 1 if d == 1 else 0
    seq = [pos]
    while len(seq) < cycles:
        if pos == target:
            d = -d
            target = int(rng.integers(0, q)) if d < 0 else int(rng.integers(n - q, n))
            if target == pos:
                target = pos + d
        pos += d
        seq.append(pos)
    return seq


def walk_order(t, cand, cycles, rng, tries=60):
    """Volgorde van `cycles` cycli uit te weinig kandidaten, zonder vaste periode.

    De kandidaten staan als keten (chain_order: buren lijken op elkaar) en elke stap gaat naar een buur (bij 3
    kandidaten mag elke andere). Twee soorten pogingen: een wandeling die soms omkeert, en heen-en-weer met
    willekeurige keerpunten (die gebruikt zeker alle cycli). Winnaar: naad ook een burenstap, (bijna) alle cycli
    gebruikt, kleinste herhaling (zelfde maat als refcompare), dan de meest gelijkende buren."""
    ch = chain_order(t, cand)
    n = len(ch)
    if n == 2:
        return [ch[k % 2] for k in range(cycles)]
    sh = t['sh'][ch]
    C = sh @ sh.T
    persist = float(np.clip(1 - 1.5 / n, 0.6, 0.9))
    best, best_key = None, None
    for k in range(tries):
        seq = _walk_sweeps(n, cycles, rng) if (n >= 5 and k % 2) else _walk_persistent(n, cycles, rng, persist)
        seam_ok = seq[-1] != seq[0] and (n == 3 or abs(seq[-1] - seq[0]) == 1)
        exc, adj = _lag_excess(C, seq)
        deficit = n - len(set(seq))
        key = (not seam_ok, deficit > n // 8, round(exc, 2), deficit, -adj)
        if best_key is None or key < best_key:
            best, best_key = seq, key
    return [ch[i] for i in best]


def loop_fill(t, seq, rpm, cycles, model, seed=0):
    """Loop met te weinig verschillende echte cycli aanvullen met nieuwe cycli uit het klankmodel (CycleModel),
    zodat elke cyclus in de loop anders is i.p.v. een wandeling over dezelfde handvol. Geeft (tabel, volgorde):
    een kopie van de tabel waarin de nieuwe cycli achter de audio staan (3 x dezelfde cyclus als omgeving)."""
    real = list(dict.fromkeys(int(g) for g in seq))
    need = int(cycles) - len(real)
    if need <= 0 or model is None:
        return t, seq
    L = int(round(K / rpm))
    rng = np.random.default_rng(seed + 991)
    xs, ss, es, shs = [t['x']], list(t['s']), list(t['e']), list(t['sh'])
    base = len(t['x'])
    new = []
    for _ in range(need):
        c = model.cycle(rpm, L)
        xs.append(np.concatenate([c, c, c]))
        ss.append(base + L); es.append(base + 2 * L)
        g = np.concatenate([c, c, c])
        shs.append(_shape(g, L, 2 * L))
        new.append(len(ss) - 1)
        base += 3 * L
    t2 = {**t, 'x': np.concatenate(xs), 's': np.array(ss), 'e': np.array(es), 'sh': np.array(shs)}
    # echte cycli in hun keten-volgorde, de nieuwe er gelijkmatig tussen
    order = list(real)
    for j, g in enumerate(new):
        order.insert(int(round((j + 1) * len(order) / (len(new) + 1))) + int(rng.integers(0, 2)), g)
    return t2, order[:cycles]


def build_loop(t, seq, total_len, cycles, xf_ms=4.0):
    """Naadloze loop van `cycles` cycli (granules uit de pool, elk exact op cycluslengte), circulair overlap-add."""
    x = t['x']
    xf = max(8, int(SR * xf_ms / 1000))
    out = np.zeros(total_len)
    wsum = np.zeros(total_len)
    b = np.round(np.arange(cycles + 1) * total_len / cycles).astype(int)
    for k in range(cycles):
        g = seq[k % len(seq)]
        s, e = int(t['s'][g]), int(t['e'][g])
        tl = b[k + 1] - b[k]
        ratio = tl / (e - s)
        a0, b0 = max(0, s - xf), min(len(x), e + xf)
        seg = resample(x[a0:b0], max(4, int(round((b0 - a0) * ratio))))
        lead = int(round((s - a0) * ratio))
        n = len(seg)
        w = np.ones(n)
        tail = n - lead - tl
        if lead > 0:
            m = min(2 * lead, n)
            w[:m] = 0.5 - 0.5 * np.cos(np.pi * np.arange(m) / m)
        if tail > 0:
            m = min(2 * tail, n)
            w[n - m:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(m) / m)
        pos = (b[k] - lead + np.arange(n)) % total_len
        np.add.at(out, pos, seg * w)
        np.add.at(wsum, pos, w)
    return out / np.maximum(wsum, 1e-6)


def even_cycles(y, cycles, strength=0.7):
    """Niveau per motorcyclus richting het gemiddelde trekken (circulair vloeiend), naad blijft heel."""
    if strength <= 0 or cycles < 2:
        return y
    n = len(y)
    b = np.round(np.arange(cycles + 1) * n / cycles).astype(int)
    r = np.array([np.sqrt(np.mean(y[b[k]:b[k + 1]] ** 2)) + 1e-9 for k in range(cycles)])
    g = (np.exp(np.mean(np.log(r))) / r) ** strength
    centers = (b[:-1] + b[1:]) / 2
    xs = np.concatenate([centers - n, centers, centers + n])
    env = np.interp(np.arange(n), xs, np.concatenate([g, g, g]))
    return y * env
