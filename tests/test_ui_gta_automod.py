"""UI-test GTA V-automod: start ModLab met een nep-share en draait tests/ui_gta_automod.js met Playwright (Node).

    python tests/test_ui_gta_automod.py

De pagina /gta-automod.html tegen de echte API: een nagemaakte dlc.rpf uploaden, de auto bekijken (plaatje, gegevens),
een auto van de game kiezen, plan bekijken (met doorgemeten motorbank), toepassen en installeren, bestanden bekijken
(tekst, texturen, geluid), een los .awc als bron voor een mod zonder eigen geluid, NL en EN, zonder fouten in de
pagina. De bestanden komen uit tests/test_gta_automod.py (geen game- of mod-data).

Wordt overgeslagen (exit 0) als node of het Node-pakket playwright ontbreekt. Een eigen Chrome/Chromium gebruiken in
plaats van die van Playwright: zet MODLAB_CHROME op het pad van het programma.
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
sys.path.insert(0, str(ROOT / "tests"))
import test_gta_automod as G  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="modlab_uiam_"))
share, _paks = G.make_share(TMP)
files = TMP / "files"
files.mkdir()
(files / "dlc.rpf").write_bytes(G.make_dlc())
(files / "stil").mkdir()
(files / "stil" / "dlc.rpf").write_bytes(G.make_dlc(audio=False))
(files / "motor.awc").write_bytes(G.make_awc())
(files / "kapot.rpf").write_bytes(b"geen archief")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
env = {**os.environ, "MODLAB_DATA": str(TMP / "data"), "MODLAB_GAME_REF": str(share), "MODLAB_TELEMETRY_PORT": "0",
       "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth")}
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(port)], cwd=ROOT, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
code = 1
try:
    url = f"http://127.0.0.1:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/api/gta/automod/status", timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    r = subprocess.run(["node", str(ROOT / "tests" / "ui_gta_automod.js")],
                       env={**os.environ, "MODLAB_URL": url, "MODLAB_FILES": str(files),
                            "MODLAB_SHOTS": os.environ.get("MODLAB_SHOTS", "")})
    code = r.returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
