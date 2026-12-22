"""Plugin: Unreal Engine (optioneel). ModLab zet zelf een aparte Unreal-container op om modellen te cooken.

Waarom apart: de Unreal Editor is groot (tientallen GB) en valt onder de Unreal-licentie; hij mag niet in het
ModLab-image. Wie hem wil gebruiken, laat ModLab een container starten met een image dat hij zelf mag gebruiken:
  - GTA Trilogy DE is gebouwd met UE 4.26: daarvoor bouw je zelf een image uit de broncode van Epic (stappenplan
    op de pagina). Officiële images van Epic (ghcr.io/epicgames/unreal-engine) bestaan pas vanaf 4.27.
  - Downloaden van ghcr.io vraagt een GitHub-token met een gekoppeld Epic-account. Dat token wordt één keer gebruikt
    en niet bewaard.

Toegang tot Docker: via de Docker-socket van de host (apart compose-bestand compose.unreal.yaml, dat ook
MODLAB_UNREAL=1 zet). Zonder MODLAB_UNREAL=1 of zonder socket doet deze plugin niets; de socket van
compose.update.yaml alleen zet deze plugin dus niet aan. De socket geeft in feite root op de host. Daarom komt alles
wat bepaalt wat Docker doet uit de omgeving (compose-bestand), nooit uit de webpagina:
  - image: MODLAB_UNREAL_IMAGE, pad naar de editor in het image: MODLAB_UNREAL_EDITOR;
  - werkmap op de host: afgeleid uit de eigen /data-mount van ModLab (of MODLAB_UNREAL_HOST_WORK);
  - de container draait zonder capabilities, met no-new-privileges, als MODLAB_UNREAL_USER (standaard 10001:10001,
    dezelfde eigenaar als de datamap) en zonder netwerk.
De pagina toont die waarden alleen; enkel 'GPU doorgeven' is er een instelling. Opdrachten in de container zijn vast
(testen, cooken), nooit tekst uit de webpagina.

Geen extra Python-pakketten: de Docker Engine-API wordt rechtstreeks over de unix-socket aangesproken.

Let op: auto's voor GTA Trilogy DE cooken kan deze container niet. De game wil gecookte bestanden voor Windows met
DirectX-shaders (PCD3D_SM5), en die kan de Linux-editor niet compileren. Daarvoor maakt de GTA V-automod een cookset
die op Windows draait (plugins/gta_cookkit.py, addons/unreal/).
"""
from __future__ import annotations

import base64
import http.client
import json
import os
import re
import socket
import threading
import time
from pathlib import Path

from fastapi import HTTPException

ID = "unreal_engine"
NAME = "Unreal Engine (optioneel)"
SCRIPT = ""
OPS = []

SOCK = os.environ.get("MODLAB_DOCKER_SOCK", "/var/run/docker.sock")


def enabled():
    """Alleen aan als compose.unreal.yaml erom vraagt; de socket van compose.update.yaml alleen volstaat niet."""
    return os.environ.get("MODLAB_UNREAL", "0").strip() == "1"


def settings():
    """Vaste instellingen uit de omgeving (compose.unreal.yaml / .env). Wie die kan wijzigen, is al root op de host."""
    img = os.environ.get("MODLAB_UNREAL_IMAGE", "").strip() or DEFAULT_IMAGE
    ed = os.environ.get("MODLAB_UNREAL_EDITOR", "").strip() or DEFAULT_EDITOR
    user = os.environ.get("MODLAB_UNREAL_USER", "").strip() or DEFAULT_USER
    hw = os.environ.get("MODLAB_UNREAL_HOST_WORK", "").strip()
    return {"image": img if IMAGE_RE.match(img) else DEFAULT_IMAGE,
            "editor": ed if PATH_RE.match(ed) and ".." not in ed.split("/") else DEFAULT_EDITOR,
            "user": user if USER_RE.match(user) else DEFAULT_USER,
            "host_work": hw if PATH_RE.match(hw) and ".." not in hw.split("/") else ""}
CONTAINER = "modlab-unreal"
LABEL = "be.jbogaert.modlab.unreal"
DEFAULT_IMAGE = "modlab/ue4-cook:4.26"
DEFAULT_EDITOR = "/home/ue4/UnrealEngine/Engine/Binaries/Linux/UE4Editor-Cmd"
IMAGE_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,200}(:[A-Za-z0-9._-]{1,128})?$")
PATH_RE = re.compile(r"^/[A-Za-z0-9._/-]{1,250}$")
USER_RE = re.compile(r"^[0-9]{1,10}(:[0-9]{1,10})?$")
DEFAULT_USER = "10001:10001"
WORK = "/work"
BUILD_STEPS = [
    {"nl": "Koppel je Epic-account aan GitHub (Epic Games-account → Apps en accounts → GitHub) en aanvaard de "
           "uitnodiging van de EpicGames-organisatie: dan zie je de broncode van Unreal Engine.",
     "en": "Link your Epic account to GitHub (Epic Games account → Apps and accounts → GitHub) and accept the "
           "invitation from the EpicGames organisation: then you can see the Unreal Engine source code."},
    {"nl": "Maak op GitHub een persoonlijk toegangstoken (classic) met de rechten repo en read:packages.",
     "en": "Create a personal access token (classic) on GitHub with the repo and read:packages scopes."},
    {"nl": "Bouw op de Docker-host een UE 4.26-image met het community-tool ue4-docker (pip install ue4-docker, dan "
           "ue4-docker build 4.26.2 --target full). Reken op enkele uren en ruim 100 GB vrije schijfruimte.",
     "en": "Build a UE 4.26 image on the Docker host with the community tool ue4-docker (pip install ue4-docker, then "
           "ue4-docker build 4.26.2 --target full). Expect several hours and well over 100 GB of free disk space."},
    {"nl": "Geef het image de naam die hier staat ingesteld (docker tag adamrehn/ue4-full:4.26.2 modlab/ue4-cook:4.26) "
           "of zet MODLAB_UNREAL_IMAGE in compose.unreal.yaml.",
     "en": "Give the image the name set here (docker tag adamrehn/ue4-full:4.26.2 modlab/ue4-cook:4.26) or set "
           "MODLAB_UNREAL_IMAGE in compose.unreal.yaml."},
    {"nl": "Druk op Container starten en daarna op Testen: ModLab start de editor zonder scherm en toont het resultaat.",
     "en": "Press Start container and then Test: ModLab starts the editor without a screen and shows the result."},
]


class DockerError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


class _UnixConn(http.client.HTTPConnection):
    def __init__(self, path, timeout=30):
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._path)
        self.sock = s


class Docker:
    """Minimale client voor de Docker Engine-API over een unix-socket."""

    def __init__(self, path=SOCK):
        self.path = path

    def available(self):
        return Path(self.path).exists()

    def request(self, method, url, body=None, headers=None, timeout=30, stream=False):
        c = _UnixConn(self.path, timeout=timeout)
        h = {"Host": "docker"}
        h.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        try:
            c.request(method, "/v1.41" + url, body=data, headers=h)
            r = c.getresponse()
        except OSError as e:
            raise DockerError(503, f"Docker niet bereikbaar: {e}")
        if stream and r.status < 300:
            return r
        raw = r.read()
        c.close()
        if r.status >= 300:
            try:
                msg = json.loads(raw).get("message") or raw.decode()
            except ValueError:
                msg = raw.decode("utf-8", "replace")
            raise DockerError(r.status, msg)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return raw

    def json(self, method, url, **kw):
        return self.request(method, url, **kw)


def demux(raw: bytes) -> str:
    """Docker-logs/exec-uitvoer zonder TTY hebben 8-byte koppen per blok."""
    out, i = [], 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2) and raw[i + 1:i + 4] == b"\0\0\0":
        n = int.from_bytes(raw[i + 4:i + 8], "big")
        out.append(raw[i + 8:i + 8 + n])
        i += 8 + n
    if i < len(raw):
        out.append(raw[i:])
    return b"".join(out).decode("utf-8", "replace")


def register(app, C):
    base = C.DATA / "unreal"
    work = base / "work"
    work.mkdir(parents=True, exist_ok=True)
    CFG = base / "config.json"
    lock = threading.Lock()
    JOB = {"state": "idle", "kind": None, "lines": [], "error": None, "started": None, "finished": None,
           "result": None}
    C.docker = Docker()

    def load_cfg():
        """GPU is de enige instelling op de pagina; image, editor, gebruiker en werkmap komen uit settings()."""
        try:
            c = json.loads(CFG.read_text())
        except (OSError, ValueError):
            c = {}
        out = settings()
        out["gpu"] = bool(c.get("gpu", False))
        return out

    def save_cfg(c):
        tmp = CFG.with_suffix(".part")
        tmp.write_text(json.dumps({"gpu": bool(c.get("gpu"))}, indent=1))
        tmp.replace(CFG)

    def dk():
        d = C.docker
        if not enabled():
            raise HTTPException(503, "de Unreal-plugin staat uit: start ModLab met compose.unreal.yaml "
                                     "(MODLAB_UNREAL=1) om hem te gebruiken")
        if not d.available():
            raise HTTPException(503, "geen toegang tot Docker: start ModLab met compose.unreal.yaml (Docker-socket) "
                                     "om deze plugin te gebruiken")
        return d

    def call(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except DockerError as e:
            raise HTTPException(502 if e.status >= 500 else e.status, f"Docker: {e}")

    def host_work(d, cfg):
        """Pad op de host van de werkmap: uit MODLAB_UNREAL_HOST_WORK, of afgeleid uit de eigen /data-mount van de
        ModLab-container. Nooit uit de webpagina: dit pad wordt in de Unreal-container gekoppeld."""
        if cfg.get("host_work"):
            return cfg["host_work"]
        me = os.environ.get("HOSTNAME", "")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", me):
            return None
        try:
            info = d.json("GET", f"/containers/{me}/json")
        except DockerError:
            info = None
        for m in (info or {}).get("Mounts", []):
            dest = m.get("Destination", "").rstrip("/")
            src = str(m.get("Source", "")).rstrip("/")
            if dest and src.startswith("/") and (str(work) + "/").startswith(dest + "/"):
                return src + str(work)[len(dest):]
        return None

    def container(d):
        try:
            c = d.json("GET", f"/containers/{CONTAINER}/json")
        except DockerError as e:
            if e.status == 404:
                return None
            raise
        if (c.get("Config", {}).get("Labels") or {}).get(LABEL) != "1":
            raise HTTPException(409, f"er bestaat al een container {CONTAINER} die niet van ModLab is")
        return c

    def image_info(d, img):
        try:
            return d.json("GET", f"/images/{img}/json")
        except DockerError as e:
            if e.status == 404:
                return None
            raise

    # ------------------------------------------------------------------ status en instellingen
    @app.get("/api/unreal/status")
    def status():
        cfg = load_cfg()
        out = {"config": {k: v for k, v in cfg.items()}, "enabled": enabled(),
               "socket": enabled() and C.docker.available(), "docker": None,
               "gpu_runtime": False, "image": None, "container": None, "host_work": None, "error": None,
               "steps": BUILD_STEPS, "job": job_view()}
        if not out["socket"]:
            return out
        try:
            d = C.docker
            v = d.json("GET", "/version")
            info = d.json("GET", "/info")
            out["docker"] = {"version": v.get("Version"), "os": v.get("Os"), "arch": v.get("Arch")}
            out["gpu_runtime"] = "nvidia" in (info.get("Runtimes") or {})
            im = image_info(d, cfg["image"])
            out["image"] = {"id": im["Id"][:19], "size": im.get("Size"), "created": im.get("Created")} if im else None
            c = container(d)
            if c:
                out["container"] = {"state": c["State"]["Status"], "image": c["Config"]["Image"],
                                    "started": c["State"].get("StartedAt")}
            out["host_work"] = host_work(d, cfg)
        except DockerError as e:
            out["error"] = f"Docker: {e}"
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/unreal/config")
    def set_cfg(body: dict):
        """Alleen 'gpu' is instelbaar. Image, editor en werkmap staan vast in de omgeving (zie settings())."""
        fixed = [k for k in ("image", "editor", "host_work", "user") if k in body and body[k] != load_cfg()[k]]
        if fixed:
            raise HTTPException(400, "image, editor en werkmap stel je in compose.unreal.yaml in "
                                     "(MODLAB_UNREAL_IMAGE, MODLAB_UNREAL_EDITOR, MODLAB_UNREAL_HOST_WORK), "
                                     "niet op deze pagina")
        cfg = load_cfg()
        if "gpu" in body:
            cfg["gpu"] = bool(body["gpu"])
        save_cfg(cfg)
        return cfg

    # ------------------------------------------------------------------ achtergrondtaken
    def job_view():
        with lock:
            return {k: (v[-200:] if k == "lines" else v) for k, v in JOB.items()}

    def run_job(kind, fn):
        with lock:
            if JOB["state"] == "running":
                raise HTTPException(409, "er loopt al een taak")
            JOB.update(state="running", kind=kind, lines=[], error=None, started=time.time(), finished=None,
                       result=None)

        def go():
            try:
                res = fn()
                with lock:
                    JOB.update(state="done", result=res, finished=time.time())
            except HTTPException as e:
                with lock:
                    JOB.update(state="error", error=e.detail, finished=time.time())
            except DockerError as e:
                with lock:
                    JOB.update(state="error", error=f"Docker: {e}", finished=time.time())
            except Exception as e:  # noqa: BLE001
                with lock:
                    JOB.update(state="error", error=f"{type(e).__name__}: {e}", finished=time.time())
        threading.Thread(target=go, daemon=True).start()
        return job_view()

    def line(s):
        with lock:
            JOB["lines"].append(s)
            del JOB["lines"][:-2000]

    @app.get("/api/unreal/job")
    def job():
        return job_view()

    @app.post("/api/unreal/pull")
    def pull(body: dict):
        """Image downloaden. username/token (optioneel, voor ghcr.io) worden alleen voor deze download gebruikt."""
        d = dk()
        img = load_cfg()["image"]
        repo, _, tag = img.rpartition(":") if ":" in img.split("/")[-1] else (img, "", "latest")
        headers = {}
        if body.get("token"):
            reg = img.split("/")[0] if "." in img.split("/")[0] else "docker.io"
            auth = {"username": str(body.get("username") or ""), "password": str(body["token"]),
                    "serveraddress": reg}
            headers["X-Registry-Auth"] = base64.urlsafe_b64encode(json.dumps(auth).encode()).decode()

        def go():
            r = d.request("POST", f"/images/create?fromImage={repo}&tag={tag}", headers=headers, timeout=3600,
                          stream=True)
            last = {}
            for raw in r:
                try:
                    ev = json.loads(raw)
                except ValueError:
                    continue
                if ev.get("error"):
                    raise HTTPException(502, f"Docker: {ev['error']}")
                st = ev.get("status", "")
                key = ev.get("id", "")
                if last.get(key) != st:
                    last[key] = st
                    line(f"{key} {st}".strip())
            return {"image": img}
        return run_job("pull", go)

    @app.post("/api/unreal/start")
    def start():
        d = dk()
        cfg = load_cfg()
        with lock:
            if not call(image_info, d, cfg["image"]):
                raise HTTPException(404, f"image {cfg['image']} staat niet op de Docker-host: bouw of download het "
                                         f"eerst")
            hw = call(host_work, d, cfg)
            if not hw:
                raise HTTPException(400, "werkmap op de host niet gevonden: vul het pad van data/unreal/work op de "
                                         "host in")
            c = call(container, d)
            # andere image, of een container van vóór de beperkingen hierboven: opnieuw maken
            if c and (c["Config"]["Image"] != cfg["image"] or
                      "ALL" not in ((c.get("HostConfig") or {}).get("CapDrop") or [])):
                call(d.json, "DELETE", f"/containers/{CONTAINER}?force=true")
                c = None
            if not c:
                # zo weinig mogelijk rechten: geen capabilities, geen privilege-verhoging, geen netwerk, geen root
                hc = {"Binds": [f"{hw}:{WORK}"], "RestartPolicy": {"Name": "no"}, "CapDrop": ["ALL"],
                      "SecurityOpt": ["no-new-privileges"], "NetworkMode": "none", "Privileged": False}
                if cfg["gpu"]:
                    hc["DeviceRequests"] = [{"Driver": "nvidia", "Count": -1, "Capabilities": [["gpu"]]}]
                call(d.json, "POST", f"/containers/create?name={CONTAINER}",
                     body={"Image": cfg["image"], "User": cfg["user"], "Cmd": ["sleep", "infinity"],
                           "WorkingDir": WORK, "Env": [f"HOME={WORK}/.home"], "Labels": {LABEL: "1"},
                           "HostConfig": hc})
            c = call(container, d)
            if c["State"]["Status"] != "running":
                call(d.json, "POST", f"/containers/{CONTAINER}/start")
        return {"ok": True}

    @app.post("/api/unreal/stop")
    def stop():
        d = dk()
        if call(container, d):
            call(d.json, "POST", f"/containers/{CONTAINER}/stop?t=10", timeout=60)
        return {"ok": True}

    @app.post("/api/unreal/remove")
    def remove():
        d = dk()
        if call(container, d):
            call(d.json, "DELETE", f"/containers/{CONTAINER}?force=true", timeout=60)
        return {"ok": True}

    @app.get("/api/unreal/logs")
    def logs():
        d = dk()
        if not call(container, d):
            return {"logs": ""}
        raw = call(d.request, "GET", f"/containers/{CONTAINER}/logs?stdout=1&stderr=1&tail=300")
        return {"logs": "" if raw is None else demux(raw if isinstance(raw, bytes) else json.dumps(raw).encode())}

    def exec_fixed(d, argv, timeout=1800):
        """Vaste opdracht in de container; geeft (exitcode, uitvoer)."""
        e = d.json("POST", f"/containers/{CONTAINER}/exec",
                   body={"Cmd": argv, "AttachStdout": True, "AttachStderr": True, "WorkingDir": WORK})
        r = d.request("POST", f"/exec/{e['Id']}/start", body={"Detach": False, "Tty": False}, timeout=timeout,
                      stream=True)
        buf, pending = b"", ""
        for chunk in iter(lambda: r.read(4096), b""):
            buf += chunk
            while len(buf) >= 8:  # blokken: 1 byte stroom, 3 nul, 4 bytes lengte (big endian), dan de data
                n = int.from_bytes(buf[4:8], "big")
                if len(buf) < 8 + n:
                    break
                pending += buf[8:8 + n].decode("utf-8", "replace")
                buf = buf[8 + n:]
                *done, pending = pending.split("\n")
                for p in done:
                    line(p.rstrip("\r")[:400])
        if pending:
            line(pending[:400])
        code = d.json("GET", f"/exec/{e['Id']}/json").get("ExitCode")
        return code

    def running_container(d):
        c = call(container, d)
        if not c or c["State"]["Status"] != "running":
            raise HTTPException(409, "de Unreal-container draait niet: druk eerst op Container starten")

    @app.post("/api/unreal/test")
    def test():
        """Editor zonder scherm starten met de SmokeTest-commandlet: werkt de installatie?"""
        d = dk()
        running_container(d)
        cfg = load_cfg()

        def go():
            code = exec_fixed(d, [cfg["editor"], "-run=SmokeTest", "-unattended", "-nullrhi", "-nosplash",
                                  "-stdout", "-NoLogTimes"], timeout=1800)
            if code != 0:
                raise HTTPException(502, f"editor gaf exitcode {code}")
            return {"exit": code}
        return run_job("test", go)

    C.unreal = type("UnrealApi", (), {})()
    C.unreal.exec_fixed = lambda argv, timeout=1800: exec_fixed(dk(), argv, timeout)
    C.unreal.work = work
    C.unreal.config = load_cfg
