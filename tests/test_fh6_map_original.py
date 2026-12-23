"""FH6 map: which zip counts as the original after a game update, a switch from 'in place' to a zip, a write that
fails halfway, and state from older versions."""
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plugins import fh6_gamefiles as G
from plugins import fh6_map as M
from plugins.fh6_cars import LocalFS

SRC = "media/UI/Textures/Data_Bound/Map_Brio_Summer.zip"
TILE = "0-0-0.swatchbin"


def packed(tile, rest=b"v1", system=0):
    """A zip like the one from the game: made on Windows (create_system 0)."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in ((TILE, tile), ("rest", rest)):
            i = zipfile.ZipInfo(name)
            i.create_system = system
            z.writestr(i, data)
    return b.getvalue()


ORIG, UPDATED = packed(b"original"), packed(b"updated!", b"v2")


class Setup:
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp())
        game = self.tmp / "game"
        self.media, self.overlay = game / SRC, game / "mediapc" / SRC[len("media/"):]
        self.media.parent.mkdir(parents=True)
        self.media.write_bytes(ORIG)
        (game / "zipmanifest.user.xml").write_text("<ZipFiles>\r\n</ZipFiles>\r\n", newline="")
        staged = self.tmp / "data/textures/staged" / SRC[len("media/"):-len(".zip")]
        staged.mkdir(parents=True)
        (staged / TILE).write_bytes(b"modded!!")
        self.routes, self.backups = {}, []
        routes, backups = self.routes, self.backups

        class App:
            def get(self, path):
                return lambda fn: routes.setdefault(path, fn)
            post = get

        class C:
            DATA, UPLOAD = self.tmp / "data", self.tmp / "up"
            game_fs = staticmethod(lambda: LocalFS(game))
            backup_to_game = staticmethod(lambda rels, label: backups.append(list(rels)) or {"id": f"b{len(backups)}"})
            textures_installed = staticmethod(dict)
            textures_installed_zips = staticmethod(dict)
            textures_staged_meta = staticmethod(lambda src: {TILE: {}})
            textures_uninstall = staticmethod(lambda body: {"files": []})
            textures_forget = staticmethod(lambda src: None)
            textures_stage = textures_install = textures_read = staticmethod(lambda *a, **k: None)

        M.register(App(), C)

    def call(self, op, **body):
        """-> (status code, result or detail)"""
        try:
            return 200, self.routes[f"/api/map/{op}"]({"what": "map", "seasons": ["Summer"], "dry_run": False, **body})
        except Exception as e:
            return getattr(e, "status_code", type(e).__name__), getattr(e, "detail", str(e))

    def install(self, **body):
        code, r = self.call("install", **body)
        assert code == 200, r
        return r

    def uninstall(self):
        code, r = self.call("uninstall")
        assert code == 200, r
        return r

    def state_file(self):
        return next(p for p in (self.tmp / "data").rglob("*.json") if "zips" in p.read_text())

    def edit_state(self, change):
        p = self.state_file()
        st = json.loads(p.read_text())
        change(st)
        p.write_text(json.dumps(st))


def tile(path):
    with zipfile.ZipFile(path) as z:
        return z.read(TILE), z.read("rest")


def fail_writes(times, partial=b"PK\x03\x04half"):
    """The next `times` writes to the map in media/ stop halfway."""
    real, left = M.G.open_write, [times]

    def broken(fs, rel):
        if rel.lower() == SRC.lower() and left[0] > 0:
            left[0] -= 1
            with real(fs, rel) as f:
                f.write(partial)
            raise OSError("connection lost")
        return real(fs, rel)
    G.open_write = broken
    return lambda: setattr(G, "open_write", real)


def test_switch_from_in_place_to_zip():
    s = Setup()
    s.install(mode="inplace")
    assert tile(s.media)[0] == b"modded!!"
    s.install()
    assert s.media.read_bytes() == ORIG and tile(s.overlay)[0] == b"modded!!"
    assert SRC in s.backups[-1], "the changed zip in media/ is in the backup"
    s.install()
    s.install(test="original")
    assert tile(s.overlay)[0] == b"original"
    s.uninstall()
    assert s.media.read_bytes() == ORIG and not s.overlay.exists()


def test_game_update_in_place():
    s = Setup()
    s.install(mode="inplace")
    s.media.write_bytes(UPDATED)
    code, detail = s.call("install", mode="inplace")
    assert code == 409 and detail["rebase"] and detail["nl"] != detail["en"]
    assert s.media.read_bytes() == UPDATED, "nothing written without a choice"
    s.install(mode="inplace", rebase=True)
    assert tile(s.media) == (b"modded!!", b"v2")
    s.uninstall()
    assert s.media.read_bytes() == UPDATED


def test_game_update_then_original():
    s = Setup()
    s.install(mode="inplace")
    s.media.write_bytes(UPDATED)
    r = s.uninstall()
    assert s.media.read_bytes() == UPDATED, "the old version does not go over the update"
    assert any("nieuwere versie" in x for x in r["results"][0]["log"])
    assert s.call("install", mode="inplace")[0] == 409
    s.install(mode="inplace", rebase=True)
    s.uninstall()
    assert s.media.read_bytes() == UPDATED


def test_failed_write():
    s = Setup()
    done = fail_writes(1)
    try:
        assert s.call("install", mode="inplace")[0] != 200
    finally:
        done()
    assert s.media.read_bytes() == ORIG, "put back right away"
    s.install(mode="inplace")

    done = fail_writes(2)                   # putting it back fails too
    try:
        assert s.call("install", mode="inplace", test="original")[0] != 200
    finally:
        done()
    assert s.media.read_bytes() not in (ORIG, UPDATED)
    s.uninstall()
    assert s.media.read_bytes() == ORIG

    s.install(mode="inplace")
    done = fail_writes(1)                   # the switch to a zip fails while the original goes back
    try:
        assert s.call("install")[0] != 200
    finally:
        done()
    s.install()
    assert s.media.read_bytes() == ORIG and tile(s.overlay)[0] == b"modded!!"


def test_state_from_older_versions():
    # in place, without a record of what was written
    s = Setup()
    s.install(mode="inplace")
    s.edit_state(lambda st: st.pop("media_written"))
    s.install()
    assert s.media.read_bytes() == ORIG

    # switched to a zip while the zip in media/ stayed changed, and ModLab's own zip saved as the newest original
    s = Setup()
    s.install(mode="inplace")
    own = s.media.read_bytes()
    s.install()
    s.media.write_bytes(own)
    wrong = next((s.tmp / "data").rglob("originals")) / "29990101_000000" / SRC
    wrong.parent.mkdir(parents=True)
    wrong.write_bytes(own)

    def older(st):
        st.pop("media_written")
        st["zips"][SRC].pop("media")
        st["orig_backups"].append({"id": "29990101_000000", "srcs": [SRC], "when": 0})
    s.edit_state(older)
    s.uninstall()
    assert s.media.read_bytes() == ORIG and not s.overlay.exists()
    s.install(test="original")
    assert tile(s.overlay)[0] == b"original"


def test_saved_original_is_gone():
    s = Setup()
    s.install(mode="inplace")
    for p in (s.tmp / "data").rglob("Map_Brio_Summer.zip"):
        p.unlink()
    own = s.media.read_bytes()
    assert s.call("uninstall")[0] == 409 and s.media.read_bytes() == own
    assert s.call("install")[0] == 409, "ModLab's own zip does not become the original"
    s.media.write_bytes(ORIG)               # Steam 'verify files'
    s.uninstall()
    s.install()
    s.uninstall()
    assert s.media.read_bytes() == ORIG


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
