"""Rain and thunder for San Andreas (plugins/gta_rain.py): install with backup, volume, on/off, update, restore. No game and no
internet.

    python tests/test_gta_rain.py"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_rain as L  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402


def test_sounds():
    """Every sound of the scene is there, and nothing else is shipped."""
    lines = [ln for ln in (L.SOUNDS / "scene.txt").read_text().splitlines() if not ln.startswith("#")]
    assert lines and all(L.SKY.match(ln) for ln in lines), lines
    used = set(re.findall(r"\S+\.ogg", " ".join(lines)))
    assert used == {p.name for p in L.SOUNDS.glob("*.ogg")} and all((L.SOUNDS / n).read_bytes()[:4] == b"OggS" for n in used), used
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert all(f"COPY {d}/ " in dockerfile for d in ("vendor/gta-ambience", "addons/gta-ambience/cleo", "assets/gta-ambience"))
    print("OK   scene and sounds belong together and are in the image")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtarain_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/rain/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p: p.read_bytes() for p in win.rglob("*") if p.is_file()}      # noqa: E731
    assert post("/install", dry_run=False).status_code == 409 and not c.get(url).json()["cleo"]     # nothing would load it
    add_cleo(win)
    before = files()
    cleo = win / "CLEO"
    dll, script, ini, log, scene = (cleo / n for n in (L.DLL_NAME, L.SCRIPT_NAME, L.INI_NAME, L.LOG_NAME, L.SCENE))

    ov = c.get(url).json()
    assert not ov["installed"] and not ov["enabled"] and ov["volume"] == 100 and ov["last_run"] == "", ov
    assert post("/toggle", enabled=True).status_code == 404 and post("/volume", volume=80).status_code == 404
    assert post("/restore").json()["removed"] == 0
    assert post("/install").json() == {"dry_run": True, "update": False} and files() == before
    for wrong in ("loud", 3, 201, 80.5, True, [80], {}):
        assert post("/install", dry_run=False, volume=wrong).status_code == 400 and post("/volume", volume=wrong).status_code == 400, wrong
    r = post("/install", dry_run=False, volume=80)
    assert r.status_code == 200 and (share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").is_file(), r.text
    assert dll.read_bytes() == L.DLL.read_bytes() and script.read_bytes() == L.SCRIPT_SRC.read_bytes()
    assert ini.read_text().split() == ["[ambience]", "in_car=100", "volume=80", "rain_thunder=1"]
    assert {p.name for p in (cleo / L.FOLDER).iterdir()} == {p.name for p in L.SOUNDS.iterdir()} - {"SOURCE.md"}
    ov = c.get(url).json()
    assert ov["installed"] and ov["enabled"] and ov["current"] and ov["volume"] == 80, ov
    for text, want in (("rain and lightning of the game: found\n", "working"), ("rain and lightning of the game: not found, there is no rain\n", "missing"),
                       ("the game ended right after the surroundings started last time: skipped this once\n", "skipped")):
        log.write_text(text)
        assert c.get(url).json()["last_run"] == want, text
    print("OK   install with backup, state and log")

    assert post("/volume", volume=120).json() == {"volume": 120} and "volume=120" in ini.read_text().split()
    assert post("/toggle", enabled=False).json() == {"installed": True, "enabled": False} and "rain_thunder=0" in ini.read_text().split()
    assert not c.get(url).json()["enabled"]
    # An older version with sounds of the surroundings next to it: those stay, the settings too.
    other = "shot sea -12 6 14 wave-1.ogg"
    scene.write_text(f"# older\n{other}\nloop rain -9 rain-light.ogg\n")
    dll.write_bytes(b"older version")
    ini.write_text("[ambience]\nvolume=70\nin_car=50\nkey_toggle=117\nsurroundings=0\nrain_thunder=0\n")
    assert not c.get(url).json()["current"]
    assert post("/install", dry_run=False).json()["update"]
    assert ini.read_text().split() == ["[ambience]", "volume=70", "in_car=50", "key_toggle=117", "surroundings=0", "rain_thunder=1"]
    assert scene.read_text() == (L.SOUNDS / "scene.txt").read_text() + other + "\n" and c.get(url).json()["current"]
    print("OK   volume, on, off, update")

    for key, folder in (("vc", "GTA Vice City"), ("gta3", "GTA III")):
        there = tri / f"{folder} - The Definitive Edition/Gameface/Binaries/Win64"
        there.mkdir(parents=True, exist_ok=True)
        add_cleo(there)
        other = f"/api/gta/rain/{key}"
        assert c.post(other + "/install", json={"dry_run": False}).status_code == 200 and (there / "CLEO" / L.DLL_NAME).is_file(), key
        assert c.post(other + "/restore").json()["removed"] == 15 and not (there / "CLEO" / L.DLL_NAME).exists() and dll.is_file(), key
    assert c.get("/api/gta/rain/gta5").status_code == 400
    print("OK   each game on its own")

    assert post("/restore").json()["removed"] == 16 and files() == before and not (cleo / L.FOLDER).exists()
    real = L.G.open_write

    def broken(f, rel):
        if rel.endswith(L.SCRIPT_NAME):
            raise OSError("disk full")
        return real(f, rel)
    L.G.open_write = broken
    try:
        assert TestClient(modlab.app, raise_server_exceptions=False).post(url + "/install", json={"dry_run": False}).status_code >= 500
    finally:
        L.G.open_write = real
    assert files() == before
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   restore, a failed install is undone")


if __name__ == "__main__":
    test_sounds()
    test_app()
    print("all OK")
