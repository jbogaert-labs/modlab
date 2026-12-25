"""Nights for the GTA Trilogy (plugins/gta_night.py): install with backup, mode, on/off, update, restore. No game and no internet.

    python tests/test_gta_night.py"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_night as L  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402

VC = "GTA Vice City - The Definitive Edition"


def test_same_modes():
    """The page and the add-on give the modes the same numbers."""
    names = re.search(r"enum Mode \{ ([^}]*), MODES \}", (ROOT / "addons/gta-night/night_core.h").read_text())[1].split(", ")
    assert [names[L.MODES[k]] for k in ("game", "glow", "lite", "beams")] == ["GAME", "GLOW", "LITE", "BEAMS"], names
    print("OK   same modes as the add-on")


def test_app():
    assert L.ADDON.is_file() and all(
        f"COPY {d}/ " in (ROOT / "Dockerfile").read_text() for d in ("vendor/gta-night", "addons/gta-night/cleo")), "the image must hold the add-on"
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtanight_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/night/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p: p.read_bytes() for p in win.rglob("*") if p.is_file()}      # noqa: E731
    assert post("/install", dry_run=False).status_code == 409 and not c.get(url).json()["cleo"]     # nothing would load it
    add_cleo(win)
    before = files()
    addon, off, ini, log = (win / n for n in (L.ADDON_NAME, L.OFF, L.INI_NAME, L.LOG_NAME))

    ov = c.get(url).json()
    assert ov["reshade"] and not ov["installed"] and ov["mode"] == "glow" and ov["last_run"] == "", ov
    assert post("/toggle", enabled=True).status_code == 404 and post("/mode", mode="beams").status_code == 404
    assert post("/restore").json()["removed"] == 0
    assert post("/install").json() == {"dry_run": True, "update": False} and files() == before
    for wrong in ("ultra", 3, ["glow"], {}):
        assert post("/install", dry_run=False, mode=wrong).status_code == 400 and post("/mode", mode=wrong).status_code == 400, wrong
    r = post("/install", dry_run=False, mode="beams")
    assert r.status_code == 200 and (share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").is_file(), r.text
    assert addon.read_bytes() == L.ADDON.read_bytes() and (win / L.SCRIPT_NAME).read_bytes() == L.SCRIPT_SRC.read_bytes()
    assert ini.read_text().split() == ["[night]", "dutch=1", "mode=3"]
    ov = c.get(url).json()
    assert ov["installed"] and ov["enabled"] and ov["current"] and ov["mode"] == "beams", ov
    for text, want in (("ModLab night: ready\n", "working"), ("ModLab night: not active, missing: layout\n", "missing"),
                       ("ModLab night: skipped once, because the game ended right after the last start\n", "skipped")):
        log.write_text(text)
        assert c.get(url).json()["last_run"] == want, text
    print("OK   install with backup, state and log")

    assert post("/mode", mode="game").json() == {"mode": "game"} and ini.read_text().split() == ["[night]", "dutch=1", "mode=0"]
    assert post("/toggle", enabled=False).json() == {"installed": True, "enabled": False} and off.is_file() and not addon.exists()
    off.write_bytes(b"older version")
    ini.write_text("[night]\ndutch=0\nmode=3\nstrength=70\n")
    assert not c.get(url).json()["current"]
    assert post("/install", dry_run=False).status_code == 200       # an update switches on and keeps the settings
    assert addon.read_bytes() == L.ADDON.read_bytes() and not off.exists() and ini.read_text().split() == ["[night]", "dutch=0", "mode=3", "strength=70"]
    ini.write_text("[night]\ndutch=1\n")
    assert post("/mode", mode="beams").status_code == 200 and sorted(ini.read_text().split()) == ["[night]", "dutch=1", "mode=3"]
    print("OK   mode, on, off and update")

    vc = tri / VC / "Gameface/Binaries/Win64"
    add_cleo(vc)
    here, there = files(), sorted(vc.rglob("*"))
    r = c.post("/api/gta/night/vc/install", json={"dry_run": False, "lang": "en"})
    assert r.status_code == 200 and (vc / L.ADDON_NAME).read_bytes() == L.ADDON.read_bytes(), r.text
    assert (vc / L.INI_NAME).read_text().split() == ["[night]", "dutch=0", "mode=1"] and files() == here
    assert c.get("/api/gta/night/vc").json()["mode"] == "glow" and c.get(url).json()["mode"] == "beams"
    assert c.post("/api/gta/night/vc/restore").json()["removed"] == 3 and sorted(vc.rglob("*")) == there and files() == here
    assert c.get("/api/gta/night/gta3").status_code == 404 and c.get("/api/gta/night/gta4").status_code in (400, 404)
    print("OK   each game on its own")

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
    test_same_modes()
    test_app()
    print("all OK")
