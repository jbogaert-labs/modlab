"""Security test: stored secrets follow no changed address, user-typed links stay public (ML-06 cloud key, ML-11).

    python tests/test_security_outbound.py
"""
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


TMP = Path(tempfile.mkdtemp(prefix="modlab_secout_"))
os.environ.update(MODLAB_DATA=str(TMP / "data"), MODLAB_TELEMETRY_PORT="0", MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402
from plugins import netsafe  # noqa: E402

c = TestClient(modlab.app)

# ------------------------------------------------------------------ cloud AI key bound to its provider
r = c.put("/api/ai/config", json={"cloud": {"type": "openai", "url": "https://api.example.com/v1"}})
check("cloud address over https accepted", r.status_code == 200, r.text[:200])
c.post("/api/ai/key", json={"key": "not-a-real-key"})
has = lambda: bool(c.get("/api/ai/config").json()["cloud"].get("key_set"))  # noqa: E731
check("key stored", has(), c.get("/api/ai/config").json()["cloud"])
c.put("/api/ai/config", json={"cloud": {"type": "openai", "url": "https://api.example.com/v1", "model": "m"}})
check("saving the same address keeps the key", has())
c.put("/api/ai/config", json={"cloud": {"type": "openai", "url": "https://attacker.example/v1"}})
check("a changed cloud address clears the stored key", not has())
c.post("/api/ai/key", json={"key": "not-a-real-key"})
c.put("/api/ai/config", json={"cloud": {"type": "anthropic", "url": "https://attacker.example/v1"}})
check("a changed provider type clears the stored key", not has())
r = c.put("/api/ai/config", json={"cloud": {"url": "http://api.example.com/v1"}})
check("cloud address over plain http refused", r.status_code == 400, r.status_code)

# ------------------------------------------------------------------ public links only
for url in ("http://127.0.0.1:8000/", "http://10.0.0.1/x", "http://[::1]/", "http://169.254.169.254/latest/meta-data/",
            "http://user:pw@example.org/", "file:///etc/passwd", "http://localhost/"):
    try:
        netsafe.check_public_url(url)
        ok = False
    except HTTPException as e:
        ok = e.status_code == 400
    check(f"check_public_url refuses {url}", ok)


for ip, ok in (("93.184.216.34", True), ("2606:4700::1111", True), ("64:ff9b::5db8:d822", True), ("10.0.0.1", False),
               ("100.64.0.1", False), ("224.0.0.251", False), ("239.1.2.3", False), ("::ffff:10.0.0.1", False),
               ("::7f00:1", False), ("64:ff9b::a00:1", False), ("64:ff9b::7f00:1", False), ("64:ff9b:1::a00:1", False),
               ("2002:a00:1::1", False), ("2001:0:4136:e378:8000:63bf:f5ff:fffe", False), ("fe80::1%eth0", False),
               ("fd00::1", False), ("ff02::1", False), ("", False), ("x", False)):
    check(f"{ip or 'empty'} is {'public' if ok else 'not public'}", netsafe._public(ip) is ok)
seen = []


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        seen.append(self.path)
        if self.path == "/redirect":        # an answer without a body: the connection is released right away
            self.send_response(302)
            self.send_header("Location", "/end")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", "0" if self.path == "/empty" else "8")
        self.end_headers()
        if self.path != "/empty":
            self.wfile.write(b"internal")


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
orig = netsafe.check_public_url
netsafe.check_public_url = lambda url: None        # as if DNS said 'public' at check time (rebinding)
for path in ("/", "/empty", "/redirect"):
    try:
        netsafe.public_get(f"http://127.0.0.1:{srv.server_port}{path}")
        ok = False
    except HTTPException as e:
        ok = e.status_code == 400
    check(f"public_get {path}: refused when the connection ends up on an internal address", ok)
check("the internal server never saw a request", not seen, seen)
try:
    netsafe.public_get(f"https://127.0.0.1:{srv.server_port}/")
    ok = False
except HTTPException as e:
    ok = e.status_code == 400
check("public_get over https: refused before the handshake", ok)
real_public, netsafe._public = netsafe._public, lambda ip: True
os.environ["HTTP_PROXY"] = "http://192.0.2.1:9"
try:
    r = netsafe.public_get(f"http://127.0.0.1:{srv.server_port}/redirect", timeout=5)
    check("a public address works, redirects are followed, a proxy is not used", r.content == b"internal" and seen == ["/redirect", "/end"], seen)
finally:
    netsafe._public = real_public
    del os.environ["HTTP_PROXY"]
netsafe.check_public_url = orig
srv.shutdown()

# HD textures: the download link of a pack must be public
packs = c.get("/api/gta/hdtex/status").json()
pid = next(iter([p.get("id") for p in (packs.get("packs") or []) if p.get("id")]), None) if isinstance(packs, dict) else None
if pid:
    r = c.post(f"/api/gta/hdtex/{pid}/config", json={"download_url": "http://192.168.1.10/pack.zip"})
    check("HD textures: a download link to the local network is refused", r.status_code == 400, r.status_code)
else:
    print("OVERGESLAGEN HD textures: no pack in the status")

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
