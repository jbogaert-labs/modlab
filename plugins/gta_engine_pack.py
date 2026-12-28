"""Sound packs for the ModLab engine synth of GTA San Andreas (addons/gta-engine): recordings cut into engine cycles.

One pack holds one car: layers of engine, exhaust or intake, each on throttle, off throttle or idling, and the settings of
the engine and gearbox. These sources give the same pack:
  * from_layers    the engine recordings of a GTA V mod (plugins.gta5.dlc.Package.engine_layers);
  * from_recording parts of a recording of a real car, already cut into cycles (plugins.gta_bankrec.layers_from_clips);
  * from_takes     the best parts of several recordings (plugins.gta_engine_pick.choose);
  * from_fh6       a sound bank that ModLab built for Forza Horizon 6 (vendor/fh6synth/sim.load_bank).
All of them already consist of separate engine cycles, so nothing has to be measured again.
"""
from __future__ import annotations

import struct

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

RATE = 48000
TARGET_DB = -20.0
IDLE_SPREAD = .01
LOW_ORDERS = 12              # tones up to twelve per engine cycle carry the note of an engine, the rest its rasp
DRONE_OVER, DRONE_CUT = 3.0, 8.0
DULL_OVER, BRIGHT_UP, BRIGHT_HZ = 7.0, 7.0, 900.0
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


def even_out(x: np.ndarray, amount: float, rate: int = RATE) -> np.ndarray:
    """Takes out part of the slow rise and fall of a recording: a rev-down fades away, a car that drives off gets softer.
    The synth sets the level by engine speed itself."""
    n = max(1, int(.4 * rate))
    env = np.sqrt(uniform_filter1d(uniform_filter1d(np.square(x, dtype=np.float64), n, mode="nearest"), n, mode="nearest") + 1e-12)
    return (x * np.clip((env / env.mean()) ** -amount, .25, 6)).astype(np.float32)


def orders(x: np.ndarray, pos, length, n: int = LOW_ORDERS) -> np.ndarray:
    """Complex strength of the tones 1..n per engine cycle (tone k goes k times per cycle), shape (cycles, n)."""
    out = np.zeros((len(pos), n), complex)
    k = np.arange(1, n + 1)[:, None]
    for i, (p, ln) in enumerate(zip(pos, length)):
        a, b = int(np.ceil(p)), min(int(np.ceil(p + ln)), len(x))
        out[i] = (np.exp(-2j * np.pi * k * ((np.arange(a, b) - p) / ln)) @ x[a:b]) / max(1, b - a)
    return out


def less_drone(x: np.ndarray, pos, length) -> np.ndarray:
    """Evens out a recording in which one tone outweighs the rest. In the car that tone is the engine at one cylinder bank or
    the exhaust in the cabin, and it changes all the time; in a game it stays for as long as the car holds its speed and is
    heard as a drone. The strongest tone comes down to DRONE_OVER dB above the next one, and what lies above the low tones
    goes up when it is weak."""
    x = np.asarray(x, dtype=np.float32)
    pos, length = np.asarray(pos, float), np.asarray(length, float)
    if len(pos) < 12:
        return x
    c = orders(x, pos, length)
    power = uniform_filter1d(np.abs(c) ** 2, 15, axis=0, mode="nearest") + 1e-14
    db = 10 * np.log10(power)
    second = np.sort(db, axis=1)[:, -2][:, None]
    cut = 1 - 10 ** (-np.clip(db - second - DRONE_OVER, 0, DRONE_CUT) / 20)
    mid, n = pos + length / 2, np.arange(len(x))
    cycle = np.interp(n, np.append(pos, pos[-1] + length[-1]), np.arange(len(pos) + 1.0))
    inside = np.zeros(len(x), np.float32)
    for i in range(len(pos)):
        inside[int(pos[i]):int(pos[i] + length[i])] = 1
    out = x.astype(np.float64)
    for k in np.flatnonzero(cut.max(axis=0) > .01):
        a = c[:, k] * cut[:, k]
        out -= inside * 2 * np.real((np.interp(n, mid, a.real) + 1j * np.interp(n, mid, a.imag)) * np.exp(2j * np.pi * (k + 1) * cycle))
    low, whole = [], []
    for i, (p, ln) in enumerate(zip(pos, length)):
        if i % 4 == 0:
            y = out[int(p):int(p + ln)]
            low.append(2 * np.sum(np.abs(c[i] * (1 - cut[i])) ** 2))
            whole.append(np.var(y))
    dull = 10 * np.log10(np.mean(low) / max(np.mean(whole) - np.mean(low), 1e-12))
    up = float(np.clip(dull - DULL_OVER, 0, BRIGHT_UP))
    if up > .5:                                                       # a shelf: the part above BRIGHT_HZ comes back on top
        out += (10 ** (up / 20) - 1) * signal.sosfiltfilt(signal.butter(1, BRIGHT_HZ, "high", fs=RATE, output="sos"), out)
    # taking away the strongest tone must not leave a dip: every engine speed keeps the level it had
    was, now = (uniform_filter1d(np.array([np.mean(y[int(p):int(p + ln)] ** 2) for p, ln in zip(pos, length)]) + 1e-12, 9, mode="nearest")
                for y in (x.astype(np.float64), out))
    return (out * np.interp(n, mid, np.sqrt(was / now))).astype(np.float32)


def joint_gain(x0: np.ndarray, first: dict, x: np.ndarray, take: dict, n: int = 12) -> np.float32:
    """Gain for a second take, so that it is as loud as the first one where the engine speed passes from one to the other."""
    def loud(y, t, rpm):
        near = np.argsort(np.abs(np.log(t["rpm"] / rpm)))[:n]
        return np.sqrt(np.mean([np.mean(np.square(y[int(t["pos"][i]):int(t["pos"][i] + t["len"][i])])) for i in near]) + 1e-12)
    lo, hi = np.percentile(first["rpm"], [3, 97])
    edge = hi if np.median(take["rpm"]) > np.sqrt(lo * hi) else lo
    return np.float32(np.clip(loud(x0, first, edge) / loud(x, take, edge), .25, 4))


def from_takes(takes: dict, tone=None) -> list:
    """{(part, load): [take]} of plugins.gta_engine_pick.choose; a take has x at 48 kHz and pos, len and rpm of its cycles.
    The takes of one layer get the same level and half a second of silence in between, so the synth stays in one take instead
    of running from one recording into the other. Without a part off throttle, a dull copy of the pull stands in for it."""
    out = []
    takes = dict(takes)
    if not any(load == "decel" for _part, load in takes):
        for part, load in list(takes):
            if load == "accel" and part == "exhaust":
                takes[part, "decel"] = [{**t, "dull": True} for t in takes[part, load]]
    for (part, load), rows in takes.items():
        xs, pos, n = [], [], 0
        for t in rows:
            x = tone(t["x"], RATE) if tone else np.asarray(t["x"], dtype=np.float32)
            if load != "idle":
                x = less_drone(x, t["pos"], t["len"])
            if load != "idle" and part == "exhaust":
                x = even_out(x, .7 if load == "decel" and not t.get("dull") else .4)
            if t.get("dull"):
                x = signal.sosfiltfilt(signal.butter(2, 900, fs=RATE, output="sos"), x)
            x = np.asarray(x * 10 ** ((TARGET_DB - level(x, RATE)) / 20), dtype=np.float32)
            if xs and load != "idle":
                x = x * joint_gain(xs[0], rows[0], x, t)
            xs += [x, np.zeros(RATE // 2, np.float32)]
            pos.append(np.asarray(t["pos"], float) + n)
            n += len(x) + RATE // 2
        out.append(make_layer(part, load, np.concatenate(xs[:-1]), RATE, np.concatenate(pos),
                              np.concatenate([t["len"] for t in rows]), np.concatenate([t["rpm"] for t in rows])))
    return check(out)


def spread_idle(layers: list, rpm: float) -> list:
    """Lets the synth use every cycle at idle. It takes the cycles nearest to the engine speed, so when the recording idles a
    little faster than the pack, only its few slowest cycles would play, over and over. Each cycle is stretched to the engine
    speed anyway: the labels go around the idle of the pack, in the order of the recording and as far as its idle wanders."""
    return [{**la, "rpm": rpm * np.exp(np.linspace(-IDLE_SPREAD, IDLE_SPREAD, len(la["rpm"])))} if la["load"] == "idle" else la for la in layers]


def from_recording(src: dict, tone=None, part: str = "exhaust") -> list:
    """{'accel': [Layer], 'decel': [Layer], 'idle': [Layer]} of plugins.gta_bankrec, recordings at 48 kHz."""
    return from_takes({(part, load): [{"x": la.x, "pos": la.pos, "len": la.len, "rpm": la.hz * 120.0} for la in src[load]]
                       for load in LOADS if src.get(load)}, tone)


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


NAMES = ("engine_db", "exhaust_db", "intake_db", "decel_db", "idle_db", "volume_db", "pops", "top_speed")


def read_pack(b: bytes) -> tuple:
    """(layers, settings) of a pack; the layers can go into write_pack again."""
    try:
        if b[:4] != b"MLES" or struct.unpack_from("<II", b, 4) != (1, 24):
            raise PackError("not an engine sound pack of version 1")
        v = [round(x, 4) for x in struct.unpack_from("<24f", b, 12)]
        s = dict(zip(("idle_rpm", "redline", "launch_rpm", "shift_s", "wheel_top"), v), **dict(zip(NAMES, v[16:])))
        gears = int(v[5])
        s["ratios"] = v[6:6 + gears]
        (n,), at, layers = struct.unpack_from("<I", b, 108), 112, []
        if not 1 <= n <= 32 or not 1 <= gears <= 10:
            raise PackError("damaged engine sound pack")
        for _ in range(n):
            part, load, rate, ns, ng, gain = struct.unpack_from("<5If", b, at)
            at += 24
            g = np.frombuffer(b, [("p", "<u4"), ("n", "<u4"), ("r", "<f4")], ng, at)
            x = np.frombuffer(b, "<i2", ns, at + 12 * ng)
            at += 12 * ng + 2 * ns
            if ng < 3 or rate != RATE or (g["p"].astype(np.int64) + g["n"] > ns).any() or (g["n"] < 64).any():
                raise PackError("damaged engine sound pack")
            layers.append({"part": list(PARTS)[part], "load": list(LOADS)[load], "x": x, "gain": gain,
                           "pos": g["p"].astype(np.int64), "len": g["n"].astype(np.int64), "rpm": g["r"].astype(float)})
        return check(layers), s
    except (struct.error, ValueError, IndexError) as e:
        raise e if isinstance(e, PackError) else PackError("damaged engine sound pack") from None


def demo_drive(s: dict) -> tuple:
    """(engine speed, load) every 10 ms: idle, full throttle through the gears, a slow climb, lifting off, idle."""
    lo, hi = s["idle_rpm"], s["redline"]
    pts = [(0, lo, 0), (3, lo, 0), (3.3, lo * 1.8, 1)]
    t, r = 3.3, lo * 1.8
    for sec, a, b in ((1.6, r, hi * .97), (2.2, hi * .66, hi * .97), (3, hi * .72, hi * .95)):
        pts += [(t + .12, a, 1), (t + sec, b, 1), (t + sec + .02, b * .97, 0)]
        t += sec
    pts += [(t + .15, hi * .76, 1), (t + 6, hi * .92, 1), (t + 6.1, hi * .92, 0), (t + 9.5, lo * 1.5, 0), (t + 10.3, lo, 0), (t + 12.5, lo, 0)]
    p = np.array(pts)
    at = np.arange(0, p[-1, 0], .01)
    return np.interp(at, p[:, 0], p[:, 1]), np.interp(at, p[:, 0], p[:, 2])


def demo(layers: list, s: dict, seed: int = 1) -> np.ndarray:
    """A short drive to listen to in the browser. The same choice of cycles and mix of layers as engine_core.h, without its
    pops, gear changes by speed and echo."""
    revs, loads = demo_drive(s)
    rng = np.random.default_rng(seed)
    parts = []
    for la in layers:
        gap = la["pos"][1:] - la["pos"][:-1] - la["len"][:-1]
        cut = (np.abs(gap) > 2.5 * la["len"][:-1]) | (np.abs(np.diff(np.log(la["rpm"]))) > .2)
        parts.append({**la, "take": np.concatenate([[0], np.cumsum(cut)]), "seen": [], "f": la["x"].astype(np.float32) / 32768 * la["gain"]})
    out, t = [np.zeros(0, np.float32)], 0.0
    prev = [None] * len(parts)
    while int(t * 100) < len(revs):
        r, load = float(revs[int(t * 100)]), float(loads[int(t * 100)])
        n = int(round(120 * RATE / r))
        idle = 1 - min(1.0, max(0.0, (r / s["idle_rpm"] - 1.25) / .7))
        run, lift = (1 - idle) ** .5, 10 ** ((-5 + 6 * min(1.0, max(0.0, (r - s["idle_rpm"]) / (s["redline"] - s["idle_rpm"])))) / 20)
        low = s.get("low", 0) * (1 - min(1.0, max(0.0, (r - s["idle_rpm"]) / (.7 * (s["redline"] - s["idle_rpm"])))))    # as in the DLL: louder at low revs
        lift *= 10 ** (low / 20)
        level = {"accel": run * np.sin(load * np.pi / 2) * lift, "decel": run * np.cos(load * np.pi / 2) * lift * 10 ** (s["decel_db"] / 20),
                 "idle": idle ** .5 * 10 ** ((s["idle_db"] + 4 * load + low) / 20)}
        y = np.zeros(n, np.float32)
        fade = max(8, int(n * min(.25, .0035 * r / 120)))
        w = np.minimum(1, np.arange(n) / fade)
        for i, p in enumerate(parts):
            off = np.abs(np.log(p["rpm"] / r))
            score = np.maximum(0, off + (.03 * (p["take"] != p["take"][p["seen"][-1]]) if p["seen"] else 0) - .012) * 60 + rng.random(len(off)) * .8
            score[p["seen"][-3:]] += 1.5
            g = int(np.argmin(score))
            p["seen"] = (p["seen"] + [g])[-3:]
            at = p["pos"][g] + np.arange(n) / n * p["len"][g]
            x = np.interp(at, np.arange(p["pos"][g], p["pos"][g] + p["len"][g] + 1), np.append(p["f"][p["pos"][g]:p["pos"][g] + p["len"][g]], 0))
            if prev[i] is not None:         # the last cycle runs on under the start of the new one
                a = p["pos"][prev[i]] + p["len"][prev[i]]
                more = np.append(p["f"][a:a + p["len"][prev[i]]], 0)
                tail = np.interp(np.arange(fade) / n * p["len"][prev[i]], np.arange(len(more)), more)
                x[:fade] = x[:fade] * w[:fade] + tail * (1 - w[:fade])
            prev[i] = g
            y += (x * level[p["load"]] * 10 ** (s[p["part"] + "_db"] / 20)).astype(np.float32)
        out.append(y)
        t += n / RATE
    y = np.concatenate(out)
    return y * (.8 / max(float(np.abs(y).max()), 1e-6))
