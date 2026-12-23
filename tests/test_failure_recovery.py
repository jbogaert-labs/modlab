"""What happens when something goes wrong halfway: python tests/test_failure_recovery.py

A write to the game PC fails, ModLab restarts during a task, a second ModLab starts on the same data folder, a request
has a value of the wrong type, the AI worker is busy, an update does not start. After each of these the game folder and
the state files must be back as they were, or ModLab must still know how to put them back."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from plugins import ai_core, auth, datafiles, inputs, self_update as SU  # noqa: E402
from plugins import fh6_gamefiles as G  # noqa: E402
from plugins import fh6_settings as S  # noqa: E402

fails = []


def check(ok, name, detail=""):
    print(("OK   " if ok else "FOUT ") + name + ("" if ok else f"  {detail}"))
    if not ok:
        fails.append(name)


def raises(kind, fn, *a):
    try:
        fn(*a)
    except kind as e:
        return e
    return None


@contextlib.contextmanager
def broken_writes(match, times=99):
    """The first `times` writes to a path in the game folder that starts with `match` stop halfway, as when the game PC goes away."""
    real, left = G.open_write, [times]

    class Half:
        def __init__(self, f):
            self.f = f

        def write(self, data):
            self.f.write(data[:len(data) // 2])
            raise OSError("connection lost")

    @contextlib.contextmanager
    def open_write(fs, rel):
        with real(fs, rel) as f:
            if rel.startswith(match) and left[0] > 0:
                left[0] -= 1
                yield Half(f)
            else:
                yield f
    G.open_write = open_write
    try:
        yield
    finally:
        G.open_write = real


def zbytes(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


# ------------------------------------------------------------------------------------------------- state files
def test_datafiles(tmp):
    f = tmp / "state.json"
    datafiles.write_text(f, '{"a": 1}')
    real = os.replace

    def full(*a):
        raise OSError("disk full")
    os.replace = full
    try:
        failed = raises(OSError, datafiles.write_text, f, '{"a": 2}')
    finally:
        os.replace = real
    check(failed and f.read_text() == '{"a": 1}' and os.listdir(tmp) == ["state.json"],
          "state file: a failed write keeps the old file and leaves nothing behind")
    jobs = tmp / "jobs"
    jobs.mkdir()
    (jobs / "a.json").write_text('{"id": "a", "state": "running"}')
    (jobs / "b.json").write_text('{"id": "b", "state": "done"}')
    (jobs / "c.json").write_text("half a fi")
    check(datafiles.interrupt_running(jobs) == ["a"] and json.loads((jobs / "a.json").read_text())["state"] == "interrupted"
          and json.loads((jobs / "b.json").read_text())["state"] == "done", "restart: only the running task is interrupted")


def test_instance(tmp):
    code = ("import sys, pathlib; from plugins import instance; "
            "instance.claim(pathlib.Path(sys.argv[1]), 0.3); print('mine', flush=True); sys.stdin.read()")

    env = {k: v for k, v in os.environ.items() if k != "MODLAB_INSTANCE_LOCK"}

    def start():
        return subprocess.Popen([sys.executable, "-c", code, str(tmp)], cwd=ROOT, env=env, text=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    one = start()
    check(one.stdout.readline() == "mine\n", "one ModLab takes the data folder")
    two = start()
    out, errtext = two.communicate(timeout=20)
    check(two.returncode != 0 and "another ModLab" in errtext and not out, "a second one stops with an explanation", errtext)
    one.kill()
    one.communicate()
    three = start()
    check(three.stdout.readline() == "mine\n", "after a crash the folder is free again")
    three.communicate("")


# ------------------------------------------------------------------------------------------------- small helpers
def test_values():
    from fastapi import HTTPException
    check(inputs.whole("7", "x") == 7 and inputs.number("1.5", "x") == 1.5 and inputs.listed(None, "x") == []
          and inputs.table(None, "x") == {}, "values: valid input")
    bad = [(inputs.whole, "abc"), (inputs.whole, []), (inputs.whole, float("inf")), (inputs.number, "nan"),
           (inputs.number, {}), (inputs.listed, "abc"), (inputs.table, [1])]
    check(all(getattr(raises(HTTPException, f, v, "x"), "status_code", 0) == 400 for f, v in bad), "values: wrong type = 400")
    check(ai_core.extract_json('Sure: {"path": "C:\\\\", "note": "a \\"}\\" b"} done') == {"path": "C:\\", "note": 'a "}" b'},
          "AI answer: backslash before a closing quote")
    check(ai_core.extract_json('x {"a": "\\\\\\\\"} y') == {"a": "\\\\"}, "AI answer: several backslashes")


def test_settings_file():
    raw = '<?xml version="1.0"?>\r\n<a name="caf\u00e9" />'.encode("cp1252")
    text, mark = S.decode(raw)
    check(S.encode(text, mark) == raw, "settings: a cp1252 file keeps its encoding")
    from fastapi import HTTPException
    check(getattr(raises(HTTPException, S.encode, text + "\u4e2d", mark), "status_code", 0) == 400,
          "settings: a character that does not fit is refused")
    check(not S.whole_number(["x", "ShadowDistanceScale"], "value") and S.whole_number(["x", "SampleCount"], "value"),
          "settings: a scale that happens to be 1 still takes decimals, a count does not")


def test_zipmanifest():
    m = G.zipmanifest()
    key = "game:\\mediapc\\a.zip"
    line = f'  <Zip version="1" path="{key}" priority="80" dirstart="1" dirsize="2" direntries="3" />'
    for name, raw in (("empty", b""), ("self-closing", b'<?xml version="1.0"?>\r\n<ZipFiles version="1" />\r\n')):
        out = m.edit_bytes(raw, [(key, line)])[0]
        check(line.strip().encode() in out and out.count(b"</ZipFiles>") == 1, f"zipmanifest: {name} file gets the line", out)
    two = ('<ZipFiles>\n  <Zip path="game:\\mediapc\\b.zip" /><Zip path="GAME:\\mediapc\\A.zip" />\n</ZipFiles>\n').encode()
    out = m.edit_bytes(two, (), [key])[0]
    check(b"b.zip" in out and b"A.zip" not in out, "zipmanifest: removing one of two entries on a line keeps the other", out)
    from plugins import fh6_map, fh6_mods
    old = '<Zip path="game:\\mediapc\\a.zip" priority="1" />'
    for name, note in (("one line", f"<!-- {old} -->"), ("several lines", f"<!--\r\n  {old}\r\n  -->")):
        raw = f"<ZipFiles>\r\n  {note}\r\n</ZipFiles>\r\n".encode()
        out, added, changed = m.edit_bytes(raw, [(key, line)])
        check(out == raw.replace(b"</ZipFiles>", line.encode() + b"\r\n</ZipFiles>") and (added, changed) == (1, 0),
              f"zipmanifest: an entry in a comment ({name}) stays there, the mod gets its own line", out)
        check(m.edit_bytes(out, (), [key])[0] == raw, f"zipmanifest: removing leaves the comment ({name}) alone")
        check(not fh6_mods.parse_manifest(raw)[0] and fh6_map.manifest_paths(raw, {key}) == []
              and list(fh6_mods.parse_manifest(out)[0]) == [key], f"zipmanifest: a comment ({name}) is not an active line")
        check(G.manifest_restore_lines(out, raw, lambda k: k == key)[0] == raw
              and G.manifest_restore_lines(raw, out, lambda k: k == key)[0] == out,
              f"zipmanifest: restoring a backup leaves the comment ({name}) alone")
    single = f"<ZipFiles>\n  <Zip path='{key}' />\n</ZipFiles>\n".encode()
    check(m.edit_bytes(single, [(key, line)])[0].count(b"<Zip ") == 1, "zipmanifest: a path in single quotes is found")
    ansi = b'<ZipFiles>\n  <Zip path="game:\\mediapc\\caf\xe9.zip" />\n</ZipFiles>\n'
    check(b"caf\xe9.zip" in m.edit_bytes(ansi, [(key, line)])[0], "zipmanifest: bytes that are not UTF-8 stay as they are")
    check(raises(ValueError, m.edit_bytes, b"<ZipFiles>\n", [(key, line)]) is not None, "zipmanifest: broken file is refused")


# ------------------------------------------------------------------------------------------------- self-update
def test_self_update(tmp):
    class Gone(Exception):
        status = 404

    class Docker:
        def __init__(self, states):
            self.states = list(states)

        def json(self, method, url, body=None, **kw):
            return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def good(*states):
        try:
            SU.Updater(Docker(states), [].append, keep_s=1, sleep=lambda s: None).wait_until_good("new")
            return True
        except RuntimeError:
            return False

    def st(health=None, started="1", restarts=0, running=True):
        s = {"Running": running, "Status": "running", "StartedAt": started}
        if health:
            s["Health"] = {"Status": health}
        return {"State": s, "RestartCount": restarts}
    check(good(st()), "update: keeps running, no health check")
    check(good(st("starting"), st("starting"), st("healthy")), "update: waits for the health check")
    check(not good(st("starting"), st("unhealthy")), "update: unhealthy = back")
    check(not good(st("starting")), "update: never healthy = back")
    check(not good(st(), st(started="2")) and not good(st(), st(restarts=1)), "update: restart loop = back")
    proc = tmp / "proc" / "self"
    proc.mkdir(parents=True)
    cid = "ab" * 32
    (proc / "mountinfo").write_text(f"1 2 0:1 /var/lib/docker/containers/{cid}/hostname /etc/hostname rw\n")
    check(SU.own_id({"HOSTNAME": "my-nas"}, tmp) == [cid, "my-nas"], "update: finds itself with a custom hostname")

    class Busy:
        def __init__(self):
            self.names = {"modlab-old"}

        def json(self, method, url, body=None, **kw):
            if method == "DELETE":
                raise RuntimeError("cannot be removed")
            if url.split("/")[2] not in self.names:
                raise Gone()
            return {}
    check(SU.Updater(Busy(), [].append).free_name("modlab-old") == "modlab-old-2", "update: old name taken = next free name")


# ------------------------------------------------------------------------------------------------- the app
def make_game(tmp):
    from test_fh6_lights import XML
    game = tmp / "game"
    for d in ("media/Audio", "media/Physics", "media/Cars/_library", "mediapc/Physics"):
        (game / d).mkdir(parents=True)
    (game / "forzahorizon6.exe").write_bytes(b"MZ")
    (game / "media/Cars/_library/DefaultLightControllers.xml").write_bytes(XML.encode("ascii"))
    (game / "mediapc/Physics/BreakEffects.xml").write_text("<original/>")
    (game / "mediapc/Physics/TireEffects.xml").write_text("<original2/>")
    (game / "zipmanifest.user.xml").write_text("<ZipFiles>\r\n</ZipFiles>\r\n", newline="")
    return game


def tree(game):
    return {p.relative_to(game).as_posix(): p.read_bytes() for p in sorted(game.rglob("*")) if p.is_file()}


def test_mods(c, game):
    before = tree(game)
    inner = zbytes({"wheel.modelbin": b"\0" * 100})
    z = zbytes({"mediapc/Physics/BreakEffects.xml": "<mod-version/>", "mediapc/Cars/new.zip": inner,
                "mediapc/Physics/TireEffects.xml": "<mod-version2/>"})
    ins = c.post("/api/mods/inspect", files={"file": ("Broken.zip", z)}).json()
    with broken_writes("mediapc/Physics/TireEffects", 1):
        r = c.post("/api/mods/add", json={"token": ins["token"]})
    check(r.status_code == 502 and "put back" in r.json()["detail"]["en"], "mod: failed install says so", r.text)
    check(tree(game) == before, "mod: failed install leaves the game folder as it was")
    mid = r.json()["detail"]["id"]
    with broken_writes("mediapc/Physics/TireEffects"):
        c.post(f"/api/mods/{mid}/enable", json={})
    check(tree(game) == before, "mod: second failure too")

    # the game PC stays away: nothing can be put back either
    from plugins.fh6_cars import LocalFS
    real = LocalFS.remove

    def gone(self, rel):
        raise OSError("connection lost")
    LocalFS.remove = gone
    try:
        with broken_writes("mediapc/Physics/TireEffects"):
            r = c.post(f"/api/mods/{mid}/enable", json={})
    finally:
        LocalFS.remove = real
    m = next(x for x in c.get("/api/mods").json()["mods"] if x["id"] == mid)
    check(r.status_code == 502 and m["partial"] and not m["enabled"], "mod: half installed is remembered", str(m))
    check(tree(game) != before, "mod: (files of the mod are still there)")
    r = c.post(f"/api/mods/{mid}/disable", json={})
    check(r.status_code == 200 and tree(game) == before, "mod: disabling later restores everything", r.text)
    r = c.post(f"/api/mods/{mid}/enable", json={})
    check(r.status_code == 200 and (game / "mediapc/Cars/new.zip").read_bytes() == inner, "mod: works after that", r.text)
    c.post(f"/api/mods/{mid}/disable", json={})
    check(tree(game) == before, "mod: and off again")


def test_lights(c, game, backups):
    from test_fh6_lights import XML
    before = tree(game)
    own = "DefaultLightControllers.xml"
    data = zbytes({"mediapc/Cars/_library/" + own: XML.replace("0.36", "0.40", 1)})

    def up(url):
        return c.post(url, files={"file": ("lights.zip", data)})
    with broken_writes("mediapc/Cars/_library/" + own, 1):
        r = up("/api/lights/modzip/install")
    check(r.status_code == 502 and "put back" in r.json()["detail"]["en"], "lights mod: failed install says so", r.text)
    check(tree(game) == before, "lights mod: failed install leaves the game folder as it was")
    check(up("/api/lights/modzip/install").status_code == 200, "lights mod: works after that")
    from plugins.fh6_cars import LocalFS
    installed, real = tree(game), LocalFS.open

    def lost(self, rel):
        if rel.endswith("manifest.json"):
            raise ConnectionResetError("connection lost")
        return real(self, rel)
    LocalFS.open = lost
    try:
        r = c.post("/api/lights/modzip/uninstall")
        r2 = c.post("/api/lights/modzip/uninstall", json={"forget": True})
    finally:
        LocalFS.open = real
    check(r.status_code == 502 and r2.status_code == 502 and tree(game) == installed
          and c.get("/api/lights/modzip").json()["installed"],
          "lights mod: a backup that cannot be read is not gone, and the mod is not forgotten", r.text + r2.text)
    for p in backups.rglob("manifest.json"):
        p.unlink()
    r = c.post("/api/lights/modzip/uninstall")
    check(r.status_code == 410 and r.json()["detail"]["forget"], "lights mod: backup gone = 410 with a way out", r.text)
    r = c.post("/api/lights/modzip/uninstall", json={"forget": True})
    check(r.status_code == 200 and r.json()["forgotten"] and "mediapc/Cars/_library/" + own in tree(game),
          "lights mod: forget keeps the files", r.text)


def test_app():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_recovery_"))
    game, data = make_game(tmp), tmp / "data"
    # what a ModLab that was stopped halfway leaves behind
    for d in ("autoaudio", "audiosim"):
        (data / d).mkdir(parents=True)
        (data / d / "0123456789ab.json").write_text('{"id": "0123456789ab", "state": "running"}')
    bank = data / "audio-workbench" / "banks" / "0123456789ab"
    (bank / "audio").mkdir(parents=True)
    (bank / "audio" / "loop.wav").write_bytes(b"RIFF")
    (bank / "source.zip").write_bytes(b"not a zip")
    (bank / "meta.json").write_text(json.dumps({"id": bank.name, "name": "Old bank", "decode_v": 1, "rows": [], "files": []}))
    os.environ.update(MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1", MODLAB_DATA=str(data), MODLAB_GAME_REF=str(game), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app, raise_server_exceptions=False)

    check(all(json.loads((data / d / "0123456789ab.json").read_text())["state"] == "interrupted"
              for d in ("autoaudio", "audiosim")), "restart: running audio tasks are interrupted")
    meta = json.loads((bank / "meta.json").read_text())
    check((bank / "audio" / "loop.wav").is_file() and meta["name"] == "Old bank" and meta["migrate_error"],
          "restart: a bank that cannot be converted keeps its audio", str(meta))

    test_mods(c, game)
    test_lights(c, game, tmp)

    r = c.delete("/api/reshade/file", params={"path": "presets"})
    check(r.status_code == 400 and (data / "reshade" / "presets").is_dir(), "ReShade: base folder cannot be deleted", r.text)

    c.post("/api/crashlog/clear")
    for url, body in (("/api/owncopy/preview", {"limit": "many"}), ("/api/ai/audio/clean", {"paths": "x"}),
                      ("/api/tuning/sheet/1", {"values": "x"})):
        r = c.post(url, json=body)
        check(r.status_code < 500, f"wrong type: {url} -> {r.status_code}", r.text[:200])

    # expected answers (game PC off, worker busy) are no fault of ModLab
    @modlab.app.get("/api/test/busy")
    def busy():
        raise ai_core.AITimeout("no answer in 5 s")

    @modlab.app.get("/api/test/bug")
    def bug():
        raise KeyError("bug")
    modlab.app.router.routes[:] = modlab.app.router.routes[-2:] + modlab.app.router.routes[:-2]
    r = c.get("/api/test/busy")
    check(r.status_code == 504 and "busy" in r.json()["detail_en"], "AI worker busy: 504 with an explanation", r.text)
    n = c.get("/api/crashlog").json()["count"]
    check(n == 0, "crash log: expected answers are left out", str(n))
    c.get("/api/test/bug")
    check(c.get("/api/crashlog").json()["count"] == 1, "crash log: a real error is kept")

    # catalog: a second "create" must not wipe a draft with its screenshots
    new = {"source": "empty", "id": "my-mod", "game": "gta-sa"}
    r = c.post("/api/catalog/drafts", json=new)
    check(r.status_code == 200, "catalog: draft", r.text)
    shot = {"files": {"file": ("a.png", b"\x89PNG fake", "image/png")}, "data": {"role": "screenshot"}}
    check(c.post("/api/catalog/drafts/my-mod/files", **shot).status_code == 200, "catalog: screenshot")
    check(c.post("/api/catalog/drafts", json=new).status_code == 409, "catalog: existing draft is refused")
    check("a.png" in c.get("/api/catalog/drafts/my-mod").text, "catalog: and keeps its files")
    check(c.post("/api/catalog/drafts", json={**new, "overwrite": True}).status_code == 200, "catalog: unless asked for")


def test_auth_code():
    check(auth.totp_match("JBSWY3DPEHPK3PXP", "\u00b2" * 6) is None, "sign-in: superscript digits are a wrong code, not a crash")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as t:
        for i, fn in enumerate((test_datafiles, test_instance, test_self_update)):
            d = Path(t) / str(i)
            d.mkdir()
            fn(d)
    test_values()
    test_settings_file()
    test_zipmanifest()
    test_auth_code()
    test_app()
    print()
    print("ALL OK" if not fails else f"{len(fails)} FAILED")
    sys.exit(1 if fails else 0)
