"""GTA Bank uit opname: een opname (of automatisch gezochte video's) -> motorcycli -> alle samples van een bank.

Zonder game en zonder internet: een nagemaakte GTA Geluid-API (twee banken, _P en _D) en nagemaakte YouTube-/score-
endpoints met een zelfgemaakte motoropname (stationair, optrekken, gas los)."""
import io
import os
import sys
import tempfile
import time
import types
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SR = 48000


def engine_recording(seed=0):
    """4-cilinder: 3 s stationair (850 rpm), 5 s optrekken tot 6500, 3 s gas los."""
    def part(curve, dur):
        t = np.arange(int(dur * SR)) / SR
        ph = np.cumsum(curve(t) / 120.0) / SR
        y = sum(np.sin(2 * np.pi * h * ph + h) / (1 + abs(h - 4)) ** 0.7 for h in range(1, 16))
        return y
    x = np.concatenate([part(lambda t: 850 + 0 * t, 3), part(lambda t: 900 + 5600 * t / 5, 5),
                        part(lambda t: 6500 - 5000 * t / 3, 3)])
    x = x + 0.05 * np.random.default_rng(seed).standard_normal(len(x))
    return (x / np.abs(x).max() * 0.6).astype(np.float32)


def wav_bytes(x):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def tone(f0, dur, rate=22050, ramp=False):
    t = np.arange(int(dur * rate)) / rate
    f = f0 * (1 + t / dur) if ramp else np.full_like(t, f0)
    y = sum(np.sin(2 * np.pi * h * np.cumsum(f) / rate) / h for h in range(1, 6))
    return (y / np.abs(y).max() * 0.5).astype(np.float32)[:, None]


def make_app(tmp):
    from fastapi import FastAPI, HTTPException
    from plugins import gta_bankrec as R
    sounds = {}
    for bank in ("GENRL/TEST_P", "GENRL/TEST_D"):
        for name, x in (("S_000", tone(40, 1.0)), ("S_001", tone(40, 1.5, ramp=True)), ("S_002", tone(14, 1.0))):
            sounds[f"{bank}/{name}"] = {"path": f"{bank}/{name}", "group": bank, "name": name, "readable": True, "x": x}
    sounds["GENRL/TEST_P/S_003"] = {"path": "GENRL/TEST_P/S_003", "group": "GENRL/TEST_P", "name": "S_003", "readable": True,
                                    "silent": True}
    replaced = {}

    def replace_samples(k, path, x, source, extra=None):
        assert np.isfinite(x).all() and len(x) > 0
        replaced[path] = {"source": source, "extra": extra, "n": len(x)}
        return {"bytes": 1000, "max": 2000, "quality": 4}

    def original_audio(k, path):
        if sounds[path].get("silent"):          # like S_001 next to S_001_Loop in the game: an asset without Ogg data
            raise HTTPException(409, "geen Ogg-data gevonden in dit geluid")
        return sounds[path]["x"], 22050, 1
    audio = types.SimpleNamespace(
        bank_sounds=lambda k, bank: [{x: v for x, v in s.items() if x != "x"} for s in sounds.values()
                                     if s["group"] == bank],
        original_audio=original_audio,
        replace_samples=replace_samples)
    app = FastAPI()
    rec = tmp / "yt.wav"
    rec.write_bytes(wav_bytes(engine_recording(1)))
    searched = []

    @app.get("/api/youtube/search")
    def yt_search(q: str, n: int = 10):
        searched.append(q)
        return {"results": [
            {"id": "aaaaaaaaaaa", "title": "Mercedes-Benz E350 W213 stock exhaust sound acceleration", "channel": "x",
             "dur": 300},
            {"id": "bbbbbbbbbbb", "title": "BMW M5 exhaust sound", "channel": "y", "dur": 300},
            {"id": "ccccccccccc", "title": "Mercedes E350 W213 short", "channel": "z", "dur": 20}]}

    fetched = []

    @app.post("/api/youtube/fetch")
    def yt_fetch(body: dict):
        fetched.append(body["id"])
        if body["id"] != "aaaaaaaaaaa":
            raise HTTPException(502, "niet gevonden")
        return {"path": str(rec), "title": "Mercedes-Benz E350 W213 stock exhaust sound acceleration"}

    @app.post("/api/recsearch/score")
    def score(body: dict):
        x = R.decode48(body["path"])
        reg = R.find_regions(x, int(body["cyl"]), body["engine"])
        roles = {"Idle": dict(reg["idle"], score=80), "Acc": dict(reg["accel"], score=90),
                 "Dec": dict(reg["decel"], score=70)}
        return {"roles": roles, "summary": "ok"}

    C = types.SimpleNamespace(DATA=tmp / "data", gta_audio=audio)
    R.register(app, C)
    return app, replaced, searched, fetched


def test_recording_to_bank():
    from fastapi.testclient import TestClient
    tmp = Path(tempfile.mkdtemp(prefix="modlab_bankrec_"))
    app, replaced, _s, _f = make_app(tmp)
    c = TestClient(app)
    r = c.post("/api/gta/bankrec/upload", files={"file": ("e350.wav", wav_bytes(engine_recording()), "audio/wav")})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert abs(r.json()["seconds"] - 11.0) < 0.1
    a = c.post("/api/gta/bankrec/analyse", json={"id": rid, "cylinders": 4}).json()
    assert a["idle"] and abs(a["idle"]["rpm"] - 850) < 60, a["idle"]
    assert a["accel"]["rpm_end"] > 5000 and a["decel"]["rpm_end"] < 2500, (a["accel"], a["decel"])
    body = {"id": rid, "bank": "GENRL/TEST_P", "cylinders": 4, "engine": "petrol"}
    p = c.post("/api/gta/bankrec/sa/preview", json=body)
    assert p.status_code == 200, p.text
    p = p.json()
    assert all(p["regions"][k]["status"] == "ok" for k in ("idle", "accel", "decel")), p["regions"]
    assert p["replaced"] == 3 and not replaced, "bekijken mag niets vervangen"
    kinds = {s["name"]: s["kind"] for s in p["sounds"] if s["status"] == "ok"}
    assert kinds == {"S_000": "steady", "S_001": "ramp", "S_002": "steady"}, kinds
    skipped = [s for s in p["sounds"] if s["status"] == "skipped"]
    assert [s["name"] for s in skipped] == ["S_003"] and "Ogg" in skipped[0]["reason"], skipped
    # te weinig cilinders/ongeldige invoer: nette fout
    assert c.post("/api/gta/bankrec/sa/preview", json=dict(body, cylinders=0)).status_code == 400
    assert c.post("/api/gta/bankrec/sa/preview", json=dict(body, id="../../etc")).status_code == 404
    ap = c.post("/api/gta/bankrec/sa/apply", json=dict(body, both=True)).json()
    assert ap["replaced"] == 3 and set(replaced) == {f"GENRL/TEST_P/{n}" for n in ("S_000", "S_001", "S_002")}
    assert next(iter(replaced.values()))["source"] == "Opname: e350.wav"
    print("OK   opname -> hele bank: stukken herkend, bekijken verandert niets, toepassen vervangt alle samples")


def test_auto():
    from fastapi.testclient import TestClient
    from plugins import gta_bankrec as R
    assert R.sibling("GENRL/PORSCHE_P") == "GENRL/PORSCHE_D" and R.sibling("GENRL/PORSCHE_D") == "GENRL/PORSCHE_P"
    assert R.sibling("Car/Rev_1") is None
    tmp = Path(tempfile.mkdtemp(prefix="modlab_bankrec_auto_"))
    app, replaced, searched, fetched = make_app(tmp)
    c = TestClient(app)
    assert c.post("/api/gta/bankrec/sa/auto", json={"bank": "GENRL/TEST_P", "cylinders": 4, "name": ""}).status_code == 400
    r = c.post("/api/gta/bankrec/sa/auto", json={"bank": "GENRL/TEST_P", "cylinders": 4,
                                                 "name": "Mercedes-Benz E350 W213 2017"})
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    for _ in range(600):
        j = c.get(f"/api/gta/bankrec/auto/{jid}").json()
        if j["state"] != "running":
            break
        time.sleep(0.2)
    assert j["state"] == "done", j
    assert searched and "aaaaaaaaaaa" in fetched and "ccccccccccc" not in fetched, (searched, fetched)
    assert "bbbbbbbbbbb" not in fetched, "een ander merk mag niet gekozen worden"
    assert j["replaced"] == 6 and len(replaced) == 6, j["sounds"]   # _P en _D
    assert all(v["source"] == "Auto: Mercedes-Benz E350 W213 2017" for v in replaced.values())
    print("OK   automatisch: zoeken, juiste video, knipsels, _P en _D gevuld")


if __name__ == "__main__":
    test_recording_to_bank()
    test_auto()
    print("alles OK")
