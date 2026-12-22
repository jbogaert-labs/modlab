"""Security test for the AI worker (upscaler/app.py) without a GPU: torch and spandrel are replaced by stubs (ML-10).

    python tests/test_aiworker_security.py

- no key: the worker refuses to start unless AI_WORKER_ALLOW_NO_KEY=1;
- /health without the key only says ok/version; everything else needs the key;
- uploads above AI_WORKER_MAX_MB and images above 2048 px are refused before they are decoded.
"""
import importlib.util
import io
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "upscaler"))
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FOUT ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


torch = types.ModuleType("torch")
torch.cuda = types.SimpleNamespace(is_available=lambda: False, OutOfMemoryError=MemoryError, empty_cache=lambda: None)
torch.inference_mode = lambda: (lambda f: f)
sys.modules["torch"] = torch
spandrel = types.ModuleType("spandrel")
spandrel.ModelLoader = object
sys.modules["spandrel"] = spandrel


def load(env):
    for k in ("AI_WORKER_TOKEN", "AI_WORKER_ALLOW_NO_KEY", "AI_WORKER_MAX_MB"):
        os.environ.pop(k, None)
    os.environ.update(env)
    spec = importlib.util.spec_from_file_location("worker_app_" + str(len(env)), ROOT / "upscaler" / "app.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


try:
    load({})
    started = True
except SystemExit as e:
    started = "AI_WORKER_TOKEN" in str(e)
    started = not started
check("no key: the worker refuses to start", not started)
check("AI_WORKER_ALLOW_NO_KEY=1: starts without a key", hasattr(load({"AI_WORKER_ALLOW_NO_KEY": "1"}), "app"))

w = load({"AI_WORKER_TOKEN": "k3y-k3y-k3y", "AI_WORKER_MAX_MB": "1"})
w.run = lambda img: img       # no model: return the input
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

c = TestClient(w.app)
K = {"Authorization": "Bearer k3y-k3y-k3y"}
h = c.get("/health").json()
check("/health without the key: only ok, version and auth", set(h) == {"ok", "version", "auth"}, h)
check("/health with the key: full details", "device" in c.get("/health", headers=K).json())
for m, path in (("get", "/models"), ("post", "/unload"), ("post", "/upscale")):
    check(f"{m.upper()} {path} without the key: 401", getattr(c, m)(path).status_code == 401)


def png(w_, h_):
    b = io.BytesIO()
    Image.new("RGB", (w_, h_)).save(b, "PNG")
    return b.getvalue()


r = c.post("/upscale", headers=K, files={"image": ("a.png", png(3000, 8))}, data={"scale": "2"})
check("image wider than 2048 px refused", r.status_code == 400 and "2048" in r.text, (r.status_code, r.text[:100]))
r = c.post("/upscale", headers=K, files={"image": ("a.png", b"\0" * (2 << 20))}, data={"scale": "2"})
check("upload above AI_WORKER_MAX_MB refused (413)", r.status_code == 413, r.status_code)
r = c.post("/upscale", headers=K, files={"image": ("a.png", png(16, 16))}, data={"scale": "4"})
check("a normal image still works", r.status_code == 200, (r.status_code, r.text[:100]))

check("tile size without the key: 401", c.post("/tile", json={"tile": 256}).status_code == 401)
for bad in (64, 4096, "256", True, None):
    check(f"tile size {bad!r} refused", c.post("/tile", headers=K, json={"tile": bad}).status_code == 400)
check("tile size set and shown in /health", c.post("/tile", headers=K, json={"tile": 256}).json() == {"tile": 256}
      and c.get("/health", headers=K).json()["tile"] == 256)

import yaml  # noqa: E402
for f in ("compose.yml", "docker-compose.yaml", "docker-compose.nodriver.yaml"):
    s = yaml.safe_load((ROOT / "upscaler" / f).read_text())["services"]["ai-worker"]
    check(f"{f}: port only on this host unless WORKER_BIND is set",
          [p.startswith("${WORKER_BIND:-127.0.0.1}:") for p in s["ports"]] == [True], s["ports"])
    check(f"{f}: passes the key on", s["environment"].get("AI_WORKER_TOKEN") == "${AI_WORKER_TOKEN:-}")
check("compose.yml: no old version as default", "${WORKER_VERSION:?" in (ROOT / "upscaler/compose.yml").read_text())

print("\n" + ("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): " + ", ".join(fails)))
sys.exit(1 if fails else 0)
