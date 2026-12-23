"""ModLab — universele mod-server. Elke mod-soort is een plugin die z'n eigen endpoints registreert."""
from __future__ import annotations

import asyncio
import contextvars
import functools
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import uuid
import zipfile
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

HERE = Path(__file__).resolve().parent
DATA = Path(os.environ.get("MODLAB_DATA", "/data"))
GAME_REF = os.environ.get("MODLAB_GAME_REF", "")
# In de container staat de tool in /app/tools/fh6synth; lokaal (zonder Docker) in vendor/fh6synth naast app.py.
_TOOL_DEFAULT = Path("/app/tools/fh6synth")
if not _TOOL_DEFAULT.is_dir():
    _TOOL_DEFAULT = HERE / "vendor" / "fh6synth"
TOOL = Path(os.environ.get("MODLAB_TOOL", str(_TOOL_DEFAULT)))
JOBS, UPLOAD = DATA / "jobs", DATA / "uploads"
for p in (DATA, JOBS, UPLOAD):
    p.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(HERE))
from plugins import data_backup, database, instance  # noqa: E402
# one instance per data folder: before anything else touches the files or the jobs of the previous run
instance.claim(DATA)
for p in DATA.glob(".mediapc-*.zip"):   # download that was cut off by a restart
    p.unlink(missing_ok=True)
database.prepare(DATA)
from plugins import reshade, fh6_handling, fh6_backup, fh6_owncopy, reshade_ingame, reshade_packs  # noqa: E402
from plugins import fh6_mycopies  # noqa: E402
from plugins import fh6_handling_overview, fh6_tuning, fh6_livery, fh6_settings, fh6_textures, fh6_addon, fh6_parts  # noqa: E402
from plugins import ai_assistant, fh6_branding, fh6_weergod, fh6_map, fh6_crashlog  # noqa: E402
from plugins import fh6_mods, fh6_telemetry2, fh6_lucht  # noqa: E402
from plugins import fh6_tirefx, fh6_quickstart, fh6_hud, fh6_lights  # noqa: E402
from plugins import fh6_fxvalues, fh6_menu  # noqa: E402
from plugins import i18n_server  # noqa: E402
from plugins import crashlog, self_update  # noqa: E402  Beheer: crashlog en zelfupdate
from plugins import gamepc  # noqa: E402  Game PC control over OpenSSH
from plugins import fh6audio  # noqa: E402  FH6 Audio: alle audio-onderdelen in één plugin (plugins/fh6audio/)
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_light, gta_soundpack, gta_hdtex, gta_viewdist, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_effects, gta_hdtex, gta_viewdist, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_hdtex, gta_viewdist, gta_relief, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_wet, gta_soundpack, gta_hdtex, gta_viewdist, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_night, gta_soundpack, gta_hdtex, gta_viewdist, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_hdtex, gta_viewdist, gta_explosions, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_hdtex, gta_viewdist, gta_people, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_hdtex, gta_viewdist, gta_nature, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_dlss, gta_soundpack, gta_hdtex, gta_viewdist, unreal_engine, source_health  # noqa: E402
from plugins import gta_trilogy, gta_handling, gta_trainer, gta_cars, gta_menu, gta_audio, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_rain, gta_soundpack, gta_hdtex, gta_viewdist, unreal_engine, source_health  # noqa: E402
from plugins import mod_catalog  # noqa: E402
from plugins import gamepc_errors  # noqa: E402  leesbare 409/503/502 voor fouten van de game-pc
from plugins import dircache, webfiles  # noqa: E402
from plugins import auth  # noqa: E402  ingebouwde login met MFA
from plugins import appearance  # noqa: E402  huisstijl: accentkleur, achtergrond, logo
from plugins import storage  # noqa: E402  grens en opruimen voor uploads en jobs

SAFE = re.compile(r"[^A-Za-z0-9._-]")
# Controleronde 20-12: bovengrens voor /api/uploads (opnames, video's, game-zips); standaard 4 GB
MAX_UPLOAD = int(float(os.environ.get("MODLAB_MAX_UPLOAD_MB", "4096")) * (1 << 20))
# project-zip: grenzen voor het uitgepakte geheel (een kleine zip kan heel groot uitpakken)
PROJECT_MAX_BYTES = int(float(os.environ.get("MODLAB_PROJECT_MAX_MB", "4096")) * (1 << 20))
PROJECT_MAX_FILES = 5000
# mappen en bestanden in de datamap met geheimen (login, SSH-sleutel game-pc, AI-sleutels, SMB-wachtwoord,
# GitHub-gegevens van de mod-catalogus): nooit invoer voor een tool of een kopie naar een job
SECRET_DIRS = {"auth", "gamepc", "ai", "update", "secrets", database.COPIES, data_backup.FOLDER}
# de enige uitzondering in "ai": opnames die de AI-worker opschoonde (ai_assistant.clean_target), rechtstreeks in die map
CLEAN_DIR = ("ai", "audio-clean")
CLEAN_NAME = re.compile(r".*_ai_[0-9a-f]{20}\.wav")
SECRET_FILES = {"source.json", "modlab.db", "modlab.db-wal", "modlab.db-shm"}
# omgeving voor externe tools: alleen wat ze nodig hebben, nooit de geheimen van ModLab (MODLAB_SECRET_KEY, tokens)
TOOL_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "PYTHONPATH", "PYTHONUNBUFFERED",
                 "PYTHONDONTWRITEBYTECODE", "PYTHONIOENCODING", "FH6SYNTH_JOBS", "MODLAB_AUDIOCORE",
                 "MODLAB_ANALYSIS_MB", "FREESOUND_API_KEY", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")


def tool_env():
    return {k: os.environ[k] for k in TOOL_ENV_KEEP if k in os.environ}


def secret_path(q: Path) -> bool:
    """True als q (al opgelost met resolve(), zoals in safe_path) in de datamap een bestand of map met geheimen is
    (zie SECRET_DIRS / SECRET_FILES / CLEAN_DIR). Rekent alleen met de padnaam; raakt het bestandssysteem niet aan."""
    try:
        rel = q.relative_to(DATA.resolve())
    except ValueError:
        return False
    parts = rel.parts
    if not parts:
        return False
    name = parts[-1].lower()
    cleaned = parts[:-1] == CLEAN_DIR and CLEAN_NAME.fullmatch(parts[-1])
    return ((parts[0] in SECRET_DIRS and not cleaned) or parts[0].startswith((data_backup.OLD, data_backup.WORK))
            or (len(parts) == 1 and name in SECRET_FILES)
            or (parts[0] == "catalog" and name == "settings.json")
            or name.endswith((".key", ".pem")) or name.startswith("id_ed25519") or name.startswith("id_rsa"))


_new_folders = contextvars.ContextVar("new_folders", default=None)


class Ctx:
    """Gedeelde context voor plugins."""
    DATA, JOBS, UPLOAD, TOOL, GAME_REF = DATA, JOBS, UPLOAD, TOOL, GAME_REF
    SEM = asyncio.Semaphore(2)
    unwritten, _writer = {}, None       # job -> (status, exit code) that the database did not take yet
    _writing = set()                    # jobs whose status is being written now
    plugins = []

    def db(self, timeout=10):
        return database.connect(DATA, timeout)

    def newjob(self, jid, pid, oid, argv):
        self.storage.require()
        with closing(self.db()) as c, c:
            c.execute("INSERT INTO jobs(id, plugin, op, status, argv, exit_code, created) VALUES(?,?,?,?,?,?,?)",
                      (jid, pid, oid, "queued", json.dumps(argv), None, time.time()))
        made = _new_folders.get()
        if made and JOBS / jid in made:       # from here on it is a job, with a log to look at
            made.remove(JOBS / jid)

    def setstatus(self, jid, status, code=None):
        with closing(self.db()) as c, c:
            c.execute("UPDATE jobs SET status=?, exit_code=? WHERE id=?", (status, code, jid))

    def new_folder(self, jid):
        """The folder of a job that is being made; see tidy()."""
        d = JOBS / jid
        d.mkdir(parents=True)
        made = _new_folders.get()
        if made is not None:
            made.append(d)
        return d

    def tidy(self, endpoint):
        """For an endpoint that fills a job folder before it calls newjob: when it fails before that, the folder goes."""
        @functools.wraps(endpoint)
        async def run(*args, **kw):
            made = []
            token = _new_folders.set(made)
            try:
                return await endpoint(*args, **kw)
            except BaseException:
                for d in made:
                    await asyncio.to_thread(shutil.rmtree, d, ignore_errors=True)
                raise
            finally:
                _new_folders.reset(token)
        return run

    async def status(self, jid, status, code=None):
        """setstatus for a job that runs: never holds up the server, and a database that is in use or a full disk
        never stops the job. What could not be written is tried again until it is."""
        self.unwritten[jid] = (status, code)
        await self._write(jid)
        if self.unwritten and (self._writer is None or self._writer.done()):
            self._writer = asyncio.create_task(self._write_later())

    async def _write(self, jid):
        """One write per job at a time: two that wait for the database together could store the older status last.
        Whoever is writing also writes what changed in the meantime."""
        if jid in self._writing:
            return
        self._writing.add(jid)
        try:
            while jid in self.unwritten:
                new = self.unwritten[jid]
                await asyncio.to_thread(self.setstatus, jid, *new)
                if self.unwritten.get(jid) == new:
                    del self.unwritten[jid]
        except sqlite3.Error as e:
            print(f"[modlab] status of job {jid} not stored yet: {e}", flush=True)
        finally:
            self._writing.discard(jid)

    async def _write_later(self):
        while self.unwritten:
            await asyncio.sleep(5)
            for jid in list(self.unwritten):
                await self._write(jid)

    def job_row(self, row):
        r = dict(row)
        if r["id"] in self.unwritten:
            r["status"], r["exit_code"] = self.unwritten[r["id"]]
        return r

    def job_dir(self, jid):
        if not re.fullmatch(r"[0-9a-f]{12}", jid or ""):
            raise HTTPException(400, "job-id")
        d = JOBS / jid
        if not d.is_dir():
            raise HTTPException(404, "job bestaat niet")
        return d

    def safe_path(self, p, must_be_dir=False, base=None):
        if not isinstance(p, (str, os.PathLike)) or "\0" in str(p):
            raise HTTPException(400, "ongeldig pad")
        q = Path(p).resolve()
        b = Path(base).resolve() if base else DATA.resolve()
        try:
            q.relative_to(b)
        except ValueError:
            raise HTTPException(400, f"pad moet onder {b} liggen")
        if secret_path(q):
            raise HTTPException(400, "dit pad bevat geheimen van ModLab en is nooit een geldige invoer")
        if must_be_dir and not q.is_dir():
            raise HTTPException(400, "geen map")
        if not must_be_dir and not q.is_file():
            raise HTTPException(400, "geen bestand")
        return str(q)

    def stream(self, f: Path, request: Request, mime="application/octet-stream"):
        size = f.stat().st_size
        rng = re.match(r"bytes=\s*(?=\d|-\d)(\d*)-(\d*)\s*(?:,|$)", request.headers.get("range", ""))   # invalid = no range
        if rng:
            a, b = rng.groups()
            if not a and b.isdigit():           # 'bytes=-500' = de laatste 500 bytes (RFC 9110), niet de eerste
                start, end = max(size - int(b), 0), size - 1
            else:
                start = int(a) if a.isdigit() else 0
                end = min(int(b) if b.isdigit() else size - 1, size - 1)
            if start > end or size == 0:
                raise HTTPException(416, "range", headers={"Content-Range": f"bytes */{size}"})
            n = end - start + 1

            def it():
                with f.open("rb") as fh:
                    fh.seek(start); left = n
                    while left > 0:
                        c = fh.read(min(65536, left))
                        if not c:
                            break
                        left -= len(c); yield c

            return StreamingResponse(it(), 206, media_type=mime,
                headers={"Content-Range": f"bytes {start}-{end}/{size}",
                         "Accept-Ranges": "bytes", "Content-Length": str(n),
                         "Cache-Control": "no-store"})
        return FileResponse(f, media_type=mime,
                            headers={"Accept-Ranges": "bytes", "Cache-Control": "no-store"})

    async def run_cli(self, jid, script, args, cwd, append=False, post=None):
        """Draai een CLI-commando als subprocess; log naar jobs/<id>/log.txt."""
        async with self.SEM:
            await self.status(jid, "running")
            code, p = 0, None
            try:
                mode = "a" if append else "w"
                with (JOBS / jid / "log.txt").open(mode) as f:
                    f.write(f"\n=== {script} {' '.join(args)} ===\n"); f.flush()
                    p = await asyncio.create_subprocess_exec(
                        sys.executable, str(script), *args, cwd=str(cwd), env=tool_env(),
                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
                    async for line in p.stdout:
                        f.write(line.decode(errors="replace")); f.flush()
                    code = await p.wait()
                    f.write(f"[exit {code}]\n"); f.flush()
                if code == 0 and post:
                    await asyncio.to_thread(post, JOBS / jid / "cfg")   # zip maken: niet op de event loop
                await self.status(jid, "done" if code == 0 else "failed", code)
            except Exception as e:
                if p and p.returncode is None:      # nobody reads its output any more
                    p.kill()
                    try:        # read what is left: wait() alone never returns while the pipe is full
                        await asyncio.wait_for(p.communicate(), 10)
                    except TimeoutError:        # a process that the tool started still holds the pipe
                        pass
                await self.broke(jid, e)

    async def broke(self, jid, e):
        """A job that ends with an error of ModLab itself, such as a full disk: failed, also when the log cannot say why."""
        why = f"[modlab] {type(e).__name__}: {e}"
        try:
            with (JOBS / jid / "log.txt").open("a") as f:
                f.write(f"\n{why}\n")
        except OSError:
            print(f"{why} (job {jid})", flush=True)
        await self.status(jid, "failed", -1)

    async def run_plugin(self, jid, plugin, op, argv):
        try:
            await self._run_plugin(jid, plugin, op, argv)
        except Exception as e:
            await self.broke(jid, e)

    async def _run_plugin(self, jid, plugin, op, argv):
        d = JOBS / jid
        cwd, args = TOOL, [op["cli"], *argv]
        post = None
        if op.get("pre") == "unzip":
            cfg = d / "cfg"
            import shutil as _sh

            def unpack():
                _sh.rmtree(cfg, ignore_errors=True)
                cfg.mkdir(parents=True)
                with zipfile.ZipFile(argv[0]) as z:
                    infos = z.infolist()
                    unpacked = sum(i.file_size for i in infos)
                    if len(infos) > PROJECT_MAX_FILES or unpacked > PROJECT_MAX_BYTES:
                        raise OSError(f"te groot uitgepakt ({len(infos)} bestanden, {unpacked // 2**20} MB; "
                                      f"max {PROJECT_MAX_FILES} en {PROJECT_MAX_BYTES // 2**20} MB)")
                    z.extractall(cfg)
            try:
                await asyncio.to_thread(unpack)
            except (zipfile.BadZipFile, OSError) as e:
                (d / "log.txt").write_text(f"[modlab] project-zip niet uit te pakken: {e}\n")
                await self.status(jid, "failed", -1)
                return
            if not (cfg / "config.json").is_file():
                (d / "log.txt").write_text("[modlab] project-zip bevat geen config.json in de hoofdmap\n")
                await self.status(jid, "failed", -1)
                return
            # project van iemand anders: paden uit config.json blijven in de projectmap, uitvoer alleen naar cfg/out
            cwd, args = cfg, ["build", "config.json", "--wav-preview", "--confine", "--out", str(cfg / "out")]
            post = getattr(plugin, "post_install", None)
        elif op.get("cwd") == "out":
            cwd = d / "out"; cwd.mkdir(exist_ok=True)
        await self.run_cli(jid, TOOL / plugin.SCRIPT, args, cwd, post=post)


C = Ctx()
C.storage = storage.Storage(DATA, JOBS, UPLOAD, C.db)
# API-documentatie (Swagger UI, ReDoc, openapi.json) is standaard uit: ze tonen elke route aan wie de pagina bereikt.
# MODLAB_API_DOCS=1 zet ze aan, bv. op een testinstallatie of voor een API-scan.
_API_DOCS = os.environ.get("MODLAB_API_DOCS", "0") == "1"
app = FastAPI(title="ModLab", docs_url="/docs" if _API_DOCS else None, redoc_url="/redoc" if _API_DOCS else None,
              openapi_url="/openapi.json" if _API_DOCS else None)

SECURITY_CONTACT = "https://github.com/jbogaert-labs/modlab/security/advisories/new"
SECURITY_POLICY = "https://github.com/jbogaert-labs/modlab/security/policy"


@app.get("/.well-known/security.txt", include_in_schema=False)
def security_txt():
    """RFC 9116: waar beveiligingsproblemen gemeld worden. Expires schuift mee (altijd 180 dagen vooruit)."""
    expires = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + 180 * 86400))
    body = (f"Contact: {SECURITY_CONTACT}\n"
            f"Expires: {expires}\n"
            f"Policy: {SECURITY_POLICY}\n"
            "Preferred-Languages: en, nl\n")
    return Response(body, media_type="text/plain; charset=utf-8")

# Webcheck ronde 2: security-headers in de app zelf, voor installaties zonder Nginx Proxy Manager ervoor.
# 'unsafe-inline' is nodig: de pagina's gebruiken inline <script> en onclick. Externe bronnen alleen voor
# afbeeldingen en audio (zoekresultaten, Freesound-voorbeelden). Een header die de proxy al zette, blijft staan.
# MODLAB_CSP vervangt de CSP; MODLAB_SECURITY_HEADERS=0 zet alles uit.
CSP_DEFAULT = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
               "img-src 'self' data: blob: https:; media-src 'self' data: blob: https:; connect-src 'self' data: blob:; "
               "font-src 'self' data:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; "
               "form-action 'self'; frame-ancestors 'self'")
SECURITY_HEADERS = {
    b"content-security-policy": os.environ.get("MODLAB_CSP", CSP_DEFAULT).encode(),
    b"x-frame-options": b"SAMEORIGIN",
    b"x-content-type-options": b"nosniff",
    b"referrer-policy": b"strict-origin-when-cross-origin",
    b"permissions-policy": (b"camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), "
                            b"fullscreen=(self), screen-wake-lock=(self)"),
    b"cross-origin-opener-policy": b"same-origin",
}


class SecurityHeaders:
    """Pure ASGI (geen BaseHTTPMiddleware): streams, Range en WebSockets blijven ongemoeid."""

    def __init__(self, app_):
        self.app = app_

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_h(msg):
            if msg["type"] == "http.response.start":
                have = {k.lower(): v for k, v in msg.get("headers", [])}
                msg["headers"] = list(msg.get("headers", [])) + [(k, v) for k, v in SECURITY_HEADERS.items()
                                                                 if k not in have]
                # answers with data are never kept by the browser or a proxy in between
                if b"cache-control" not in have and have.get(b"content-type", b"").startswith(b"application/json"):
                    msg["headers"].append((b"cache-control", b"private, no-store"))
            await send(msg)

        await self.app(scope, receive, send_h)


class CrossSiteGuard:
    """Controleronde 20-12: geen schrijvende verzoeken vanaf een andere site (CSRF). Achter Authentik stuurt de browser
    de login-cookie ook mee als een vreemde pagina een formulier naar ModLab post; uploads (multipart) en POST's met
    alleen query-parameters gingen dan gewoon door. De pagina's van ModLab zelf zijn altijd same-origin. Verzoeken
    zonder Sec-Fetch-Site/Origin (curl, scripts, de AI-worker) blijven toegestaan.
    MODLAB_ALLOWED_ORIGINS: extra toegestane origins (komma's), MODLAB_CSRF_CHECK=0 zet de controle uit."""
    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

    def __init__(self, app_):
        self.app = app_
        self.extra = {o.strip().rstrip("/").lower() for o in os.environ.get("MODLAB_ALLOWED_ORIGINS", "").split(",")
                      if o.strip()}

    def allowed(self, scope):
        h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        origin = h.get("origin", "").strip().rstrip("/").lower()
        if origin and origin in self.extra:
            return True
        site = h.get("sec-fetch-site", "").lower()
        if site in ("cross-site", "same-site"):
            return False
        if site in ("same-origin", "none"):
            return True
        if not origin:
            return True
        if origin == "null":
            return False
        from urllib.parse import urlparse
        net = urlparse(origin).netloc
        hosts = {h.get("host", "").lower()} | {x.strip().lower() for x in h.get("x-forwarded-host", "").split(",")}
        return net in hosts

    async def __call__(self, scope, receive, send):
        if (scope["type"] == "http" and scope.get("method", "GET") not in self.SAFE_METHODS) or scope["type"] == "websocket":
            if not self.allowed(scope):
                if scope["type"] == "websocket":
                    return await send({"type": "websocket.close", "code": 1008})
                resp = JSONResponse({"detail": "Geweigerd: verzoek van een andere site (CSRF-bescherming)",
                                     "detail_en": "Refused: request from another site (CSRF protection)"},
                                    status_code=403)
                return await resp(scope, receive, send)
        return await self.app(scope, receive, send)


# Grootte van een upload nakijken vóór hij gelezen wordt; eerst toegevoegd = binnen de login
app.add_middleware(storage.UploadGuard, storage=C.storage, max_upload=MAX_UPLOAD)
# Ingebouwde login (MODLAB_AUTH=local, standaard) of geen (MODLAB_AUTH=off, achter Authentik e.d.). Vóór de andere
# toegevoegd = een binnenlaag: de CSRF-controle en de security-headers gelden ook voor de login zelf.
C.auth = auth.setup(app, DATA)
if os.environ.get("MODLAB_CSRF_CHECK", "1") != "0":
    app.add_middleware(CrossSiteGuard)
# MODLAB_ALLOWED_HOSTS (komma's, bv. modlab.example.org,192.0.2.10): alleen die Host-namen worden beantwoord. Beschermt
# tegen DNS-rebinding (een vreemde site die haar naam naar het adres van ModLab laat wijzen). 127.0.0.1 en localhost
# blijven altijd toegestaan (healthcheck, game-pc-menu via een tunnel).
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("MODLAB_ALLOWED_HOSTS", "").split(",") if h.strip()]
if ALLOWED_HOSTS:
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS + ["127.0.0.1", "localhost", "testserver"])
app.add_middleware(dircache.ServerTiming)  # time spent on the game PC, for the browser's network tab
app.add_middleware(webfiles.GzipText)
# SecurityHeaders als laatste toegevoegd = buitenste laag: ook een 403 van de guard krijgt de headers
if os.environ.get("MODLAB_SECURITY_HEADERS", "1") != "0":
    app.add_middleware(SecurityHeaders)


@app.exception_handler(RequestValidationError)
async def readable_validation(request: Request, exc: RequestValidationError):
    """Ontbrekende/ongeldige parameters: 400 met een leesbare tekst i.p.v. FastAPI's 422-lijst (die de pagina's als
    [object Object] toonden). Bv. 'Ongeldige aanvraag, parameter ontbreekt: key'."""
    missing, bad = [], []
    for e in exc.errors():
        name = str((e.get("loc") or ["?"])[-1])
        (missing if e.get("type") == "missing" else bad).append(name)
    parts = []
    if missing:
        parts.append("Ongeldige aanvraag, parameter ontbreekt: " + ", ".join(dict.fromkeys(missing)))
    if bad:
        parts.append("Ongeldige aanvraag, ongeldige waarde: " + ", ".join(dict.fromkeys(bad)))
    return JSONResponse({"detail": "; ".join(parts) or "Ongeldige aanvraag", "fields": missing + bad}, status_code=400)

gamepc_errors.register(app)      # vergrendeld bestand / naamconflict / vastgelopen SMB / download weg: geen 500


@app.exception_handler(OSError)
async def name_too_long(request: Request, exc: OSError):
    """Een pad of bestandsnaam uit een aanvraag die het bestandssysteem te lang vindt (ENAMETOOLONG): 400 i.p.v. een
    500 met stacktrace in het log. Andere OSErrors blijven echte serverfouten."""
    import errno
    if exc.errno == errno.ENAMETOOLONG:
        return JSONResponse({"detail": "Ongeldige aanvraag: naam of pad is te lang",
                             "detail_en": "Invalid request: name or path is too long"}, status_code=400)
    raise exc


@app.exception_handler(ValueError)
async def impossible_character(request: Request, exc: ValueError):
    """A character from the request that no path or answer can hold (NUL, half of a surrogate pair): 400 instead of a
    500 with a stack trace. Every other ValueError stays a real server error."""
    half = isinstance(exc, UnicodeEncodeError) and "\ud800" <= exc.object[exc.start] <= "\udfff"
    if half or str(exc).startswith("embedded null "):
        return JSONResponse({"detail": "Ongeldige aanvraag: ongeldig teken in de invoer",
                             "detail_en": "Invalid request: invalid character in the input"}, status_code=400)
    raise exc


@app.exception_handler(sqlite3.OperationalError)
async def database_busy(request: Request, exc: sqlite3.OperationalError):
    """Another program holds the database for longer than the timeout: try again, not a server error."""
    if getattr(exc, "sqlite_errorcode", 0) & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        return JSONResponse({"detail": "De database is even bezet. Probeer het zo opnieuw.",
                             "detail_en": "The database is busy for a moment. Try again shortly."}, status_code=503)
    raise exc


@app.exception_handler(Exception)
async def server_error(request: Request, exc: Exception):
    """Every other error: a readable answer. The crash log and the server log keep the details. This answer is made
    outside all middlewares, so it gets the security headers here."""
    r = JSONResponse({"detail": "Er ging iets mis op de server. Het log van ModLab zegt wat.",
                      "detail_en": "Something went wrong on the server. ModLab's log says what."}, status_code=500)
    if os.environ.get("MODLAB_SECURITY_HEADERS", "1") != "0":
        r.raw_headers.extend(SECURITY_HEADERS.items())
    r.headers["cache-control"] = "no-store"
    return r


def mark_orphaned_jobs():
    """Jobs die bij het starten nog op 'queued' of 'running' staan, draaien niet meer (de taak zat in het geheugen van
    het vorige proces, bv. vóór een herstart of docker compose up). Zet ze op 'interrupted' i.p.v. eeuwig 'queued'."""
    with closing(C.db()) as c, c:
        rows = [r["id"] for r in c.execute("SELECT id FROM jobs WHERE status IN ('queued','running')")]
        c.execute("UPDATE jobs SET status='interrupted', exit_code=-2 WHERE status IN ('queued','running')")
    for jid in rows:
        try:
            with (JOBS / jid / "log.txt").open("a") as f:
                f.write("\n[modlab] onderbroken: de server is herstart terwijl deze job nog niet klaar was. Start hem opnieuw.\n")
        except OSError:
            pass
    return rows


mark_orphaned_jobs()


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.get("/api/health")
def health():
    try:
        with closing(C.db()) as c:
            c.execute("SELECT id FROM jobs LIMIT 1").fetchone()
    except sqlite3.Error as e:
        return JSONResponse({"ok": False, "database": str(e)[:200]}, status_code=503)
    return {"ok": True, "tool": str(TOOL), "game_ref": GAME_REF or None,
            "plugins": [p.ID for p in C.plugins]}


def _git_version(root: Path):
    """Commit uit .git zonder git-binary (lokaal draaien); None als er geen .git is."""
    try:
        g = root / ".git"
        head = (g / "HEAD").read_text().strip()
        if not head.startswith("ref: "):
            return head[:7], None
        ref = head[5:]
        branch = ref[11:] if ref.startswith("refs/heads/") else ref
        f = g / ref
        if f.is_file():
            return f.read_text().strip()[:7], branch
        for line in (g / "packed-refs").read_text().splitlines():
            if line.endswith(" " + ref):
                return line.split()[0][:7], branch
    except OSError:
        pass
    return None


@app.get("/api/version")
def version():
    """Webcheck 9: welke versie draait er. In Docker via de build-arg MODLAB_VERSION (zie README, bijwerken),
    lokaal uit .git."""
    v = os.environ.get("MODLAB_VERSION", "").strip()
    if v:
        return {"version": v, "source": "build"}
    gv = _git_version(HERE)
    if gv:
        return {"version": gv[0] + (f" ({gv[1]})" if gv[1] else ""), "source": "git"}
    return {"version": None, "source": None}


C.version = lambda: version().get("version")   # voor crashlog en zelfupdate


@app.get("/api/plugins")
def plugins():
    # niet elke plugin heeft OPS/NAME (bv. audio_workbench): nooit een 500 om een ontbrekend attribuut
    return [{"ID": getattr(p, "ID", p.__name__.rsplit(".", 1)[-1]), "NAME": getattr(p, "NAME", getattr(p, "ID", "")),
             "OPS": getattr(p, "OPS", [])} for p in C.plugins]


@app.post("/api/uploads")
def upload(file: UploadFile = File(...)):
    name = SAFE.sub("_", file.filename or "upload.bin").lstrip(".") or "upload.bin"   # nooit '.' of '..'
    if len(name) > 150:   # bestandssystemen kappen af bij 255 bytes: lange namen inkorten, extensie behouden
        stem, dot, ext = name.rpartition(".")
        name = (stem[:140] + "." + ext[:9]) if dot and stem and len(ext) <= 9 else name[:150]
    d = UPLOAD / uuid.uuid4().hex[:8]; d.mkdir(parents=True)
    n = 0
    import shutil as _sh
    try:
        with (d / name).open("wb") as f:
            while chunk := file.file.read(1 << 20):
                n += len(chunk)
                if n > MAX_UPLOAD:
                    break
                f.write(chunk)
    except BaseException:       # schijf vol of verbinding weg: geen half bestand laten staan
        _sh.rmtree(d, ignore_errors=True)
        raise
    if n > MAX_UPLOAD:
        _sh.rmtree(d, ignore_errors=True)
        raise HTTPException(413, f"bestand groter dan {MAX_UPLOAD >> 20} MB (MODLAB_MAX_UPLOAD_MB)")
    return {"path": str(d / name), "name": name}


@app.post("/api/jobs")
@C.tidy
async def create(body: dict):
    p = next((m for m in C.plugins if m.ID == body.get("plugin")), None)
    if not p:
        raise HTTPException(404, "onbekende plugin")
    op = next((o for o in p.OPS if o["id"] == body.get("op")), None)
    if not op:
        raise HTTPException(404, "onbekende operatie")
    vals = {}
    for f in op["fields"]:
        v = body.get("params", {}).get(f["name"])
        if v in (None, ""):
            if f.get("required"):
                raise HTTPException(400, f"{f['name']} ontbreekt")
            v = None
        elif f["type"] == "int":
            v = int(v)
        elif f["type"] == "float":
            v = float(v)
        elif f["type"] == "bool":
            v = str(v).strip().lower() in ("1", "true", "yes", "on")
        elif f["type"] == "file":
            v = C.safe_path(v)
        elif f["type"] == "dir":
            v = C.safe_path(v, must_be_dir=True)
        vals[f["name"]] = v
    await asyncio.to_thread(C.storage.require)
    jid = uuid.uuid4().hex[:12]
    argv = op["argv"](vals, JOBS / jid / "out")
    async with _create_lock:        # a double click or a repeated request gets the job that is already there
        same = await asyncio.to_thread(running_copy, p.ID, op["id"], json.dumps(argv).replace(jid, ""))
        if same:
            return {**same, "existing": True}
        (C.new_folder(jid) / "out").mkdir()
        await asyncio.to_thread(C.newjob, jid, p.ID, op["id"], argv)
    asyncio.create_task(C.run_plugin(jid, p, op, argv))
    return {"id": jid, "argv": argv}


_create_lock = asyncio.Lock()


def running_copy(plugin, op, argv):
    """The job with the same work that waits or runs now, if any. argv: as JSON, without the id of the new job."""
    with closing(C.db()) as c:
        rows = c.execute("SELECT * FROM jobs WHERE plugin=? AND op=? AND status IN ('queued','running')", (plugin, op)).fetchall()
    return next(({"id": r["id"], "argv": json.loads(r["argv"])} for r in rows
                 if C.job_row(r)["status"] in ("queued", "running") and r["argv"].replace(r["id"], "") == argv), None)


def job_title(row) -> str:
    """Name of what a job worked on: the mod name for builds, otherwise the name of its first input file."""
    try:
        argv = json.loads(row["argv"] or "[]")
    except ValueError:
        return ""
    if len(argv) == 1:
        return str(argv[0])
    base = str(UPLOAD.resolve())
    return next((Path(a).name for a in argv if isinstance(a, str) and a.startswith(base + os.sep)), "")


@app.get("/api/jobs")
def jobs():
    """The last 100 jobs, and always every sound that was built: the pages choose from those by car."""
    with closing(C.db()) as c:
        rows = [C.job_row(r) for r in c.execute(
            "SELECT * FROM jobs WHERE id IN (SELECT id FROM jobs ORDER BY created DESC LIMIT 100) OR "
            "(plugin='audio_workbench' AND op IN ('workbench-build','workbench-clone') AND status='done') "
            "ORDER BY created DESC")]
    for r in rows:
        r["title"] = job_title(r)
    return rows


@app.get("/api/jobs/{jid}")
def job(jid: str):
    with closing(C.db()) as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not row:
        raise HTTPException(404)
    d = JOBS / jid; log = d / "log.txt"
    return {**C.job_row(row),
            "artifacts": sorted(str(f.relative_to(d)) for f in d.rglob("*") if f.is_file()),
            "log": log.read_text(errors="replace")[-20000:] if log.exists() else ""}


@app.get("/api/jobs/{jid}/file")
def artifact(jid: str, path: str, request: Request):
    d = C.job_dir(jid).resolve()
    f = (d / path).resolve()
    try:
        f.relative_to(d)  # geen '../' buiten de job-map
    except ValueError:
        raise HTTPException(400, "pad moet binnen de job blijven")
    if not f.is_file():
        raise HTTPException(404)
    mime = "audio/wav" if f.suffix.lower() == ".wav" else "application/octet-stream"
    return C.stream(f, request, mime)


@app.get("/api/jobs/{jid}/mediapc.zip")
def job_mediapc_zip(jid: str, request: Request):
    """Alles wat de build voor de game maakt in één zip, met de mediapc-mapstructuur, klaar om te kopiëren."""
    d = C.job_dir(jid)
    roots = sorted(p for p in d.rglob("mediapc") if p.is_dir() and "raw" not in p.relative_to(d).parts)
    if not roots:
        raise HTTPException(404, "Deze job heeft geen mediapc-bestanden.")
    base = roots[0]
    # through a file on disk: a large mod would otherwise be in memory twice
    fd, tmp = tempfile.mkstemp(prefix=".mediapc-", suffix=".zip", dir=DATA)
    try:
        with os.fdopen(fd, "wb") as out:
            write_mediapc_zip(out, d, base, i18n_server.lang_of(request) == "en")
    except BaseException:
        os.unlink(tmp)
        raise
    name = re.sub(r"[^A-Za-z0-9._-]", "_", jid)
    return FileResponse(tmp, media_type="application/zip", filename=f"modlab_{name}_mediapc.zip",
                        background=BackgroundTask(os.unlink, tmp))


def write_mediapc_zip(out, d, base, en):
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for f in sorted(base.rglob("*")):
            if f.is_file():
                z.write(f, "mediapc/" + f.relative_to(base).as_posix())
        ri = d / "raw" / "index.json"
        if ri.is_file():
            try:
                lines = ["Sources of this mod (to search again later)" if en else
                         "Bronnen van deze mod (voor later opnieuw zoeken)", ""]
                names = ((("kind", "type"), ("url", "link"), ("channel", "channel"), ("query", "searched for"),
                          ("roles", "used for")) if en else
                         (("kind", "type"), ("url", "link"), ("channel", "kanaal"), ("query", "gezocht op"),
                          ("roles", "gebruikt voor")))
                for e in json.loads(ri.read_text()):
                    lines.append(f"- {e.get('title') or e.get('label')}")
                    for k, n in names:
                        v = e.get(k)
                        if v:
                            lines.append(f"    {n}: {', '.join(v) if isinstance(v, list) else v}")
                z.writestr("sources.txt" if en else "bronnen.txt", "\n".join(lines) + "\n")
            except (ValueError, TypeError):
                pass
        snip = base.parent / "zipmanifest_snippet.txt"
        if snip.is_file():
            z.write(snip, "zipmanifest_snippet.txt")


# fh6_backup en FH6 Audio-onderdelen na fh6audio.workshop: zij gebruiken de game-bron (C.game_fs) die workshop/fh6_cars zet;
# fh6audio registreert zijn onderdelen zelf en zet ze elk in C.plugins
for _mod in (fh6_mycopies, fh6audio, reshade, fh6_handling, fh6_backup, fh6_owncopy, fh6_handling_overview,
             fh6_tuning, fh6_livery, fh6_settings, fh6_tirefx, fh6_textures, fh6_branding, fh6_quickstart, fh6_hud,
             fh6_map, fh6_crashlog, fh6_addon, fh6_parts, reshade_ingame, reshade_packs, fh6_weergod, fh6_lights, fh6_lucht,
             fh6_mods, fh6_telemetry2, fh6_fxvalues, fh6_menu, ai_assistant, gta_trilogy, gta_handling, gta_trainer,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_light, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_effects, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, gta_relief, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_wet, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_night, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, gta_explosions, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, gta_people, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, gta_nature, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_dlss, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, mod_catalog, unreal_engine, source_health,
             gta_cars, gta_menu, gta_audio, gta_bankrec, gta_audioslots, gta_engine, gta_weather, gta_rain, gta_soundpack, gta_carlist, gta_prereq, gta_map, gta_satmap, gta_automod, gta_hdtex, gta_viewdist, mod_catalog, unreal_engine, source_health,
             crashlog, self_update, storage, gamepc):
    _mod.register(app, C)
    if _mod not in C.plugins:
        C.plugins.append(_mod)

appearance.setup(app, C.db, HERE / "ui")
app.mount("/", webfiles.UiFiles(str(HERE / "ui"), source_ready=getattr(C, "source_ready", None)), name="ui")
