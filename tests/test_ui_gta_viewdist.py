"""UI test of the view distance on the HD textures page: runs tests/ui_gta_viewdist.js against a local server.

    python tests/test_ui_gta_viewdist.py        (MODLAB_SHOTS=<folder> also saves screenshots)

Skipped (exit 0) when node or the Node package playwright is missing."""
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
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_gta import make_share  # noqa: E402
from test_gta_viewdist import STOCK, ini  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="modlab_uiviewdist_"))
share, _ = make_share(TMP)
sa = ini(share, "player", "sa")
sa.parent.mkdir(parents=True)
sa.write_bytes(STOCK)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
env = {**os.environ, "MODLAB_DATA": str(TMP / "data"), "MODLAB_GAME_REF": str(share), "MODLAB_TELEMETRY_PORT": "0",
       "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth")}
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_gta_viewdist.js")],
                          env={**os.environ, "MODLAB_URL": url}).returncode
finally:
    srv.terminate()
    srv.wait(10)
code = code or int(sa.read_bytes() != STOCK)        # switched on and off again
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
