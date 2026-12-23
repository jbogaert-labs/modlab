"""Regressie (zwarte FH6-kaart, 18-12-2026): SmbFS.open mag een bestand op de game-pc niet exclusief openen, anders kan
de game het niet lezen zolang ModLab het (in een cache) openhoudt.

Shared folder window: a wrong password is refused, also while ModLab already has an open connection to the game PC.

    python tests/test_smb_share_access.py
"""
import os
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

calls = []
fake = types.ModuleType("smbclient")
fake.register_session = lambda *a, **k: None
fake.open_file = lambda path, mode="r", **kw: calls.append((path, mode, kw)) or object()
sys.modules["smbclient"] = fake

from plugins.fh6_cars import SmbFS  # noqa: E402

fs = SmbFS("pc", "c", "u", "p", "Games/Forza Horizon 6")
fs.open("media/UI/Textures/Data_Bound/Map_Brio_Summer.zip")
path, mode, kw = calls[-1]
assert mode == "rb" and kw.get("share_access") == "rwd", calls[-1]
assert path.endswith("\\Map_Brio_Summer.zip")
print("OK   SmbFS.open deelt het bestand (share_access='rwd')")


# ---------------------------------------------------------------- a wrong password while a connection is open
os.environ.update(MODLAB_DATA=tempfile.mkdtemp(prefix="modlab_smb_"), MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1",
                  MODLAB_TELEMETRY_PORT="0")
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

sessions = set()


def register_session(server, username=None, password=None, **kw):   # like smbprotocol: an open session is used again
    if server not in sessions:
        if password != "right":
            raise ValueError("LogonFailure: the attempted logon is invalid")
        sessions.add(server)


def scandir(path, **kw):
    if gone:
        raise ValueError("timed out")
    return iter(())


gone = False
fake.register_session, fake.scandir = register_session, scandir
fake.delete_session = lambda server, **kw: sessions.discard(server)
c = TestClient(modlab.app)
body = {"mode": "smb", "server": "pc", "share": "Mods", "username": "u"}
assert c.post("/api/source/test", json={**body, "password": "right"}).status_code == 200
assert c.post("/api/source", json={**body, "password": "right"}).status_code == 200
r = c.post("/api/source/test", json={**body, "password": "wrong"})
assert r.status_code == 502 and r.json()["detail"].startswith("Aanmelden op de game-pc lukt niet"), r.text
assert c.post("/api/source/test", json=body).status_code == 200     # the saved password still works
print("OK   a wrong password is refused while a connection is open")
assert c.post("/api/source/detect", json={}).json()["fh6"] == []
gone = True
r = c.post("/api/source/detect", json={"full": True})
if r.status_code == 200:    # the folder list was still in memory
    from plugins import dircache
    dircache.changed()
    r = c.post("/api/source/detect", json={"full": True})
assert r.status_code == 502, r.text
print("OK   a share that cannot be read is an error, not 'no games found'")
