"""Limit and cleanup for uploads and jobs (plugins/storage.py): python tests/test_storage.py"""
import json
import os
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


DATA = Path(tempfile.mkdtemp(prefix="modlab_storage_")) / "data"
os.environ.update(MODLAB_DATA=str(DATA), MODLAB_TELEMETRY_PORT="0", MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"),
                  MODLAB_MAX_UPLOAD_MB="1", MODLAB_MIN_FREE_MB="1")
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

c = TestClient(modlab.app)
st = modlab.C.storage
JOBS, UPS = DATA / "jobs", DATA / "uploads"


def up(n=1000):
    return c.post("/api/uploads", files={"file": ("a.wav", b"x" * n)})


def age(d, days):
    t = time.time() - days * 86400
    for f in [*d.rglob("*"), d]:
        os.utime(f, (t, t))


def job(jid, status, days, text=""):
    d = JOBS / jid / "cfg"
    d.mkdir(parents=True)
    (d / "config.json").write_text(json.dumps({"id": jid, "x": text}))
    (JOBS / jid / "log.txt").write_text("log")
    age(JOBS / jid, days)
    with closing(modlab.C.db()) as db, db:
        db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?)", (jid, "p", "o", status, json.dumps([text]), 0,
                                                             time.time() - days * 86400))
    return JOBS / jid


# ------------------------------------------------------------------ limits
r = up()
check("an upload within the limits works", r.status_code == 200, r.text[:200])
n0 = len(list(UPS.iterdir()))
check("a too large upload is refused before it is read (413)", up(3 << 20).status_code == 413)
r = c.post("/api/uploads", content=iter([b"--x\r\n"]), headers={"Content-Type": "multipart/form-data; boundary=x"})
check("an upload without a length is refused (411)", r.status_code == 411, r.status_code)
st.max, st._t = 1500, 0
r = up()
check("above the total limit: 507 with an explanation", r.status_code == 507 and "MODLAB_MAX_STORAGE_GB" in r.text, r.text[:200])
check("the refused uploads leave nothing behind", len(list(UPS.iterdir())) == n0)
st.max, st._t = 10, 0
try:
    modlab.C.newjob("0" * 12, "p", "o", [])
    ok = False
except modlab.HTTPException as e:
    ok = e.status_code == 507
check("no new job above the limit either", ok)
st.max = 0
check("0 = no limit", up().status_code == 200)
st.max, st._t = 5000, 0
check("two uploads in a row count at once", [up().status_code for _ in range(4)][-1] == 507)
st.max, st._t = 0, 0
st.min_free = 1 << 60
check("no free space on the disk: 507", up().status_code == 507)
r = c.post("/api/reshade/upload", files={"file": ("a.ini", b"x")})
check("free space counts for every upload page", r.status_code == 507, r.status_code)
st.min_free = 1

# ------------------------------------------------------------------ cleaning up
for d in list(UPS.iterdir()):
    age(d, 0)


def upload(days):
    d = Path(up().json()["path"]).parent
    age(d, days)
    return d


free_, car, jobbed, new, running = upload(60), upload(60), upload(60), upload(2), upload(60)
plugin_dir = UPS / "map"
plugin_dir.mkdir(exist_ok=True)
age(plugin_dir, 60)
(DATA / "cars").mkdir(exist_ok=True)
(DATA / "cars" / "x.json").write_text(json.dumps({"source": f"{car}/a.wav"}))
done = job("aaaaaaaaaaa1", "done", 60, f"{jobbed}/a.wav")
failed = job("aaaaaaaaaaa2", "failed", 60)
failed_new = job("aaaaaaaaaaa3", "failed", 2)
parent = job("aaaaaaaaaaa4", "interrupted", 60)
child = job("aaaaaaaaaaa5", "done", 2, "aaaaaaaaaaa4")
busy = job("aaaaaaaaaaa6", "running", 60, f"{running}/a.wav")
p = c.get("/api/storage/cleanup").json()
check("preview: one unused upload and one failed job", p["uploads"]["count"] == 1 and p["failed"]["count"] == 1
      and "done" not in p and p["uploads"]["bytes"] == 1000, p)
check("the preview deletes nothing", free_.is_dir() and failed.is_dir())
r = c.post("/api/storage/cleanup", json={"days": 30, "kinds": ["uploads", "failed"]}).json()
check("cleanup: exactly those two are gone", r["removed"] == 2 and not free_.exists() and not failed.exists(), r)
check("kept: used by a car, by a job, by a running job, recent, plugin folder",
      all(d.is_dir() for d in (car, jobbed, running, new, plugin_dir)))
check("kept: recent failed job, job another job refers to, finished and running job",
      all(d.is_dir() for d in (failed_new, parent, child, done, busy)))
check("the removed job is out of the list, the others are not",
      {j["id"][-1] for j in c.get("/api/jobs").json()} == {"1", "3", "4", "5", "6"})
c.post("/api/storage/cleanup", json={"days": 30, "kinds": ["done"]})
check("finished jobs only when chosen", not done.exists() and child.is_dir() and busy.is_dir())
for body in ({}, {"days": 0, "kinds": ["uploads"]}, {"days": "x", "kinds": ["uploads"]}, {"days": 5, "kinds": ["x"]}):
    check(f"refused: {body}", c.post("/api/storage/cleanup", json=body).status_code == 400)

# what the audio pages put in uploads, folders that never became a job, jobs without a folder
def old_file(name, days=60):
    f = UPS / name
    f.parent.mkdir(exist_ok=True)
    f.write_bytes(b"x" * 100)
    age(f, days)
    return f


def clean(*kinds):
    return c.post("/api/storage/cleanup", json={"days": 30, "kinds": list(kinds)}).json()


clean("uploads")
unused = [old_file(n) for n in ("ytabcdefghijk.wav", "clean_0a1b2c3d.wav", "idle_resynth_0a1b2c3d.wav", "fs12_preview.wav",
                                "resynth_0a1b2c3d_Acc.wav", "resynth_0a1b2c3d_model.npz", "youtube/ytx.webm")]
used = [old_file(n) for n in ("yt_bcdefghij-.wav", "clean_1a1b2c3d.wav", "resynth_1a1b2c3d_Dec.wav")]
fresh, unknown = old_file("ytzbcdefghijk.wav", 2), old_file("notes.txt")
cuts = [old_file(f"split_{x}a1b2c3d/acc.wav").parent for x in "01"]
for d in cuts:
    age(d, 60)
(DATA / "audio-workbench").mkdir(exist_ok=True)
(DATA / "audio-workbench" / "session.json").write_text(json.dumps([str(f) for f in used] + [str(cuts[1] / "acc.wav")]))
r = clean("uploads")
check("cleanup: unused recordings and cut pieces go", not any(f.exists() for f in unused) and not cuts[0].exists(), r)
check("kept: those a project mentions, recent ones and unknown files",
      all(f.exists() for f in (*used, cuts[1], fresh, unknown)))
check("and the bytes are counted", r["bytes"] == 800 and r["removed"] == 8, r)

argv_only = upload(60)
with closing(modlab.C.db()) as db, db:
    db.execute("INSERT INTO jobs VALUES('bbbbbbbbbbb1','p','o','done',?,0,?)", (json.dumps([f"{argv_only}/a.wav"]), time.time()))
(JOBS / "bbbbbbbbbbb1").mkdir()
clean("uploads")
check("kept: an upload that only the command of a finished job mentions", argv_only.is_dir())

orphan, orphan_new = JOBS / "ccccccccccc1", JOBS / "ccccccccccc2"
for d, days in ((orphan, 60), (orphan_new, 0)):
    d.mkdir()
    (d / "x.wav").write_bytes(b"x" * 10)
    age(d, days)
with closing(modlab.C.db()) as db, db:
    db.execute("INSERT INTO jobs VALUES('ccccccccccc3','p','o','done','[]',0,?)", (time.time() - 60 * 86400,))
p = c.get("/api/storage/cleanup?kinds=failed").json()
r = clean("failed")
check("a folder without a job and a job without a folder go", r["removed"] == p["failed"]["count"] == 2 and not orphan.exists()
      and "ccccccccccc3" not in {j["id"] for j in c.get("/api/jobs").json()}, (p, r))
check("kept: a folder that is being filled now", orphan_new.is_dir())
built = JOBS / "ccccccccccc4"
(built / "cfg" / "out" / "mediapc").mkdir(parents=True)
for d in (built / "cfg" / "out" / "mediapc", built / "cfg" / "out", built / "cfg", built):
    age(d, 60)
clean("failed")
check("kept: a finished build that is not in the database", built.is_dir())

src = Path(up().json()["path"])
n0 = {d.name for d in JOBS.iterdir()}
r = c.post("/api/automod/build", json={"name": "G_V8NM_BMW_S54_Race_1", "template_xml": str(DATA / "none.xml"),
                                       "sources": {k: {"path": str(src)} for k in ("Acc", "Dec")}})
check("a refused build leaves no folder behind", r.status_code == 400 and {d.name for d in JOBS.iterdir()} == n0, r.text[:200])

images, sounds = DATA / "ai" / "images", DATA / "ai" / "audio-clean"
(DATA / "ai" / "queue.json").write_text(json.dumps([{"id": "eeeeeeeeeee2"}]))
cache = [images / "eeeeeeeeeee1-out.png", images / "eeeeeeeeeee2-in.png", sounds / f"a_ai_{'1' * 20}.wav", sounds / f"b_ai_{'2' * 20}.wav"]
for f in cache:
    f.write_bytes(b"x")
    age(f, 60)
(DATA / "audio-workbench" / "x.json").write_text(json.dumps({"path": str(cache[3])}))
clean("uploads", "failed", "done")
check("files of the AI worker only when chosen", all(f.exists() for f in cache))
clean("cache")
check("and then only those that nothing uses", [f.exists() for f in cache] == [False, True, False, True])

s = c.get("/api/storage").json()
check("the page gets sizes and limits", s["uploads"] > 0 and s["free"] > 0 and s["max"] == 0, s)

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
