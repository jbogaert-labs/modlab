"""Jobs while the database is in use by another program, and the same request twice: python tests/test_jobs_busy.py"""
import asyncio
import os
import sqlite3
import sys
import tempfile
import time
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


def stored(jid):
    with closing(C.db()) as c:
        return tuple(c.execute("SELECT status, exit_code FROM jobs WHERE id=?", (jid,)).fetchone())


async def main():
    body = {"plugin": "fh6_audio", "op": "synth_test", "params": {"cyl": 4}}
    ran, go = [], asyncio.Event()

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
        await asyncio.sleep(.3)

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
        for _ in range(80):
            if not C.unwritten:
                break
            await asyncio.sleep(.1)
        check(stored(jid) == ("done", 0) and not C.unwritten, "the status is stored as soon as it can", stored(jid))
        r = await c.post("/api/jobs", json=body)
        check(r.status_code == 200 and r.json()["id"] != jid, "after the job is ready the same request starts a new one")


asyncio.run(main())
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
