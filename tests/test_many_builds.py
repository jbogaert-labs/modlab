"""Every finished build stays findable, however many jobs came after it.

    python tests/test_many_builds.py
"""
import json
import os
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_many_"))
os.environ.update(MODLAB_DATA=str(TMP / "data"), MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"), MODLAB_AUTH="off",
                  MODLAB_AUTH_INSECURE="1")
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

C, c = modlab.C, TestClient(modlab.app)
fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


def build(jid, car, name, created):
    d = C.JOBS / jid
    es = d / "cfg" / "out" / "mediapc" / "Audio" / "EngineSynth"
    es.mkdir(parents=True)
    (es / f"{name}.zip").write_bytes(b"PK")
    (d / "raw").mkdir()
    (d / "raw" / "a.wav").write_bytes(b"RIFF")
    (d / "raw" / "index.json").write_text(json.dumps(
        [{"file": "a.wav", "label": name, "url": f"https://www.youtube.com/watch?v={jid[:11]}", "kind": "youtube"}]))
    (d / "cfg" / "config.json").write_text(json.dumps({"vehicle": car, "channels": {}}))
    return jid, "audio_workbench", "workbench-build", "done", json.dumps([name]), 0, created


now = time.time()
OLD = "0" * 11 + "1"
rows = [build(OLD, "Old_Car", "oldest", now - 1e6)]
rows += [build(f"{n:012x}", "New_Car", f"b{n}", now - 5000 + n) for n in range(0x1000, 0x1000 + 250)]
rows += [(f"{n:012x}", "tools", "scan", "done", "[]", 0, now + n - 0x9000) for n in range(0x9000, 0x9000 + 150)]
with closing(C.db()) as db:
    db.executemany("INSERT INTO jobs(id,plugin,op,status,argv,exit_code,created) VALUES(?,?,?,?,?,?,?)", rows)
    db.commit()

jobs = c.get("/api/jobs").json()
check(jobs[-1]["id"] == OLD and len(jobs) == 351, f"job list: the last 100 and every build ({len(jobs)})")
check([j["created"] for j in jobs] == sorted((j["created"] for j in jobs), reverse=True), "job list: newest first")
for path in ("builds", "build-parts"):
    t0 = time.time()
    got = c.get(f"/api/workbench/{path}").json()
    check(len(got) == 251 and OLD in (got[-1].get("id"), got[-1].get("job_id")),
          f"{path}: the oldest build is there ({len(got)}, {time.time() - t0:.2f} s)")


def used(car):
    r = c.get("/api/recsearch/recommended", params={"vehicle": car})
    return OLD in r.text


check(used("old_car"), "recordings of the oldest build are offered for its car")
check(not used("Other_Car"), "and not for another car")
cfg = C.JOBS / OLD / "cfg" / "config.json"
cfg.write_text(json.dumps({"vehicle": "Other_Car", "channels": {}}))
os.utime(cfg, (now, now))
check(used("Other_Car") and not used("Old_Car"), "a changed build is read again")
cfg.write_text("{")
os.utime(cfg, (now + 1, now + 1))
check(not used("Other_Car"), "an unreadable build is skipped")

print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
