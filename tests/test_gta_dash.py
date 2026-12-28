"""Speedometer for San Andreas (plugins/gta_dash.py): install with backup, unit and size, on/off, update, restore. No game and no internet.

    python tests/test_gta_dash.py"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_dash as L  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402


def test_same_numbers():
    """The page and the add-on allow the same sizes; the engine sound has what the dial asks for; the F2 menu knows the add-on."""
    code = (ROOT / "addons/gta-dash/modlab_gta_dash.cpp").read_text()
    low, high = (re.search(rf"{n}\[OPTIONS\] = \{{(.*?)\}}", code)[1].split(", ") for n in ("LOW", "HIGH"))
    assert (int(low[2]), int(high[2])) == L.SIZE
    for vendor, name in (("gta-engine/modlab_gta_engine.dll", b"modlab_engine_dash"), ("gta-menu/modlab_gta_menu.addon64", b"modlab_dash_option")):
        assert name in (ROOT / "vendor" / vendor).read_bytes(), vendor
    print("OK   same numbers as the add-on")


def test_app():
    assert L.ADDON.is_file() and all(
        f"COPY {d}/ " in (ROOT / "Dockerfile").read_text() for d in ("vendor/gta-dash", "addons/gta-dash/cleo")), "the image must hold the add-on"
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtadash_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/dash/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p: p.read_bytes() for p in win.rglob("*") if p.is_file()}      # noqa: E731
    assert post("/install", dry_run=False).status_code == 409 and not c.get(url).json()["cleo"]     # nothing would load it
    add_cleo(win)
    before = files()
    addon, off, ini, log = (win / n for n in (L.ADDON_NAME, L.OFF, L.INI_NAME, L.LOG_NAME))

    ov = c.get(url).json()
    assert ov["reshade"] and not ov["installed"] and ov["size"] == 100 and not ov["mph"], ov
    assert post("/toggle", enabled=True).status_code == 404 and post("/settings", mph=True).status_code == 404
    assert post("/restore").json()["removed"] == 0
    assert post("/install").json() == {"dry_run": True, "update": False} and files() == before
    for wrong in ({"size": 59}, {"size": 161}, {"size": "100"}, {"size": True}, {"size": [100]}, {"mph": 1}, {"mph": "yes"}):
        assert post("/install", dry_run=False, **wrong).status_code == 400 and post("/settings", **wrong).status_code == 400, wrong
    r = post("/install", dry_run=False, mph=True, size=120)
    assert r.status_code == 200 and (share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").is_file(), r.text
    assert addon.read_bytes() == L.ADDON.read_bytes() and (win / L.SCRIPT_NAME).read_bytes() == L.SCRIPT_SRC.read_bytes()
    assert sorted(ini.read_text().split()) == ["[dash]", "dutch=1", "mph=1", "on=1", "size=120"]
    ov = c.get(url).json()
    assert ov["installed"] and ov["enabled"] and ov["current"] and ov["shown"] and ov["mph"] and ov["size"] == 120, ov
    log.write_text("ModLab speedometer: ready\n")
    print("OK   install with backup and state")

    assert post("/settings", mph=False).json() == {"mph": False, "size": 120} and post("/settings", size=80).json() == {"mph": False, "size": 80}
    assert post("/toggle", enabled=False).json() == {"installed": True, "enabled": False} and off.is_file() and not addon.exists()
    off.write_bytes(b"older version")
    ini.write_text("[dash]\ndutch=0\non=0\nmph=1\nsize=9999\n")          # hidden in the F2 menu, and a size by hand
    ov = c.get(url).json()
    assert not ov["current"] and not ov["shown"] and ov["size"] == 160, ov
    assert post("/install", dry_run=False, lang="en").status_code == 200       # an update switches on and keeps the settings
    assert addon.read_bytes() == L.ADDON.read_bytes() and not off.exists() and ini.read_text().split() == ["[dash]", "dutch=0", "on=1", "mph=1", "size=9999"]
    ini.write_text("[dash]\non=0\n")
    assert post("/toggle", enabled=True).status_code == 200 and c.get(url).json()["shown"]
    print("OK   unit, size, on, off and update")

    r = post("/restore").json()
    assert r["removed"] == 4 and files() == before, r
    real = L.G.open_write

    def broken(f, rel):
        if rel.endswith(L.ADDON_NAME):
            raise OSError("disk full")
        return real(f, rel)
    L.G.open_write = broken
    try:
        assert TestClient(modlab.app, raise_server_exceptions=False).post(url + "/install", json={"dry_run": False}).status_code >= 500
    finally:
        L.G.open_write = real
    assert files() == before
    (win / "dxgi.dll").unlink()
    assert not c.get(url).json()["reshade"] and post("/install", dry_run=False).status_code == 409
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   restore, a failed install is undone, no install without ReShade")


if __name__ == "__main__":
    test_same_numbers()
    test_app()
    print("all OK")
