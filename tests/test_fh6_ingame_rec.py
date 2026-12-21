"""Test voor plugins/fh6audio/ingame_rec.py (analyse van een in-game geluidsopname van het FH6-menu).

    python tests/test_fh6_ingame_rec.py
"""
import io
import sys
from pathlib import Path

import numpy as np
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins.fh6audio import ingame_rec as R  # noqa: E402


def recording(gap=False, dec_db=-5.0, jump=False):
    """20 s: 10 s optrekken (0 -> 40 m/s), 10 s uitrollen; motortoon volgt de snelheid."""
    sr = 48000
    t = np.arange(20 * sr) / sr
    speed = np.where(t < 10, 4 * t, 40 - 4 * (t - 10))
    f = 60 + 5 * speed
    amp = np.where(t < 10, 0.3, 0.3 * 10 ** (dec_db / 20))
    if jump:
        amp = np.where((t < 10) & (speed * 3.6 >= 100), amp * 4, amp)
    x = amp * np.sin(2 * np.pi * np.cumsum(f) / sr)
    if gap:
        x[(t > 4) & (t < 5)] = 0
    b = io.BytesIO()
    wavfile.write(b, sr, np.stack([x, x], axis=1).astype(np.float32))
    rows = ["t,pos_ok,x,y,z,speed,rpm_ok,rpm,yaw,acc_long,acc_lat,dist,game_tele,game_rpm,game_speed,gear"]
    for tt in np.arange(0, 20, 0.033):
        sp = 4 * tt if tt < 10 else 40 - 4 * (tt - 10)
        rows.append(f"{tt:.3f},1,0,0,{sp * tt:.1f},{sp:.3f},0,0,0,{4 if tt < 10 else -4},0,0,0,0,0,0")
    return b.getvalue(), "\n".join(rows) + "\n"


def test_clean():
    r = R.analyze(*recording())
    assert r["ok"] and r["axis"] == "speed_kmh" and r["tele_source"] == "menu"
    assert any("acc" in b and "dec" in b for b in r["bands"])
    assert not r["findings"], r["findings"]


def test_problems():
    r = R.analyze(*recording(gap=True, dec_db=0.0, jump=True))
    kinds = {f["kind"] for f in r["findings"]}
    assert {"gap", "dec_level", "jump"} <= kinds, kinds


def test_compare():
    a = R.analyze(*recording())
    b = R.analyze(*recording(dec_db=-10.0))
    c = R.compare(a, b)
    assert c["ok"] and c["bands"]
    assert all(abs(row["acc"]["db"]) < 0.5 for row in c["bands"] if "acc" in row)
    assert any(row["dec"]["db"] < -4 for row in c["bands"] if "dec" in row)


if __name__ == "__main__":
    test_clean()
    test_problems()
    test_compare()
    print("alle in-game-opnametests geslaagd")
