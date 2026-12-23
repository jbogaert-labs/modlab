"""Weather for the GTA Trilogy (plugins/gta_weather.py): install with backup, on/off, update, restore. No game and no internet.

    python tests/test_gta_weather.py"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_weather as W  # noqa: E402
from test_gta import make_share  # noqa: E402

SA = "GTA San Andreas - The Definitive Edition"


def add_cleo(win):
    """CLEO Redux with its Dylib plugin, as far as ModLab looks at it."""
    (win / "CLEO/CLEO_PLUGINS").mkdir(parents=True)
    (win / "cleo_redux64.asi").write_bytes(b"cleo")
    (win / "CLEO/CLEO_PLUGINS/dylib64.cleo").write_bytes(b"dylib")


def test_core():
    """Colours and the order of the weather, without Windows or the game."""
    cxx = shutil.which("g++") or shutil.which("clang++")
    if not cxx:
        print("SKIP weather core: no C++ compiler")
        return
    with tempfile.TemporaryDirectory() as t:
        exe = Path(t) / "core"
        subprocess.run([cxx, "-std=c++17", "-O1", "-Wall", "-o", exe, ROOT / "addons/gta-weather/test/core_test.cpp"], check=True)
        subprocess.run([exe], check=True, stdout=subprocess.DEVNULL)
    print("OK   colours and order of the weather")


def test_abi():
    """MSVC (ReShade) and MinGW (the add-on) return a handle from a member function differently: such a call crashes the game."""
    source = (ROOT / "addons/gta-weather/modlab_gta_weather.cpp").read_text()
    api = "".join(p.read_text() for p in (ROOT / "addons/gta-menu/third_party/reshade").glob("reshade_api*.hpp"))
    handles = set(re.findall(r"RESHADE_DEFINE_HANDLE\((\w+)\)", api)) | {"effect_uniform_variable", "effect_texture_variable", "effect_technique"}
    risky = {name for kind, name in re.findall(r"virtual\s+(\w+)\s+(\w+)\(", api) if kind in handles}
    assert {"find_uniform_variable", "find_technique", "get_back_buffer"} <= risky, risky
    used = {m for m in re.findall(r"->(\w+)\(", source) if m in risky}
    assert not used, f"crashes with ReShade: {used}"
    print("OK   no ReShade call that returns a handle")


def test_app():
    assert W.ADDON.is_file() and all(
        f"COPY {d}/ " in (ROOT / "Dockerfile").read_text() for d in ("vendor/gta-weather", "addons/gta-weather/cleo")), "the image must hold the add-on"
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtaweather_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    url = "/api/gta/weather/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p: p.read_bytes() for p in win.rglob("*") if p.is_file()}      # noqa: E731
    assert post("/install", dry_run=False).status_code == 409 and not c.get(url).json()["cleo"]     # nothing would load it
    add_cleo(win)
    before = files()
    script = win / W.SCRIPT_NAME
    addon, off, ini, log = (win / n for n in (W.ADDON_NAME, W.OFF, W.INI_NAME, W.LOG_NAME))

    ov = c.get(url).json()
    assert ov["reshade"] and not ov["installed"] and ov["last_run"] == "", ov
    assert post("/toggle", enabled=True).status_code == 404 and post("/restore").json()["removed"] == 0
    assert post("/install").json() == {"dry_run": True, "update": False} and files() == before
    r = post("/install", dry_run=False)
    assert r.status_code == 200 and (share / "Games/ModLab-backups/gta-trilogy" / r.json()["backup"] / "manifest.json").is_file(), r.text
    assert addon.read_bytes() == W.ADDON.read_bytes() and ini.read_text().split() == ["[weather]", "dutch=1"]
    assert script.read_bytes() == W.SCRIPT_SRC.read_bytes()
    ov = c.get(url).json()
    assert ov["installed"] and ov["enabled"] and ov["current"], ov
    for text, want in (("ModLab weather: ready\nModLab weather: working\n12:00 region 1\n", "working"), ("ModLab weather: working\nClassic Lighting off while the ModLab weather is on\n", "working"),
                       ("ModLab weather: not active, missing: weather\n", "missing"), ("ModLab weather: switched off\n", "off"),
                       ("ModLab weather: skipped once, because the game ended right after the last start\n", "skipped")):
        log.write_text(text)
        assert c.get(url).json()["last_run"] == want, text
    print("OK   install with backup, state and log")

    assert post("/toggle", enabled=False).json() == {"installed": True, "enabled": False} and off.is_file() and not addon.exists()
    off.write_bytes(b"older version")
    ini.write_text("[weather]\ndutch=0\nhaze=0.5\n")
    assert not c.get(url).json()["current"]
    assert post("/install", dry_run=False, lang="nl").status_code == 200        # an update switches on and keeps the settings
    assert addon.read_bytes() == W.ADDON.read_bytes() and not off.exists() and "haze=0.5" in ini.read_text()
    print("OK   on, off and update")

    vice = tri / "GTA Vice City - The Definitive Edition/Gameface/Binaries/Win64"
    other = "/api/gta/weather/vc"
    add_cleo(vice)
    assert c.post(other + "/install", json={"dry_run": False}).status_code == 200 and (vice / W.ADDON_NAME).is_file()
    assert c.post(other + "/restore").json()["removed"] == 3 and not (vice / W.ADDON_NAME).exists() and addon.is_file()
    assert c.get("/api/gta/weather/gta5").status_code == 400
    print("OK   each game on its own")

    r = post("/restore").json()
    assert r["removed"] == 4 and files() == before, r
    real = W.G.open_write

    def broken(f, rel):
        if rel.endswith(W.ADDON_NAME):
            raise OSError("disk full")
        return real(f, rel)
    W.G.open_write = broken
    try:
        assert TestClient(modlab.app, raise_server_exceptions=False).post(url + "/install", json={"dry_run": False}).status_code >= 500
    finally:
        W.G.open_write = real
    assert files() == before
    (win / "dxgi.dll").unlink()
    assert not c.get(url).json()["reshade"] and post("/install", dry_run=False).status_code == 409
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   restore, a failed install is undone, no install without ReShade")


if __name__ == "__main__":
    test_core()
    test_abi()
    test_app()
    print("all OK")
