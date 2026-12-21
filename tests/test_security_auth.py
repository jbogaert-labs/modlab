"""Security test: proxy mode, allowed host names and the login brake (ML-02, ML-07).

    python tests/test_security_auth.py

Each mode runs in its own process, because the login mode is chosen when the app starts.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_secauth_"))
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


def probe(env, code):
    """Run code against a fresh app with these environment variables; returns the printed lines."""
    pre = ("import sys, json; sys.path.insert(0, %r)\nfrom fastapi.testclient import TestClient\nimport app\n"
           "def T(**kw): return TestClient(app.app, follow_redirects=False, **kw)\n") % str(ROOT)
    e = {k: v for k, v in os.environ.items() if not k.startswith("MODLAB_")}
    e.update(MODLAB_DATA=str(Path(tempfile.mkdtemp(dir=TMP)) / "data"), MODLAB_TELEMETRY_PORT="0",
             MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"), **env)
    r = subprocess.run([sys.executable, "-c", pre + code], cwd=ROOT, env=e, capture_output=True, text=True, timeout=300)
    if r.returncode:
        print(r.stderr[-1500:])
    return r.stdout.split()


# ------------------------------------------------------------------ ML-02: proxy mode
out = probe({"MODLAB_AUTH": "off"}, """
c = T()
print(c.get('/api/jobs').status_code, c.post('/api/source', json={}).status_code, c.get('/i18n.js').status_code,
      c.get('/api/tele/live').status_code)
""")
check("proxy mode without MODLAB_PROXY_SECRET: API refused with 503", out[:2] == ["503", "503"], out)
check("proxy mode without secret: static files and the in-game telemetry stay open", out[2:] == ["200", "200"], out)

out = probe({"MODLAB_AUTH": "off", "MODLAB_PROXY_SECRET": "s3cret-value"}, """
c = T()
H = 'X-ModLab-Proxy-Secret'
print(c.get('/api/jobs').status_code, c.get('/api/jobs', headers={H: 'wrong'}).status_code,
      c.get('/api/jobs', headers={H: 's3cret-value'}).status_code, c.get('/').status_code,
      c.get('/', headers={H: 's3cret-value'}).status_code)
""")
check("proxy mode: request without the proxy header refused (403)", out[:2] == ["403", "403"], out)
check("proxy mode: request with the proxy header works", out[2] == "200" and out[4] == "200", out)
check("proxy mode: pages need the header too", out[3] == "403", out)

out = probe({"MODLAB_AUTH": "off", "MODLAB_AUTH_INSECURE": "1"}, "print(T().get('/api/jobs').status_code)")
check("proxy mode with MODLAB_AUTH_INSECURE=1: open as before", out == ["200"], out)

# ------------------------------------------------------------------ ML-02: allowed host names (DNS rebinding)
out = probe({"MODLAB_AUTH": "off", "MODLAB_AUTH_INSECURE": "1", "MODLAB_ALLOWED_HOSTS": "modlab.example.org"}, """
c = T(base_url='http://modlab.example.org')
r = T(base_url='http://attacker.example:18001').post('/api/source', json={},
      headers={'Origin': 'http://attacker.example:18001', 'Sec-Fetch-Site': 'same-origin'})
print(c.get('/api/jobs').status_code, r.status_code, T(base_url='http://127.0.0.1:8000').get('/api/jobs').status_code)
""")
check("allowed hosts: the configured name works", out[:1] == ["200"], out)
check("allowed hosts: a rebound foreign name is refused, even with a matching Origin", out[1:2] == ["400"], out)
check("allowed hosts: 127.0.0.1 keeps working (healthcheck)", out[2:] == ["200"], out)

# ------------------------------------------------------------------ ML-07: login brake
code = """
import time, hashlib
from plugins import auth
store = app.C.auth
sec = auth.new_totp_secret()
# plain TOTP secret = an account from an older version (still accepted, encrypted at the next sign-in)
st = {"users": {"jonas": {"pw": auth.hash_password("a long pass phrase 1"), "totp": sec,
                          "last_step": -1, "created": 0}}, "sessions": {}}
store.save(st)
auth.FAIL_DELAY_S = 0
code = lambda off=0: auth.totp_at(sec, int(time.time() // auth.STEP) + off)
attacker = T(client=("198.51.100.7", 5000))
for _ in range(12):
    attacker.post('/api/auth/login', json={"username": "JONAS", "password": "guess guess guess", "totp": "000000"})
blocked = attacker.post('/api/auth/login', json={"username": "jonas", "password": "x", "totp": "1"}).status_code
owner = T(client=("192.0.2.10", 5000)).post('/api/auth/login',
            json={"username": "jonas", "password": "a long pass phrase 1", "totp": code()}).status_code
print(blocked, owner)
# decay: an old counter starts again
k = [k for k in store.fails if k.startswith("pair:")][0]
store.fails[k] = [12, 0, time.time() - auth.DECAY_S - 1]
store.failed(k)
print(store.fails[k][0])
# same work for known and unknown names: one scrypt run each
n = {"c": 0}
orig = hashlib.scrypt
def counting(*a, **kw):
    n["c"] += 1
    return orig(*a, **kw)
hashlib.scrypt = counting
store.fails.clear()
T(client=("192.0.2.20", 1)).post('/api/auth/login', json={"username": "jonas", "password": "wrong wrong", "totp": "000000"})
known = n["c"]; n["c"] = 0
T(client=("192.0.2.21", 1)).post('/api/auth/login', json={"username": "nobody", "password": "wrong wrong", "totp": "000000"})
print(known, n["c"])
"""
out = probe({"MODLAB_AUTH": "local"}, code)
check("login brake: the attacker's address is blocked", out[:1] == ["429"], out)
check("login brake: the owner signs in from another address despite 12 failures for the name", out[1:2] == ["200"], out)
check("login brake: counters decay after a quiet period", out[2:3] == ["1"], out)
check("login brake: unknown and known names cost one scrypt run each", out[3:5] == ["1", "1"], out)

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
