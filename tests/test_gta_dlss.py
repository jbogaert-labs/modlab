"""DLSS for San Andreas (plugins/gta_dlss.py): the add-on and the file of NVIDIA, with a made-up signer. No game and no internet.

    python tests/test_gta_dlss.py"""
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from cryptography.x509.oid import ExtendedKeyUsageOID

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import authenticode as A  # noqa: E402
from plugins import gta_dlss as D  # noqa: E402
from signed_pe import certificate, program, sign  # noqa: E402
from test_gta import make_share  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402

ROOT_CA = certificate("Test root", ca=True)
MIDDLE = certificate("Test middle", ROOT_CA, ca=True)
NVIDIA = certificate("NVIDIA Corporation", MIDDLE)


def dlss(version=(310, 9, 16, 0), internal="DLSS", by=NVIDIA, chain=(MIDDLE,)) -> bytes:
    return sign(program(version, InternalName=internal, FileVersion=",".join(map(str, version))), by, *chain)


def game(version=D.GAME_VERSION) -> bytes:
    return program((1, 0, 112, 6680), FileVersion=version, InternalName="Grand Theft Auto")


def add_game(win: Path, dll: bytes) -> Path:
    """The program of the supported version and a DLSS file. Gives the place of that file."""
    (win / "SanAndreas.exe").write_bytes(game())
    p = win.parents[2] / D.DLL
    p.parent.mkdir(parents=True)
    p.write_bytes(dll)
    return p


def test_signature():
    trusted = [ROOT_CA.cert]
    good = dlss()
    assert A.signer(good, trusted) == "NVIDIA Corporation"
    assert A.signer(dlss(by=certificate("NVIDIA Corporation", ROOT_CA), chain=()), trusted) == "NVIDIA Corporation"
    changed = bytearray(good)
    changed[1100] ^= 1
    fake_root = certificate("Test root", ca=True)
    fake = certificate("NVIDIA Corporation", fake_root)
    other = dlss((9, 9, 9, 9))
    not_ca = certificate("Test middle", ROOT_CA)            # a normal certificate cannot make others
    for name, data in {
        "changed": bytes(changed), "not signed": program(InternalName="DLSS"), "something behind it": good + b"\0" * 8, "cut off": good[:-8],
        "no program": b"MZ", "empty": b"", "same names, other root": dlss(by=fake, chain=(fake_root,)), "chain missing": dlss(chain=()),
        "made by a normal certificate": dlss(by=certificate("NVIDIA Corporation", not_ca), chain=(not_ca,)),
        "certificate of a website": dlss(by=certificate("NVIDIA Corporation", MIDDLE, usage=ExtendedKeyUsageOID.SERVER_AUTH)),
        "signature of another key": sign(program(InternalName="DLSS"), NVIDIA._replace(key=fake.key), MIDDLE),
        "signature of another file": other[:A.layout(other)["cert"][0]] + good[A.layout(good)["cert"][0]:],
    }.items():
        try:
            A.signer(data, trusted)
        except A.Invalid:
            continue
        raise AssertionError(name)
    assert len(A._roots()) > 50
    try:
        A.signer(good)
        raise AssertionError("the made-up root is trusted")
    except A.Invalid:
        pass
    # a damaged signature is refused, never a crash. A byte that is not covered (the padding and some tags) may pass.
    at = A.layout(good[:4096])["cert"][0]
    for i in range(at, len(good), 7):
        b = bytearray(good)
        b[i] ^= 0xFF
        try:
            assert A.signer(bytes(b), trusted) == "NVIDIA Corporation"
        except A.Invalid:
            pass
    print("OK   signature: only an unchanged file of a trusted signer")


def test_same_numbers():
    """The plugin and the add-on give the modes the same numbers and mean the same version of the game."""
    core = (ROOT / "addons/gta-dlss/dlss_core.h").read_text()
    names = re.search(r"enum Mode \{ ([^}]*), MODES \}", core)[1].split(", ")
    assert [names[D.MODES[k]] for k in ("quality", "high", "dlaa")] == ["QUALITY", "HIGH", "DLAA"], names
    assert f"SanAndreas.exe {D.GAME_VERSION}," in core
    print("OK   same modes and version as the add-on")


def test_not_included():
    """The licence of NVIDIA does not allow ModLab to hand out the file."""
    found = [p for p in ROOT.rglob("*") if p.name.lower().startswith("nvngx") and "node_modules" not in p.parts]
    assert not found, found
    print("OK   no file of NVIDIA in the repository")


def test_app():
    assert D.ADDON.is_file() and all(
        f"COPY {d}/ " in (ROOT / "Dockerfile").read_text() for d in ("vendor/gta-dlss", "addons/gta-dlss/cleo")), "the image must hold the add-on"
    tmp = Path(tempfile.mkdtemp(prefix="modlab_gtadlss_"))
    share, tri = make_share(tmp)
    win = tri / SA / "Gameface/Binaries/Win64"
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    A._roots = lambda: (ROOT_CA.cert,)
    c = TestClient(modlab.app)
    url = "/api/gta/dlss/sa"
    post = lambda path, **b: c.post(url + path, json=b)     # noqa: E731
    files = lambda: {p: p.read_bytes() for p in (tri / SA).rglob("*") if p.is_file()}      # noqa: E731
    backup = lambda r: (share / "Games/ModLab-backups/gta-trilogy" / r["backup"] / "manifest.json").is_file()      # noqa: E731

    # ---- the add-on
    add_cleo(win)
    ov = c.get(url).json()          # the program of make_share has no version
    assert not ov["supported"] and ov["game_version"] == "" and ov["dll"] == {"found": False, "version": "", "previous": None}, ov
    old = dlss((2, 3, 4, 0), "DLSSv2")
    dll = add_game(win, old)
    (win / "SanAndreas.exe").write_bytes(game("1.0.113.1"))
    assert c.get(url).json()["game_version"] == "1.0.113.1"
    r = post("/install", dry_run=False)
    assert r.status_code == 409 and D.GAME_VERSION in r.text, r.text
    (win / "SanAndreas.exe").write_bytes(game())
    shutil.move(win / "CLEO", tmp / "CLEO")
    assert post("/install", dry_run=False).status_code == 409 and not c.get(url).json()["cleo"]      # nothing would load it
    shutil.move(tmp / "CLEO", win / "CLEO")
    before = files()
    addon, ini, log = (win / n for n in (D.ADDON_NAME, D.INI_NAME, D.LOG_NAME))

    ov = c.get(url).json()
    assert ov["supported"] and ov["reshade"] and ov["cleo"] and not ov["installed"] and ov["mode"] == "quality" and ov["last_run"] == "", ov
    assert ov["dll"] == {"found": True, "version": "2.3.4", "previous": None}, ov
    assert post("/mode", mode="dlaa").status_code == 404 and post("/restore").json()["removed"] == 0
    assert post("/install").json() == {"dry_run": True, "update": False} and files() == before
    for wrong in ("ultra", 2, ["dlaa"], {}):
        assert post("/install", dry_run=False, mode=wrong).status_code == 400 and post("/mode", mode=wrong).status_code == 400, wrong
    r = post("/install", dry_run=False)
    assert r.status_code == 200 and backup(r.json()), r.text
    assert addon.read_bytes() == D.ADDON.read_bytes() and (win / D.SCRIPT_NAME).read_bytes() == D.SCRIPT_SRC.read_bytes()
    assert ini.read_text().split() == ["[dlss]", "dutch=1", "mode=0"], "a new user starts with the size of the game"
    ov = c.get(url).json()
    assert ov["installed"] and ov["current"] and ov["mode"] == "quality", ov
    ready = "13:25:40 ModLab DLSS: ready\n"
    size = "13:25:41 DLAA 100%: 1.0000 of 3840 x 2160, so the game renders 3840 x 2160 (calculated)\n"
    menu = "13:26:00 nothing changed: not on Quality in the menu\n"
    for text, want in ((ready + size, "working"), (ready, "working"), (ready + size + menu, "menu"), (ready + menu + size, "working"),
                       (ready + "13:25:41 nothing changed: DLSS off\n", "menu"),
                       (ready + size + "13:27:00 stopped: something else changed the size of Quality\n", "stopped"),
                       ("13:25:40 ModLab DLSS: not active, does not fit: code of the DLSS plugin\n", "missing"),
                       ("13:25:39 ModLab DLSS: skipped once, because the game ended right after the last start\n", "skipped")):
        log.write_text(text)
        assert c.get(url).json()["last_run"] == want, text
    print("OK   install with backup, state and log")

    assert post("/mode", mode="dlaa").json() == {"mode": "dlaa"} and ini.read_text().split() == ["[dlss]", "dutch=1", "mode=2"]
    addon.write_bytes(b"older version")
    assert not c.get(url).json()["current"]
    assert post("/install", dry_run=False).status_code == 200       # an update keeps the mode
    assert addon.read_bytes() == D.ADDON.read_bytes() and ini.read_text().split() == ["[dlss]", "dutch=1", "mode=2"]
    ini.write_text("[dlss]\ndutch=0\n")
    assert post("/mode", mode="high").status_code == 200 and sorted(ini.read_text().split()) == ["[dlss]", "dutch=0", "mode=1"]
    (win / (D.LOG_NAME + ".1")).write_text("older")
    r = post("/restore").json()
    assert r["removed"] == 5 and backup(r) and files() == before, r
    real = D.G.open_write

    def broken_at(end):
        def broken(f, rel):
            if rel.endswith(end):
                raise OSError("disk full")
            return real(f, rel)
        return broken
    careless = TestClient(modlab.app, raise_server_exceptions=False)
    D.G.open_write = broken_at(D.ADDON_NAME)
    try:
        assert careless.post(url + "/install", json={"dry_run": False}).status_code >= 500
    finally:
        D.G.open_write = real
    assert files() == before
    print("OK   mode, update and removal, a failed install is undone")

    # ---- the file of NVIDIA
    def upload(data, name=D.DLL_NAME, dry_run=False, client=c):
        return client.post(url + "/dll", files={"file": (name, data)}, data={"dry_run": str(dry_run).lower()})
    new = dlss()
    for name in ("nvngx_dlssnr.dll", "nvngx_dlssd.dll", "nvngx_dlss (1).dll", "sl.dlss.dll", "nvngx_dlss.dll.exe"):
        r = upload(new, name)
        assert r.status_code == 400 and "precies die naam" in r.text, name
    stranger = certificate("Somebody else", MIDDLE)
    for name, data in {"other DLSS part": dlss(internal="DLSS-RR"), "ray reconstruction": dlss(internal="DLSSD"), "no name": dlss(internal=""),
                       "other signer": dlss(by=stranger), "not signed": program(InternalName="DLSS"), "changed": new.replace(b"D\0L\0S\0S", b"D\0L\0S\0T"),
                       "text": b"hello"}.items():
        for dry in (True, False):
            assert upload(data, dry_run=dry).status_code == 400, name
    D.MAX_DLL, limit = 1000, D.MAX_DLL
    assert upload(new).status_code == 413
    D.MAX_DLL = limit
    r = c.post(url + "/dll", files={"file": (D.DLL_NAME, new)}).json()        # only a check unless asked otherwise
    assert r["dry_run"] and r["new"]["version"] == "310.9.16" and len(r["new"]["sha256"]) == 64 and r["old"]["version"] == "2.3.4" and not r["same"], r
    assert files() == before and post("/dll/restore").status_code == 404
    print("OK   DLSS file: other names, other files and other signers are refused")

    D.G.open_write = broken_at(D.DLL_NAME)
    try:
        assert upload(new, client=careless).status_code >= 500
    finally:
        D.G.open_write = real
    assert files() == before and c.get(url).json()["dll"]["previous"] is None
    r = upload(new).json()
    assert backup(r) and dll.read_bytes() == new and {p.name for p in dll.parent.iterdir()} == {D.DLL_NAME}, r
    assert c.get(url).json()["dll"] == {"found": True, "version": "310.9.16", "previous": "2.3.4"}
    r = upload(new).json()
    assert r["same"] and "backup" not in r
    newer = dlss((310, 10, 0, 0))
    assert upload(newer, r"C:\Downloads\NVNGX_DLSS.dll").status_code == 200 and dll.read_bytes() == newer
    r = post("/dll/restore").json()
    assert r["version"] == "310.9.16" and backup(r) and dll.read_bytes() == new
    assert post("/dll/restore").json()["version"] == "2.3.4" and files() == before
    assert post("/dll/restore").status_code == 404
    print("OK   DLSS file: replace and put back, step by step")

    D_running, D.G.locked = D.G.locked, lambda f, p: p.endswith("SanAndreas.exe")
    try:
        assert c.get(url).json()["running"]
        for r in (post("/install", dry_run=False), post("/restore"), upload(new), post("/dll/restore")):
            assert r.status_code == 409 and "draait" in r.text, r.text
    finally:
        D.G.locked = D_running
    dll.unlink()
    assert upload(new).status_code == 404
    (win / "dxgi.dll").unlink()
    assert not c.get(url).json()["reshade"] and post("/install", dry_run=False).status_code == 409
    shutil.rmtree(tmp, ignore_errors=True)
    print("OK   nothing is written while the game runs or without ReShade")


if __name__ == "__main__":
    test_signature()
    test_same_numbers()
    test_not_included()
    test_app()
    print("all OK")
