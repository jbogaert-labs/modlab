"""Build checks from an in-game recording (December 2026): python tests/test_build_checks.py

Without the game, Docker or internet. A synthetic V8 (tests/test_resynth.engine) is "recorded" with the faults that
were measured in the game, and the build (core.Channel -> ingame.finish) has to catch them:
  1. noise per grain: wind on the top of a pull (flatness ~0.05 -> 0.2, treble > 3 kHz up) is left out when another
     recording covers that rpm, and filled virtually from the sound model when nothing else does; the sweep still
     reaches the top;
  2. lift-off level: the Dec base sits at least 4-6 dB below Acc, also with "Dec louder" (+6 dB) on top, and the
     crackles are laid on after that (not made louder by the Dec gain);
  3. octave jumps: Dec grains whose fundamental is an octave off their neighbours are found and left out;
  4. idle: an idle with almost nothing above 1 kHz gets overtones from the Acc sound model (> -30 dB), and an idle
     loop is at least 2 s long;
  5. the automatic audio mod reads these checks from the build log for its summary, and never takes a reference bank
     without Acc/Dec loops (an RST race bank with sweeps only, as with the 911 GT3 '21).
"""
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "vendor" / "fh6synth"))

import core  # noqa: E402
import granular as G  # noqa: E402
import ingame  # noqa: E402
import resynth as R  # noqa: E402
from test_resynth import engine, write  # noqa: E402

SR = 48000
fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


def wind(n, seed=0):
    """Broadband wind/road noise (pink-ish, plenty of treble)."""
    rng = np.random.default_rng(seed)
    w = rng.standard_normal(n)
    W = np.fft.rfft(w)
    f = np.fft.rfftfreq(n, 1 / SR)
    W /= np.sqrt(np.maximum(f, 50.0) / 50.0) ** 0.5
    return np.fft.irfft(W, n)


def pull(a, b, sec, seed=7, noise_from=None, noise_db=-4.0):
    rc = R.sweep_curve(a, b, sec)
    y = engine(rc, seed=seed, var=0.15)
    if noise_from:
        w = wind(len(y), seed)
        ramp = np.clip((rc - noise_from) / 300.0, 0, 1)
        y = y + w / np.sqrt(np.mean(w ** 2)) * np.sqrt(np.mean(y ** 2)) * 10 ** (noise_db / 20) * ramp
    return y / np.max(np.abs(y)) * 0.8


def build(d, acc, dec, extra=(), idle=None, gain=None, spectacle=None, opts=None):
    write(d / "acc.wav", acc)
    write(d / "dec.wav", dec)
    ex = []
    for i, (y, a, b) in enumerate(extra):
        write(d / f"x{i}.wav", y)
        ex.append({"sweep": str(d / f"x{i}.wav"), "rpm_start": a, "rpm_end": b})
    cfg = {"Acc": {"sweep": str(d / "acc.wav"), "rpm_start": 1500, "rpm_end": 7000, "num_loops": 9, "extra_sweeps": ex},
           "Dec": {"sweep": str(d / "dec.wav"), "rpm_start": 7000, "rpm_end": 1500, "num_loops": 9},
           "ingame_opts": opts or {}}
    if idle is not None:
        y, rpm, cyc = idle
        write(d / "idle.wav", y)
        cfg["Idle"] = {"file": str(d / "idle.wav"), "rpm": rpm, "cycles": cyc}
    if gain:
        cfg["gain_db"] = gain
    if spectacle:
        cfg["spectacle"] = spectacle
    logs = []
    ch = core.Channel("G_V8NM_Check_Race_1", "Exh", cfg, 8, log=logs.append).build()
    return ch, "\n".join(logs)


def lufs(y):
    import refcompare as rc
    return rc.lufs(y / 32768.0)


def loops(ch, role):
    out = {}
    for k, v in ch.pcm.items():
        m = re.match(rf"^{role}_\d+_{role}_(\d+)_ADPCM\.wav$", k)
        if m:
            out[int(m.group(1))] = v
    return out


def main():
    d = Path(tempfile.mkdtemp(prefix="modlab_checks_"))
    clean = pull(1500, 7000, 8.0)
    dec = pull(7000, 1500, 8.0, seed=9)

    # --- 0. features per cycle: wind raises flatness and treble
    def table(y, a, b, name):
        write(d / name, y)
        x, offs = core.Channel("X", "Exh", {}, 8, log=lambda *_: None)._segment_src(
            {"sweep": str(d / name), "rpm_start": a, "rpm_end": b}, "t")
        return G.granule_table([(x - x.mean(), offs)])
    t = table(clean, 1500, 7000, "c.wav")
    noisy_y = pull(1500, 7000, 8.0, noise_from=4800)
    tn = table(noisy_y, 1500, 7000, "n.wav")
    top_c = t["use"] & (t["rpm_s"] > 5500)
    top_n = tn["use"] & (tn["rpm_s"] > 5500)
    low_n = tn["use"] & (tn["rpm_s"] < 4000)
    if top_c.any() and top_n.any():
        check(np.median(tn["flat"][top_n]) > 2 * np.median(t["flat"][top_c]),
              f"wind: flatness up ({np.median(t['flat'][top_c]):.3f} -> {np.median(tn['flat'][top_n]):.3f})")
        check(np.median(tn["hf_db"][top_n]) > np.median(tn["hf_db"][low_n]) + 5,
              f"wind: treble > 3 kHz up ({np.median(tn['hf_db'][low_n]):.1f} -> {np.median(tn['hf_db'][top_n]):.1f} dB)")
    nz = G.noisy_granules(tn)
    check(nz[top_n].mean() > 0.5 and nz[low_n].mean() < 0.1,
          f"noisy grains found on top ({nz[top_n].mean():.0%}), not below ({nz[low_n].mean():.0%})")
    check(not G.noisy_granules(t)[t["use"]].any() or G.noisy_granules(t)[t["use"]].mean() < 0.05,
          "a clean pull has (almost) no noisy grains")

    # --- 1a. noise covered by another recording: left out
    extra_clean = pull(4000, 7000, 5.0, seed=11)
    ch, log = build(d, noisy_y, dec, extra=[(extra_clean, 4000, 7000)])
    rep = ch.ingame_report["Acc"].get("ruis") or {}
    check(rep.get("ruisig", 0) > 10 and rep.get("weggelaten", 0) > 0.6 * rep.get("ruisig", 1) and rep.get("gebleven", 0) == 0,
          f"noise covered by another recording: left out {rep}")
    check("ruiscontrole:" in log, "noise check in the build log")
    sw = ch.pcm[next(k for k in ch.pcm if k.startswith("Exh_Acc_") and k.endswith("_ADPCM.wav"))]
    dat = np.array([int(v) for v in ch.files[next(k for k in ch.files if k.startswith("Exh_Acc_") and k.endswith(".dat"))].split()])
    tops = [G.cycle_features(sw, int(dat[i]), int(dat[i + 1]), core.an.K / (dat[i + 1] - dat[i]))
            for i in range(len(dat) - 1) if core.an.K / (dat[i + 1] - dat[i]) > 5500]
    check(tops and np.median([f[0] for f in tops]) < np.median(tn["flat"][top_n]) * 0.6,
          f"sweep on top cleaner than the noisy source (flatness {np.median([f[0] for f in tops]):.3f} vs "
          f"{np.median(tn['flat'][top_n]):.3f})")

    # --- 1b. noise without another recording: filled virtually, sweep still reaches the top
    ch0, _ = build(d, clean, dec)
    ch1, log1 = build(d, noisy_y, dec)
    rep = ch1.ingame_report["Acc"].get("ruis") or {}
    check(rep.get("virtueel", 0) > 0, f"noise without another recording: filled virtually {rep}")
    top0, top1 = ch0.ingame_report["Acc"]["sweep_rpm"][1], ch1.ingame_report["Acc"]["sweep_rpm"][1]
    check(top1 >= 0.97 * top0, f"sweep still reaches the top ({top1} vs {top0} rpm)")
    check("virtueel aangevuld" in log1, "virtual fill in the build log")

    # --- 2. lift-off level: base 4-6 dB under Acc, also with "Dec louder" +6; crackles afterwards
    ch2, log2 = build(d, clean, dec, gain={"Dec": 6.0})
    a, dd = loops(ch2, "Acc"), loops(ch2, "Dec")
    pairs = []
    for r, y in dd.items():
        near = min(a, key=lambda x: abs(x - r))
        if abs(near - r) / r < 0.12:
            pairs.append(lufs(y) - lufs(a[near]))
    check(pairs and max(pairs) <= -3.5 and np.median(pairs) <= -3.8,
          f"Dec stays >= 4 dB under Acc with +6 dB 'Dec louder' (median {np.median(pairs):+.1f} dB, max {max(pairs):+.1f})")
    check("begrensd tot" in log2, "Dec gain capped (in the log)")
    ch3, log3 = build(d, clean, dec)
    pairs3 = [lufs(y) - lufs(loops(ch3, "Acc")[min(loops(ch3, "Acc"), key=lambda x: abs(x - r))]) for r, y in loops(ch3, "Dec").items()]
    check(-6.5 <= np.median(pairs3) <= -4.0, f"Dec base 4-6 dB under Acc ({np.median(pairs3):+.1f} dB)")
    check(ch3.ingame_report["niveau"]["dec_t.o.v._acc_db"] == -5.0, "Dec target -5 dB for Exh (RST -3.3 was too loud in game)")
    oc = ch3.ingame_report["Dec"].get("octaaf") or {}
    check(oc.get("sprongen", 0) <= 2, f"a normal lift-off has no octave jumps ({oc})")
    sp = {"drive": 1.0, "low_shelf_db": 0, "pop_density": 3.5, "pop_level_db": -3.0, "crackle": 0.5, "idle_pops": 0}
    ch4, log4 = build(d, clean, dec, gain={"Dec": 6.0}, spectacle=sp)
    check(log4.index("begrensd tot") < log4.index("spektakel:"), "crackles laid on after the Dec level")
    acc4, acc3 = loops(ch4, "Acc"), loops(ch3, "Acc")
    r0 = sorted(acc4)[3]
    check(abs(lufs(acc4[r0]) - lufs(acc3[r0])) < 0.3, "no compression/crackles on Acc ('dec' spectacle)")

    # --- 3. octave jumps in lift-off
    tt = table(dec, 7000, 1500, "dd.wav")
    use = np.flatnonzero(tt["use"])
    order = use[np.argsort(tt["s"][use])]
    bad = order[len(order) // 3: len(order) // 3 + 6]
    tt["dom_hz"][bad] *= 2.2                      # these grains "sing" an octave higher than their neighbours
    oj = G.octave_jumps(tt)
    check(oj[bad].all() and oj[tt["use"]].sum() <= len(bad) + 2, f"octave jumps found ({int(oj[bad].sum())}/{len(bad)}, "
                                                                 f"{int(oj[tt['use']].sum())} flagged)")
    tm = {**tt, "use": tt["use"].copy()}
    rep, _ = ingame.screen_granules(tt, tm, "Dec", ingame.DEFAULTS, log=lambda *_: None, tag="Exh")
    check(rep["octaaf"]["weggelaten"] == len(bad) and not tm["use"][bad].any(), f"octave jumps left out {rep['octaaf']}")
    # a cycle whose content sits an octave higher really reads as an octave higher
    L = 4000
    th = np.arange(3 * L) / L
    lowc = np.sin(2 * np.pi * 4 * th) + 0.3 * np.sin(2 * np.pi * 8 * th)
    highc = 0.3 * np.sin(2 * np.pi * 4 * th) + np.sin(2 * np.pi * 8 * th)
    fl, fh = G.cycle_features(lowc, L, 2 * L, 3000)[2], G.cycle_features(highc, L, 2 * L, 3000)[2]
    check(fh / fl > 1.6, f"pitch of the low end per cycle follows an octave shift ({fl:.0f} -> {fh:.0f} Hz)")

    # --- 4. idle: dull idle gets overtones, loop at least 2 s
    irc = R.idle_curve(900, 6.0)
    iy = engine(irc, seed=3, var=0.1)
    from scipy.signal import butter, sosfiltfilt
    dull = sosfiltfilt(butter(8, 250, fs=SR, output="sos"), iy)
    dull = dull / np.max(np.abs(dull)) * 0.8
    check(G.hf_db(dull) < -30, f"test idle is dull ({G.hf_db(dull):.1f} dB above 1 kHz)")
    ch5, log5 = build(d, clean, dec, idle=(dull, 900, 32))
    idl = ch5.pcm[ch5.idle_fn]
    hi = ch5.ingame_report.get("idle_hoog") or {}
    check(hi.get("aangevuld") and G.hf_db(idl) > -30, f"dull idle: overtones added ({hi.get('voor_db')} -> {G.hf_db(idl):.1f} dB)")
    check(abs(lufs(idl) - (np.mean([lufs(v) for k, v in sorted(loops(ch5, 'Acc').items())[:3]]) - 10.7)) < 1.5,
          "idle level stays as before (~-11 dB under the lowest Acc loops)")
    bright = iy + 40 * sosfiltfilt(butter(2, 1500, btype="high", fs=SR, output="sos"), iy)
    bright = bright / np.max(np.abs(bright)) * 0.8
    check(G.hf_db(bright) > -25, f"test idle 2 is bright ({G.hf_db(bright):.1f} dB above 1 kHz)")
    ch6, _ = build(d, clean, dec, idle=(bright, 900, 32))
    check(not (ch6.ingame_report.get("idle_hoog") or {}).get("aangevuld"), "bright idle: left alone")
    ch7, log7 = build(d, clean, dec, idle=(iy / np.max(np.abs(iy)) * 0.8, 2100, 32))
    check(len(ch7.pcm[ch7.idle_fn]) / SR >= 2.0 and "verlengd tot" in log7,
          f"idle loop at least 2 s ({len(ch7.pcm[ch7.idle_fn]) / SR:.2f} s at 2100 rpm)")
    y = ch5.pcm[ch5.idle_fn]
    seam = abs(y[0] - y[-1]) / (np.percentile(np.abs(np.diff(y)), 99) + 1e-9)
    check(seam < 1.0, f"idle seam: no jump at the loop point ({seam:.2f}x the 99th-percentile step)")

    # --- 5. automatic audio mod: checks in the summary, reference without loops skipped
    from plugins.fh6audio import autoaudio as A
    full = "\n".join([log, log2, log4, log5])
    c = A.parse_checks(full)
    ex = c.get("Exh") or {}
    check(ex.get("noise_Acc", {}).get("dropped", 0) > 0 and "dec_db" in ex and ex.get("dec_capped")
          and ex.get("idle_hf", {}).get("after") is not None, f"build log checks parsed {ex}")
    nl, en = A.checks_text(c), A.checks_text(c, en=True)
    check(nl.startswith("Controles:") and "ruisige granules" in nl and "boventonen aangevuld" in nl
          and en.startswith("Checks:") and "noisy grains" in en, f"checks in the summary: {nl} | {en}")
    s = A.template_summary({"car": "Porsche 911 GT3", "acc_title": "x", "checks": c})
    check("Controles:" in s["nl"] and "Checks:" in s["en"], "template summary mentions the checks")
    calls = []

    def imp(body):
        calls.append(body)
        if body["tree"] == "mediapc":
            return {"bank": {"id": "a", "acc": 0, "dec": 1}, "xml_only": False}
        return {"bank": {"id": "b", "acc": 0, "dec": 0}, "xml_only": True}
    parts = [{"name": "G_F6NM_European_Supercar_1_Exh", "channels": ["Exhaust"], "levels": ["Stock", "Street", "Sport"],
              "zip": {"media": {}}},
             {"name": "G_F6NM_European_Race_4_Exh", "channels": ["Exhaust"], "levels": ["Race"],
              "zip": {"media": {}, "mediapc": {}}}]
    got, name, tree, skipped = A.choose_reference(parts, {"Exhaust_Stock": "G_F6NM_European_Supercar_1_Exh"},
                                                  "POR_911GT3_21", imp)
    check(name == "G_F6NM_European_Supercar_1_Exh" and tree is None and got["xml_only"] and len(skipped) == 1
          and "Race_4" in skipped[0], f"GT3 '21: race bank with sweeps only skipped -> Stock bank ({name}, {skipped})")

    def imp_ok(body):
        return {"bank": {"id": "c", "acc": 10, "dec": 10}, "xml_only": False}
    got, name, tree, skipped = A.choose_reference(parts, {"Exhaust_Stock": "G_F6NM_European_Supercar_1_Exh"}, "X_Y_1", imp_ok)
    check(name == "G_F6NM_European_Race_4_Exh" and tree == "mediapc" and not skipped, "readable bank with loops: still first")

    cands = [{"path": "p", "start": 0, "end": 1, "usable": 29, "rpm_start": 18824, "rpm_end": 4714},
             {"path": "p", "start": 5, "end": 6, "usable": 35, "rpm_start": 4579, "rpm_end": 1725}]
    have = [{"path": "q", "start": 0, "end": 1, "usable": 58, "rpm_start": 8727, "rpm_end": 2197}]
    got = A.dec_fill_pick(cands, have, top=10000)
    check(all(c["rpm_start"] != 18824 for c in got) and len(got) == 1,
          f"lift-off fill: a piece up to 18824 rpm (octave/scale error) is refused with a 10000 rpm target ({got})")

    if fails:
        print(f"\n{len(fails)} FOUT(EN)")
        sys.exit(1)
    print("\nalle bouwcontroles geslaagd")


if __name__ == "__main__":
    main()
