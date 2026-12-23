"""View distance of the GTA Trilogy (plugins/gta_viewdist.py): the settings file, per game and for all games, undo.
No game and no internet.

    python tests/test_gta_viewdist.py"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_viewdist as V  # noqa: E402
from test_gta import make_share  # noqa: E402

STOCK = (b"; Place any console variables you want to\r\n; override in this file.\r\n\r\n[CustomSettings]\r\n"
         b"; r.Streaming.MipBias=2\r\n; gta.worldcomp.distmult=3.0\r\n; gta.CamZoomThree=8.0\r\n")
LINE = b"gta.worldcomp.distmult=3.0\r\n"


def test_file():
    on = V.with_value(STOCK, "3.0")
    assert on == STOCK.replace(b"[CustomSettings]\r\n", b"[CustomSettings]\r\n" + LINE), on
    assert V.value(STOCK) is None and V.value(on) == "3.0"          # the example behind ; does not count
    assert V.with_value(on, "3.0") == on and V.with_value(on, None) == STOCK
    twice = STOCK + b"GTA.WorldComp.DistMult = 2 ; mine\r\ngta.worldcomp.distmult=4\r\n"
    assert V.value(twice) == "2" and V.with_value(twice, "3.0") == on       # never the same variable twice
    assert V.with_value(b"", "3.0") == b"[CustomSettings]\r\n" + LINE
    assert V.with_value(b"[Other]\na=1", "3.0") == b"[Other]\na=1\n[CustomSettings]\ngta.worldcomp.distmult=3.0\n"
    assert V.with_value(b"[CustomSettings]", "3.0") == b"[CustomSettings]\r\n" + LINE
    odd = b"\xef\xbb\xbf; caf\xc3\xa9 \xff\n[customsettings]\nx=1\n"
    assert V.with_value(V.with_value(odd, "3.0"), None) == odd
    wide = b"\xff\xfe" + STOCK.decode().encode("utf-16-le")
    assert V.with_value(wide, "3.0") == b"\xff\xfe" + on.decode().encode("utf-16-le") and V.with_value(V.with_value(wide, "3.0"), None) == wide
    print("OK   one line changes, the rest of the file stays the same")


def ini(share, user, k, docs="Documents"):
    return share / "Users" / user / docs / "Rockstar Games" / V.FOLDERS[k] / V.TAIL


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_viewdist_"))
    share, tri = make_share(tmp)                    # San Andreas and Vice City
    g3 = tri / "GTA III - The Definitive Edition/Gameface/Binaries/Win64"
    g3.mkdir(parents=True)
    (g3 / "LibertyCity.exe").write_bytes(b"MZ")
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/viewdistance"
    get = lambda: c.get(url).json()     # noqa: E731
    post = lambda **b: c.post(url, json=b)     # noqa: E731
    results = lambda r: {k: x["result"] for k, x in r.json()["games"].items()}     # noqa: E731
    assert get()["users"] is False and set(results(post(enabled=True)).values()) == {"no_file"}

    sa, vc, other = ini(share, "player", "sa"), ini(share, "player", "vc", "OneDrive/Documents"), ini(share, "Public", "gta3")
    mine = STOCK + b"gta.worldcomp.distmult=2.0\r\n"
    for p, raw in ((sa, STOCK), (vc, mine), (other, STOCK)):
        p.parent.mkdir(parents=True)
        p.write_bytes(raw)
    ov = get()
    assert ov["users"] and {k: (g["file"], g["value"], g["enabled"]) for k, g in ov["games"].items()} == {
        "sa": (True, None, False), "vc": (True, "2.0", False), "gta3": (False, None, False)}, ov
    print("OK   state per game")

    r = post(enabled=True)
    assert results(r) == {"sa": "done", "vc": "done", "gta3": "no_file"}, r.text
    assert LINE in sa.read_bytes() and V.value(vc.read_bytes()) == "3.0" and other.read_bytes() == STOCK
    kept = tmp / "data/gta/viewdistance"
    assert (kept / r.json()["games"]["sa"]["backup"][0]).read_bytes() == STOCK
    assert get()["games"]["sa"]["enabled"] and results(post(enabled=True))["sa"] == "same"
    assert results(post(enabled=False, games=["vc"])) == {"vc": "done"}
    assert V.value(vc.read_bytes()) == "2.0" and LINE in sa.read_bytes()        # the value from before, and only this game
    assert results(post(enabled=False)) == {"sa": "done", "vc": "same", "gta3": "no_file"} and sa.read_bytes() == STOCK
    print("OK   all games at once, one game, undo")

    sa.write_bytes(V.with_value(STOCK, "3.0"))       # set by hand: ModLab sees it and can undo it
    assert get()["games"]["sa"]["enabled"] and results(post(enabled=False, games=["sa"])) == {"sa": "done"} and sa.read_bytes() == STOCK
    real = V.G.locked
    V.G.locked = lambda f, p: "SanAndreas" in p
    try:
        assert get()["games"]["sa"]["running"] and results(post(enabled=True)) == {"sa": "running", "vc": "done", "gta3": "no_file"}
        assert sa.read_bytes() == STOCK
    finally:
        V.G.locked = real
    for bad in ({}, {"enabled": 1}, {"enabled": True, "games": ["gta5"]}, {"enabled": True, "games": "sa"}):
        assert c.post(url, json=bad).status_code == 400, bad
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   set by hand, a running game is skipped, wrong input")


if __name__ == "__main__":
    test_file()
    test_app()
    print("all OK")
