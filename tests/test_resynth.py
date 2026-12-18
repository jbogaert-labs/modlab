"""Hersynthese (vendor/fh6synth/resynth.py + /api/audio/resynth): python tests/test_resynth.py

Zonder game, Docker of internet. Een synthetische motor (8 cilinders, vast cyclusprofiel met klank die met het
toerental verandert, plus cyclus-tot-cyclus-variatie) wordt opgenomen over 2000-5500 rpm. Gecontroleerd:
  * het model vindt het toerentalbereik terug en is coherent (vaste klank per cyclus);
  * de synthese meet opnieuw zoals het model (zelfcontrole) en speelt het gevraagde toerental af;
  * wind (breedbandige ruis) en een "stem" (toon die niet met het toerental meeschuift) verdwijnen grotendeels
    uit het gemiddelde: de ordeniveaus blijven dicht bij die van de schone opname;
  * een toerentalcurve die 3-6 % naast zit wordt fasevergrendeld bijgesteld;
  * buiten het gemeten bereik (aanvullen tot x1,6) blijft de omhullende in frequentie staan;
  * Dec afgeleid uit Acc is zachter; opslaan/laden geeft hetzelfde model;
  * de bouwketen (core.Channel) accepteert de gesynthetiseerde sweeps over het hele bereik;
  * de API maakt Acc/Dec/Idle-wav's (met het stationaire stuk van de opname erbij gemeten) en weigert een te
    kort Acc-stuk of een pad buiten de data-map.
"""
import os
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor" / "fh6synth"))

import resynth as R  # noqa: E402

SR, CYL = 48000, 8
fails = []


def check(cond, name):
    print(("OK   " if cond else "FOUT ") + name)
    if not cond:
        fails.append(name)


def engine(rpm_t, seed=1, var=0.15):
    """Motor met per cyclus een vast profiel: ordes k (orde 1 = rpm/120), sterk op de ontstekingsorde (4 bij V8) en
    zijn veelvouden, een resonantie rond 400 Hz, en per cyclus wat willekeurige afwijking (ruwheid)."""
    rng = np.random.default_rng(seed)
    th = np.cumsum(rpm_t / 120.0 / SR)
    out = np.zeros(len(rpm_t))
    ncyc = int(th[-1]) + 1
    ks = np.arange(1, 81)
    ph0 = rng.uniform(0, 2 * np.pi, len(ks))
    amp = 0.15 + 0.85 * (ks % 4 == 0) + 0.3 * (ks % 2 == 0)
    cyc = np.floor(th).astype(int)
    jit = rng.standard_normal((ncyc + 1, len(ks))) * var
    f_cyc = rpm_t / 120.0
    for i, k in enumerate(ks):
        f = k * f_cyc
        a = amp[i] * np.exp(-((np.log(np.maximum(f, 1) / 400.0)) ** 2) / 1.2) * (f < 15000)
        out += a * (1 + jit[cyc, i]) * np.sin(2 * np.pi * k * th + ph0[i] + jit[cyc, i])
    return out / np.max(np.abs(out)) * 0.8


def write(p, y):
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())


def curve_pts(rpm_t, hop=960):
    t = np.arange(0, len(rpm_t), hop) / SR
    return t, rpm_t[::hop][:len(t)]


def main():
    rc = R.sweep_curve(2000, 5500, 10.0)
    x = engine(rc)
    t, r = curve_pts(rc)
    m = R.analyze(x, CYL, t, r, np.ones_like(t))
    lo, hi = m["rpm_range"]
    check(abs(lo / 2000 - 1) < 0.08 and abs(hi / 5500 - 1) < 0.08, f"bereik teruggevonden ({lo:.0f}-{hi:.0f})")
    check(float(np.median(m["coherence"])) > 0.8, f"coherent model ({np.median(m['coherence']):.2f})")

    # ruwheid: de gemeten variatie zit in SD, verhouding SD/|M| op de sterke ordes ~ var
    i = len(m["rpm"]) // 2
    strong = np.argsort(np.abs(m["M"][i]))[-8:]
    ratio = float(np.median(m["SD"][i][strong] / np.abs(m["M"][i][strong])))
    check(0.08 < ratio < 0.35, f"cyclusvariatie gemeten (sd/|M| {ratio:.2f})")

    # synthese en zelfcontrole
    c = R.sweep_curve(1500, 7000, 12.0)
    y = R.synthesize(m, c, seed=4)
    ck = R.selfcheck(m, y, c)
    check(ck["score"] is not None and ck["score"] >= 75, f"zelfcontrole {ck}")
    check(np.max(np.abs(y)) <= 0.9 and np.isfinite(y).all(), "piek begrensd, geen NaN")

    # toerental van de synthese: rpmtrack vindt het opgelegde verloop terug
    import rpmtrack
    out = rpmtrack.curve2(y * 20000, CYL, rpm_max=8000)
    tr = np.interp(np.arange(len(c)) / SR, out["times"], out["rpms"])
    mid = slice(len(c) // 5, len(c) * 4 // 5)
    err = float(np.median(np.abs(tr[mid] / c[mid] - 1)))
    check(err < 0.05, f"synthese speelt het gevraagde toerental (afwijking {err * 100:.1f} %)")

    # robuustheid: wind + 'stem' (vaste toon 220 Hz met vibrato) op dezelfde opname
    rng = np.random.default_rng(9)
    tt = np.arange(len(x)) / SR
    noisy = x + 0.15 * rng.standard_normal(len(x)) + 0.3 * np.sin(2 * np.pi * (220 * tt + 3 * np.sin(2 * np.pi * 5 * tt)))
    mn = R.analyze(noisy, CYL, t, r, np.ones_like(t))
    j = int(np.argmin(np.abs(mn["rpm"] - m["rpm"][i])))
    a, b = R.order_profile(m["M"][i], 32), R.order_profile(mn["M"][j], 32)
    a, b = a - a.max(), b - b.max()
    sel = a > -20
    d = float(np.median(np.abs(a[sel] - b[sel])))
    check(d < 2.0, f"wind en stem middelen weg uit de klank (mediaan {d:.2f} dB)")

    # curve met een fout van 3-6 % (zoals een volger die er net naast zit): fasevergrendeld bijgesteld
    rb = r * (1.03 + 0.03 * np.sin(2 * np.pi * 0.3 * t))
    mb = R.analyze(x, CYL, t, rb, np.ones_like(t))
    j = int(np.argmin(np.abs(mb["rpm"] - m["rpm"][i])))
    a, b = R.order_profile(m["M"][i], 32), R.order_profile(mb["M"][j], 32)
    a, b = a - a.max(), b - b.max()
    d = float(np.median(np.abs(a[sel] - b[sel])))
    check(mb["curve"].get("refined") and float(np.median(mb["coherence"])) > 0.8 and d < 1.0,
          f"curvefout bijgesteld (coherentie {np.median(mb['coherence']):.2f}, {d:.2f} dB)")

    # aanvullen boven het bereik: omhullende vast in frequentie (resonantie rond 400 Hz), ordepatroon blijft
    k = np.arange(R.K)
    M_e = m["M"][-1]
    M_hi, _ = R.spectrum_at(m, hi * 1.5)
    w = 2 * CYL + 1
    ff = np.linspace(250, 2500, 40)
    e0 = np.interp(ff, k * hi / 120, R._smooth_db(M_e, w))
    e1 = np.interp(ff, k * hi * 1.5 / 120, R._smooth_db(M_hi, w))
    dd = (e1 - e1.mean()) - (e0 - e0.mean())
    check(float(np.median(np.abs(dd))) < 1.5, f"omhullende blijft in frequentie staan (mediaan {np.median(np.abs(dd)):.2f} dB)")
    pa, pb = R.order_profile(M_e, 24), R.order_profile(M_hi, 24)
    fa, fb = pa - R._smooth_db(M_e, w)[1:25], pb - R._smooth_db(M_hi, w)[1:25]
    cc = float(np.corrcoef(fa, fb)[0, 1])
    check(cc > 0.9, f"ordepatroon (karakter) blijft bij aanvullen (correlatie {cc:.2f})")

    # Dec en opslaan/laden
    dm = R.derive_dec(m)
    check(np.sum(np.abs(dm["M"]) ** 2) < 0.3 * np.sum(np.abs(m["M"]) ** 2), "afgeleide Dec is zachter")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        R.save(m, td / "m.npz")
        m2 = R.load(td / "m.npz")
        check(np.allclose(m2["rpm"], m["rpm"]) and np.abs(m2["M"] - m["M"]).max() < 1e-5, "opslaan/laden")

        # bouwketen
        import core
        s = R.render_set(m, 1500, 7000, 850)
        for kk in ("acc", "dec", "idle"):
            write(td / f"{kk}.wav", s[kk])
        cfg = {"Acc": {"sweep": str(td / "acc.wav"), "rpm_start": 1500, "rpm_end": 7000, "num_loops": 13},
               "Dec": {"sweep": str(td / "dec.wav"), "rpm_start": 7000, "rpm_end": 1500, "num_loops": 13},
               "Idle": {"file": str(td / "idle.wav"), "rpm": 850, "cycles": 32}}
        logs = []
        ch = core.Channel("G_V8NM_RsTest_Race_1", "Exh", cfg, CYL, log=logs.append).build()
        check(len(ch.pcm) + len(ch.files) > 10, "bouwketen maakt een kanaal uit de synthese")
        rand = [str(line) for line in logs if "buiten het opgenomen bereik" in str(line)]
        check(not rand, f"bouwketen: hele bereik gedekt (geen randcorrectie) {rand}")

        api(td, x)
    print("\nALLES OK" if not fails else f"\n{len(fails)} FOUT(EN)")
    sys.exit(1 if fails else 0)


def api(td, x):
    os.environ.update(MODLAB_DATA=str(td / "data"), MODLAB_TELEMETRY_PORT="0")
    from fastapi.testclient import TestClient
    import app as modlab
    up = modlab.UPLOAD / "rec.wav"
    idle = engine(R.idle_curve(850, 3.0), seed=2)
    write(up, np.concatenate([idle, np.zeros(SR // 2), x, np.zeros(SR // 2)]))
    c = TestClient(modlab.app)
    body = {"path": str(up), "cyl": CYL, "segments": {"Acc": {"start": 3.5, "end": 13.5, "rpm_start": 2000, "rpm_end": 5500},
                                                      "Idle": {"start": 0.0, "end": 3.0, "rpm": 850}},
            "rpm_lo": 1500, "rpm_hi": 7000, "idle_rpm": 850}
    rr = c.post("/api/audio/resynth", json=body)
    check(rr.status_code == 200, f"API: hersynthese ({rr.status_code} {rr.text[:200] if rr.status_code != 200 else ''})")
    if rr.status_code == 200:
        d = rr.json()
        check(all(Path(d["parts"][k]["path"]).is_file() for k in ("Acc", "Dec", "Idle")), "API: Acc/Dec/Idle-wav's gemaakt")
        check(d["parts"]["Acc"]["rpm_start"] == 1500 and d["parts"]["Acc"]["rpm_end"] == 7000, "API: gevraagd bereik")
        check(d["model"]["quality"] in ("goed", "matig"), f"API: modelkwaliteit {d['model']}")
        check(d["notes"] and d["notes_en"], "API: melding dat buiten het gemeten bereik is aangevuld")
        check(any("Idle-stuk gemeten" in n for n in d["notes"]) and d["model"]["rpm_lo"] < 950,
              f"API: idle-stuk gemeten en samengevoegd ({d['model']['rpm_lo']} rpm, {d['notes']})")
        check(d["parts"]["Idle"]["rpm"] == 850, "API: idle op het gevraagde toerental")
    bad = dict(body, segments={"Acc": {"start": 1, "end": 1.5}})
    check(c.post("/api/audio/resynth", json=bad).status_code == 400, "API: te kort Acc-stuk geweigerd")
    out = dict(body, path="/etc/passwd")
    check(c.post("/api/audio/resynth", json=out).status_code == 400, "API: pad buiten de data-map geweigerd")


if __name__ == "__main__":
    main()
