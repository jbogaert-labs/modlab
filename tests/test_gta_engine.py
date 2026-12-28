"""Engine synth for San Andreas (addons/gta-engine) and its sound packs, with generated recordings only.

    python tests/test_gta_engine.py"""
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plugins import gta_bankfit as B
from plugins import gta_engine_pack as EP

ADDON = ROOT / "addons" / "gta-engine"


def sweep(rate, seconds, a, b, noise=.05, seed=1):
    """Engine-like sound from a to b rpm: (samples, start of each cycle)."""
    n = int(rate * seconds)
    ph = np.cumsum(np.linspace(a, b, n) / 120 / rate)
    x = sum(np.sin(2 * np.pi * 4 * k * ph + k) / k for k in range(1, 9)) * .2 + np.random.default_rng(seed).normal(0, noise, n)
    return x.astype(np.float32), np.searchsorted(ph, np.arange(1, int(ph[-1])))


def gtav():
    out = {}
    for load, a, b, s in (("accel", 1400, 6000, 5), ("decel", 5900, 1400, 5), ("idle", 700, 720, 2)):
        out[load] = []
        for part in ("engine", "exhaust"):
            x, pos = sweep(32000, s, a, b)
            out[load].append(B.Layer(x, 32000, pos, f"{part}_{load}"))
    return out


def test_pack():
    layers = EP.from_layers(gtav())
    assert [(la["part"], la["load"]) for la in layers] == [(p, q) for q in EP.LOADS for p in ("engine", "exhaust")]
    acc = layers[0]
    assert 1400 < acc["rpm"].min() < 1550 and 5850 < acc["rpm"].max() < 6050
    assert np.allclose(120 * EP.RATE / acc["len"], acc["rpm"], rtol=.01), "cycles moved to 48 kHz"
    assert all(abs(EP.level(la["x"] / 32768 * la["gain"], EP.RATE) - EP.TARGET_DB) < .1 for la in layers), "same level"
    b = EP.write_pack(layers, {"redline": 6300})
    assert b[:4] == b"MLES" and struct.unpack_from("<f", b, 16)[0] == 6300
    for wrong in (lambda: EP.write_pack(layers[:2]), lambda: EP.write_pack(layers, {"nope": 1}),
                  lambda: EP.write_pack(layers, {"ratios": [.5, .4]}), lambda: EP.make_layer("horn", "idle", [0], 1, [], [], [])):
        try:
            wrong()
            raise SystemExit("FAIL must be refused")
        except EP.PackError:
            pass
    print("OK   pack from a GTA V recording: layers, 48 kHz, equal level, wrong input refused")
    return b


def test_fh6():
    def grains(a, b):
        x, pos = sweep(48000, 4, a, b)
        return [(x[p:q], 120 * 48000 / (q - p)) for p, q in zip(pos[:-1], pos[1:])]
    idle, _pos = sweep(48000, 1.0, 720, 720)            # six whole cycles
    bank = {"gran": {"Acc": grains(1500, 6500), "Dec": grains(6400, 1500)}, "idle": (idle, 720.0)}
    layers = EP.from_fh6({"exhaust": bank})
    assert [la["load"] for la in layers] == ["accel", "decel", "idle"] and len(layers[2]["pos"]) == 6
    print("OK   pack from a bank for Forza Horizon 6")
    return EP.write_pack(layers)


def test_core(packs):
    cxx = shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        print("SKIP engine core: no C++ compiler")
        return
    with tempfile.TemporaryDirectory() as t:
        exe = Path(t) / "core_test"
        subprocess.run([cxx, "-std=c++17", "-O2", "-Wall", "-Wextra", "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                        "-o", exe, ADDON / "test" / "core_test.cpp"], check=True)
        for i, b in enumerate(packs):
            p = Path(t) / f"{i}.mle"
            p.write_bytes(b)
            subprocess.run([exe, p, ROOT / "vendor" / "gta-engine" / "pops.pcm"], check=True)


def test_script():
    node = shutil.which("node")
    if node:
        subprocess.run([node, ADDON / "test" / "script_test.js"], check=True)
    dll = ROOT / "vendor" / "gta-engine" / "modlab_gta_engine.dll"
    want = {ln.split()[-1].lstrip("*./"): ln.split()[0] for ln in (ROOT / "vendor" / "SHA256SUMS").read_text().splitlines() if ln.strip()}
    got = next((v for k, v in want.items() if k.endswith("gta-engine/modlab_gta_engine.dll")), None)
    assert got == hashlib.sha256(dll.read_bytes()).hexdigest(), "vendor/SHA256SUMS does not hold this DLL"
    print("OK   DLL matches vendor/SHA256SUMS")


if __name__ == "__main__":
    packs = [test_pack(), test_fh6()]
    test_core(packs)
    test_script()
