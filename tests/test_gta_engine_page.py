"""Engine synth page (plugins/gta_engine.py): make a sound, listen, adjust, install with backup, on/off, restore.

Runs on the generated game share of test_gta.py, with a generated recording. No game and no internet.

    python tests/test_gta_engine_page.py"""
import io
import json
import os
import sys
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import test_gta as TG  # noqa: E402
from plugins import gta_audio as A  # noqa: E402
from plugins import gta_engine as E  # noqa: E402
from plugins import gta_engine_library as GL  # noqa: E402
from plugins import gta_engine_pack as EP  # noqa: E402
from plugins import gta_engine_pick as PK  # noqa: E402
from plugins import ue4pak  # noqa: E402
from test_gta_bankrec import engine_recording, wav_bytes  # noqa: E402
from test_gta_longsamples import make_wave, ogg  # noqa: E402

SFX = "Gameface/Content/SanAndreas/Audio/SFX/GENRL/"
SA = "GTA San Andreas - The Definitive Edition"


def make_share(tmp):
    """The share of test_gta.py with sounds in the free engine bank COUPE, and the skid sounds of the tyres."""
    share, tri = TG.make_share(tmp)
    base = tri / SA / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak"
    p = ue4pak.Pak(io.BytesIO(base.read_bytes()))
    files = {n: p.read(n) for n in p.entries}
    for bank in "PD":
        for i in (0, 1):
            files[f"{SFX}COUPE_{bank}/S_00{i}.uexp"] = TG.synth_uexp(18000, 1.0 + i, 120)
    for i in (24, 25):
        files[f"{SFX}VEHICLE_GEN/S_0{i}.uasset"], files[f"{SFX}VEHICLE_GEN/S_0{i}.uexp"] = make_wave(ogg(1.0, 11025), True)
    base.write_bytes(TG.zlib_pak_v3(files))
    return share, tri / SA


def wait(c):
    for _ in range(600):
        j = c.get("/api/gta/engine/sa/job").json()
        if j["state"] != "running":
            return j
        time.sleep(.1)
    raise AssertionError("job does not end")


def test_image_has_files():
    docker = (ROOT / "Dockerfile").read_text()
    for f in (E.DLL, E.SCRIPT_SRC, E.FLAMES_SRC, E.TYRES, E.DLL.with_name("pops.pcm")):
        assert f.is_file() and f"COPY {f.relative_to(ROOT).parent.as_posix()}/ " in docker, f
    print("OK   the image holds the DLL and the CLEO script")


def small_library():
    """A library in the shape of the real one, with two generated recordings: one that is not there, and three cars."""
    x = engine_recording()
    found = PK.choose([{"id": "11", "parts": PK.parts(x, 4)}])
    takes = [{"part": p, "load": q, "id": "11", "at": round(t["start"] * EP.RATE), "size": len(t["x"]), "pos": t["pos"].tolist(), "len": t["len"].tolist()}
             for (p, q), rows in found.items() for t in rows if q != "idle"]
    voice = {"bass": 3, "tame": 4, "idle": 800, "redline": 6000, "takes": takes}
    car = {"voice": "one", "guess": 40, "idle": 850, "red": 6200, "launch": 2100, "shift": .16, "gears": 5, "pitch": 1.05, "vol": -2, "low": 3, "dark": 5000, "deep": 2, "pops": .5}
    rec = {"title": "Test ride", "author": "somebody", "licence": "CC BY 4.0", "page": "https://freesound.org/s/11/", "url": GL.HOST + "11.ogg", "seconds": 20}
    return x, {"version": "test", "recordings": {"11": rec, "12": {**rec, "title": "Gone", "url": GL.HOST + "12.ogg"}},
               "voices": {"one": voice, "two": {**voice, "dull": 3000, "takes": [{**t, "id": "12"} for t in takes]}},
               "cars": {445: car, 411: {**car, "top": 68}, 420: car, 400: {**car, "voice": "two"}}}


def library(c, post, url, tmp, cleo, before, sa):
    """A sound for every car at once: made from the recordings, installed next to the own sounds, and left out where asked."""
    x, lib = small_library()
    real, there = (GL.load, GL.fetch), {"11"}

    def fetch(i, path):
        if i not in there:
            raise OSError("404")
        path.write_bytes(wav_bytes(x))
    GL.load, GL.fetch, sleep, E.time.sleep = lambda: lib, fetch, time.sleep, lambda s: None
    try:
        r = c.post(url + "/library/make")
        assert r.status_code == 200, r.text
        E.time.sleep = sleep
        j = wait(c)
        assert j["state"] == "done" and j["source"] == "library" and "still missing" in j["log"][-1]["en"], j
        got = c.get(url).json()["library"]
        assert got["on"] and (got["ready"], got["voices"], got["count"]) == (1, 2, 2), got                  # 445 has a sound of its own
        assert {q["model"]: (q["ready"], q["own"]) for q in got["cars"]} == {445: (True, True), 411: (True, False), 420: (True, False), 400: (False, False)}
        there.add("12")
        c.post(url + "/library/make")
        assert wait(c)["got"] == 2 and c.get(url).json()["library"]["count"] == 3                          # only what was missing
        layers, s = EP.read_pack((tmp / "data/gta/engine/voices/one.mle").read_bytes())
        assert {la["load"] for la in layers} == set(EP.LOADS) and s["idle_rpm"] == 800                       # an idle, though the recipe has none
        assert len(c.get(url + "/demo.wav", params={"model": 411}).content) > 1000000
        assert c.get(url + "/library/credits").json()[0]["credit"] == '"Test ride" by somebody, CC BY 4.0, https://freesound.org/s/11/, edited'

        assert c.post(url + "/library/set", json={"model": 420, "use": False}).json() == {"on": True, "skip": [420]}
        assert post("/install").json()["library"] == 2
        r = post("/install", dry_run=False)
        assert r.status_code == 200, r.text
        lines = (cleo / E.CARS_NAME).read_text().splitlines()[1:]
        assert [q.split()[:2] for q in lines] == [["400", "two"], ["411", "one"]] and "top=68 " in lines[1] and "pitch=1.05" in lines[1], lines
        assert sorted(p.name for p in (cleo / E.PACKS).iterdir()) == ["445.mle", "one.mle", "two.mle"]
        assert [q.split()[0] for q in (cleo / E.LIST_NAME).read_text().splitlines()[1:]] == ["400", "411", "445"]
        assert not c.get(url).json()["pending"]
        c.post(url + "/library/set", json={"model": 400, "use": False})
        assert c.get(url).json()["pending"]
        post("/settings", flames=False, real_pops=False)
        assert post("/install", dry_run=False).status_code == 200 and not (cleo / E.PACKS / "two.mle").exists()
        assert (cleo / E.INI_NAME).read_text().split()[-2:] == ["pops=0", "flames=0"]
        c.post(url + "/library/set", json={"on": False})
        assert post("/install").json()["library"] == 0 and c.get(url).json()["library"]["count"] == 0
        assert c.post(url + "/restore").json()["removed"] >= 9
        assert {p: p.read_bytes() for p in sa.rglob("*") if p.is_file()} == before
        assert not c.get(url).json()["pending"]
    finally:
        GL.load, GL.fetch = real
        E.time.sleep = sleep
    print("OK   a sound for every car: made, missing recordings later, installed, left out per car, restored")


def test_recipes():
    """The real recipes: only free licences, only Freesound, cycles inside their piece, values that the DLL accepts."""
    lib, data = GL.load(), E.S.load_data()
    assert len(lib["cars"]) == 154 and len(lib["voices"]) == 41
    for i, r in lib["recordings"].items():
        assert r["licence"] in ("CC0", "CC BY 3.0", "CC BY 4.0") and r["url"].startswith(GL.HOST) and r["url"].endswith(".ogg"), r
        assert r["page"].startswith("https://freesound.org/people/") and r["title"] and r["author"] and r["seconds"] < GL.SECONDS, r
    assert {i for v in lib["voices"] for i in GL.recordings_of(v)} == set(lib["recordings"])
    for v in lib["voices"].values():
        assert "accel" in {t["load"] for t in v["takes"]} and v["redline"] > 2 * v["idle"]
        for t in v["takes"]:
            pos, ln = np.array(t["pos"]), np.array(t["len"])
            assert len(pos) == len(ln) >= 3 and pos.min() >= 0 and (pos + ln).max() <= t["size"] + 1 and ln.min() > 200
            assert 0 <= t["at"] and t["at"] + t["size"] <= (lib["recordings"][t["id"]]["seconds"] + 1) * EP.RATE
    assert {c["voice"] for c in lib["cars"].values()} == set(lib["voices"])
    for m, q in lib["cars"].items():
        assert m in data["models"] and q["gears"] in (1, *E.GEARS) and .5 <= q.get("pitch", 1) <= 2 and 300 <= q["idle"] < q["launch"] < q["red"] <= 20000 and q["red"] >= 2 * q["idle"], (m, q)
        assert set(q) <= {"voice", "guess", *GL.KEYS} and 0 <= q["pops"] <= 2 and all(-60 <= q.get(k, 0) <= 24 for k in ("deep", "low", "vol", "decel", "quiet", "engine")), (m, q)
    print("OK   recipes: licences, places of the cycles and settings of 154 cars")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtaengine_"))
    share, sa = make_share(tmp)
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/engine/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    win = sa / "Gameface/Binaries/Win64"
    cleo, mods = win / "CLEO", sa / "Gameface/Content/Paks/~mods"
    before = {p: p.read_bytes() for p in sa.rglob("*") if p.is_file()}

    ov = c.get(url).json()
    assert ov["cars"] == [] and not ov["mod"]["installed"] and not ov["pending"], ov
    assert {"model": 445, "name": "admiral", "label": "Admiral"} in ov["models"], ov["models"][:3]
    assert post("/make", model=449, name="A tram", cylinders=4).status_code == 404      # no engine sound
    assert post("/make", model=445, name="", cylinders=4).status_code == 400
    assert post("/make", model=445, source="recording", cylinders=4).status_code == 400
    assert post("/install").status_code == 409                                          # nothing made yet
    assert c.get(url + "/demo.wav", params={"model": 445}).status_code == 404

    # from an own recording
    rid = c.post("/api/gta/bankrec/upload", files={"file": ("ride.wav", wav_bytes(engine_recording()))}).json()["id"]
    r = post("/make", model=445, source="recording", id=rid, name="Test car", cylinders=4, gears=6)
    assert r.status_code == 200, r.text
    j = wait(c)
    assert j["state"] == "done" and len(j["log"]) >= 3, j
    car = c.get(url).json()["cars"][0]
    assert car["sound"] == "Test car" and car["source"] == "recording" and car["gears"] == 6 and not car["in_game"], car
    assert 600 < car["idle_rpm"] < 1200 and 5000 < car["redline"] < 7500, car
    layers, _s = EP.read_pack((tmp / "data/gta/engine/445.mle").read_bytes())
    assert {(la["part"], la["load"]) for la in layers} == {("exhaust", x) for x in EP.LOADS}, layers
    idle = next(la["rpm"] for la in layers if la["load"] == "idle")
    assert np.abs(idle / car["idle_rpm"] - 1).max() < .02, (idle, car["idle_rpm"])        # every cycle can play

    # from YouTube: only the search and the download are replaced, they have their own test in test_gta_bankrec.py
    rng = np.random.default_rng(5)
    good = engine_recording(3)
    rec = {"good": good, "noisy": good + .5 * good.std() * rng.standard_normal(len(good)).astype(np.float32)}
    fetched = []

    def videos(j, step, count, shortest):
        step("zoekt", "searching")
        return [{"id": k, "title": f"Test {k}", "generation": None, "total": 8} for k in ("noisy", "gone", "good")]

    def fetch(r, step):
        fetched.append(r["id"])
        if r["id"] not in rec:
            return None
        p = tmp / f"{r['id']}.wav"
        p.write_bytes(wav_bytes(rec[r["id"]]))
        return {"path": str(p), "title": r["title"]}
    br = modlab.C.gta_bankrec
    real, br.youtube_videos, br.youtube_fetch = (br.youtube_videos, br.youtube_fetch), videos, fetch
    try:
        assert post("/make", model=411, name="Test supercar", cylinders=4).status_code == 200
        j = wait(c)
    finally:
        br.youtube_videos, br.youtube_fetch = real
    assert j["state"] == "done" and fetched == ["noisy", "gone", "good"], (j, fetched)
    assert {p["source"] for p in j["roles"] if p["load"] == "accel" and p["part"] == "exhaust"} == {"Test good"}, j["roles"]
    assert {"id": "good", "title": "Test good"} in next(x for x in c.get(url).json()["cars"] if x["model"] == 411)["videos"]
    assert j["state"] == "done", j
    assert {la["load"] for la in EP.read_pack((tmp / "data/gta/engine/411.mle").read_bytes())[0]} == set(EP.LOADS)
    print("OK   sound from an own recording and from YouTube")

    w = wave.open(io.BytesIO(c.get(url + "/demo.wav", params={"model": 445}).content))
    y = np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
    assert w.getframerate() == EP.RATE and 18 < len(y) / EP.RATE < 30 and .7 < np.abs(y).max() < .85
    sec = [y[i:i + EP.RATE].std() for i in range(0, len(y) - EP.RATE, EP.RATE)]
    assert min(sec) > .01, sec                                                                      # no silent gap
    r = post("/settings", model=445, top_speed=50, gears=5, volume_db=-3)
    assert r.status_code == 200 and r.json()["top_speed"] == 50 and r.json()["gears"] == 5, r.text
    assert post("/settings", model=445, idle_rpm=5000).status_code == 400
    assert post("/settings", model=445, idle_rpm=2000, redline=2600).status_code == 400
    assert post("/settings", volume=90, traffic=50).json() == {"volume": 90, "traffic": 50, "real_pops": True, "flames": True}
    layers, s = EP.read_pack((tmp / "data/gta/engine/445.mle").read_bytes())
    for n in E.GEARS:                           # flat out the engine stays clear of its highest speed, but the last gear is used
        s = E.settings_for(layers, 50, n)
        assert .65 < 50 / (s["wheel_top"] * s["ratios"][-1]) < .8 and .97 * s["wheel_top"] * s["ratios"][-2] < 50, s
    print("OK   preview and settings")

    plan = post("/install").json()
    assert plan["dry_run"] and plan["cars"] == [411, 445] and not plan["cleo"] and not cleo.exists(), plan
    r = post("/install", dry_run=False)
    assert r.status_code == 200, r.text
    assert (cleo / E.SCRIPT_NAME).read_bytes() == E.SCRIPT_SRC.read_bytes() and (cleo / E.DLL_NAME).read_bytes() == E.DLL.read_bytes()
    assert "445 43 42 87 86" in (cleo / E.LIST_NAME).read_text().splitlines()
    assert (cleo / E.INI_NAME).read_text().split() == ["[engine]", "volume=90", "traffic=50", "pops=1", "flames=1"]
    assert (cleo / E.FLAMES_NAME).read_bytes() == E.FLAMES_SRC.read_bytes() and len((cleo / E.CARS_NAME).read_text().splitlines()) == 1
    assert (cleo / E.PACKS / "445.mle").read_bytes() == (tmp / "data/gta/engine/445.mle").read_bytes()
    p = ue4pak.Pak(io.BytesIO((mods / E.PAK_NAME).read_bytes()))
    assert len(p.entries) == 8
    for i in (24, 25):                          # the tyres: a longer, softer loop that ends where it starts
        ua, raw = (p.read(f"{SFX}VEHICLE_GEN/S_0{i}{ext}") for ext in (".uasset", ".uexp"))
        snd = A.parse_wave(raw)
        x = A.decode(raw[snd["start"]:snd["start"] + snd["size"]], snd["rate"])[:, 0]
        assert A.is_looping(ua, raw) and abs(snd["duration"] - 4) < .01 and .001 < x.std() < .15
        assert abs(x[0] - x[-1]) < 4 * np.abs(np.diff(x)).max()
    for n in p.entries:
        if "/vehicle_gen/" in n.lower():
            continue
        raw = p.read(n)
        snd = A.parse_wave(raw)
        x = A.decode(raw[snd["start"]:snd["start"] + snd["size"]], snd["rate"], snd["channels"])
        assert len(x) and np.abs(x).max() < 1e-3, n
    ov = c.get(url).json()
    assert ov["mod"] == {"installed": True, "enabled": True} and all(x["in_game"] for x in ov["cars"]) and not ov["pending"], ov
    # the silent bank is no longer offered as an own slot
    assert c.post("/api/gta/audioslots/sa/assign", json={"model": 445}).status_code == 409

    post("/settings", model=445, volume_db=0)
    assert c.get(url).json()["pending"]
    post("/remove", model=411)
    assert post("/install").json()["drop"] == [411]
    assert post("/toggle", enabled=False).json() == {"installed": True, "enabled": False}
    assert not (cleo / E.SCRIPT_NAME).exists() and (cleo / (E.SCRIPT_NAME + ".off")).is_file()
    assert post("/install", dry_run=False).status_code == 200                                       # installing switches on again
    assert (cleo / E.SCRIPT_NAME).is_file() and not (cleo / (E.SCRIPT_NAME + ".off")).exists() and not (cleo / E.PACKS / "411.mle").exists()
    print("OK   install with backup, silent bank, changes, on and off")

    r = c.post(url + "/restore").json()
    assert r["removed"] >= 6 and (share / "Games/ModLab-backups/gta-trilogy" / r["backup"] / "manifest.json").is_file(), r
    assert {p: p.read_bytes() for p in sa.rglob("*") if p.is_file()} == before                      # the game is as it was
    ov = c.get(url).json()
    assert not ov["mod"]["installed"] and len(ov["cars"]) == 1 and not ov["pending"], ov
    assert c.post(url + "/restore").json()["removed"] == 0
    print("OK   restore: the game is as before, the sounds stay in ModLab")

    library(c, post, url, tmp, cleo, before, sa)

    # a write that fails halfway puts everything back
    real_open = E.G.open_write

    def broken(f, rel):
        if rel.endswith(E.LIST_NAME):
            raise OSError("disk full")
        return real_open(f, rel)
    E.G.open_write = broken
    try:
        assert TestClient(modlab.app, raise_server_exceptions=False).post(url + "/install", json={"dry_run": False}).status_code >= 500
    finally:
        E.G.open_write = real_open
    assert {p: p.read_bytes() for p in sa.rglob("*") if p.is_file()} == before
    print("OK   failed install is undone")

    # packs that are only in the game are taken over once
    (cleo / E.PACKS).mkdir(parents=True, exist_ok=True)
    (cleo / E.PACKS / "562.mle").write_bytes((tmp / "data/gta/engine/445.mle").read_bytes())
    (cleo / E.PACKS / "400.mle").write_bytes(b"MLES damaged")
    (cleo / E.SCRIPT_NAME).write_bytes(b"// older version")
    ov = c.get(url).json()
    assert [x["model"] for x in ov["cars"]] == [445, 562] and ov["cars"][1]["source"] == "game" and ov["cars"][1]["in_game"] and ov["pending"], ov
    post("/remove", model=562)
    assert [x["model"] for x in c.get(url).json()["cars"]] == [445]
    print("OK   packs from the game are taken over, a damaged one is left out")
    assert json.loads((tmp / "data/gta/engine/settings.json").read_text())["slot"] == "COUPE"


if __name__ == "__main__":
    test_image_has_files()
    test_recipes()
    test_app()
    print("all OK")
