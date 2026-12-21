"""Security test: names and metadata from the game PC, mods and project zips never run as script (ML-03, ML-08).

1. static: no inline event handler in ui/ contains '${...}' (a quote in the data would end the string, because the
   HTML parser turns &#39; back into ' before the handler is compiled), and every page's esc() also escapes '.
2. where the data enters: the car scan ignores unusual file names, a mod zip with such a member is refused, and
   backup manifests are reduced to known fields and sections.
3. in Chromium (tests/ui_security.js): a car code, a backup manifest and a job file name with markup or quotes stay
   text, and the login page never redirects to another site.

    python tests/test_security_ui.py

The browser part is skipped when node or the Node package playwright is missing.
"""
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from test_fh6_sounds import car_xml  # noqa: E402

QUOTE = "AAA_Sport');__xss();('"
MARKUP = "<img src=x onerror=__xss()>"
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


# ------------------------------------------------------------------ 1. static rules for ui/
HANDLER = re.compile(r'\bon[a-z]+=\\?"([^"]*)\\?"')
bad_handlers, bad_esc = [], []
for f in sorted(list((ROOT / "ui").glob("*.html")) + list((ROOT / "ui").glob("*.js"))):
    for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
        for m in HANDLER.finditer(line):
            if re.search(r"'\$\{|\\''\s*\+", m.group(1)):
                bad_handlers.append(f"{f.name}:{n}: {m.group(0)[:90]}")
        if re.search(r"""replace\(/\[&<>"\]/g""", line):
            bad_esc.append(f"{f.name}:{n}")
check("ui: no '${...}' inside inline handlers (use jsArg())", not bad_handlers, "\n  " + "\n  ".join(bad_handlers[:20]))
check("ui: every esc() also escapes the single quote", not bad_esc, ", ".join(bad_esc[:20]))

# ------------------------------------------------------------------ 2. validation where the data enters
from plugins import fh6_mods  # noqa: E402

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("MyMod/mediapc/Audio/ModularCars/" + QUOTE + "-Engine.xml", "<x/>")
    z.writestr("MyMod/mediapc/Audio/ModularCars/CAR_OK-Engine.xml", "<x/>")
with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
    info = fh6_mods.inspect_zip(z)
check("mod zip: member with quotes is a problem (install refused)",
      any("ongewone tekens" in p["nl"] for p in info["problems"]), info["problems"])
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("My Mod (v1.2) [HD]/mediapc/Audio/ModularCars/CAR_OK-Engine.xml", "<x/>")
with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as z:
    info = fh6_mods.inspect_zip(z)
check("mod zip: normal names with spaces and brackets stay accepted", not info["problems"], info["problems"])

TMP = Path(tempfile.mkdtemp(prefix="modlab_secui_"))
DATA = TMP / "data"
game = TMP / "game"
for d in ("media/Audio/ModularCars", "media/Audio/EngineSynth", "mediapc/Audio/ModularCars", "mediapc/Audio/EngineSynth"):
    (game / d).mkdir(parents=True)
(game / "forzahorizon6.exe").write_bytes(b"MZ")
raw = car_xml(("G_V8NM_A_1_Eng", "G_V8NM_A_2_Eng"), ("G_V8NM_A_1_Exh", "G_V8NM_A_2_Exh"), ("G_V8NM_A_1_Int", "G_V8NM_A_2_Int"))
for code in ("CAR_OK", QUOTE):
    (game / "mediapc/Audio/ModularCars" / f"{code}-Engine.xml").write_bytes(raw)
# backups (local source -> data/backups/full): one with markup in its fields, one whose id does not match its folder
bk = DATA / "backups" / "full"
(bk / "20261221_070000").mkdir(parents=True)
(bk / "20261221_070000" / "manifest.json").write_text(json.dumps({
    "id": "20261221_070000", "label": MARKUP, "sections": ["engsynth", MARKUP], "files": [{"rel": "x", "size": 3}],
    "complete": True, "restores": [MARKUP, {"at": 1, "auto_backup": MARKUP, "written": "<b>"}], "kind": MARKUP}))
(bk / "20261221_070001").mkdir(parents=True)
(bk / "20261221_070001" / "manifest.json").write_text(json.dumps({"id": "x');__xss();('", "complete": True}))

os.environ.update(MODLAB_DATA=str(DATA), MODLAB_GAME_REF=str(game), MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"),
                  MODLAB_TELEMETRY_PORT="0")
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

c = TestClient(modlab.app)
c.post("/api/cars/scan")
for _ in range(200):
    s = c.get("/api/cars/scan").json()
    if s["state"] != "running":
        break
    time.sleep(0.05)
codes = [x["code"] for x in c.get("/api/sounds/state").json()["cars"]]
check("car scan: unusual file name ignored, normal car kept", codes == ["CAR_OK"], codes)
check("car scan: the ignored name is reported", any("ongewone bestandsnaam" in e for e in s.get("errors", [])), s)

items = {b["id"]: b for b in c.get("/api/backupall/list").json()["items"]}
b = items.get("20261221_070000", {})
check("backups: unknown sections dropped", b.get("sections") == ["engsynth"], b)
check("backups: restores reduced to numbers and ids",
      b.get("restores") == [{"at": 1, "written": 0, "removed": 0, "auto_backup": ""}], b.get("restores"))
check("backups: kind is full or partial only", b.get("kind") == "full", b.get("kind"))
check("backups: manifest with another id is shown as broken, under its folder name",
      items.get("20261221_070001", {}).get("broken") is True, items.get("20261221_070001"))

# a job whose output has a file with markup in its name (as a project zip can produce)
JOBS = DATA / "jobs"
(JOBS / "job1" / "out").mkdir(parents=True, exist_ok=True)
(JOBS / "job1" / "out" / (MARKUP + ".wav")).write_bytes(b"RIFF")
with sqlite3.connect(DATA / "modlab.db") as db:
    db.execute("INSERT INTO jobs VALUES('job1','fh6','build_project','done','[]',0,?)", (time.time(),))
# the sounds page: a car code with quotes that reached the index anyway (older index, or another path)
idx = DATA / "cars" / "index.json"
d = json.loads(idx.read_text())
d["cars"][0]["code"] = QUOTE
idx.write_text(json.dumps(d))

# ------------------------------------------------------------------ 3. in the browser
if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
    print("OVERGESLAGEN (browser): node + playwright niet gevonden")
else:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(port)], cwd=ROOT,
                           env={**os.environ}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/api/version", timeout=2)
                break
            except OSError:
                time.sleep(0.5)
        r = subprocess.run(["node", str(ROOT / "tests" / "ui_security.js")],
                           env={**os.environ, "MODLAB_URL": url, "QUOTE": QUOTE, "MARKUP": MARKUP})
        check("browser checks (tests/ui_security.js)", r.returncode == 0)
    finally:
        srv.terminate()
        srv.wait(10)

shutil.rmtree(TMP, ignore_errors=True)
print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
