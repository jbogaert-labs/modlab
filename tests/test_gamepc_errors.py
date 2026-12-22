"""Errors from the game PC give a clear answer instead of an HTTP 500 (live crash log, 20-12-2026):

- writing over an existing file no longer fails with 'File exists' (STATUS_OBJECT_NAME_COLLISION);
- a file the game has open gives 409 'close the game first' (STATUS_SHARING_VIOLATION);
- a stuck SMB connection ('Request requires 1 credits but only 0 credits are available') is retried once on a fresh
  connection, and otherwise answered with 503 'try again';
- an unreachable download server gives 502 instead of a ConnectionError traceback;
- the game PC's address never appears in these messages.

    python tests/test_gamepc_errors.py
"""
import errno
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_gamepc_err_"))
os.environ["MODLAB_DATA"] = str(TMP / "data")
os.environ["MODLAB_TOOL"] = str(ROOT / "vendor" / "fh6synth")
sys.path.insert(0, str(ROOT))

from smbprotocol.exceptions import SMBException, SMBOSError  # noqa: E402

COLLISION, SHARING, DENIED = 0xC0000035, 0xC0000043, 0xC0000022
NOT_FOUND = 0xC0000034

fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


# ---------------------------------------------------------------- fake share with Windows rename semantics
class Share:
    def __init__(self):
        self.files, self.locked, self.no_replace, self.calls = {}, set(), set(), []

    def _need(self, p):
        if p not in self.files:
            raise SMBOSError(NOT_FOUND, p)

    def replace(self, src, dst, **kw):
        self.calls.append(("replace", src, dst))
        self._need(src)
        if dst in self.locked:
            raise SMBOSError(SHARING, dst)
        if dst in self.no_replace and dst in self.files:
            raise SMBOSError(DENIED, dst)
        self.files[dst] = self.files.pop(src)

    def rename(self, src, dst, **kw):
        self.calls.append(("rename", src, dst))
        self._need(src)
        if src in self.locked:
            raise SMBOSError(SHARING, src)
        if dst in self.files:
            raise SMBOSError(COLLISION, dst)
        self.files[dst] = self.files.pop(src)
        if src in self.no_replace:
            self.no_replace.discard(src)

    def remove(self, p, **kw):
        self.calls.append(("remove", p))
        self._need(p)
        if p in self.locked:
            raise SMBOSError(SHARING, p)
        del self.files[p]


from plugins import fh6_gamefiles as G  # noqa: E402

FINAL, TMP_ = r"\\pc\c\mods\car.pak", r"\\pc\c\mods\car.pak.modlab-part"

sm = Share()
sm.files[TMP_] = b"new"
G.smb_replace(sm, TMP_, FINAL, {})
check(sm.files == {FINAL: b"new"}, "new file: lands under its final name")

sm = Share()
sm.files.update({FINAL: b"old", TMP_: b"new"})
G.smb_replace(sm, TMP_, FINAL, {})
check(sm.files == {FINAL: b"new"}, "existing file: replaced in one step (no 'File exists')")

sm = Share()
sm.files.update({FINAL: b"old", TMP_: b"new"})
sm.no_replace.add(FINAL)
G.smb_replace(sm, TMP_, FINAL, {})
check(sm.files == {FINAL: b"new"}, f"server refuses replace: old file moved aside and cleaned up ({sorted(sm.files)})")

sm = Share()
sm.files.update({FINAL: b"old", TMP_: b"new"})
sm.locked.add(FINAL)
try:
    G.smb_replace(sm, TMP_, FINAL, {})
    check(False, "file open in the game: error expected")
except SMBOSError as e:
    check(e.ntstatus == SHARING, "file open in the game: sharing violation goes up to the caller")
check(sm.files == {FINAL: b"old"}, "file open in the game: original untouched, temp file removed")


# ---------------------------------------------------------------- stuck connection: retried once on a fresh one
class Ent:
    def __init__(self, name):
        self.name, self.smb_info = name, types.SimpleNamespace(end_of_file=5)

    def is_dir(self):
        return False


state = {"fail": 1, "deleted": [], "sessions": 0}
fake = types.ModuleType("smbclient")


def _register(*a, **k):
    state["sessions"] += 1


def _scandir(path, **kw):
    if state["fail"]:
        state["fail"] -= 1
        raise SMBException("Request requires 1 credits but only 0 credits are available")
    return iter([Ent("a.pak")])


fake.register_session = _register
fake.scandir = _scandir
fake.delete_session = lambda server, port=445, **k: state["deleted"].append((server, port))
fake.reset_connection_cache = lambda **k: state.setdefault("reset", 0) or state.__setitem__("reset", 1)
sys.modules["smbclient"] = fake

from plugins import dircache  # noqa: E402
from plugins.fh6_cars import SmbFS  # noqa: E402

fs = SmbFS("pc", "c", "u", "p", "Games")
got = [e.name for e in fs.listdir("mods")]
check(got == ["a.pak"] and state["deleted"] == [("pc", 445)] and state["sessions"] == 2,
      f"credits exhausted: connection dropped and listing retried once ({got}, {state})")

dircache.changed()          # the listing above is remembered for a few seconds
state.update(fail=2, deleted=[], sessions=0)
fs = SmbFS("pc", "c", "u", "p", "Games")
try:
    fs.listdir("mods")
    check(False, "still stuck after one retry: error expected")
except SMBException:
    check(state["sessions"] == 2, "still stuck after one retry: gives up (no endless loop)")

state.update(fail=0)
fake.scandir = lambda path, **kw: (_ for _ in ()).throw(SMBOSError(NOT_FOUND, path))
try:
    SmbFS("pc", "c", "u", "p").listdir("nope")
    check(False, "missing folder: error expected")
except SMBOSError:
    check(True, "missing folder: not retried, normal error")


# ---------------------------------------------------------------- HTTP answers
from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import requests  # noqa: E402
import app as modlab  # noqa: E402

UNC = "\\\\192.0.2.10\\c\\Games\\GTA\\~mods\\ModLab_car.pak"
RAISE = {
    "busy": lambda: (_ for _ in ()).throw(SMBOSError(SHARING, UNC)),
    "exists": lambda: (_ for _ in ()).throw(SMBOSError(COLLISION, UNC, UNC + ".off")),
    "denied": lambda: (_ for _ in ()).throw(SMBOSError(DENIED, UNC)),
    "credits": lambda: (_ for _ in ()).throw(SMBException("Request requires 1 credits but only 0 credits are available")),
    "offline": lambda: (_ for _ in ()).throw(requests.ConnectionError("Max retries exceeded with url: /x")),
    "other": lambda: (_ for _ in ()).throw(SMBOSError(NOT_FOUND, UNC)),
}


def boom(kind: str):
    RAISE[kind]()


modlab.app.router.routes.insert(0, APIRoute("/api/_test/boom/{kind}", boom, methods=["POST"]))
client = TestClient(modlab.app, raise_server_exceptions=False)

for kind, code, word in [("busy", 409, "Sluit eerst de game"), ("exists", 409, "staat al een bestand"),
                         ("denied", 403, "schrijfrechten"), ("credits", 503, "probeer opnieuw"),
                         ("offline", 502, "Downloadserver")]:
    r = client.post(f"/api/_test/boom/{kind}")
    body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    d = body.get("detail", "")
    check(r.status_code == code and word.lower() in d.lower() and body.get("detail_en"),
          f"{kind}: {code} with a readable message ({r.status_code} {d[:70]})")
    check("192.0.2.10" not in r.text, f"{kind}: no game PC address in the answer")
check("ModLab_car.pak" in client.post("/api/_test/boom/busy").json()["detail"], "busy: names the file")
check("ModLab_car.pak.off" in client.post("/api/_test/boom/exists").json()["detail"],
      "exists: names the file that is already there (rename target)")

r = client.post("/api/_test/boom/other")
check(r.status_code == 500, f"unknown SMB error: still a server error, not hidden ({r.status_code})")

# every message also has an English entry for the UI
en = (ROOT / "ui" / "i18n-en.js").read_text(encoding="utf-8")
from plugins import gamepc_errors as GE  # noqa: E402
for nl, _ in (GE.IN_USE, GE.EXISTS, GE.DENIED, GE.STALE, GE.DOWNLOAD):
    check(f'"{nl}"' in en, f"i18n-en.js translates: {nl[:50]}")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
