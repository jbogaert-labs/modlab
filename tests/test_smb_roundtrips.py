"""Fewer round trips to the game PC: full back-up into a new folder (fh6_gamefiles.FreshCopy), back-up list that only
reads new manifests, car list scan that only reads changed files.
Run: python tests/test_smb_roundtrips.py"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="modlab_rt_"))
GAME = TMP / "game"
os.environ.update(MODLAB_DATA=str(TMP / "data"), MODLAB_GAME_REF=str(GAME), MODLAB_TELEMETRY_PORT="0",
                  MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"), MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1")
from fastapi import HTTPException  # noqa: E402
from test_dircache import FakeSmb, make  # noqa: E402
from plugins import fh6_gamefiles as G  # noqa: E402

XML = '<ModularCar><Channel Name="Exhaust" Stock="{0}" Race="{0}"/><Channel Name="Engine" Stock="V8_NA_E"/></ModularCar>'


class PcSmb(FakeSmb):
    """Also copies on the 'game PC' itself and counts what is asked."""
    copies, made, broken = 0, 0, False

    def copyfile(self, a, b, **kw):
        if self.broken:
            raise OSError("not supported")
        self.copies += 1
        shutil.copyfile(self._p(a), self._p(b))

    def makedirs(self, unc, exist_ok=False, **kw):
        self.made += 1
        super().makedirs(unc, exist_ok=exist_ok)


def test_fresh_copy():
    G.SERVER_COPY_MIN = 1000
    for broken in (False, True):
        fs = make()
        sm = fs._sm = PcSmb(fs._sm.root)
        sm.broken = broken
        data = {"media/a.bin": b"a" * 10, "media/b.bin": b"b" * 999, "media/Audio/big.zip": os.urandom(5000), "media/leeg": b""}
        for rel, b in data.items():
            (sm.root / "Games" / rel).write_bytes(b)
        done = []
        cp = G.FreshCopy(fs, fs, "bk/files")
        for rel, b in data.items():
            assert cp.copy(rel, rel, len(b), progress=done.append) == (len(b), hashlib.sha256(b).hexdigest())
        cp.check()
        assert all((sm.root / "Games/bk/files" / rel).read_bytes() == b for rel, b in data.items())
        assert sum(done) == 6009 and sm.made == 2 and sm.copies == (0 if broken else 1), (sum(done), sm.made, sm.copies)
        (sm.root / "Games/bk/files/media/b.bin").write_bytes(b"short")
        try:
            cp.check()
        except HTTPException as e:
            assert "b.bin" in e.detail
        else:
            raise AssertionError("a truncated copy must be noticed")
    print("OK   full back-up: content, sizes checked, large files copied by the game PC, fallback through ModLab")


def wait(c, url):
    for _ in range(400):
        s = c.get(url).json()
        if s["state"] != "running":
            assert s["state"] == "done", s
            return s
        time.sleep(0.02)
    raise AssertionError("job keeps running")


def test_app():
    cars = GAME / "media" / "Audio" / "ModularCars"
    cars.mkdir(parents=True)
    (GAME / "mediapc" / "Audio" / "EngineSynth").mkdir(parents=True)
    (GAME / "mediapc" / "Audio" / "EngineSynth" / "x.zip").write_bytes(b"PK")
    for i in range(20):
        (cars / f"MAK_C{i:02}-Engine.xml").write_text(XML.format(f"V8_NA_{i}"))
    import app as modlab
    from fastapi.testclient import TestClient
    from plugins.fh6_cars import LocalFS
    c = TestClient(modlab.app)
    reads, orig = [], LocalFS.open
    LocalFS.open = lambda self, rel: (reads.append(rel), orig(self, rel))[1]

    def scan():
        reads.clear()
        assert c.post("/api/cars/scan", json={}).status_code == 200
        wait(c, "/api/cars/scan")
        return {x["code"]: x["exhaust"] for x in c.get("/api/cars?limit=200").json()["items"]}, len(reads)
    first, n = scan()
    assert len(first) == 20 and n == 20, (len(first), n)
    assert scan() == (first, 0), "nothing changed: nothing read"
    (cars / "MAK_C03-Engine.xml").write_text(XML.format("V8_NA_X"))          # same size, other date
    os.utime(cars / "MAK_C03-Engine.xml", (1, 1))
    (cars / "MAK_C04-Engine.xml").unlink()
    (cars / "MAK_C99-Engine.xml").write_text(XML.format("V8_NA_9"))
    got, n = scan()
    assert n == 2 and got["MAK_C03"] == "V8_NA_X" and "MAK_C04" not in got and got["MAK_C99"] == "V8_NA_9", (n, got)
    idx = TMP / "data" / "cars" / "index.json"
    d = json.loads(idx.read_text())
    idx.write_text(json.dumps({**d, "reader": "older version"}))
    assert scan() == (got, 20), "after an update of ModLab everything is read again"
    print("OK   car list: only new and changed files are read")

    assert c.post("/api/backupall/start", json={"label": "one"}).status_code == 200
    wait(c, "/api/backupall/status")
    root = TMP / "data" / "backups" / "full"
    bdir = next(p for p in root.iterdir() if p.is_dir())

    def listing():
        reads.clear()
        r = c.get("/api/backupall/list").json()["items"]
        return r, len(reads)
    a, n = listing()
    assert a[0]["complete"] and a[0]["label"] == "one" and n == 1 and listing()[1] == 1, "just written: still read"
    os.utime(bdir, (time.time() - 100,) * 2)
    assert listing() == (a, 1) and listing() == (a, 0), "older and unchanged: remembered"
    man = json.loads((bdir / "manifest.json").read_text())
    man["label"] = "changed"
    new = bdir / "m.tmp"
    new.write_text(json.dumps(man))
    os.replace(new, bdir / "manifest.json")
    b, n = listing()
    assert b[0]["label"] == "changed" and n == 1, (b, n)
    LocalFS.open = orig
    print("OK   back-up list: only new or changed manifests are read")


if __name__ == "__main__":
    test_fresh_copy()
    test_app()
    print("all OK")
