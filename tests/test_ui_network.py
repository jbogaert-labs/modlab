"""UI test for a bad connection and other browser behaviour: starts ModLab and runs tests/ui_network.js with Playwright.

    python tests/test_ui_network.py

A dropped request is tried again, a double click sends once, no connection gives a readable message in both languages,
a refused save says so, the bank review reads every file once, and pages work on a narrow phone, by touch and with
only a keyboard. Skipped (exit 0) when node or the Node package playwright is missing.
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
    print("SKIPPED: node + playwright not found")
    sys.exit(0)
TMP = Path(tempfile.mkdtemp(prefix="modlab_uinet_"))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
env = {k: v for k, v in os.environ.items() if k != "MODLAB_GAME_REF"}
env.update({"MODLAB_DATA": str(TMP / "data"), "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth"),
            "MODLAB_TELEMETRY_PORT": "0", "MODLAB_AUTH": "off", "MODLAB_AUTH_INSECURE": "1"})
(TMP / "data").mkdir()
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_network.js")], env={**os.environ, "MODLAB_URL": url}).returncode
finally:
    srv.terminate()
    srv.wait(10)
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
