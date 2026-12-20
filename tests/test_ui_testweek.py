"""UI test, test week 20-12 (make existing features work fully): starts ModLab without a game source and runs
tests/ui_testweek.js with Playwright (Node).

    python tests/test_ui_testweek.py

1  No game source: one clear bar with a link to set it up (NL/EN), not on the start page; API answers 400 with
   header X-ModLab-Error: no-source.
2  English: Backup, Sound per car, ReShade and Handling explanations fully translated; My own copies shows the
   no-source error in English.
3  Weather God / Sky & time: the chosen preset stays readable.
4  FH6 Audio: 'Load AI proposal' fills the source matrix, peak, idle gain and rebuild levels from an AI plan.

Skipped (exit 0) when node or the Node package playwright is missing.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
    print("OVERGESLAGEN: node + playwright niet gevonden")
    sys.exit(0)
TMP = Path(tempfile.mkdtemp(prefix="modlab_uitw_"))
DATA = TMP / "data"
(DATA / "ai" / "audio").mkdir(parents=True)
plan = {"id": "0123456789ab", "vehicle": "BMW_M3_08", "description": "raw V8", "created": time.time(),
        "assign": [{"part": "Exh", "role": "Acc", "path": "/x/a.wav", "label": "Video A", "why": ""},
                   {"part": "Exh", "role": "Idle", "path": "/x/b.wav", "label": "Video B", "why": ""},
                   {"part": "Eng", "role": "Dec", "path": "/x/b.wav", "label": "Video B", "why": ""},
                   {"part": "Int", "role": "Acc", "path": "/x/gone.wav", "label": "Gone", "why": ""}],
        "mix": {"idle_gain": 3.5, "acc_db": 1.5, "dec_db": -2, "peak_db": -1.5},
        "notes_nl": "Rauw en luid.", "notes_en": "Raw and loud.", "queries": {"youtube": [], "freesound": []}}
(DATA / "ai" / "audio" / "0123456789ab.json").write_text(json.dumps(plan))
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
env = {k: v for k, v in os.environ.items() if k != "MODLAB_GAME_REF"}
env.update({"MODLAB_DATA": str(DATA), "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth"), "MODLAB_TELEMETRY_PORT": "0"})
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(port)], cwd=ROOT, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
code = 1
try:
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/api/version", timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    try:
        urllib.request.urlopen(url + "/api/weergod/backups", timeout=10)
        ok = False
    except urllib.error.HTTPError as e:
        ok = e.code == 400 and e.headers.get("X-ModLab-Error") == "no-source"
    print(("OK   " if ok else "FOUT ") + "1: API without game source: 400 + X-ModLab-Error: no-source")
    r = subprocess.run(["node", str(ROOT / "tests" / "ui_testweek.js")], env={**os.environ, "MODLAB_URL": url})
    code = r.returncode or (0 if ok else 1)
finally:
    srv.terminate()
    srv.wait(10)
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
