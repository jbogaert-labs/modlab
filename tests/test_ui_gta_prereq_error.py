"""UI test: a GTA game whose folder cannot be read (or a failing status call) must not break the GTA pages.

The live crash log showed 'Unhandled promise: Cannot read properties of undefined' on /gta-menu.html: the
prerequisites box read status fields of a game that came back as {name, error}. Runs tests/ui_gta_prereq_error.js
with Playwright against a local server; the game PC answers are mocked in the browser.

    python tests/test_ui_gta_prereq_error.py

Skipped (exit 0) when node or the Node package playwright is missing.
"""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
    print("OVERGESLAGEN: node + playwright niet gevonden")
    sys.exit(0)

TMP = Path(tempfile.mkdtemp(prefix="modlab_uigta_"))
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
env = {**os.environ, "MODLAB_DATA": str(TMP / "data"), "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth"),
       "MODLAB_TELEMETRY_PORT": "0"}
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_gta_prereq_error.js")],
                          env={**os.environ, "MODLAB_URL": url}).returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
