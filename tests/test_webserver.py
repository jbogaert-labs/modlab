"""The web server as Docker starts it (the CMD in the Dockerfile): sizes of requests, error answers, parts of files and
stopping. Run: python tests/test_webserver.py"""
import http.client
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="modlab_webserver_"))
MB = 1 << 20
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra != "" else ""), flush=True)
    if not ok:
        fails.append(name)


def start(name, **env):
    """The command of the Dockerfile on a free port of this machine."""
    cmd = json.loads(re.search(r"^CMD (\[.*\])$", (ROOT / "Dockerfile").read_text(), re.M)[1])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cmd[cmd.index("--host") + 1], cmd[cmd.index("--port") + 1] = "127.0.0.1", str(port)
    clean = {k: v for k, v in os.environ.items() if not k.startswith("MODLAB_")}
    log = (TMP / f"{name}.log").open("wb")
    p = subprocess.Popen([sys.executable, "-m", *cmd], cwd=ROOT, stdout=log, stderr=log,
                         env={**clean, "MODLAB_DATA": str(TMP / name), "MODLAB_TELEMETRY_PORT": "0", **env})
    for _ in range(120):
        try:
            if call(port, "GET", "/api/auth/status")[0] == 200:
                return p, port
        except OSError:
            time.sleep(0.5)
    raise SystemExit("server did not start: " + (TMP / f"{name}.log").read_text()[-2000:])


def call(port, method, path, body=None, headers=None, chunked=False):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        try:
            c.request(method, path, body, headers or {}, encode_chunked=chunked)
        except (BrokenPipeError, ConnectionResetError):
            pass                     # the server answered before everything was sent
        r = c.getresponse()
        return r.status, r.headers, r.read()
    finally:
        c.close()


def chunks(size):
    for _ in range(size // 65536):
        yield b" " * 65536


JSON, CHUNKED = {"content-type": "application/json"}, {"content-type": "application/json", "transfer-encoding": "chunked"}
procs = []
try:
    # ---- with the built-in login, nobody signed in
    p, port = start("local", MODLAB_AUTH="local")
    procs.append(p)
    for path in ("/api/auth/login", "/api/auth/setup", "/api/auth/setup/begin", "/api/auth/logout"):
        s, h, b = call(port, "POST", path, b" " * (128 << 10), JSON)
        check(f"{path}: 128 kB is refused", s == 413 and {"detail", "detail_en"} <= set(json.loads(b)), (s, b[:200]))
    s, h, b = call(port, "POST", "/api/auth/login", chunks(4 * MB), CHUNKED, chunked=True)
    check("sign-in without a length: refused as well", s == 413, (s, b[:200]))
    s, h, b = call(port, "POST", "/api/auth/login", b"--x\r\n" + b" " * (128 << 10),
                   {"content-type": "multipart/form-data; boundary=x"})
    check("sign-in with a form: refused as well", s == 413, (s, b[:200]))
    s, h, b = call(port, "POST", "/api/auth/login", json.dumps({"username": "a", "password": "b", "totp": "1"}), JSON)
    check("a normal sign-in is still answered", s in (401, 403), (s, b[:200]))
    check("the server does not tell its name", "server" not in h, h.get("server"))

    # ---- without a login (behind a proxy)
    p, port = start("off", MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1")
    procs.append(p)
    s, h, b = call(port, "PUT", "/api/workbench/session", json.dumps({"data": {"a": "x" * 2 * MB}}), JSON)
    check("a work session of 2 MB is saved", s == 200, (s, b[:200]))
    s, h, b = call(port, "PUT", "/api/workbench/session", chunks(40 * MB), CHUNKED, chunked=True)
    check("40 MB of JSON is refused", s == 413, (s, b[:200]))
    form = b'--x\r\ncontent-disposition: form-data; name="file"; filename="a.wav"\r\n\r\n' + b"0" * (40 * MB) + b"\r\n--x--\r\n"
    s, h, b = call(port, "POST", "/api/uploads", form, {"content-type": "multipart/form-data; boundary=x"})
    check("an upload of 40 MB still works", s == 200, (s, b[:200]))
    check("data is not kept by a browser or proxy", "no-store" in h.get("cache-control", ""), h.get("cache-control"))

    s, h, b = call(port, "GET", "/nothing-here", headers={"accept": "text/html"})
    check("a page that does not exist: a readable page", s == 404 and b"/i18n.js" in b and "text/html" in h["content-type"], (s, b[:200]))
    for path, accept in (("/nothing.js", "*/*"), ("/api/nothing", "text/html")):
        s, h, b = call(port, "GET", path, headers={"accept": accept})
        check(f"{path}: a short answer", s == 404 and json.loads(b)["detail"] == "Not Found", (s, b[:200]))

    job = TMP / "off" / "jobs" / "aaaaaaaaaaaa"
    job.mkdir(parents=True)
    with (job / "a.wav").open("wb") as f:
        f.truncate(200 * MB)
    url = "/api/jobs/aaaaaaaaaaaa/file?path=a.wav"
    s, h, b = call(port, "GET", url, headers={"range": f"bytes={300 * MB}-"})
    check("a part past the end: 416 with the size", s == 416 and h["content-range"] == f"bytes */{200 * MB}", (s, h["content-range"]))
    s, h, b = call(port, "GET", url, headers={"range": "bytes=10-19"})
    check("a part of a file", s == 206 and len(b) == 10 and h["content-range"] == f"bytes 10-19/{200 * MB}", s)
    s, h, b = call(port, "GET", url, headers={"range": "bytes=-5"})
    check("the last bytes of a file", s == 206 and len(b) == 5, s)
    s, h, b = call(port, "HEAD", url, headers={"range": "bytes=abc-"})
    check("an invalid part is ignored", s != 206, s)

    # ---- stopping while someone downloads: within Docker's 10 seconds, with the normal end of the program
    slow = socket.create_connection(("127.0.0.1", port))
    slow.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    slow.sendall(f"GET {url} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
    slow.recv(100)
    t = time.time()
    p.send_signal(signal.SIGTERM)
    try:
        p.wait(9)
    except subprocess.TimeoutExpired:
        pass
    log = (TMP / "off.log").read_text()
    check("stops within 9 seconds during a download", p.poll() is not None, f"{time.time() - t:.0f} s")
    check("with the normal end of the program", "Application shutdown complete" in log, log[-500:])
    slow.close()
finally:
    for p in procs:
        if p.poll() is None:
            p.kill()
            p.wait()

# ---- an unexpected error: a readable answer with the security headers
os.environ.update(MODLAB_DATA=str(TMP / "err"), MODLAB_TELEMETRY_PORT="0", MODLAB_AUTH="off", MODLAB_AUTH_INSECURE="1")
sys.path.insert(0, str(ROOT))
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402


def broken():
    raise RuntimeError("private detail")


def character(text: str):
    raise ValueError(text)


for path, route in (("/api/broken", broken), ("/api/character", character)):
    modlab.app.add_api_route(path, route)
    modlab.app.router.routes.insert(0, modlab.app.router.routes.pop())
for text, status in (("embedded null byte", 400), ("mkdir: embedded null character in path", 400), ("other", 500)):
    r = TestClient(modlab.app, raise_server_exceptions=False).get("/api/character", params={"text": text})
    check(f"error '{text}': {status}, in every Python version", r.status_code == status, r.status_code)
r = TestClient(modlab.app, raise_server_exceptions=False).get("/api/broken")
check("an unexpected error is readable in both languages", r.status_code == 500 and {"detail", "detail_en"} == set(r.json()), r.text)
check("and does not show the details", "private" not in r.text, r.text)
check("and has the security headers", r.headers.get("x-content-type-options") == "nosniff" and "content-security-policy" in r.headers)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(fails)} FOUT(EN)" if fails else "\nALLES GOED")
sys.exit(1 if fails else 0)
