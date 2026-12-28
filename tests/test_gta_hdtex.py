"""Test for plugins/gta_hdtex.py (GTA HD textures): recipe, local upscaling through a fake AI worker, pack export and
import, installing one pak in ~mods with backup, on/off and removal. All game files are generated here.

    python tests/test_gta_hdtex.py"""
import io
import json
import os
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from plugins import gta_hdtex as H, ue4pak, ue4tex as X  # noqa: E402
from test_ue4tex_resize import cooked  # noqa: E402

fails = []


def check(cond, name):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


TEX = "Gameface/Content/SanAndreas/Textures/gta3/Tilables/"
VEH = "Gameface/Content/SanAndreas/Textures/gta3/Vehicles/"
CAR1, CAR2, WHEEL = VEH + "T_elegy1body256_BC", VEH + "T_remapelegybody128_BC", VEH + "T_wheels_atlas_sa_01_BC"
A, B = TEX + "T_test_grass_BC", TEX + "T_test_wall_BC"


class Worker(BaseHTTPRequestHandler):
    """Fake AI worker: /health and /upscale (nearest neighbour, exactly scale x). Answers 503 while down > 0."""
    down = 0
    model = "sub\\one.pth"      # a Windows worker reports backslashes

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"ok": True, "model": Worker.model}).encode())

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        body = self.rfile.read(n)
        if Worker.down:
            Worker.down -= 1
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"detail": "busy"}')
            return
        start = body.index(b"\x89PNG")
        img = Image.open(io.BytesIO(body[start:]))
        out = io.BytesIO()
        img.resize((img.width * 4, img.height * 4), Image.NEAREST).save(out, "PNG")
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.end_headers()
        self.wfile.write(out.getvalue())


def make_share(tmp):
    share = tmp / "share"
    sa = share / "Games" / "GTA - The Trilogy - DE" / "GTA San Andreas - The Definitive Edition"
    win = sa / "Gameface/Binaries/Win64"
    win.mkdir(parents=True)
    (win / "SanAndreas.exe").write_bytes(b"MZgame")
    (sa / "Gameface/Content/Paks/~mods").mkdir(parents=True)
    yy, xx = np.mgrid[0:64, 0:64]
    files = {}
    for path, inline in ((A, 16), (B, 4096), (CAR1, 4096), (CAR2, 4096), (WHEEL, 4096)):
        img = Image.fromarray(np.dstack([xx * 4, yy * 4, (xx + yy) * 2, np.full_like(xx, 255)]).astype(np.uint8))
        ua, ue, ub, _, _ = cooked(img, "PF_DXT1", inline_max=inline)
        files[path + ".uasset"], files[path + ".uexp"] = ua, ue
        if ub:
            files[path + ".ubulk"] = ub
    files["Gameface/Content/OriginalData/GTASA/data/handling.cfg"] = b"; handling"
    (sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak").write_bytes(ue4pak.write_pak(files))
    return share, sa


def wait(c):
    for _ in range(1200):
        j = c.get("/api/gta/hdtex/job").json()
        if not j.get("running"):
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="modlab_hdtex_"))
    share, sa = make_share(tmp)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Worker)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    pack = {"id": "test-hd", "game": "sa", "version": 1, "name": {"nl": "Test", "en": "Test"}, "scale": 4,
            "model": "fake", "pak": "960-ModLab-HDTextures_P.pak", "textures": [A, B, TEX + "T_missing_BC"]}
    (H.PACK_DIR / "test-hd.json").write_text(json.dumps(pack))
    try:
        os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                          MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
        from fastapi.testclient import TestClient
        import app as modlab
        c = TestClient(modlab.app)
        modlab.C.ai.worker_url = lambda game=None: f"http://127.0.0.1:{srv.server_port}"
        from contextlib import nullcontext
        modlab.C.ai.gpu_gate = lambda *a, **k: nullcontext()
        P = "/api/gta/hdtex/test-hd"

        st = c.get("/api/gta/hdtex/status").json()
        mine = next(p for p in st["packs"] if p["id"] == "test-hd")
        check(mine["textures"] == 3 and mine["ready"] == 0 and not mine["installed"], "recipe listed, nothing ready")
        builtin = next((p for p in st["packs"] if p["id"] == "sa-hd-1"), None)
        check(builtin is not None and builtin["textures"] > 1000 and builtin["scale"] == 4,
              "built-in San Andreas pack (paths only) is listed")
        # the game takes the width of these borders from the size of the texture: larger = a thick black health bar
        frames = [x for pk in H.load_packs().values() for x in pk["textures"]
                  if x.endswith(("/T_ProgressBar_back_BC", "/T_DialogBox_BC"))]
        check(not frames, "no pack enlarges the frame of the health bar or of dialog boxes")
        recipe = json.loads((H.PACK_DIR / "sa-hd-1.json").read_text())
        check(all(H.PATH_RE.fullmatch(p) for p in recipe["textures"]) and "images" not in recipe,
              "built-in pack holds paths, no game images")

        r = c.post(P + "/install", json={"dry_run": False})
        check(r.status_code == 409, "install refused while nothing is ready")

        r = c.post(P + "/prepare", json={})
        check(r.status_code == 200, "local upscaling started (no download link set)")
        j = wait(c)
        check(j["error"] is None and j["done"] == 3 and j["errors"] == 1, "two textures upscaled, missing one counted")
        img = Image.open(io.BytesIO(c.get(P + "/preview.png", params={"path": A, "max": 4096}).content))
        check(img.size == (256, 256), "upscaled image is 4x the texture")
        with open(sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak", "rb") as h:
            p0 = ue4pak.Pak(h)
            ue, ub = p0.read(A + ".uexp"), p0.read(A + ".ubulk")
            src = X.decode(ue, X.parse(ue, len(ub)), ub, 0)
        want = np.asarray(src.resize((256, 256), Image.NEAREST).convert("RGB"), dtype=np.int16)
        check(np.abs(np.asarray(img.convert("RGB"), dtype=np.int16) - want).max() <= 1,
              "padding for the worker is cut off again: the image lines up exactly")

        yy, xx = np.mgrid[0:64, 0:64]
        wave = (128 + 100 * np.sin(xx * 2 * np.pi / 64) * np.cos(yy * 2 * np.pi / 64)).astype(np.uint8)
        check(H.tiles(Image.fromarray(wave)) == (True, True), "repeating texture recognised (wrap-around padding)")
        check(H.tiles(Image.fromarray((xx * 4).astype(np.uint8))) == (False, True),
              "horizontal gradient repeats only top to bottom: decided per direction")

        # worker away for a while (game started on the game PC): the job waits and goes on, it does not fail
        H.WAIT_POLL_S = 0.1
        imgs = tmp / "data" / "gta" / "hdtex" / "test-hd" / "images"
        keep = {p.name: p.read_bytes() for p in imgs.glob("*.png")}
        for p in imgs.glob("*.png"):
            p.unlink()
        Worker.down = 2
        c.post(P + "/prepare", json={})
        seen = None
        for _ in range(100):
            j = c.get("/api/gta/hdtex/job").json()
            if j.get("note") == "wacht op de AI-worker":
                seen = j
                break
            time.sleep(0.05)
        j = wait(c)
        check(seen is not None and seen.get("waiting", {}).get("since"), "job shows that it waits for the AI worker")
        check(j["error"] is None and j["done"] == 3 and j["errors"] == 1 and j.get("waited_s", 0) > 0
              and len(list(imgs.glob("*.png"))) == 2, f"job went on after the worker came back ({j})")
        Worker.down = 10 ** 6
        for p in imgs.glob("*.png"):
            p.unlink()
        c.post(P + "/prepare", json={})
        time.sleep(0.5)
        c.post("/api/gta/hdtex/stop")
        j = wait(c)
        check(j["error"] is None and j["note"] == "gestopt", "stop works while waiting for the worker")
        Worker.down = 0
        for n, b in keep.items():
            (imgs / n).write_bytes(b)

        r = c.get(P + "/export")
        z = zipfile.ZipFile(io.BytesIO(r.content))
        names = set(z.namelist())
        check(r.status_code == 200 and "manifest.json" in names and len(names) == 3, "export: manifest + 2 images")

        # import into a clean state: remove images, then import the exported zip plus a stranger file
        for p in (tmp / "data" / "gta" / "hdtex" / "test-hd" / "images").glob("*.png"):
            p.unlink()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zz:
            for n in z.namelist():
                zz.writestr(n, z.read(n))
            zz.writestr("images/../../evil.png", b"x")
            zz.writestr("images/Gameface__Content__Other__T_x.png", z.read(sorted(names - {"manifest.json"})[0]))
        r = c.post(P + "/import", files={"file": ("p.zip", buf.getvalue(), "application/zip")})
        j = wait(c)
        check(r.status_code == 200 and j["error"] is None and "2 beelden" in j["note"],
              "import takes only images named in the recipe")
        bad = io.BytesIO()
        with zipfile.ZipFile(bad, "w") as zz:
            zz.writestr("manifest.json", json.dumps({"pack": "other"}))
        c.post(P + "/import", files={"file": ("p.zip", bad.getvalue(), "application/zip")})
        check("niet bij" in (wait(c)["error"] or ""), "pack for another recipe refused")

        r = c.post(P + "/config", json={"download_url": "ftp://x"})
        check(r.status_code == 400, "download link must be http(s)")

        plan = c.post(P + "/install", json={}).json()
        check(plan["dry_run"] and plan["textures"] == 2 and not plan["mod"]["installed"], "install plan")
        r = c.post(P + "/install", json={"dry_run": False})
        j = wait(c)
        check(r.status_code == 200 and j["error"] is None, f"installed ({j.get('error') or j.get('note')})")
        pak_path = sa / "Gameface/Content/Paks/~mods/960-ModLab-HDTextures_P.pak"
        check(pak_path.is_file(), "one pak in ~mods")
        with open(pak_path, "rb") as h:
            p = ue4pak.Pak(h)
            ue = p.read(A + ".uexp")
            ub = p.read(A + ".ubulk") if (A + ".ubulk").lower() in p.entries else None
            info = X.parse(ue, len(ub) if ub else None)
            check(info["width"] == 256 and len(info["mips"]) == 9, "texture in the pak is 256x256 with all mips")
            ue2 = p.read(B + ".uexp")
            check(X.parse(ue2)["width"] == 256 and (B + ".ubulk").lower() not in p.entries,
                  "texture without .ubulk stays inline")
            check(len(p.entries) == 5, "only the changed textures in the pak (A: 3 files, B: 2)")
        backups = list((share / "Games/ModLab-backups/gta-trilogy").glob("*/manifest.json"))
        check(backups, "backup made before installing")
        st = c.get("/api/gta/hdtex/status").json()
        mine = next(p for p in st["packs"] if p["id"] == "test-hd")
        check(mine["installed"]["textures"] == 2, "status shows the installation")

        r = c.post(P + "/toggle", json={"enabled": False}).json()
        check(not r["enabled"] and (pak_path.parent / (pak_path.name + ".off")).is_file(), "switched off (.off)")
        c.post(P + "/toggle", json={"enabled": True})
        check(pak_path.is_file(), "switched on again")
        r = c.post(P + "/uninstall", json={"dry_run": False}).json()
        check(r["removed"] and not pak_path.exists(), "removed (with backup)")

        # one texture on demand: search, look, upscale into "your own picks", install as its own pak
        H.CACHE_S = 0
        S = "/api/gta/hdtex/tex"
        r = c.get(S + "/search", params={"game": "sa", "q": "grass"}).json()
        hit = next((t for t in r["textures"] if t["path"] == A), None)
        check(r["total"] == 1 and hit and hit["mod"] is None and "test-hd" in hit["packs"], f"search finds A ({r})")
        info = c.get(S + "/info", params={"game": "sa", "path": A}).json()
        check(info["width"] == 64 and info["suggest"] == 4 and info["mod"] is None, "texture info with 4x suggestion")
        img = Image.open(io.BytesIO(c.get(S + "/original.png", params={"game": "sa", "path": A}).content))
        check(img.size == (64, 64), "original shown from the game")
        check(c.get(S + "/info", params={"game": "sa", "path": "../etc/passwd"}).status_code == 400, "bad path refused")
        r = c.post(S + "/upscale", json={"game": "sa", "path": A, "scale": 2})
        check(r.status_code == 200 and r.json()["width"] == 128, f"one texture upscaled 2x ({r.text[:120]})")
        st = c.get("/api/gta/hdtex/status").json()
        own = next((p for p in st["packs"] if p["id"] == "sa-hd-own"), None)
        check(own and own["own"] and own["textures"] == 1 and own["ready"] == 1, "listed as pack 'your own picks'")
        img = Image.open(io.BytesIO(c.get("/api/gta/hdtex/sa-hd-own/preview.png",
                                          params={"path": A, "max": 4096}).content))
        check(img.size == (128, 128), "preview of the upscaled texture")
        c.post("/api/gta/hdtex/sa-hd-own/install", json={"dry_run": False})
        j = wait(c)
        own_pak = sa / "Gameface/Content/Paks/~mods" / H.OWN_PAK
        ok = j["error"] is None and own_pak.is_file()
        if ok:
            with open(own_pak, "rb") as h:
                pk2 = ue4pak.Pak(h)
                ue = pk2.read(A + ".uexp")
                ub = pk2.read(A + ".ubulk") if (A + ".ubulk").lower() in pk2.entries else None
                ok = X.parse(ue, len(ub) if ub else None)["width"] == 128
        check(ok, f"own picks installed as their own pak ({j.get('error') or j.get('note')})")

        # a texture replaced by another mod (e.g. a GTA V automod) is shown as such and never upscaled
        mods_dir = sa / "Gameface/Content/Paks/~mods"
        with open(sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak", "rb") as h:
            p0 = ue4pak.Pak(h)
            fb = {B + ".uasset": p0.read(B + ".uasset"), B + ".uexp": p0.read(B + ".uexp")}
        (mods_dir / "zz-GTA5-Car_P.pak").write_bytes(ue4pak.write_pak(fb))
        r = c.get(S + "/search", params={"game": "sa", "source": "mod"}).json()
        check([t["path"] for t in r["textures"]] == [B] and r["textures"][0]["mod"] == "zz-GTA5-Car_P.pak"
              and r["mods"] == ["zz-GTA5-Car_P.pak"], f"search shows which texture a mod replaces ({r})")
        r = c.get(S + "/search", params={"game": "sa", "source": "game", "q": "test"}).json()
        check([t["path"] for t in r["textures"]] == [A], "only originals when asked")
        check(c.get(S + "/original.png", params={"game": "sa", "path": B, "mod": "true"}).status_code == 200,
              "the mod's version can be shown")
        r = c.post(S + "/upscale", json={"game": "sa", "path": B, "scale": 4})
        check(r.status_code == 409, "texture replaced by a mod is not upscaled")
        for p in imgs.glob("*.png"):
            p.unlink()
        c.post(P + "/prepare", json={})
        j = wait(c)
        check(j.get("by_mod") == 1 and len(list(imgs.glob("*.png"))) == 1 and "andere mod" in j["note"],
              f"pack job skips textures a mod replaces ({j})")
        # vehicles: listed per vehicle, made on demand into "your own picks", never twice
        VU = "/api/gta/hdtex/vehicles"
        lst = {v["id"]: v for v in c.get(VU, params={"game": "sa"}).json()["vehicles"]}
        check(set(lst) == {"Elegy", "shared"} and lst["Elegy"]["textures"] == 2 and lst["shared"]["shared"],
              f"vehicles listed from the game ({lst})")
        r = c.get(S + "/search", params={"game": "sa", "vehicle": "Elegy"}).json()
        check({t["path"] for t in r["textures"]} == {CAR1, CAR2}, "search shows the textures of one vehicle")
        check(c.post(VU + "/make", json={"game": "sa", "vehicles": []}).status_code == 400
              and c.post(VU + "/make", json={"game": "sa", "vehicles": ["Tank"]}).status_code == 404, "bad choice refused")
        old = imgs / H.image_name(CAR2)          # made by a pack whose recipe no longer holds it
        Image.new("RGBA", (256, 256), (1, 2, 3, 255)).save(old)
        Worker.model = "two.pth"
        r = c.post(VU + "/make", json={"game": "sa", "vehicles": ["Elegy"]})
        j = wait(c)
        own_imgs = tmp / "data" / "gta" / "hdtex" / "sa-hd-own" / "images"
        check(r.status_code == 200 and j["error"] is None and j["done"] == j["total"] == 2
              and (own_imgs / H.image_name(CAR1)).is_file() and not (own_imgs / H.image_name(WHEEL)).exists(),
              f"only the chosen vehicle is made ({j})")
        with Image.open(own_imgs / H.image_name(CAR2)) as im:
            check(not old.exists() and im.getpixel((0, 0)) == (1, 2, 3, 255), "image from an older recipe taken over")
        packs = {p["id"]: p for p in c.get("/api/gta/hdtex/status").json()["packs"]}
        check(packs["sa-hd-own"]["models"] == {"one": 1, "two": 1, "": 1}, f"model kept per image ({packs['sa-hd-own']})")
        lst = {v["id"]: v for v in c.get(VU, params={"game": "sa"}).json()["vehicles"]}
        check(lst["Elegy"]["ready"] == 2 and lst["shared"]["ready"] == 0, "vehicle shown as ready")
        z = zipfile.ZipFile(io.BytesIO(c.get("/api/gta/hdtex/sa-hd-own/export").content))
        check(json.loads(z.read("manifest.json"))["models"].get(H.image_name(CAR1)) == "two", "export names the model")
        for x in (CAR1, CAR2):
            c.post(S + "/forget", json={"game": "sa", "path": x})
        with open(sa / "Gameface/Content/Paks/pakchunk0-WindowsNoEditor.pak", "rb") as h:
            p0 = ue4pak.Pak(h)
            fb = {CAR1 + e: p0.read(CAR1 + e) for e in (".uasset", ".uexp")}
        (mods_dir / "zz-GTA5-Elegy_P.pak").write_bytes(ue4pak.write_pak(fb))
        lst = {v["id"]: v for v in c.get(VU, params={"game": "sa"}).json()["vehicles"]}
        c.post(VU + "/make", json={"game": "sa", "vehicles": ["Elegy"]})
        j = wait(c)
        check(lst["Elegy"]["mod"] == 1 and j.get("by_mod") == 1 and not (own_imgs / H.image_name(CAR1)).exists(),
              f"vehicle texture from a mod is skipped ({j})")
        c.post(S + "/forget", json={"game": "sa", "path": CAR2})

        from plugins.gta_hdtex_vehicles import vehicle_of
        T3, VC = "Gameface/Content/GTA3/Textures/", "Gameface/Content/ViceCity/Textures/"
        for path, want in ((VEH + "T_greenwoo92wheel64_BC", "Greenwood"), (VEH + "T_blistac92interior128_BC", "Blista Compact"),
                           (VEH + "T_monsterb92body256a_BC", "Monster B"), (VEH + "T_streakcbody128_BC", "Streak carriage"),
                           (VC + "Vehicle/T_sabretur868bit128_sabretur_BC", "Sabre Turbo"),
                           (VC + "Vehicle/T_Was_scrpyd_engine_BC", None), (T3 + "Vehicles/T_subextfront64_BC", "Subway"),
                           (TEX.replace("Tilables", "Misc") + "T_dodo92body8bit256_BC", "Dodo"),
                           (TEX.replace("Tilables", "Misc") + "T_freight_crate1_BC", None), (TEX + "T_sphinxbody01_128_BC", None),
                           ("Gameface/Content/SanAndreas/UI/Textures/T_vehicle_direction_BC", None)):
            check(vehicle_of(path) == want, f"{path.rsplit('/', 1)[-1]}: {want}")
        for pid, pk in H.load_packs().items():
            if pid not in ("sa-hd-1", "sa-hd-2"):
                check(not any(vehicle_of(x) for x in pk["textures"]), f"{pid}: no vehicles in the recipe")
        r = c.post(S + "/forget", json={"game": "sa", "path": A})
        st = c.get("/api/gta/hdtex/status").json()
        check(r.status_code == 200 and not any(p["id"] == "sa-hd-own" for p in st["packs"]), "forget a pick")
    finally:
        (H.PACK_DIR / "test-hd.json").unlink(missing_ok=True)
        srv.shutdown()

    print("\n" + ("ALL OK" if not fails else f"{len(fails)} FAILED"))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
