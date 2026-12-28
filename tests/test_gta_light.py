"""Removing the light of ModLab 1.26.0 from San Andreas (plugins/gta_light.py). No game and no internet.

    python tests/test_gta_light.py"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_light as L  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402


def put_light(win: Path, addon=L.ADDON_NAME):
    """The files that ModLab 1.26.0 and the add-on leave in the game."""
    for name in (addon, L.INI_NAME, L.LOG_NAME, L.SCRIPT_NAME):
        (win / name).write_bytes(b"light")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtalight_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/light/sa"
    files = lambda: {p: p.read_bytes() for p in win.rglob("*") if p.is_file()}      # noqa: E731
    add_cleo(win)
    before = files()
    assert not c.get(url).json()["installed"] and c.post(url + "/restore").json()["removed"] == 0
    for addon in (L.ADDON_NAME, L.OFF):         # switched on, and switched off
        put_light(win, addon)
        assert c.get(url).json()["installed"], addon
        r = c.post(url + "/restore").json()
        assert r["removed"] == 4 and files() == before and not c.get(url).json()["installed"], r
        assert (share / "Games/ModLab-backups/gta-trilogy" / r["backup"] / "manifest.json").is_file()
    assert c.post(url + "/install", json={"dry_run": False}).status_code in (404, 405) and files() == before
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   the light is found and removed with a backup, and cannot be installed")


if __name__ == "__main__":
    test_app()
    print("all OK")
