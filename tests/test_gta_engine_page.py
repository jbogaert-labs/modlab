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
from plugins import gta_engine_old as OLD  # noqa: E402
from plugins import gta_engine_pack as EP  # noqa: E402
from plugins import ue4pak  # noqa: E402
from test_gta_bankrec import engine_recording, wav_bytes  # noqa: E402
from test_gta_longsamples import make_wave, ogg  # noqa: E402

SFX = "Gameface/Content/SanAndreas/Audio/SFX/GENRL/"
SA = "GTA San Andreas - The Definitive Edition"
VC = "GTA Vice City - The Definitive Edition"

SKID = OLD.SKID["vc"]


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
    ua, u = make_wave(ogg(1.2, 12000), True)
    ide = b"cars\n175, admiral, admiral, car, SENTINEL, VICE, normal, 10, 7, 0, 164, 0.62\n160, predator, predator, boat, PREDATOR, V, ignore, 10, 0, 0\nend\n"
    (tri / VC / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak").write_bytes(TG.zlib_pak_v3({
        SKID[:-5] + ".uasset": ua, SKID: u, "Gameface/Content/OriginalData/ViceCity/data/default.ide": ide}))
    return share, tri / SA


def wait(c):
    for _ in range(600):
        j = c.get("/api/gta/engine/sa/job").json()
        if j["state"] != "running":
            return j
        time.sleep(.1)
    raise AssertionError("job does not end")


def vice_city(c, tmp, game):
    """The sound of a car of San Andreas in Vice City: nothing of it ends up in San Andreas."""
    url = "/api/gta/engine/vc"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    before = {p: p.read_bytes() for p in game.rglob("*") if p.is_file()}
    ov = c.get(url).json()
    assert ov["game"] == "GTA Vice City" and ov["cars"] == [] and [m["model"] for m in ov["models"]] == [175], ov       # no boat
    assert {"game": "sa", "game_name": "GTA San Andreas", "model": 445, "label": "Admiral", "sound": "Test car"} in ov["library"], ov["library"]
    assert post("/copy", model=160, from_game="sa", from_model=445).status_code == 404
    assert post("/copy", model=175, from_game="sa", from_model=446).status_code == 404
    assert post("/copy", model=175, from_game="sa", from_model="../445").status_code == 404
    assert post("/copy", model=175, from_game="fh6", from_model=445).status_code == 400
    assert post("/copy", model=175, from_game="sa", from_model=445).json() == {"model": 175}
    assert post("/copy", model=175, from_game="vc", from_model=175).status_code == 400
    a, b = (EP.read_pack((tmp / "data/gta/engine" / p).read_bytes()) for p in ("445.mle", "vc/175.mle"))
    assert len(a[0]) == len(b[0]) and b[1]["top_speed"] == 45 and a[1]["ratios"] == b[1]["ratios"]
    r = post("/install", dry_run=False)
    assert r.status_code == 200 and r.json()["cars"] == [175], r.text
    cleo = game / "Gameface/Binaries/Win64/CLEO"
    assert "175 284 19 272 7" in (cleo / E.LIST_NAME).read_text().splitlines() and (cleo / E.PACKS / "175.mle").is_file()
    p = ue4pak.Pak(io.BytesIO((game / "Gameface/Content/Paks/~mods" / E.OLD_PAK_NAME).read_bytes()))
    assert sorted(n.lower() for n in p.entries) == sorted((SKID.lower(), SKID.lower()[:-5] + ".uasset"))
    snd = A.parse_wave(p.read(next(n for n in p.entries if n.lower().endswith(".uexp"))))
    assert abs(snd["duration"] - 4) < .01
    ov = c.get(url).json()
    assert ov["cars"][0]["in_game"] and ov["cars"][0]["sound"] == "Test car" and not ov["pending"], ov
    assert c.post(url + "/restore").json()["removed"] == 6
    assert {p: p.read_bytes() for p in game.rglob("*") if p.is_file()} == before
    post("/remove", model=175)
    for k, rows in (("gta3", 51), ("vc", 82)):
        assert len(OLD.models(k)) == rows and OLD.SILENT[k] not in OLD.models(k).values()
    print("OK   Vice City: a sound of San Andreas for another car, its silent engine, tyres, and everything removed again")


def test_image_has_files():
    docker = (ROOT / "Dockerfile").read_text()
    for f in (E.DLL, E.SCRIPT_SRC, E.TYRES):
        assert f.is_file() and f"COPY {f.relative_to(ROOT).parent.as_posix()}/ " in docker, f
    print("OK   the image holds the DLL and the CLEO script")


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
    assert post("/settings", volume=90, traffic=50).json() == {"volume": 90, "traffic": 50}
    layers, s = EP.read_pack((tmp / "data/gta/engine/445.mle").read_bytes())
    for n in E.GEARS:                           # flat out the engine stays clear of its highest speed, but the last gear is used
        s = E.settings_for(layers, 50, n)
        assert .65 < 50 / (s["wheel_top"] * s["ratios"][-1]) < .8 and .97 * s["wheel_top"] * s["ratios"][-2] < 50, s
    print("OK   preview and settings")

    vice_city(c, tmp, share.parent / "share/Games/GTA - The Trilogy - DE" / VC)
    plan = post("/install").json()
    assert plan["dry_run"] and plan["cars"] == [411, 445] and not plan["cleo"] and not cleo.exists(), plan
    r = post("/install", dry_run=False)
    assert r.status_code == 200, r.text
    assert (cleo / E.SCRIPT_NAME).read_bytes() == E.SCRIPT_SRC.read_bytes() and (cleo / E.DLL_NAME).read_bytes() == E.DLL.read_bytes()
    assert "445 43 42 87 86" in (cleo / E.LIST_NAME).read_text().splitlines()
    assert (cleo / E.INI_NAME).read_text().split() == ["[engine]", "volume=90", "traffic=50"]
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
    test_app()
    print("all OK")
