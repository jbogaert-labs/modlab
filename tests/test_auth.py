"""Built-in login with MFA (MODLAB_AUTH=local): gate, first-account setup, sign-in, brute-force brake, sessions,
password change, recovery and MODLAB_AUTH=off.

    python tests/test_auth.py
"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_auth_"))
DATA = TMP / "data"
os.environ["MODLAB_DATA"] = str(DATA)
os.environ["MODLAB_TOOL"] = str(ROOT / "vendor" / "fh6synth")
os.environ["MODLAB_AUTH"] = "local"
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402
from plugins import auth  # noqa: E402

fails = []


def check(cond, msg):
    print(("ok  " if cond else "FOUT ") + msg)
    if not cond:
        fails.append(msg)


def code_at(secret, offset=0):
    return auth.totp_at(secret, int(time.time() // auth.STEP) + offset)


# ---------------------------------------------------------------- primitives
check(auth.totp_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30) == "287082", "TOTP matches the RFC 6238 test vector")
h = auth.hash_password("correct horse battery")
check(h.startswith("scrypt$") and auth.check_password("correct horse battery", h)
      and not auth.check_password("correct horse batterY", h), "scrypt hash: right password yes, wrong no")
check(auth.hash_password("same") != auth.hash_password("same"), "scrypt hash: salted (two hashes differ)")
sec = auth.new_totp_secret()
st = auth.totp_match(sec, code_at(sec))
check(st is not None and auth.totp_match(sec, code_at(sec), after=st) is None, "TOTP: a used code is refused (replay)")
check(auth.totp_match(sec, code_at(sec, 3)) is None, "TOTP: a code from 90 s away is refused")

# ---------------------------------------------------------------- gate without a session
c = TestClient(modlab.app, follow_redirects=False)
r = c.get("/")
check(r.status_code == 303 and r.headers["location"] == "/login.html?next=%2F", f"page: redirect to login ({r.status_code})")
r = c.get("/fh6.html?tab=a&b=1")
check(r.headers.get("location") == "/login.html?next=%2Ffh6.html%3Ftab%3Da%26b%3D1", "page: next keeps path and query")
for m, url in (("get", "/api/jobs"), ("get", "/api/version"), ("post", "/api/gta/cars/install"), ("get", "/api/crashlog")):
    r = getattr(c, m)(url)
    check(r.status_code == 401 and r.headers.get("x-modlab-error") == "login" and r.json().get("detail_en"),
          f"API {m.upper()} {url}: 401 with a readable message")
check(c.get("/login.html").status_code == 200, "login page open")
check(c.get("/i18n.js").status_code == 200 and c.get("/i18n-en.js").status_code == 200, "scripts of the login page open")
check(c.get("/api/tele/live").status_code != 401, "in-game FH6 menu telemetry stays open (MODLAB_AUTH_PUBLIC default)")
check(c.get("/api/auth/status").json() == {"enabled": True, "setup_needed": True, "user": None}, "status: setup needed")
r = c.get("/api/../api/jobs")
check(r.status_code in (401, 404), f"path tricks do not slip past the gate ({r.status_code})")
r = c.get("/data/auth/state.json")
check(r.status_code in (303, 401, 404) and "pw" not in r.text, "auth state file is not served")

# ---------------------------------------------------------------- first account
cf = DATA / "auth" / "setup-code.txt"
code = cf.read_text().strip()
check(len(code) >= 14 and stat.S_IMODE(cf.stat().st_mode) == 0o600, "setup code written, readable only by the owner")
check(stat.S_IMODE((DATA / "auth").stat().st_mode) == 0o700, "auth folder readable only by the owner")
r = c.post("/api/auth/setup/begin", json={"code": "nope"})
check(r.status_code == 403, f"setup: wrong setup code refused ({r.status_code})")
modlab.C.auth.fails.clear()
r = c.post("/api/auth/setup", json={"code": code, "username": "alex", "password": "x" * 20, "totp": "000000"})
check(r.status_code == 400, "setup: no account without step 1 (secret for the app)")
r = c.post("/api/auth/setup/begin", json={"code": code.upper(), "username": "alex"})
j = r.json()
secret = j.get("secret", "")
check(r.status_code == 200 and len(secret) >= 32 and j["uri"].startswith("otpauth://totp/ModLab%3Aalex?secret=")
      and "<svg" in (j.get("qr_svg") or ""),
      "setup step 1: secret, otpauth URI and QR code")
check(c.post("/api/auth/setup", json={"code": code, "username": "alex", "password": "short", "totp": code_at(secret)}
             ).status_code == 400, "setup: password under 12 characters refused")
check(c.post("/api/auth/setup", json={"code": code, "username": "jo nas<", "password": "x" * 20,
                                      "totp": code_at(secret)}).status_code == 400, "setup: odd user name refused")
check(c.post("/api/auth/setup", json={"code": code, "username": "alex", "password": "x" * 20, "totp": "123456"}
             ).status_code == 400, "setup: wrong app code refused")
modlab.C.auth.fails.clear()
PW = "a long pass phrase 1"
r = c.post("/api/auth/setup", json={"code": code, "username": "alex", "password": PW, "totp": code_at(secret)})
sc = r.headers.get("set-cookie", "")
check(r.status_code == 200 and "modlab_session=" in sc and "HttpOnly" in sc and "samesite=lax" in sc.lower()
      and "Secure" not in sc, f"setup: account made, signed in, HttpOnly + SameSite=Lax cookie ({r.status_code})")
check(not cf.exists(), "setup code removed after use")
check(c.get("/api/jobs").status_code == 200 and c.get("/").status_code == 200, "signed in: API and pages work")
check(c.get("/api/auth/status").json()["user"] == "alex", "status: shows the user")
statef = DATA / "auth" / "state.json"
raw = statef.read_text()
token = c.cookies.get("modlab_session")
check(token and token not in raw and PW not in raw and stat.S_IMODE(statef.stat().st_mode) == 0o600,
      "state file: no session token or password in plain text, owner-only")
c2 = TestClient(modlab.app, follow_redirects=False)
check(c2.post("/api/auth/setup/begin", json={"code": code}).status_code == 409, "setup: closed once an account exists")

# ---------------------------------------------------------------- sign out / sign in
check(c.post("/api/auth/logout").status_code == 200 and c.get("/api/jobs").status_code == 401, "logout ends the session")
check(TestClient(modlab.app).get("/api/jobs", cookies={"modlab_session": token}).status_code == 401,
      "old session token no longer works after logout")
r = c.post("/api/auth/login", json={"username": "alex", "password": PW, "totp": code_at(secret)})
check(r.status_code == 401, "login: the code already used for the setup is refused (replay)")
r = c.post("/api/auth/login", json={"username": "alex", "password": "wrong password!!", "totp": code_at(secret, 1)})
check(r.status_code == 401 and "klopt niet" in r.json()["detail"], "login: wrong password refused, generic message")
r = c.post("/api/auth/login", json={"username": "nobody", "password": PW, "totp": code_at(secret, 1)})
check(r.status_code == 401 and r.json()["detail"] == auth.MSG["bad"][0], "login: unknown user gets the same message")
modlab.C.auth.fails.clear()
fresh = code_at(secret, 1)    # one code for both requests: a step change in between must not make it 'fresh' again
r = c.post("/api/auth/login", json={"username": "alex", "password": PW, "totp": fresh})
check(r.status_code == 200 and c.get("/api/jobs").status_code == 200, "login: password + fresh code works")
r = TestClient(modlab.app, base_url="http://testserver").post(
    "/api/auth/login", headers={"X-Forwarded-Proto": "https"},
    json={"username": "alex", "password": PW, "totp": fresh})
check(r.status_code == 401, "login: the same code cannot be used twice")

# ---------------------------------------------------------------- brute-force brake
modlab.C.auth.fails.clear()
b = TestClient(modlab.app)
for _ in range(5):
    b.post("/api/auth/login", json={"username": "alex", "password": "guess guess guess", "totp": "000000"})
r = b.post("/api/auth/login", json={"username": "alex", "password": PW, "totp": code_at(secret, -1)})
check(r.status_code == 429 and "seconden" in r.json()["detail"], f"after 5 failures: blocked, even with the right data ({r.status_code})")
modlab.C.auth.fails.clear()

# ---------------------------------------------------------------- Secure cookie behind an HTTPS proxy
time.sleep(max(0.0, auth.STEP - time.time() % auth.STEP) + 0.2)      # next 30 s step: a fresh, unused code
s = TestClient(modlab.app)
r = s.post("/api/auth/login", headers={"X-Forwarded-Proto": "https"},
           json={"username": "alex", "password": PW, "totp": code_at(secret, 1)})
check(r.status_code == 200 and "Secure" in r.headers.get("set-cookie", ""), "behind HTTPS (X-Forwarded-Proto): cookie is Secure")

# the browser's own address decides, so signing in over plain http keeps working with MODLAB_COOKIE_SECURE=1
os.environ["MODLAB_COOKIE_SECURE"] = "1"
for origin, want in (("http://192.0.2.7:8000", False), ("https://modlab.example", True), (None, True)):
    statej = json.loads(statef.read_text())
    statej["users"]["alex"]["last_step"] = -1
    statef.write_text(json.dumps(statej))
    host = (origin or "http://testserver").split("//")[1]
    r = TestClient(modlab.app).post("/api/auth/login", headers={"Host": host, **({"Origin": origin} if origin else {})},
                                    json={"username": "alex", "password": PW, "totp": code_at(secret)})
    check(r.status_code == 200 and ("Secure" in r.headers.get("set-cookie", "")) == want,
          f"MODLAB_COOKIE_SECURE=1, page at {origin}: Secure={want} ({r.status_code})")
del os.environ["MODLAB_COOKIE_SECURE"]

# ---------------------------------------------------------------- session ends when it is not used
sess = lambda f: [f(v) for v in statej["sessions"].values()]  # noqa: E731
statej = json.loads(statef.read_text())
sess(lambda v: v.update(seen=time.time() - 47 * 3600))
statef.write_text(json.dumps(statej))
check(c.get("/api/jobs").status_code == 200, "session used 47 hours ago still works")
seen = json.loads(statef.read_text())["sessions"][auth._sha(c.cookies.get("modlab_session"))]["seen"]
check(time.time() - seen < 60, "use of a session is written down")
raw = statef.read_text()
c.get("/api/jobs")
check(statef.read_text() == raw, "not on every request")
statej = json.loads(raw)
sess(lambda v: v.update(seen=time.time() - 49 * 3600))
statef.write_text(json.dumps(statej))
check(c.get("/api/jobs").status_code == 401, "session not used for 48 hours: sign in again")
modlab.C.auth.idle = 0
check(c.get("/api/jobs").status_code == 200, "MODLAB_SESSION_IDLE_HOURS=0: no limit")
modlab.C.auth.idle = 48
statej = json.loads(statef.read_text())
sess(lambda v: v.pop("seen", None))
statef.write_text(json.dumps(statej))
check(c.get("/api/jobs").status_code == 200, "session from before this limit keeps working after an update")

# ---------------------------------------------------------------- password change
r = c.post("/api/auth/password", json={"current": "wrong wrong wrong", "new": "another long phrase", "totp": code_at(secret, 1)})
check(r.status_code == 401, "password change: needs the current password")
modlab.C.auth.fails.clear()
time.sleep(max(0.0, auth.STEP - time.time() % auth.STEP) + 0.2)
r = c.post("/api/auth/password", json={"current": PW, "new": "another long phrase", "totp": code_at(secret, 1)})
check(r.status_code == 200 and c.get("/api/jobs").status_code == 200, "password change: works, this browser stays signed in")
check(TestClient(modlab.app).get("/api/jobs", cookies={"modlab_session": s.cookies.get("modlab_session")}).status_code == 401,
      "password change: other sessions are signed out")

# ---------------------------------------------------------------- recovery and MODLAB_AUTH=off
out = subprocess.run([sys.executable, "-m", "plugins.auth", "reset"], cwd=ROOT, capture_output=True, text=True,
                     env={**os.environ, "MODLAB_DATA": str(DATA)}, timeout=60)
newcode = cf.read_text().strip() if cf.exists() else ""
check(out.returncode == 0 and newcode and newcode in out.stdout and not json.loads(statef.read_text())["users"],
      "reset: account removed, new setup code printed")
check(c.get("/api/jobs").status_code == 401, "reset: existing sessions no longer work")
if os.geteuid() == 0:   # `docker compose exec` is root, ModLab is not
    D3 = TMP / "asroot"
    (D3 / "auth").mkdir(parents=True)
    (D3 / "auth" / "state.json").write_text('{"users": {"x": {}}, "sessions": {}}')     # left behind by an older reset
    for d in (TMP, D3):
        os.chmod(d, 0o755)
    os.chown(D3, 10001, 10001)
    out = subprocess.run([sys.executable, "-m", "plugins.auth", "reset"], cwd=ROOT, capture_output=True, text=True,
                         env={**os.environ, "MODLAB_DATA": str(D3), "PYTHONDONTWRITEBYTECODE": "1"}, timeout=60)
    owners = {f.name: f.stat().st_uid for f in [D3 / "auth", *(D3 / "auth").iterdir()]}
    check(out.returncode == 0 and set(owners.values()) == {10001} and "setup-code.txt" in owners,
          f"reset as root: the files stay readable for ModLab ({owners} {out.stderr[-200:]})")
else:
    print("SKIPPED reset as root (not root)")
entry = (ROOT / "docker-entrypoint.sh").read_text()
check('find "$DATA/auth"' in entry and "-user 0" in entry, "container start: repairs login files owned by root")

# ---------------------------------------------------------------- an account file that cannot be read
D2 = TMP / "damaged"
store = auth.Store(D2)
check(not store.has_user() and not store.damaged(), "no account file yet: not damaged")
for raw in ("", '{"users": {"jo', "[]"):
    store.file.write_text(raw)
    s2 = auth.Store(D2)
    check(s2.damaged() and s2.has_user() and s2.setup_code() is None, f"unreadable account file {raw!r}: no new account")
    check(s2.session_user("x" * 20) is None, f"unreadable account file {raw!r}: nobody is signed in")
    try:
        s2.save({**s2.load(), "users": {}})
        kept = False
    except OSError:
        kept = store.file.read_text() == raw
    check(kept, f"unreadable account file {raw!r}: not overwritten")
state = DATA / "auth" / "state.json"
good = state.read_text()
state.write_text(good[:20])
r = c.post("/api/auth/login", json={"username": "x", "password": "y", "totp": "1"})
check(r.status_code == 503 and "backup" in r.json()["detail_en"], f"sign-in explains the damage ({r.status_code})")
r = c.post("/api/auth/setup/begin", json={"code": "x", "username": "x"})
check(r.status_code == 503 and c.get("/api/auth/status").json()["setup_needed"] is False, "setup is not offered")
state.write_text(good)
check(c.post("/api/auth/login", json={"username": "x", "password": "y", "totp": "1"}).status_code != 503,
      "file put back: works again without a restart")
out = subprocess.run([sys.executable, "-m", "plugins.auth", "reset"], cwd=ROOT, capture_output=True, text=True,
                     env={**os.environ, "MODLAB_DATA": str(D2)})
check(out.returncode == 0 and "setup code" in out.stdout and not auth.Store(D2).damaged()
      and len(list((D2 / "auth").glob("state-damaged-*.json"))) == 1, "reset: keeps the damaged file aside")
check(stat.S_IMODE(store.file.stat().st_mode) == 0o600, "account file: only for the owner")

probe = """
import sys; sys.path.insert(0, %r)
from fastapi.testclient import TestClient
import app
c = TestClient(app.app, follow_redirects=False)
print(c.get('/').status_code, c.get('/api/jobs').status_code, c.get('/api/auth/status').json())
""" % str(ROOT)
out = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, capture_output=True, text=True, timeout=300,
                     env={**os.environ, "MODLAB_AUTH": "off", "MODLAB_AUTH_INSECURE": "1",
                          "MODLAB_DATA": str(TMP / "data_off")})
check(out.stdout.strip().endswith("200 200 {'enabled': False}"), f"MODLAB_AUTH=off: no login ({out.stdout.strip()[-60:]})")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
