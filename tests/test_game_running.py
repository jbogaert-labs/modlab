"""'Draait de game?' over SMB: een geladen .exe is alleen te herkennen met schrijfrecht.

    python tests/test_game_running.py
"""
import sys
from contextlib import nullcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plugins import fh6_gamefiles as G  # noqa: E402


class FakeSmb:
    """Windows: een draaiende .exe is leesbaar, maar openen met schrijfrecht geeft een sharing violation."""
    def __init__(self, state):
        self.state, self.modes = state, []

    def open_file(self, path, mode="r", share_access=None, **kw):
        self.modes.append(mode)
        if self.state == "running" and "+" in mode:
            raise OSError("[NtStatus 0xc0000043] The process cannot access the file")
        if self.state == "denied":
            raise OSError("[NtStatus 0xc0000022] Access is denied")
        return nullcontext()


class FakeFs:
    def __init__(self, state):
        self.smb = FakeSmb(state)

    def _smb(self):
        return self.smb

    def _unc(self, rel):
        return rel

    def _kw(self):
        return {}

    def find(self, rel):
        return None if self.smb.state == "missing" else rel


def main():
    for state, want in {"running": True, "closed": False, "denied": None, "missing": None}.items():
        fs = FakeFs(state)
        assert G.game_running(fs) is want, (state, want)
        assert all("w" not in m and "a" not in m for m in fs.smb.modes), "de controle mag het bestand nooit leegmaken"
    print("OK: draaiende game wordt herkend")


if __name__ == "__main__":
    main()
