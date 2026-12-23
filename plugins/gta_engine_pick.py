"""Chooses the recordings for a car in the ModLab engine synth of GTA San Andreas (plugins.gta_engine).

A synth that plays separate engine cycles shows every flaw of its source: neighbouring cycles that differ sound grainy, a
thump at idle returns on a fixed beat, and two recordings in one layer jump when the engine speed passes from one to the
other. So every part of every recording is cut into cycles and measured, and the calmest and longest parts win:
  * parts(x)          measured parts on throttle, off throttle and idling in one recording;
  * choose(records)   the takes per layer over all recordings: one long pull, at most one more from the same recording to
                      extend its range, a second clean pull as engine layer, and several calm pieces of one idle.
The result goes to plugins.gta_engine_pack.from_takes.
"""
from __future__ import annotations

import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

RATE = 48000
KEEP = 6                     # measured parts per load and recording: cutting into cycles is the slow step
IDLE_S = 3.0                 # length of one piece of idle
IDLE_TAKES = 4
IDLE_RANGE = .12             # difference in engine speed between pieces of one idle; all are played at the same speed
IDLE_CYCLES = 40             # with fewer cycles at idle, look for another recording: they repeat audibly
WARM = .4                    # taken off an idle that runs faster than the slowest good one: a cold engine
MIN_CYCLES = 6               # a second take adds at least this many
MIN_SCORE = {"accel": .3, "decel": .3, "idle": .45}
OTHER_GENERATION = .25       # taken off a part from another generation than the best pull
MAX_CLIPPED = 1.0            # percent of samples at full scale


def pulling(db: np.ndarray) -> slice:
    """The cycles of a pull between the first and last one near its full level: before that the driver is not on the throttle
    yet, after that not any more. Those cycles would leave a hole at the top or bottom of the range."""
    on = np.flatnonzero(db > np.percentile(db, 75) - 5)
    return slice(on[0], on[-1] + 1)


def measure(x: np.ndarray, cyl: int, engine: str, t: np.ndarray, r: np.ndarray, pull: bool = False) -> dict | None:
    """Cuts x into cycles along the engine speed curve (t, r) and measures them. None when it has too few cycles.
    likeness: correlation of neighbouring cycles (1 = the same); jump_db: 90th percentile of the level step between them;
    wobble_db: how much the level goes up and down more slowly."""
    from plugins import audio_core as AC
    AC.ensure()
    try:
        offs, _score, _info = AC.rpmtrack.segment_auto(x, cyl, None, None, engine, guide=(t, r), compare=False)
    except ValueError:
        return None
    offs = np.asarray(offs, float)
    offs = offs[offs <= len(x) - 1]
    ln = np.diff(offs)
    if len(ln) < 12 or ln.min() <= 0:
        return None
    pos = offs[:-1]
    db = np.array([20 * np.log10(x[int(p):int(p + n)].std() + 1e-9) for p, n in zip(pos, ln)])
    slow = uniform_filter1d(db, 7, mode="nearest")
    if pull:
        keep = pulling(slow)
        pos, ln, db, slow = pos[keep], ln[keep], db[keep], slow[keep]
        if len(ln) < 12:
            return None
    rpm = 120 * RATE / ln
    ok = np.abs(np.log(rpm / signal.medfilt(rpm, 9))) < .03           # a missed cycle stands out from its neighbours
    if ok.sum() < 12:
        return None
    grid = np.arange(512) / 512
    cyc = [np.interp(p + grid * n, np.arange(int(p), int(p + n) + 1), x[int(p):int(p + n) + 1]) for p, n in zip(pos, ln)]
    like = [np.corrcoef(a, b)[0, 1] for a, b in zip(cyc, cyc[1:]) if a.std() > 0 and b.std() > 0]
    fire = AC.fireline.check(x, RATE, cyl, t, r)
    return {"pos": pos[ok], "len": ln[ok], "rpm": rpm[ok], "steady": float(ok.mean()),
            "likeness": float(np.mean(like)) if like else 0.0, "jump_db": float(np.percentile(np.abs(np.diff(db)), 90)),
            "wobble_db": float(slow.std()), "fire": fire["kind"], "clipped": float(np.mean(np.abs(x) > .985) * 100),
            "lo": float(np.percentile(rpm[ok], 3)), "hi": float(np.percentile(rpm[ok], 97))}


def rate(load: str, m: dict, seconds: float) -> float:
    """One number per part, higher is better. The range counts for a pull, not for idling."""
    s = m["likeness"] - .05 * m["jump_db"] - .5 * (1 - m["steady"])
    if load != "idle":
        s -= .03 * m["wobble_db"] if load == "accel" else 0
        s += .03 * min(m["hi"] / m["lo"], 6) + .02 * min(seconds, 6)
    if m["fire"] == "wrong":                 # at idle the firing line is often weak, so it says less there
        s -= .1 if load == "idle" else .3
    if m["clipped"] > MAX_CLIPPED:
        s -= .3
    return float(s)


def flat(t: np.ndarray, r: np.ndarray, lo: float, hi: float) -> list:
    """Starts of the pieces of IDLE_S seconds in which the engine speed hardly moves."""
    out, s = [], float(t[0])
    while s + IDLE_S <= t[-1]:
        q = r[(t >= s) & (t < s + IDLE_S)]
        if len(q) > 5 and lo < np.median(q) < hi and np.percentile(q, 95) / np.percentile(q, 5) < 1.09:
            out.append(s)
            s += IDLE_S
        else:
            s += .5
    return out


def parts(x: np.ndarray, cyl: int, engine: str = "petrol", rpm_max: float | None = None) -> dict:
    """{'accel': [part], 'decel': [...], 'idle': [...]}, best first. A part has start, end, x, score and what measure() gives."""
    from plugins import audio_core as AC
    AC.ensure()
    rt = AC.rpmtrack
    out = {"accel": [], "decel": [], "idle": []}
    try:
        c = rt.curve2(x, cyl, engine, rpm_max)
    except ValueError:
        return out
    t, r = np.asarray(c["times"], float), np.asarray(c["rpms"], float)
    if len(t) < 10:
        return out
    level = rt.level_at(x, t)
    reg = rt.detect_regions2(t, r, c.get("conf"), level, engine, max_list=12)
    todo = []
    for load, key in (("accel", "acc_all"), ("decel", "dec_all")):
        rows = [a for a in reg.get(key) or [] if a["end"] - a["start"] >= 1.0]
        todo += [(load, a["start"], a["end"]) for a in rows[:KEEP]]
    top = float(np.percentile(r, 98))
    limit = (400, min(1300 if engine != "diesel" else 1000, max(1000, top / 3)))
    loud = float(np.percentile(level, 90))
    quiet = [s for s in flat(t, r, *limit) if np.median(level[(t >= s) & (t < s + IDLE_S)]) > loud - 45]
    if len(quiet) > 2 * KEEP:                # spread over the recording: the start may be a cold start
        quiet = [quiet[i] for i in np.unique(np.linspace(0, len(quiet) - 1, 2 * KEEP).astype(int))]
    todo += [("idle", s, s + IDLE_S) for s in quiet]
    for load, s, e in todo:
        seg, w = x[int(s * RATE):int(e * RATE)], (t >= s) & (t <= e)
        m = measure(seg, cyl, engine, t[w] - s, r[w], load == "accel") if w.sum() >= 5 else None
        if m:
            out[load].append({"start": round(float(s), 2), "end": round(float(e), 2), "x": seg, "score": rate(load, m, e - s), **m})
    for rows in out.values():
        rows.sort(key=lambda p: -p["score"])
    return out


def apart(a: dict, b: dict) -> bool:
    return a["end"] <= b["start"] or b["end"] <= a["start"]


def complete(takes: dict) -> bool:
    """All loads are there, with enough idle: a single piece of 3 s has some 20 cycles, which repeat audibly."""
    idle = takes.get(("exhaust", "idle"), ())
    return all(takes.get(("exhaust", load)) for load in ("accel", "decel")) and len(idle) > 1 and sum(len(p["rpm"]) for p in idle) >= IDLE_CYCLES


def choose(records: list, wanted: str | None = None) -> dict:
    """{(part, load): [takes]} from [{'id', 'title', 'generation', 'weight', 'parts'}] (weight: 0..1, how well the title fits
    the car). wanted: the generation in the name of the car, when it has one. Empty when no recording has a usable pull."""
    def ranked(load, generation=None):
        rows = [{**p, "id": r["id"], "title": r.get("title", ""), "generation": r.get("generation"),
                 "score": p["score"] + .15 * (r.get("weight", 1) - 1)} for r in records for p in r["parts"][load]]
        for p in rows:
            if generation and p["generation"] and p["generation"] != generation:
                p["score"] -= OTHER_GENERATION
        return sorted((p for p in rows if p["score"] >= MIN_SCORE[load]), key=lambda p: -p["score"])

    def wide(rows):
        """Pulls that reach the upper part of what was found: a pull that stops halfway leaves the top without sound."""
        top = np.percentile([p["hi"] for p in rows], 90) if rows else 0
        return [p for p in rows if p["hi"] >= .85 * top] or rows

    def with_more(first, rows):
        """One more take of the same recording, when it reaches clearly higher or lower: only its cycles outside the range of
        the first. Where both had cycles, the synth would go back and forth between two takes with their own level."""
        for p in rows:
            if p["id"] == first["id"] and apart(p, first) and p["score"] > first["score"] - .25 and \
                    (p["hi"] > 1.05 * first["hi"] or p["lo"] < .85 * first["lo"]):
                new = (p["rpm"] > .99 * first["hi"]) | (p["rpm"] < 1.01 * first["lo"])
                if new.sum() >= MIN_CYCLES:
                    return [first, {**p, **{k: p[k][new] for k in ("pos", "len", "rpm")}}]
        return [first]

    accel = ranked("accel", wanted)
    if not accel:
        return {}
    first = wide(accel)[0]
    out = {("exhaust", "accel"): with_more(first, accel)}
    same_engine = wanted or first["generation"]
    accel = ranked("accel", same_engine)
    second = [p for p in wide(accel) if p["id"] != first["id"] and p["hi"] > 1.7 * p["lo"] and p["fire"] == "firing"
              and p["score"] > first["score"] - .2]
    if second:
        out["engine", "accel"] = second[:1]
    decel = ranked("decel", same_engine)
    if decel:
        best = wide(decel)[0]
        out["exhaust", "decel"] = with_more(best, decel)
    idle, idles = ranked("idle", same_engine), []
    for vid in {p["id"] for p in idle}:
        rows = [p for p in idle if p["id"] == vid]
        for a in rows:                       # one video can have the fast idle after a cold start and a slower one later on
            same = [p for p in rows if a["score"] >= p["score"] > a["score"] - .15
                    and abs(np.median(p["rpm"]) / np.median(a["rpm"]) - 1) < IDLE_RANGE][:IDLE_TAKES]
            count = sum(len(p["rpm"]) for p in same)
            idles.append((float(np.mean([p["score"] for p in same])) + .25 * min(count / 60, 1), float(np.median(a["rpm"])), same))
    if idles:
        # Just after a cold start an engine idles very evenly, but too fast. Much weaker recordings do not count as slowest:
        # their engine speed may have been read wrong.
        best = max(s for s, _rpm, _same in idles)
        warm = min(rpm for s, rpm, _same in idles if s > best - .25)
        out["exhaust", "idle"] = max(idles, key=lambda q: q[0] - WARM * max(0.0, np.log(q[1] / warm)))[2]
    return out
