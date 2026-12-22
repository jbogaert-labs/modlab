"""UI test of the house style: starts ModLab without a game source and runs two Playwright (Node) scripts.

    python tests/test_ui_theme.py

ui_theme.js    all text on every page has a contrast of at least 4.5:1: in the light theme, and in both themes with an
               own accent colour and a background picture (worst case: a black or a white picture behind the panel).
ui_appearance.js  the block House style on the Admin page, the switch for dark/light/system, logo and picture on the pages.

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
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
    print("SKIPPED: node + playwright not found")
    sys.exit(0)
TMP = Path(tempfile.mkdtemp(prefix="modlab_uitheme_"))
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
url = f"http://127.0.0.1:{port}"


def node(script, **extra):
    return subprocess.run(["node", str(ROOT / "tests" / script)], env={**os.environ, "MODLAB_URL": url, **extra}).returncode


def put(name, data, kind="application/octet-stream"):
    urllib.request.urlopen(urllib.request.Request(f"{url}/api/appearance/{name}", data, {"Content-Type": kind}, method="PUT"), timeout=10)


code = 1
try:
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/api/version", timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    code = node("ui_theme.js") | node("ui_appearance.js")
    put("accent", json.dumps({"color": "#1e3a8a"}).encode(), "application/json")
    put("background", (ROOT / "docs" / "assets" / "screenshots" / "backup.png").read_bytes())
    code |= node("ui_theme.js", PHOTO="1", THEMES="light,dark")
finally:
    srv.terminate()
    srv.wait(10)
    shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
