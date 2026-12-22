"""UI test over every page in ui/: starts ModLab without a game source and runs tests/ui_pages.js with Playwright (Node).

    python tests/test_ui_pages.py

Every page loads and switches language (NL -> EN -> NL) without a JavaScript error. Errors in a language callback
are caught by i18n.js and only logged, so the console is checked too. On a 390 px phone screen nothing sticks out to
the right (except inside a box that scrolls) and form fields are at least 16 px, so iOS does not zoom in on them.
The audio menu is folded to one line on a phone. The start page shows recent work by name and reads the car list after
the shared folder is saved.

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
    print("SKIPPED: node + playwright not found")
    sys.exit(0)
TMP = Path(tempfile.mkdtemp(prefix="modlab_uipages_"))
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_pages.js")], env={**os.environ, "MODLAB_URL": url}).returncode
finally:
    srv.terminate()
    srv.wait(10)
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
