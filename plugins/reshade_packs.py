"""Plugin: ReShade-effectpakketten. Downloadt de effectpakketten uit de lijst van de ReShade-installer.

Wie ReShade op een game installeert, krijgt in de installer de lijst 'Select effect packages to install' (Standard
effects, SweetFX, qUINT, ...). Die lijst is EffectPackages.ini in de tak 'list' van crosire/reshade-shaders. Deze plugin
haalt dezelfde lijst op en zet alle (of de gekozen) pakketten in data/reshade/shaders/<pakket>/, zodat de ReShade-editor
alle effecten kent zonder dat je zelf repo's hoeft te klonen.

Per pakket doet ModLab wat de installer doet (crosire/reshade, setup/MainWindow.xaml.cs,
InstallStep_InstallEffectPackage):
  - de zip van DownloadUrl ophalen;
  - de map 'Shaders' zoeken (de eerste in de zoekvolgorde van de installer; anders de map met .fx-bestanden met het
    kortste pad) en de map 'Textures';
  - de .fx-bestanden uit DenyEffectFiles weglaten;
  - al het andere uit die twee mappen overnemen, behalve add-ons (.addon, .addon32, .addon64).
Bewust anders dan de installer:
  - zonder map 'Textures' neemt ModLab geen textures over (de installer pakt dan de eerste map met afbeeldingen; bij de
    pakketten van nu is dat documentatie);
  - uitvoerbare bestanden (.exe, .dll, .bat, ...) worden overgeslagen;
  - een pakket dat mislukt, houdt de andere niet tegen;
  - bestaat de tak uit de lijst niet meer (HTTP 404), dan probeert ModLab de standaardtak van de repo.

De bestanden blijven per pakket bij elkaar:
    data/reshade/shaders/<pakket>/Shaders/...          hoort in InstallPath (bv. .\\reshade-shaders\\Shaders\\qUINT)
    data/reshade/shaders/<pakket>/Textures/...         hoort in TextureInstallPath
    data/reshade/shaders/<pakket>/modlab-package.json  bron, sha256 van de zip, datum, lijst van effecten
Alleen mappen met zo'n modlab-package.json worden door deze plugin vervangen of verwijderd: eigen mappen in shaders/
blijven staan. De laatst opgehaalde lijst en tijdelijke bestanden staan in data/reshade/packages/.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import shutil
import socket
import threading
import time
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urljoin, urlparse

from fastapi import HTTPException

ID = "reshade_packs"
NAME = "ReShade-effectpakketten"
SCRIPT = ""
OPS = []

LIST_URL = "https://raw.githubusercontent.com/crosire/reshade-shaders/list/EffectPackages.ini"
LIST_MAX = 2 << 20        # de lijst zelf is ongeveer 25 kB
LIST_TTL = 600            # seconden dat een opgehaalde lijst geldig blijft zonder opnieuw te vragen
ZIP_MAX = 400 << 20       # download per pakket (het grootste pakket is nu 33 MB)
UNPACK_MAX = 600 << 20    # uitgepakt per pakket
FILES_MAX = 5000          # bestanden per pakket
MIN_FREE = 500 << 20      # vrije ruimte die er moet zijn voor we beginnen
MANIFEST = "modlab-package.json"
UA = "ModLab (ReShade effect packages)"
# zoals de installer: add-ons horen niet bij de effecten. Uitvoerbare bestanden hebben in een shadermap niets te zoeken.
SKIP_EXT = (".addon", ".addon32", ".addon64", ".exe", ".dll", ".sys", ".scr", ".com", ".msi", ".bat", ".cmd", ".ps1",
            ".vbs", ".lnk", ".jar")
# niet toegestaan in een bestandsnaam: wat Windows weigert, plus ' en ` (de bestandslijst in de editor zet namen in
# de pagina; een pakket hoort die tekens niet nodig te hebben)
BAD_NAME = re.compile(r'[<>:"|?*\'`\x00-\x1f\x7f]')
GITHUB_ZIP = re.compile(r"^https://github\.com/([^/]+)/([^/]+)/archive/(?:refs/heads/)?.+\.zip$", re.I)


class NotFound(HTTPException):
    """De server gaf 404: het bestand (of de tak) bestaat niet."""


class Cancelled(Exception):
    """De gebruiker heeft de download gestopt."""


# ------------------------------------------------------------------ de lijst van de installer
def slug(name: str) -> str:
    """Pakketnaam -> mapnaam (en id): 'qUINT by Marty McFly' -> 'qUINT_by_Marty_McFly'."""
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "")).strip("._-")[:80]


def _split(value) -> list:
    return [x.strip() for x in str(value or "").split(",") if x.strip()]


def parse_list(text: str) -> list:
    """EffectPackages.ini -> pakketten, in de volgorde van de installer (op sectienaam)."""
    secs, cur = {}, None
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith((";", "#", "//")):
            continue
        if line.startswith("[") and "]" in line:
            cur = secs.setdefault(line[1:line.index("]")], {})
            continue
        if cur is not None and "=" in line:
            k, v = line.split("=", 1)
            cur[k.strip()] = v.strip()
    out, seen = [], set()
    for sec in sorted(secs):
        s = secs[sec]
        name, url = s.get("PackageName", ""), s.get("DownloadUrl", "")
        if not name or not url:
            continue
        pid = slug(name) or slug("package_" + sec)
        if not pid:
            continue
        if pid.lower() in seen:
            pid = slug(f"{pid}_{sec}")
        seen.add(pid.lower())
        deny = _split(s.get("DenyEffectFiles"))
        low = {d.lower() for d in deny}
        required = s.get("Required") == "1"
        out.append({"id": pid, "section": sec, "name": name, "description": s.get("PackageDescription", ""),
                    "url": url, "repository": s.get("RepositoryUrl", ""), "install_path": s.get("InstallPath", ""),
                    "texture_install_path": s.get("TextureInstallPath", ""), "required": required,
                    "enabled": required or s.get("Enabled") == "1", "deny": deny,
                    "effect_files": [f for f in _split(s.get("EffectFiles")) if f.lower() not in low]})
    return out


def default_branch_url(url: str):
    """GitHub-zip van een tak -> zip van de standaardtak van dezelfde repo (None als het geen GitHub-zip is)."""
    m = GITHUB_ZIP.match(str(url or ""))
    if not m or url.lower().endswith("/archive/head.zip"):
        return None
    return f"https://github.com/{m.group(1)}/{m.group(2)}/archive/HEAD.zip"


# ------------------------------------------------------------------ downloaden
def check_url(url: str):
    """Alleen https naar een publiek adres: de lijst komt van buiten, dus geen verzoeken naar het eigen netwerk."""
    u = urlparse(str(url or ""))
    if u.scheme != "https" or not u.hostname or u.username or u.password:
        raise HTTPException(502, f"geen gewone https-link: {str(url)[:120]}")
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)
    except OSError:
        raise HTTPException(502, f"{u.hostname} niet gevonden: heeft de server internet?")
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise HTTPException(502, f"{u.hostname} wijst naar het eigen netwerk: niet toegestaan")
    return u


def fetch(url, dest=None, limit=ZIP_MAX, progress=None, stop=None):
    """Download met requests (los gezet zodat de tests hem kunnen vervangen, zie C.reshade_packs_fetch).
    dest=None: geeft de bytes terug (de lijst). Anders: schrijft naar dat bestand en geeft {size, sha256, url} terug.
    Doorverwijzingen volgen we zelf, zodat elk adres opnieuw gecontroleerd wordt. progress(bytes, totaal of None),
    stop() -> True om af te breken."""
    import requests
    r = None
    for _ in range(6):
        check_url(url)
        try:
            r = requests.get(url, stream=True, timeout=(15, 60), headers={"User-Agent": UA}, allow_redirects=False)
        except requests.RequestException as e:
            raise HTTPException(502, f"downloaden mislukt: {type(e).__name__}")
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            r.close()
            r = None
            continue
        break
    if r is None:
        raise HTTPException(502, "downloaden mislukt: te veel doorverwijzingen")
    out = None
    try:
        if r.status_code == 404:
            raise NotFound(502, "downloaden mislukt: HTTP 404, het bestand of de tak bestaat niet")
        if r.status_code != 200:
            raise HTTPException(502, f"downloaden mislukt: HTTP {r.status_code}")
        # met Content-Encoding (gzip, zoals bij de lijst) telt Content-Length de verpakte bytes: dan niet vergelijken
        plain = r.headers.get("content-encoding", "").strip().lower() in ("", "identity")
        total = r.headers.get("content-length", "")
        total = int(total) if total.isdigit() and plain else None
        if total is not None and total > limit:
            raise HTTPException(502, f"download is groter dan {limit >> 20} MB")
        sha, size, buf = hashlib.sha256(), 0, bytearray()
        if dest is not None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            out = dest.open("wb")
        for chunk in r.iter_content(1 << 16):
            if stop and stop():
                raise Cancelled()
            size += len(chunk)
            if size > limit:
                raise HTTPException(502, f"download is groter dan {limit >> 20} MB")
            sha.update(chunk)
            if out is not None:
                out.write(chunk)
            else:
                buf += chunk
            if progress:
                progress(size, total)
        if total is not None and size != total:
            raise HTTPException(502, "downloaden mislukt: de verbinding brak af")
        return bytes(buf) if dest is None else {"size": size, "sha256": sha.hexdigest(), "url": url}
    except requests.RequestException as e:
        raise HTTPException(502, f"downloaden mislukt: {type(e).__name__}")
    except OSError as e:   # schijf vol of geen schrijfrechten: dat ligt niet aan de download
        raise HTTPException(507, f"bestand schrijven mislukt: {e.strerror or type(e).__name__}")
    finally:
        if out is not None:
            out.close()
        r.close()


# ------------------------------------------------------------------ de zip van een pakket
def _parts(name: str):
    """Pad in een zip -> tuple van delen; None als het pad niet te vertrouwen is (.., absoluut, vreemde tekens)."""
    name = str(name or "").replace("\\", "/")
    p = [x for x in name.split("/") if x not in ("", ".")]
    if not p or name.startswith("/") or re.match(r"^[A-Za-z]:", p[0]):
        return None
    if any(x == ".." or BAD_NAME.search(x) or x != x.strip() or x.endswith(".") for x in p):
        return None
    return tuple(p)


def _order(dirs: set) -> list:
    """Alle mappen in de volgorde waarin de installer ze afloopt (.NET Framework, AllDirectories): per map de submappen
    op naam, en telkens eerst de diepte in."""
    kids = {}
    for d in dirs:
        if d:
            kids.setdefault(d[:-1], []).append(d)
    out, todo = [], [()]
    while todo:
        d = todo.pop()
        out.append(d)
        todo.extend(sorted(kids.get(d, ()), key=lambda x: x[-1].upper(), reverse=True))
    return out


def _first_named(order: list, want: str):
    """Eerste map met deze naam (niet hoofdlettergevoelig, zoals op Windows). De installer meldt een treffer zodra hij
    de map erboven afloopt: daarom kijken we per map naar de submappen."""
    kids = {}
    for d in order:
        if d:
            kids.setdefault(d[:-1], []).append(d)
    for d in order:
        for c in kids.get(d, ()):
            if c[-1].lower() == want:
                return c
    return None


def plan_zip(infos, deny=()) -> dict:
    """Welke bestanden uit de zip komen waar. infos: zipfile.ZipInfo's. Geeft
    {shader_dir, texture_dir, items: [(ZipInfo, doelpad-delen, grootte)], effects, denied, skipped, bytes}."""
    files, dirs, skipped = [], {()}, []
    for i in infos:
        p = _parts(i.filename)
        link = (i.external_attr >> 16) & 0o170000 == 0o120000
        if p is None or link:
            if not i.is_dir():
                skipped.append(i.filename[:200])
            continue
        if i.is_dir():
            dirs.update(p[:n] for n in range(1, len(p) + 1))
            continue
        dirs.update(p[:n] for n in range(1, len(p)))
        files.append((p, i))
    order = _order(dirs)
    rank = {d: n for n, d in enumerate(order)}
    fx_dirs = {p[:-1] for p, _ in files if p[-1].lower().endswith(".fx")}
    if not fx_dirs:
        raise HTTPException(502, "geen .fx-bestanden in de zip: dit is geen effectpakket")
    shader_dir = _first_named(order, "shaders")
    if shader_dir is None:   # geen map 'Shaders': de map met .fx-bestanden met het kortste pad
        shader_dir = min(fx_dirs, key=lambda d: (len("/".join(d)), rank[d]))
    texture_dir = _first_named(order, "textures")
    low = {str(d).lower() for d in deny}
    items, effects, denied, total = [], [], [], 0
    for p, i in sorted(files, key=lambda f: f[0]):
        for src, top in ((shader_dir, "Shaders"), (texture_dir, "Textures")):
            if src is None or p[:len(src)] != src or len(p) <= len(src):
                continue
            rel = p[len(src):]
            if rel[-1].lower().endswith(SKIP_EXT):
                skipped.append("/".join(p))
                continue
            if top == "Shaders" and rel[-1].lower().endswith(".fx"):
                if rel[-1].lower() in low:
                    denied.append("/".join(rel))
                    continue
                effects.append("/".join(rel))
            items.append((i, (top,) + rel, i.file_size))
            total += i.file_size
    if not effects:
        raise HTTPException(502, "geen .fx-bestanden in de map met shaders: dit is geen effectpakket")
    if len(items) > FILES_MAX:
        raise HTTPException(502, f"pakket heeft meer dan {FILES_MAX} bestanden")
    if total > UNPACK_MAX:
        raise HTTPException(502, f"pakket pakt uit tot meer dan {UNPACK_MAX >> 20} MB")
    return {"shader_dir": "/".join(shader_dir), "texture_dir": "/".join(texture_dir) if texture_dir else None,
            "items": items, "effects": effects, "denied": denied, "skipped": skipped, "bytes": total}


def extract(zf, plan: dict, dest: Path, stop=None) -> int:
    """Pakt de bestanden uit het plan uit onder dest. Geeft het aantal geschreven bytes terug."""
    root = dest.resolve()
    done = 0
    for info, rel, size in plan["items"]:
        if stop and stop():
            raise Cancelled()
        out = root.joinpath(*rel)
        if root not in out.resolve().parents:
            raise HTTPException(502, "pad in de zip valt buiten de pakketmap")
        out.parent.mkdir(parents=True, exist_ok=True)
        left = size
        with zf.open(info) as src, out.open("wb") as dst:
            while True:
                chunk = src.read(1 << 16)
                if not chunk:
                    break
                left -= len(chunk)
                if left < 0:
                    raise HTTPException(502, "zip klopt niet: een bestand is groter dan aangegeven")
                dst.write(chunk)
        done += size
    return done


# ------------------------------------------------------------------ plugin
def register(app, C):
    base = (C.DATA / "reshade").resolve()
    shaders = base / "shaders"
    work = base / "packages"
    tmp = work / "tmp"
    # bewust geen .ini: de AI-assistent biedt elke .ini onder data/reshade als basis-preset aan
    cache = work / "EffectPackages.list"
    shaders.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)   # resten van een download die door een herstart is afgebroken
    lock = threading.Lock()
    list_lock = threading.Lock()
    LIST = {"at": 0.0, "fetched": None, "packages": None, "error": None, "stale": False}
    JOB = {"state": "idle", "started": None, "finished": None, "total": 0, "done": 0, "current": None,
           "current_id": None, "phase": None, "bytes": 0, "bytes_total": None, "results": [], "cancel": False}
    C.reshade_packs_fetch = fetch

    def get_list(refresh=False):
        """De pakketlijst: van internet (hooguit elke LIST_TTL seconden), anders de laatst opgehaalde van schijf."""
        with list_lock:
            now = time.time()
            if LIST["packages"] is not None and not refresh and now - LIST["at"] < LIST_TTL:
                return dict(LIST)
            try:
                raw = C.reshade_packs_fetch(LIST_URL, limit=LIST_MAX)
                pk = parse_list(raw.decode("utf-8-sig", "replace"))
                if not pk:
                    raise HTTPException(502, "de pakketlijst is leeg of onleesbaar")
                part = cache.with_suffix(".part")
                part.write_bytes(raw)
                part.replace(cache)
                LIST.update(at=now, fetched=now, packages=pk, error=None, stale=False)
            except HTTPException as e:
                try:
                    pk = parse_list(cache.read_text(encoding="utf-8-sig", errors="replace"))
                    when = cache.stat().st_mtime
                except OSError:
                    pk = []
                if not pk:
                    raise HTTPException(502, f"pakketlijst ophalen mislukt: {e.detail}")
                # over een minuut opnieuw proberen, tot dan de bewaarde lijst
                LIST.update(at=now - LIST_TTL + 60, fetched=when, packages=pk, error=str(e.detail), stale=True)
            return dict(LIST)

    def manifest(d: Path):
        try:
            m = json.loads((d / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return m if isinstance(m, dict) and m.get("modlab_package") else None

    def summary(m: dict) -> dict:
        return {"at": m.get("downloaded"), "effects": len(m.get("effects") or []), "files": m.get("files", 0),
                "bytes": m.get("bytes", 0), "sha256": m.get("sha256"), "url": m.get("url"),
                "default_branch": bool(m.get("default_branch"))}

    def duplicates() -> list:
        """.fx-bestanden die in meer dan één map onder shaders/ staan: ReShade en de editor kennen een effect op
        bestandsnaam, dus twee keer hetzelfde bestand geeft dubbele effecten."""
        seen = {}
        for pack in sorted(p for p in shaders.iterdir() if p.is_dir()):
            for fx in pack.rglob("*.fx"):
                seen.setdefault(fx.name.lower(), {"file": fx.name, "packs": []})
                if pack.name not in seen[fx.name.lower()]["packs"]:
                    seen[fx.name.lower()]["packs"].append(pack.name)
        return sorted((v for v in seen.values() if len(v["packs"]) > 1), key=lambda v: v["file"].lower())

    def pack_dir(pid: str) -> Path:
        """De map van een pakket; een bestaande map telt ook als alleen de hoofdletters verschillen."""
        return next((p for p in shaders.iterdir() if p.is_dir() and p.name.lower() == pid.lower()), shaders / pid)

    def job_view() -> dict:
        return {**{k: v for k, v in JOB.items() if k != "results"}, "results": list(JOB["results"])}

    # ------------------------------------------------------------------ één pakket
    def stopped():
        return JOB["cancel"]

    def progress(n, total):
        JOB["bytes"], JOB["bytes_total"] = n, total

    def install_one(p: dict) -> dict:
        d = pack_dir(p["id"])
        if d.exists() and manifest(d) is None:
            raise HTTPException(409, f"de map shaders/{d.name} bestaat al en komt niet van ModLab: hernoem of "
                                     f"verwijder die map eerst")
        zpath, stage, old = tmp / (p["id"] + ".zip"), tmp / p["id"], tmp / (p["id"] + ".old")
        tmp.mkdir(parents=True, exist_ok=True)
        for x in (stage, old):
            shutil.rmtree(x, ignore_errors=True)
        default_branch = False
        try:
            got = C.reshade_packs_fetch(p["url"], dest=zpath, limit=ZIP_MAX, progress=progress, stop=stopped)
        except NotFound:
            alt = default_branch_url(p["url"])
            if not alt:
                raise
            got = C.reshade_packs_fetch(alt, dest=zpath, limit=ZIP_MAX, progress=progress, stop=stopped)
            default_branch = True
        JOB["phase"] = "extract"
        try:
            with zipfile.ZipFile(zpath) as zf:
                plan = plan_zip(zf.infolist(), p["deny"])
                extract(zf, plan, stage, stopped)
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as e:
            raise HTTPException(502, f"de download is geen leesbare zip ({type(e).__name__})")
        man = {"modlab_package": 1, "id": p["id"], "name": p["name"], "description": p["description"],
               "repository": p["repository"], "list_url": p["url"], "url": got["url"],
               "default_branch": default_branch, "sha256": got["sha256"], "zip_size": got["size"],
               "install_path": p["install_path"], "texture_install_path": p["texture_install_path"],
               "shader_dir": plan["shader_dir"], "texture_dir": plan["texture_dir"], "effects": plan["effects"],
               "denied": plan["denied"], "skipped": plan["skipped"][:200], "files": len(plan["items"]),
               "bytes": plan["bytes"], "downloaded": time.time()}
        (stage / MANIFEST).write_text(json.dumps(man, indent=1), encoding="utf-8")
        JOB["phase"] = "install"
        with lock:   # de wissel: oude versie opzij, nieuwe erin, oude weg
            if d.exists():
                shutil.move(str(d), str(old))
            try:
                shutil.move(str(stage), str(d))
            except OSError:
                if old.exists() and not d.exists():
                    shutil.move(str(old), str(d))
                raise
        shutil.rmtree(old, ignore_errors=True)
        zpath.unlink(missing_ok=True)
        return {**summary(man), "denied": len(plan["denied"]), "skipped": len(plan["skipped"])}

    def run(todo: list):
        results = []
        try:
            for n, p in enumerate(todo):
                if JOB["cancel"]:
                    break
                JOB.update(current=p["name"], current_id=p["id"], phase="download", bytes=0, bytes_total=None)
                try:
                    results.append({"id": p["id"], "name": p["name"], "ok": True, **install_one(p)})
                except Cancelled:
                    break
                except HTTPException as e:
                    results.append({"id": p["id"], "name": p["name"], "ok": False, "error": str(e.detail)})
                except Exception as e:  # noqa: BLE001  één pakket mag de rest niet tegenhouden
                    results.append({"id": p["id"], "name": p["name"], "ok": False,
                                    "error": f"{type(e).__name__}: {str(e)[:200]}"})
                JOB.update(done=n + 1, results=list(results))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            JOB.update(state="cancelled" if JOB["cancel"] and JOB["done"] < JOB["total"] else "done",
                       finished=time.time(), current=None, current_id=None, phase=None, results=list(results))

    # ------------------------------------------------------------------ endpoints
    @app.get("/api/reshade/packages")
    def packages(refresh: bool = False):
        """De lijst van de installer, met per pakket of het al op de server staat."""
        lst = get_list(refresh)
        have = {}
        for d in sorted(p for p in shaders.iterdir() if p.is_dir()):
            m = manifest(d)
            have[d.name.lower()] = (d.name, m)
        out, known = [], set()
        for p in lst["packages"]:
            known.add(p["id"].lower())
            name, m = have.get(p["id"].lower(), (None, None))
            out.append({**{k: p[k] for k in ("id", "name", "description", "repository", "url", "install_path",
                                             "texture_install_path", "required", "enabled")},
                        "listed_effects": len(p["effect_files"]), "downloaded": summary(m) if m else None,
                        # er staat al een eigen map met deze naam: die laat ModLab met rust
                        "blocked": bool(name) and m is None})
        orphans = [{"id": name, "name": m.get("name") or name, "downloaded": summary(m)}
                   for low, (name, m) in sorted(have.items()) if m and low not in known]
        got = [p for p in out if p["downloaded"]]
        return {"source": LIST_URL, "fetched": lst["fetched"], "stale": lst["stale"], "error": lst["error"],
                "packages": out, "orphans": orphans, "duplicates": duplicates(),
                "totals": {"packages": len(out), "downloaded": len(got),
                           "effects": sum(p["downloaded"]["effects"] for p in got),
                           "bytes": sum(p["downloaded"]["bytes"] for p in got)},
                "job": job_view()}

    @app.post("/api/reshade/packages/download")
    def download(body: dict):
        """Start de download. body: {"ids": [...]} voor een keuze, zonder ids (of {"all": true}) alle pakketten."""
        lst = get_list()["packages"]
        ids = (body or {}).get("ids")
        if ids is None or (body or {}).get("all"):
            todo = list(lst)
        else:
            if not isinstance(ids, list):
                raise HTTPException(400, "ids moet een lijst zijn")
            by = {p["id"].lower(): p for p in lst}
            unknown = [str(i) for i in ids if str(i).lower() not in by]
            if unknown:
                raise HTTPException(400, f"onbekend pakket: {', '.join(unknown)[:200]}")
            todo = [by[k] for k in dict.fromkeys(str(i).lower() for i in ids)]
        if not todo:
            raise HTTPException(400, "kies minstens één pakket")
        free = shutil.disk_usage(base).free
        if free < MIN_FREE:
            raise HTTPException(507, f"te weinig vrije ruimte op de server: {free / 1e6:.0f} MB vrij, "
                                     f"{MIN_FREE >> 20} MB nodig")
        with lock:
            if JOB["state"] == "running":
                raise HTTPException(409, "er loopt al een download van effectpakketten")
            JOB.update(state="running", started=time.time(), finished=None, total=len(todo), done=0, current=None,
                       current_id=None, phase=None, bytes=0, bytes_total=None, results=[], cancel=False)
        threading.Thread(target=run, args=(todo,), name="reshade-packs", daemon=True).start()
        return {"started": True, "total": len(todo)}

    @app.get("/api/reshade/packages/job")
    def job():
        return job_view()

    @app.post("/api/reshade/packages/cancel")
    def cancel():
        """Stopt na het bestand dat nu binnenkomt; pakketten die al klaar zijn, blijven staan."""
        if JOB["state"] == "running":
            JOB["cancel"] = True
        return job_view()

    @app.delete("/api/reshade/packages/{pid}")
    def remove(pid: str):
        """Verwijdert een gedownload pakket van de server (alleen mappen die ModLab zelf heeft gedownload)."""
        if slug(pid) != pid or not pid:
            raise HTTPException(400, "ongeldige pakketnaam")
        with lock:
            if JOB["state"] == "running":
                raise HTTPException(409, "er loopt al een download van effectpakketten")
            d = pack_dir(pid)
            if not d.is_dir():
                raise HTTPException(404, "pakket niet gevonden op de server")
            if manifest(d) is None:
                raise HTTPException(409, f"de map shaders/{d.name} komt niet van ModLab: die verwijdert ModLab niet")
            shutil.rmtree(d)
        return {"deleted": d.name}
