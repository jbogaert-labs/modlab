"""UI test: file and bank names are shown as text, never run as HTML/JS (stored XSS).

File names in the ReShade folder (uploads, downloaded packs) and in an audio bank (uploaded zip/folder) used to go
into innerHTML and inline onclick handlers unescaped. Seeds such names and runs tests/ui_xss.js with Playwright.

    python tests/test_ui_xss.py

Skipped (exit 0) when node or the Node package playwright is missing.
"""
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not shutil.which("node") or subprocess.run(["node", "-e", "require('playwright')"], capture_output=True).returncode:
    print("OVERGESLAGEN: node + playwright niet gevonden")
    sys.exit(0)

PAYLOAD = "<img src=x onerror=__xss()>"
QUOTE = "a');__xss();('"          # breaks out of a '...' string in an inline onclick
TMP = Path(tempfile.mkdtemp(prefix="modlab_uixss_"))
DATA = TMP / "data"
(DATA / "reshade").mkdir(parents=True)
for n in (PAYLOAD + ".ini", QUOTE + ".ini"):
    (DATA / "reshade" / n).write_text("[x]\n")
(DATA / "reshade" / PAYLOAD).mkdir()            # a folder with such a name


def wav_bytes():
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\0\0" * 4800)
    return b.getvalue()


bank_src = DATA / "bank_src"
bank_src.mkdir()
for n in (PAYLOAD + "_1000.wav", PAYLOAD + "_2000.wav", PAYLOAD + "_3000.wav"):
    (bank_src / n).write_bytes(wav_bytes())

s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
env = {**os.environ, "MODLAB_DATA": str(DATA), "MODLAB_TOOL": str(ROOT / "vendor" / "fh6synth"),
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
    req = urllib.request.Request(url + "/api/banks", headers={"Content-Type": "application/json"},
                                 data=json.dumps({"source": {"type": "dir", "path": str(bank_src)},
                                                  "name": PAYLOAD}).encode())
    bank = json.loads(urllib.request.urlopen(req, timeout=60).read())
    r = subprocess.run(["node", str(ROOT / "tests" / "ui_xss.js")],
                       env={**os.environ, "MODLAB_URL": url, "BANK_ID": bank["id"], "PAYLOAD": PAYLOAD})
    code = r.returncode
finally:
    srv.terminate()
    srv.wait(10)
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(code)
