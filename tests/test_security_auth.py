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
      T(client=('127.0.0.1', 1)).get('/api/tele/live').status_code, c.get('/api/tele/live').status_code)
""")
check("proxy mode without MODLAB_PROXY_SECRET: API refused with 503", out[:2] == ["503", "503"], out)
check("proxy mode without secret: static files and the in-game telemetry stay open", out[2:4] == ["200", "200"], out)
check("proxy mode without secret: no telemetry for an unknown address", out[4:] == ["403"], out)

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
st = {"users": {"alex": {"pw": auth.hash_password("a long pass phrase 1"), "totp": sec,
                          "last_step": -1, "created": 0}}, "sessions": {}}
store.save(st)
auth.FAIL_DELAY_S = 0
code = lambda off=0: auth.totp_at(sec, int(time.time() // auth.STEP) + off)
attacker = T(client=("198.51.100.7", 5000))
for _ in range(12):
    attacker.post('/api/auth/login', json={"username": "ALEX", "password": "guess guess guess", "totp": "000000"})
blocked = attacker.post('/api/auth/login', json={"username": "alex", "password": "x", "totp": "1"}).status_code
owner = T(client=("192.0.2.10", 5000)).post('/api/auth/login',
            json={"username": "alex", "password": "a long pass phrase 1", "totp": code()}).status_code
print(blocked, owner)
# the counter goes down by one every FORGET_S after the wait, not during it
k, now = "pair:x|ip:192.0.2.77", time.time()
store.fails[k] = [6, now - 2 * auth.FORGET_S - 1, now - 2 * auth.FORGET_S - 121]
store.attempt(k)
first = store.fails[k][0]
store.fails[k] = [6, now - 1, now - 3600]
store.attempt(k)
print(first, store.fails[k][0])
# same work for known and unknown names: one scrypt run each
n = {"c": 0}
orig = hashlib.scrypt
def counting(*a, **kw):
    n["c"] += 1
    return orig(*a, **kw)
hashlib.scrypt = counting
store.fails.clear()
T(client=("192.0.2.20", 1)).post('/api/auth/login', json={"username": "alex", "password": "wrong wrong", "totp": "000000"})
known = n["c"]; n["c"] = 0
T(client=("192.0.2.21", 1)).post('/api/auth/login', json={"username": "nobody", "password": "wrong wrong", "totp": "000000"})
print(known, n["c"])
"""
out = probe({"MODLAB_AUTH": "local"}, code)
check("login brake: the attacker's address is blocked", out[:1] == ["429"], out)
check("login brake: the owner signs in from another address despite 12 failures for the name", out[1:2] == ["200"], out)
check("login brake: counters decay after a quiet period", out[2:4] == ["5", "7"], out)
check("login brake: unknown and known names cost one scrypt run each", out[4:6] == ["1", "1"], out)

# parallel attempts, waiting outside the store, and the address behind a proxy
code = """
import time, threading
from concurrent.futures import ThreadPoolExecutor
from plugins import auth
store = app.C.auth
store.save({"users": {"alex": {"pw": auth.hash_password("a long pass phrase 1"), "totp": auth.new_totp_secret(),
                                "last_step": -1, "created": 0}}, "sessions": {}})
auth.FAIL_DELAY_S = 0
def login(ip, xff=None, user="alex"):
    return T(client=(ip, 5000)).post('/api/auth/login', json={"username": user, "password": "guess guess", "totp": "000000"},
                                     headers={"X-Forwarded-For": xff} if xff else {}).status_code
with ThreadPoolExecutor(12) as ex:
    got = list(ex.map(lambda _: login("198.51.100.7"), range(12)))
print(got.count(401), got.count(429))
# the fixed delay does not hold the store: another request goes on while failures wait
auth.FAIL_DELAY_S = 3
ts = [threading.Thread(target=login, args=("198.51.100.%d" % i,)) for i in (20, 21, 22)]
[t.start() for t in ts]
time.sleep(1.5)
t0 = time.time()
with store.lock:
    print(time.time() - t0 < 0.5)
[t.join() for t in ts]
auth.FAIL_DELAY_S = 0
# trusted proxy 192.0.2.1: the last address it added counts, whatever the visitor put in front of it
store.fails.clear()
got = [login("192.0.2.1", "203.0.113.%d, 198.51.100.50" % i) for i in range(6)]
print(got[-1], login("192.0.2.1", "198.51.100.51"))
# the header of anybody else is ignored
store.fails.clear()
print([login("198.51.100.60", "203.0.113.%d" % i) for i in range(6)][-1])
# failures with the setup code or for one name never count for all addresses together
print(all("|ip:" in k or k.startswith("ip:") for k in store.fails))
P = auth.trusted_proxies("192.0.2.1, 203.0.113.0/28,bad")
A = auth.client_address
print(A("203.0.113.1", "198.51.100.1, 203.0.113.2", P), A("::ffff:192.0.2.1", "[2001:db8:1:2:3::4]:443", P),
      A("192.0.2.1", "198.51.100.1:99", P), A("192.0.2.1", "junk", P), A("192.0.2.1", "", P), A("198.51.100.9", "1.1.1.1", P))
"""
out = probe({"MODLAB_AUTH": "local", "MODLAB_TRUSTED_PROXIES": "192.0.2.1"}, code)
check("login brake: 12 attempts at the same time get 5 tries", out[:2] == ["5", "7"], out)
check("login brake: the fixed delay does not hold up other requests", out[2:3] == ["True"], out)
check("login brake: behind a trusted proxy every visitor has an own counter", out[3:5] == ["429", "401"], out)
check("login brake: X-Forwarded-For of an unknown sender is ignored", out[5:6] == ["429"], out)
check("login brake: no counter without an address", out[6:7] == ["True"], out)
check("client address: proxies, networks, IPv6 per /64, ports and bad values",
      out[7:] == ["198.51.100.1", "2001:db8:1:2::/64", "198.51.100.1", "192.0.2.1", "192.0.2.1", "198.51.100.9"], out)

# ------------------------------------------------------------------ the session cookie, sent more than once
ACCOUNT = """
import threading, time
from plugins import auth
store = app.C.auth
sec, PW = auth.new_totp_secret(), "a long pass phrase 1"
store.save({"users": {"alex": {"pw": auth.hash_password(PW), "totp": sec, "last_step": -1, "created": 0}}, "sessions": {}})
auth.FAIL_DELAY_S = 0
now = lambda off=0: auth.totp_at(sec, int(time.time() // auth.STEP) + off)
"""
code = ACCOUNT + """
sent = lambda *values: {"Cookie": "; ".join("modlab_session=" + v for v in values)}
c, tok = T(), store.new_session("alex")
for values in ((tok,), ("other", tok), (tok, "other")):
    h = sent(*values)
    print(c.get('/api/jobs', headers=h).status_code, c.get('/api/auth/status', headers=h).json()["user"],
          c.post('/api/auth/password', headers=h, json={"current": "x", "new": "short"}).status_code)
for place in (0, 1):
    values = ["other"]
    values.insert(place, tok)
    print(c.post('/api/auth/logout', headers=sent(*values)).status_code, c.get('/api/jobs', headers=sent(tok)).status_code)
    tok = store.new_session("alex")
h = sent(*["other%d" % i for i in range(auth.MAX_COOKIES)], tok)
print(c.get('/api/jobs', headers=h).status_code, c.get('/api/auth/status', headers=h).json()["user"])
"""
out = probe({"MODLAB_AUTH": "local"}, code)
check("session cookie sent twice: pages, status and password change see the same session",
      out[:9] == ["200", "alex", "400"] * 3, out)
check("session cookie sent twice: signing out ends the session", out[9:13] == ["200", "401"] * 2, out)
check("session cookie: a request is checked for a few values only, the same for every route",
      out[13:] == ["401", "None"], out)

# ------------------------------------------------------------------ the counters of the login brake stay small
code = ACCOUNT + """
visitor = T(client=("198.51.100.7", 5000))
long = [visitor.post('/api/auth/login', json={"username": "%d" % i + "a" * 50000, "password": "x", "totp": "1"}).status_code
        for i in range(3)]
print(long, len(store.fails), max(len(k) for k in store.fails) < 100)
for name in ("Alex", "ALEX", "alex"):
    visitor.post('/api/auth/login', json={"username": name, "password": "wrong wrong", "totp": "000000"})
print(sorted(v[0] for v in store.fails.values()))
"""
out = probe({"MODLAB_AUTH": "local"}, code)
check("login brake: a counter is as small for a very long name as for a short one",
      "".join(out[:5]) == "[401,401,401]4True", out)
check("login brake: one counter for a name in capitals and in small letters", "".join(out[5:]) == "[1,1,1,3,6]", out)

# ------------------------------------------------------------------ signing in while the password is changed
code = ACCOUNT + """
real, reached, changed, got = store.new_session, threading.Event(), threading.Event(), []
def new_session(user):
    if not reached.is_set():      # the sign-in below has been accepted: give the password change time to go first
        reached.set()
        changed.wait(3)
    return real(user)
store.new_session = new_session
owner = {"Cookie": "modlab_session=" + real("alex")}
def change():
    reached.wait(60)
    got.append(T().post('/api/auth/password', headers=owner,
                        json={"current": PW, "new": "another long phrase", "totp": now(1)}).status_code)
    changed.set()
t = threading.Thread(target=change)
t.start()
other = T()
r = other.post('/api/auth/login', json={"username": "alex", "password": PW, "totp": now()})
t.join()
print(r.status_code, got[0], other.get('/api/jobs').status_code)
"""
out = probe({"MODLAB_AUTH": "local"}, code)
check("password change: a sign-in with the old password at the same moment is signed out too",
      out == ["200", "200", "401"], out)

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
