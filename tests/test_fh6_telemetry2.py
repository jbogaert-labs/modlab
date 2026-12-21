"""Test voor plugins/fh6_telemetry2.py (Telemetrie 2.0: live, ritten, rondes met delta, kaart-ijking).

    python tests/test_fh6_telemetry2.py
"""
import math
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from plugins import fh6_handling as H  # noqa: E402
from plugins import fh6_telemetry2 as T2  # noqa: E402


def packet(**kw):
    vals = {name: 0 for name, _ in H.FIELDS}
    vals.update(IsRaceOn=1, EngineMaxRpm=8000.0, EngineIdleRpm=900.0, CurrentEngineRpm=6000.0, CarOrdinal=1234,
                CarClass=3, CarPerformanceIndex=800, DrivetrainType=1, NumCylinders=8, Gear=3, Accel=200,
                TireTempFL=180.0, TireTempFR=180.0, TireTempRL=190.0, TireTempRR=190.0)
    vals.update(kw)
    raw = H.PACKET.pack(*[vals[n] for n, _ in H.FIELDS]) + b"\0"
    return raw, H.parse_packet(raw)


def circle(tr, t0, laps, radius=100.0, speed=20.0, hz=30, slow=1.0, start_angle=-0.3):
    """Rij rondjes (tegen de klok in) rond (0, 0). Geeft de eindtijd terug."""
    w = speed * slow / radius
    n = int(laps * 2 * math.pi / w * hz)
    t = t0
    for i in range(n + 1):
        a = start_angle + w * i / hz
        _, p = packet(PositionX=radius * math.cos(a), PositionZ=radius * math.sin(a), Speed=speed * slow)
        t = t0 + i / hz
        tr.feed(p, H.derive(p), t)
    return t


def test_tracker():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_tele2_"))
    tr = T2.Tracker(tmp)
    t = circle(tr, 1000.0, 0.2)
    ae = -0.3 + 0.2 * 2 * math.pi
    g = tr.set_gate()   # lijn op de huidige plek, richting = rijrichting (tegen de klok in)
    assert abs(g["hx"] + math.sin(ae)) < 0.05 and abs(g["hz"] - math.cos(ae)) < 0.05, g
    t = circle(tr, t + 1 / 30, 3.2, start_angle=ae + 0.01)
    laps = tr.s["laps"]
    assert len(laps) == 2, [l["time"] for l in laps]   # 3,2 rondjes na de lijn: 3 doorgangen = 2 rondes
    per = 2 * math.pi * 100 / 20
    assert all(abs(l["time"] - per) < 0.2 for l in laps), [l["time"] for l in laps]
    assert laps[0]["best"] and laps[0]["delta"] is None and laps[1]["delta"] is not None and not laps[1]["best"]
    # trager rijden: delta wordt positief tijdens de ronde
    circle(tr, t + 1 / 30, 0.5, slow=0.8, start_angle=ae + 3.2 * 2 * math.pi + 0.01)
    d = tr.delta_now()
    assert d is not None and d > 0.5, d
    live = tr.live({"ok": True})
    assert live["lap"]["source"] == "gate" and live["lap"]["best"] and live["rpm_frac"] > 0.7 and live["gear"] == 3
    assert live["tires_c"]["FL"] == 82 and live["car"]["class"] == "A"
    # nieuwe rit na een pauze; beste ronde blijft (zelfde auto en lijn)
    _, p = packet(PositionX=0.0, PositionZ=0.0, Speed=0.0)
    tr.feed(p, H.derive(p), t + 100)
    assert len(list((tmp / "sessions").glob("*.json"))) == 1 and len(tr.s["points"]) == 1
    assert tr.s["dist_m"] == 0 and len(tr.bests) == 1
    # race: de game telt de rondes
    tr2 = T2.Tracker(tmp / "b")
    tt = 0.0
    for lapn in range(3):
        for i in range(300):
            tt += 0.1
            _, p = packet(PositionX=float(i), PositionZ=float(lapn), Speed=10.0, CurrentRaceTime=tt, LapNumber=lapn,
                          CurrentLap=i * 0.1, LastLap=30.0 + lapn if lapn else 0.0)
            tr2.feed(p, H.derive(p), 5000 + tt)
    assert [l["time"] for l in tr2.s["laps"]] == [30.0 + 1, 30.0 + 2], tr2.s["laps"]
    assert tr2.s["laps"][0]["source"] == "race" and tr2.s["laps"][1]["delta"] == 1.0
    print("OK   tracker: ritten, start/finish-lijn, race-rondes, delta")


def test_fit():
    pts = [{"x": -1000, "z": -1000, "u": 0.1, "v": 0.9}, {"x": 1000, "z": 1000, "u": 0.9, "v": 0.1}]
    f = T2.fit_map(pts)
    m = f["m"]
    u = m[0][0] * 0 + m[0][1] * 0 + m[0][2]
    v = m[1][0] * 0 + m[1][1] * 0 + m[1][2]
    assert abs(u - 0.5) < 1e-9 and abs(v - 0.5) < 1e-9 and f["kind"] == "axis"
    pts.append({"x": 1000, "z": -1000, "u": 0.9, "v": 0.9})
    f = T2.fit_map(pts)
    assert f["kind"] == "affine" and f["rms"] < 1e-9
    try:
        T2.fit_map([{"x": 0, "z": 0, "u": 0, "v": 0}, {"x": 0.5, "z": 9, "u": 1, "v": 1}])
        raise AssertionError
    except ValueError:
        pass
    assert T2.interp_time([[0, 0], [10, 1], [20, 3]], 15) == 2.0 and T2.interp_time([[0, 0]], 5) is None
    print("OK   kaart-ijking en interpolatie")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_tele2app_"))
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    os.environ.pop("MODLAB_GAME_REF", None)
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    # these packets arrive within milliseconds: also keep such a short ride (normally 20 points or 5 s)
    T2.MIN_SAVE_POINTS, T2.MIN_SAVE_S = 1, 0.0
    assert c.get("/api/tele/live").json()["car"] is None
    for i in range(20):
        raw, _ = packet(PositionX=float(i * 3), PositionZ=5.0, Speed=15.0)
        modlab.C.telemetry.feed(raw, "test")
    lv = c.get("/api/tele/live?tail=50").json()
    assert lv["speed_kmh"] == 54 and lv["car"]["ordinal"] == 1234 and len(lv["tail"]) >= 2, lv
    r = c.post("/api/tele/gate", json={})
    assert r.status_code == 200 and r.json()["gate"]["hx"] > 0.99, r.text
    assert c.post("/api/tele/gate", json={"clear": True}).json()["gate"] is None
    sid = c.post("/api/tele/session/end").json()["ended"]
    ss = c.get("/api/tele/sessions").json()
    assert ss[0]["id"] == sid and ss[0]["points"] >= 2
    assert c.get(f"/api/tele/sessions/{sid}").json()["car"]["pi"] == 800
    assert "t_s,x,z,speed_kmh" in c.get(f"/api/tele/sessions/{sid}/csv").text
    assert c.get("/api/tele/sessions/../x").status_code in (400, 404)
    r = c.post("/api/tele/mapcal", json={"points": [{"x": 0, "z": 0, "u": 0.2, "v": 0.2}, {"x": 100, "z": 100, "u": 0.4, "v": 0.6}]})
    assert r.status_code == 200 and c.get("/api/tele/mapcal").json()["fit"]["kind"] == "axis", r.text
    assert c.post("/api/tele/mapcal", json={"points": [{"x": 0, "z": 0, "u": 2, "v": 0}]}).status_code == 400
    assert c.post(f"/api/tele/sessions/{sid}/delete").status_code == 200
    assert c.get("/api/tele/sessions").json() == []
    print("OK   app: live, start/finish-lijn, ritten, CSV, kaart-ijking")


def test_menu_packets():
    """ModLab-telemetrie: pakketten van het FH6-menu (opvulbyte 'M') tellen mee, maar echte Data Out gaat voor."""
    raw, p = packet(PositionX=1.0)
    assert p["FromMenu"] is False
    menu = raw[:-1] + bytes([H.MENU_MARK])
    assert H.parse_packet(menu)["FromMenu"] is True
    with tempfile.TemporaryDirectory() as d:
        tel = H.Telemetry(Path(d), 0)
        tel.feed(menu, "pc")
        assert tel.status()["source"] == "menu" and tel.packets == 1
        tel.feed(raw, "pc")
        assert tel.status()["source"] == "game"
        tel.feed(menu, "pc")                      # de game stuurt zelf: menupakket genegeerd
        assert tel.packets == 2 and tel.status()["menu_dropped"] == 1
        tel.last_game_time -= H.GAME_WINS_S + 1   # game zwijgt weer
        tel.feed(menu, "pc")
        assert tel.packets == 3 and tel.status()["source"] == "menu"


if __name__ == "__main__":
    test_fit()
    test_tracker()
    test_app()
    test_menu_packets()
    print("alle Telemetrie 2.0-tests geslaagd")
