"""UI test of the page with more mods for San Andreas: runs tests/ui_gta_mods.js against a local server with a generated game share.

    python tests/test_ui_gta_mods.py        (MODLAB_SHOTS=<folder> also saves screenshots)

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
from plugins import gta_mods as M  # noqa: E402
from plugins import ue4pak  # noqa: E402
from test_gta_mods import game_files  # noqa: E402
from test_gta_weather import SA, add_cleo  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="modlab_uimods_"))
share, tri = make_share(TMP)
win = tri / SA / "Gameface/Binaries/Win64"
add_cleo(win)
(win / "CLEO/modlab-menu[mem][dll].js").write_text("menu")
(tri / SA / M.T.BASE_PAK).write_bytes(ue4pak.write_pak(game_files()))
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
env = {**os.environ, "MODLAB_DATA": str(TMP / "data"), "MODLAB_GAME_REF": str(share), "MODLAB_TELEMETRY_PORT": "0",
       "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth")}
# the server knows the generated shaders instead of those of the game
start = "\n".join((f"import sys; sys.path[:0] = [{str(ROOT)!r}, {str(ROOT / 'tests')!r}]", "import scenery_files, uvicorn",
                   "scenery_files.use_recipes()", f"uvicorn.run('app:app', port={port})"))
srv = subprocess.Popen([sys.executable, "-c", start], cwd=ROOT, env=env,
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
    code = subprocess.run(["node", str(ROOT / "tests" / "ui_gta_mods.js")],
                          env={**os.environ, "MODLAB_URL": url, "MENU_FROM": str(M.MENU_ADDON), "MENU_TO": str(win / M.MENU_NAME)}).returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
