"""Security test: GET requests change nothing.

    python tests/test_get_readonly.py

The check against requests from other sites covers POST, PUT, PATCH and DELETE only, because a GET must be harmless.
This test keeps it that way, for every GET route of every plugin:
1. each one is called against a small game folder, while every write to disk is recorded: the game folder stays the
   same byte for byte, and in the data folder only the caches in CACHES may be written;
2. routes with code that looks like it writes must be in REVIEWED, with the reason why that is harmless. A new route
   that is not there fails: use POST for it, or add it here when it only fills a cache or makes a download.
"""
import hashlib
import inspect
import os
import re
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "vendor" / "fh6synth"), str(ROOT / "tests")]
TMP = Path(tempfile.mkdtemp(prefix="modlab_getro_")).resolve()
GAME, DATA = TMP / "game", TMP / "data"

# path in the data folder -> what it is
CACHES = {
    r"crashlog/crashlog\.jsonl$": "log of errors, such as a site that cannot be reached",
    r"cars/[^/]+/orig/": "copy of a game file, so that it is read from the game PC once",
    r"gamepc/id_ed25519": "ModLab's own SSH key, made once when it does not exist yet",
}
# route -> why its code may write
REVIEWED = {
    "/api/jobs/{jid}/mediapc.zip": "download, through a temporary file",
    "/api/audio-library": "makes the empty library folders",
    "/api/textures/tex.png": "thumbnail cache",
    "/api/branding/library/img": "image in memory",
    "/api/hud/scan": "cache of the table of contents, per zip and size",
    "/api/reshade/game/shot": "thumbnail cache",
    "/api/tele/sessions": "saves the current ride a bit earlier than the timer does",
    "/api/gta/engine/sa/demo.wav": "sound in memory",
    "/api/gta/map/{k}/own/sharp/export": "download",
    "/api/gta/map/{k}/scan": "cache of the table of contents, per pak size",
    "/api/gta/automod/package/{name}/car/{model}/preview.png": "preview cache",
    "/api/gta/automod/package/{name}/car/{model}/export.zip": "download, through a temporary folder",
    "/api/gta/hdtex/tex/original.png": "image in memory",
    "/api/gta/hdtex/{pid}/export": "download",
    "/api/gta/relief/sa/preview.jpg": "image in memory",
    "/api/gta/relief/vc/preview.jpg": "image in memory",
    "/api/gta/relief/gta3/preview.jpg": "image in memory",
    "/api/gta/hdtex/{pid}/preview.png": "image in memory",
    "/api/catalog/drafts/{did}/bundle.zip": "download",
    "/api/catalog/ai/gta_map/{k}.zip": "download; removes its own temporary pak",
}
WRITES = re.compile(r"write_text|write_bytes|unlink|rmtree|os\.replace|os\.rename|\.rename\(|mkdir|\bsave\w*\(|\.save\("
                    r"|INSERT|UPDATE |DELETE|os\.remove|fs\.remove|Thread\(|(?<![.\w])start\w*\(|_write|json\.dump\("
                    r"|open\([^)]*['\"][wax]b?\+?['\"]|\bwrite\(")
SAMPLE = {"code": "TST_Car_One", "name": "test", "k": "sa", "game": "sa", "sid": "20260101_000000", "jid": "0123456789ab",
          "path": "media/Audio/ModularCars/TST_Car_One-Engine.xml", "lang": "en"}
fails = []


def check(name, ok, extra=""):
    print(("OK   " if ok else "FAIL ") + name + (f"  ({extra})" if not ok and extra else ""))
    if not ok:
        fails.append(name)


def tree(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
            for p in sorted(root.rglob("*"))}


def make_game():
    from test_fh6_owncopy import car_xml, enc_zip, rst_zip
    for tree_ in ("media", "mediapc"):
        for d in ("Audio/ModularCars", "Audio/EngineSynth"):
            (GAME / tree_ / d).mkdir(parents=True)
    (GAME / "forzahorizon6.exe").write_bytes(b"MZ")
    (GAME / "zipmanifest.user.xml").write_bytes(b"\xef\xbb\xbf<ZipFiles>\r\n</ZipFiles>\r\n")
    synth = GAME / "media/Audio/EngineSynth"
    for n in ("G_I6TM_A_1_Eng", "G_I6TM_I_1_Int"):
        (synth / f"{n}.zip").write_bytes(enc_zip(n[:-4], n[-3:]))
        (synth / f"{n}.xml").write_text("<EngineSynthParameters/>")
    pc = GAME / "mediapc/Audio/EngineSynth"
    (pc / "G_I6RST_S55_1_Exh.zip").write_bytes(rst_zip("G_I6RST_S55_1"))
    (pc / "G_I6RST_S55_1_Exh.xml").write_text("<EngineSynthParameters/>")
    raw = car_xml(("G_I6TM_A_1_Eng",) * 3, ("G_I6RST_S55_1_Exh",) * 3, ("G_I6TM_I_1_Int",) * 3)
    for tree_ in ("media", "mediapc"):
        (GAME / tree_ / "Audio/ModularCars/TST_Car_One-Engine.xml").write_bytes(raw)
    paks = GAME / "GTA San Andreas - Definitive Edition/Gameface/Content/Paks"
    paks.mkdir(parents=True)
    (paks / "pakchunk0-WindowsNoEditor.pak").write_bytes(b"not a pak")


make_game()
os.environ.update(MODLAB_DATA=str(DATA), MODLAB_GAME_REF=str(GAME), MODLAB_TELEMETRY_PORT="0", MODLAB_AUTH="off",
                  MODLAB_AUTH_INSECURE="1", MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
from fastapi.routing import APIRoute  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402

c = TestClient(modlab.app, raise_server_exceptions=False)
c.post("/api/cars/scan")
for _ in range(200):
    if c.get("/api/cars/scan").json()["state"] != "running":
        break
    time.sleep(0.05)
check("the test game is read", len(c.get("/api/sounds/state").json().get("cars", [])) == 1)


def no_network(*a, **k):
    raise OSError("no network in this test")


socket.create_connection = socket.getaddrinfo = no_network

# ---- 1: call every route, record every write
now_route, written = [None], {}


def hook(event, args):
    if now_route[0] is None:
        return
    if event == "open":
        path, mode, flags = args
        if not isinstance(flags, int) or not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            return
        paths = [path]
    elif event in ("os.remove", "os.rmdir", "os.mkdir", "shutil.rmtree", "os.truncate"):
        paths = [args[0]]
        if event == "os.mkdir" and os.path.abspath(os.fsdecode(args[0])).startswith(str(DATA)):
            return      # an empty folder in the data folder holds nothing
    elif event == "os.rename":
        paths = list(args[:2])
    else:
        return
    for p in paths:
        if isinstance(p, (str, bytes, os.PathLike)):
            p = os.path.abspath(os.fsdecode(p))
            if p.startswith(str(TMP) + os.sep):
                written.setdefault(now_route[0], set()).add(os.path.relpath(p, TMP))


routes = [r for r in modlab.app.routes if isinstance(r, APIRoute) and "GET" in r.methods]
before = tree(GAME)
sys.addaudithook(hook)
answered = 0
for r in routes:
    path = re.sub(r"\{(\w+)(:\w+)?\}", lambda m: SAMPLE.get(m[1], "1"), r.path)
    query = {q.alias: SAMPLE.get(q.name, "1") for q in r.dependant.query_params if q.field_info.is_required()}
    now_route[0] = r.path
    done = []
    t = threading.Thread(target=lambda: done.append(c.get(path, params=query).status_code), daemon=True)
    t.start()
    t.join(60)
    check(f"GET {r.path} answers within a minute", bool(done)) if not done else None
    # past the input check: anything but 400/422. A GTA page without a GTA game answers 404/409/503, which is right
    # here; every new GTA status route used to lower the share of answers below 400 (the test game is FH6).
    answered += bool(done and done[0] not in (400, 422))
time.sleep(1)
now_route[0] = None
check(f"most of the {len(routes)} GET routes get past their input check ({answered})", answered > len(routes) / 2)
after = tree(GAME)
check("the game folder is the same byte for byte", before == after,
      sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))[:10])
cache = re.compile("|".join(f"(?:{k})" for k in CACHES))
for route, paths in sorted(written.items()):
    odd = sorted(p for p in paths if p.startswith("game" + os.sep) or not cache.match(p.partition(os.sep)[2]))
    check(f"GET {route} writes nothing but caches", not odd, ", ".join(odd[:4]))

# ---- 2: code that looks like it writes is reviewed
seen = {}
for r in routes:
    hits = sorted(set(WRITES.findall(inspect.getsource(r.endpoint))))
    if hits:
        seen[r.path] = hits
new = {k: v for k, v in seen.items() if k not in REVIEWED}
check("every GET route whose code may write is reviewed (REVIEWED)", not new, new)
check("REVIEWED names no routes that are gone or clean", not set(REVIEWED) - set(seen), sorted(set(REVIEWED) - set(seen)))

print("\n" + (f"{len(fails)} FAILED: " + ", ".join(fails) if fails else "all passed"))
sys.stdout.flush()
os._exit(1 if fails else 0)
