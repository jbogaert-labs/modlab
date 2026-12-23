"""Jobs while the database is in use by another program, and the same request twice: python tests/test_jobs_busy.py"""
import asyncio
import io
import os
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA = Path(tempfile.mkdtemp(prefix="modlab_busy_")) / "data"
os.environ.update(MODLAB_DATA=str(DATA), MODLAB_TELEMETRY_PORT="0", MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1",
                  MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
import app as modlab  # noqa: E402
import httpx  # noqa: E402
from plugins import database  # noqa: E402

C, fails = modlab.C, []
C.db = lambda timeout=0.4: database.connect(DATA, timeout)       # the real wait is 10 s


def check(cond, msg, extra=""):
    print(("ok  " if cond else "FAIL ") + msg + (f"  ({str(extra)[:300]})" if not cond and extra != "" else ""))
    if not cond:
        fails.append(msg)


def locked_zip():
    """A zip whose only file is marked as encrypted."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("config.json", "{}")
    raw = bytearray(b.getvalue())
    for sign, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        raw[raw.index(sign) + at] |= 1
    return bytes(raw)


LOCKED_ZIP = locked_zip()


def stored(jid):
    with closing(C.db()) as c:
        return tuple(c.execute("SELECT status, exit_code FROM jobs WHERE id=?", (jid,)).fetchone())


async def until(ready):
    """Wait for something that happens in the background, at most 20 s."""
    end = time.monotonic() + 20
    while not ready() and time.monotonic() < end:
        await asyncio.sleep(.02)


async def main():
    body = {"plugin": "fh6_audio", "op": "synth_test", "params": {"cyl": 4}}
    ran, go = [], asyncio.Event()

    real_run = C.run_plugin

    async def run_plugin(jid, plugin, op, argv):        # stands in for the synth: the status is what matters
        await C.status(jid, "running")
        await go.wait()
        ran.append(jid)
        await C.status(jid, "done", 0)
    C.run_plugin = run_plugin
    async with httpx.AsyncClient(transport=httpx.ASGITransport(modlab.app), base_url="http://127.0.0.1") as c:
        a, b = await asyncio.gather(*(c.post("/api/jobs", json=body) for _ in range(2)))
        check(a.json()["id"] == b.json()["id"] and len(list(modlab.JOBS.iterdir())) == 1, "the same request twice: one job", (a.text, b.text))
        other = await c.post("/api/jobs", json={**body, "params": {"cyl": 6}})
        check(other.json()["id"] != a.json()["id"], "another choice is another job")
        jid = a.json()["id"]
        await until(lambda: not C.unwritten and stored(jid)[0] == stored(other.json()["id"])[0] == "running")

        lock = sqlite3.connect(DATA / "modlab.db", isolation_level=None)
        lock.execute("BEGIN IMMEDIATE")
        go.set()
        worst, end = 0, time.monotonic() + 1.5
        while time.monotonic() < end:
            t = time.monotonic()
            ok = (await c.get("/api/health")).status_code == 200
            worst = max(worst, time.monotonic() - t)
            await asyncio.sleep(.02)
        check(ok and worst < .3, "the server keeps answering while the database is in use", round(worst, 2))
        check(jid in ran and stored(jid)[0] == "running", "the job is ready but its status cannot be stored yet")
        check((await c.get(f"/api/jobs/{jid}")).json()["status"] == "done", "the page already sees the real status")
        r = await c.post("/api/jobs", json=body)
        check(r.status_code == 503 and r.json()["detail_en"], "a new job: 503 with an explanation", r.text)
        lock.execute("ROLLBACK")
        lock.close()
        await until(lambda: not C.unwritten)
        check(stored(jid) == ("done", 0) and not C.unwritten, "the status is stored as soon as it can", stored(jid))
        r = await c.post("/api/jobs", json=body)
        check(r.status_code == 200 and r.json()["id"] != jid, "after the job is ready the same request starts a new one")

        await until(lambda: len(ran) == 3 and not C.unwritten)     # the job of the last request is ready too

    # the retry of "running" and the first write of "done" wait for the database together
    real, order, waiting, turn = C.setstatus, [], threading.Event(), threading.Event()

    def setstatus(jid, status, code=None):
        if status == "running":         # the older one gets its turn last
            waiting.set()
            turn.wait(20)
        real(jid, status, code)
        order.append(status)
    C.setstatus, race = setstatus, "a" * 12
    C.newjob(race, "p", "o", [])
    C.unwritten[race] = ("running", None)
    retry = asyncio.create_task(C._write(race))
    await until(waiting.is_set)
    await C.status(race, "done", 0)
    turn.set()
    await retry
    C.setstatus = real
    check(stored(race) == ("done", 0) and not C.unwritten and not C._writing, "an older status never replaces a newer one", (stored(race), order))

    if Path("/dev/full").exists():
        full = "b" * 12
        C.new_folder(full)
        (modlab.JOBS / full / "log.txt").symlink_to("/dev/full")
        C.newjob(full, "p", "o", [])
        await C.run_cli(full, "-c", ["import time; time.sleep(60)"], "/")
        check(stored(full) == ("failed", -1), "a full disk: the job fails instead of staying on running", stored(full))

    long = "c" * 12
    C.new_folder(long)
    C.newjob(long, "p", "o", [])
    start = asyncio.create_subprocess_exec

    async def with_much_output(*a, **kw):       # a lot of output was read just before the tool is stopped
        p = await start(*a, **kw)
        kill = p.kill
        p.kill = lambda: (kill(), p.stdout.feed_data(b"x" * 300000))
        return p
    asyncio.create_subprocess_exec = with_much_output
    t = time.monotonic()
    await C.run_cli(long, "-c", ["import time; print('x' * 300000, flush=True); time.sleep(30)"], "/")
    asyncio.create_subprocess_exec = start
    check(stored(long) == ("failed", -1) and time.monotonic() - t < 8, "a tool that ModLab stops following is stopped", stored(long))

    odd = "d" * 12
    C.new_folder(odd)
    C.newjob(odd, "p", "o", [])
    z = DATA / "odd.zip"
    z.write_bytes(LOCKED_ZIP)
    await real_run(odd, None, {"pre": "unzip", "cli": "build"}, [str(z)])
    check(stored(odd) == ("failed", -1), "a zip with a password: the job fails instead of staying in the queue", stored(odd))


asyncio.run(main())
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
