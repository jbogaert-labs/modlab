"""API documentation is off unless asked for, and /.well-known/security.txt exists (live webcheck 20-12-2026).

    python tests/test_api_docs_security_txt.py
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_docs_"))
os.environ["MODLAB_DATA"] = str(TMP / "data")
os.environ["MODLAB_TOOL"] = str(ROOT / "vendor" / "fh6synth")
os.environ.pop("MODLAB_API_DOCS", None)
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

client = TestClient(modlab.app, raise_server_exceptions=False)
fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


for url in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
    r = client.get(url)
    check(r.status_code == 404 and "swagger" not in r.text.lower() and '"paths"' not in r.text,
          f"default: {url} is not served ({r.status_code})")

r = client.get("/.well-known/security.txt")
check(r.status_code == 200 and r.headers["content-type"].startswith("text/plain"), f"security.txt: 200 text/plain ({r.status_code})")
fields = dict(line.split(": ", 1) for line in r.text.strip().splitlines())
check(fields.get("Contact", "").startswith("https://github.com/jbogaert-labs/modlab/security/"), "security.txt: Contact")
try:
    exp = time.mktime(time.strptime(fields["Expires"], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    check(time.time() + 30 * 86400 < exp < time.time() + 365 * 86400, "security.txt: Expires in the future, under a year")
except (KeyError, ValueError) as e:
    check(False, f"security.txt: Expires readable ({e})")
check("Policy" in fields and "Preferred-Languages" in fields, "security.txt: Policy and Preferred-Languages")
check(r.headers.get("x-content-type-options") == "nosniff", "security.txt: security headers present")

# with MODLAB_API_DOCS=1 they are back (fresh process: the setting is read at start-up)
code = """
import sys; sys.path.insert(0, %r)
from fastapi.testclient import TestClient
import app
c = TestClient(app.app)
print(c.get('/docs').status_code, c.get('/openapi.json').status_code, c.get('/redoc').status_code)
""" % str(ROOT)
out = subprocess.run([sys.executable, "-c", code], env={**os.environ, "MODLAB_API_DOCS": "1"}, cwd=ROOT,
                     capture_output=True, text=True, timeout=300)
check(out.stdout.strip().splitlines()[-1:] == ["200 200 200"] if out.stdout else False,
      f"MODLAB_API_DOCS=1: /docs, /openapi.json and /redoc served ({out.stdout.strip()[-40:]} {out.stderr[-200:]})")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
