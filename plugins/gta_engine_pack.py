"""Sound packs for the ModLab engine synth of GTA San Andreas (addons/gta-engine): recordings cut into engine cycles.

One pack holds one car: layers of engine, exhaust or intake, each on throttle, off throttle or idling, and the settings of
the engine and gearbox. Two sources give the same pack:
  * from_layers    the engine recordings of a GTA V mod (plugins.gta5.dlc.Package.engine_layers);
  * from_fh6       a sound bank that ModLab built for Forza Horizon 6 (vendor/fh6synth/sim.load_bank).
Both already consist of separate engine cycles, so nothing has to be measured again.
"""
from __future__ import annotations

import struct

import numpy as np
from scipy import signal

RATE = 48000
TARGET_DB = -20.0
PARTS = {"engine": 0, "exhaust": 1, "intake": 2}
LOADS = {"accel": 0, "decel": 1, "idle": 2}
DEFAULTS = {"idle_rpm": 720.0, "redline": 6200.0, "launch_rpm": 2300.0, "shift_s": 0.16, "wheel_top": 50.0,
            "ratios": [0.24, 0.40, 0.58, 0.79, 1.0], "engine_db": -8.0, "exhaust_db": 0.0, "intake_db": -6.0,
            "decel_db": -6.0, "idle_db": -6.0, "volume_db": 0.0, "pops": 0.8, "top_speed": 0.0}


class PackError(ValueError):
    pass


def level(x: np.ndarray, rate: int) -> float:
    """How strong a recording is, in dB: half signal level, half as the ear weighs it. The signal alone makes a deep hum
    count too much, the ear alone would push that hum until it eats all headroom."""
    from plugins.gta_audio import loudness
    return 10 * float(np.log10(np.mean(np.square(x)) + 1e-12)) / 2 + 10 * float(np.log10(loudness(x, rate) + 1e-9))


def make_layer(part: str, load: str, x: np.ndarray, rate: int, pos, length, rpm) -> dict:
    """A recording with its cycles, at the sample rate of the synth. Every layer gets the same level, so the levels in the
    settings mean the same for every source."""
    if part not in PARTS or load not in LOADS:
        raise PackError(f"unknown layer {part}/{load}")
    x = np.asarray(x, dtype=np.float32)
    pos, length, rpm = np.asarray(pos, float), np.asarray(length, float), np.asarray(rpm, float)
    if rate != RATE:
        g = int(np.gcd(int(rate), RATE))
        x = signal.resample_poly(x, RATE // g, int(rate) // g).astype(np.float32)
        pos, length = pos * RATE / rate, length * RATE / rate
    end = np.round(pos + length).astype(np.int64)
    pos = np.round(pos).astype(np.int64)
    ln = end - pos
    ok = (pos >= 0) & (end <= len(x)) & (ln >= 64) & (ln <= RATE) & (rpm > 100) & (rpm < 25000)
    if ok.sum() < 3:
        raise PackError(f"layer {part}/{load} has fewer than three usable cycles")
    peak = float(np.max(np.abs(x))) or 1.0
    gain = 10 ** ((TARGET_DB - level(x, RATE)) / 20)
    return {"part": part, "load": load, "x": np.round(x / peak * 32000).astype("<i2"), "gain": gain * peak * 32768 / 32000,
            "pos": pos[ok], "len": ln[ok], "rpm": rpm[ok]}


def from_layers(layers: dict, tone=None) -> list:
    """Layers of a GTA V engine recording ({'accel': [Layer, ...], ...}, one grain per engine cycle).
    tone(x, rate) shapes the sound of a recording, None leaves it."""
    out = []
    for load, found in layers.items():
        for lay in found:
            part = lay.name.split("_")[0]
            if part not in PARTS or not lay.usable:
                continue
            x = tone(lay.x, lay.rate) if tone else lay.x
            out.append(make_layer(part, load, x, lay.rate, lay.pos, lay.len, lay.hz * 120.0))
    return check(out)


def from_fh6(banks: dict) -> list:
    """Layers of banks for Forza Horizon 6: {'exhaust': load_bank(...), 'engine': ..., 'intake': ...}. A grain in such a bank
    is one engine cycle at 48 kHz; the idle loop holds whole cycles."""
    out = []
    for part, bank in banks.items():
        for load, key in (("accel", "Acc"), ("decel", "Dec")):
            grains = bank["gran"].get(key) or []
            if grains:
                ln = np.array([len(g) for g, _r in grains])
                out.append(make_layer(part, load, np.concatenate([g for g, _r in grains]), RATE, np.cumsum(ln) - ln, ln,
                                      [r for _g, r in grains]))
        if bank.get("idle"):
            x, rpm = bank["idle"]
            n = max(1, round(float(len(x) * rpm / 120.0 / RATE)))
            step = len(x) / n
            x, m = np.concatenate([x] * (1 if n >= 3 else 3)), n if n >= 3 else 3 * n
            out.append(make_layer(part, "idle", x, RATE, np.arange(m) * step, np.full(m, step), np.full(m, rpm)))
    return check(out)


def check(layers: list) -> list:
    have = {la["load"] for la in layers}
    if not {"accel", "decel"} <= have:
        raise PackError("recordings on and off throttle are needed")
    return layers


def write_pack(layers: list, settings: dict | None = None) -> bytes:
    s = {**DEFAULTS, **(settings or {})}
    unknown = set(s) - set(DEFAULTS)
    if unknown:
        raise PackError(f"unknown setting: {', '.join(sorted(unknown))}")
    r = [float(v) for v in s["ratios"]]
    if not 1 <= len(r) <= 10 or any(b <= a for a, b in zip(r, r[1:])):
        raise PackError("ratios must rise, for one to ten gears")
    vals = [s["idle_rpm"], s["redline"], s["launch_rpm"], s["shift_s"], s["wheel_top"], len(r), *r, *[r[-1]] * (10 - len(r)),
            s["engine_db"], s["exhaust_db"], s["intake_db"], s["decel_db"], s["idle_db"], s["volume_db"], s["pops"], s["top_speed"]]
    out = [b"MLES", struct.pack("<II", 1, len(vals)), struct.pack(f"<{len(vals)}f", *vals), struct.pack("<I", len(check(layers)))]
    for la in layers:
        out.append(struct.pack("<5If", PARTS[la["part"]], LOADS[la["load"]], RATE, len(la["x"]), len(la["pos"]), la["gain"]))
        g = np.zeros(len(la["pos"]), dtype=[("p", "<u4"), ("n", "<u4"), ("r", "<f4")])
        g["p"], g["n"], g["r"] = la["pos"], la["len"], la["rpm"]
        out += [g.tobytes(), la["x"].tobytes()]
    return b"".join(out)
