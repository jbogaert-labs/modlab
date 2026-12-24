"""Built-in login: one account with a password and a TOTP code (MFA), for installations without a login proxy.

Modes (environment variable MODLAB_AUTH):
- ``local`` (default): every page and API call needs a session. The first visit asks for a one-time setup code
  (written to the log and to data/auth/setup-code.txt), a user name, a password and a code from an authenticator app.
- ``off``: no login in ModLab itself, for installations that already sit behind a login proxy such as Authentik.
  ModLab cannot see whether a request passed the proxy, so this mode needs MODLAB_PROXY_SECRET: the proxy adds the
  header ``X-ModLab-Proxy-Secret: <secret>`` to every request and ModLab refuses requests without it (403). Without a
  secret every non-public request gets 503 with an explanation, unless MODLAB_AUTH_INSECURE=1 is set (for a port that
  nothing but the proxy can reach, and for tests).

Security choices:
- passwords: scrypt (stdlib hashlib), per-user salt, constant-time compare;
- the TOTP secret is stored encrypted (plugins/secretstore.py: MODLAB_SECRET_KEY or data/ai/secret.key);
- TOTP: RFC 6238 (SHA-1, 30 s, 6 digits), one step of clock drift either way, a code is accepted only once;
- sessions: 256-bit random token in an HttpOnly, SameSite=Lax cookie; only its SHA-256 is stored, so the session file
  cannot be replayed. A session ends after MODLAB_SESSION_HOURS (default 168) and earlier when it is not used for
  MODLAB_SESSION_IDLE_HOURS (default 48, 0 = no limit);
- the cookie is Secure when the browser or the proxy says that the page came over HTTPS, or with MODLAB_COOKIE_SECURE=1.
  A page that the browser opened over plain http never gets a Secure cookie: the browser would drop it, and signing in
  on the local network would fail without a message;
- brute force: every failure costs a short fixed delay, without holding up other requests; after 5 failed attempts for
  a user name from one client address that pair waits 1 minute, doubling up to 1 hour; a second limit per address (25
  failures) slows down guessing many names. An attempt counts from the moment it starts, so parallel attempts do not
  get extra tries. Counters go down by one every 3 minutes after the wait. A wrong password is never counted per name
  alone, so nobody who does not know the password can keep the owner locked out from another address. Unknown names
  cost the same work as known ones (no user-name probing by timing).
- the code from the app is the last step: wrong codes that come with the right password are also counted per account,
  from whatever address. After 10 the account waits 1 minute, doubling up to 1 hour; that count goes down by one
  every hour and starts again after a sign-in. While the account waits, a sign-in is answered like any other wrong
  attempt; only a request with the right password and a right code is told to wait. Changing the password has a
  counter of its own, so attempts to sign in never keep the owner from changing it. A new password ends both waits,
  and so does a new account after a reset.
- client address: behind a reverse proxy, MODLAB_TRUSTED_PROXIES (addresses or networks, comma-separated) says whose
  X-Forwarded-For header is believed. IPv6 clients count per /64, the smallest block one connection usually gets.
- recovery: ``python -m plugins.auth reset`` removes the account and prints a new setup code.

Paths that stay open without a session: the login page and its scripts/styles, /api/auth/status|login|setup*,
/.well-known/security.txt, and MODLAB_AUTH_PUBLIC (comma-separated paths; default /api/tele/live, which the in-game
FH6 menu reads from the game PC and which only carries live telemetry).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import struct
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse

from plugins import datafiles

COOKIE = "modlab_session"
MIN_PASSWORD = 12
STEP = 30
SEEN_S = 300               # how often the last use of a session is written to disk
MAX_FAILS = 5              # per user name + client address
MAX_FAILS_ADDR = 25        # per client address, over all names
MAX_FAILS_CODE = 10        # wrong codes that came with the right password: per account, from any address
FORGET_S = 180             # after the wait, one failure is forgotten every so many seconds
FORGET_CODE_S = 3600       # the same for the count of an account
FAIL_DELAY_S = 0.4         # fixed delay on every failed attempt
MAX_COOKIES = 8            # values of the session cookie that one request is checked for
PROXY_HEADER = b"x-modlab-proxy-secret"
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1, "maxmem": 64 * 1024 * 1024, "dklen": 32}
STATIC_EXT = (".js", ".css", ".png", ".svg", ".ico", ".woff", ".woff2", ".webmanifest")
OPEN_API = ("/api/auth/status", "/api/auth/login", "/api/auth/logout", "/api/auth/setup", "/api/auth/setup/begin")
OPEN_PAGES = ("/login.html", "/.well-known/security.txt", "/appearance.json", "/appearance/logo", "/appearance/background")

MSG = {
    "login": ("Niet aangemeld. Meld je eerst aan", "Not signed in. Sign in first"),
    "bad": ("Gebruikersnaam, wachtwoord of code klopt niet", "User name, password or code is wrong"),
    "wait": ("Te veel mislukte pogingen. Wacht {} seconden en probeer opnieuw",
             "Too many failed attempts. Wait {} seconds and try again"),
    "setup_code": ("Instelcode klopt niet. Je vindt hem in het log van ModLab en in data/auth/setup-code.txt",
                   "Setup code is wrong. You find it in ModLab's log and in data/auth/setup-code.txt"),
    "damaged": ("Het accountbestand data/auth/state.json is niet leesbaar. Zet het terug uit een back-up, of maak een "
                "nieuw account met: python -m plugins.auth reset",
                "The account file data/auth/state.json cannot be read. Restore it from a backup, or make a new account "
                "with: python -m plugins.auth reset"),
    "setup_done": ("Er bestaat al een account. Meld je aan", "An account already exists. Sign in"),
    "pw_short": ("Wachtwoord moet minstens {} tekens hebben", "Password must have at least {} characters"),
    "user_bad": ("Gebruikersnaam: 1 tot 64 letters, cijfers, punt, streepje of underscore",
                 "User name: 1 to 64 letters, digits, dot, dash or underscore"),
    "totp_bad": ("Code uit de authenticator-app klopt niet (controleer ook de klok van de server)",
                 "Code from the authenticator app is wrong (also check the server's clock)"),
    "proxy_secret": ("Geweigerd: dit verzoek kwam niet via de login-proxy (header X-ModLab-Proxy-Secret ontbreekt of "
                     "klopt niet)",
                     "Refused: this request did not come through the login proxy (header X-ModLab-Proxy-Secret "
                     "missing or wrong)"),
    "proxy_unset": ("ModLab staat in proxymodus (MODLAB_AUTH=off) zonder MODLAB_PROXY_SECRET. Stel een geheim in en laat "
                    "de proxy het meesturen als header X-ModLab-Proxy-Secret, of zet MODLAB_AUTH=local voor de "
                    "ingebouwde login",
                    "ModLab runs in proxy mode (MODLAB_AUTH=off) without MODLAB_PROXY_SECRET. Set a secret and let the "
                    "proxy send it as header X-ModLab-Proxy-Secret, or set MODLAB_AUTH=local for the built-in login"),
    "no_begin": ("Start het instellen opnieuw: de geheime sleutel voor de app ontbreekt",
                 "Start the setup again: the secret key for the app is missing"),
}


def mode():
    m = os.environ.get("MODLAB_AUTH", "local").strip().lower()
    return "off" if m in ("off", "0", "false", "no", "none", "proxy") else "local"


# ------------------------------------------------------------------ primitives
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, **SCRYPT)
    return "scrypt${n}${r}${p}${s}${h}".format(s=salt.hex(), h=dk.hex(), **SCRYPT)


DUMMY_HASH = None   # set below: one scrypt run for unknown names, like for a known name


def check_password(pw: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, want = stored.split("$")
        if kind != "scrypt":
            return False
        dk = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                            maxmem=SCRYPT["maxmem"], dklen=len(want) // 2)
        return hmac.compare_digest(dk.hex(), want)
    except (ValueError, TypeError):
        return False


DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def totp_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    mac = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return f"{(struct.unpack('>I', mac[off:off + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def totp_match(secret: str, code: str, now: float | None = None, after: int = -1):
    """Step number of the matching code (current step +/- 1), or None. Steps up to `after` are refused (replay)."""
    code = "".join(ch for ch in str(code or "") if ch in "0123456789")
    if len(code) != 6:
        return None
    cur = int((time.time() if now is None else now) // STEP)
    for st in (cur - 1, cur, cur + 1):
        if st > after and hmac.compare_digest(totp_at(secret, st), code):
            return st
    return None


def otpauth_uri(secret: str, user: str) -> str:
    label = urllib.parse.quote(f"ModLab:{user}")
    return f"otpauth://totp/{label}?secret={secret}&issuer=ModLab&algorithm=SHA1&digits=6&period={STEP}"


def qr_svg(text: str):
    try:
        import io
        import segno
    except ImportError:
        return None
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=5, border=2, dark="#000", light="#fff")
    return buf.getvalue().decode()


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ client address
def trusted_proxies(value: str | None = None):
    """Networks of MODLAB_TRUSTED_PROXIES (or FORWARDED_ALLOW_IPS, which the web server itself reads)."""
    if value is None:
        value = os.environ.get("MODLAB_TRUSTED_PROXIES", "").strip() or os.environ.get("FORWARDED_ALLOW_IPS", "")
    out = []
    for x in value.split(","):
        try:
            out.append(ipaddress.ip_network(x.strip(), strict=False))
        except ValueError:
            continue
    return out


def _address(value: str):
    """Address from a peer name or one X-Forwarded-For item ('192.0.2.1', '192.0.2.1:1234', '[2001:db8::1]:1234')."""
    v = str(value or "").strip()
    if v.startswith("["):
        v = v[1:].partition("]")[0]
    elif v.count(":") == 1:
        v = v.partition(":")[0]
    try:
        a = ipaddress.ip_address(v.partition("%")[0])
    except ValueError:
        return None
    return getattr(a, "ipv4_mapped", None) or a


def client_address(peer: str, forwarded: str, proxies) -> str:
    """Address to count failed attempts for. X-Forwarded-For is read from the right and only as far as trusted
    proxies wrote it; the first address that is not a trusted proxy is the client."""
    trusted = lambda a: any(a in n for n in proxies)  # noqa: E731
    a = _address(peer)
    if a is None:
        return str(peer or "?")
    if trusted(a):
        for item in reversed([x for x in (forwarded or "").split(",") if x.strip()]):
            b = _address(item)
            if b is None:
                break
            a = b
            if not trusted(b):
                break
    if a.version == 6:
        return str(ipaddress.ip_network((a, 64), strict=False))
    return str(a)


# ------------------------------------------------------------------ state on disk
class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir) / "auth"
        self.dir.mkdir(parents=True, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.file = self.dir / "state.json"
        self.code_file = self.dir / "setup-code.txt"
        self.lock = threading.RLock()
        self.hours = float(os.environ.get("MODLAB_SESSION_HOURS", "168") or 168)
        self.idle = float(os.environ.get("MODLAB_SESSION_IDLE_HOURS", "48") or 48)     # 0 = no limit
        self.fails: dict[str, list] = {}      # key -> [count, blocked_until, last failure]
        self.fail_lock = threading.Lock()     # only for the counters: never held while working or waiting
        self._cache = None

    def load(self) -> dict:
        """State from disk; cached on (mtime, size), because the gate reads it on every request."""
        try:
            stt = self.file.stat()
            key = (stt.st_ino, stt.st_mtime_ns, stt.st_size)
            if self._cache and self._cache[0] == key:
                return json.loads(self._cache[1])
            raw = self.file.read_text()
            if not isinstance(json.loads(raw), dict):
                raise ValueError("not an object")
            self._cache = (key, raw)
            return json.loads(raw)
        except FileNotFoundError:
            return {"users": {}, "sessions": {}}
        except (OSError, ValueError):
            return {"users": {}, "sessions": {}, "damaged": True}

    def save(self, st: dict):
        if st.get("damaged"):
            raise OSError(f"{self.file} cannot be read and is not overwritten")
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(st, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.file)

    def damaged(self) -> bool:
        """The file is there, but cannot be read: that is not the same as "no account yet"."""
        return bool(self.load().get("damaged"))

    def has_user(self) -> bool:
        st = self.load()
        return bool(st.get("users") or st.get("damaged"))

    def setup_code(self, create=True):
        """One-time code for the first account; printed to the log so only someone with access to the server has it."""
        with self.lock:
            if self.has_user():
                return None
            try:
                code = self.code_file.read_text().strip()
            except OSError:
                code = ""
            if not code and create:
                code = "-".join(secrets.token_hex(3) for _ in range(3))
                fd = os.open(self.code_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(code + "\n")
            return code or None

    # ---- sessions
    def new_session(self, user: str) -> str:
        token = secrets.token_urlsafe(32)
        with self.lock:
            st = self.load()
            now = time.time()
            st["sessions"] = {k: v for k, v in st.get("sessions", {}).items() if self._alive(v, now)}
            st["sessions"][_sha(token)] = {"user": user, "exp": now + self.hours * 3600, "at": now, "seen": now}
            self.save(st)
        return token

    def _alive(self, s: dict, now: float) -> bool:
        """Not expired and used recently. A session from before the idle limit has no "seen" yet: it starts now."""
        return s.get("exp", 0) > now and (self.idle <= 0 or now - s.get("seen", now) < self.idle * 3600)

    def session_user(self, token: str | None):
        if not token or len(token) > 200:
            return None
        st, now, key = self.load(), time.time(), _sha(token)
        s = st.get("sessions", {}).get(key)
        if not s or not self._alive(s, now) or s.get("user") not in st.get("users", {}):
            return None
        if now - s.get("seen", 0) >= SEEN_S:
            with self.lock:
                st = self.load()
                if key in st.get("sessions", {}):      # not signed out in the meantime
                    st["sessions"][key]["seen"] = now
                    try:
                        self.save(st)
                    except OSError:                    # disk full: signing in and working must go on
                        pass
        return s["user"]

    def signed_in(self, tokens):
        """User of the first value that is a live session."""
        for token in tokens:
            user = self.session_user(token)
            if user:
                return user
        return None

    def end_session(self, token: str | None):
        if not token:
            return
        with self.lock:
            st = self.load()
            if st.get("sessions", {}).pop(_sha(token), None) is not None:
                self.save(st)

    # ---- brute-force brake
    def attempt(self, *keys) -> int:
        """Start an attempt: seconds to wait when one of the keys is blocked, otherwise 0 and the attempt already
        counts as a failure. succeeded() takes that back."""
        now = time.time()
        with self.fail_lock:
            wait = max([int(self.fails[k][1] - now) + 1 for k in keys if k in self.fails and self.fails[k][1] > now]
                       or [0])
            if not wait:
                self._count(now, keys)
            return wait

    def _count(self, now, keys):
        for k in keys:
            n, until, last = self.fails.get(k) or [0, 0, 0]
            code = k.startswith("code:")
            n = max(0, n - int(max(0, now - max(until, last)) // (FORGET_CODE_S if code else FORGET_S))) + 1
            limit = MAX_FAILS_ADDR if k.startswith("ip:") else MAX_FAILS_CODE if code else MAX_FAILS
            wait = min(3600, 60 * 2 ** min(n - limit, 6)) if n >= limit else 0
            self.fails[k] = [n, now + wait, now]
        if len(self.fails) > 10000:       # many addresses: forget the oldest, but never a counter of an account
            old = sorted((k for k in self.fails if not k.startswith("code:")), key=lambda x: self.fails[x][-1])
            for k in old[:5000]:
                self.fails.pop(k, None)

    def succeeded(self, *keys):
        with self.fail_lock:
            for k in keys:
                self.fails.pop(k, None)


# ------------------------------------------------------------------ ASGI gate
def _cookies(scope, name=COOKIE):
    """Every value the request carries for the cookie, in its own order. A browser sends a name twice when it also
    has one for another path or for the domain above; the gate and the routes below then read the same list."""
    found = []
    for k, v in scope.get("headers") or []:
        if k == b"cookie":
            for part in v.decode("latin-1").split(";"):
                n, _, val = part.strip().partition("=")
                if n == name and val and val not in found:
                    found.append(val)
                    if len(found) == MAX_COOKIES:
                        return found
    return found


def _header(scope, name: bytes):
    for k, v in scope.get("headers") or []:
        if k == name:
            return v.decode("latin-1")
    return ""


def public_path(path: str, extra=()) -> bool:
    if path in OPEN_PAGES or path in OPEN_API or path in extra:
        return True
    return not path.startswith("/api/") and path.lower().endswith(STATIC_EXT)


class AuthGate:
    """Pure ASGI: streams, Range requests and WebSockets stay untouched for signed-in users."""

    def __init__(self, app, store: Store):
        self.app, self.store = app, store
        self.extra = tuple(p.strip() for p in os.environ.get("MODLAB_AUTH_PUBLIC", "/api/tele/live").split(",")
                           if p.strip())

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        path = scope.get("path") or "/"
        user = self.store.signed_in(_cookies(scope))
        if user:
            scope.setdefault("state", {})["user"] = user
            return await self.app(scope, receive, send)
        if public_path(path, self.extra):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        page = scope.get("method") in ("GET", "HEAD") and (path.endswith(".html") or "." not in path.rsplit("/", 1)[-1])
        if path.startswith("/api/") or not page:
            nl, en = MSG["login"]
            body = json.dumps({"detail": nl, "detail_en": en}).encode()
            return await _send(send, 401, body, [(b"content-type", b"application/json"),
                                                 (b"x-modlab-error", b"login")])
        nxt = path + ("?" + scope["query_string"].decode("latin-1") if scope.get("query_string") else "")
        loc = "/login.html?next=" + urllib.parse.quote(nxt, safe="")
        return await _send(send, 303, b"", [(b"location", loc.encode())])


async def _send(send, status, body, headers):
    await send({"type": "http.response.start", "status": status,
                "headers": headers + [(b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})


class ProxyGate:
    """Proxy mode (MODLAB_AUTH=off): only requests that carry the proxy's shared secret reach the app."""

    def __init__(self, app, secret: str, insecure: bool):
        self.app, self.secret, self.insecure = app, secret.encode(), insecure
        self.extra = tuple(p.strip() for p in os.environ.get("MODLAB_AUTH_PUBLIC", "/api/tele/live").split(",")
                           if p.strip())

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.app(scope, receive, send)
        if self.insecure:
            scope.setdefault("state", {})["proxy_ok"] = True
            return await self.app(scope, receive, send)
        if self.secret and hmac.compare_digest(_header(scope, PROXY_HEADER).encode("latin-1"), self.secret):
            scope.setdefault("state", {})["proxy_ok"] = True    # came through the proxy: like a signed-in user
            return await self.app(scope, receive, send)
        path = scope.get("path") or "/"
        if public_path(path, self.extra) and path not in OPEN_API:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        key = "proxy_secret" if self.secret else "proxy_unset"
        nl, en = MSG[key]
        body = json.dumps({"detail": nl, "detail_en": en}).encode()
        return await _send(send, 403 if self.secret else 503, body, [(b"content-type", b"application/json"),
                                                                     (b"x-modlab-error", b"proxy")])


# ------------------------------------------------------------------ API
def setup(app, data_dir: Path):
    """Routes + gate. Call before the security-header middleware is added, so a 401/303 also gets those headers."""
    on = mode() == "local"
    store = Store(data_dir)
    if on:
        app.add_middleware(AuthGate, store=store)
    else:
        secret = os.environ.get("MODLAB_PROXY_SECRET", "").strip()
        insecure = os.environ.get("MODLAB_AUTH_INSECURE", "") == "1"
        if not secret and not insecure:
            print("[modlab] " + MSG["proxy_unset"][1], file=sys.stderr, flush=True)
        app.add_middleware(ProxyGate, secret=secret, insecure=insecure)

    @app.get("/api/auth/status")
    def status(request: Request):
        if not on:
            return {"enabled": False}
        user = store.signed_in(_cookies(request.scope))
        return {"enabled": True, "setup_needed": not store.has_user(), "user": user}

    if not on:
        return store
    from plugins.secretstore import Box, sealed
    proxies = trusted_proxies()
    if "*" in (os.environ.get("MODLAB_TRUSTED_PROXIES", "") + os.environ.get("FORWARDED_ALLOW_IPS", "")):
        print("[modlab] MODLAB_TRUSTED_PROXIES=* lets every client choose its own address. Set the address of your "
              "reverse proxy instead.", file=sys.stderr, flush=True)
    hinted = []            # the hint about MODLAB_TRUSTED_PROXIES is written to the log once
    hashing = threading.BoundedSemaphore(2)      # scrypt needs 32 MB each: at most two at a time
    box = Box(data_dir)    # TOTP secret encrypted at rest (MODLAB_SECRET_KEY or data/ai/secret.key)

    def user_totp(u) -> str | None:
        return box.open(u.get("totp")) if u else None

    if store.damaged():
        print("[modlab] " + MSG["damaged"][1], file=sys.stderr, flush=True)
    elif not store.has_user():
        code = store.setup_code()
        print(f"[modlab] Login: no account yet. Setup code: {code}  (also in data/auth/setup-code.txt)",
              file=sys.stderr, flush=True)

    def answer(status_code, key, *args):
        nl, en = MSG[key]
        return JSONResponse({"detail": nl.format(*args), "detail_en": en.format(*args)}, status_code=status_code)

    def secure(request: Request) -> bool:
        page = request.headers.get("origin", "").lower()      # the address in the browser, also behind a proxy
        if page.startswith(("https://", "http://")):
            return page.startswith("https://")
        if os.environ.get("MODLAB_COOKIE_SECURE", "") == "1":
            return True
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https"

    def with_cookie(resp, request, token):
        resp.set_cookie(COOKIE, token, max_age=int(store.hours * 3600), httponly=True, samesite="lax",
                        secure=secure(request), path="/")
        return resp

    def verify(pw, stored) -> bool:
        with hashing:
            return check_password(str(pw or ""), stored)

    def refuse(status_code, key):
        """Answer to a failed attempt, after the fixed delay. Call it without holding store.lock."""
        time.sleep(FAIL_DELAY_S)
        return answer(status_code, key)

    def client(request: Request) -> str:
        peer = request.client.host if request.client else "?"
        fwd = ",".join(request.headers.getlist("x-forwarded-for"))
        addr = _address(peer)
        if fwd and not hinted and addr is not None and addr.is_private and not any(addr in n for n in proxies) \
                and str(addr) not in fwd:
            hinted.append(1)
            print("[modlab] Sign-in through a reverse proxy that is not in MODLAB_TRUSTED_PROXIES: all visitors share "
                  "one address for the login brake. Set MODLAB_TRUSTED_PROXIES to the address of the proxy.",
                  file=sys.stderr, flush=True)
        return "ip:" + client_address(peer, fwd, proxies)

    def pair_keys(user: str, request: Request):
        """Brake per (user name, address) and per address: failures from elsewhere never lock out the owner. The name
        goes in as a digest, so a counter is as small for a long name as for a short one."""
        ip = client(request)
        name = hashlib.sha256(user.lower().encode("utf-8", "replace")).hexdigest()[:32]
        return ("pair:" + name + "|" + ip, ip)

    def code_key(user: str, what: str = "login") -> str:
        """Counter of an account for wrong codes that came with the right password, whatever the address."""
        return f"code:{what}:" + hashlib.sha256(user.encode("utf-8", "replace")).hexdigest()[:32]

    def valid_user(u: str) -> bool:
        return 0 < len(u) <= 64 and all(ch.isalnum() or ch in "._-" for ch in u)

    def setup_code_ok(body) -> bool:
        given = str(body.get("code") or "").strip().lower().encode("utf-8", "replace")
        return hmac.compare_digest(given, (store.setup_code() or "\0").encode())

    @app.post("/api/auth/setup/begin")
    def setup_begin(body: dict, request: Request):
        """Step 1 of the first account: check the setup code, hand out a new TOTP secret for the app."""
        if store.has_user():
            return answer(503, "damaged") if store.damaged() else answer(409, "setup_done")
        keys = pair_keys("", request)
        wait = store.attempt(*keys)
        if wait:
            return answer(429, "wait", wait)
        if not setup_code_ok(body):
            return refuse(403, "setup_code")
        store.succeeded(*keys)
        user = str(body.get("username") or "admin").strip() or "admin"
        secret = new_totp_secret()
        with store.lock:
            st = store.load()
            st["pending_totp"] = {"secret": secret, "at": time.time()}
            store.save(st)
        uri = otpauth_uri(secret, user)
        return {"secret": secret, "uri": uri, "qr_svg": qr_svg(uri)}

    @app.post("/api/auth/setup")
    def setup(body: dict, request: Request):
        """Step 2: setup code + user name + password + a code from the app -> account, and signed in."""
        if store.has_user():
            return answer(503, "damaged") if store.damaged() else answer(409, "setup_done")
        user = str(body.get("username") or "").strip()
        pw = str(body.get("password") or "")
        if not valid_user(user):
            return answer(400, "user_bad")
        if len(pw) < MIN_PASSWORD:
            return answer(400, "pw_short", MIN_PASSWORD)
        keys = pair_keys("", request)
        wait = store.attempt(*keys)
        if wait:
            return answer(429, "wait", wait)
        if not setup_code_ok(body):
            return refuse(403, "setup_code")
        with hashing:
            hashed = hash_password(pw)
        with store.lock:
            st = store.load()
            if st.get("users"):
                return answer(409, "setup_done")
            pend = st.get("pending_totp") or {}
            if not pend.get("secret") or time.time() - pend.get("at", 0) > 3600:
                return answer(400, "no_begin")
            used = totp_match(pend["secret"], body.get("totp"))
            if used is not None:
                st.pop("pending_totp", None)
                st.setdefault("users", {})[user] = {"pw": hashed, "totp": box.seal(pend["secret"]),
                                                   "last_step": used, "created": time.time()}
                store.save(st)
                store.code_file.unlink(missing_ok=True)
        if used is None:
            return refuse(400, "totp_bad")
        store.succeeded(code_key(user), code_key(user, "password"), *keys)     # a new account starts without a count
        return with_cookie(JSONResponse({"ok": True, "user": user}), request, store.new_session(user))

    @app.post("/api/auth/login")
    def login(body: dict, request: Request):
        if store.damaged():
            return answer(503, "damaged")
        user = str(body.get("username") or "").strip()
        keys = pair_keys(user, request)
        wait = store.attempt(*keys)
        if wait:
            return answer(429, "wait", wait)
        u = store.load().get("users", {}).get(user)
        ok = verify(body.get("password"), u["pw"] if u else DUMMY_HASH) and bool(u)      # slow: outside the lock
        if ok:
            ok = False
            held = store.attempt(code_key(user))      # the password is right: the code also counts for the account
            with store.lock:
                st = store.load()
                now_u = st.get("users", {}).get(user)
                if now_u and now_u["pw"] == u["pw"]:      # not changed in the meantime
                    secret = user_totp(now_u)
                    step = totp_match(secret, body.get("totp"), after=now_u.get("last_step", -1)) if secret else None
                    if step is not None:
                        ok, now_u["last_step"] = True, step      # a code works once, also while the account waits
                        if not sealed(now_u.get("totp")):
                            now_u["totp"] = box.seal(secret)     # account from an older version: encrypt the secret
                        store.save(st)
                        if not held:
                            token = store.new_session(user)   # in the same step: a password change comes before or after
            if ok and held:      # password and code are right: this request, and no other, is told to wait
                store.succeeded(*keys)
                return answer(429, "wait", held)
        if not ok:
            return refuse(401, "bad")
        store.succeeded(code_key(user), *keys)
        return with_cookie(JSONResponse({"ok": True, "user": user}), request, token)

    @app.post("/api/auth/logout")
    def logout(request: Request):
        for token in _cookies(request.scope):
            store.end_session(token)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE, path="/")
        return resp

    @app.post("/api/auth/password")
    def change_password(body: dict, request: Request):
        """Signed in: new password, confirmed with the current password and a fresh code from the app."""
        user = store.signed_in(_cookies(request.scope))
        if not user:
            return answer(401, "login")
        keys = pair_keys(user, request)
        new = str(body.get("new") or "")
        if len(new) < MIN_PASSWORD:
            return answer(400, "pw_short", MIN_PASSWORD)
        wait = store.attempt(*keys)
        if wait:
            return answer(429, "wait", wait)
        stored = (store.load().get("users", {}).get(user) or {}).get("pw") or DUMMY_HASH
        ok = verify(body.get("current"), stored)
        if ok:
            ok = False
            held = store.attempt(code_key(user, "password"))     # its own counter: see the notes at the top
            if not held:
                with hashing:
                    hashed = hash_password(new)
            with store.lock:
                st = store.load()
                u = st.get("users", {}).get(user)
                if u and u["pw"] == stored:
                    secret = user_totp(u)
                    step = totp_match(secret, body.get("totp"), after=u.get("last_step", -1)) if secret else None
                    if step is not None:
                        ok, u["last_step"] = True, step
                        if not held:
                            u["pw"] = hashed
                            st["sessions"] = {}     # sign out everywhere else
                        store.save(st)
            if ok and held:
                store.succeeded(*keys)
                return answer(429, "wait", held)
        if not ok:
            return refuse(401, "bad")
        store.succeeded(code_key(user), code_key(user, "password"), *keys)     # a new password ends both waits
        return with_cookie(JSONResponse({"ok": True}), request, store.new_session(user))

    return store


def main(argv):
    """python -m plugins.auth reset  -> remove the account and all sessions, print a new setup code."""
    if argv[1:2] != ["reset"]:
        print(main.__doc__)
        return 2
    data = Path(os.environ.get("MODLAB_DATA", "/data"))
    datafiles.drop_root(data)
    store = Store(data)
    with store.lock:
        if store.damaged():
            aside = store.file.with_name(f"state-damaged-{time.strftime('%Y%m%d-%H%M%S')}.json")
            os.replace(store.file, aside)
            print(f"The unreadable account file is kept as {aside}")
        store.save({"users": {}, "sessions": {}})
        store.code_file.unlink(missing_ok=True)
    print(f"Account removed. Open ModLab and use this setup code: {store.setup_code()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
