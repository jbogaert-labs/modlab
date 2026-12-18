"""Regressie (zwarte FH6-kaart, 18-12-2026): SmbFS.open mag een bestand op de game-pc niet exclusief openen, anders kan
de game het niet lezen zolang ModLab het (in een cache) openhoudt.

    python tests/test_smb_share_access.py
"""
import sys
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
