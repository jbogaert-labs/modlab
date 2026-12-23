"""Choosing recordings for the engine synth (plugins/gta_engine_pick.py)."""
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from plugins import gta_engine as GE        # noqa: E402
from plugins import gta_engine_pack as EP     # noqa: E402
from plugins import gta_engine_pick as PK     # noqa: E402
from plugins.fh6audio import autoaudio as AA  # noqa: E402
from test_gta_bankrec import engine_recording  # noqa: E402


def part(start, end, score, lo, hi, **more):
    rpm = np.linspace(lo, hi, 40)
    return {"start": start, "end": end, "score": score, "lo": lo, "hi": hi, "rpm": rpm, "len": 120 * PK.RATE / rpm,
            "pos": np.arange(40) * 4000.0, "x": np.random.default_rng(1).standard_normal(PK.RATE * 6).astype(np.float32) * .1,
            "fire": "firing", **more}


def record(vid, accel=(), decel=(), idle=(), **more):
    return {"id": vid, "title": vid, "parts": {"accel": list(accel), "decel": list(decel), "idle": list(idle)}, **more}


def test_measure():
    x = engine_recording(2)
    got = PK.parts(x, 4)
    assert all(got[k] for k in got), {k: len(v) for k, v in got.items()}
    best = got["accel"][0]
    assert best["hi"] > 5000 and best["likeness"] > .5 and best["score"] >= PK.MIN_SCORE["accel"], best["score"]
    noisy = PK.parts(x + .5 * x.std() * np.random.default_rng(3).standard_normal(len(x)).astype(np.float32), 4)
    assert not noisy["accel"] or noisy["accel"][0]["score"] < best["score"]
    # a thump that comes back at idle costs a lot
    p = got["idle"][0]
    db = np.array([-25.0] * 9 + [-10.0] * 40 + [-19.0] * 5)
    assert PK.pulling(db) == slice(9, 49)               # not on the throttle yet, and not any more
    y, t = p["x"].copy(), np.linspace(0, PK.IDLE_S, 50)
    for s in np.arange(.2, PK.IDLE_S, .3):
        y[int(s * PK.RATE):int((s + .15) * PK.RATE)] *= 4
    r = np.full(50, np.median(p["rpm"]))
    good, bad = PK.measure(p["x"], 4, "petrol", t, r), PK.measure(y, 4, "petrol", t, r)
    assert bad["jump_db"] > good["jump_db"] + 2 and PK.rate("idle", bad, 3) < PK.rate("idle", good, 3) - .1, (good["jump_db"], bad["jump_db"])
    print("OK   measuring: calm parts score above noise and thumps")


def test_choose():
    a = record("a", [part(0, 5, 1.0, 1300, 6200), part(10, 12, .8, 3000, 7100), part(20, 22, .9, 2000, 3000)],
               [part(30, 33, .5, 1500, 6000)], generation="S55")
    b = record("b", [part(0, 3, .95, 2000, 6900)], [part(5, 8, .9, 1500, 7000)],
               [part(40, 43, .8, 990, 1010), part(43, 46, .75, 990, 1010), part(50, 53, .75, 1290, 1310)], generation="S55")
    other = record("c", [part(0, 3, .99, 2000, 6900)], [part(5, 8, 1.0, 1500, 7000)], [part(1, 4, .95, 700, 710)], generation="S58")
    got = PK.choose([other, a, b])
    where = {k: [(p["id"], p["start"]) for p in v] for k, v in got.items()}
    assert where == {("exhaust", "accel"): [("a", 0), ("a", 10)],     # the second take reaches higher
                     ("engine", "accel"): [("b", 0)],                 # another recording of the same engine
                     ("exhaust", "decel"): [("b", 5)],
                     ("exhaust", "idle"): [("b", 40), ("b", 43)]}, where      # not the one at another speed
    assert got["exhaust", "accel"][1]["rpm"].min() > 6100               # only what the first one does not have
    assert PK.complete(got) and not PK.complete({k: v[:1] for k, v in got.items()})
    assert PK.choose([record("d", [part(0, 5, .1, 1000, 6000)])]) == {}
    # a very calm pull that stops halfway does not win from one that goes on to the top
    got = PK.choose([record("e", [part(0, 5, 1.2, 1300, 3000), part(8, 12, .8, 1500, 6800)])])
    assert got["exhaust", "accel"][0]["start"] == 8
    # the generation in the name of the car wins from a slightly better pull of another one
    new, old = record("new", [part(0, 5, .95, 1300, 6800)], generation="S58"), record("old", [part(0, 5, .85, 1300, 6800)], generation="S55")
    assert [PK.choose([new, old], w)["exhaust", "accel"][0]["id"] for w in (None, "S55")] == ["new", "old"]
    print("OK   choosing: range, generation, several pieces of one idle")


def test_idle():
    pull = dict(accel=[part(0, 5, 1.0, 1300, 6200)], decel=[part(30, 33, .5, 1500, 6000)])
    few = lambda p, n: {**p, **{k: p[k][:n] for k in ("pos", "len", "rpm")}}      # noqa: E731
    cold = record("cold", idle=[few(part(12, 15, .89, 1026, 1095), 25)], **pull)
    warm = record("warm", idle=[few(part(5, 8, .81, 650, 660), 15), few(part(9, 12, .7, 650, 660), 15)])
    wrong = record("wrong", idle=[few(part(5, 8, .5, 400, 410), 10)])       # weak, and perhaps half the real speed
    where = lambda *r: [(p["id"], p["start"]) for p in PK.choose(list(r))["exhaust", "idle"]]      # noqa: E731
    assert where(cold, warm, wrong) == [("warm", 5), ("warm", 9)]
    assert where(cold, wrong) == [("cold", 12)]                         # better than a weak one
    assert not PK.complete(PK.choose([cold, warm]))                      # 30 cycles: keep looking
    longer = record("longer", idle=[part(5, 8, .8, 700, 710), part(9, 12, .8, 700, 710)])
    assert where(cold, warm, longer) == [("longer", 5), ("longer", 9)] and PK.complete(PK.choose([cold, warm, longer]))

    both = record("both", idle=[part(5, 8, .95, 1100, 1140), part(9, 12, .85, 1100, 1140), part(50, 53, .9, 720, 730), part(60, 63, .85, 720, 730)], **pull)
    assert where(both) == [("both", 50), ("both", 60)]                  # later in the same video the engine is warm

    videos = [{"title": t} for t in ("BMW M4 POV drive", "BMW M4 Cold Start and Idle", "BMW M4 idle")]
    assert GE.next_video(videos, PK.choose([cold])) == 1 and GE.next_video(videos, {}) == 0 and GE.next_video(videos[:1], PK.choose([cold])) == 0
    print("OK   idle: a warm engine and enough cycles, from a video about it when needed")


def test_idle_speed():
    rows = lambda lo, hi, load: {"load": load, "rpm": np.linspace(lo, hi, 40)}       # noqa: E731
    idle = lambda rpm, **k: GE.settings_for([rows(1500, 7000, "accel"), rows(rpm, rpm, "idle")], 45.0, **k)["idle_rpm"]      # noqa: E731
    assert [idle(r) for r in (750, 1000, 1200)] == [750, 900, 1020] and idle(1200, engine="highrev") == 1200
    la = EP.make_layer("exhaust", "idle", part(0, 6, 1, 1000, 1100)["x"], EP.RATE, *(part(0, 6, 1, 1000, 1100)[k] for k in ("pos", "len", "rpm")))
    pull = {"load": "accel", "rpm": np.arange(3)}
    got, same = EP.spread_idle([la, pull], 900)
    assert same is pull and len(got["rpm"]) == 40 and np.abs(got["rpm"] / 900 - 1).max() < .02 and (np.diff(got["rpm"]) > 0).all()
    assert (got["len"] == la["len"]).all()                              # only the labels change, not the recording
    print("OK   idle speed: a cold engine is slowed down a little")


def test_takes():
    layers = {(la["part"], la["load"]): la for la in EP.from_takes({("exhaust", "accel"): [part(0, 6, 1, 1300, 6200), part(9, 15, 1, 3000, 7100)]})}
    assert set(layers) == {("exhaust", "accel"), ("exhaust", "decel")}     # the pull stands in for the part off throttle
    quiet = part(9, 15, 1, 6200, 7100)
    quiet["x"] = quiet["x"] * np.linspace(1, .2, len(quiet["x"]), dtype=np.float32)
    x = {(la["part"], la["load"]): la for la in EP.from_takes({("exhaust", "accel"): [part(0, 6, 1, 1300, 6200), quiet]})}["exhaust", "accel"]["x"]
    at = lambda s: x[int(s * EP.RATE):int((s + .5) * EP.RATE)].astype(float).std()      # noqa: E731
    assert abs(20 * np.log10(at(6.6) / at(3))) < 2                      # as loud as the first take where they meet
    la = layers["exhaust", "accel"]
    assert len(la["pos"]) == 80 and la["pos"][40] == int(6.5 * EP.RATE), la["pos"][40]
    assert np.abs(la["x"][6 * EP.RATE:int(6.5 * EP.RATE)]).max() == 0
    print("OK   takes: silence in between")


def test_drone():
    """One tone that outweighs the rest comes down, the level and the other tones stay."""
    n = 200
    ln = np.linspace(1600.0, 900.0, n)
    pos = np.concatenate([[0], np.cumsum(ln)[:-1]])
    t = np.arange(int(pos[-1] + ln[-1]) + 1)
    ph = 2 * np.pi * np.interp(t, np.append(pos, pos[-1] + ln[-1]), np.arange(n + 1.0))
    x = (.3 * np.sin(3 * ph) + .05 * np.sin(6 * ph) + .02 * np.sin(9 * ph) + .005 * np.sin(20 * ph)).astype(np.float32)
    y = EP.less_drone(x, pos, ln)

    def db(s, k):
        return 20 * np.log10(np.abs(EP.orders(s, pos, ln, 20))[20:-20, k - 1].mean())
    assert 14 < db(x, 3) - db(x, 6) < 17 and 5 < db(y, 3) - db(y, 6) < 10, (db(x, 3) - db(x, 6), db(y, 3) - db(y, 6))
    assert abs(20 * np.log10(y.std() / x.std())) < 1
    assert db(y, 20) - db(y, 6) > db(x, 20) - db(x, 6) + 2                  # the rasp comes up
    even = (.1 * (np.sin(3 * ph) + np.sin(6 * ph + 1)) + .06 * np.sin(20 * ph)).astype(np.float32)
    assert np.abs(EP.less_drone(even, pos, ln) - even).max() < .01           # nothing to do
    print("OK   drone: the strongest tone comes down, a balanced sound stays")


def test_generation():
    ctx = AA.car_context(["bmw"], "BMW M4")
    assert AA.title_engine("BMW M4 F82 stock exhaust", ctx) == "S55" and AA.title_engine("BMW M4 G82 sound", ctx) == "S58"
    assert AA.title_engine("BMW M4 sound", ctx) is None and AA.title_engine("BMW M4 F82 vs G82", ctx) is None
    assert AA.title_engine("2021 BMW M4 Competition drive", ctx) == "S58" and AA.title_engine("2015 BMW M4", ctx) == "S55"
    assert AA.title_engine("BMW M4 2015 vs 2021", ctx) is None and AA.title_engine("2021: BMW M4 F82 review", ctx) == "S55"
    print("OK   generation in the title")


if __name__ == "__main__":
    test_measure()
    test_choose()
    test_idle()
    test_idle_speed()
    test_takes()
    test_drone()
    test_generation()
    print("alles OK")
