"""Film look for GTA III, Vice City and San Andreas (plugins/gta_camera.py): install with backup, effects, on/off, update, restore. No game and no internet.

    python tests/test_gta_camera.py"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_camera as L  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402

VC = "GTA Vice City - The Definitive Edition"


def test_app():
    assert L.ADDON.is_file() and all(
        f"COPY {d}/ " in (ROOT / "Dockerfile").read_text() for d in ("vendor/gta-camera", "addons/gta-camera/cleo")), "the image must hold the add-on"
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtacamera_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/camera/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p: p.read_bytes() for p in win.rglob("*") if p.is_file()}      # noqa: E731
    assert post("/install", dry_run=False).status_code == 409 and not c.get(url).json()["cleo"]     # nothing would load it
    add_cleo(win)
    before = files()
    addon, off, ini, log = (win / n for n in (L.ADDON_NAME, L.OFF, L.INI_NAME, L.LOG_NAME))

    ov = c.get(url).json()
    assert ov["reshade"] and not ov["installed"] and ov["film"] and not ov["soft"] and ov["last_run"] == "", ov
    assert post("/toggle", enabled=True).status_code == 404 and post("/settings", soft=True).status_code == 404
    assert post("/restore").json()["removed"] == 0
    assert post("/install").json() == {"dry_run": True, "update": False} and files() == before
    for wrong in ("on", 1, [True], {}, None):
        assert post("/install", dry_run=False, soft=wrong).status_code == 400 and post("/settings", film=wrong).status_code == 400, wrong
    assert post("/settings").status_code == 400
    r = post("/install", dry_run=False)
    assert r.status_code == 200 and (share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").is_file(), r.text
    assert addon.read_bytes() == L.ADDON.read_bytes() and (win / L.SCRIPT_NAME).read_bytes() == L.SCRIPT_SRC.read_bytes()
    assert sorted(ini.read_text().split()) == ["[camera]", "dutch=1", "film=1", "soft=0"]
    ov = c.get(url).json()
    assert ov["installed"] and ov["enabled"] and ov["current"] and ov["film"] and not ov["soft"], ov
    for text, want in (("ModLab camera: ready\nlook on, soft distance off: 60.0 fps\n", "idle"),
                       ("ModLab camera: ready\nworking, settings of the game: temperature 6500, gain 1.00, toe 0.550\n", "working"), ("ModLab camera: not active, missing: r.DepthOfFieldQuality\n", "missing"),
                       ("ModLab camera: skipped once, because the game ended right after the last start\n", "skipped")):
        log.write_text(text)
        assert c.get(url).json()["last_run"] == want, text
    print("OK   install with backup, state and log")

    assert post("/settings", soft=True).json() == {"film": True, "soft": True} and "soft=1" in ini.read_text().split()
    assert post("/toggle", enabled=False).json() == {"installed": True, "enabled": False} and off.is_file() and not addon.exists()
    off.write_bytes(b"older version")
    ini.write_text("[camera]\ndutch=0\nfilm=0\nsoft=1\nstrength=70\n")
    assert not c.get(url).json()["current"]
    assert post("/install", dry_run=False).status_code == 200       # an update switches on and keeps the settings
    assert addon.read_bytes() == L.ADDON.read_bytes() and not off.exists() and ini.read_text().split() == ["[camera]", "dutch=0", "film=0", "soft=1", "strength=70"]
    ini.write_text("[camera]\ndutch=1\n")
    assert post("/settings", film=False).json() == {"film": False, "soft": False} and sorted(ini.read_text().split()) == ["[camera]", "dutch=1", "film=0"]
    print("OK   effects, on, off and update")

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
    other = "/api/gta/camera/vc"
    vc = tri / VC / "Gameface/Binaries/Win64"
    add_cleo(vc)
    assert c.post(other + "/install", json={"dry_run": False}).status_code == 200 and (vc / L.ADDON_NAME).is_file() and not addon.exists()
    assert c.get(other).json()["installed"] and not c.get(url).json()["installed"] and c.get("/api/gta/camera/gta4").status_code == 400
    print("OK   each game on its own")
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   restore, a failed install is undone, no install without ReShade")


if __name__ == "__main__":
    test_app()
    print("all OK")
