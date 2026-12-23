"""AI queue: waiting tasks survive a restart, retries slow down and stop, cancelling works while the AI server is slow,
and a long queue never loses waiting tasks.

    python tests/test_ai_queue.py
"""
import json
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from plugins import ai_core as A  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="modlab_aiq_"))
fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


def yes(*_):
    return True, ""


def queue(name, handler, ready=yes, window=yes):
    return A.Queue(TMP / name, window, ready, {"x": handler})


# ---------------------------------------------------------------- restart
ran = []
q = queue("restart.json", lambda j: ran.append(j["label"]))
for name in "abc":
    q.add("x", name, {"n": name})
q.jobs[0]["status"], q.jobs[1]["status"] = "running", "waiting"
q.jobs.append({**q.jobs[2], "id": "gone", "kind": "removed"})
q._save()
q = queue("restart.json", lambda j: ran.append((j["label"], j["params"]["n"])))
check([j["status"] for j in q.jobs] == ["interrupted", "waiting", "queued", "interrupted"],
      f"restart: only what ran is interrupted ({[j['status'] for j in q.jobs]})")
while q.run_one():
    pass
check(ran == [("b", "b"), ("c", "c")], f"restart: the waiting tasks run, in order ({ran})")
for raw in ("", "{}", "[1]"):
    (TMP / "bad.json").write_text(raw)
    check(queue("bad.json", yes).jobs == [], f"unreadable list {raw!r}: starts empty")


# ---------------------------------------------------------------- the AI goes away during a task
def raiser(e):
    def h(j):
        raise e
    return h


q = queue("retry.json", raiser(A.AIUnavailable("gone")))
jid = q.add("x", "x", {})["id"]
pauses = []
while True:
    j = q.run_one()
    if j["status"] != "waiting":
        break
    pauses.append(round(j["next"] - time.time()))
    if len(pauses) == 1:
        check(q.run_one() is None and j["reason"] == "AI niet bereikbaar", "no new attempt during the pause")
    if len(pauses) > 20:
        break
    j["next"] = 0
check(j["status"] == "failed" and len(pauses) == q.MAX_TRIES - 1 and j["finished"], f"stops after {len(pauses) + 1} attempts")
check(pauses[:3] == [15, 30, 60] and max(pauses) <= q.RETRY_MAX_S, f"the pause grows ({pauses})")

q = queue("busy.json", raiser(A.AIBusy("no memory")))
jid = q.add("x", "x", {})["id"]
for _ in range(q.MAX_TRIES + 2):
    j = q.run_one()
    j["next"] = 0
check(j["status"] == "waiting" and j["reason"] == "no memory", "a busy AI does not make the task fail")
j["next"] = time.time() + 900
check(q.run_now(jid) and q.run_one() is j, "'run now' skips the pause")

# ---------------------------------------------------------------- a slow AI server does not hold the list
inside, go = threading.Event(), threading.Event()


def slow(j):
    inside.set()
    go.wait(10)
    return True, ""


ran = []
q = queue("slow.json", lambda j: ran.append(1), ready=slow)
jid = q.add("x", "x", {})["id"]
t = threading.Thread(target=q.run_one)
t.start()
inside.wait(5)
t0 = time.time()
listed, cancelled = len(q.list()), q.cancel(jid)
took = time.time() - t0
go.set()
t.join(10)
check(listed == 1 and cancelled and took < 2, f"list and cancel answer while the server is asked ({took:.1f} s)")
check(ran == [] and q.get(jid)["status"] == "cancelled", "a task cancelled in that moment does not run")

# ---------------------------------------------------------------- long queue
q = queue("long.json", yes, window=lambda: (False, "paused"))
first = q.add("x", "first", {})["id"]
for n in range(q.KEEP + 30):
    q.jobs.append({**q.jobs[0], "id": f"d{n}", "status": "done"})
last = q.add("x", "last", {})["id"]
kept = json.loads((TMP / "long.json").read_text())
check(kept[0]["id"] == first and kept[-1]["id"] == last and len(kept) == q.KEEP + 2 and kept[1]["id"] == "d30",
      f"only the oldest finished tasks go ({len(kept)})")

print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
