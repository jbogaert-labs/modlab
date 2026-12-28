"""UI test of the GTA engine synth page: runs tests/ui_gta_engine.js against a local server with a generated game share.

    python tests/test_ui_gta_engine.py        (MODLAB_SHOTS=<folder> also saves screenshots)

Skipped (exit 0) when node or the Node package playwright is missing."""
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
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from test_gta_engine_page import make_share  # noqa: E402
from test_gta_bankrec import engine_recording, wav_bytes  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="modlab_uiengine_"))
share, _sa = make_share(TMP)
(TMP / "ride.wav").write_bytes(wav_bytes(engine_recording()))
# one voice of the list of every car, as if it was made before: nothing is downloaded in this test
from plugins import gta_engine_library as GL  # noqa: E402
from plugins import gta_engine_pack as EP  # noqa: E402
from plugins import gta_engine_pick as PK  # noqa: E402
voices = TMP / "data/gta/engine/voices"
voices.mkdir(parents=True)
layers = EP.from_takes(PK.choose([{"id": "x", "parts": PK.parts(engine_recording(), 4)}]))
(voices / "ferrari.mle").write_bytes(EP.write_pack(layers))
(voices / "made.json").write_text(json.dumps({"ferrari": GL.load()["version"]}))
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_gta_engine.js")],
                          env={**os.environ, "MODLAB_URL": url, "RIDE": str(TMP / "ride.wav")}).returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
