"""Subplugin GTA Trilogy: GTA V-automod. Een add-on-auto van GTA V (dlc.rpf) inlezen en klaarzetten als vervanging
van een auto in de Definitive Edition, zonder OpenIV.

Wat er gebeurt:
  1. Uploaden: de dlc.rpf (of een zip met een dlc.rpf erin) komt op de server. ModLab leest het archief zelf
     (plugins/gta5): bestandslijst, auto's uit vehicles.meta, naam uit global.gxt2, handling, model, texturen, geluid.
  2. Bekijken en uitpakken: elk bestand is te downloaden (zoals 'extract' in OpenIV), texturen als PNG of DDS, geluid
     als WAV, het model als .glb (Blender) met een voorbeeldplaatje.
  3. Kiezen welke auto van de game hij vervangt en toepassen:
       - naam, 'lijkt op' en beschrijving -> autolijst en modmenu (gta_carlist);
       - handling -> echte topsnelheid en massa (en als je wilt acceleratie, remmen, sturen) in gta_handling;
       - geluid -> de motorbank van die auto wordt gevuld uit de .awc van de mod (gta_bankfit + gta_audio);
       - model en texturen -> export (model.glb, texturen als PNG, manifest met botten en materialen) voor de
         Unreal-stap. De game leest alleen gecookte Unreal-bestanden: van .glb naar een auto-pak gaat via Blender en
         Unreal Engine 4.26; dat laatste stuk doet ModLab nog niet zelf.
     Met 'installeren' bouwt ModLab daarna meteen de handling- en geluid-pak in ~mods (met back-up).

Alleen archieven zonder versleuteling (zoals add-on-mods) en bestanden van GTA V Legacy. ModLab levert geen
modellen of geluiden mee: gebruik alleen mods die je mag gebruiken.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import threading
import time
import uuid
import zipfile

import numpy as np

from fastapi import File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from plugins import datafiles
from plugins import gta_handling as GH
from plugins import gta_names
from plugins import gta_trilogy as T
from plugins import fh6_gamefiles as G
from plugins import gta_cookkit as CK
from plugins import ue4asset
from plugins import ue4car
from plugins import ue4de
from plugins import ue4pak
from plugins import ue4pkg
from plugins.gta5 import awc, dlc, export, meta, rpf, rsc, texture
from plugins.inputs import number

ID = "gta_automod"
NAME = "GTA V-automod"
SCRIPT = ""
OPS = []

MAX_UPLOAD = 2 << 30
MAX_ZIP = 4 << 30
MAX_AWC = 200 << 20
# klank bij het nabouwen van een motorbank: (sleutel, min, max, standaard)
SOUND_LIMITS = (("engine_mix", 0.0, 1.0, 1.0), ("bass_db", 0.0, 12.0, 0.0), ("tame_db", 0.0, 18.0, 0.0),
                ("quiet_db", 0.0, 12.0, 0.0), ("crackle", 0.0, 1.0, 0.0))
THUMB = 160
PKG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.rpf")
MODEL_RE = re.compile(r"[a-z0-9_]{1,32}")
BANK_RE = re.compile(r"[A-Za-z0-9_/]{1,80}")
HANDLING_RANGE = {"real_kmh": (10, 600), **{x: GH.LIMITS[x] for x in ("mass", "accel", "brake", "steer")}}
ROOT_OF = {"gta3": "GTA3", "vc": "ViceCity", "sa": "SanAndreas"}
TEXT_EXT = {"meta", "xml", "txt", "dat", "ini", "cfg", "lua", "json", "ide", "ipl"}
VIEWS = {"front": (35.0, 16.0), "rear": (145.0, 18.0), "side": (90.0, 6.0), "top": (20.0, 70.0)}
DRIVE = {"F": ("voorwielaandrijving", "front-wheel drive"), "R": ("achterwielaandrijving", "rear-wheel drive"),
         "4": ("vierwielaandrijving", "all-wheel drive")}


def slug(s: str, fallback: str = "dlc") -> str:
    out = re.sub(r"[^A-Za-z0-9._-]+", "_", s or "").strip("._-")[:60]
    return out or fallback


def describe(car: dict) -> dict:
    """Korte beschrijving van de auto in beide talen, uit de handling van de mod."""
    h = car.get("handling") or {}
    nl, en = [], []
    if h.get("real_kmh"):
        nl.append(f"{h['real_kmh']} km/u")
        en.append(f"{h['real_kmh']} km/h")
    m = (h.get("values") or {}).get("fMass")
    if m:
        nl.append(f"{int(round(m))} kg")
        en.append(f"{int(round(m))} kg")
    if h.get("drive") in DRIVE:
        nl.append(DRIVE[h["drive"]][0])
        en.append(DRIVE[h["drive"]][1])
    if h.get("gears"):
        nl.append(f"{h['gears']} versnellingen")
        en.append(f"{h['gears']} gears")
    return {"nl": ", ".join(nl), "en": ", ".join(en)}


def real_name(car: dict) -> str:
    """'Merk Model' zoals de mod het noemt."""
    make, label = car.get("make") or "", car.get("label") or car["model"]
    return label if not make or label.lower().startswith(make.lower()) else f"{make} {label}"


def register(app, C):
    root = C.DATA / "gta" / "automod"
    pk, cache, exp = root / "packages", root / "cache", root / "export"
    for d in (pk, cache, exp):
        d.mkdir(parents=True, exist_ok=True)
    STATE = root / "state.json"
    lock = threading.Lock()         # toepassen en de eigen status
    heavy = threading.Lock()        # zwaar rekenwerk (plaatjes, export, miniaturen): één tegelijk
    for old in pk.glob(".*.part"):  # afgebroken uploads van een vorige start
        old.unlink(missing_ok=True)

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def load_json(p, default):
        try:
            return json.loads(p.read_text())
        except (OSError, ValueError):
            return default

    def save_json(p, obj):
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".part")
        tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
        tmp.replace(p)

    def pkg_path(name):
        if not PKG_RE.fullmatch(name or "") or not (pk / name).is_file():
            raise HTTPException(404, "pakket niet gevonden")
        return pk / name

    def cdir(name):
        d = cache / name[:-4]
        d.mkdir(parents=True, exist_ok=True)
        return d

    class Opened:
        """Geopend pakket: with Opened(naam) as p: ..."""

        def __init__(self, name):
            self.path = pkg_path(name)
            self.name = name

        def __enter__(self):
            self.h = open(self.path, "rb")
            try:
                return dlc.Package(self.h, self.name)
            except rpf.RpfError as e:
                self.h.close()
                raise HTTPException(400, str(e))

        def __exit__(self, *a):
            self.h.close()

    def guard(fn):
        """Leesfouten in een mod-bestand zijn fouten van de aanvraag (400), geen serverfout."""
        try:
            return fn()
        except (rpf.RpfError, rsc.RscError, awc.AwcError, meta.MetaError) as e:
            raise HTTPException(400, str(e))

    def summary(name):
        """Samenvatting van een pakket, bewaard naast de cache zolang het bestand niet verandert."""
        p = pkg_path(name)
        st = p.stat()
        key = [st.st_size, int(st.st_mtime)]
        sp = cdir(name) / "summary.json"
        c = load_json(sp, {})
        if c.get("key") == key:
            return c["summary"]
        with Opened(name) as pkg:
            s = guard(pkg.summary)
        s["size"] = st.st_size
        save_json(sp, {"key": key, "summary": s})
        return s

    def car_of(pkg, model):
        if not MODEL_RE.fullmatch((model or "").lower()):
            raise HTTPException(400, f"ongeldige modelnaam: {model}")
        try:
            return guard(lambda: pkg.car(model))
        except KeyError:
            raise HTTPException(404, f"auto {model} staat niet in dit pakket")

    def state():
        return load_json(STATE, {})

    # ------------------------------------------------------------------ uploaden
    def store(tmp, hint):
        """Controleer een geüploade .rpf en zet hem onder een eigen naam bij de pakketten."""
        try:
            with open(tmp, "rb") as h:
                pkg = dlc.Package(h, hint)
                s = pkg.summary()
        except (rpf.RpfError, rsc.RscError, meta.MetaError, awc.AwcError) as e:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, str(e))
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        if not s["cars"] and not s["audio"]:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, "in dit archief staan geen auto's (vehicles.meta) en geen .awc-geluid")
        base = slug(hint if hint.lower() not in ("dlc.rpf", "dlc") else "", "")
        base = re.sub(r"\.rpf$", "", base, flags=re.I)
        if not base or base.lower() == "dlc":
            base = slug((s["setup"].get("name") or "") or (s["cars"][0]["model"] if s["cars"] else ""), "dlc")
        digest = hashlib.sha1()
        with open(tmp, "rb") as h:
            for b in iter(lambda: h.read(1 << 20), b""):
                digest.update(b)
        sha = digest.hexdigest()
        name, n = f"{base}.rpf", 1
        while (pk / name).exists():
            old = load_json(cdir(name) / "sha1.json", {}).get("sha1")
            if old == sha:      # precies dit bestand staat er al
                break
            n += 1
            name = f"{base}-{n}.rpf"
        tmp.replace(pk / name)
        shutil.rmtree(cache / name[:-4], ignore_errors=True)
        save_json(cdir(name) / "sha1.json", {"sha1": sha})
        return name

    @app.post("/api/gta/automod/upload")
    def upload(file: UploadFile = File(...)):
        """Een dlc.rpf, een zip met één of meer .rpf-bestanden erin (elke dlc.rpf wordt een pakket), of een los
        .awc-geluid (bv. met OpenIV uit de game gehaald): dat wordt een pakket met alleen dat geluid."""
        fname = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        low = fname.lower()
        if not low.endswith((".rpf", ".zip", ".awc")):
            raise HTTPException(400, "upload een .rpf (de dlc.rpf van de mod), een .zip met de dlc.rpf erin of een "
                                     "los .awc-geluid")
        tmp = pk / f".upload-{time.time_ns()}.part"
        n = 0
        with open(tmp, "wb") as out:
            while True:
                b = file.file.read(1 << 20)
                if not b:
                    break
                n += len(b)
                if n > MAX_UPLOAD:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    raise HTTPException(400, "bestand is groter dan 2 GB")
                out.write(b)
        if low.endswith(".rpf"):
            saved = [store(tmp, fname)]
        elif low.endswith(".awc"):
            if n > MAX_AWC:
                tmp.unlink(missing_ok=True)
                raise HTTPException(400, "dit .awc-bestand is groter dan 200 MB")
            raw = tmp.read_bytes()
            try:
                awc.parse(raw)
            except awc.AwcError as e:
                tmp.unlink(missing_ok=True)
                raise HTTPException(400, str(e))
            stem = slug(fname[:-4], "geluid").lower()
            tmp.write_bytes(rpf.build({stem + ".awc": raw}))
            saved = [store(tmp, stem + ".rpf")]
        else:
            saved = []
            try:
                with zipfile.ZipFile(tmp) as z:
                    inner = [i for i in z.infolist() if i.filename.lower().endswith(".rpf") and not i.is_dir()]
                    dlcs = [i for i in inner if i.filename.lower().rsplit("/", 1)[-1] == "dlc.rpf"] or inner
                    if not dlcs:
                        raise HTTPException(400, "in deze zip zit geen .rpf")
                    if sum(i.file_size for i in dlcs) > MAX_ZIP or len(dlcs) > 40:
                        raise HTTPException(400, "de .rpf-bestanden in deze zip zijn samen te groot")
                    for i in dlcs:
                        parts = [x for x in i.filename.replace("\\", "/").split("/") if x]
                        hint = parts[-2] if len(parts) > 1 and parts[-1].lower() == "dlc.rpf" else parts[-1]
                        t2 = pk / f".unzip-{time.time_ns()}.part"
                        with z.open(i) as src, open(t2, "wb") as dst:
                            left = i.file_size + 1
                            while left > 0:
                                b = src.read(min(1 << 20, left))
                                if not b:
                                    break
                                left -= len(b)
                                dst.write(b)
                        try:
                            saved.append(store(t2, hint if hint.lower().endswith(".rpf") else hint + ".rpf"))
                        except HTTPException:
                            if len(dlcs) == 1:
                                raise
            except zipfile.BadZipFile:
                raise HTTPException(400, "geen geldige zip")
            finally:
                tmp.unlink(missing_ok=True)
            if not saved:
                raise HTTPException(400, "geen bruikbare dlc.rpf in deze zip")
        return {"saved": saved, "packages": [dict(summary(x), name=x) for x in saved]}

    @app.post("/api/gta/automod/package/delete")
    def package_delete(body: dict):
        name = str(body.get("name") or "")
        pkg_path(name).unlink()
        shutil.rmtree(cache / name[:-4], ignore_errors=True)
        return {"deleted": name}

    # ------------------------------------------------------------------ overzicht
    @app.get("/api/gta/automod/status")
    def status():
        out = {"packages": [], "games": {}, "applied": state(), "error": None,
               "unreal": bool(getattr(C, "unreal", None))}
        for p in sorted(pk.glob("*.rpf")):
            try:
                out["packages"].append(dict(summary(p.name), name=p.name))
            except HTTPException as e:
                out["packages"].append({"name": p.name, "size": p.stat().st_size, "cars": [], "audio": [],
                                        "error": e.detail})
        try:
            a = api()
            f = a.fs()
            for k, g in a.games(f).items():
                out["games"][k] = {"name": g["name"], "running": a.running(f, g)}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.get("/api/gta/automod/package/{name}")
    def package(name: str):
        with Opened(name) as pkg:
            return {"name": name, "summary": summary(name), "tree": guard(pkg.tree)}

    # ------------------------------------------------------------------ bestanden uit het archief
    def entry_of(pkg, path):
        e = pkg.archive.find(path or "")
        if e is None or e.kind == "dir":
            raise HTTPException(404, "bestand niet gevonden in het archief")
        return e

    @app.get("/api/gta/automod/package/{name}/file")
    def file_raw(name: str, path: str):
        """Eén bestand zoals OpenIV het uitpakt (een .yft/.ytd krijgt zijn RSC7-kop)."""
        with Opened(name) as pkg:
            e = entry_of(pkg, path)
            if e.kind == "rpf":
                if e.error:
                    raise HTTPException(400, e.error)
                data = guard(lambda: rpf.Archive._raw(e, e.usize))
            else:
                data = guard(lambda: pkg.read(e))
        return Response(data, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{slug(e.name, "bestand")}"'})

    @app.get("/api/gta/automod/package/{name}/text")
    def file_text(name: str, path: str):
        with Opened(name) as pkg:
            e = entry_of(pkg, path)
            if e.ext not in TEXT_EXT or e.length > 4 << 20:
                raise HTTPException(400, "dit bestand is geen tekst, of te groot om te tonen")
            raw = guard(lambda: pkg.read(e))
        return {"path": e.path, "text": meta._text(raw)}

    @app.get("/api/gta/automod/package/{name}/textures")
    def textures(name: str, path: str):
        """Texturen in een .ytd, of de texturen die in een .yft/.ydr zelf zitten."""
        with Opened(name) as pkg:
            return {"path": path, "textures": [t.info() for t in guard(lambda: tex_list(pkg, path))]}

    def tex_list(pkg, path, with_data=True):
        e = entry_of(pkg, path)
        res = pkg.archive.resource(e)
        if e.ext == "ytd":
            return texture.load_ytd(res, with_data)
        if e.ext == "yft":
            sg = res.u64(res.u64(rsc.SYSTEM + 0x30) + 0x10)
        elif e.ext == "ydr":
            sg = res.u64(rsc.SYSTEM + 0x10)
        else:
            raise rsc.RscError("alleen .ytd, .yft en .ydr hebben texturen")
        td = res.u64(sg + 0x8) if sg else 0
        return texture.read_dictionary(res, td, with_data) if td else []

    def tid(text):
        return hashlib.sha1(text.lower().encode()).hexdigest()[:16]

    def thumb(name, pkg, path, texture_name):
        """Miniatuur uit de cache. De eerste vraag maakt ze voor het hele bestand in één keer: het bestand uitpakken
        is het dure deel, een miniatuur zelf kost bijna niets."""
        d = cdir(name) / "tex" / tid(path)
        if not (d / "klaar").is_file():
            with heavy:
                if not (d / "klaar").is_file():
                    d.mkdir(parents=True, exist_ok=True)
                    for t in tex_list(pkg, path):
                        if t.supported:
                            try:
                                (d / (tid(t.name) + ".png")).write_bytes(t.png(THUMB))
                            except rsc.RscError:
                                continue
                    (d / "klaar").write_bytes(b"")
        f = d / (tid(texture_name) + ".png")
        return f if f.is_file() else None

    @app.get("/api/gta/automod/package/{name}/texture")
    def texture_one(name: str, path: str, texture_name: str, fmt: str = "png", size: int = 0):
        if fmt not in ("png", "dds"):
            raise HTTPException(400, "fmt moet png of dds zijn")
        if fmt == "png" and size == THUMB:
            with Opened(name) as pkg:
                f = guard(lambda: thumb(name, pkg, path, texture_name))
            if f is None:
                raise HTTPException(404, "textuur niet gevonden")
            return FileResponse(f, media_type="image/png", headers={"Cache-Control": "max-age=3600"})
        with Opened(name) as pkg:
            def go():
                for t in tex_list(pkg, path):
                    if t.name.lower() == texture_name.lower():
                        return t.dds() if fmt == "dds" else t.png(size if 0 < size <= 4096 else None)
                return None
            data = guard(go)
        if data is None:
            raise HTTPException(404, "textuur niet gevonden")
        head = {"Cache-Control": "max-age=3600"}
        if fmt == "dds":
            head["Content-Disposition"] = f'attachment; filename="{slug(texture_name, "textuur")}.dds"'
        return Response(data, media_type="image/png" if fmt == "png" else "application/octet-stream", headers=head)

    @app.get("/api/gta/automod/package/{name}/audio")
    def audio_list(name: str, path: str):
        with Opened(name) as pkg:
            e = entry_of(pkg, path)
            return {"path": e.path, "streams": [s.info() for s in guard(lambda: awc.parse(pkg.read(e)))]}

    @app.get("/api/gta/automod/package/{name}/audio.wav")
    def audio_wav(name: str, path: str, stream: str):
        with Opened(name) as pkg:
            e = entry_of(pkg, path)

            def go():
                for s in awc.parse(pkg.read(e)):
                    if stream.lower() in (s.name.lower(), f"0x{s.id:08x}"):
                        return s.wav()
                return None
            data = guard(go)
        if data is None:
            raise HTTPException(404, "kanaal niet gevonden in deze .awc")
        return Response(data, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ per auto: details, plaatje, .glb, export
    def car_detail(name, model):
        cp = cdir(name) / f"car-{model}.json"
        c = load_json(cp, None)
        if c:
            return c
        with Opened(name) as pkg:
            car = car_of(pkg, model)
            out = {"car": car, "model": None, "description": describe(car), "real": real_name(car)}
            if car["has_model"]:
                def go():
                    m, tx = pkg.car_model(car)
                    return export.manifest(m, tx)
                try:
                    out["model"] = guard(go)
                except HTTPException as e:
                    out["model_error"] = e.detail
        save_json(cp, out)
        return out

    @app.get("/api/gta/automod/package/{name}/car/{model}")
    def car(name: str, model: str):
        pkg_path(name)
        if not MODEL_RE.fullmatch(model.lower()):
            raise HTTPException(400, f"ongeldige modelnaam: {model}")
        return car_detail(name, model.lower())

    @app.get("/api/gta/automod/package/{name}/car/{model}/preview.png")
    def car_preview(name: str, model: str, view: str = "front"):
        model = model.lower()
        if view not in VIEWS:
            raise HTTPException(400, "onbekend aanzicht")
        if not MODEL_RE.fullmatch(model):
            raise HTTPException(400, f"ongeldige modelnaam: {model}")
        pkg_path(name)
        out = cdir(name) / f"preview-{model}-{view}.png"
        if not out.is_file():
            with heavy:
                if not out.is_file():
                    with Opened(name) as pkg:
                        car = car_of(pkg, model)

                        def go():
                            m, tx = pkg.car_model(car)
                            return export.render_preview(m, tx, yaw=VIEWS[view][0], pitch=VIEWS[view][1])
                        data = guard(go)
                    tmp = out.with_suffix(".part")
                    tmp.write_bytes(data)
                    tmp.replace(out)
        return FileResponse(out, media_type="image/png", headers={"Cache-Control": "max-age=3600"})

    @app.get("/api/gta/automod/package/{name}/car/{model}/model.glb")
    def car_glb(name: str, model: str, textures: int = 1024):
        model = model.lower()
        with Opened(name) as pkg:
            car = car_of(pkg, model)

            def go():
                m, tx = pkg.car_model(car)
                return export.to_glb(m, tx, max_texture=textures if 0 < textures <= 8192 else None)
            data = guard(go)
        return Response(data, media_type="model/gltf-binary",
                        headers={"Content-Disposition": f'attachment; filename="{model}.glb"'})

    def write_export(pkg, car, dest, extra=None):
        """Alles van één auto in een map: model.glb, textures/*.png, audio/*.wav, de meta-bestanden en
        manifest.json."""
        shutil.rmtree(dest, ignore_errors=True)
        (dest / "textures").mkdir(parents=True)
        m, tx = pkg.car_model(car)
        (dest / "model.glb").write_bytes(export.to_glb(m, tx))
        used = {v.lower() for mat in m.materials for v in mat.textures.values()}
        names = {}
        for key, t in sorted(tx.items()):
            if not t.supported:
                continue
            fn = slug(t.name, "textuur") + ".png"
            try:
                (dest / "textures" / fn).write_bytes(t.png())
            except rsc.RscError:
                continue
            names[key] = {"file": f"textures/{fn}", "used": key in used, **t.info()}
        man = export.manifest(m, tx)
        man["textures_files"] = names
        man["source"] = {"package": pkg.name, "car": car}
        man["bone_map"] = {b.name: dlc.BONE_MAP[b.name] for b in m.bones if b.name in dlc.BONE_MAP}
        man["axes"] = {"model": "x right, y forward, z up, metres (GTA V)", "glb": "glTF: y up, -z forward"}
        if extra:
            man.update(extra)
        e = pkg.archive.find(car["meta"])
        if e is not None:
            (dest / "vehicles.meta").write_bytes(pkg.read(e))
        for base in ("handling.meta", "carvariations.meta", "carcols.meta"):
            e = pkg.first(base)
            if e is not None:
                (dest / base).write_bytes(pkg.read(e))
        ap = car["audio"].get("engine")
        if ap:
            (dest / "audio").mkdir()
            for s in awc.parse(pkg.read(pkg.archive.find(ap))):
                if s.playable:
                    (dest / "audio" / f"{slug(s.name, 'kanaal')}.wav").write_bytes(s.wav())
        datafiles.write_text(dest / "manifest.json", json.dumps(man, indent=1, ensure_ascii=False))
        return man

    def zip_dir(src, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.part")    # eigen naam per aanvraag
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
                for f in sorted(src.rglob("*")):
                    if f.is_file():
                        comp = zipfile.ZIP_STORED if f.suffix.lower() in (".png", ".glb") else zipfile.ZIP_DEFLATED
                        z.write(f, f"{src.name}/{f.relative_to(src).as_posix()}", compress_type=comp)
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)

    @app.get("/api/gta/automod/package/{name}/car/{model}/export.zip")
    def car_export(name: str, model: str):
        """Model (.glb), alle texturen (PNG), geluid (WAV), meta-bestanden en manifest van één auto als zip."""
        model = model.lower()
        if not MODEL_RE.fullmatch(model):
            raise HTTPException(400, f"ongeldige modelnaam: {model}")
        pkg_path(name)
        target = cdir(name) / f"{model}-export.zip"
        if not target.is_file():
            with heavy:
                if not target.is_file():
                    with Opened(name) as pkg:
                        car = car_of(pkg, model)
                        if not car["has_model"]:
                            raise HTTPException(400, f"geen model (.yft) voor {model} in dit pakket")
                        d = cdir(name) / f"{model}-export"
                        guard(lambda: write_export(pkg, car, d))
                        zip_dir(d, target)
                        shutil.rmtree(d, ignore_errors=True)
        return FileResponse(target, media_type="application/zip", filename=f"{model}-export.zip")

    # ------------------------------------------------------------------ doelauto in de game
    def vehicle_assets(f, g):
        """Paden van alle bestanden in de Vehicles-mappen van de basis-pak (gecachet per pakgrootte)."""
        bp = g.get("base_pak")
        if not bp:
            return None
        size = f.size(bp)
        cp = root / "vehicle-assets.json"
        c = load_json(cp, {})
        hit = c.get(g["key"])
        if hit and hit.get("size") == size:
            return hit["paths"]
        try:
            with f.open(bp) as h:
                p = ue4pak.Pak(h, size)
                paths = sorted(e.path for e in p.entries.values() if "/vehicles/" in e.path.lower())
        except ue4pak.PakError:
            return None
        c[g["key"]] = {"size": size, "paths": paths}
        save_json(cp, c)
        return paths

    def target_assets(f, g, model):
        """Bestanden van de game die bij deze auto horen (SKR_, SM_, MI_, T_ met de autonaam erin)."""
        paths = vehicle_assets(f, g)
        if paths is None:
            return None
        rx = re.compile(rf"(^|_){re.escape(model)}(_|\.|$)", re.I)
        return [p for p in paths if rx.search(p.rsplit("/", 1)[-1])]

    @app.get("/api/gta/automod/targets/{k}")
    def targets(k: str):
        """Auto's van de game om te vervangen, met wat de autolijst er al van weet, en de motorbanken."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        models = sorted(C.gta_cars.base_vehicles(f, g) or []) if getattr(C, "gta_cars", None) else []
        info = C.gta_carlist.info(k) if getattr(C, "gta_carlist", None) else {}
        banks = {}
        if getattr(C, "gta_audio", None):
            try:
                banks = C.gta_audio.engine_banks(k)
            except HTTPException:
                banks = {}
        applied = state().get(k, {})
        return {"game": g["name"], "running": a.running(f, g), "banks": banks,
                "cars": sorted(({"model": m, "label": info.get(m, {}).get("label") or gta_names.name(k, m),
                          "real": info.get(m, {}).get("real", ""), "audio_bank": info.get(m, {}).get("audio_bank", ""),
                          "automod": applied.get(m)} for m in models), key=lambda c: c["label"].lower())}

    # ------------------------------------------------------------------ plannen en toepassen
    def part(parts, key):
        """Wat de aanvraag voor dit onderdeel meegeeft: None = niet doen, {} = doen met wat de mod zelf aangeeft."""
        v = parts.get(key)
        return v if isinstance(v, dict) else ({} if v is True else None)

    def sound_opts(opts):
        """Klank van de nagebouwde bank: menging motorlaag, uitlaatbrom, zoemtonen, stationair/gas los en plofjes.
        Zonder waarden gedraagt alles zich zoals vroeger (motorlaag 1, rest 0)."""
        out = {}
        for key, lo, hi, default in SOUND_LIMITS:
            v = opts.get(key)
            try:
                v = default if v in (None, "") else float(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{key} moet een getal zijn") from None
            if not lo <= v <= hi:
                raise HTTPException(400, f"{key} moet tussen {lo:g} en {hi:g} liggen")
            out[key] = v
        return out

    def measure_bank(k, name, pkg, car, bank, opts):
        """Reken uit hoe de motorbank gevuld wordt uit een .awc (van dit pakket, of van een ander geüpload pakket):
        (overzicht, {pad: resultaat met audio}). Verandert niets."""
        from plugins import gta_bankfit as B
        sp = str(opts.get("source_package") or name)
        src_path = str(opts.get("source") or (car["audio"].get("engine") if sp == name else "") or "")
        if not src_path:
            raise HTTPException(400, "deze mod heeft geen eigen motorgeluid: geen .awc met engine_accel of exhaust_accel")
        if sp == name:
            layers = guard(lambda: pkg.engine_layers(src_path))
        else:
            with Opened(sp) as other:
                layers = guard(lambda: other.engine_layers(src_path))
        sounds = [it for it in C.gta_audio.bank_sounds(k, bank) if it["readable"]]
        if not sounds:
            raise HTTPException(404, f"motorbank {bank} heeft geen leesbare geluiden in deze game")
        originals = []
        for it in sounds:
            try:
                x, rate, _ch = C.gta_audio.original_audio(k, it["path"])
            except HTTPException:               # small asset without sound in the same bank (S_001 next to S_001_Loop)
                continue
            o = {"key": it["path"], "x": x, "rate": rate, "role": B.sa_role(bank, it["name"]) if k == "sa" else None}
            if opts.get("long"):                # rebuilt sound files: full quality, long loops
                o["out_rate"] = B.LONG_RATE
                if B.repeats(o["role"], it["name"]) or C.gta_audio.looping(k, it["path"]):
                    o["seconds"] = B.LONG_SECONDS
            originals.append(o)
        if not originals:
            raise HTTPException(404, f"motorbank {bank} heeft geen leesbare geluiden in deze game")
        try:
            semi = float(opts.get("semitones") or 0.0)
        except (TypeError, ValueError):
            raise HTTPException(400, "semitones moet een getal zijn")
        if not -24 <= semi <= 24:
            raise HTTPException(400, "semitones moet tussen -24 en 24 liggen")
        mix = str(opts.get("mix") or "both")
        if mix not in ("both", "engine", "exhaust"):
            raise HTTPException(400, "mix moet both, engine of exhaust zijn")
        rpm = {}
        for key, v in (opts.get("rpm") if isinstance(opts.get("rpm"), dict) else {}).items():
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if 300 <= v <= 12000:
                rpm[str(key)] = v
        sound = sound_opts(opts)
        try:
            res = B.fit(originals, layers, semi, mix, rpm, engine_weight=sound["engine_mix"])
        except B.FitError as e:
            raise HTTPException(400, str(e))
        from plugins import gta_audio as GA
        from plugins import gta_bankrec as BR
        for i, r in enumerate(res):
            if r["status"] != "ok":
                continue
            y = r["audio"]
            if sound["bass_db"] or sound["tame_db"]:
                y = BR.tone(y, r["rate"], sound["bass_db"], sound["tame_db"], loop=r.get("kind") == "steady")
            gain = sound["quiet_db"] if r.get("layer") == "decel" or "idle" in (r.get("layer"), r.get("role")) else 0.0
            if r.get("layer") == "decel" and sound["crackle"]:
                before = GA.loudness(y, r["rate"]) or 1e-9
                y = B.crackle(y, r["rate"], sound["crackle"], seed=i)
                gain += 20 * np.log10((GA.loudness(y, r["rate"]) or 1e-9) / before)      # the pops come on top, the engine keeps its level
            r["audio"], r["gain_db"] = y, round(float(gain), 2)
        names = {it["path"]: it["name"] for it in sounds}
        rows, audio = [], {}
        for r in res:
            rows.append({"path": r["key"], "name": names.get(r["key"], ""), "status": r["status"],
                         "duration": r.get("duration"), "reason": r.get("reason"), "kind": r.get("kind"),
                         "layer": r.get("layer"), "rpm": r.get("rpm"), "hz": r.get("f_orig")})
            if r["status"] == "ok":
                audio[r["key"]] = r
        return {"bank": bank, "source_package": sp, "source": src_path, "sounds": rows, "semitones": semi,
                "mix": mix, "sound": sound, "long": bool(opts.get("long")), "replaced": len(audio), "skipped": len(rows) - len(audio)}, audio

    def commit_bank(k, fit, audio):
        """Zet de uitgerekende geluiden als vervanging in gta_audio; wat daar niet past blijft origineel."""
        from plugins import gta_bankfit as B
        label = f"GTA V: {fit['source_package']} / {fit['source'].rsplit('/', 1)[-1]}"
        for row in fit["sounds"]:
            r = audio.get(row["path"])
            if r is None:
                continue
            try:
                st = C.gta_audio.replace_samples(k, row["path"], r["audio"], label, gain_db=r.get("gain_db", 0.0),
                                                 extra={"automod": {"rpm": r["rpm"], "kind": r["kind"],
                                                                    **fit.get("sound", {})}},
                                                 rate=r["rate"] if fit.get("long") else None, engine=True,
                                                 ref_path=B.level_ref(C, k, fit["bank"], row["name"]),
                                                 loop=bool(fit.get("long")) and B.repeats(r.get("role"), row["name"]))
                row.update(bytes=st["bytes"], max=st["max"], quality=st["quality"])
            except HTTPException as e:
                row.update(status="skipped", reason=str(e.detail))
        fit["replaced"] = sum(1 for r in fit["sounds"] if r["status"] == "ok")
        fit["skipped"] = len(fit["sounds"]) - fit["replaced"]

    def make_plan(body, write=False):
        """Controleer de aanvraag en zet op een rij wat er gebeurt. Met write=True wordt het ook uitgevoerd, maar
        alleen als er geen fouten zijn: eerst alles wat nog mis kan gaan, dan pas wat de game raakt."""
        name = str(body.get("package") or "")
        model = str(body.get("model") or "").lower()
        k = T.game_key(str(body.get("game") or ""))
        target = str(body.get("target") or "").lower()
        if not MODEL_RE.fullmatch(target):
            raise HTTPException(400, "kies de auto van de game die vervangen wordt")
        lang = "nl" if body.get("lang") == "nl" else "en"
        parts = body.get("parts") if isinstance(body.get("parts"), dict) else {}
        a = api()
        f = a.fs()
        g = a.game(k, f)
        errors, warnings = [], []
        known = C.gta_cars.base_vehicles(f, g) if getattr(C, "gta_cars", None) else None
        if known is not None and target not in known:
            errors.append(f"de auto {target} bestaat niet in {g['name']}")
        carlist = getattr(C, "gta_carlist", None)
        handling = getattr(C, "gta_handling", None)
        info_now = (carlist.info(k) if carlist else {}).get(target, {})
        with Opened(name) as pkg:
            car = car_of(pkg, model)
            desc = describe(car)
            plan = {"package": name, "model": model, "game": k, "game_name": g["name"], "target": target,
                    "car": {"label": car["label"], "make": car["make"], "has_model": car["has_model"],
                            "audio": car["audio"]},
                    "running": a.running(f, g), "errors": errors, "warnings": warnings, "done": {}}
            # --- naam en beschrijving
            pi = part(parts, "info")
            plan["info"] = {"label": car["label"], "real": real_name(car), "description": desc,
                            "current": {x: info_now.get(x, "") for x in ("label", "real", "description")}}
            if pi is not None and not carlist:
                errors.append("de autolijst-plugin is niet geladen")
            # --- handling
            h = (car.get("handling") or {}).get("trilogy") or {}
            edits = handling.edits_of(k) if handling else {"factor": 0.6, "cars": {}}
            ids = handling.car_ids(k) if handling else None
            plan["handling"] = {"suggest": h, "factor": edits.get("factor", 0.6),
                                "current": edits.get("cars", {}).get(target.upper(), {}),
                                "in_cfg": None if ids is None else target.upper() in ids}
            ph, hv = part(parts, "handling"), {}
            if ph is not None:
                if not handling:
                    errors.append("de handling-plugin is niet geladen")
                # zonder eigen waarden: alleen wat één op één uit de mod komt (topsnelheid en massa)
                given, wrong = ph or {x: h[x] for x in ("real_kmh", "mass") if h.get(x)}, False
                for x, (lo, hi) in HANDLING_RANGE.items():
                    if given.get(x) in (None, ""):
                        continue
                    try:
                        v = float(given[x])
                    except (TypeError, ValueError):
                        v = float("nan")
                    if lo <= v <= hi:
                        hv[x] = v
                    else:
                        wrong = True
                        errors.append(f"handling: {x} moet een getal tussen {lo} en {hi} zijn")
                if not hv and not wrong:
                    errors.append("deze mod heeft geen handling voor deze auto: er is niets om over te nemen")
            if ids is not None and target.upper() not in ids:
                warnings.append(f"in handling.cfg staat geen regel {target.upper()}: de handling van deze auto heeft "
                                f"een andere naam; pas hem aan op de handling-pagina")
            # --- geluid
            pa = part(parts, "audio")
            opts = pa or {}
            sp = str(opts.get("source_package") or name)
            src = str(opts.get("source") or (car["audio"].get("engine") if sp == name else "") or "")
            bank = str(opts.get("bank") or info_now.get("audio_bank") or "")
            au = {"own": car["audio"]["own"], "source": src or None, "source_package": sp, "bank": bank, "fit": None,
                  "hash": car["audio"]["hash"]}
            plan["audio"] = au
            fitted = None
            if pa is not None or body.get("analyse"):
                bad = errors if pa is not None else warnings
                if not getattr(C, "gta_audio", None):
                    bad.append("de geluid-plugin is niet geladen")
                elif not src:
                    bad.append(f"deze mod heeft geen eigen motorgeluid: hij gebruikt het geluid '{au['hash']}' van "
                               f"GTA V zelf, en dat zit niet in de dlc.rpf")
                elif not bank:
                    bad.append("kies de motorbank van de auto die vervangen wordt")
                elif not BANK_RE.fullmatch(bank):
                    bad.append("ongeldige motorbank")
                elif (pa is not None) if write else body.get("analyse"):
                    try:
                        au["fit"], fitted = measure_bank(k, name, pkg, car, bank, opts)
                        if not fitted:
                            bad.append("geen enkel sample van deze motorbank kan worden nagebouwd uit dit motorgeluid")
                    except HTTPException as e:
                        bad.append(str(e.detail))
            # --- model
            pm = part(parts, "model") is not None
            assets = target_assets(f, g, target)
            plan["model"] = {"has_model": car["has_model"], "target_assets": assets,
                             "unreal": bool(getattr(C, "unreal", None)), "export": None}
            if pm and not car["has_model"]:
                errors.append(f"in dit pakket zit geen model (.yft) voor {model}")
            if not write or errors:
                return plan
            # ---------------- toepassen: eerst de export (die leest het model nog en kan dus mislukken), dan de rest
            with lock:
                done = plan["done"]
                if pm:
                    dest = exp / k / target
                    with heavy:
                        guard(lambda: write_export(pkg, car, dest, {"target": {
                            "game": k, "model": target, "assets": assets or [],
                            "content_root": f"Gameface/Content/{ROOT_OF[k]}/Vehicles"}}))
                        zip_dir(dest, exp / k / f"{target}.zip")
                    plan["model"]["export"] = f"/api/gta/automod/export/{k}/{target}.zip"
                    done["model"] = plan["model"]["export"]
                if pi is not None:
                    vals = {"label": str(pi.get("label") or plan["info"]["label"]),
                            "real": str(pi.get("real") or plan["info"]["real"]),
                            "description": str(pi.get("description") or desc[lang])}
                    carlist.set_info(k, {target: vals})
                    done["info"] = vals
                if hv:
                    if "real_kmh" in hv:
                        handling.set_real_speeds(k, {target: hv["real_kmh"]})
                    rest = {x: v for x, v in hv.items() if x != "real_kmh"}
                    if rest:
                        handling.set_car_values(k, target, rest)
                    done["handling"] = handling.edits_of(k)["cars"].get(target.upper(), {})
                if fitted:
                    commit_bank(k, au["fit"], fitted)
                    if carlist:     # de bank hoort voortaan bij deze auto
                        carlist.set_info(k, {target: {"audio_bank": bank}})
                    done["audio"] = {"bank": bank, "replaced": au["fit"]["replaced"], "skipped": au["fit"]["skipped"]}
                st = state()
                st.setdefault(k, {})[target] = {"package": name, "model": model, "label": car["label"],
                                                "real": real_name(car), "at": time.time(), "parts": sorted(done)}
                save_json(STATE, st)
        return plan

    @app.post("/api/gta/automod/plan")
    def plan_ep(body: dict):
        """package, model, game, target, parts (zie apply) en analyse=true om ook het geluid door te meten.
        Verandert niets: errors en warnings zeggen wat er aan de hand is."""
        return {"dry_run": True, **make_plan(body, False)}

    @app.post("/api/gta/automod/apply")
    def apply_ep(body: dict):
        """Voert uit wat in parts staat (true = met wat de mod zelf aangeeft, of een dict met eigen waarden):
          info      {label, real, description}                    naam en beschrijving in autolijst en modmenu
          handling  {real_kmh, mass, accel, brake, steer}         true = alleen topsnelheid en massa
          audio     {bank, semitones, mix, rpm, source, source_package}   de motorbank vullen uit een .awc
          model     true                                          model en texturen exporteren
        install=true bouwt daarna de handling- en geluid-pak in ~mods (met back-up; de game moet dicht zijn)."""
        parts = body.get("parts") if isinstance(body.get("parts"), dict) else {}
        if not any(part(parts, x) is not None for x in ("info", "handling", "audio", "model")):
            raise HTTPException(400, "kies minstens één onderdeel om toe te passen")
        plan = make_plan(body, True)
        if plan["errors"]:
            raise HTTPException(400, plan["errors"][0])
        k = plan["game"]
        if body.get("install"):
            inst = {}
            for name, plug in (("handling", "gta_handling"), ("audio", "gta_audio")):
                if name not in plan["done"] or not getattr(C, plug, None):
                    continue
                try:
                    r = getattr(C, plug).install(k, False)
                    inst[name] = {"ok": True, "backup": r.get("backup"), "bytes": r.get("bytes")}
                except HTTPException as e:
                    inst[name] = {"ok": False, "error": str(e.detail)}
            plan["installed"] = inst
        return {"dry_run": False, **plan}

    # ------------------------------------------------------------------ model echt in de game (cookset, Windows)
    def target_info(f, g, target):
        """Skelet en materiaalslots van de doelauto uit de gecookte bestanden in de basis-pak (gecachet per
        pakgrootte). Fouten worden waarschuwingen: dan krijgt het model standaardbotten."""
        bp = g.get("base_pak")
        assets = target_assets(f, g, target) or []
        if not bp:
            return {"bones": None, "materials": None, "warnings": ["basis-pak niet gevonden"]}
        size = f.size(bp)
        cp = root / "vehicle-info.json"
        c = load_json(cp, {})
        key = f"{g['key']}/{target}"
        hit = c.get(key)
        if hit and hit.get("size") == size and "sockets" in hit["info"]:
            return hit["info"]
        try:
            paths = CK.target_paths(target, assets)
        except ValueError as e:
            return {"bones": None, "materials": None, "warnings": [str(e)]}
        try:
            with f.open(bp) as h:
                p = ue4pak.Pak(h, size)
                info = ue4asset.vehicle_info(lambda rel: p.read(rel), paths["base"])
        except ue4pak.PakError as e:
            info = {"bones": None, "materials": None, "warnings": [str(e)]}
        if info.get("bones"):           # alleen een gelukte lezing bewaren (Oodle kan later wel lukken)
            c[key] = {"size": size, "info": info}
            save_json(cp, c)
        return info

    def kit_rel(g, target):
        return G.join(g["path"], CK.DIR_NAME, target)

    @app.post("/api/gta/automod/cook/kit")
    def cook_kit(body: dict):
        """Cookset maken voor package/model -> game/target (yaw = draaiing in graden, 0/90/180/270) en in
        <game>/ModLab-cook/<target>/ op de game-pc zetten. Daarna op Windows cook.bat dubbelklikken."""
        name = str(body.get("package") or "")
        model = str(body.get("model") or "").lower()
        k = T.game_key(str(body.get("game") or ""))
        target = str(body.get("target") or "").lower()
        if not MODEL_RE.fullmatch(target):
            raise HTTPException(400, "kies de auto van de game die vervangen wordt")
        yaw = number(body.get("yaw") or 0, "yaw")
        if yaw not in (0, 90, 180, 270):
            raise HTTPException(400, "draaiing moet 0, 90, 180 of 270 graden zijn")
        paint = None                            # '#rrggbb' = fixed colour, empty = the paint of the game
        if body.get("color"):
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(body["color"])):
                raise HTTPException(400, "kleur moet als #rrggbb")
            srgb = [int(body["color"][i:i + 2], 16) / 255 for i in (1, 3, 5)]
            paint = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
        a = api()
        f = a.fs()
        g = a.game(k, f)
        if not g.get("path"):
            raise HTTPException(404, "gamemap niet gevonden")
        assets = target_assets(f, g, target)
        if not assets:
            raise HTTPException(404, f"de bestanden van {target} staan niet in de basis-pak van {g['name']}")
        info = target_info(f, g, target)
        with heavy:
            with Opened(name) as pkg:
                car = car_of(pkg, model)
                if not car["has_model"]:
                    raise HTTPException(400, f"in dit pakket zit geen model (.yft) voor {model}")
                m, tx = guard(lambda: pkg.car_model(car))
                try:
                    kit = CK.build(m, tx, target, assets, info, yaw, source=model, label=car.get("label") or model, paint=paint)
                except ValueError as e:
                    raise HTTPException(409, str(e))
            # Binnen dezelfde lock: twee aanvragen voor dezelfde auto (dubbelklik) wisten elkaars map terwijl de
            # andere hem nog aan het inpakken was (FileNotFoundError, HTTP 500).
            local = exp / k / f"cook-{target}"
            shutil.rmtree(local, ignore_errors=True)
            local.mkdir(parents=True, exist_ok=True)
            for rel, data in kit["files"].items():
                p = local / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            zip_dir(local, exp / k / f"cook-{target}.zip")
            wheel = exp / k / f"wheel-{target}.npz"     # for cook_install: goes into the wheel mesh of the game
            wheel.unlink(missing_ok=True)
            if kit["wheel"]:
                ue4car.save_wheel(wheel, kit["wheel"])
        dest = kit_rel(g, target)
        old_out = f.find(G.join(dest, "out"))
        if old_out:     # resultaat van een vorige cook weg, zodat de status niet de oude pak toont
            for e in f.listdir(old_out):
                if not e.is_dir:
                    try:
                        f.remove(G.join(old_out, e.name))
                    except Exception:  # noqa: BLE001 - bv. nog open op de game-pc: dan blijft hij staan
                        pass
        for rel, data in kit["files"].items():
            with G.open_write(f, G.join(dest, rel)) as out:
                out.write(data)
        auto = bool(body.get("auto", True))
        if auto:        # opdracht voor het hulpje op de game-pc (als dat draait, begint het meteen)
            with G.open_write(f, G.join(dest, "request.txt")) as out:
                out.write(f"cook\t{int(time.time())}\n".encode())
        rt = a.root(f)
        return {**kit["info"], "game": k, "target": target, "folder": dest[len(rt):].lstrip("/") if rt else dest,
                "zip": f"/api/gta/automod/cook/{k}/{target}.zip", "requested": auto, "helper": helper_state(f, g)}

    def helper_state(f, g):
        """Draait het hulpje op de game-pc? Het schrijft elke 5 s <game>/ModLab-cook/helper.txt."""
        p = f.find(G.join(g["path"], CK.DIR_NAME, "helper.txt")) if g.get("path") else None
        if not p:
            return {"installed": False, "active": False}
        try:
            info = CK.read_helper(f.read_bytes(p).decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001 - bestand net in gebruik: volgende keer
            return {"installed": True, "active": False}
        age = None
        try:
            import datetime as _dt
            seen = _dt.datetime.strptime(info.get("seen", "").rstrip("Z"), "%Y-%m-%dT%H:%M:%S")
            age = (_dt.datetime.utcnow() - seen).total_seconds()
        except ValueError:
            pass
        return {"installed": True, "active": age is not None and age < 30, "age": age, "version": info.get("version"),
                "outdated": info.get("version") != CK.HELPER_VERSION, "ue": info.get("ue") or None,
                "tried": [t.strip() for t in (info.get("tried") or "").split(" | ") if t.strip()][:40]}

    @app.post("/api/gta/automod/cook/helper/{k}")
    def cook_helper(k: str):
        """Het hulpje (en de installatie) in <game>/ModLab-cook/_helper/ op de game-pc zetten. Daar één keer
        install-helper.bat dubbelklikken; daarna cookt het hulpje vanzelf als ModLab daarom vraagt."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        if not g.get("path"):
            raise HTTPException(404, "gamemap niet gevonden")
        dest = G.join(g["path"], CK.DIR_NAME, CK.HELPER_DIR)
        for rel, data in CK.helper_files().items():
            with G.open_write(f, G.join(dest, rel)) as out:
                out.write(data)
        rt = a.root(f)
        return {"folder": dest[len(rt):].lstrip("/") if rt else dest, "version": CK.HELPER_VERSION,
                "helper": helper_state(f, g)}

    @app.get("/api/gta/automod/cook/{k}/{target}.zip")
    def cook_zip(k: str, target: str):
        T.game_key(k)
        if not MODEL_RE.fullmatch(target):
            raise HTTPException(400, "ongeldige modelnaam")
        p = exp / k / f"cook-{target}.zip"
        if not p.is_file():
            raise HTTPException(404, "nog geen cookset voor deze auto")
        return FileResponse(p, media_type="application/zip", filename=f"modlab-cook-{k}-{target}.zip")

    def cook_out(f, g, target):
        out = G.join(kit_rel(g, target), "out")
        d = f.find(out)
        res = {"pak": None, "size": None, "done": None, "log": "", "state": None}
        if not d:
            return d, res
        for e in f.listdir(d):
            low = e.name.lower()
            if low == "state.txt":
                res["state"] = f.read_bytes(G.join(d, e.name)).decode("utf-8", "replace").strip().split("\t")
                continue
            if low.endswith(".pak") and not e.is_dir:
                res["pak"], res["size"] = e.name, e.size
            elif low == "done.txt":
                res["done"] = f.read_bytes(G.join(d, e.name)).decode("utf-8", "replace").strip().split("\t")
            elif low == "cook.log":
                res["log"] = f.read_bytes(G.join(d, e.name))[-6000:].decode("utf-8", "replace")
        return d, res

    @app.get("/api/gta/automod/cook/{k}/{target}/status")
    def cook_status(k: str, target: str):
        T.game_key(k)
        if not MODEL_RE.fullmatch(target):
            raise HTTPException(400, "ongeldige modelnaam")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        kit = f.find(kit_rel(g, target))
        _d, res = cook_out(f, g, target) if kit else (None, {"pak": None, "size": None, "done": None, "log": "",
                                                              "state": None})
        pending = bool(kit and f.find(G.join(kit_rel(g, target), "request.txt")))
        return {"kit": bool(kit), "pending": pending, "running": bool(res["state"] and res["state"][0] == "running"),
                "helper": helper_state(f, g), "game_running": a.running(f, g), **res}

    @app.post("/api/gta/automod/cook/{k}/{target}/install")
    def cook_install(k: str, target: str, body: dict):
        """De pak die cook.bat in out/ gezet heeft naar Auto's vervangen halen en installeren (met back-up)."""
        T.game_key(k)
        if not MODEL_RE.fullmatch(target):
            raise HTTPException(400, "ongeldige modelnaam")
        if not getattr(C, "gta_cars", None) or not hasattr(C.gta_cars, "install"):
            raise HTTPException(503, "de plugin Auto's vervangen is niet geladen")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        d, res = cook_out(f, g, target)
        if not res["pak"]:
            raise HTTPException(404, "nog geen gecookte pak: dubbelklik eerst cook.bat in de cookset op de game-pc")
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", res["pak"])
        dest = C.gta_cars.root / name
        tmp = dest.with_suffix(".part")
        with f.open(G.join(d, res["pak"])) as src, open(tmp, "wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)
        fixed = dest.with_suffix(".fixed")
        try:            # materials and model to the game's format (a stock Unreal stores them differently)
            if ue4de.fix_pak(tmp, fixed):
                fixed.replace(tmp)
            car = load_json(exp / k / f"cook-{target}" / "modlab" / "vehicle.json", {})
            if "paint_mode" in car and car.get("pak_name") == name:       # wheel, glass and damage (plugins/ue4car.py)
                wheel = exp / k / f"wheel-{target}.npz"
                bp = g.get("base_pak")
                if not bp:
                    raise ue4car.CarError("basis-pak niet gevonden")
                with f.open(bp) as h:
                    base = ue4pak.Pak(h, f.size(bp))
                    ue4car.finish_pak(tmp, fixed, car, ue4car.load_wheel(wheel) if wheel.is_file() else [], base.read)
                fixed.replace(tmp)
        except (ue4de.DEError, ue4car.CarError, ue4pkg.PackageError, ue4asset.AssetError, ue4pak.PakError, struct.error, IndexError, KeyError) as e:
            fixed.unlink(missing_ok=True)
            tmp.unlink(missing_ok=True)
            raise HTTPException(409, f"de materialen of het model in de gecookte pak zijn niet om te zetten naar het formaat van de game: {e}")
        tmp.replace(dest)
        dry = body.get("dry_run", True)
        r = C.gta_cars.install({"package": name, "game": k, "dry_run": dry})
        if not dry and target not in (r.get("cars") or []):
            r.setdefault("warnings", []).append({"nl": f"De pak vervangt niet {target} maar {', '.join(r.get('cars') or [])}.",
                                                 "en": f"The pak does not replace {target} but {', '.join(r.get('cars') or [])}."})
        return r

    @app.get("/api/gta/automod/export/{k}/{target}.zip")
    def export_zip(k: str, target: str):
        T.game_key(k)
        if not MODEL_RE.fullmatch(target):
            raise HTTPException(400, "ongeldige modelnaam")
        p = exp / k / f"{target}.zip"
        if not p.is_file():
            raise HTTPException(404, "nog geen export voor deze auto")
        return FileResponse(p, media_type="application/zip", filename=f"{k}-{target}-export.zip")

    @app.post("/api/gta/automod/forget")
    def forget(body: dict):
        """Haal de koppeling 'deze auto is vervangen door die mod' weg (de toegepaste onderdelen blijven staan:
        zet ze terug op hun eigen pagina)."""
        k = T.game_key(str(body.get("game") or ""))
        target = str(body.get("target") or "").lower()
        with lock:
            st = state()
            gone = st.get(k, {}).pop(target, None)
            save_json(STATE, st)
        return {"removed": bool(gone)}
