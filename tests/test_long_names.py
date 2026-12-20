"""Over-long names and paths in a request give a clean 400, not a 500 (found by an OWASP ZAP API scan).

    python tests/test_long_names.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_long_"))
os.environ["MODLAB_DATA"] = str(TMP / "data")
os.environ["MODLAB_TOOL"] = str(ROOT / "vendor" / "fh6synth")
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

client = TestClient(modlab.app, raise_server_exceptions=False)
fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


LONG = "A" * 600
for method, url, kw in [
    ("get", "/api/reshade/files", {"params": {"path": LONG}}),
    ("get", "/api/reshade/download", {"params": {"path": LONG}}),
    ("get", "/api/reshade/ini", {"params": {"path": LONG}}),
    ("delete", "/api/reshade/file", {"params": {"path": LONG}}),
    ("post", "/api/reshade/upload", {"params": {"path": LONG}, "files": {"file": ("a.ini", b"[x]")}}),
    ("post", "/api/reshade/upload", {"files": {"file": (LONG + ".ini", b"[x]")}}),
]:
    r = getattr(client, method)(url, **kw)
    check(r.status_code == 400 and "te lang" in r.json().get("detail", "") and r.json().get("detail_en"),
          f"{method.upper()} {url}: 400 with a readable message ({r.status_code})")

r = client.post("/api/uploads", files={"file": (LONG + ".wav", b"RIFF")})
check(r.status_code == 200, "upload with a 600-character name is accepted")
p = Path(r.json()["path"])
check(p.is_file() and len(p.name) <= 150 and p.name.endswith(".wav"), f"stored under a shortened name, extension kept ({len(p.name)})")
r = client.post("/api/uploads", files={"file": ("B" * 400, b"x")})
check(r.status_code == 200 and len(Path(r.json()["path"]).name) <= 150, "long name without extension shortened too")
r = client.post("/api/uploads", files={"file": ("normal name.wav", b"x")})
check(r.status_code == 200 and Path(r.json()["path"]).name == "normal_name.wav", "normal names unchanged")


def _boom():
    raise PermissionError(13, "denied")


modlab.app.add_api_route("/api/_test_oserror", _boom)
modlab.app.router.routes.insert(0, modlab.app.router.routes.pop())   # before the static mount on "/"

check(client.get("/api/_test_oserror").status_code == 500, "other OSErrors stay a server error (500)")

print("\n" + ("ALLE TESTS GESLAAGD" if not fails else f"{len(fails)} FOUT(EN)"))
sys.exit(1 if fails else 0)
