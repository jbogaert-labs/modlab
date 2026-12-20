"""UI test: the login page (first-account setup with an authenticator code, sign out, sign in, English).

    python tests/test_ui_auth.py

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

TMP = Path(tempfile.mkdtemp(prefix="modlab_uiauth_"))
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
env = {**os.environ, "MODLAB_DATA": str(TMP / "data"), "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth"),
       "MODLAB_TELEMETRY_PORT": "0", "MODLAB_AUTH": "local"}
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(port)], cwd=ROOT, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
code = 1
try:
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/api/auth/status", timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    setup = (TMP / "data" / "auth" / "setup-code.txt").read_text().strip()
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_auth.js")],
                          env={**os.environ, "MODLAB_URL": url, "SETUP_CODE": setup}).returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
