"""Subplugin GTA Trilogy: HD-textures. Texturepakketten die textures van de game groter en scherper maken (AI-opschaling),
geïnstalleerd als één eigen pak-mod in ~mods.

Een pakket is een RECEPT (plugins/gta_hdtex_packs/<id>.json): welke textures en hoeveel keer groter.
Het recept bevat geen beelden van de game, alleen paden. Het AI-model kies je op de AI-pagina; per beeld staat in
models.json met welk model het gemaakt is. Voertuigen zitten niet in de pakketten met grote textures: die maak je per
voertuig (plugins/gta_hdtex_vehicles.py), in het pakket 'eigen keuze'. De beelden komen op één van twee manieren:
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
from plugins import gta_texcolour as K
from plugins import gta_trilogy as T
from plugins import gta_hdtex_vehicles as V
from plugins import ue4pak
from plugins import ue4tex as X
from plugins.inputs import text, whole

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
OWN_PAK = "969-ModLab-HDTextures-Own_P.pak"   # pakket "eigen keuze": losse textures, één voor één opgeschaald
HD_PAK_RE = re.compile(r"\d+-ModLab-(HDTextures|Relief)[^/]*_P\.pak", re.I)   # onze eigen texturepaks (geen "andere mod")
CACHE_S = 120                 # index van de game en van ~mods zo lang bewaren (SMB lezen is traag)
GAME_NAMES = {"sa": "San Andreas", "vc": "Vice City", "gta3": "GTA III"}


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


def suggest(info: dict) -> int:
    """Scale up to the 2048 px that the game shows at most; 0 = large enough already."""
    side = max(info["width"], info["height"])
    return 4 if side <= 512 else 2 if side <= 1024 else 0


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
    own_lock = threading.Lock()     # own picks and models.json: read, change and write in one go
    job = {"running": False}
    cache = {}

    # ------------------------------------------------------------------ pakket "eigen keuze" (één voor één)
    def own_id(game):
        return f"{game}-hd-own"

    def own_file(game):
        d = root / "own"
        d.mkdir(exist_ok=True)
        return d / f"{game}.json"

    def own_load(game):
        """Recept van de losse textures die de gebruiker zelf koos; staat in de datamap, niet in de repo."""
        d = load_json(own_file(game), {})
        scales = {k: int(v) for k, v in (d.get("scales") or {}).items()
                  if PATH_RE.fullmatch(k) and ".." not in k.split("/") and int(v) in (2, 4)}
        gn = GAME_NAMES.get(game, game)
        PACKS[own_id(game)] = {
            "id": own_id(game), "game": game, "version": 1, "own": True,
            "name": {"nl": f"{gn} HD · eigen keuze", "en": f"{gn} HD · your own picks"},
            "description": {"nl": "Losse textures die je zelf één voor één opschaalde onder 'Eén texture'.",
                            "en": "Single textures you upscaled yourself, one by one, under 'One texture'."},
            "scale": 2, "scales": scales, "pak": OWN_PAK, "textures": sorted(scales)}
        if not scales:
            PACKS.pop(own_id(game), None)

    def own_save(game, scales):
        save_json(own_file(game), {"scales": scales})
        own_load(game)

    def own_add(game, path, scale):
        with own_lock:
            own_save(game, {**PACKS.get(own_id(game), {}).get("scales", {}), path: scale})

    def scale_of(pk, path):
        return int((pk.get("scales") or {}).get(path, pk["scale"]))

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

    for _g in T.GAMES:
        own_load(_g)

    def state(pid):
        return load_json(pdir(pid) / "state.json", {})

    def ready(pid):
        """Paden van het recept waarvan een beeld klaarstaat."""
        have = {p.name for p in (pdir(pid) / "images").glob("*.png")}
        return [x for x in pack(pid)["textures"] if image_name(x) in have]

    # which AI model made an image: the worker says so per image, the recipe cannot know it
    def models_of(pid):
        return load_json(pdir(pid) / "models.json", {})

    def note_model(pid, names, model):
        """Remember the model for these image names; without a model the old note goes, the image is a new one."""
        with own_lock:
            d = models_of(pid)
            for n in names:
                if model:
                    d[n] = str(model)[:120]
                else:
                    d.pop(n, None)
            save_json(pdir(pid) / "models.json", d)

    def model_counts(pid, paths):
        """{model: number of ready images}; "" = made before ModLab kept this, or imported without it."""
        d, out = models_of(pid), {}
        for x in paths:
            m = d.get(image_name(x), "")
            out[m] = out.get(m, 0) + 1
        return out

    def worker_model():
        """File name of the model the worker has now, "" if it does not say."""
        from plugins.ai_core import worker_health
        try:
            m = worker_health(worker())["info"].get("model") or ""
        except Exception:       # noqa: BLE001 - only a note next to the image, never a reason to stop
            return ""
        return Path(str(m).replace("\\", "/")).stem

    def save_image(pid, path, big, model):
        d = pdir(pid) / "images"
        tmp = d / (image_name(path) + ".part")
        big.save(tmp, "PNG")
        tmp.replace(d / image_name(path))
        note_model(pid, [image_name(path)], model)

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
        """Opent de basis-paks (of met mods=True de andere mods in ~mods, zonder onze HD-paks) en leest per texture
        .uasset/.uexp/.ubulk; een latere pak wint."""

        def __init__(self, k, mods=False):
            a = api()
            self.f = f = a.fs()
            self.g = g = a.game(k, f)
            d = g.get("mods") if mods else f.find(G.join(g["path"], T.PAKS))
            names = sorted(((e.name, e.size) for e in (f.listdir(d) if d else [])
                            if not e.is_dir and e.name.lower().endswith(".pak")
                            and not (mods and HD_PAK_RE.fullmatch(e.name))), key=lambda x: x[0].lower())
            if not names and not mods:
                raise HTTPException(404, "basis-pak niet gevonden")
            self.handles, self.paks, self.names = [], [], []
            for name, size in names:
                h = f.open(G.join(d, name))
                self.handles.append(h)
                try:
                    self.paks.append(ue4pak.Pak(h, size))
                    self.names.append(name)
                except ue4pak.PakError:
                    continue

        def textures(self):
            """{pad zonder extensie (kleine letters): (pad zoals in de pak, naam van de pak)} van elke texture."""
            out = {}
            for p, name in zip(self.paks, self.names):
                for k, e in p.entries.items():
                    if k.endswith(".uexp") and k.startswith("gameface/content/"):
                        out[k[:-5]] = (e.path[:-5], name)
            return out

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

    def cached(key, fn):
        hit = cache.get(key)
        if hit and time.time() - hit[0] < CACHE_S:
            return hit[1]
        val = fn()
        cache[key] = (time.time(), val)
        return val

    def index(game, mods=False):
        def build():
            gt = GameTextures(game, mods=mods)
            try:
                return gt.textures()
            finally:
                gt.close()
        return cached((game, mods), build)

    def overrides(game):
        """{pad (kleine letters): naam van de pak} voor textures die een andere mod in ~mods vervangt (bv. een
        GTA V-automod). Die schaalt ModLab niet op: de mod overschrijft ze toch."""
        try:
            return {k: v[1] for k, v in index(game, mods=True).items()}
        except HTTPException:
            raise
        except Exception:       # noqa: BLE001 - ~mods niet leesbaar: dan niets overslaan
            return {}

    # ------------------------------------------------------------------ AI-opschaling (zelfde worker als FH6 Textures)
    def worker():
        url = C.ai.worker_url("gta") if getattr(C, "ai", None) else ""
        if not url:
            raise HTTPException(400, "AI-opschaling is niet ingesteld: zet de AI-worker aan op de AI-pagina "
                                     "(onderdeel Textures), of download een kant-en-klaar pakket")
        return url.rstrip("/")

    def upscale(img, scale):
        """RGB via de AI-worker, alfa met Lanczos. -> PIL RGBA van precies scale x de grootte."""
        import requests
        from PIL import Image
        from plugins.ai_core import WORKER_KEY_MSG, worker_headers, worker_refused
        url = worker()
        pad = min(16, img.width, img.height)
        src = padded(img, pad)
        buf = io.BytesIO()
        src.convert("RGB").save(buf, "PNG")
        with C.ai.gpu_gate("textures", url=url):
            try:
                r = requests.post(url + "/upscale", files={"image": ("in.png", buf.getvalue(), "image/png")},
                                  data={"scale": str(scale)}, timeout=900, headers=worker_headers(url))
            except Exception as e:
                raise HTTPException(502, f"AI-worker niet bereikbaar: {type(e).__name__}: {str(e)[:160]}")
        if worker_refused(r):
            raise HTTPException(400, WORKER_KEY_MSG)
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

    def make_images(pid, game, todo, scale_for, made=None):
        """Read each texture from the game, upscale it and keep it as PNG in this pack. scale_for(path, info) gives the
        scale, 0 = leave it; made(path, scale) is called after each saved image."""
        worker()
        over = overrides(game)
        gt = GameTextures(game)
        try:
            for path in todo:
                if path.lower() in over:     # een andere mod vervangt deze texture: geen GPU-tijd aan verspillen
                    job["by_mod"] = job.get("by_mod", 0) + 1
                    job["done"] += 1
                    continue
                if job.get("stop"):
                    job["note"] = "gestopt"
                    break
                try:
                    fl = gt.files(path)
                    if not fl:
                        raise X.TexError("niet in de game")
                    info = X.parse(fl["uexp"], len(fl["ubulk"]) if fl["ubulk"] else None)
                    scale = scale_for(path, info)
                    if not scale:
                        job["big"] = job.get("big", 0) + 1
                        job["done"] += 1
                        continue
                    img = X.decode(fl["uexp"], info, fl["ubulk"], 0)
                    big, waited = upscale_waiting(img, scale)
                    if big is None:
                        break
                    if waited:   # na uren wachten de game-bestanden opnieuw openen (SMB kan intussen weg zijn)
                        gt.close()
                        gt = GameTextures(game)
                    save_image(pid, path, big, worker_model())
                    if made:
                        made(path, scale)
                except (X.TexError, ue4pak.PakError) as e:
                    job["errors"] += 1
                    job["last_error"] = f"{path.rsplit('/', 1)[-1]}: {e}"
                job["done"] += 1
        finally:
            gt.close()
        if job.get("note") != "gestopt":
            if job.get("by_mod"):
                job["note"] = f"{job['by_mod']} overgeslagen: vervangen door een andere mod"
            elif job.get("big"):
                job["note"] = f"{job['big']} overgeslagen: al groot genoeg"

    def make_local(pid):
        """Elke texture van het recept die nog geen beeld heeft."""
        pk = pack(pid)
        d = pdir(pid) / "images"
        todo = [x for x in pk["textures"] if not (d / image_name(x)).is_file()]
        job["total"], job["done"] = len(pk["textures"]), len(pk["textures"]) - len(todo)
        if todo:
            make_images(pid, pk["game"], todo, lambda path, info: scale_of(pk, path))

    # ------------------------------------------------------------------ voertuigen: per voertuig maken
    def vehicles(game):
        """{voertuig: [paden]} van alle kleurtextures van voertuigen in de game."""
        def build():
            out = {}
            for k, (path, _) in index(game).items():
                name = k.rsplit("/", 1)[-1]
                if name.startswith("t_") and name.endswith("_bc") and (v := V.vehicle_of(path)):
                    out.setdefault(v, []).append(path)
            return {v: sorted(p) for v, p in out.items()}
        return cached((game, "vehicles"), build)

    def ready_in(game):
        """{pad: pakket} van elke texture met een beeld in een pakket van deze game; eigen keuze gaat voor."""
        out = {}
        for pid in sorted((p for p, pk in list(PACKS.items()) if pk["game"] == game), key=lambda p: p != own_id(game)):
            for x in ready(pid):
                out.setdefault(x, pid)
        return out

    def adopt(game, path):
        """An image that a pack made when its recipe still held this vehicle: take it over instead of making it again."""
        for pid, pk in list(PACKS.items()):
            p = root / pid / "images" / image_name(path)
            if pk["game"] == game and not pk.get("own") and path not in pk["textures"] and p.is_file():
                model = models_of(pid).get(p.name, "")
                shutil.move(p, pdir(own_id(game)) / "images" / p.name)
                note_model(own_id(game), [p.name], model)
                own_add(game, path, pk["scale"])
                return True
        return False

    def make_vehicles(game, paths):
        have = ready_in(game)
        job["total"] = len(paths)
        todo = [x for x in paths if x not in have and not adopt(game, x)]
        job["done"] = len(paths) - len(todo)
        if todo:
            make_images(own_id(game), game, todo, lambda path, info: suggest(info),
                        made=lambda path, scale: own_add(game, path, scale))

    # ------------------------------------------------------------------ pakket-zip (download, upload, export)
    def take_zip(pid, zpath):
        """Beelden uit een pakket-zip overnemen: alleen namen die in het recept staan, alleen PNG's."""
        from PIL import Image
        pk = pack(pid)
        want = {image_name(x): x for x in pk["textures"]}
        d = pdir(pid) / "images"
        n = skipped = 0
        taken = {}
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
            models = man.get("models") if isinstance(man.get("models"), dict) else {}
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
                taken.setdefault(models.get(name) if isinstance(models.get(name), str) else "", []).append(name)
                n += 1
                job["done"] = n
        for model, names in taken.items():
            note_model(pid, names, model)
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
        over = overrides(pk["game"])
        gt = GameTextures(pk["game"])
        tmp = d / "build.pak"
        done, skipped = [], {}
        try:
            from PIL import Image
            built = {}
            for path in paths:
                try:
                    if path.lower() in over:
                        raise X.TexError("vervangen door een andere mod")
                    fl = gt.files(path)
                    if not fl:
                        raise X.TexError("niet in de game")
                    info = X.parse(fl["uexp"], len(fl["ubulk"]) if fl["ubulk"] else None)
                    with Image.open(d / "images" / image_name(path)) as im:
                        img = im.convert("RGBA")
                    want = target_size(info, scale_of(pk, path))
                    if img.size != want:
                        if img.size[0] * info["height"] != img.size[1] * info["width"]:
                            raise X.TexError(f"beeld {img.size[0]}x{img.size[1]} past niet bij de texture")
                        img = img.resize(want, Image.LANCZOS)
                    if path.lower().endswith("_bc"):        # a colour texture: with the colours of the game
                        old = X.decode(fl["uexp"], info, fl["ubulk"])
                        nu, nx, nb = K.rebuild(fl["uasset"], fl["uexp"], info, K.restore(img, old, tiles(old)), fl["ubulk"])
                    else:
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
            s, have = state(pid), ready(pid)
            out["packs"].append({"id": pid, "game": pk["game"], "name": pk.get("name"),
                                 "description": pk.get("description"), "scale": pk["scale"],
                                 "models": model_counts(pid, have),
                                 "textures": len(pk["textures"]), "ready": len(have),
                                 "download_url": s.get("download_url", ""), "installed": s.get("installed"),
                                 "own": bool(pk.get("own"))})
        return out

    # ------------------------------------------------------------------ één texture: zoeken, bekijken, opschalen
    def tex_path(path):
        path = text(path, "path").strip().strip("/")
        if not PATH_RE.fullmatch(path) or ".." in path.split("/"):
            raise HTTPException(400, "ongeldig texturepad")
        return path

    def tex_game(game):
        if text(game, "game") not in T.GAMES:
            raise HTTPException(400, "onbekende game")
        return game

    def recipes_of(game):
        out = {}
        for pid, pk in list(PACKS.items()):
            if pk["game"] == game and not pk.get("own"):
                for x in pk["textures"]:
                    out.setdefault(x.lower(), []).append(pid)
        return out

    @app.get("/api/gta/hdtex/tex/search")
    def tex_search(game: str, q: str = "", source: str = "all", limit: int = 60, vehicle: str = ""):
        """Textures van de game (kleur, T_..._BC) die bij de zoekwoorden passen. source: all, game (origineel) of
        mod (door een andere mod vervangen, bv. een GTA V-automod). vehicle: alleen de textures van dat voertuig."""
        game = tex_game(game)
        base, over = index(game), overrides(game)
        words = [w for w in q.lower().split() if w][:6]
        rec = recipes_of(game)
        own = PACKS.get(own_id(game), {}).get("scales", {})
        out, total = [], 0
        only = {x.lower() for x in vehicles(game).get(vehicle, [])} if vehicle else None
        for k in sorted(base):
            name = k.rsplit("/", 1)[-1]
            if not (name.startswith("t_") and name.endswith("_bc")):
                continue
            if only is not None and k not in only:
                continue
            if any(w not in k for w in words):
                continue
            src = over.get(k)
            if (source == "game" and src) or (source == "mod" and not src):
                continue
            total += 1
            if len(out) >= max(1, min(limit, 200)):
                continue
            path = base[k][0]
            pids = rec.get(k, [])
            out.append({"path": path, "mod": src, "packs": pids,
                        "ready": [p for p in pids if (pdir(p) / "images" / image_name(path)).is_file()],
                        "own": path in own})
        return {"textures": out, "total": total, "mods": sorted(set(over.values()))}

    def read_tex(game, path, from_mod=False):
        gt = GameTextures(game, mods=from_mod)
        try:
            fl = gt.files(path)
        finally:
            gt.close()
        if not fl:
            raise HTTPException(404, "texture niet gevonden in de mods" if from_mod else "texture niet gevonden in de game")
        try:
            info = X.parse(fl["uexp"], len(fl["ubulk"]) if fl["ubulk"] else None)
        except X.TexError as e:
            raise HTTPException(422, f"texture niet leesbaar: {e}")
        return fl, info

    @app.get("/api/gta/hdtex/tex/info")
    def tex_info(game: str, path: str):
        game, path = tex_game(game), tex_path(path)
        _, info = read_tex(game, path)
        own = PACKS.get(own_id(game), {}).get("scales", {})
        return {"path": path, "width": info["width"], "height": info["height"], "format": info.get("format"),
                "mod": overrides(game).get(path.lower()), "suggest": suggest(info),
                "own": own.get(path), "packs": recipes_of(game).get(path.lower(), [])}

    @app.get("/api/gta/hdtex/tex/original.png")
    def tex_original(game: str, path: str, max: int = 512, mod: bool = False):
        """Het origineel uit de game, of met mod=true de versie uit de andere mod die hem vervangt."""
        game, path = tex_game(game), tex_path(path)
        fl, info = read_tex(game, path, from_mod=mod)
        try:
            img = X.decode(fl["uexp"], info, fl["ubulk"], 0).convert("RGBA")
        except X.TexError as e:
            raise HTTPException(422, f"texture niet leesbaar: {e}")
        img.thumbnail((min(max, 2048), min(max, 2048)))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return Response(buf.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.post("/api/gta/hdtex/tex/upscale")
    def tex_upscale(body: dict):
        """Eén texture nu opschalen en bewaren in het pakket 'eigen keuze' van die game (installeren zoals elk pakket).
        Kan naast een lopende pakkettaak: de AI-worker neemt ze om beurten."""
        game, path = tex_game(body.get("game")), tex_path(body.get("path"))
        scale = whole(body.get("scale") or 0, "scale")
        if scale not in (2, 4):
            raise HTTPException(400, "kies 2x of 4x")
        mod = overrides(game).get(path.lower())
        if mod:
            raise HTTPException(409, f"deze texture komt uit de mod {mod}: die vervangt hem toch, opschalen heeft geen zin")
        worker()
        fl, info = read_tex(game, path)
        if max(info["width"], info["height"]) * scale > MAX_SIDE:
            raise HTTPException(400, f"te groot: hoogstens {MAX_SIDE} px na opschalen")
        try:
            img = X.decode(fl["uexp"], info, fl["ubulk"], 0)
        except X.TexError as e:
            raise HTTPException(422, f"texture niet leesbaar: {e}")
        big = upscale(img, scale)
        pid = own_id(game)
        save_image(pid, path, big, worker_model())
        own_add(game, path, scale)
        return {"pack": pid, "path": path, "scale": scale, "width": big.width, "height": big.height}

    @app.post("/api/gta/hdtex/tex/forget")
    def tex_forget(body: dict):
        """Een texture uit 'eigen keuze' halen (het beeld wordt gewist; wat al geïnstalleerd is, blijft tot je opnieuw
        installeert)."""
        game, path = tex_game(body.get("game")), tex_path(body.get("path"))
        pid = own_id(game)
        with own_lock:
            scales = dict(PACKS.get(pid, {}).get("scales", {}))
            if path not in scales:
                raise HTTPException(404, "staat niet in eigen keuze")
            scales.pop(path)
            (pdir(pid) / "images" / image_name(path)).unlink(missing_ok=True)
            own_save(game, scales)
        return {"pack": pid, "textures": len(scales)}

    @app.get("/api/gta/hdtex/vehicles")
    def vehicle_list(game: str):
        """Voertuigen van de game met hun aantal textures: ready = er is al een beeld (in welk pakket ook), mod = door een
        andere mod vervangen, dus nooit opgeschaald."""
        game = tex_game(game)
        over, have = overrides(game), ready_in(game)
        out = []
        for v, paths in vehicles(game).items():
            out.append({"id": v, "shared": v == V.SHARED, "textures": len(paths),
                        "ready": sum(x in have and x.lower() not in over for x in paths),
                        "mod": sum(x.lower() in over for x in paths)})
        return {"vehicles": sorted(out, key=lambda x: (not x["shared"], x["id"].lower()))}

    @app.post("/api/gta/hdtex/vehicles/make")
    def vehicle_make(body: dict):
        """Alle textures van de gekozen voertuigen opschalen (2x of 4x, tot 2048 px) in het pakket 'eigen keuze'."""
        game = tex_game(body.get("game"))
        want = body.get("vehicles")
        if not isinstance(want, list) or not want:
            raise HTTPException(400, "kies minstens één voertuig")
        known = vehicles(game)
        if any(not isinstance(v, str) or v not in known for v in want):
            raise HTTPException(404, "onbekend voertuig")
        worker()
        paths = [x for v in dict.fromkeys(want) for x in known[v]]
        return start("vehicles", own_id(game), lambda: make_vehicles(game, paths))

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
    def import_zip(pid: str, file: UploadFile = File(...)):
        pack(pid)
        busy()
        tmp = pdir(pid) / "upload.zip"
        n = 0
        with open(tmp, "wb") as out:
            while b := file.file.read(1 << 20):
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
        models = models_of(pid)
        man = {"pack": pid, "version": pk.get("version", 1), "scale": pk["scale"],
               "models": {n: models[n] for n in map(image_name, paths) if n in models},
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
