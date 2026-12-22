"""Zelfupdate (Beheer › Over & updates): huidige en nieuwste versie, changelog, bijwerken met live log.

Hoe ModLab draait bepaalt hoe het bijgewerkt wordt (herkend, of vast via MODLAB_INSTALL):
  - clusterforge: ClusterForge beheert de container. Bijwerken gebeurt in ClusterForge, NOOIT hier: een container
    die zichzelf vervangt, haalt hem onder ClusterForge vandaan (andere naam, andere instellingen) en kan de cluster
    beschadigen. De knop staat dan uit. Herkend aan MODLAB_INSTALL=clusterforge of een label met 'clusterforge'.
  - docker: de container draait een image van ghcr.io/jbogaert-labs/modlab (geïnstalleerd met install.sh of
    docker compose pull) en ModLab heeft de Docker-socket (compose.unreal.yaml of compose.update.yaml). Dan kan de
    knop het werk doen, zie hieronder.
  - source: het image is lokaal gebouwd (git checkout, docker compose up -d --build) of ModLab draait zonder
    Docker: dan toont de pagina de exacte commando's (git pull + opnieuw bouwen); een pull zou je eigen build
    vervangen.
  - zonder socket: de pagina toont de commando's (zelfde installatiecommando, of docker compose pull/up in de map
    van de installatie).

Bijwerken met de knop (alleen docker): ModLab start een kleine helper-container uit zijn EIGEN image
(python -m plugins.self_update, als root, met de socket en de datamap). Die
  1. vraagt de registry welke digest bij de tag hoort (zelfde naam en tag als nu, bv.
     ghcr.io/jbogaert-labs/modlab:latest), kijkt bij GitHub na dat de release-workflow van
     deze repo precies dat image bouwde (build provenance), haalt het op en geeft het lokaal weer die tag;
  2. stopt de ModLab-container, hernoemt hem naar <naam>-old, maakt een nieuwe met dezelfde instellingen (poorten,
     volumes, netwerken, labels van Compose, je eigen omgevingsvariabelen) op het nieuwe image en start die. De
     rechten van de container komen niet van de oude maar uit HARDENING, gelijk aan compose.yaml;
  3. draait de nieuwe na 20 s nog, dan gaat de oude weg; anders gaat de nieuwe weg en start de oude opnieuw.
De helper schrijft alles naar <data>/update/update.log; de pagina leest dat live, ook terwijl ModLab herstart.
Er wordt niets uit de webpagina uitgevoerd: de helper krijgt alleen de container-id van ModLab zelf.

Vastgezet op een versie (MODLAB_TAG=1.2.0 in .env): de knop haalt dan dezelfde versie opnieuw op; zet de tag op
latest of de nieuwe versie en draai docker compose up -d.
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

from plugins import datafiles

ID = "self_update"
NAME = "Zelfupdate"
SCRIPT = ""
OPS = []

REPO = "jbogaert-labs/modlab"
IMAGE_PREFIX = "ghcr.io/jbogaert-labs/modlab"
SPONSORS = [{"id": "github", "label": "💖 Sponsor on GitHub", "url": "https://github.com/sponsors/Jonasz1996"},
            {"id": "coffee", "label": "☕ Buy me a coffee", "url": "https://buymeacoffee.com/jbogaertlabs"}]
RELEASE_WORKFLOW = ".github/workflows/release.yml"
HELPER_NAME = "modlab-updater"
HELPER_LABEL = "be.jbogaert.modlab.updater"
CACHE_S = 900
KEEP_S = 20
HEALTH_STEP_S = 5         # daarna wachten tot de healthcheck van het image goed is, hooguit HEALTH_MAX_S
HEALTH_MAX_S = 180
HELPER_GRACE_S = 20       # zo lang mag de hulpcontainer erover doen om te starten
INSTALL_SH = "curl -fsSL https://docs.jbogaert.be/modlab/install.sh | bash"
VER_RE = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
# rechten van de ModLab-container, gelijk aan compose.yaml (tests/test_admin.py vergelijkt ze)
HARDENING = {"CapDrop": ["ALL"], "CapAdd": ["CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID"],
             "SecurityOpt": ["no-new-privileges:true"]}
NAME_RE = re.compile(r"^/?[A-Za-z0-9][A-Za-z0-9_.-]{0,120}$")


def parse_version(v):
    """'v1.11.1', '1.11.1', '1.11.1-3-gabc' -> (1, 11, 1); anders None."""
    m = VER_RE.search(str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def newer(a, b):
    """True als versie a nieuwer is dan b (None als een van beide onleesbaar is)."""
    pa, pb = parse_version(a), parse_version(b)
    if not pa or not pb:
        return None
    return pa > pb


def releases_between(rels, current, latest_tag=None):
    """Releases nieuwer dan current (tot en met de nieuwste), nieuwste eerst. Onleesbare huidige versie: alleen de
    nieuwste."""
    out = [r for r in rels if not r.get("draft") and not r.get("prerelease") and parse_version(r.get("tag"))]
    out.sort(key=lambda r: parse_version(r["tag"]), reverse=True)
    cur = parse_version(current)
    if cur is None:
        return out[:1]
    return [r for r in out if parse_version(r["tag"]) > cur]


# ==================================================================== Docker-helpers (ook in de helper-container)
def _docker():
    from plugins.unreal_engine import Docker
    return Docker(os.environ.get("MODLAB_DOCKER_SOCK", "/var/run/docker.sock"))


def built_by_release(bundles, digest):
    """True als een van de bundels (GitHub-attestaties) zegt dat de release-workflow van REPO dit image bouwde, van een
    versietag. De handtekening zelf controleert GitHub bij het bewaren; hier telt dat GitHub ze voor deze repo geeft."""
    for b in bundles or []:
        try:
            st = json.loads(base64.b64decode(b["bundle"]["dsseEnvelope"]["payload"]))
            wf = st["predicate"]["buildDefinition"]["externalParameters"]["workflow"]
            if (st["predicateType"] == "https://slsa.dev/provenance/v1"
                    and any(s["name"] == IMAGE_PREFIX and s["digest"]["sha256"] == digest.partition(":")[2]
                            for s in st["subject"])
                    and wf["repository"] == f"https://github.com/{REPO}" and wf["path"] == RELEASE_WORKFLOW
                    and re.fullmatch(r"refs/tags/v\d+\.\d+\.\d+(-[A-Za-z0-9.]+)?", wf["ref"])):
                return True
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return False


def check_origin(digest):
    """RuntimeError als niet vast te stellen is dat dit image uit een release van REPO komt."""
    import requests
    try:
        r = requests.get(f"https://api.github.com/repos/{REPO}/attestations/{digest}", timeout=30,
                         headers={"Accept": "application/vnd.github+json", "User-Agent": "ModLab"})
        if r.status_code != 404:
            r.raise_for_status()
        bundles = r.json().get("attestations") if r.status_code == 200 else []
    except (requests.RequestException, ValueError, AttributeError) as e:
        raise RuntimeError(f"de herkomst van het image is niet na te gaan bij GitHub: {e}") from None
    if not built_by_release(bundles, digest):
        raise RuntimeError("dit image komt niet uit een release van ModLab op GitHub: niet bijgewerkt")


def split_ref(ref):
    """'ghcr.io/x/y:tag' -> ('ghcr.io/x/y', 'tag'); zonder tag: 'latest'."""
    name, _, tag = ref.rpartition(":")
    if not name or "/" in tag:
        return ref, "latest"
    return name, tag


def merge_env(container_env, old_image_env, new_image_env):
    """Omgeving voor de nieuwe container: die van het nieuwe image, plus alles wat de gebruiker (Compose/.env) zelf
    zette. Waarden die gewoon uit het oude image kwamen (bv. MODLAB_VERSION van de vorige build) vallen weg."""
    old = set(old_image_env or [])
    out = {}
    for e in new_image_env or []:
        out[e.split("=", 1)[0]] = e
    for e in container_env or []:
        if e not in old:
            out[e.split("=", 1)[0]] = e
    return list(out.values())


def merge_labels(container_labels, old_image_labels, new_image_labels):
    old = old_image_labels or {}
    out = dict(new_image_labels or {})
    for k, v in (container_labels or {}).items():
        if old.get(k) != v:
            out[k] = v
    return out


def harden(host):
    """HostConfig van de oude container met de rechten van de huidige compose.yaml. Andere beveiligingsopties die de
    gebruiker zelf zette (bv. een AppArmor-profiel) blijven."""
    out = dict(host or {})
    own = [o for o in (out.get("SecurityOpt") or []) if not str(o).startswith("no-new-privileges")]
    out.update(Privileged=False, CapDrop=list(HARDENING["CapDrop"]), CapAdd=list(HARDENING["CapAdd"]),
               SecurityOpt=list(HARDENING["SecurityOpt"]) + own)
    return out


def recreate_spec(info, old_img, new_img, new_ref):
    """Body voor POST /containers/create (plus de extra netwerken) uit de inspect van de oude container."""
    cfg = dict(info.get("Config") or {})
    ocfg, ncfg = (old_img or {}).get("Config") or {}, (new_img or {}).get("Config") or {}
    cfg["Image"] = new_ref
    cfg["Env"] = merge_env(cfg.get("Env"), ocfg.get("Env"), ncfg.get("Env"))
    cfg["Labels"] = merge_labels(cfg.get("Labels"), ocfg.get("Labels"), ncfg.get("Labels"))
    for k in ("Cmd", "Entrypoint", "WorkingDir", "User", "ExposedPorts", "Healthcheck", "StopSignal"):
        if cfg.get(k) == ocfg.get(k):     # niet zelf ingesteld: wat het nieuwe image zegt
            cfg.pop(k, None)
    if cfg.get("Hostname") == (info.get("Id") or "")[:12]:
        cfg.pop("Hostname", None)          # standaard-hostname = oude id: de nieuwe krijgt zijn eigen
    host = harden(info.get("HostConfig"))
    nets = (info.get("NetworkSettings") or {}).get("Networks") or {}
    short = (info.get("Id") or "")[:12]

    def endpoint(n):
        ep = nets[n] or {}
        out = {"Aliases": [a for a in (ep.get("Aliases") or []) if a != short] or None}
        if ep.get("IPAMConfig"):
            out["IPAMConfig"] = ep["IPAMConfig"]
        if ep.get("Links"):
            out["Links"] = ep["Links"]
        return out
    mode = host.get("NetworkMode") or ""
    first = mode if mode in nets else (next(iter(nets)) if nets else None)
    body = dict(cfg)
    body["HostConfig"] = host
    if first and not mode.startswith("container:") and mode not in ("host", "none"):
        body["NetworkingConfig"] = {"EndpointsConfig": {first: endpoint(first)}}
    extra = {n: endpoint(n) for n in nets if n != first and mode not in ("host", "none")}
    return body, extra


def own_id(env, root=Path("/")):
    """Mogelijke namen van de eigen container, de zekerste eerst. Docker koppelt /etc/hostname vanuit
    .../containers/<id>/, ook met een eigen 'hostname:' of 'network_mode: host'; HOSTNAME is dan iets anders."""
    out = []
    for f, rx in (("proc/self/mountinfo", r"/containers/([0-9a-f]{64})/"), ("proc/self/cgroup", r"([0-9a-f]{64})")):
        try:
            out += re.findall(rx, (root / f).read_text(errors="replace"))[:1]
        except OSError:
            pass
    return out + ([env["HOSTNAME"]] if env.get("HOSTNAME") else [])


def own_container(docker, env, root=Path("/")):
    """(inspect van de eigen container of None, reden als het niet lukt)."""
    reason = None
    for me in own_id(env, root):
        try:
            return docker.json("GET", f"/containers/{me}/json"), None
        except Exception as e:
            if getattr(e, "status", None) == 404:
                reason = reason or ("Docker is bereikbaar, maar ModLab vindt zijn eigen container niet terug: werk bij met "
                                    "de commando's")
            else:
                reason = f"geen toegang tot de Docker-socket: {e}"
    return None, reason


CLEAN_RE = re.compile(r"^v?\d+\.\d+\.\d+$")


def detect(env=None, docker=None, root=Path("/"), version=None):
    """{'mode', 'self_update', 'reason', 'commands', 'container', 'image', 'tag', 'pinned', 'working_dir'}."""
    env = os.environ if env is None else env
    forced = (env.get("MODLAB_INSTALL") or "").strip().lower()
    out = {"mode": "manual", "self_update": False, "reason": None, "commands": [], "container": None,
           "image": None, "tag": None, "pinned": False, "working_dir": None}
    in_docker = (root / ".dockerenv").exists() or bool(forced in ("docker", "clusterforge"))
    info = img = None
    if docker is not None and docker.available():
        info, out["reason"] = own_container(docker, env, root)
        if info:
            try:
                img = docker.json("GET", f"/images/{info['Image']}/json")
            except Exception:
                img = None
    labels = ((info or {}).get("Config") or {}).get("Labels") or {}
    wd = labels.get("com.docker.compose.project.working_dir")
    out["working_dir"] = wd
    ref = ((info or {}).get("Config") or {}).get("Image")
    if ref:
        name, tag = split_ref(ref)
        out.update(container=(info.get("Name") or "").lstrip("/") or None, image=name, tag=tag,
                   pinned=bool(parse_version(tag)))
    cf = forced == "clusterforge" or any("clusterforge" in (k + "=" + str(v)).lower() for k, v in labels.items())
    if cf:
        out.update(mode="clusterforge", reason="ClusterForge beheert deze installatie: werk bij via ClusterForge")
        return out
    cd = f"cd {wd} && " if wd else ""
    # zelf gebouwd: image zonder RepoDigests (nooit van een registry gehaald), of een versie uit git describe
    # (bv. 'abc1234 (main)' of '1.11.1-3-gabc1234') in plaats van een release-nummer
    built = bool(info and not (img or {}).get("RepoDigests"))
    if not info and version and not CLEAN_RE.match(str(version).strip()):
        built = True
    if forced == "source" or (forced != "docker" and (built or not in_docker)):
        out["mode"] = "source"
        out["commands"] = [f"{cd}git pull", f"{cd}MODLAB_VERSION=$(git describe --always --dirty) "
                                            "docker compose up -d --build"] if in_docker else ["git pull",
                                                                                               "(herstart ModLab)"]
        out["reason"] = out["reason"] or "zelf gebouwd image of geen Docker: werk bij met git pull en opnieuw bouwen"
        return out
    out["mode"] = "docker"
    out["commands"] = ([f"{cd}docker compose pull", f"{cd}docker compose up -d"] if wd else
                       [INSTALL_SH, "cd /opt/modlab && docker compose pull && docker compose up -d"])
    if not info:
        out["reason"] = out["reason"] or ("geen Docker-socket: start ModLab met compose.update.yaml om met één klik "
                                          "bij te werken, of gebruik de commando's")
        return out
    if not (out["image"] or "").startswith(IMAGE_PREFIX):
        out["reason"] = f"onbekend image {out['image']}: werk bij met de commando's"
        return out
    out["self_update"] = True
    return out


# ==================================================================== de helper (draait in een aparte container)
class Updater:
    """Doet stap 1-3 uit de kop. log = functie die een regel wegschrijft."""

    def __init__(self, docker, log, keep_s=KEEP_S, sleep=time.sleep, origin=check_origin):
        self.d, self.log, self.keep_s, self.sleep, self.origin = docker, log, keep_s, sleep, origin

    def resolve(self, name, tag):
        """Digest die de registry nu voor deze tag geeft."""
        r = self.d.json("GET", f"/distribution/{name}:{tag}/json", timeout=60) or {}
        digest = str((r.get("Descriptor") or {}).get("digest") or "")
        if not DIGEST_RE.match(digest):
            raise RuntimeError(f"de registry gaf geen geldige digest voor {name}:{tag}")
        return digest

    def pull(self, name, tag, digest):
        self.log(f"nieuw image ophalen: {name}:{tag} ({digest})")
        r = self.d.request("POST", f"/images/create?fromImage={name}&tag={digest}", timeout=1800, stream=True)
        last = {}
        buf = b""
        while True:
            chunk = r.read(65536) if hasattr(r, "read") else b""
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                try:
                    j = json.loads(line)
                except ValueError:
                    continue
                if j.get("error"):
                    raise RuntimeError(f"ophalen mislukt: {j['error']}")
                st = j.get("status", "")
                key = j.get("id", "")
                # één regel per laag en status (geen voortgangsbalken)
                if st and last.get(key) != st and not st.startswith(("Downloading", "Extracting", "Waiting")):
                    last[key] = st
                    self.log(f"  {key + ': ' if key else ''}{st}")

    def fetch(self, name, tag):
        """Haalt het image van de tag op digest op en geeft de inspect ervan terug. De tag wijst daarna lokaal naar
        precies dit image, zodat Compose en de volgende update dezelfde naam blijven gebruiken."""
        digest = self.resolve(name, tag)
        self.origin(digest)
        self.log("herkomst gecontroleerd: gebouwd door de release-workflow op GitHub")
        self.pull(name, tag, digest)
        img = self.d.json("GET", f"/images/{name}@{digest}/json")
        if not img.get("Id"):
            raise RuntimeError("het opgehaalde image is niet gevonden")
        self.d.json("POST", f"/images/{name}@{digest}/tag?repo={name}&tag={tag}")
        return img

    def free_name(self, name):
        """Ruimt een rest van een vorige mislukte update op; lukt dat niet, dan een andere vrije naam."""
        for n in [name] + [f"{name}-{i}" for i in range(2, 10)]:
            try:
                self.d.json("DELETE", f"/containers/{n}?force=1")
            except Exception:
                pass
            try:
                self.d.json("GET", f"/containers/{n}/json")
            except Exception as e:
                if getattr(e, "status", None) == 404:
                    return n
                raise RuntimeError(f"Docker geeft geen antwoord over container {n}: {e}") from None
        raise RuntimeError(f"er staan te veel oude containers ({name}-…): verwijder ze eerst met docker rm")

    def wait_until_good(self, cid):
        """RuntimeError als de nieuwe container niet blijft draaien. Een container in een herstartlus staat tussendoor
        ook op 'running': daarom tellen het aantal herstarts en de starttijd mee, en (als het image een healthcheck
        heeft) moet Docker hem 'healthy' vinden."""
        started = (self.d.json("GET", f"/containers/{cid}/json").get("State") or {}).get("StartedAt")
        waited, pause = 0, self.keep_s
        while True:
            self.sleep(pause)
            waited, pause = waited + pause, HEALTH_STEP_S
            c = self.d.json("GET", f"/containers/{cid}/json")
            st = c.get("State") or {}
            if not st.get("Running") or st.get("Restarting"):
                raise RuntimeError(f"de nieuwe container draait niet (status {st.get('Status')}, "
                                   f"exitcode {st.get('ExitCode')})")
            if c.get("RestartCount") or st.get("StartedAt") != started:
                raise RuntimeError("de nieuwe container stopt en start steeds opnieuw")
            health = (st.get("Health") or {}).get("Status")
            if health in (None, "", "none", "healthy"):
                return
            if health == "unhealthy" or waited >= HEALTH_MAX_S:
                raise RuntimeError(f"de nieuwe versie antwoordt niet (healthcheck: {health})")

    def run(self, cid):
        d = self.d
        info = d.json("GET", f"/containers/{cid}/json")
        name = (info.get("Name") or "").lstrip("/")
        if not NAME_RE.match(name):
            raise RuntimeError(f"ongeldige containernaam: {name}")
        ref = info["Config"]["Image"]
        iname, tag = split_ref(ref)
        if not iname.startswith(IMAGE_PREFIX):
            raise RuntimeError(f"onbekend image {iname}: niet bijgewerkt")
        old_img = d.json("GET", f"/images/{info['Image']}/json")
        new_img = self.fetch(iname, tag)
        if new_img.get("Id") == info.get("Image"):
            self.log("het image is al het nieuwste: niets te doen")
            return "current"
        body, extra = recreate_spec(info, old_img, new_img, f"{iname}:{tag}")
        old_name = self.free_name(f"{name}-old")
        new_id, renamed = None, False
        try:
            self.log(f"ModLab stoppen ({name})")
            d.json("POST", f"/containers/{cid}/stop?t=30", timeout=90)
            d.json("POST", f"/containers/{cid}/rename?name={old_name}")
            renamed = True
            self.log("nieuwe container maken met dezelfde instellingen")
            new_id = d.json("POST", f"/containers/create?name={name}", body=body)["Id"]
            if d.json("GET", f"/containers/{new_id}/json").get("Image") != new_img["Id"]:
                raise RuntimeError("de nieuwe container gebruikt een ander image dan het opgehaalde")
            for net, ep in extra.items():
                d.json("POST", f"/networks/{net}/connect", body={"Container": new_id, "EndpointConfig": ep})
            d.json("POST", f"/containers/{new_id}/start")
            self.log(f"gestart, minstens {self.keep_s} s controleren of hij blijft draaien en antwoordt")
            self.wait_until_good(new_id)
        except Exception as e:
            self.log(f"! mislukt: {e}")
            self.log("terugzetten: de vorige versie weer starten")
            if new_id:
                try:
                    d.json("DELETE", f"/containers/{new_id}?force=1")
                except Exception:
                    pass
            if renamed:
                try:
                    d.json("POST", f"/containers/{cid}/rename?name={name}")
                except Exception as e2:      # onder de andere naam draaien is beter dan niet draaien
                    self.log(f"! de vorige versie heet nog {old_name}: {e2}")
            try:
                d.json("POST", f"/containers/{cid}/start")
            except Exception as e2:
                if getattr(e2, "status", None) != 304:      # 304 = draait al
                    self.log(f"! de vorige versie startte niet: {e2}. Start hem zelf met: docker start {cid[:12]}")
            raise
        try:
            d.json("DELETE", f"/containers/{cid}?force=1")
            self.log("oude container verwijderd")
        except Exception as e:      # de nieuwe draait: dit mag de update niet laten mislukken
            self.log(f"! de oude container ({old_name}) kon niet verwijderd worden: {e}")
        return "updated"


def _helper_main(argv):
    """python -m plugins.self_update <container-id> <logmap>"""
    cid, logdir = argv[0], Path(argv[1])
    logdir.mkdir(parents=True, exist_ok=True)
    logf, statef = logdir / "update.log", logdir / "state.json"
    state = json.loads(statef.read_text()) if statef.is_file() else {}

    def log(msg):
        with logf.open("a", encoding="utf-8") as f:
            f.write(time.strftime("%H:%M:%S  ") + msg + "\n")

    def save(**kw):
        state.update(kw)
        datafiles.write_text(statef, json.dumps(state))
    save(state="running", helper_started=time.time())
    try:
        r = Updater(_docker(), log).run(cid)
        log("klaar: ModLab is bijgewerkt" if r == "updated" else "klaar")
        save(state="done", result=r, finished=time.time())
    except Exception as e:
        log(f"! update mislukt: {e}")
        save(state="failed", error=str(e), finished=time.time())
        return 1
    return 0


# ==================================================================== API
def register(app, C):
    from fastapi import HTTPException
    from plugins.secretstore import env_key_state

    upd = C.DATA / "update"
    upd.mkdir(parents=True, exist_ok=True)
    LOG, STATE = upd / "update.log", upd / "state.json"
    cache = {"at": 0, "rels": None, "error": None}
    lock = threading.Lock()
    ver = getattr(C, "version", lambda: os.environ.get("MODLAB_VERSION") or None)

    def docker():
        d = getattr(C, "docker", None)
        return d if d is not None else _docker()

    def fetch_releases(force=False):
        if not force and cache["rels"] is not None and time.time() - cache["at"] < CACHE_S:
            return cache["rels"], cache["error"]
        try:
            import requests
            r = requests.get(f"https://api.github.com/repos/{REPO}/releases?per_page=30", timeout=15,
                             headers={"Accept": "application/vnd.github+json", "User-Agent": "ModLab"})
            r.raise_for_status()
            rels = [{"tag": x.get("tag_name"), "name": x.get("name") or x.get("tag_name"),
                     "date": x.get("published_at"), "body": (x.get("body") or "")[:20000], "url": x.get("html_url"),
                     "draft": x.get("draft"), "prerelease": x.get("prerelease")} for x in r.json()]
            cache.update(at=time.time(), rels=rels, error=None)
        except Exception as e:
            print(f"self_update: fetching releases failed: {type(e).__name__}: {e}", flush=True)
            cache.update(at=time.time(), rels=cache["rels"] or [],
                         error="GitHub is nu niet bereikbaar, probeer het later opnieuw")
        return cache["rels"], cache["error"]

    def read_state():
        """Stand van de laatste update. Staat er 'running' maar is de hulpcontainer er niet (meer), dan is de update
        mislukt: anders blijft de knop een half uur geblokkeerd."""
        try:
            st = json.loads(STATE.read_text())
        except (OSError, ValueError):
            return {}
        if st.get("state") == "running" and time.time() - st.get("started", 0) > HELPER_GRACE_S:
            d = docker()
            try:
                alive = not d.available() or (d.json("GET", f"/containers/{HELPER_NAME}/json").get("State") or {}).get("Running", True)
            except Exception as e:
                alive = getattr(e, "status", None) != 404
            if not alive:
                try:      # net klaar? dan staat de echte uitslag er nu
                    st = json.loads(STATE.read_text())
                except (OSError, ValueError):
                    pass
                if st.get("state") == "running":
                    st.update(state="failed", error="de hulpcontainer is gestopt voor de update klaar was")
        return st

    @app.get("/api/update/status")
    def status(refresh: int = 0):
        cur = ver()
        rels, err = fetch_releases(bool(refresh))
        good = releases_between(rels, None)
        latest = good[0] if good else None
        info = detect(docker=docker(), version=cur)
        return {"current": cur, "latest": latest and latest["tag"], "latest_url": latest and latest["url"],
                "newer": newer(latest["tag"], cur) if latest else None, "releases": releases_between(rels, cur),
                "error": err, "install": info, "secret_key": env_key_state(), "sponsors": SPONSORS, "job": read_state(),
                "releases_url": f"https://github.com/{REPO}/releases",
                "docs": "https://docs.jbogaert.be/modlab/updating/"}

    @app.post("/api/update/start")
    def start(body: dict):
        info = detect(docker=docker(), version=ver())
        if info["mode"] == "clusterforge":
            raise HTTPException(409, "ClusterForge beheert deze installatie: werk ModLab bij via ClusterForge, niet "
                                     "hier (anders kan de cluster beschadigd raken)")
        if not info["self_update"]:
            raise HTTPException(409, f"bijwerken met de knop kan hier niet: {info['reason']}")
        with lock:
            st = read_state()
            if st.get("state") == "running" and time.time() - st.get("started", 0) < 1800:
                raise HTTPException(409, "er loopt al een update")
            d = docker()
            me, why = own_container(d, os.environ)
            if not me:
                raise HTTPException(409, f"bijwerken met de knop kan hier niet: {why}")
            data_src = next((m.get("Source") for m in me.get("Mounts", [])
                             if m.get("Destination", "").rstrip("/") == str(C.DATA).rstrip("/")), None)
            if not data_src:
                raise HTTPException(409, "de datamap van ModLab is geen volume of bind-mount: bijwerken met de knop "
                                         "kan niet (gebruik de commando's)")
            sock = os.environ.get("MODLAB_DOCKER_SOCK", "/var/run/docker.sock")
            started = f"update gestart vanaf {ver() or '?'}"
            LOG.write_text(time.strftime("%H:%M:%S  ") + started + "\n")
            datafiles.write_text(STATE, json.dumps({"state": "running", "started": time.time(), "from": ver()}))
            try:
                d.json("DELETE", f"/containers/{HELPER_NAME}?force=1")
            except Exception:
                pass
            spec = {"Image": me["Image"], "Entrypoint": ["python", "-m", "plugins.self_update"],
                    "Cmd": [me["Id"], "/data/update"], "User": "0", "WorkingDir": "/app",
                    "Env": [f"MODLAB_DOCKER_SOCK={sock}"], "Labels": {HELPER_LABEL: "1"},
                    "HostConfig": {"AutoRemove": True, "Binds": [f"{sock}:{sock}", f"{data_src}:/data"]}}
            try:
                hid = d.json("POST", f"/containers/create?name={HELPER_NAME}", body=spec)["Id"]
                d.json("POST", f"/containers/{hid}/start")
            except Exception as e:
                datafiles.write_text(STATE, json.dumps({"state": "failed", "error": str(e), "finished": time.time()}))
                raise HTTPException(502, f"helper-container starten mislukt: {e}")
        return {"started": True}

    @app.get("/api/update/log")
    def log(offset: int = 0):
        try:
            data = LOG.read_bytes()
        except OSError:
            data = b""
        offset = max(0, min(offset, len(data)))
        return {"text": data[offset:].decode("utf-8", "replace"), "offset": len(data), "job": read_state(),
                "version": ver()}


if __name__ == "__main__":
    sys.exit(_helper_main(sys.argv[1:]))
