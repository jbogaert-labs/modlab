"""Database and ModLab's own data: changing tables, a damaged database, a second ModLab, backup and restore.

    python tests/test_data_safety.py
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plugins import data_backup as B, database as D  # noqa: E402

fails = []


def check(cond, msg, extra=""):
    print(("ok  " if cond else "FAIL ") + msg + (f"  ({str(extra)[:400]})" if not cond and extra != "" else ""))
    if not cond:
        fails.append(msg)


OLD_JOBS = """CREATE TABLE IF NOT EXISTS jobs(
        id TEXT PRIMARY KEY, plugin TEXT, op TEXT, status TEXT, argv TEXT,
        exit_code INTEGER, created REAL)"""


def fill(data, n, start=0):
    with closing(D.connect(data)) as c, c:
        c.executemany("INSERT INTO jobs VALUES(?,?,?,?,?,?,?)",        # the way ModLab 1.25 does it
                      [(f"{i:012x}", "p", "o", "done", json.dumps(["x" * 300]), 0, float(i)) for i in range(start, n)])


def count(data):
    with closing(D.connect(data)) as c:
        return c.execute("SELECT count(*) FROM jobs").fetchone()[0]


def version(data):
    with closing(D.connect(data)) as c:
        return c.execute("PRAGMA user_version").fetchone()[0]


def test_steps(tmp):
    data = tmp / "old"
    data.mkdir()
    with closing(D.connect(data)) as c, c:
        c.execute(OLD_JOBS)
    fill(data, 50)
    D.prepare(data)
    check(count(data) == 50 and version(data) == len(D.STEPS), "a database of ModLab 1.25 is brought up to date, with its jobs")
    copies = list((data / D.COPIES).iterdir())
    check(len(copies) == 1 and sqlite3.connect(copies[0]).execute("SELECT count(*) FROM jobs").fetchone()[0] == 50,
          "a copy was made before the change", copies)
    fill(data, 60, 50)
    check(count(data) == 60, "the previous ModLab can still add jobs afterwards")
    D.prepare(data)
    check(len(list((data / D.COPIES).iterdir())) == 1, "nothing to change: no new copy")
    with closing(D.connect(data)) as c:
        plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN SELECT * FROM jobs ORDER BY created DESC LIMIT 100"))
    check("jobs_created" in plan, "the job list uses an index", plan)
    bad = D.STEPS + (("CREATE TABLE extra(a)", "INSERT INTO no_such_table VALUES(1)"),)
    try:
        D.prepare(data, bad)
        ok = False
    except sqlite3.OperationalError:
        ok = True
    with closing(D.connect(data)) as c:
        left = c.execute("SELECT 1 FROM sqlite_master WHERE name='extra'").fetchone()
    check(ok and left is None and version(data) == len(D.STEPS), "a step that fails halfway leaves nothing behind")
    for i in range(1, 6):
        (data / D.COPIES / f"modlab-2000010{i}-000000-v0.sqlite3").write_bytes(b"old")
    more = D.STEPS + (("CREATE TABLE extra(a)",),)
    D.prepare(data, more)
    names = sorted(p.name for p in (data / D.COPIES).iterdir())
    check(len(names) == D.KEEP and names[-1].endswith(f"-v{len(D.STEPS)}.sqlite3"), "only the last copies stay", names)
    D.prepare(data)
    check(version(data) == len(more), "a database of a newer ModLab is left as it is")
    new = tmp / "new"
    new.mkdir()
    D.prepare(new)
    check(count(new) == 0 and not (new / D.COPIES).exists(), "a new installation gets the tables, without a copy")
    check([p.name for p in new.iterdir()] == ["modlab.db"], "at rest everything is in modlab.db",
          [p.name for p in new.iterdir()])


def start(data, code="import app"):
    env = {**os.environ, "MODLAB_DATA": str(data), "MODLAB_TELEMETRY_PORT": "0", "MODLAB_AUTH": "off",
           "MODLAB_AUTH_INSECURE": "1", "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth")}
    env.pop("MODLAB_INSTANCE_LOCK", None)
    return subprocess.Popen([sys.executable, "-c", code], cwd=ROOT, env=env, text=True, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def test_start(tmp):
    data = tmp / "broken"
    data.mkdir()
    (data / "modlab.db").write_bytes(b"not a database" * 500)
    out = start(data).communicate(timeout=120)[0]
    check("is damaged" in out and "Traceback" not in out, "a damaged database: a clear message", out[-400:])
    check((data / "modlab.db").read_bytes().startswith(b"not a database"), "and the file is left alone")
    data = tmp / "two"
    one = start(data, "import app, sys\n"
                "print('up', flush=True)\nsys.stdin.read()")
    line = one.stdout.readline()
    while line and line != "up\n":
        line = one.stdout.readline()
    (data / ".mediapc-busy.zip").write_bytes(b"x")
    two = start(data, "from plugins import instance\ninstance.WAIT_S = 0.3\nimport app")
    out = two.communicate(timeout=120)[0]
    check("another ModLab" in out and (data / ".mediapc-busy.zip").exists(),
          "a second ModLab stops before it touches a file of the first", out[-300:])
    run = subprocess.run([sys.executable, "-m", "plugins.data_backup", "create"], cwd=ROOT, text=True, capture_output=True,
                         env={**os.environ, "MODLAB_DATA": str(data)})
    made = list((data / B.FOLDER).glob("*.tar.gz"))
    check(run.returncode == 0 and len(made) == 1, "backup while ModLab runs", run.stderr)
    env = {k: v for k, v in os.environ.items() if k != "MODLAB_INSTANCE_LOCK"}
    run = subprocess.run([sys.executable, "-m", "plugins.data_backup", "restore", str(made[0])], cwd=ROOT, text=True,
                         capture_output=True, env={**env, "MODLAB_DATA": str(data)})
    check(run.returncode == 1 and "stop it first" in run.stderr, "no restore while ModLab runs", run.stderr)
    one.communicate("")


def tree(data):
    return {p.relative_to(data).as_posix(): p.read_bytes() for p in data.rglob("*")
            if p.is_file() and not p.name.startswith("modlab.") and not B._stay(p.relative_to(data).parts[0])}


def test_backup(tmp):
    data = tmp / "data"
    for d in ("auth", "jobs/000000000001", "uploads/abcdef12", "banks/b"):
        (data / d).mkdir(parents=True)
    D.prepare(data)
    fill(data, 300)
    files = {"auth/state.json": "one", "jobs/000000000001/log.txt": "log", "uploads/abcdef12/a.wav": "wav",
             "banks/b/meta.json": "bank"}
    for k, v in files.items():
        (data / k).write_text(v)
    before = tree(data)
    hold = D.connect(data)                 # a connection stays open and writes: the newest jobs are only in the -wal file
    hold.execute("DELETE FROM jobs WHERE id='000000000000'")
    hold.commit()
    small, full = B.create(data), B.create(data, full=True)
    hold.close()
    check(small.stat().st_mode & 0o777 == 0o600, "the backup is only readable for ModLab")
    with tarfile.open(small) as t:
        names = t.getnames()
    check("banks/b/meta.json" in names and not any(n.startswith(("uploads", "jobs", B.FOLDER)) for n in names),
          "a normal backup leaves out uploads and jobs", names)

    fill(data, 900, 300)
    (data / "auth" / "state.json").write_text("two")
    (data / "added.json").write_text("later")
    (data / "jobs/000000000001/log.txt").write_text("newer log")
    keep = Path(shutil.copy(data / "modlab.db", tmp / "newer.db"))
    (data / "modlab.db-wal").write_bytes(b"left over")
    old = B.restore(data, small)
    check(count(data) == 299 and (data / "auth/state.json").read_text() == "one" and not (data / "added.json").exists(),
          "restore: database and files are those of the backup", count(data))
    check((data / "jobs/000000000001/log.txt").read_text() == "newer log", "a normal restore leaves jobs alone")
    with closing(D.connect(data)) as c:
        check(D.problem(c) is None, "the restored database is sound, whatever -wal file was there")
    check((old / "added.json").read_text() == "later" and (old / "modlab.db").read_bytes() == keep.read_bytes(),
          "the previous data is kept")
    with closing(D.connect(data)) as c, c:      # a build made after the backup, and a job whose folder is gone
        c.execute("INSERT INTO jobs VALUES('b00000000001','audio_workbench','workbench-build','done','[]',0,1)")
        c.execute("INSERT INTO jobs VALUES('b00000000002','p','o','done','[]',0,1)")
    (data / "jobs/b00000000001").mkdir()
    time.sleep(1.1)
    was = {p.name: p.read_bytes() for p in data.glob("modlab.db*")}
    old = B.restore(data, small)
    with closing(D.connect(data)) as c:
        ids = {r[0] for r in c.execute("SELECT id FROM jobs WHERE id LIKE 'b%'")}
    check(ids == {"b00000000001"} and count(data) == 300, "a normal restore keeps the jobs that are still in data/jobs", ids)
    check({p.name: p.read_bytes() for p in old.glob("modlab.db*")} == was, "and the previous database is kept unchanged")
    (data / "modlab.db").write_bytes(b"broken" * 2000)
    time.sleep(1.1)
    B.restore(data, small)
    check(count(data) == 299, "a normal restore also works when the current database is damaged")
    (data / "jobs/b00000000001").rmdir()
    time.sleep(1.1)
    B.restore(data, full)
    check(tree(data) == before and count(data) == 299, "a full backup brings everything back")

    empty = tmp / "other-machine"
    B.restore(empty, full)
    check(tree(empty) == before and count(empty) == 299, "restore into an empty folder")

    now = tree(data)
    cut = tmp / "cut.tar.gz"
    cut.write_bytes(full.read_bytes()[:-200])
    strange = tmp / "strange.tar.gz"
    with tarfile.open(strange, "w:gz") as t:
        t.add(data / "auth/state.json", "state.json")
    evil = tmp / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as t:
        (tmp / "m").write_text('{"format": 1}')
        t.add(tmp / "m", B.MANIFEST)
        t.add(tmp / "m", "../outside.txt")
    (data / "banks/b/noise.wav").write_bytes(os.urandom(1 << 20))
    raw = bytearray(B.create(data).read_bytes())
    (data / "banks/b/noise.wav").unlink()
    flipped, garbled = tmp / "flipped.tar.gz", tmp / "garbled.tar.gz"
    half = len(raw) // 2
    raw[half] ^= 1
    flipped.write_bytes(raw)
    raw[half:half + 4000] = b"\xff" * 4000
    garbled.write_bytes(raw)
    for f, what in ((cut, "a cut off backup"), (flipped, "one changed bit in a recording"), (garbled, "a damaged part"), (strange, "another archive"), (evil, "a path outside the folder")):
        time.sleep(1.1)
        try:
            B.restore(data, f)
            ok = False
        except B.BackupError:
            ok = True
        check(ok and tree(data) == now and count(data) == 299, f"{what} is refused and nothing changes")
    check(not (tmp / "outside.txt").exists() and not list(data.glob(B.WORK + "*")), "no leftovers")

    time.sleep(1.1)
    real, n = os.rename, [0]

    def fail_later(a, b):
        n[0] += 1
        if n[0] == 4:
            raise OSError("disk")
        real(a, b)
    os.rename = fail_later
    try:
        B.restore(data, small)
        ok = False
    except B.BackupError:
        ok = True
    finally:
        os.rename = real
    check(ok and tree(data) == now and count(data) == 299, "a restore that fails while swapping is turned back")


def test_backup_complete(tmp):
    data = tmp / "data"
    (data / "auth").mkdir(parents=True)
    (data / "auth").chmod(0o700)
    (data / "auth" / "state.json").write_text("one")
    (data / "top.json").write_text("file in the data folder itself")
    D.prepare(data)
    (data / B.FOLDER).mkdir()
    (data / B.FOLDER / ".0a1b2c3d.part").write_bytes(b"x")
    os.utime(data / B.FOLDER / ".0a1b2c3d.part", (1, 1))
    fill(data, 50)
    made, errors = [], []

    def go():
        try:
            made.append(B.create(data))
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    inside = []
    for f in made:
        with tarfile.open(f) as t:
            inside.append({"modlab.db", "top.json", "auth/state.json"} <= set(t.getnames()))
    check(not errors and len(set(made)) == 4 and all(inside), "four backups at the same time: four complete files", errors or made)
    check({p for p in (data / B.FOLDER).iterdir()} == set(made), "and no temporary files stay")
    B.restore(data, made[0])
    check((data / "auth").stat().st_mode & 0o777 == 0o700, "a restored folder keeps its rights")

    real = os.scandir

    def no_access(p="."):
        if Path(os.fsdecode(p)).name == "auth":
            raise PermissionError(13, "Permission denied", str(p))
        return real(p)
    os.scandir = no_access
    try:
        B.create(data)
        ok = False
    except B.BackupError as e:
        ok = "auth" in str(e)
    finally:
        os.scandir = real
    check(ok and len(list((data / B.FOLDER).iterdir())) == 4, "a folder that cannot be read: no backup that seems complete")


def test_health():
    data = Path(tempfile.mkdtemp(prefix="modlab_health_")) / "data"
    os.environ.update(MODLAB_DATA=str(data), MODLAB_TELEMETRY_PORT="0", MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    import app as modlab
    from fastapi.testclient import TestClient
    c = TestClient(modlab.app)
    check(c.get("/api/health").json()["ok"] is True, "health: ok")
    for name in (B.FOLDER, D.COPIES, B.OLD + "1"):
        check(modlab.secret_path((data / name / "x").resolve()), f"{name} is never input for a tool")
    for f in data.glob("modlab.db*"):
        f.unlink()
    (data / "modlab.db").write_bytes(b"broken" * 2000)
    r = c.get("/api/health")
    check(r.status_code == 503 and r.json()["ok"] is False, "health: a damaged database gives 503", r.text)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as t:
        for i, fn in enumerate((test_steps, test_start, test_backup, test_backup_complete)):
            d = Path(t) / str(i)
            d.mkdir()
            fn(d)
    test_health()
    print()
    print("ALL OK" if not fails else f"{len(fails)} FAILED")
    sys.exit(1 if fails else 0)
