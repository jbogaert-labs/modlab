"""Finding the games on the shared folder (plugins/source_health.search): likely folders first, stop once found,
default Steam/Epic folders, search everything on request.
Run: python tests/test_source_detect.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plugins import source_health as S  # noqa: E402
from plugins.fh6_cars import Entry  # noqa: E402

FH6 = ("forzahorizon6.exe", "media/")
GTA = ("GTA III - The Definitive Edition/", "GTA San Andreas - The Definitive Edition/")


class FakeFS:
    """Folders as a dict {path: set of names}, a name with '/' at the end is a folder. Counts the folder reads."""

    def __init__(self, *files):
        self.dirs, self.reads = {"": set()}, []
        for path in files:
            parts = path.strip("/").split("/")
            for i, name in enumerate(parts):
                last = i == len(parts) - 1 and not path.endswith("/")
                self.dirs.setdefault("/".join(parts[:i]), set()).add(name if last else name + "/")
                if not last:
                    self.dirs.setdefault("/".join(parts[:i + 1]), set())

    def listdir(self, rel):
        self.reads.append(rel)
        if rel not in self.dirs:
            raise OSError("not found")
        return [Entry(n.rstrip("/"), n.endswith("/")) for n in sorted(self.dirs[rel])]


def game(folder, content):
    return [f"{folder}/{c}" for c in content]


def test_stops_early():
    junk = [f"map{i:04}/sub/" for i in range(1600)]
    fs = FakeFS(*junk, *game("Games/Forza Horizon 6", FH6), *game("Games/GTA Trilogy", GTA))
    r = S.search(fs)
    assert r["fh6"] == ["Games/Forza Horizon 6"] and r["gta"] == ["Games/GTA Trilogy"], r
    assert len(fs.reads) <= 5 and r["stopped"] and r["complete"], (len(fs.reads), r)
    # only one of the two games: no reason to go through the 1600 other folders either
    fs = FakeFS(*junk, *game("Forza Horizon 6", FH6))
    r = S.search(fs)
    assert r["fh6"] == ["Forza Horizon 6"] and r["gta"] == [] and len(fs.reads) <= 5 and r["stopped"], (r, len(fs.reads))
    print("OK   stops after the first find, also with 1600 other folders")


def test_full():
    fs = FakeFS(*game("Forza Horizon 6", FH6), *game("Stuff/Old/GTA Trilogy", GTA), "Forza Horizon 6/media/cars/x/")
    assert S.search(fs)["gta"] == []
    fs.reads.clear()
    r = S.search(fs, full=True)
    assert r["fh6"] == ["Forza Horizon 6"] and r["gta"] == ["Stuff/Old/GTA Trilogy"] and not r["stopped"], r
    assert not any(p.startswith("Forza Horizon 6/") for p in fs.reads), "never searches inside a game"
    print("OK   full search finds a game in an unlikely folder")


def test_libraries():
    for folder in ("Program Files (x86)/Steam/steamapps/common/ForzaHorizon6", "SteamLibrary/steamapps/common/Forza Horizon 6"):
        fs = FakeFS(*game(folder, FH6), "Program Files (x86)/Other/", "Windows/System32/")
        r = S.search(fs)
        assert r["fh6"] == [folder], (folder, r)
        assert not any(p.startswith("Windows") or p == "Program Files (x86)" for p in fs.reads), fs.reads
    fs = FakeFS(*game("Program Files/Epic Games/GTA Trilogy", GTA))
    assert S.search(fs)["gta"] == ["Program Files/Epic Games/GTA Trilogy"]
    print("OK   default Steam and Epic folders, system folders skipped")


def test_nothing_and_limit():
    p = {}
    r = S.search(FakeFS(*[f"a{i}/b/" for i in range(20)]), progress=p)
    assert r == {"fh6": [], "gta": [], "searched": 41, "complete": True, "stopped": False} and p["searched"] == 41, r
    r = S.search(FakeFS(*[f"a{i}/" for i in range(S.MAX_DIRS + 50)]))
    assert r["searched"] == S.MAX_DIRS and not r["complete"], r
    # the share is the game folder itself
    r = S.search(FakeFS(*FH6))
    assert r["fh6"] == [""] and r["searched"] == 1, r
    print("OK   nothing found, limit reached, share is the game itself")


if __name__ == "__main__":
    test_stops_early()
    test_full()
    test_libraries()
    test_nothing_and_limit()
    print("all OK")
