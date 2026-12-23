"""UI test of the GTA DLSS page: runs tests/ui_gta_dlss.js against a local server with a generated game share.

    python tests/test_ui_gta_dlss.py        (MODLAB_SHOTS=<folder> also saves screenshots)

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
from cryptography.hazmat.primitives.serialization import Encoding  # noqa: E402
from test_gta_dlss import ROOT_CA, add_game, dlss  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="modlab_uidlss_"))
share, tri = make_share(TMP)
win = tri / SA / "Gameface/Binaries/Win64"
add_cleo(win)
add_game(win, dlss((2, 3, 4, 0), "DLSSv2"))
for name, data in (("new", dlss()), ("wrong", b"not a program")):       # what the user downloaded
    (TMP / name).mkdir()
    (TMP / name / "nvngx_dlss.dll").write_bytes(data)
(TMP / "root.der").write_bytes(ROOT_CA.cert.public_bytes(Encoding.DER))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
env = {**os.environ, "MODLAB_DATA": str(TMP / "data"), "MODLAB_GAME_REF": str(share), "MODLAB_TELEMETRY_PORT": "0",
       "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth")}
# the server of this test trusts the made-up signer of the files above
START = """import sys, uvicorn
from cryptography import x509
from plugins import authenticode
root = x509.load_der_x509_certificate(open(sys.argv[1], 'rb').read())
authenticode._roots = lambda: (root,)
import app
uvicorn.run(app.app, port=int(sys.argv[2]))"""
srv = subprocess.Popen([sys.executable, "-c", START, str(TMP / "root.der"), str(port)], cwd=ROOT, env=env,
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_gta_dlss.js")],
                          env={**os.environ, "MODLAB_URL": url, "FILES": str(TMP)}).returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
