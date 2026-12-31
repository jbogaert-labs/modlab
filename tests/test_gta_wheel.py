"""Steering wheel for San Andreas (plugins/gta_wheel.py): the programs, the address, on and off, refuse. No game and no internet.

    python tests/test_gta_wheel.py"""
import io
import os
import re
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_mods, gta_wheel as L  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402


def test_same_numbers():
    code = lambda p: (ROOT / "addons" / p).read_text()      # noqa: E731
    assert re.search(r"PORT = (\d+)", code("gta-wheel/protocol.h"))[1] == str(L.PORT)
    assert Path(L.INI).name in code("gta-mods/handling/modlab_gta_handling.cpp")
    assert Path(L.INI).name.encode("utf-16-le") in (gta_mods.DLLS / L.MODEL).read_bytes(), "the DLL in vendor does not know the wheel"
    assert all(f"COPY {d}/gta-wheel/ " in (ROOT / "Dockerfile").read_text() for d in ("vendor", "assets")), "the image must hold the programs"
    assert re.search(r"define FORCE_FEEDBACK (\d)", code("gta-wheel/version.h"))[1] == "0", "force feedback is not proven on real wheels yet"
    print("OK   same numbers as the program and the driving model")


def test_address():
    assert L.wanted("") == L.wanted(None) == L.wanted("127.0.0.1") == L.HERE and L.wanted(" 203.0.113.30 ") == "203.0.113.30"
    for wrong in ("?", "203.0.113", "203.0.113.300", "0.0.0.0", "255.255.255.255", "224.0.0.1", "pc", "::1", 3232235806, ["203.0.113.1"], True, "203.0.113.1\nfrom = 203.0.113.2"):
        try:
            L.wanted(wrong)
        except L.HTTPException as e:
            assert e.status_code == 400
        else:
            raise AssertionError(f"accepted: {wrong!r}")
    assert L.address_of("; from = 1.2.3.4\r\n  from=203.0.113.5\r\n") == "203.0.113.5" and L.address_of("") is None
    print("OK   addresses")


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtawheel_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    get, post = lambda: c.get("/api/gta/wheel/sa").json(), lambda path, **b: c.post("/api/gta/wheel/sa" + path, json=b)      # noqa: E731
    add_cleo(win)
    ini = win / L.INI

    for system, program, start in (("windows", "modlab-wheel.exe", b"MZ"), ("linux", "modlab-wheel", b"\x7fELF")):
        r = c.get(f"/api/gta/wheel/program/{system}")
        assert r.status_code == 200 and f"modlab-wheel-{system}.zip" in r.headers["content-disposition"], r.text[:200]
        z = zipfile.ZipFile(io.BytesIO(r.content))
        assert z.testzip() is None and sorted(z.namelist()) == ["modlab-wheel/README.txt", f"modlab-wheel/{program}"]
        assert z.read(f"modlab-wheel/{program}").startswith(start) and z.getinfo(f"modlab-wheel/{program}").external_attr >> 16 & 0o111
        text = z.read("modlab-wheel/README.txt")
        assert (b"--xbox" if system == "linux" else b"ViGEmBus") in text, "the manual must explain the other games"
        assert text.decode("ascii") and str(L.PORT).encode() in text and (b"\r\n" in text) == (system == "windows")
    assert c.get("/api/gta/wheel/program/mac").status_code == 404
    print("OK   the programs as a zip")

    ov = get()
    assert ov["model"] == "none" and not ov["on"] and ov["address"] is None and not ov["running"], ov
    assert post("/on").status_code == 409 and not ini.exists() and post("/off").json() == {"on": False}
    r = c.post("/api/gta/mods/sa/install", json={"ids": ["handling"], "dry_run": False})
    assert r.status_code == 200, r.text
    assert get()["model"] == "on"
    assert post("/on", address="1.2.3").status_code == 400 and not ini.exists()
    assert post("/on").json() == {"on": True, "address": None} and ini.read_bytes().endswith(b"from = 127.0.0.1\r\n")
    assert (ov := get())["on"] and ov["address"] is None
    assert post("/on", address="203.0.113.30").json()["address"] == "203.0.113.30" and get()["address"] == "203.0.113.30"
    assert ini.read_text().count("from =") == 1
    real = modlab.C.gta.refuse_if_running

    def refuse(f, g):
        raise L.HTTPException(409, "draait")
    modlab.C.gta.refuse_if_running = refuse
    try:
        busy = [post("/on").status_code, post("/off").status_code]
    finally:
        modlab.C.gta.refuse_if_running = real
    assert busy == [409, 409] and get()["address"] == "203.0.113.30", busy
    c.post("/api/gta/mods/sa/toggle", json={"ids": ["handling"], "enabled": False})
    assert get()["model"] == "off"
    c.post("/api/gta/mods/sa/toggle", json={"ids": ["handling"], "enabled": True})
    (win / "CLEO" / L.MODEL).write_bytes(b"older")
    assert get()["model"] == "old"
    assert post("/off").json() == {"on": False} and not ini.exists() and not get()["on"]
    post("/on")
    c.post("/api/gta/mods/sa/remove", json={"ids": ["handling"]})
    assert not ini.exists() and get()["model"] == "none"
    print("OK   on, address, refuse while the game runs, off, gone with the driving model")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    test_same_numbers()
    test_address()
    test_app()
    print("ALL OK")
