"""GTA sound pack, part 1: the inventory of San Andreas DE (plugins/gta_soundpack.py).

    python tests/test_gta_soundpack.py

Works on a local fake share with a pak and sounds generated here: no game files."""
import io
import json
import os
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_audio as A  # noqa: E402
from plugins import gta_soundpack as S  # noqa: E402
from plugins import ue4pak  # noqa: E402

SFX = "Gameface/Content/SanAndreas/Audio/SFX/"
GAME = "Games/GTA - The Trilogy - DE/GTA San Andreas - The Definitive Edition"
IDE = (b"cars\n445, admiral, admiral, car, ADMIRAL, ADMIRAL, null, executive, 10, 0, 0, -1, 0.68, 0.68, 0\n"
       b"420, taxi, taxi, car, TAXI, TAXI, null, taxi, 10, 0, 0, -1, 0.7, 0.7, 0\nend\n")


def wave(seconds=0.4, rate=22050, channels=1, freq=220.0, loop=False):
    """(uasset, uexp) of a generated sound."""
    from test_gta_longsamples import make_wave
    t = np.arange(int(seconds * rate)) / rate
    x = np.stack([0.3 * np.sin(2 * np.pi * freq * (c + 1) * t) for c in range(channels)], 1).astype(np.float32)
    return make_wave(A.encode_fit(x, rate, 1 << 20)[0], loop)


def base_files():
    """{path: bytes} of the base pak: at least one bank of every group, with the odd ones out."""
    files = {}

    def add(bank, name, **kw):
        ua, ue = wave(**kw)
        files[f"{SFX}{bank}/{name}.uasset"], files[f"{SFX}{bank}/{name}.uexp"] = ua, ue
    for bank in ("GENRL/MERC_P", "GENRL/MERC_D", "GENRL/ATV_P"):
        add(bank, "S_000", rate=18000, seconds=1.0, freq=80, loop=True)
        add(bank, "S_001_Start", rate=44100, seconds=0.3)
        add(bank, "S_001_Loop", rate=18000, seconds=0.8, loop=True)
        files[f"{SFX}{bank}/S_001.uexp"] = b"cue without sound" + b"\xc1\x83\x2a\x9e"
    for i in range(5):
        add("GENRL/EXPLOSIONS", f"S_{i + 1:03d}", seconds=0.5, channels=2)          # numbering from 1, stereo
    for i in range(3):
        add("GENRL/WEAPONS", f"S_{i:03d}", seconds=0.2)                             # fewer than the original game
    for bank in ("GENRL/COLLISIONS", "GENRL/HORN", "FEET/METAL", "GENRL/RAIN", "GENRL/BOAT_V12_D", "GENRL/FRONTEND_MENU",
                 "SCRIPT/BASKETBALL", "SCRIPT/SWE1", "SPC_GA/WMYST", "PAIN_A/CARL", "GENRL/SOMETHING_NEW"):
        add(bank, "S_000", seconds=0.2)
    for name in ("PAK_GENRL", "GENRL/Bank_GENRL_MERC_P", "GENRL/MERC_P/Bank_MERC_P"):   # lists, not sounds
        files[f"{SFX}{name}.uexp"] = b"list" + b"\xc1\x83\x2a\x9e"
    files[f"{SFX}GENRL/WEAPONS/S_001.uexp"] = b"OggS broken" + bytes(40)            # unreadable sound
    files["Gameface/Content/SanAndreas/Audio/Radio/KDST/Track_01.uexp"] = b"x"
    files["Gameface/Content/OriginalData/GTASA/data/vehicles.ide"] = IDE
    return files


def make_share(tmp):
    share = Path(tmp) / "share"
    sa = share / GAME
    (sa / "Gameface/Binaries/Win64").mkdir(parents=True)
    (sa / "Gameface/Binaries/Win64/SanAndreas.exe").write_bytes(b"MZ")
    (sa / "Gameface/Content/Paks/~mods").mkdir(parents=True)
    (sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(base_files()))
    return share, sa


def tree(d):
    return {str(p.relative_to(d)): (p.stat().st_size, p.stat().st_mtime_ns) for p in Path(d).rglob("*") if p.is_file()}


def wait(c, url="/api/gta/soundpack/sa/scan", timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get(url).json()["job"]
        if j["state"] != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("job does not finish")


def test_groups():
    for bank, group in {"GENRL/PORSCHE_P": "engines", "GENRL/90S_D": "engines", "genrl/merc_d": "engines",
                        "GENRL/CHAINSAW_P": "weapons", "GENRL/BULLET_PASS_3": "impacts", "GENRL/TRAIN_D": "transport",
                        "GENRL/BICYCLE_P": "vehicle", "FEET/GENERIC": "feet", "GENRL/SWIMMING": "weather",
                        "SCRIPT/POOL": "missions", "SCRIPT/SCANNER_AREAS": "voices", "SCRIPT/CAT1": "voices",
                        "SPC_EA/LAPD1": "voices", "PAIN_A/MALE": "voices", "OTHER/X": "unknown", "": "unknown"}.items():
        assert S.group_of(bank) == group, (bank, S.group_of(bank))
    banks = json.loads((ROOT / "plugins/gta_audio_sa_banks.json").read_text())["banks"].values()
    odd = {b for b in banks if S.group_of("GENRL/" + b) == "unknown"}
    assert not odd, f"every bank with an engine table entry has a group: {odd}"
    t = {"GENRL/X": ["a", "b"]}
    assert S.sound_names("GENRL/X", ["S_000", "S_001"], t) == {"S_000": "a", "S_001": "b"}
    assert S.sound_names("GENRL/X", ["S_001", "S_002_Start", "S_002_Loop"], t) == {"S_001": "a", "S_002_Start": "b",
                                                                                  "S_002_Loop": "b"}
    assert S.sound_names("GENRL/X", ["S_000", "S_002"], t) == {}, "no name is better than a wrong one"
    print("OK   groups and names")


def client(tmp):
    share, sa = make_share(tmp)
    os.environ.update(MODLAB_DATA=str(Path(tmp) / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    return TestClient(modlab.app), sa


def test_inventory(c, sa):
    before = tree(sa)
    url = "/api/gta/soundpack/sa"
    inv = c.get(url + "/inventory").json()
    groups = {g["key"]: g for g in inv["groups"]}
    assert {k: [b["bank"] for b in g["banks"]] for k, g in groups.items()} == {
        "engines": ["GENRL/ATV_P", "GENRL/MERC_D", "GENRL/MERC_P"], "weapons": ["GENRL/WEAPONS"],
        "collisions": ["GENRL/COLLISIONS"], "impacts": ["GENRL/EXPLOSIONS"], "vehicle": ["GENRL/HORN"],
        "feet": ["FEET/METAL"], "weather": ["GENRL/RAIN"], "transport": ["GENRL/BOAT_V12_D"],
        "interface": ["GENRL/FRONTEND_MENU"], "missions": ["SCRIPT/BASKETBALL"],
        "voices": ["PAIN_A/CARL", "SCRIPT/SWE1", "SPC_GA/WMYST"], "radio": [], "unknown": ["GENRL/SOMETHING_NEW"]}, groups
    assert [k for k, g in groups.items() if not g["renewable"]] == ["voices", "radio"]
    assert (inv["total"], inv["cues"], inv["lists"]) == (28, 3, 3), inv
    assert groups["engines"]["sounds"] == 9 and groups["engines"]["banks"][0]["cues"] == 1
    for bad in ({}, {"group": "radio"}, {"group": "nope"}):
        assert c.post(url + "/scan", json=bad).status_code == 400, "reading starts per group"
    assert inv["scanned"] == 0 and inv["job"] is None and groups["radio"]["sounds"] is None

    # a job that is cancelled keeps what it read, the next one continues
    real, gate, seen = S.read_sound, threading.Event(), []

    def slow(pak, path):
        seen.append(path)
        if len(seen) == 4:
            gate.set()
            time.sleep(0.4)
        return real(pak, path)
    S.read_sound = slow
    try:
        assert c.post(url + "/scan", json={"group": "engines"}).status_code == 200
        assert gate.wait(30)
        assert c.post(url + "/scan", json={"group": "feet"}).status_code == 409, "one job at a time"
        assert c.post(url + "/scan/cancel").status_code == 200
        j = wait(c)
        assert j["state"] == "cancelled" and j["done"] == 4 < j["total"], j
        assert c.get(url + "/inventory").json()["scanned"] == 4
        assert c.post(url + "/scan/cancel").status_code == 409
        c.post(url + "/scan", json={"group": "engines"})
        j = wait(c)
        assert j["state"] == "done" and j["errors"] == 0 and j["done"] == 5 and len(set(seen)) == len(seen) == 9, (j, seen)
        assert all("/GENRL/" in s and not s.endswith("S_001.uexp") for s in seen), "only this group, no cues or lists"

        # one broken read does not stop the rest; a lost share does
        def flaky(pak, path):
            if path.endswith("MERC_P/S_000.uexp"):
                raise OSError("read failed")
            return real(pak, path)
        S.read_sound = flaky
        c.post(url + "/scan", json={"group": "engines", "fresh": True})
        j = wait(c)
        assert j["state"] == "done" and j["errors"] == 1 and j["done"] == j["total"], j

        def gone(pak, path):
            raise OSError("connection reset")
        S.read_sound, S.MAX_LOST = gone, 3
        c.post(url + "/scan", json={"group": "engines", "fresh": True})
        assert wait(c)["state"] == "error"
    finally:
        S.read_sound, S.MAX_LOST = real, 25
    errors = {}
    for key in groups:
        if key != "radio":
            assert c.post(url + "/scan", json={"group": key}).status_code == 200
            j = wait(c)
            assert j["state"] == "done" and j["group"] == key, j
            errors[key] = j["errors"]
    assert {k: n for k, n in errors.items() if n} == {"weapons": 1}, errors

    inv = c.get(url + "/inventory").json()
    groups = {g["key"]: g for g in inv["groups"]}
    bank = {b["bank"]: b for g in inv["groups"] for b in g["banks"]}
    assert groups["radio"]["sounds"] == 1 and inv["scanned"] == inv["total"]
    m = bank["GENRL/MERC_P"]
    assert m["rates"] == [18000, 44100] and m["channels"] == [1] and m["loops"] == 2 and m["cues"] == 1 and m["empty"] == 0, m
    assert abs(m["shortest"] - 0.3) < 0.01 and abs(m["longest"] - 1.0) < 0.01 and m["errors"] == 0, m
    assert {"model": 445, "label": "Admiral", "traffic": False, "slot": False} in m["vehicles"], m["vehicles"]
    assert bank["GENRL/EXPLOSIONS"]["channels"] == [2] and bank["GENRL/WEAPONS"]["errors"] == 1

    d = c.get(url + "/bank", params={"bank": "GENRL/EXPLOSIONS"}).json()
    assert d["sounds"][0]["label"] == "fire loop" and d["sounds"][0]["info"]["loop"] is False, d["sounds"][0]
    d = c.get(url + "/bank", params={"bank": "GENRL/MERC_P"}).json()
    assert {s["name"]: s["info"]["state"] for s in d["sounds"]} == {"S_000": "ok", "S_001": "cue", "S_001_Loop": "ok",
                                                                    "S_001_Start": "ok"}, d["sounds"]
    d = c.get(url + "/bank", params={"bank": "GENRL/WEAPONS"}).json()
    assert [s["info"]["state"] for s in d["sounds"]] == ["ok", "error", "ok"] and d["sounds"][0]["label"] == ""
    assert c.get(url + "/bank", params={"bank": "../x"}).status_code == 404
    assert c.get("/api/gta/soundpack/vc/inventory").status_code == 400
    assert tree(sa) == before, "nothing may be written to the game"
    print("OK   inventory: groups, cancel and continue, unreadable sound, stereo, nothing written to the game")


def test_replaced_and_slots(c, sa):
    url = "/api/gta/soundpack/sa"
    path = SFX + "GENRL/ATV_P/S_000.uexp"
    buf = io.BytesIO()
    import wave as W
    with W.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(22050)
        w.writeframes((np.sin(np.arange(11025) / 9) * 9000).astype("<i2").tobytes())
    r = c.post("/api/gta/audio/sa/replace", data={"path": path}, files={"file": ("own.wav", buf.getvalue(), "audio/wav")})
    assert r.status_code == 200, r.text
    r = c.post("/api/gta/audioslots/sa/assign", json={"model": 445, "slot": "ATV"})
    assert r.status_code == 200, r.text
    inv = c.get(url + "/inventory").json()
    bank = {b["bank"]: b for g in inv["groups"] for b in g["banks"]}
    assert bank["GENRL/ATV_P"]["replaced"] == 1 and inv["groups"][0]["replaced"] == 1
    assert bank["GENRL/ATV_P"]["vehicles"] == [{"model": 445, "label": "Admiral", "traffic": False, "slot": True}]
    assert 445 not in [v["model"] for v in bank["GENRL/MERC_P"]["vehicles"]]
    print("OK   replaced sounds and cars with their own slot")


def test_report(c):
    url = "/api/gta/soundpack/sa"
    r = c.get(url + "/report.json")
    rep = r.json()
    assert "attachment" in r.headers["content-disposition"]
    items = [i for g in rep["groups"] for b in g["banks"] for i in b.get("items", [])]
    assert len(items) == rep["total"] - 3 and "items" not in rep["groups"][10]["banks"][0], "voices only per bank"
    assert any(i.get("rate") == 44100 for i in items)
    en, nl = c.get(url + "/report.md?lang=en").text, c.get(url + "/report.md?lang=nl").text
    assert "| Voices (stays original) | 3 |" in en and "| Stemmen (blijft origineel) | 3 |" in nl, en
    assert "| GENRL/EXPLOSIONS | 5 |" in en and "Admiral" in en
    for line in en.splitlines():
        if line.startswith("| GENRL/"):
            assert line.count("|") == 11, line
    assert S.md_cell("a|b\n<img>") == "a\\|b &lt;img>"
    assert c.get(url + "/report.exe").status_code == 404
    print("OK   report as JSON and Markdown, in both languages")


def test_game_update(c, sa):
    pak = sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak"
    ua, ue = wave(seconds=0.3)
    pak.write_bytes(ue4pak.write_pak({**base_files(), SFX + "FEET/SAND/S_000.uexp": ue, SFX + "FEET/SAND/S_000.uasset": ua}))
    inv = c.get("/api/gta/soundpack/sa/inventory").json()
    assert inv["scanned"] == 0 and "FEET/SAND" in [b["bank"] for g in inv["groups"] for b in g["banks"]], inv["scanned"]
    pak.write_bytes(b"x" * 100)
    assert c.get("/api/gta/soundpack/sa/inventory").status_code == 502, "a broken pak gives a clear error"
    print("OK   game update: the inventory starts again")


if __name__ == "__main__":
    test_groups()
    with tempfile.TemporaryDirectory(prefix="modlab_soundpack_") as tmp:
        c, sa = client(tmp)
        test_inventory(c, sa)
        test_replaced_and_slots(c, sa)
        test_report(c)
        test_game_update(c, sa)
    print("ALL OK")
