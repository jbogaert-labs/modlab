"""Two AI workers, chosen per game: python tests/test_two_workers.py

Two fake workers with their own key. Checks: take-over of existing addresses, the choice per game, each worker only
gets its own key, a refused key is reported at once, separate GPU locks per machine, game PC on/off keeps the other
worker, and FH6 Textures waits for a worker that is away and can be stopped."""
import io
import json
import os
import sys
import tempfile
import threading
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
for k in ("MODLAB_AI_WORKER_URL", "MODLAB_UPSCALE_URL", "MODLAB_AI_WORKER_TOKEN", "MODLAB_GAMEPC_HOST"):
    os.environ.pop(k, None)

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from plugins import ai_assistant, ai_core as A, gta_hdtex  # noqa: E402

fails = 0


def check(ok, name):
    global fails
    print(("OK   " if ok else "FAIL ") + name)
    fails += not ok


def make_worker(key):
    class W(BaseHTTPRequestHandler):
        hits = []
        info = {}               # extra /health fields: model and tile of a real worker
        have = ["default.pth", "good.pth"]

        def log_message(self, *a):
            pass

        def send(self, code, body, typ="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.send(200, json.dumps({"ok": True, "gpu": "GPU " + key[0], "models": [], **self.info}).encode())

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            self.hits.append((self.path, self.headers.get("Authorization")))
            if self.headers.get("Authorization") != "Bearer " + key:
                return self.send(401, b'{"detail":"key"}')
            if self.path == "/model" and self.info:
                if json.loads(raw)["name"] not in self.have:
                    return self.send(404, b'{"detail":"no"}')
                self.info["model"] = json.loads(raw)["name"]
            if self.path == "/tile":
                self.info["tile"] = json.loads(raw)["tile"]
            if self.path != "/upscale":
                return self.send(200, b"{}")
            m = BytesParser().parsebytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + raw)
            parts = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in m.get_payload()}
            im, s = Image.open(io.BytesIO(parts["image"])), int(parts["scale"])
            b = io.BytesIO()
            im.resize((im.width * s, im.height * s)).save(b, "PNG")
            self.send(200, b.getvalue(), "image/png")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), W)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return W, f"http://127.0.0.1:{srv.server_port}"


PC, pc_url = make_worker("P" * 40)
SRV, srv_url = make_worker("S" * 40)


def start(files):
    class C:
        DATA = Path(tempfile.mkdtemp(prefix="modlab_2w_"))
        safe_path = staticmethod(lambda p: p)
    for rel, data in files.items():
        f = C.DATA / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data))
    app = FastAPI()
    ai_assistant.register(app, C)
    return C, TestClient(app)


# take-over of existing settings
C, c = start({"ai/config.json": {"worker": {"url": pc_url}}, "textures/config.json": {"upscale_url": srv_url}})
check(C.ai.worker_url("fh6") == srv_url and C.ai.worker_url("gta") == pc_url, "FH6 keeps its own address, GTA the default worker")
C, c = start({"ai/config.json": {"worker": {"url": pc_url}}, "gamepc/config.json": {"aiworker_prev_url": srv_url}})
w = c.get("/api/ai/workers").json()
check(C.ai.worker_url("fh6") == C.ai.worker_url("gta") == pc_url and len(w["workers"]) == 2,
      "worker from before the game PC becomes the second choice, nothing switches")
C, c = start({"ai/config.json": {"worker": {"url": pc_url}}})
check(len(c.get("/api/ai/workers").json()["workers"]) == 1, "one worker stays one worker")
check(c.post("/api/ai/workers/use", json={"game": "gta", "worker": "second"}).status_code == 400, "missing second worker refused")

# keys and choice per game
C, c = start({})
os.environ["MODLAB_AI_WORKER_TOKEN"] = "S" * 40     # key of the AI server, from .env
C.ai.set_worker(srv_url, "")
C.ai.set_worker(pc_url, "P" * 40)                   # Game PC control: 'Use as AI worker'
w = c.get("/api/ai/workers").json()
check([x["url"] for x in w["workers"]] == [pc_url, srv_url] and w["use"] == {"fh6": "main", "gta": "main"},
      "game PC in use: the AI server stays available")
check("P" * 40 not in json.dumps([w, c.get("/api/ai/config").json()]) and "token_enc" not in c.get("/api/ai/config").text,
      "keys never shown")
img = Image.new("RGBA", (32, 16), (200, 90, 20, 128))
app2 = FastAPI()
from plugins import fh6_textures  # noqa: E402
fh6_textures.register(app2, C)
c2 = TestClient(app2)


def closure(app, path, name):
    """A helper inside register(), reached through an endpoint's closure."""
    todo, seen = [next(r.endpoint for r in app.routes if getattr(r, "path", "") == path and "POST" in r.methods)], set()
    while todo:
        f = todo.pop()
        for n, cell in zip(f.__code__.co_freevars, f.__closure__ or ()):
            try:
                v = cell.cell_contents
            except ValueError:
                continue
            if n == name:
                return v
            if callable(v) and hasattr(v, "__code__") and id(v) not in seen:
                seen.add(id(v))
                todo.append(v)
    raise AssertionError(name)


fh6_up = closure(app2, "/api/textures/stage", "ai_upscale")
app3 = FastAPI()
gta_hdtex.register(app3, C)
gta_up = closure(app3, "/api/gta/hdtex/tex/upscale", "upscale")
for fh6_on, gta_on in (("main", "main"), ("second", "main"), ("main", "second"), ("second", "second")):
    for g, v in (("fh6", fh6_on), ("gta", gta_on)):
        check(c.post("/api/ai/workers/use", json={"game": g, "worker": v}).status_code == 200, f"choose {g} -> {v}")
    for g, up, v in (("fh6", fh6_up, fh6_on), ("gta", gta_up, gta_on)):
        PC.hits.clear(), SRV.hits.clear()
        out = up(img, 4)
        hit, other, key = (PC, SRV, "P") if v == "main" else (SRV, PC, "S")
        check(out.size == (128, 64) and hit.hits == [("/upscale", "Bearer " + key * 40)] and not other.hits,
              f"{g} upscales on its own worker with that worker's key ({v})")

# refused key: clear message, no waiting
os.environ["MODLAB_AI_WORKER_TOKEN"] = "wrong"
for name, up in (("fh6", fh6_up), ("gta", gta_up)):
    try:
        up(img, 2)
        check(False, "refused key " + name)
    except HTTPException as e:
        check(e.status_code == 400 and "sleutel" in e.detail, f"{name}: refused key is reported at once")
os.environ["MODLAB_AI_WORKER_TOKEN"] = "S" * 40

# API of FH6 Textures with an address
check(c2.post("/api/textures/config", json={"upscale_url": ""}).status_code == 200 and C.ai.worker_url("fh6") == pc_url
      and C.ai.worker_url("gta") == srv_url, "empty FH6 address = the default worker, GTA unchanged")

# game PC off again
C.ai.set_worker(srv_url, "")
check(C.ai.worker_url("gta") == C.ai.worker_url("fh6") == srv_url and c.get("/api/ai/workers").json()["workers"][1]["url"] == pc_url
      and A.worker_headers(pc_url) == {"Authorization": "Bearer " + "P" * 40}, "back to the AI server: game PC stays available with its key")

# model and tile size are remembered per worker and set again after a restart of the worker
C.ai.set_worker_for("fh6", pc_url)
check(c.post("/api/ai/workers/use", json={"game": "gta", "worker": "main"}).status_code == 200, "GTA on the AI server")
for W in (PC, SRV):
    W.info = {"model": "default.pth", "tile": 512}
check(c.post("/api/ai/worker/model?which=main", json={"name": "good.pth"}).status_code == 200
      and c.post("/api/ai/worker/tile?which=main", json={"tile": 256}).json()["supported"], "model and tile chosen")
check(c.post("/api/ai/worker/tile?which=main", json={"tile": 7}).status_code == 400, "odd tile size refused")
SRV.info = {"model": "default.pth", "tile": 512}        # restart
SRV.hits.clear()
gta_up(img, 4)
check([h[0] for h in SRV.hits] == ["/model", "/tile", "/upscale"] and SRV.info == {"model": "good.pth", "tile": 256},
      "after a restart: model and tile set before the first upscale")
SRV.hits.clear()
gta_up(img, 4)
check([h[0] for h in SRV.hits] == ["/upscale"], "nothing to set: straight to the upscale")
fh6_up(img, 4)
check(PC.info == {"model": "default.pth", "tile": 512}, "the other worker keeps its own model and tile")
SRV.info = {"model": "default.pth"}                     # older worker without a tile setting
SRV.hits.clear()
gta_up(img, 4)
check([h[0] for h in SRV.hits] == ["/model", "/upscale"]
      and not c.post("/api/ai/worker/tile?which=main", json={"tile": 256}).json()["supported"], "older worker: model only")
SRV.hits.clear()
with C.ai.gpu_gate(url=srv_url, model="default.pth"):
    check(SRV.info["model"] == "default.pth", "a task can prefer another model")
with C.ai.gpu_gate(url=srv_url, model="missing.pth"):
    check(SRV.info["model"] == "good.pth", "preferred model missing: the saved one")
SRV.info, SRV.have = {"model": "default.pth"}, ["default.pth"]
SRV.hits.clear()
try:
    gta_up(img, 4)
    check(False, "chosen model missing")
except HTTPException as e:
    check(e.status_code == 400 and "good.pth" in e.detail and "/upscale" not in [h[0] for h in SRV.hits],
          "chosen model missing: stop, never another model silently")
SRV.have = PC.have
C.ai.set_worker(pc_url, "P" * 40)
sec = c.get("/api/ai/config").json()
check(sec["worker"]["model"] == "" and sec["worker2"]["model"] == "good.pth" and sec["worker2"]["tile"] == 256,
      "the choice moves along with its worker")
C.ai.set_worker(srv_url, "")
sec = c.get("/api/ai/config").json()
check(sec["worker"]["model"] == "good.pth" and sec["worker"]["tile"] == 256 and sec["worker2"]["model"] == "", "and back")
sec = c.put("/api/ai/config", json={"worker": {"url": "http://127.0.0.1:9"}}).json()
check(sec["worker"]["model"] == "" and sec["worker"]["tile"] == 0, "another address: choice cleared")
c.post("/api/ai/worker/tile?which=main", json={"tile": 256})
try:
    with C.ai.gpu_gate(url="http://127.0.0.1:9"):
        check(False, "worker away")
except HTTPException as e:
    check(e.status_code == 503, "worker away: 503, so tasks wait")
for W in (PC, SRV):
    W.info = {}

# locks: other machine = side by side, same machine as Ollama = one at a time
c.put("/api/ai/config", json={"ollama": {"url": "http://127.0.0.1:1"}, "worker": {"min_free_mb": 0}})
with C.ai.gpu_gate(url="http://203.0.113.5:7860"):
    try:
        with C.ai.gpu_gate(url="http://127.0.0.1:7", timeout=0.1):
            check(True, "workers on different machines work side by side")
    except HTTPException:
        check(False, "workers on different machines work side by side")
with C.ai.gpu_gate(url="http://127.0.0.1:7"):
    try:
        with C.ai.gpu_gate(url="http://ai-worker:7860", timeout=0.1):
            check(False, "container name shares the lock")
    except HTTPException as e:
        check(e.status_code == 503, "container name shares the lock")

# whole car: wait for a worker that is away
fh6_textures.WAIT_POLL_S = 0.05
wait = closure(app2, "/api/textures/batch", "stage_waiting")
cell = next(x for n, x in zip(wait.__code__.co_freevars, wait.__closure__) if n == "stage_one")
tries = []


def away(*a):
    tries.append(a)
    if len(tries) < 3:
        raise HTTPException(503, "away")


cell.cell_contents = away
check(wait("s", "m", "ai", 2, True) is True and len(tries) == 3, "FH6: worker away -> wait and try again")


def always_away(*a):
    batch = closure(app2, "/api/textures/batch/stop", "BATCH")
    batch["stop"] = True
    raise HTTPException(503, "away")


cell.cell_contents = always_away
check(wait("s", "m", "ai", 2, True) is False, "FH6: waiting can be stopped")

# MODLAB_AI_WORKER_TOKEN stays with the worker it was set up for
os.environ["MODLAB_AI_WORKER_TOKEN"] = "S" * 40
bearer = {"Authorization": "Bearer " + "S" * 40}
put = lambda c, url, **kw: c.put("/api/ai/config", json={"worker": {"url": url, **kw}}).json()["worker"]  # noqa: E731


def restart(C):
    app = FastAPI()
    ai_assistant.register(app, C)
    return TestClient(app)


C, c = start({"ai/config.json": {"worker": {"url": srv_url}, "worker2": {"url": ""}}})
check(A.worker_headers(srv_url) == bearer and c.get("/api/ai/config").json()["worker"]["key"] == "env",
      "existing worker keeps the key from .env")
check(put(c, "http://192.0.2.9:7860")["key"] == "" and A.worker_headers("http://192.0.2.9:7860") == {}
      and A.worker_headers() == {}, "another address does not get it")
c = restart(C)
check(A.worker_headers("http://192.0.2.9:7860") == {}, "not after a restart either")
check(put(c, srv_url + "/")["key"] == "env" and A.worker_headers() == bearer, "back to the first address: key again")
put(c, "http://192.0.2.9:7860")
os.environ["MODLAB_AI_WORKER_TOKEN"] = "N" * 40
c = restart(C)
check(A.worker_headers("http://192.0.2.9:7860") == {"Authorization": "Bearer " + "N" * 40} and A.worker_headers(srv_url) == {},
      "a new key in .env belongs to the worker set at that moment")
os.environ["MODLAB_AI_WORKER_TOKEN"] = "S" * 40
C, c = start({})
raw = json.loads((C.DATA / "ai/config.json").read_text())
check(set(raw) == {"env_key"}, "first start: no defaults written to the settings")
put(c, srv_url)
check(A.worker_headers(srv_url) == bearer, "new installation: the first worker gets the key from .env")
put(c, pc_url)
check(A.worker_headers(pc_url) == {}, "the next one does not")
check(put(c, pc_url, token="P" * 40)["key"] == "own" and A.worker_headers(pc_url) == {"Authorization": "Bearer " + "P" * 40}
      and A.worker_headers(srv_url) == bearer, "a key entered on the page belongs to its own address")
os.environ["MODLAB_AI_WORKER_URL"] = srv_url
C, c = start({})
put(c, pc_url)
restart(C)
check(A.worker_headers(srv_url) == bearer and A.worker_headers(pc_url) == {}, "address from .env: the key stays there")
os.environ.pop("MODLAB_AI_WORKER_URL")

print(f"\n{fails} failed" if fails else "\nall passed")
sys.exit(bool(fails))
