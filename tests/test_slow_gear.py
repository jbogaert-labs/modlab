"""Traag optrekken in een hoge versnelling (4e-6e): python tests/test_slow_gear.py

Klacht uit de game: 1e versnelling klinkt het best, hoe hoger de versnelling (trager stijgend toerental) hoe
slechter. Oorzaak: de game blijft dan lang rond dezelfde paar sweep-granules en springt er willekeurig tussen
(GranularHoldWalk). Twee dingen gingen daarbij mis en worden hier gemeten met de emulator (sim.py):
  * naden: granules uit verschillende opnamestukken begonnen op een andere krukashoek -> samenhang van cyclus tot
    cyclus in de render veel lager dan in de opname (ingame.align_table);
  * herhaling: een kort trekje heeft per toerentalgebied maar een handvol cycli, die dan steeds opnieuw klinken
    (ingame.rebuild_sweep met CycleModel: elke granule een andere cyclus, dichtere sweep).
Opname: 3 korte trekjes van dezelfde synthetische V8 (hoofdstuk + 2 extra Acc-stukken), zoals uit YouTube.
"""
import os
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "vendor" / "fh6synth"))

import core  # noqa: E402
import resynth as R  # noqa: E402
import sim  # noqa: E402
from scipy.signal import resample  # noqa: E402
from test_resynth import engine, write  # noqa: E402

SR = 48000
fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


def build(d, opts):
    rng = np.random.default_rng(1)
    extra = []
    for j, (a, b, s) in enumerate(((1400, 7200, 3.0), (2500, 6000, 2.1), (1800, 5000, 2.4))):
        rc = R.sweep_curve(a, b, s) * (1 + 0.004 * np.sin(2 * np.pi * rng.uniform(3, 7) * np.arange(int(s * SR)) / SR))
        write(d / f"p{j}.wav", engine(rc, seed=7, var=0.15))
        if j:
            extra.append({"path": str(d / f"p{j}.wav"), "rpm_start": a, "rpm_end": b})
    cfg = {"Acc": {"sweep": str(d / "p0.wav"), "rpm_start": 1400, "rpm_end": 7200, "num_loops": 13, "extra": extra},
           "Dec": {"sweep": str(d / "p0.wav"), "rpm_start": 1400, "rpm_end": 7200, "num_loops": 13},
           "ingame_opts": opts}
    logs = []
    ch = core.Channel("G_V8NM_Slow_Race_1", "Exh", cfg, 8, log=logs.append).build()
    ch.encode(None)
    zp = d / "b.zip"
    zp.write_bytes(ch.zip_bytes())
    return zp, logs


def measure(zp, r0=3000, r1=3600, sec=6.0, seed=0):
    """(samenhang van cyclus tot cyclus in de render, deel van de cycli dat inhoudelijk gelijk is aan een van de
    vorige 12)."""
    b = sim.load_bank(str(zp))
    b["xml"]["min_rpm"] = 1000
    t = np.linspace(0, sec, 200)
    r = r0 + (r1 - r0) * t / sec
    tr = []
    y = sim.render(b, t, r, np.ones_like(t), seed=seed, trace=tr)
    X, _, _ = R.cycles_from_curve(y.astype(float), t, r)
    X = R.align_cycles(X, np.ones(len(X)))
    cs = []
    for a in range(0, len(X) - 19, 10):
        Z = X[a:a + 20]
        M = Z.mean(0)
        V = (np.abs(Z - M) ** 2).mean(0)
        cs.append(np.sum(np.abs(M[1:200]) ** 2) / (np.sum(np.abs(M[1:200]) ** 2) + np.sum(V[1:200])))
    g = [i for k, i in tr if k == "Acc"]
    sh = {}

    def shape(i):
        if i not in sh:
            v = resample(b["gran"]["Acc"][i][0].astype(float), 256)
            v -= v.mean()
            sh[i] = v / (np.linalg.norm(v) + 1e-12)
        return sh[i]
    rep = [max(float(shape(g[k]) @ shape(g[j])) for j in range(k - 12, k)) >= 0.995 for k in range(12, len(g))]
    return float(np.median(cs)), float(np.mean(rep))


def main():
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "old").mkdir()
        (td / "new").mkdir()
        zo, _ = build(td / "old", {"align": False, "sweep_step": 0.0025, "sweep_fill": False})
        zn, logs = build(td / "new", {})
        check(any("krukashoek" in str(l) for l in logs), "granules uitgelijnd (melding in de buildlog)")
        check(any("nieuwe uit het gemeten klankmodel" in str(l) for l in logs), "sweep aangevuld met nieuwe cycli")
        for gear, sec in (("5e", 3.5), ("6e", 6.0)):
            co, ro = measure(zo, sec=sec)
            cn, rn = measure(zn, sec=sec)
            print(f"     {gear}: samenhang {co:.2f} -> {cn:.2f}, herhaling {ro * 100:.0f} % -> {rn * 100:.0f} %")
            check(cn > co + 0.1 and cn > 0.8, f"{gear}: naden sluiten aan (samenhang {co:.2f} -> {cn:.2f})")
            check(rn < ro * 0.6, f"{gear}: minder herhaling ({ro * 100:.0f} % -> {rn * 100:.0f} %)")
        # snel optrekken (1e) mag er niet op achteruitgaan
        co, _ = measure(zo, 3000, 4500, 0.7)
        cn, _ = measure(zn, 3000, 4500, 0.7)
        check(cn >= co - 0.02, f"1e: niet slechter (samenhang {co:.2f} -> {cn:.2f})")
    print("\nALLES OK" if not fails else f"\n{len(fails)} FOUT(EN)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
