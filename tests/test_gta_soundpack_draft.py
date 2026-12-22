"""GTA sound pack, part 2: a pack as a draft (plugins/gta_soundpack_draft.py).

    python tests/test_gta_soundpack_draft.py

A weapon group and two engine banks go into a draft, are applied, installed and read back from the generated pak, while an
existing replacement stays the same. All sound is generated here; the video search is a local stand-in."""
import io
import json
import os
import sys
import tempfile
import threading
import time
import wave as W
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import test_gta_soundpack as P1  # noqa: E402
from plugins import gta_audio as A  # noqa: E402
from plugins import gta_soundpack_draft as D  # noqa: E402
from plugins import ue4pak  # noqa: E402

SFX, R = P1.SFX, D.RATE
WEAPONS = SFX + "GENRL/WEAPONS/"
URL = "/api/gta/soundpack/sa/packs"


def wav(x, rate=R):
    x = np.asarray(x, np.float32)
    x = x[:, None] if x.ndim == 1 else x
    buf = io.BytesIO()
    with W.open(buf, "wb") as w:
        w.setnchannels(x.shape[1]), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def shot(quiet=0.3, seconds=0.5, level=0.8, seed=1):
    """Silence, then a sharp attack that dies out."""
    rng = np.random.default_rng(seed)
    n = int(seconds * R)
    return np.concatenate([np.zeros(int(quiet * R)), rng.standard_normal(n).clip(-3, 3) / 3 * np.exp(-np.arange(n) / R * 14) * level])


def extra_files():
    """The base pak with a weapon bank of the original size, so that its sounds have names, and a COUPE bank."""
    files = P1.base_files()
    late = np.concatenate([np.zeros(int(0.05 * 22050)), 0.2 * np.sin(np.arange(4410) / 5) * np.exp(-np.arange(4410) / 1500)])
    from test_gta_longsamples import make_cue, make_wave
    plain = make_wave(A.encode_fit(late.astype(np.float32)[:, None], 22050, 1 << 20)[0], False)
    louder = make_wave(A.encode_fit((late * 2).astype(np.float32)[:, None], 22050, 1 << 20)[0], False)
    loop = P1.wave(seconds=0.6, loop=True)
    for i in range(89):
        ua, ue = loop if i == 10 else louder if i == 1 else plain        # 10 = 'gas loop', 0 and 1 = '9mm1shot l' and 'r'
        files[f"{WEAPONS}S_{i:03d}.uasset"], files[f"{WEAPONS}S_{i:03d}.uexp"] = ua, ue
    cue = make_cue([("S_001_Start", 13230, 44100), ("S_001_Loop", 14400, 18000)])
    for bank in ("MERC_P", "MERC_D", "ATV_P"):
        files[f"{SFX}GENRL/{bank}/S_001.uasset"], files[f"{SFX}GENRL/{bank}/S_001.uexp"] = cue
    for path in [x for x in files if "/GENRL/MERC_" in x]:
        files[path.replace("/MERC_", "/PORSCHE_")] = files[path]
    return files


def finish(c, pid, timeout=240):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(f"{URL}/{pid}/job").json()["job"]
        if j["state"] != "running":
            return j
        time.sleep(0.05)
    raise AssertionError("job does not finish")


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def pcm(ogg, channels=1):
    return A.decode(ogg, R, channels)


def test_dsp():
    x = np.stack([shot(), shot(seed=2) * 0.4], 1).astype(np.float32)
    assert abs(D.onset(x) - 0.3 * R) < 20
    y = D.one_shot(x, 0.05)
    assert abs(D.attack(y) - 0.05 * R) < 20, "the attack is where the original has it"
    assert np.max(np.abs(y[-1])) < 1e-6 and len(y) < 0.56 * R
    assert np.array_equal(D.one_shot(x, 0.0)[:2000], x[D.attack(x):][:2000]), "the attack itself is untouched"
    assert len(D.one_shot(x[D.onset(x):][:500], 0)) >= D.MIN_SECONDS * R
    z, lack = D.match_level(y, D.heard(y, R, False) * 0.5, 0, False)
    assert lack == 0 and np.allclose(z, y * 0.5, atol=1e-4), "left and right get the same gain"
    z, lack = D.match_level(y, 10.0, 0, False)
    assert lack > 10 and np.max(np.abs(z)) <= 0.98
    long = np.concatenate([y, np.zeros((R, 2), np.float32)])
    assert abs(D.heard(long, R, False) / D.heard(y, R, False) - 1) < 0.02, "a long tail does not count as quieter"
    try:
        D.match_level(np.zeros((R, 1), np.float32), 0.1, 0, False)
        raise SystemExit("FAIL silence must be refused")
    except A.WaveError:
        pass
    t = np.arange(R) / R
    lp = D.seamless(np.concatenate([np.zeros(5000), np.sin(2 * np.pi * 220 * t), np.zeros(5000)])[:, None].astype(np.float32), 80)
    assert abs(lp[-1, 0] - lp[0, 0]) < 0.05 and len(lp) < R
    print("OK   sound: attack in place, same gain left and right, tail does not count, loop without silent edges")


def test_suggest():
    names = json.loads((ROOT / "plugins/gta_sa_sounds.json").read_text())["banks"]["GENRL/WEAPONS"]
    sounds = [{"path": f"p{i}", "group": "GENRL/WEAPONS", "name": f"S_{i:03d}", "label": n} for i, n in enumerate(names)]
    files = ["9mm shot.wav", "AK_Shot_Left.wav", "AK_Shot_Right.wav", "baseball bat.mp3", "S_012.wav", "holiday.wav", "KatanaSword.ogg"]
    got = {files[int(r["file"])]: r for r in D.suggest([{"id": str(i), "name": f} for i, f in enumerate(files)], sounds)}
    path = {f: (r["path"], r["path_right"]) for f, r in got.items()}
    at = {n: f"p{i}" for i, n in enumerate(names)}
    assert path["9mm shot.wav"] == (at["9mm1shot l"], at["9mm1shot r"]), path
    assert path["AK_Shot_Left.wav"] == (at["ak shot l"], at["ak shot r"]) and got["AK_Shot_Left.wav"]["file_right"] == "2"
    assert "AK_Shot_Right.wav" not in path and path["baseball bat.mp3"] == (at["baseball bat"], None)
    assert path["S_012.wav"] == ("p12", None) and path["holiday.wav"] == (None, None), path
    assert path["KatanaSword.ogg"][0] == at["katana sword"]
    r = D.suggest([{"id": "r", "name": "S_012.wav"}, {"id": "l", "name": "S_011.wav"}], sounds)
    assert [(x["file"], x["file_right"], x["path"], x["path_right"]) for x in r] == [("l", "r", "p11", "p12")], r
    two = [{"path": f"{b}{i}", "group": b, "name": f"S_{i:03d}", "label": ""} for b in ("FEET/SAND", "FEET/METAL") for i in range(2)]
    r = D.suggest([{"id": "a", "name": "S_001.wav"}, {"id": "b", "name": "metal_S_001.wav"}], two)
    assert r[0]["path"] is None and r[1]["path"] == "FEET/METAL1", "a number alone is not enough with more banks"
    print("OK   suggestions by file name and number, left and right together")


def fake_videos(app, tmp):
    """Local stand-ins for the video search, download and score, in front of the real ones."""
    from test_gta_bankrec import engine_recording, wav_bytes
    from plugins import gta_bankrec as B
    rec = Path(tmp) / "video.wav"
    rec.write_bytes(wav_bytes(engine_recording(1)))
    n = len(app.router.routes)

    @app.get("/api/youtube/search")
    def search(q: str, n: int = 10):
        return {"results": [{"id": "aaaaaaaaaaa", "title": "Mercedes-Benz E350 W213 stock exhaust sound acceleration",
                             "channel": "x", "dur": 300}]}

    @app.post("/api/youtube/fetch")
    def fetch(body: dict):
        return {"path": str(rec), "title": "E350"}

    @app.post("/api/recsearch/score")
    def score(body: dict):
        g = B.find_regions(B.decode48(body["path"]), int(body["cyl"]), body["engine"])
        return {"roles": {"Idle": dict(g["idle"], score=80), "Acc": dict(g["accel"], score=90), "Dec": dict(g["decel"], score=70)},
                "summary": "ok"}
    new = app.router.routes[n:]
    del app.router.routes[n:]
    app.router.routes[:0] = new
    return wav_bytes(engine_recording(3))


def test_files(c, pid):
    url = f"{URL}/{pid}"
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("guns/../../ak shot l.wav", wav(shot(0.10, seed=3)))
        f.writestr("guns/ak shot r.wav", wav(shot(0.12, seed=4, level=0.4)))
        f.writestr("gas loop.wav", wav(0.4 * np.sin(np.arange(R) / 9)))
        f.writestr("readme.txt", "no sound")
        f.writestr("broken.wav", b"RIFF not a sound")
    real, D.MAX_FILE = D.MAX_FILE, 1 << 20
    try:
        r = ok(c.post(url + "/files", files=[
            ("files", ("9mm shot.wav", wav(np.stack([shot(level=0.8), shot(level=0.4, seed=2)], 1)))),
            ("files", ("guns.zip", z.getvalue())), ("files", ("big.wav", wav(np.zeros(R * 20)))),
            ("files", ("page.html", b"<script>")), ("files", ("bad.zip", b"PK nonsense")), ("files", ("again.wav", wav(shot(0.10, seed=3))))]))
    finally:
        D.MAX_FILE = real
    by = {f["name"]: f for f in r["files"]}
    assert "id" in by["9mm shot.wav"] and "id" in by["ak shot r.wav"] and "id" in by["gas loop.wav"]
    assert all("why" in by[n] for n in ("broken.wav", "big.wav", "page.html", "bad.zip")) and "readme.txt" not in by, by
    assert sum(1 for f in r["files"] if f.get("again")) == 1, "the same file is kept once"
    files = {f["name"]: f for f in r["pack"]["files"]}
    assert set(files) == {"9mm shot.wav", "ak shot l.wav", "ak shot r.wav", "gas loop.wav"}, files
    assert files["9mm shot.wav"]["stereo"] and not files["gas loop.wav"]["stereo"]
    assert c.get(url + "/source.ogg", params={"file": files["gas loop.wav"]["id"]}).content.startswith(b"OggS")
    assert c.get(url + "/source.ogg", params={"file": "../pack.json"}).status_code == 404
    print("OK   files: several and a zip, unreadable, too large and wrong ones are named, paths in a zip are not used")
    return {n: f["id"] for n, f in files.items()}


def test_link(c, pid, ids):
    url = f"{URL}/{pid}"
    t = ok(c.get(url + "/targets", params={"group": "weapons"}))["sounds"]
    assert len(t) == 89 and t[0]["label"] == "9mm1shot l" and t[0]["right"] == WEAPONS + "S_001.uexp"
    sug = ok(c.post(url + "/suggest", json={"group": "weapons"}))["links"]
    assert len(sug) == 3 and all(s["path"] for s in sug), sug
    for bad, code in (({"links": []}, 400), ({"links": [{"file": ids["gas loop.wav"], "path": SFX + "SCRIPT/SWE1/S_000.uexp"}]}, 400),
                      ({"links": [{"file": ids["gas loop.wav"], "path": SFX + "GENRL/MERC_P/S_000.uexp"}]}, 400),
                      ({"links": [{"file": "x", "path": t[0]["path"]}]}, 404),
                      ({"links": [{"file": ids["gas loop.wav"], "path": t[0]["path"], "path_right": t[0]["path"]}]}, 400),
                      ({"links": [{"file": ids["gas loop.wav"], "path": "../../x"}]}, 400)):
        assert c.post(url + "/link", json=bad).status_code == code, bad
    ok(c.post(url + "/link", json={"links": sug}))
    j = finish(c, pid)
    p = ok(c.get(url))
    assert j["state"] == "done" and j["errors"] == 0 and j["done"] == 3, (j, p["units"])
    units = {u["targets"][0]["label"]: u for u in p["units"]}
    assert units["gas loop"]["loop"] is True and units["9mm1shot l"]["loop"] is False
    get = lambda i: pcm(c.get(url + "/sound.ogg", params={"path": f"{WEAPONS}S_{i:03d}.uexp"}).content)  # noqa: E731
    left, right = get(0), get(1)
    info = A.ogg_info(c.get(url + "/sound.ogg", params={"path": f"{WEAPONS}S_000.uexp"}).content)
    assert info[:2] == (1, R) and len(left) == len(right)
    assert abs(D.attack(left) / R - 0.05) < 0.004, D.attack(left) / R
    ratio = float(np.max(np.abs(left)) / np.max(np.abs(right)))
    assert 1.5 < ratio < 2.6, f"the balance of the recording stays ({ratio})"
    ak = {t_["channel"] for t_ in units["ak shot l"]["targets"]}
    assert ak == {"mix"} and len({t_["seconds"] for t_ in units["ak shot l"]["targets"]}) == 1, "two files, one cut"
    a, b = get(3), get(4)
    assert abs((D.attack(b) - D.attack(a)) / R - 0.02) < 0.003, "the time between the two recordings stays"

    # settings of one sound and of the group
    before = D.heard(left, R, False)
    ok(c.post(url + "/gain", json={"group": "weapons", "db": -6}))
    assert finish(c, pid)["done"] == 3
    assert abs(20 * np.log10(D.heard(get(0), R, False) / before) + 6) < 0.6
    u = units["gas loop"]
    ok(c.post(url + "/unit", json={"id": u["id"], "start": 0.2, "end": 0.6, "gain_db": 0}))
    finish(c, pid)
    assert abs(len(get(10)) / R - 0.32) < 0.02, len(get(10)) / R
    assert c.post(url + "/unit", json={"id": u["id"], "start": 0.6, "end": 0.2}).status_code == 400
    assert c.post(url + "/unit", json={"id": u["id"], "start": "x"}).status_code == 400
    ok(c.post(url + "/unit", json={"id": u["id"], "start": 50, "end": 0}))
    assert finish(c, pid)["errors"] == 1
    p = ok(c.get(url))
    assert next(x for x in p["units"] if x["id"] == u["id"])["state"] == "error"
    assert c.get(url + "/sound.ogg", params={"path": f"{WEAPONS}S_010.uexp"}).status_code == 404
    ok(c.post(url + "/unit", json={"id": u["id"], "start": 0, "end": 0}))
    finish(c, pid)

    # a cancelled job leaves the rest for later
    real, gate = D.one_shot, threading.Event()

    def slow(*a, **kw):
        gate.set()
        time.sleep(0.4)
        return real(*a, **kw)
    D.one_shot = slow
    try:
        ok(c.post(url + "/link", json={"links": sug}))
        assert gate.wait(30) and c.post(url + "/link", json={"links": sug}).status_code == 409, "one job at a time"
        assert c.post(url + "/delete").status_code == 409
        ok(c.post(url + "/cancel"))
        assert finish(c, pid)["state"] == "cancelled"
    finally:
        D.one_shot = real
    p = ok(c.get(url))
    assert len(p["units"]) == 3 and any(x["state"] == "new" for x in p["units"]), "a new link replaces the old one"
    ok(c.post(url + "/retry"))
    assert finish(c, pid)["state"] == "done" and all(x["state"] == "ok" for x in ok(c.get(url))["units"])
    r = ok(c.post(url + "/files/delete", json={"files": list(ids.values())}))
    assert len(r["files"]) == 4, "files in use stay"
    print("OK   links: stereo and two files as one shot, loop, volume per group, cut points, cancel and continue")


def test_engines(c, pid, recording):
    url = f"{URL}/{pid}"
    banks = {b["bank"]: b for b in ok(c.get(url + "/banks"))["banks"]}
    assert "Admiral" in banks["GENRL/ATV_P"]["vehicles"] and banks["GENRL/ATV_P"]["replaced"] == 1, banks
    fid = ok(c.post(url + "/files", files=[("files", ("own engine.wav", recording))]))["files"][0]["id"]
    for bad, code in (({"bank": "GENRL/WEAPONS", "name": "BMW M5", "cylinders": 8}, 404), ({"bank": "GENRL/MERC_P", "cylinders": 4}, 400),
                      ({"bank": "GENRL/MERC_P", "name": "BMW M5", "cylinders": 40}, 400),
                      ({"bank": "GENRL/MERC_P", "file": "nope", "cylinders": 4}, 404)):
        assert c.post(url + "/engines", json={"banks": [bad]}).status_code == code, bad
    ok(c.post(url + "/engines", json={"banks": [
        {"bank": "GENRL/MERC_P", "file": fid, "cylinders": 4, "bass_db": 3, "both": True},
        {"bank": "GENRL/PORSCHE_P", "name": "Mercedes-Benz E350 W213 2017", "cylinders": 4, "both": False},
        {"bank": "GENRL/ATV_P", "file": fid, "cylinders": 6, "both": False}]}))
    j = finish(c, pid)
    p = ok(c.get(url))
    e = {x["bank"]: x for x in p["engines"]}
    assert j["state"] == "done" and j["errors"] == 0 and j["done"] == 3, (j, e)
    assert set(e) == {"GENRL/MERC_P", "GENRL/MERC_D", "GENRL/PORSCHE_P", "GENRL/ATV_P"} and e["GENRL/MERC_D"]["from"] == "GENRL/MERC_P"
    assert all(x["state"] == "ok" and x["sounds"] for x in e.values()) and e["GENRL/MERC_P"]["bass_db"] == 3
    assert {s["role"] for s in e["GENRL/MERC_P"]["sounds"]} == {"accel", "cruise"} and e["GENRL/PORSCHE_P"]["videos"], e
    assert e["GENRL/MERC_P"]["demo"] and e["GENRL/MERC_D"]["demo"]
    now = c.get("/api/gta/audio/sa/info", params={"path": SFX + "GENRL/MERC_P/S_000.uexp"}).json()
    assert now["replaced"] is None, "nothing reaches GTA Sound before applying"
    for bank in ("GENRL/MERC_P", "GENRL/MERC_D"):
        old, new = (pcm(c.get(url + "/engine.ogg", params={"bank": bank, "which": w}).content) for w in ("original", "new"))
        assert len(old) > 3 * R and len(new) > 3 * R and np.max(np.abs(new)) > 0.05
    assert c.get(url + "/engine.ogg", params={"bank": "GENRL/WEAPONS"}).status_code == 400
    path = SFX + "GENRL/MERC_P/S_000.uexp"
    lv = lambda: A.loudness(pcm(c.get(url + "/sound.ogg", params={"path": path}).content)[:, 0], R)  # noqa: E731
    before = lv()
    ok(c.post(url + "/engine-gain", json={"bank": "GENRL/MERC_P", "gain_db": -6}))
    assert finish(c, pid)["state"] == "done" and abs(20 * np.log10(lv() / before) + 6) < 0.6
    print("OK   engines: three banks after another, from a recording and by car name, example with rising and falling rpm")


def test_apply(c, sa, pid):
    url, audio = f"{URL}/{pid}", "/api/gta/audio/sa"
    atv = SFX + "GENRL/ATV_P/S_000.uexp"
    kept = c.get(audio + "/replacement.ogg", params={"path": atv}).content
    before = P1.tree(sa)
    plan = ok(c.post(url + "/apply", json={}))
    state = {x["key"]: x for x in plan["plan"]}
    assert plan["dry_run"] and state["GENRL/ATV_P"]["state"] == "conflict" and state["GENRL/ATV_P"]["existing"] == ["own.wav"], plan
    assert "Admiral" in state["GENRL/ATV_P"]["vehicles"] and {x["state"] for k, x in state.items() if k != "GENRL/ATV_P"} == {"new"}
    assert len(ok(c.get(audio + "/sounds", params={"engine": 0}))["sounds"]) and ok(c.get(url))["name"] == "Test"
    done = ok(c.post(url + "/apply", json={"dry_run": False}))
    assert done["applied"] == plan["sounds"] and not done["errors"] and done["kept"] == 1, done
    assert P1.tree(sa) == before, "installing stays a separate step"
    assert c.get(audio + "/replacement.ogg", params={"path": atv}).content == kept
    again = {x["key"]: x["state"] for x in ok(c.post(url + "/apply", json={}))["plan"]}
    assert set(again.values()) == {"conflict", "update"}, "its own sounds are no conflict"
    r = ok(c.post(audio + "/install", json={"dry_run": False}))
    assert r["count"] == done["applied"] + 1 and r["backup"]
    mod = sa / "Gameface/Content/Paks/~mods" / A.PAK_NAME
    with open(mod, "rb") as h:
        pak = ue4pak.Pak(h, mod.stat().st_size)
        for path in [f"{WEAPONS}S_{i:03d}.uexp" for i in (0, 1, 3, 4, 10)] + [SFX + "GENRL/MERC_P/S_000.uexp", SFX + "GENRL/PORSCHE_P/S_000.uexp"]:
            u = pak.read(path)
            w = A.parse_wave(u)
            assert w["rate"] == R and u[w["start"]:w["start"] + w["size"]] == c.get(url + "/sound.ogg", params={"path": path}).content, path
        assert A.is_looping(pak.read(WEAPONS + "S_010.uasset"), pak.read(WEAPONS + "S_010.uexp"))
        assert not A.is_looping(pak.read(WEAPONS + "S_000.uasset"), pak.read(WEAPONS + "S_000.uexp"))
        assert pak.read(SFX + "GENRL/MERC_P/S_001.uexp") != extra_files()[SFX + "GENRL/MERC_P/S_001.uexp"], "the cue has the new lengths"
        u = pak.read(atv)
        assert kept in u and pak.entries.get((SFX + "GENRL/ATV_P/S_001_Loop.uexp").lower()) is None, "the ATV slot is untouched"
    # only when asked for by name
    done = ok(c.post(url + "/apply", json={"dry_run": False, "overwrite": ["GENRL/ATV_P"]}))
    assert done["kept"] == 0 and c.get(audio + "/replacement.ogg", params={"path": atv}).content != kept
    print("OK   apply: plan first, existing ATV sound stays, the game pak holds exactly what was heard")


def test_manage(c, pid):
    url = f"{URL}/{pid}"
    assert ok(c.post(url + "/rename", json={"name": "  Other   name "}))["name"] == "Other name"
    assert c.post(url + "/rename", json={"name": " "}).status_code == 400
    p = ok(c.post(url + "/remove", json={"banks": ["GENRL/MERC_D"], "units": [ok(c.get(url))["units"][0]["id"], "x"]}))
    assert "GENRL/MERC_D" not in [e["bank"] for e in p["engines"]] and len(p["units"]) == 2
    assert [x["name"] for x in ok(c.get(URL))["packs"]] == ["Other name"]
    for bad in ("zzz", "..", "0" * 12):
        assert c.get(f"{URL}/{bad}").status_code in (404, 405), bad
    ok(c.post(url + "/delete"))
    assert ok(c.get(URL))["packs"] == [] and c.get(url).status_code == 404
    print("OK   rename, remove and delete")


if __name__ == "__main__":
    test_dsp()
    test_suggest()
    with tempfile.TemporaryDirectory(prefix="modlab_soundpack_draft_") as tmp:
        P1_files, files = P1.base_files, extra_files()
        P1.base_files = lambda: files
        c, sa = P1.client(tmp)
        P1.base_files = P1_files
        recording = fake_videos(c.app, tmp)
        r = c.post("/api/gta/audio/sa/replace", data={"path": SFX + "GENRL/ATV_P/S_000.uexp"},
                   files={"file": ("own.wav", wav(0.3 * np.sin(np.arange(R) / 30)), "audio/wav")})
        assert r.status_code == 200, r.text
        ok(c.post("/api/gta/audioslots/sa/assign", json={"model": 445, "slot": "ATV"}))
        pid = ok(c.post(URL, json={"name": "Test"}))["id"]
        ids = test_files(c, pid)
        test_link(c, pid, ids)
        test_engines(c, pid, recording)
        test_apply(c, sa, pid)
        test_manage(c, pid)
    print("ALL OK")
