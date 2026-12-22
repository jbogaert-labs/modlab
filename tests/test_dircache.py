"""Folder listings of the game PC are remembered for a few seconds (plugins/dircache.py): fewer round trips, never an
old listing after ModLab changed something, errors not kept, Server-Timing header.
Run: python tests/test_dircache.py"""
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plugins import dircache  # noqa: E402
from plugins import fh6_gamefiles as G  # noqa: E402
from plugins.fh6_cars import SmbFS  # noqa: E402


class FakeSmb:
    """smbclient on a local folder; counts the listings."""

    def __init__(self, root):
        self.root, self.lists, self.fail, self.delay = Path(root), 0, None, 0

    def _p(self, unc):
        return self.root.joinpath(*unc.strip("\\").split("\\")[2:])

    def scandir(self, unc, **kw):
        self.lists += 1
        time.sleep(self.delay)
        if self.fail:
            raise self.fail
        return [SimpleNamespace(name=e.name, is_dir=e.is_dir, stat=e.stat, smb_info=None) for e in os.scandir(self._p(unc))]

    def open_file(self, unc, mode="rb", **kw):
        return open(self._p(unc), mode)

    def makedirs(self, unc, exist_ok=False, **kw):
        os.makedirs(self._p(unc), exist_ok=exist_ok)

    def replace(self, a, b, **kw):
        os.replace(self._p(a), self._p(b))

    def rename(self, a, b, **kw):
        os.rename(self._p(a), self._p(b))

    def remove(self, unc, **kw):
        os.remove(self._p(unc))

    def rmdir(self, unc, **kw):
        os.rmdir(self._p(unc))

    def stat(self, unc, **kw):
        return os.stat(self._p(unc))


def make(user="u", base="Games", root=None):
    root = root or tempfile.mkdtemp()
    (Path(root) / "Games" / "media" / "Audio").mkdir(parents=True, exist_ok=True)
    fs = SmbFS("pc", "c", user, "p", base)
    fs._sm = FakeSmb(root)
    return fs


def names(fs, rel=""):
    return [e.name for e in fs.listdir(rel)]


def test_remembered():
    dircache.changed()
    fs = make()
    for _ in range(5):
        assert fs.find("MEDIA/audio") == "media/Audio"
    assert fs._sm.lists == 2, fs._sm.lists
    got = fs.listdir("")
    got.clear()  # a caller may do what it wants with its list
    assert names(fs) == ["media"] and fs._sm.lists == 2
    share = make(base="", root=fs._sm.root)  # same folder, seen from the root of the share
    assert names(share, "Games") == ["media"] and share._sm.lists == 0
    other = make(user="someone", root=fs._sm.root)  # other login: own answer
    assert names(other) == ["media"] and other._sm.lists == 1
    print("OK   listings remembered per login and per folder")


def test_every_change_counts():
    dircache.changed()
    fs = make()

    def step(do, want, rel=""):
        names(fs, rel)
        do()
        assert names(fs, rel) == want, (names(fs, rel), want)

    def write():
        with G.open_write(fs, "b.txt") as f:
            f.write(b"1")

    def broken():
        try:
            with G.open_write(fs, "new/c.txt") as f:
                f.write(b"1")
                raise RuntimeError("stop")
        except RuntimeError:
            pass
    step(lambda: fs.write_bytes("a.txt", b"1"), ["a.txt", "media"])
    step(write, ["a.txt", "b.txt", "media"])
    step(lambda: fs.rename("b.txt", "z.txt"), ["a.txt", "media", "z.txt"])
    step(lambda: fs.remove("z.txt"), ["a.txt", "media"])
    step(lambda: G.copy(fs, "a.txt", fs, "d.txt"), ["a.txt", "d.txt", "media"])
    step(broken, ["a.txt", "d.txt", "media", "new"])  # cancelled write: the folder is there, the file is not
    step(lambda: G.rmdir(fs, "new"), ["a.txt", "d.txt", "media"])
    print("OK   every write, rename and removal is visible at once")


def test_change_during_listing():
    dircache.changed()
    fs = make()
    fs._sm.delay = 0.3
    t = threading.Thread(target=lambda: names(fs))
    t.start()
    time.sleep(0.1)
    dircache.changed()  # a write finishes while the listing is being read
    t.join()
    names(fs)
    assert fs._sm.lists == 2, "a listing from before the change may not be kept"
    dircache.changed()
    fs._sm.lists = 0
    ts = [threading.Thread(target=lambda: names(fs)) for _ in range(8)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert fs._sm.lists == 1, fs._sm.lists
    print("OK   listing during a change not kept, simultaneous questions share one answer")


def test_errors_and_expiry():
    dircache.changed()
    fs = make()
    fs._sm.fail = OSError("gone")
    for _ in range(2):
        try:
            names(fs)
        except OSError:
            continue
        raise AssertionError("error swallowed")
    assert fs._sm.lists == 2
    fs._sm.fail = None
    assert names(fs) == ["media"]
    ttl, dircache.TTL = dircache.TTL, 0.05
    try:
        time.sleep(0.1)
        n = fs._sm.lists
        names(fs)
        assert fs._sm.lists == n + 1
        dircache.TTL = 0
        names(fs), names(fs)
        assert fs._sm.lists == n + 3
    finally:
        dircache.TTL = ttl
    print("OK   errors not kept, listings expire, 0 switches it off")


def test_server_timing():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI()
    app.add_middleware(dircache.ServerTiming)
    dircache.changed()
    fs = make()

    @app.get("/x")
    def x():
        return [names(fs), names(fs)]

    @app.get("/y")
    def y():
        return 1
    c = TestClient(app)
    h = c.get("/x").headers["server-timing"]
    assert h.startswith("smb;dur=") and '"1 calls, 1 from memory"' in h, h
    assert "server-timing" not in c.get("/y").headers
    print("OK   Server-Timing header")


if __name__ == "__main__":
    test_remembered()
    test_every_change_counts()
    test_change_during_listing()
    test_errors_and_expiry()
    test_server_timing()
    print("all OK")
