"""Ready recipes for the engine sound of every car in San Andreas DE (used by plugins.gta_engine).

gta_engine_library.json holds no sound. It says which free recordings on Freesound (CC0 and CC BY) make up a voice, where each
engine cycle starts and how long it is, and which voice, engine speeds, gears, pitch and level a car has. ModLab downloads the
recordings to the user's own server (the public preview of each sound, no account needed), cuts and shapes them as
plugins.gta_engine_pack does for an own recording, and keeps only the finished packs.

    recordings  {id: {title, author, licence, page, url, seconds}}
    voices      {name: {bass, tame, dull, idle, redline, takes: [{part, load, id, at, size, pos, len}]}}
                at and size in samples at 48 kHz from the start of the recording; pos and len of the cycles inside that piece
    cars        {model: {voice, guess, idle, red, launch, shift, gears, pitch, ...}}: a line of modlab-engine-cars.txt; guess is a
                top speed in m/s for when that of the user's game is not known, top a fixed one
"""
from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import requests
from scipy import signal

from plugins import gta_engine_pack as EP

FILE = Path(__file__).with_name("gta_engine_library.json")
HOST = "https://cdn.freesound.org/"
MAX_DOWNLOAD = 16 << 20
SECONDS = 420                        # at most, of one recording
KEYS = ("idle", "red", "launch", "shift", "top", "gears", "pitch", "dark", "deep", "low", "vol", "pops", "decel", "quiet", "engine")


@lru_cache(1)
def load() -> dict:
    d = json.loads(FILE.read_text())
    d["cars"] = {int(m): c for m, c in d["cars"].items()}
    d["version"] = hashlib.sha256(FILE.read_bytes()).hexdigest()[:12]
    return d


def recordings_of(voice: str) -> list:
    return sorted({t["id"] for t in load()["voices"][voice]["takes"]}, key=int)


def credit(i: str) -> str:
    """The line that a CC BY recording asks for."""
    r = load()["recordings"][i]
    return f'"{r["title"]}" by {r["author"]}, {r["licence"]}, {r["page"]}, edited'


def fetch(i: str, path: Path) -> None:
    """Downloads one recording. Only from the preview server of Freesound, whatever the recipe says."""
    url = load()["recordings"][i]["url"]
    if not url.startswith(HOST):
        raise ValueError(f"recording {i} is not on Freesound")
    b = bytearray()
    with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "ModLab"}) as r:
        r.raise_for_status()
        for part in r.iter_content(1 << 16):
            b += part
            if len(b) > MAX_DOWNLOAD:
                raise ValueError(f"recording {i} is larger than expected")
    path.write_bytes(b)


def idle_from_decel(layers: list) -> list:
    """Some recordings never idle, and then the engine would be silent at a standstill: the slowest run of cycles off throttle
    stands in."""
    if any(la["load"] == "idle" for la in layers):
        return layers
    d = next(la for la in layers if la["load"] == "decel")
    n = len(d["rpm"])
    k = max(8, n // 3)
    i = min(range(n - k + 1), key=lambda i: d["rpm"][i:i + k].mean())
    q = slice(i, i + k)
    a, e = int(d["pos"][q].min()), int((d["pos"][q] + d["len"][q]).max())
    return layers + [{**d, "load": "idle", "x": d["x"][a:min(len(d["x"]), e + 4800)].copy(), "pos": d["pos"][q] - a,
                      "len": d["len"][q].copy(), "rpm": d["rpm"][q].copy()}]


def build(voice: str, samples) -> bytes:
    """The pack of one voice. samples(id) returns a recording as mono float32 at 48 kHz."""
    from plugins import gta_bankrec as BR
    from plugins import gta_engine as GE
    v = load()["voices"][voice]
    takes = {}
    for t in v["takes"]:
        x = samples(t["id"])
        piece = x[t["at"]:t["at"] + t["size"]]
        if len(piece) < t["size"]:
            raise EP.PackError(f"recording {t['id']} on Freesound is shorter than it was")
        ln = np.asarray(t["len"], float)
        takes.setdefault((t["part"], t["load"]), []).append({"x": piece, "pos": np.asarray(t["pos"], float), "len": ln, "rpm": 120 * EP.RATE / ln})

    def tone(x, rate):
        x = BR.tone(x, rate, v["bass"], v["tame"])
        return signal.sosfiltfilt(signal.butter(1, v["dull"], fs=rate, output="sos"), x).astype(np.float32) if v.get("dull") else x
    layers = EP.from_takes(takes, tone)
    s = GE.settings_for(layers, 50, 5, v["redline"])
    s["idle_rpm"] = v["idle"]
    s["launch_rpm"] = round(v["idle"] + .25 * (v["redline"] - v["idle"]))
    return EP.write_pack(EP.spread_idle(idle_from_decel(layers), v["idle"]), s)


def cars_text(cars: dict) -> str:
    """Content of modlab-engine-cars.txt: {model: settings with top}."""
    return "# ModLab engine sound: model voice settings\n" + "".join(
        f"{m} {c['voice']} {' '.join(f'{k}={c[k]:g}' for k in KEYS if k in c)}\n" for m, c in sorted(cars.items()))


def demo_of(layers: list, c: dict) -> tuple:
    """(layers, settings) of one car for plugins.gta_engine_pack.demo: the voice with the speeds, pitch and tone of that car."""
    def colour(x):
        x = x.astype(np.float64)
        if c.get("dark"):
            x = signal.sosfilt(signal.butter(2, c["dark"], fs=EP.RATE, output="sos"), x)
        if c.get("deep"):
            x = x + (10 ** (c["deep"] / 20) - 1) * signal.sosfilt(signal.butter(1, 160, fs=EP.RATE, output="sos"), x)
        return x.astype(np.float32)
    out = [{**la, "x": colour(la["x"]), "rpm": la["rpm"] * c.get("pitch", 1)} for la in layers]
    return out, {**EP.DEFAULTS, "idle_rpm": c["idle"], "redline": c["red"], "decel_db": c.get("decel", -6), "idle_db": c.get("quiet", -6), "low": c.get("low", 0)}
