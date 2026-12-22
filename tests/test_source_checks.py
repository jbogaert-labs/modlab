"""Source checks for engine recordings: python tests/test_source_checks.py

Without the game, Docker or internet; only synthetic engines (tests/test_resynth.engine). From two audio mods that
sounded wrong in the game (December 2026):
  1. firing line (audiocore/fireline): an rpm label that matches the recording is accepted (also when the strongest
     line is half the firing frequency), a label 3x too low is not; a pull that shifts gear at the end is found at the
     right moment; the automatic audio mod checks its cuts with it (fire_check);
  2. idle: periodic onsets (music) are found, an engine on its own is not; a short idle piece is reported by the build;
  3. clipping: counted in the source, clipped grains are left out of the build;
  4. levels: two recordings 8 dB apart are levelled before mixing, so neighbouring grains no longer jump; jumps that
     remain are reported, and so is a thin lift-off;
  5. the summary of the automatic audio mod shows these checks (NL and EN);
  6. pops (spectacle) only in the lift-off sweep, never in loops (a 1-2 s loop repeats them on a fixed rhythm);
  7. the slow-climb check of every build (what the game plays when the rpm rises slowly) is read and shown.
"""
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "vendor" / "fh6synth"))

import core  # noqa: E402
import fireline as FL  # noqa: E402
import granular as G  # noqa: E402
import resynth as R  # noqa: E402
from test_resynth import engine, write  # noqa: E402

SR = 48000
fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


def pull(a, b, sec, seed=7):
    y = engine(R.sweep_curve(a, b, sec), seed=seed, var=0.1)
    return y / np.max(np.abs(y)) * 0.6


def build(d, acc, extra=(), dec=None, idle=None, opts=None):
    write(d / "acc.wav", acc)
    write(d / "dec.wav", dec if dec is not None else pull(7000, 1500, 8.0, seed=9))
    ex = []
    for i, (y, a, b) in enumerate(extra):
        write(d / f"x{i}.wav", y)
        ex.append({"sweep": str(d / f"x{i}.wav"), "rpm_start": a, "rpm_end": b})
    cfg = {"Acc": {"sweep": str(d / "acc.wav"), "rpm_start": 1500, "rpm_end": 7000, "num_loops": 9, "extra_sweeps": ex},
           "Dec": {"sweep": str(d / "dec.wav"), "rpm_start": 7000, "rpm_end": 1500, "num_loops": 9},
           "ingame_opts": opts or {}}
    if idle is not None:
        y, rpm = idle
        write(d / "idle.wav", y)
        cfg["Idle"] = {"file": str(d / "idle.wav"), "rpm": rpm, "cycles": 32}
    logs = []
    ch = core.Channel("G_V8NM_Check_Race_1", "Exh", cfg, 8, log=logs.append).build()
    return ch, "\n".join(logs)


def main():
    d = Path(tempfile.mkdtemp(prefix="modlab_src_"))

    # --- 1. firing line
    rc = R.sweep_curve(2000, 7000, 4.0)
    y = engine(rc, seed=3, var=0.1)
    t = np.arange(len(rc)) / SR
    ok = FL.check(y, SR, 8, t[::480], rc[::480])
    check(ok["kind"] in ("firing", "half"), f"correct rpm label accepted ({ok})")
    low = FL.check(y, SR, 8, t[::480], rc[::480] / 3)
    check(low["kind"] == "wrong", f"label 3x too low (as with the RS5) refused ({low['ratio']})")
    # pull to ~6900, then a gear change down to ~5400 (as with the LC 500 dyno run)
    r1 = R.sweep_curve(2500, 6900, 3.0)
    r2 = np.linspace(5400, 5900, int(1.0 * SR))
    ys = engine(np.concatenate([r1, r2]), seed=4, var=0.1)
    lab_t = [0, 4.0]
    lab_r = [2500, 7300]
    sh = FL.check(ys, SR, 8, lab_t, lab_r)
    check(sh["fall_back_s"] is not None and 2.8 <= sh["fall_back_s"] <= 3.2,
          f"gear change found at ~3.0 s ({sh['fall_back_s']})")
    up = FL.check(y, SR, 8, t[::480], rc[::480])
    check(up["fall_back_s"] is None, "a clean pull has no fall-back")
    # the automatic audio mod: fire_check on a cut of a wav file
    write(d / "pull.wav", ys / np.max(np.abs(ys)) * 0.6)
    from plugins.fh6audio import autoaudio as A
    fc = A.fire_check({"path": str(d / "pull.wav"), "start": 0.0, "end": 4.0, "rpm_start": 2500, "rpm_end": 7300}, 8)
    check(fc and fc["fall_back_s"] is not None and fc["clipped"] == 0, f"fire_check on a cut ({fc})")

    # --- 2. idle: music beat and a short piece
    ir = R.idle_curve(850, 8.0)
    iy = engine(ir, seed=5, var=0.15)
    iy = iy / np.max(np.abs(iy)) * 0.5
    clicks = np.zeros(len(iy))
    for k in range(int(len(iy) / SR / 0.6)):
        a = int(k * 0.6 * SR)
        n = min(2400, len(iy) - a)
        clicks[a:a + n] = np.random.default_rng(k).standard_normal(n) * np.exp(-np.arange(n) / 300) * 0.6
    _, s0 = FL.beat(iy, SR, 850)
    p1, s1 = FL.beat(iy + clicks, SR, 850)
    check(s0 < 0.4, f"engine idle alone: no beat ({s0})")
    check(s1 > 0.4 and abs(p1 - 0.6) < 0.05, f"music beat every 0.6 s found ({p1} s, {s1})")
    ch, log = build(d, pull(1500, 7000, 8.0), idle=(iy[:int(0.6 * SR)], 850))
    check("! idle: maar" in log, "short idle piece reported by the build")

    # --- 3. clipping
    loud = pull(4000, 7000, 5.0, seed=11) * 2.2
    check(FL.clipped(np.clip(loud, -1, 1)) > 100, "clipping counted in the source")
    ch, log = build(d, pull(1500, 7000, 8.0), extra=[(np.clip(loud, -0.99999, 0.99999), 4000, 7000)])
    check((ch.ingame_report.get("clip") or {}).get("Acc", 0) > 10 and "clipping:" in log,
          f"clipped grains left out ({ch.ingame_report.get('clip')})")

    # --- 4. levels: a second recording 8 dB louder
    quiet = pull(1500, 7000, 8.0)
    louder = pull(4000, 7000, 5.0, seed=11) * 10 ** (8 / 20) * 0.6
    ch_off, log_off = build(d, quiet, extra=[(louder, 4000, 7000)], opts={"level_match": False, "clip_reject": False})
    ch_on, log_on = build(d, quiet, extra=[(louder, 4000, 7000)])
    gm = (ch_on.ingame_report.get("niveau_bronnen") or {}).get("Acc") or {}
    check(gm and abs(float(gm.get("1", 0)) + 8) < 2.0, f"second recording levelled by ~-8 dB against the main one ({gm})")
    j_off = ch_off.ingame_report["Acc"]["sprongen_6db"]
    j_on = ch_on.ingame_report["Acc"]["sprongen_6db"]
    check(j_off[0] > 5 and j_on[0] <= j_off[0] // 4, f"jumps > 6 dB between neighbours: {j_off} -> {j_on}")
    check("buren-granules vanaf 5000 rpm verschillen meer dan 6 dB" in log_off, "remaining jumps are reported")
    # thin lift-off
    ch_t, log_t = build(d, quiet, dec=pull(4000, 3000, 0.8, seed=9))
    check("! Dec: maar" in log_t, "thin lift-off reported")

    # --- 5. summary
    c = A.parse_checks("\n".join([log_off, log_on, log_t, log]))
    ex = c.get("Exh") or {}
    check(ex.get("jumps_Acc") and ex.get("levels_Acc") and ex.get("dec_thin") is not None and ex.get("clip_Acc"),
          f"build log read ({ex})")
    nl, en = A.checks_text(c), A.checks_text(c, en=True)
    check("buren-granules" in nl and "neighbouring grains" in en and "gas-los" in nl and "lift-off" in en,
          "warnings in the summary (NL/EN)")
    sc = [{"role": "Acc", "cut_at": 3.0, "kind": "firing"}, {"role": "Acc", "kind": "wrong", "rejected": ["x"]}]
    check("afgeknipt" in A.source_text(sc) and "opzij gezet" in A.source_text(sc)
          and "cut before a gear change" in A.source_text(sc, en=True), "firing-line checks in the summary")

    # --- 6. no pops in loops, only in the lift-off sweep (Porsche 911 GT3 '21)
    import spectacle
    sp = {"drive": 1.0, "low_shelf_db": 0, "pop_density": 3.5, "pop_level_db": -3.0, "crackle": 0.5, "idle_pops": 0}
    lp = pull(3000, 3000, 1.5) * 20000
    check(np.allclose(spectacle.process("Dec_05_Dec_5493_ADPCM.wav", lp, sp, seed=1), lp), "no pops in a lift-off loop")
    sw = pull(6000, 2000, 3.0) * 20000
    check(not np.allclose(spectacle.process("Exh_Dec_X_Dec_Sweep_GS.dat_ADPCM.wav", sw, sp, seed=1), sw),
          "pops still in the lift-off sweep")
    # --- 7. slow-climb check in the build log and the summary
    good = "  [Exh] trage klim (250 rpm/s): lussen tot 8566 rpm, sweep-aandeel 0.0"
    bad = ("  [Exh] ! trage klim (250 rpm/s): de sweep is verplicht vanaf 4019 rpm (GranularBalanceMin = 1): traag "
           "optrekken in een hoge versnelling kan in de game onrustig klinken")
    cg, cb = A.parse_checks(good), A.parse_checks(bad)
    check(cg["Exh"]["slow_climb"]["ok"] and not cb["Exh"]["slow_climb"]["ok"], "slow-climb check read from the build log")
    check("⚠ trage klim" in A.checks_text(cb) and "⚠ slow climb" in A.checks_text(cb, en=True)
          and "speelt de lussen" in A.checks_text(cg), "slow-climb check in the summary")

    # --- 8. cycle-to-cycle unrest of the top loops (Porsche B ~1.8 dB fine, Lexus B ~5 dB restless)
    import ingame as IG
    sr = 48000
    def loop(rpm, jitter_db, seed=0):
        n = int(round(120 * sr / rpm)); rng = np.random.default_rng(seed)
        cyc = np.sin(2 * np.pi * np.arange(n) * 4 / n) * 0.3
        return np.concatenate([cyc * 10 ** (rng.normal(0, jitter_db) / 20) for _ in range(40)])
    calm = IG.cycle_unrest([(r, loop(r, 0.3, r)) for r in (5000, 6000, 7000)], 7000)
    rough = IG.cycle_unrest([(r, loop(r, 3.0, r)) for r in (5000, 6000, 7000)], 7000)
    check(calm[0] < IG.UNREST_WARN[0] and rough[0] > IG.UNREST_BAD[0], f"cycle unrest: calm {calm}, rough {rough}")
    cu = A.parse_checks("  [Exh] ! cyclusrust bovenaan: 3.4 dB (90%), 16.7% van de cycli verschilt meer dan 3 dB: x")
    check(cu["Exh"]["unrest"] == [3.4, 16.7] and "⚠ cycle-to-cycle unrest" in A.checks_text(cu, en=True), "unrest in the summary")

    # --- 9. all checks as data per build (checks.json)
    log = "\n".join([good.replace("[Exh] trage", "[Exh] ! trage").replace(": lussen", ": de sweep is verplicht vanaf 4019 rpm"
                                                                           " (GranularBalanceMin = 1): x"),
                     "  [Exh] ! cyclusrust bovenaan: 3.4 dB (90%), 16.7% van de cycli verschilt meer dan 3 dB",
                     "  [Exh Acc] clipping: 4 granules met samples op volle schaal weggelaten",
                     "[Exh] build", "  ! Acc-sweep: 12 van 300 buren-granules vanaf 5000 rpm verschillen meer dan 6 dB"])
    cl = A.checks_list(A.parse_checks(log), [{"kind": "firing", "clipped": 0}, {"kind": "wrong", "rejected": True, "clipped": 40},
                                             {"kind": "firing", "cut_at": 4.53}],
                       {"acc_hi": 6000, "target": 7000, "short": True, "nl": "Acc tot 6000 van ~7000", "en": "Acc up to 6000"},
                       {"beat": [0.47, 0.62]}, spectacle=True)
    byid = {x["id"]: x for x in cl}
    want = {"coverage", "slow_climb", "loop_pops", "level_jumps", "music", "clipping", "rpm"}
    check(want <= set(byid) and all(set(x) == {"id", "step", "level", "nl", "en", "value"} for x in cl)
          and all(x["step"] in ("source", "cut", "build", "game") and x["level"] in ("ok", "warn", "bad") for x in cl),
          f"checks.json: fixed ids and fields ({sorted(byid)})")
    check(byid["slow_climb"]["level"] == "warn" and byid["unrest"]["level"] == "bad" and byid["music"]["level"] == "warn"
          and byid["rpm"]["value"]["wrong"] == 1 and byid["clipping"]["value"] == {"sources": 1, "grains": 4}
          and byid["level_jumps"]["value"]["jumps"] == 12 and byid["coverage"]["level"] == "warn"
          and byid["rpm_cut"]["step"] == "cut", "checks.json: levels and values")
    check(json.loads(json.dumps({"checks": cl}))["checks"] == cl, "checks.json is plain JSON")

    if fails:
        print(f"\n{len(fails)} FOUT(EN)")
        sys.exit(1)
    print("\nalle broncontroles geslaagd")


if __name__ == "__main__":
    main()
