"""Subplugin GTA Trilogy: HD-textures. Texturepakketten die textures van de game groter en scherper maken (AI-opschaling),
geïnstalleerd als één eigen pak-mod in ~mods.

Een pakket is een RECEPT (plugins/gta_hdtex_packs/<id>.json): welke textures, hoeveel keer groter en met welk model.
Het recept bevat geen beelden van de game, alleen paden. De beelden komen op één van twee manieren:
  - Lokaal maken: ModLab leest elke texture uit de paks van de game zelf, schaalt hem op via de AI-worker
    (upscaler/, Real-ESRGAN) en bewaart de PNG op de server. Hervatbaar: wat klaar is, blijft.
  - Downloaden of importeren: een kant-en-klaar pakket (zip met manifest.json + images/*.png) van een downloadlink die
    de beheerder instelt, of een zip die je uploadt. ModLab neemt alleen beelden over die in het recept staan en
    controleert bij het installeren de grootte. De ModLab-repo en -releases bevatten zelf nooit beelden van de game.
'Exporteren' maakt van de lokaal gemaakte beelden zo'n zip, om op een eigen plek te bewaren of te delen.

Installeren: voor elke texture met een beeld leest ModLab .uasset/.uexp/.ubulk uit de basis-paks, schrijft de texture op
de nieuwe grootte (plugins/ue4tex.rebuild: zelfde pixelformaat, alle mips opnieuw, .uasset bijgewerkt) en zet alles in
één ongecomprimeerde pak in ~mods. Altijd met back-up, geweigerd als de game draait; aan/uit en verwijderen zoals bij
de andere GTA-mods. Borden en tekst zitten niet in het eerste pakket: AI maakt vervormde letters niet leesbaar.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

from fastapi import File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T
from plugins import ue4pak
from plugins import ue4tex as X

ID = "gta_hdtex"
NAME = "GTA HD-textures"
SCRIPT = ""
OPS = []

PACK_DIR = Path(__file__).resolve().parent / "gta_hdtex_packs"
PATH_RE = re.compile(r"Gameface/Content/[A-Za-z0-9_/ .-]+")
MAX_FILE = 256 << 20          # grootste .uexp/.ubulk die ModLab inleest
MAX_ZIP = 8 << 30             # grootste pakket-zip (download of upload)
MAX_IMAGE = 64 << 20          # grootste PNG in een pakket
MAX_SIDE = 4096               # nieuwe textures worden hoogstens zo groot
WAIT_POLL_S = 60              # AI-worker weg (game gestart, buiten zijn uren): zo vaak opnieuw proberen
WAIT_MAX_S = 24 * 3600        # en hoogstens zo lang wachten, daarna stopt de taak


def load_packs():
    """{id: recept} uit plugins/gta_hdtex_packs/*.json (alleen paden en instellingen, geen beelden)."""
    out = {}
    for p in sorted(PACK_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if not re.fullmatch(r"[a-z0-9-]{1,40}", d.get("id", "")) or d.get("game") not in T.GAMES:
            continue
        paths = [x for x in d.get("textures", []) if PATH_RE.fullmatch(x) and ".." not in x.split("/")]
        if not paths or int(d.get("scale", 0)) not in (2, 4):
            continue
        d["textures"] = paths
        out[d["id"]] = d
    return out


def image_name(path: str) -> str:
    """Bestandsnaam van het beeld van een texture (in de datamap en in een pakket-zip)."""
    return path.replace("/", "__") + ".png"


def target_size(info: dict, scale: int):
    w, h = info["width"] * scale, info["height"] * scale
    while max(w, h) > MAX_SIDE:
        w, h = max(1, w // 2), max(1, h // 2)
    return w, h


def tiles(img) -> tuple[bool, bool]:
    """Herhaalt de texture zich (muur, grond), per richting (links-rechts, boven-onder)? Dan sluiten de
    tegenoverliggende randen aan zoals gewone buurpixels. Sommige textures herhalen maar in één richting."""
    import numpy as np
    a = np.asarray(img.convert("RGB"), dtype=np.int16)
    if a.shape[0] < 4 or a.shape[1] < 4:
        return False, False
    x_across = np.abs(a[:, 0] - a[:, -1]).mean()
    x_inside = (np.abs(a[:, 0] - a[:, 1]).mean() + np.abs(a[:, -1] - a[:, -2]).mean()) / 2
    y_across = np.abs(a[0] - a[-1]).mean()
    y_inside = (np.abs(a[0] - a[1]).mean() + np.abs(a[-1] - a[-2]).mean()) / 2
    return bool(x_across <= max(1.0, x_inside) * 2.5), bool(y_across <= max(1.0, y_inside) * 2.5)


def padded(img, pad):
    """Rand van pad pixels erbij voor het opschalen: per richting rondom herhaald als de texture in die richting
    tegelt (geen naden), anders gespiegeld. Na het opschalen gaat de rand er weer af."""
    import numpy as np
    from PIL import Image
    a = np.asarray(img.convert("RGBA"))
    wx, wy = tiles(img)
    a = np.pad(a, ((0, 0), (pad, pad), (0, 0)), mode="wrap" if wx else "symmetric")
    a = np.pad(a, ((pad, pad), (0, 0), (0, 0)), mode="wrap" if wy else "symmetric")
    return Image.fromarray(a)


class _LocalFile:
    """Kleine adapter zodat G.copy een lokaal bestand als bron kan gebruiken."""

    def __init__(self, path):
        self.path = Path(path)

    def open(self, rel):
        return open(self.path, "rb")


def register(app, C):
    root = C.DATA / "gta" / "hdtex"
    root.mkdir(parents=True, exist_ok=True)
    PACKS = load_packs()
    lock = threading.Lock()
    job = {"running": False}

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def pack(pid):
        if pid not in PACKS:
            raise HTTPException(404, "onbekend texturepakket")
        return PACKS[pid]

    def pdir(pid):
        d = root / pid
        (d / "images").mkdir(parents=True, exist_ok=True)
        return d

    def load_json(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def save_json(p, obj):
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps(obj, indent=1))
        tmp.replace(p)

    def state(pid):
        return load_json(pdir(pid) / "state.json", {})

    def ready(pid):
        """Paden van het recept waarvan een beeld klaarstaat."""
        have = {p.name for p in (pdir(pid) / "images").glob("*.png")}
        return [x for x in pack(pid)["textures"] if image_name(x) in have]

    def busy():
        if job.get("running"):
            raise HTTPException(409, "er loopt al een texturetaak")

    def start(label, pid, fn):
        busy()
        job.clear()
        job.update({"running": True, "kind": label, "pack": pid, "done": 0, "total": 0, "errors": 0,
                    "started": time.time(), "error": None, "note": ""})

        def run():
            try:
                fn()
            except HTTPException as e:
                job["error"] = str(e.detail)
            except Exception as e:      # noqa: BLE001 - melden in de status, niet de server laten vallen
                job["error"] = f"{type(e).__name__}: {str(e)[:200]}"
            finally:
                job["running"] = False
                job["finished"] = time.time()
        threading.Thread(target=run, daemon=True).start()
        return dict(job)

    # ------------------------------------------------------------------ de game lezen
    class GameTextures:
        """Opent de basis-paks (niet ~mods) en leest per texture .uasset/.uexp/.ubulk; een latere pak wint."""

        def __init__(self, k):
            a = api()
            self.f = f = a.fs()
            self.g = g = a.game(k, f)
            d = f.find(G.join(g["path"], T.PAKS))
            names = sorted(((e.name, e.size) for e in (f.listdir(d) if d else [])
                            if not e.is_dir and e.name.lower().endswith(".pak")), key=lambda x: x[0].lower())
            if not names:
                raise HTTPException(404, "basis-pak niet gevonden")
            self.handles, self.paks = [], []
            for name, size in names:
                h = f.open(G.join(d, name))
                self.handles.append(h)
                try:
                    self.paks.append(ue4pak.Pak(h, size))
                except ue4pak.PakError:
                    continue

        def files(self, path):
            """{'uasset': bytes, 'uexp': bytes, 'ubulk': bytes|None, 'paths': {ext: pad in de pak}} of None."""
            for p in reversed(self.paks):
                e = p.entries.get((path + ".uexp").lower())
                if not e:
                    continue
                out, paths = {}, {}
                for ext in ("uasset", "uexp", "ubulk"):
                    x = p.entries.get(f"{path}.{ext}".lower())
                    if x:
                        out[ext] = p.read(x.path, limit=MAX_FILE)
                        paths[ext] = x.path
                if "uasset" not in out:
                    return None
                out.setdefault("ubulk", None)
                out["paths"] = paths
                return out
            return None

        def close(self):
            for h in self.handles:
                h.close()

    # ------------------------------------------------------------------ AI-opschaling (zelfde worker als FH6 Textures)
    def worker():
        url = C.ai.worker_url() if getattr(C, "ai", None) else ""
        if not url:
            raise HTTPException(400, "AI-opschaling is niet ingesteld: zet de AI-worker aan op de AI-pagina "
                                     "(onderdeel Textures), of download een kant-en-klaar pakket")
        return url.rstrip("/")

    def upscale(img, scale):
        """RGB via de AI-worker, alfa met Lanczos. -> PIL RGBA van precies scale x de grootte."""
        import requests
        from PIL import Image
        from plugins.ai_core import worker_headers
        url = worker()
        pad = min(16, img.width, img.height)
        src = padded(img, pad)
        buf = io.BytesIO()
        src.convert("RGB").save(buf, "PNG")
        with C.ai.gpu_gate("textures"):
            try:
                r = requests.post(url + "/upscale", files={"image": ("in.png", buf.getvalue(), "image/png")},
                                  data={"scale": str(scale)}, timeout=900, headers=worker_headers())
            except Exception as e:
                raise HTTPException(502, f"AI-worker niet bereikbaar: {type(e).__name__}: {str(e)[:160]}")
        if r.status_code != 200:
            raise HTTPException(502, f"AI-worker gaf {r.status_code}: {r.text[:200]}")
        out = Image.open(io.BytesIO(r.content)).convert("RGB")
        big = (src.width * scale, src.height * scale)
        if out.size != big:
            out = out.resize(big, Image.LANCZOS)
        size = (img.width * scale, img.height * scale)
        out = out.crop((pad * scale, pad * scale, pad * scale + size[0], pad * scale + size[1])).convert("RGBA")
        out.putalpha(src.getchannel("A").resize(big, Image.LANCZOS)
                     .crop((pad * scale, pad * scale, pad * scale + size[0], pad * scale + size[1])))
        return out

    def upscale_waiting(img, scale):
        """upscale(), maar is de AI-worker even weg (game gestart op de game-pc, buiten zijn uren, GPU-venster
        dicht, GPU bezet), dan wachten en opnieuw proberen in plaats van de hele taak te laten vallen.
        -> (beeld, er werd gewacht) of (None, ...) als de taak gestopt werd of te lang wachtte."""
        since = None
        while True:
            try:
                out = upscale(img, scale)
                if since is not None:
                    job["note"] = ""
                    job.pop("waiting", None)
                    job["waited_s"] = job.get("waited_s", 0) + time.time() - since
                return out, since is not None
            except HTTPException as e:
                if e.status_code not in (502, 503):
                    raise
                since = since or time.time()
                job["note"] = "wacht op de AI-worker"
                job["waiting"] = {"since": since, "reason": str(e.detail)[:200]}
                if time.time() - since > WAIT_MAX_S:
                    raise HTTPException(503, f"AI-worker al {int(WAIT_MAX_S // 3600)} uur weg: {e.detail}")
                end = time.time() + WAIT_POLL_S
                while time.time() < end:
                    if job.get("stop"):
                        job["note"] = "gestopt"
                        return None, True
                    time.sleep(1)

    def make_local(pid):
        """Elke texture van het recept die nog geen beeld heeft: uit de game lezen, opschalen, als PNG bewaren."""
        pk = pack(pid)
        d = pdir(pid) / "images"
        todo = [x for x in pk["textures"] if not (d / image_name(x)).is_file()]
        job["total"], job["done"] = len(pk["textures"]), len(pk["textures"]) - len(todo)
        if not todo:
            return
        worker()
        gt = GameTextures(pk["game"])
        try:
            for path in todo:
                if job.get("stop"):
                    job["note"] = "gestopt"
                    break
                try:
                    fl = gt.files(path)
                    if not fl:
                        raise X.TexError("niet in de game")
                    info = X.parse(fl["uexp"], len(fl["ubulk"]) if fl["ubulk"] else None)
                    img = X.decode(fl["uexp"], info, fl["ubulk"], 0)
                    big, waited = upscale_waiting(img, int(pk["scale"]))
                    if big is None:
                        break
                    if waited:   # na uren wachten de game-bestanden opnieuw openen (SMB kan intussen weg zijn)
                        gt.close()
                        gt = GameTextures(pk["game"])
                    tmp = d / (image_name(path) + ".part")
                    big.save(tmp, "PNG")
                    tmp.replace(d / image_name(path))
                except (X.TexError, ue4pak.PakError) as e:
                    job["errors"] += 1
                    job["last_error"] = f"{path.rsplit('/', 1)[-1]}: {e}"
                job["done"] += 1
        finally:
            gt.close()

    # ------------------------------------------------------------------ pakket-zip (download, upload, export)
    def take_zip(pid, zpath):
        """Beelden uit een pakket-zip overnemen: alleen namen die in het recept staan, alleen PNG's."""
        from PIL import Image
        pk = pack(pid)
        want = {image_name(x): x for x in pk["textures"]}
        d = pdir(pid) / "images"
        n = skipped = 0
        try:
            z = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            raise HTTPException(400, "geen geldig texturepakket (zip)")
        with z:
            try:
                man = json.loads(z.read("manifest.json"))
            except (KeyError, ValueError):
                raise HTTPException(400, "texturepakket zonder geldige manifest.json")
            if man.get("pack") != pid:
                raise HTTPException(400, f"dit pakket hoort bij '{man.get('pack')}', niet bij '{pid}'")
            members = [i for i in z.infolist() if i.filename.startswith("images/")]
            job["total"] = len(members)
            for i in members:
                name = i.filename[len("images/"):]
                if name not in want or i.file_size > MAX_IMAGE:
                    skipped += 1
                    continue
                data = z.read(i)
                try:
                    with Image.open(io.BytesIO(data)) as im:
                        if im.format != "PNG" or max(im.size) > MAX_SIDE:
                            raise ValueError
                except Exception:
                    skipped += 1
                    continue
                tmp = d / (name + ".part")
                tmp.write_bytes(data)
                tmp.replace(d / name)
                n += 1
                job["done"] = n
        job["note"] = f"{n} beelden overgenomen" + (f", {skipped} overgeslagen" if skipped else "")
        return n

    def download(pid, url):
        import requests
        if not re.match(r"https?://", url or ""):
            raise HTTPException(400, "downloadlink moet met http:// of https:// beginnen")
        tmp = pdir(pid) / "download.zip"
        try:
            from plugins.netsafe import public_get
            with public_get(url, timeout=60) as r:     # alleen publieke adressen, ook na een doorverwijzing
                if r.status_code != 200:
                    raise HTTPException(502, f"download gaf {r.status_code}")
                n = 0
                with open(tmp, "wb") as out:
                    for b in r.iter_content(1 << 20):
                        n += len(b)
                        if n > MAX_ZIP:
                            raise HTTPException(400, "pakket is groter dan 8 GB")
                        out.write(b)
                        job["note"] = f"downloaden: {n >> 20} MB"
            take_zip(pid, tmp)
        except requests.RequestException as e:
            raise HTTPException(502, f"download mislukt: {type(e).__name__}")
        finally:
            tmp.unlink(missing_ok=True)

    # ------------------------------------------------------------------ ~mods
    def mod_files(f, g):
        if not g.get("mods"):
            return []
        return [(e.name, e.size) for e in f.listdir(g["mods"])
                if not e.is_dir and e.name.lower().endswith((".pak", ".pak.off"))]

    def mod_state(pk, files):
        low = {n.lower(): n for n, _ in files}
        on, off = low.get(pk["pak"].lower()), low.get((pk["pak"] + ".off").lower())
        return {"installed": bool(on or off), "enabled": bool(on), "file": on or off}

    def install_run(pid):
        pk = pack(pid)
        a = api()
        f = a.fs()
        g = a.game(pk["game"], f)
        paths = ready(pid)
        d = pdir(pid)
        job["total"] = len(paths)
        rt = a.root(f)
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        rel_mods = mods[len(rt):].lstrip("/")
        a.refuse_if_running(f, g)
        gt = GameTextures(pk["game"])
        tmp = d / "build.pak"
        done, skipped = [], {}
        try:
            from PIL import Image
            built = {}
            for path in paths:
                try:
                    fl = gt.files(path)
                    if not fl:
                        raise X.TexError("niet in de game")
                    info = X.parse(fl["uexp"], len(fl["ubulk"]) if fl["ubulk"] else None)
                    with Image.open(d / "images" / image_name(path)) as im:
                        img = im.convert("RGBA")
                    want = target_size(info, int(pk["scale"]))
                    if img.size != want:
                        if img.size[0] * info["height"] != img.size[1] * info["width"]:
                            raise X.TexError(f"beeld {img.size[0]}x{img.size[1]} past niet bij de texture")
                        img = img.resize(want, Image.LANCZOS)
                    nu, nx, nb = X.rebuild(fl["uasset"], fl["uexp"], info, img, fl["ubulk"])
                    p = fl["paths"]
                    stem = d / "build" / image_name(path)
                    stem.parent.mkdir(exist_ok=True)
                    for ext, data in (("uasset", nu), ("uexp", nx), ("ubulk", nb)):
                        if data is not None:
                            q = stem.with_suffix("." + ext)
                            q.write_bytes(data)
                            built[p.get(ext) or f"{path}.{ext}"] = q
                    done.append(path)
                except (X.TexError, ue4pak.PakError, OSError) as e:
                    why = str(e)[:80]
                    skipped[why] = skipped.get(why, 0) + 1
                job["done"] += 1
            if not built:
                raise HTTPException(409, "geen enkele texture kon geschreven worden")
            job["note"] = "pak bouwen"
            with open(tmp, "wb") as out:
                nbytes = ue4pak.write_pak({k: (lambda q=v: q.read_bytes()) for k, v in built.items()}, out=out)
        finally:
            gt.close()
            shutil.rmtree(d / "build", ignore_errors=True)
        try:
            with lock:
                a.refuse_if_running(f, g)
                ms = mod_state(pk, mod_files(f, g))
                man = a.backup([G.join(rel_mods, pk["pak"]), G.join(rel_mods, pk["pak"] + ".off")],
                               f"{g['name']}: HD-textures installeren")
                job["note"] = "naar de game kopiëren"
                G.copy(_LocalFile(tmp), "", f, G.join(mods, pk["pak"]))
                if ms["file"] and ms["file"].lower().endswith(".off"):
                    f.remove(G.join(mods, ms["file"]))
        finally:
            tmp.unlink(missing_ok=True)
        s = state(pid)
        s["installed"] = {"at": time.time(), "textures": len(done), "skipped": skipped, "bytes": nbytes,
                          "backup": man["id"]}
        save_json(d / "state.json", s)
        job["note"] = f"{len(done)} textures geïnstalleerd"

    # ------------------------------------------------------------------ API
    @app.get("/api/gta/hdtex/status")
    def status():
        out = {"packs": [], "job": dict(job)}
        order = {"sa": 0, "vc": 1, "gta3": 2}   # San Andreas first, then Vice City and GTA III
        for pid, pk in sorted(PACKS.items(), key=lambda kv: (order.get(kv[1]["game"], 9), kv[0])):
            s = state(pid)
            out["packs"].append({"id": pid, "game": pk["game"], "name": pk.get("name"),
                                 "description": pk.get("description"), "scale": pk["scale"], "model": pk.get("model"),
                                 "textures": len(pk["textures"]), "ready": len(ready(pid)),
                                 "download_url": s.get("download_url", ""), "installed": s.get("installed")})
        return out

    @app.get("/api/gta/hdtex/{pid}/mod")
    def mod_status(pid: str):
        pk = pack(pid)
        a = api()
        f = a.fs()
        g = a.game(pk["game"], f)
        return {**mod_state(pk, mod_files(f, g)), "running": bool(a.running(f, g))}

    @app.post("/api/gta/hdtex/{pid}/config")
    def config(pid: str, body: dict):
        pack(pid)
        url = (body.get("download_url") or "").strip()
        if url and not re.match(r"https?://\S+$", url):
            raise HTTPException(400, "downloadlink moet met http:// of https:// beginnen")
        if url:
            from plugins.netsafe import check_public_url
            check_public_url(url)
        s = state(pid)
        s["download_url"] = url
        save_json(pdir(pid) / "state.json", s)
        return {"download_url": url}

    @app.post("/api/gta/hdtex/{pid}/prepare")
    def prepare(pid: str, body: dict):
        """source: 'auto' (standaard: downloadlink als die ingesteld is, anders lokaal maken), 'download' of 'local'."""
        pack(pid)
        src = body.get("source") or "auto"
        url = state(pid).get("download_url", "")
        if src == "download" or (src == "auto" and url):
            if not url:
                raise HTTPException(400, "geen downloadlink ingesteld")
            return start("download", pid, lambda: download(pid, url))
        return start("local", pid, lambda: make_local(pid))

    @app.post("/api/gta/hdtex/stop")
    def stop():
        if job.get("running"):
            job["stop"] = True
        return dict(job)

    @app.post("/api/gta/hdtex/{pid}/import")
    async def import_zip(pid: str, file: UploadFile = File(...)):
        pack(pid)
        busy()
        tmp = pdir(pid) / "upload.zip"
        n = 0
        with open(tmp, "wb") as out:
            while b := await file.read(1 << 20):
                n += len(b)
                if n > MAX_ZIP:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    raise HTTPException(400, "pakket is groter dan 8 GB")
                out.write(b)

        def run():
            try:
                take_zip(pid, tmp)
            finally:
                tmp.unlink(missing_ok=True)
        return start("import", pid, run)

    @app.get("/api/gta/hdtex/{pid}/export")
    def export(pid: str):
        """Zip van de beelden die klaarstaan (manifest.json + images/*.png), om op een eigen plek te bewaren."""
        pk = pack(pid)
        busy()
        paths = ready(pid)
        if not paths:
            raise HTTPException(409, "nog geen beelden om te exporteren")
        out = pdir(pid) / f"{pid}.zip"
        man = {"pack": pid, "version": pk.get("version", 1), "scale": pk["scale"], "model": pk.get("model"),
               "created": time.strftime("%Y-%m-%d"), "textures": len(paths)}
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            z.writestr("manifest.json", json.dumps(man, indent=1))
            for p in paths:
                z.write(pdir(pid) / "images" / image_name(p), "images/" + image_name(p))
        return FileResponse(out, filename=f"modlab-{pid}.zip", media_type="application/zip")

    @app.get("/api/gta/hdtex/{pid}/preview.png")
    def preview(pid: str, path: str = "", max: int = 512):
        """Het opgeschaalde beeld van één texture (verkleind tot max)."""
        from PIL import Image
        pk = pack(pid)
        if path not in pk["textures"]:
            raise HTTPException(404, "texture staat niet in dit pakket")
        p = pdir(pid) / "images" / image_name(path)
        if not p.is_file():
            raise HTTPException(404, "nog geen beeld")
        with Image.open(p) as im:
            im = im.convert("RGBA")
            im.thumbnail((min(max, 2048), min(max, 2048)))
            buf = io.BytesIO()
            im.save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/gta/hdtex/{pid}/list")
    def listing(pid: str):
        pk = pack(pid)
        have = set(ready(pid))
        return {"textures": [{"path": x, "ready": x in have} for x in pk["textures"]]}

    @app.get("/api/gta/hdtex/job")
    def job_status():
        return dict(job)

    @app.post("/api/gta/hdtex/{pid}/install")
    def install(pid: str, body: dict):
        """dry_run (standaard true) = het plan."""
        pk = pack(pid)
        a = api()
        f = a.fs()
        g = a.game(pk["game"], f)
        files = mod_files(f, g)
        plan = {"pak": pk["pak"], "textures": len(ready(pid)), "of": len(pk["textures"]),
                "mod": mod_state(pk, files), "running": bool(a.running(f, g))}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if not plan["textures"]:
            raise HTTPException(409, "nog geen beelden: eerst maken, downloaden of importeren")
        a.refuse_if_running(f, g)
        return {"dry_run": False, **plan, "job": start("install", pid, lambda: install_run(pid))}

    @app.post("/api/gta/hdtex/{pid}/toggle")
    def toggle(pid: str, body: dict):
        pk = pack(pid)
        a = api()
        f = a.fs()
        g = a.game(pk["game"], f)
        ms = mod_state(pk, mod_files(f, g))
        if not ms["installed"]:
            raise HTTPException(404, "HD-textures zijn niet geïnstalleerd")
        want = bool(body.get("enabled"))
        if want != ms["enabled"]:
            a.refuse_if_running(f, g)
            f.rename(G.join(g["mods"], ms["file"]), G.join(g["mods"], pk["pak"] if want else pk["pak"] + ".off"))
        return mod_state(pk, mod_files(f, g))

    @app.post("/api/gta/hdtex/{pid}/uninstall")
    def uninstall(pid: str, body: dict):
        pk = pack(pid)
        a = api()
        f = a.fs()
        g = a.game(pk["game"], f)
        ms = mod_state(pk, mod_files(f, g))
        plan = {"remove": ms["file"], "running": bool(a.running(f, g))}
        if body.get("dry_run", True) or not ms["file"]:
            return {"dry_run": bool(body.get("dry_run", True)), **plan, "removed": None}
        busy()
        with lock:
            a.refuse_if_running(f, g)
            rt = a.root(f)
            rel = G.join(g["mods"][len(rt):].lstrip("/"), ms["file"])
            bid = a.backup([rel], f"{g['name']}: HD-textures verwijderen")["id"]
            f.remove(G.join(g["mods"], ms["file"]))
            s = state(pid)
            s.pop("installed", None)
            save_json(pdir(pid) / "state.json", s)
        return {"dry_run": False, **plan, "removed": ms["file"], "backup": bid}
