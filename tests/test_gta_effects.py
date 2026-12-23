"""GTA effect sounds: the bundled set and installing it (plugins/gta_effects.py).

    python tests/test_gta_effects.py

Works on a local fake share with paks and sounds generated here: no game files."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from plugins import gta_audio as A  # noqa: E402
from plugins import gta_effects as E  # noqa: E402
from plugins import gta_trilogy as T  # noqa: E402
from plugins import ue4pak  # noqa: E402

TRILOGY = "Games/GTA - The Trilogy - DE"


def make_share(tmp):
    """A share with the three games; their base paks hold a short sound for every sound of the set."""
    from test_gta_longsamples import make_cue, make_wave, ogg
    share, waves = Path(tmp) / "share", {}
    for k, g in E.load_sounds()["games"].items():
        files = {}
        for rel, name in E.chosen(g, None).items():
            rate = A.ogg_info((E.ASSETS / name).read_bytes())[1] if k != "sa" else 18000
            loop = rel.endswith(("_Loop", "/Ammo"))
            if (rate, loop) not in waves:
                waves[rate, loop] = make_wave(ogg(0.2, rate), loop)
            files[g["prefix"] + rel + ".uasset"], files[g["prefix"] + rel + ".uexp"] = waves[rate, loop]
            if m := E.PART_RE.match(rel):
                stem = m.group(1).rsplit("/", 1)[1]
                cue = make_cue([(stem + "_Start", 100, 18000), (stem + "_Loop", 200, 18000)])
                files[g["prefix"] + m.group(1) + ".uasset"], files[g["prefix"] + m.group(1) + ".uexp"] = cue
        d = share / TRILOGY / T.GAMES[k]["dir"]
        (d / T.WIN64).mkdir(parents=True)
        (d / T.WIN64 / T.GAMES[k]["exe"]).write_bytes(b"MZ")
        (d / T.MODS).mkdir(parents=True)
        (d / T.WIN64 / "CLEO").mkdir()
        (d / T.BASE_PAK).write_bytes(ue4pak.write_pak(files))
    return share


def pak_files(p):
    pak = ue4pak.Pak(io.BytesIO(p.read_bytes()), p.stat().st_size)
    return {e.path: pak.read(e.path) for e in pak.entries.values()}


def test_set():
    s = E.load_sounds()
    assert list(s["games"]) == ["sa", "gta3", "vc"]
    assert s["licence"] == "CC0 1.0" and all(x["licence"] == "CC0 1.0" and x["url"].startswith("https://") for x in s["sources"])
    for k, g in s["games"].items():
        files = [f for i in g["items"] for f in i["sounds"].values()]
        assert len(files) == len(set(files)) and {E.ASSETS / f for f in files} == set((E.ASSETS / k).glob("*.ogg")), k
        for i in g["items"]:
            assert i["nl"] and i["en"] and i["group"] in ("weapons", "explosions", "collisions", "bullets"), i
        for f in files:
            data = (E.ASSETS / f).read_bytes()
            ch, rate, frames = A.ogg_info(data)
            assert ch == 1 and 8000 <= rate <= 48000 and frames > 1000 and len(data) < A.LONG_MAX, f
    print("OK   every sound of the set is there, mono and small enough")


def test_install(c, share):
    url = "/api/gta/effects/"
    for k, g in E.load_sounds()["games"].items():
        mods = share / TRILOGY / T.GAMES[k]["dir"] / T.MODS
        target = mods / E.PAK_NAME
        info = c.get(url + k).json()
        assert not info["installed"] and info["groups"] == [] and info["prefix"] == g["prefix"], info
        plan = c.post(url + k + "/install", json={}).json()
        assert plan["dry_run"] and plan["count"] == len(E.chosen(g, None)) and not list(mods.iterdir()), plan
        done = c.post(url + k + "/install", json={"dry_run": False}).json()
        assert done["backup"], done
        files = pak_files(target)
        for rel, name in E.chosen(g, None).items():
            ua, ue = files[g["prefix"] + rel + ".uasset"], files[g["prefix"] + rel + ".uexp"]
            w = A.parse_wave(ue)
            assert ue[w["start"]:w["start"] + w["size"]] == (E.ASSETS / name).read_bytes(), rel
            assert A.is_looping(ua, ue) == rel.endswith(("_Loop", "/Ammo")), rel
            assert (b"Volume\0" in ua) == (rel in g["volume"]), rel
        cues = {m.group(1) for r in E.chosen(g, None) if (m := E.PART_RE.match(r))}
        assert len(files) == 2 * (plan["count"] + len(cues)) and all(g["prefix"] + x + ".uexp" in files for x in cues)
        assert len(cues) == (4 if k == "sa" else 0)
        assert c.get(url + k).json()["groups"] == sorted({i["group"] for i in g["items"]})

        # one group replaces the whole set, and removing brings the originals back
        only = c.post(url + k + "/install", json={"groups": ["explosions"], "dry_run": False}).json()
        assert 0 < only["count"] < plan["count"] and len(pak_files(target)) == 2 * only["count"]
        assert c.get(url + k).json()["groups"] == ["explosions"]
        gone = c.post(url + k + "/install", json={"remove": True, "dry_run": False}).json()
        assert gone["backup"] and not target.exists() and not c.get(url + k).json()["installed"]
        assert c.post("/api/gta/restore", json={"id": gone["backup"], "dry_run": False}).status_code == 200
        assert target.exists(), "the backup holds the pak"
        assert c.post(url + k + "/install", json={"remove": True, "dry_run": False}).status_code == 200
        assert c.post(url + k + "/install", json={"remove": True}).status_code == 404
        new = c.get(url + k + "/sound.ogg", params={"sound": next(iter(E.chosen(g, None)))})
        assert new.status_code == 200 and new.content.startswith(b"OggS")
    for bad in ({"groups": []}, {"groups": ["nope"]}, {"groups": "weapons"}, {"groups": [["weapons"]]}):
        assert c.post(url + "sa/install", json=bad).status_code == 400, bad
    assert c.get(url + "sa/sound.ogg", params={"sound": "../sounds.json"}).status_code == 404
    assert c.get(url + "gta5").status_code == 400
    print("OK   install, one group, remove and restore in the three games")


def test_script(c, share):
    """The script against crash sounds on foot follows the collisions, only in San Andreas and only with CLEO Redux."""
    for k in ("gta3", "vc"):
        cleo = share / TRILOGY / T.GAMES[k]["dir"] / T.WIN64 / "CLEO"
        assert c.post(f"/api/gta/effects/{k}/install", json={"dry_run": False}).json()["script"] is False
        assert not list(cleo.iterdir()) and c.get(f"/api/gta/effects/{k}").json()["on_foot"] is None
        c.post(f"/api/gta/effects/{k}/install", json={"remove": True, "dry_run": False})
    url, cleo = "/api/gta/effects/sa", share / TRILOGY / T.GAMES["sa"]["dir"] / T.WIN64 / "CLEO"
    script = cleo / E.SCRIPT_NAME
    install = lambda **b: c.post(url + "/install", json={"dry_run": False, **b}).json()     # noqa: E731
    assert c.get(url).json()["on_foot"] is False
    assert install()["script"] and script.read_bytes() == E.SCRIPT_SRC.read_bytes() and c.get(url).json()["on_foot"] is True
    assert install(groups=["weapons"])["script"] is False and not script.exists()
    assert install(groups=["collisions"])["script"] and script.exists()
    gone = install(remove=True)
    assert gone["backup"] and not script.exists()
    assert c.post("/api/gta/restore", json={"id": gone["backup"], "dry_run": False}).status_code == 200 and script.exists()
    install(remove=True)
    cleo.rmdir()
    assert install()["script"] is False and not cleo.exists() and c.get(url).json()["on_foot"] == "no_cleo"
    install(remove=True)
    print("OK   the script for walking into a car comes and goes with the collisions")


def test_script_logic():
    """Runs the script on a small copy of the table: it writes one number, and nothing in an unknown game or table."""
    if not shutil.which("node"):
        print("SKIPPED: node not found")
        return
    js = """
const src = require('fs').readFileSync(process.argv[1], 'utf8'), T = 0x42fdaa0, pe = 0x100;
const run = (change) => {
  const m = {0x3c: pe, [pe + 8]: 0x66fc70b2, [pe + 0x50]: 0x5ca4400}, w = [];
  [[62, [-1, -1, 0, 20]], [63, [20, 28, 90, 100]]].forEach(([n, r]) => r.forEach((v, i) => { m[T + n * 16 + i * 4] = v; }));
  Object.assign(m, change);
  const Memory = {ReadI32: (a, vp, ib) => { if (!ib || !(a in m)) throw Error('read ' + a); return m[a]; },
                  WriteI32: (a, v, vp, ib) => { if (!vp || !ib) throw Error('write'); m[a] = v; w.push([a, v]); }};
  new Function('Memory', 'log', src)(Memory, () => {});
  return w;
};
console.log(JSON.stringify([run({}), run({[pe + 8]: 1}), run({[T + 63 * 16]: 21}), run({[T + 62 * 16 + 12]: 2})]));"""
    out = subprocess.run(["node", "-e", js, str(E.SCRIPT_SRC)], capture_output=True, text=True, check=True).stdout
    assert json.loads(out) == [[[0x42fdaa0 + 62 * 16 + 12, 2]], [], [], []], out
    print("OK   the script changes one number, only in the known game")


def test_refused(c, share):
    """Nothing is written while the game runs, or when a sound of the game is not what the set expects."""
    mods = share / TRILOGY / T.GAMES["sa"]["dir"] / T.MODS
    old = T.G.locked
    T.G.locked = lambda f, p: True
    try:
        r = c.post("/api/gta/effects/sa/install", json={"dry_run": False})
    finally:
        T.G.locked = old
    assert r.status_code == 409 and not list(mods.iterdir()), r.text
    pak = share / TRILOGY / T.GAMES["sa"]["dir"] / T.BASE_PAK
    files = pak_files(pak)
    files.pop(E.load_sounds()["games"]["sa"]["prefix"] + "GENRL/WEAPONS/S_003.uexp")
    pak.write_bytes(ue4pak.write_pak(files))
    r = c.post("/api/gta/effects/sa/install", json={"dry_run": False})
    assert r.status_code == 409 and not list(mods.iterdir()), r.text
    print("OK   refused while the game runs or when a sound is missing")


if __name__ == "__main__":
    test_set()
    test_script_logic()
    with tempfile.TemporaryDirectory() as tmp:
        share = make_share(tmp)
        os.environ.update(MODLAB_DATA=str(Path(tmp) / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                          MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
        from fastapi.testclient import TestClient
        import app as modlab
        client = TestClient(modlab.app)
        test_install(client, share)
        test_script(client, share)
        test_refused(client, share)
