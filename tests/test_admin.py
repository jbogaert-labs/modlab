"""Test voor Beheer: plugins/crashlog.py en plugins/self_update.py.

    python tests/test_admin.py

Zonder Docker en zonder internet: een nep-Docker-API en een nep-ASGI-app. Met fastapi erbij ook de endpoints."""
import asyncio
import base64
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from plugins import crashlog as CL  # noqa: E402
from plugins import self_update as SU  # noqa: E402

fails = []


def check(cond, name, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ------------------------------------------------------------------ crashlog
s = CL.scrub("smb://gebruiker:geheim123@198.51.100.7/share password=hunter2 token: abc.def "
             "Authorization: Bearer abcdefghijklmnop ghp_abcdefghijklmnopqrstuvwxyz12 "
             "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4fw")
check("geheim123" not in s and "hunter2" not in s and "abcdefghijklmnop" not in s and "ghp_" not in s
      and "eyJ" not in s, "scrub: wachtwoorden, tokens en JWT gemaskeerd", s)
check("198.51.100.7/share" in s and "plugins.fh6audio.autoaudio" in CL.scrub("plugins.fh6audio.autoaudio"),
      "scrub: gewone tekst blijft")
check(CL.clean_path("/api/x?key=geheim&q=1") == "/api/x", "pad zonder querystring")

tmp = Path(tempfile.mkdtemp(prefix="modlab_admin_"))
log = CL.Log(tmp, lambda: "1.12.0")
check(log.enabled() and log.entries() == [], "crashlog: standaard aan en leeg")
try:
    raise ValueError("kapot met password=hunter2")
except ValueError as ex:
    e = log.record_exception(ex, "POST", "/api/gta/menu/install?token=x")
check(e and e["path"] == "/api/gta/menu/install" and "hunter2" not in json.dumps(e) and "Traceback" in e["traceback"],
      "crashlog: exceptie met traceback, gemaskeerd")
log.record("page", "TypeError: x is undefined", page="/gta.html", line=3)
es = log.entries()
check(len(es) == 2 and es[0]["kind"] == "page" and es[1]["version"] == "1.12.0", "crashlog: nieuwste eerst, met versie")
txt = log.export_text()
check("version: 1.12.0" in txt and "ValueError" in txt and "TypeError" in txt, "crashlog: export met kop")
url = log.issue_url()
check(url.startswith("https://github.com/jbogaert-labs/modlab/issues/new?") and "TypeError" in url and
      "1.12.0" in url and "hunter2" not in url, "crashlog: GitHub-link met versie en laatste fout")
log.set_enabled(False)
check(log.record("server", "x") is None and len(log.entries()) == 2, "crashlog: uit = niets bewaren")
log.set_enabled(True)
log.clear()
check(log.entries() == [], "crashlog: wissen")
big = CL.Log(tmp / "big")
for i in range(3000):
    big.record("server", f"fout {i} " + "x" * 300)
check(big.file.stat().st_size <= CL.MAX_BYTES and big.entries(1)[0]["message"].startswith("fout 2999"),
      "crashlog: blijft onder de maximale grootte, nieuwste blijft")
log2 = CL.Log(tmp / "rate")
check(sum(log2.client_allowed() for _ in range(50)) == CL.MAX_CLIENT_PER_MIN, "crashlog: limiet paginafouten")


# ASGI: een 500 met melding en een exceptie komen in het log; het antwoord blijft hetzelfde
async def fake_app(scope, receive, send):
    if scope["path"] == "/boom":
        raise RuntimeError("onverwacht")
    status = 500 if scope["path"] == "/500" else 200
    await send({"type": "http.response.start", "status": status, "headers": []})
    await send({"type": "http.response.body", "body": json.dumps({"detail": "CLEO-brug ontbreekt"}).encode()})


async def run(path, catcher):
    sent = []

    async def send(m):
        sent.append(m)
    try:
        await catcher({"type": "http", "method": "POST", "path": path}, None, send)
    except RuntimeError:
        return "raised"
    return sent[0]["status"]

log3 = CL.Log(tmp / "asgi")
cat = CL.CrashCatcher(fake_app, log3)
r = [asyncio.run(run(p, cat)) for p in ("/ok", "/500", "/boom")]
es = log3.entries()
check(r == [200, 500, "raised"] and len(es) == 2 and es[1]["message"] == "CLEO-brug ontbreekt"
      and es[0]["message"].startswith("RuntimeError"), "crashlog: middleware vangt 500 en excepties", str(es))

# ------------------------------------------------------------------ zelfupdate: versies en releases
check(SU.parse_version("v1.11.1") == (1, 11, 1) and SU.parse_version("1.11.1-3-gabc") == (1, 11, 1)
      and SU.parse_version("abc1234 (main)") is None, "versies lezen")
check(SU.newer("v1.12.0", "1.11.1") is True and SU.newer("1.11.1", "v1.11.1") is False and
      SU.newer("1.12.0", None) is None, "versies vergelijken")
rels = [{"tag": "v1.10.0"}, {"tag": "v1.12.0"}, {"tag": "v1.11.1"}, {"tag": "v1.13.0", "draft": True},
        {"tag": "v1.12.1-rc1", "prerelease": True}, {"tag": "nightly"}]
check([r["tag"] for r in SU.releases_between(rels, "1.10.0")] == ["v1.12.0", "v1.11.1"], "changelog tussen versies")
check([r["tag"] for r in SU.releases_between(rels, None)] == ["v1.12.0"], "onbekende versie: alleen de nieuwste")


# ------------------------------------------------------------------ zelfupdate: herkennen
DIGEST = "sha256:" + "2" * 64


class FakeDocker:
    def __init__(self, containers=None, images=None, ok=True):
        self.c, self.i, self.ok, self.calls = containers or {}, images or {}, ok, []
        self.fail_start_new = False
        self.new_state = {"Running": True}
        self.new_image = "sha256:new"
        self.digest = DIGEST

    def available(self):
        return self.ok

    def json(self, method, url, body=None, **kw):
        self.calls.append((method, url, body))
        if method == "GET" and url.startswith("/containers/"):
            k = url.split("/")[2]
            if k == "new1":
                return {"State": self.new_state, "Image": self.new_image}
            if k not in self.c:
                raise SU_err(404)
            return self.c[k]
        if method == "GET" and url.startswith("/distribution/"):
            return {"Descriptor": {"digest": self.digest}}
        if method == "GET" and url.startswith("/images/"):
            k = url[len("/images/"):-len("/json")]
            if k not in self.i:
                raise SU_err(404)
            return self.i[k]
        if method == "POST" and url.startswith("/containers/create"):
            return {"Id": "new1"}
        if method == "POST" and url == "/containers/new1/start" and self.fail_start_new:
            raise SU_err(500)
        return None

    def request(self, method, url, **kw):
        self.calls.append((method, url, None))

        class R:
            data = [b'{"status":"Pulling from jbogaert-labs/modlab","id":"latest"}\n',
                    b'{"status":"Downloading","id":"abc"}\n', b'{"status":"Pull complete","id":"abc"}\n', b""]

            def read(self, n):
                return self.data.pop(0)
        return R()


class SU_err(Exception):
    def __init__(self, status):
        super().__init__(f"status {status}")
        self.status = status


ME = {"Id": "aaaaaaaaaaaa1111", "Name": "/modlab-modlab-1", "Image": "sha256:old",
      "Config": {"Image": "ghcr.io/jbogaert-labs/modlab:latest", "Hostname": "aaaaaaaaaaaa",
                 "Env": ["PATH=/usr/bin", "MODLAB_VERSION=1.11.1", "MODLAB_DATA=/data", "TZ=Europe/Brussels"],
                 "Labels": {"com.docker.compose.project.working_dir": "/opt/modlab", "org.opencontainers.x": "old"},
                 "Cmd": ["uvicorn", "app:app"], "Entrypoint": ["/usr/local/bin/docker-entrypoint.sh"]},
      "HostConfig": {"Binds": ["/opt/modlab/data:/data", "/var/run/docker.sock:/var/run/docker.sock"],
                     "NetworkMode": "modlab_default", "RestartPolicy": {"Name": "unless-stopped"}},
      "NetworkSettings": {"Networks": {"modlab_default": {"Aliases": ["modlab", "aaaaaaaaaaaa"]},
                                       "proxy": {"Aliases": ["modlab"]}}},
      "Mounts": [{"Source": "/opt/modlab/data", "Destination": "/data"}]}
OLD_IMG = {"Id": "sha256:old", "RepoDigests": ["ghcr.io/jbogaert-labs/modlab@sha256:1"],
           "Config": {"Env": ["PATH=/usr/bin", "MODLAB_VERSION=1.11.1"], "Labels": {"org.opencontainers.x": "old"},
                      "Cmd": ["uvicorn", "app:app"], "Entrypoint": ["/usr/local/bin/docker-entrypoint.sh"]}}
NEW_IMG = {"Id": "sha256:new", "RepoDigests": ["ghcr.io/jbogaert-labs/modlab@sha256:2"],
           "Config": {"Env": ["PATH=/usr/bin", "MODLAB_VERSION=1.12.0"], "Labels": {"org.opencontainers.x": "new"},
                      "Cmd": ["uvicorn", "app:app", "--proxy-headers"],
                      "Entrypoint": ["/usr/local/bin/docker-entrypoint.sh"]}}
ENV = {"HOSTNAME": "aaaaaaaaaaaa"}
dockerenv = tmp / "root"
(dockerenv).mkdir()
(dockerenv / ".dockerenv").write_text("")


def dk(**kw):
    return FakeDocker({"aaaaaaaaaaaa": ME}, {"sha256:old": OLD_IMG, "ghcr.io/jbogaert-labs/modlab@" + DIGEST: NEW_IMG},
                      **kw)


d = SU.detect(ENV, dk(), dockerenv, "1.11.1")
check(d["mode"] == "docker" and d["self_update"] and d["working_dir"] == "/opt/modlab" and not d["pinned"]
      and d["commands"][0] == "cd /opt/modlab && docker compose pull", "herkennen: Docker met socket", str(d))
d = SU.detect({**ENV, "MODLAB_INSTALL": "clusterforge"}, dk(), dockerenv)
check(d["mode"] == "clusterforge" and not d["self_update"], "herkennen: ClusterForge via MODLAB_INSTALL")
cf = json.loads(json.dumps(ME))
cf["Config"]["Labels"]["managed-by"] = "ClusterForge"
d = SU.detect(ENV, FakeDocker({"aaaaaaaaaaaa": cf}, {"sha256:old": OLD_IMG}), dockerenv)
check(d["mode"] == "clusterforge" and not d["self_update"], "herkennen: ClusterForge via label")
built = dict(OLD_IMG, RepoDigests=[])
d = SU.detect(ENV, FakeDocker({"aaaaaaaaaaaa": ME}, {"sha256:old": built}), dockerenv)
check(d["mode"] == "source" and not d["self_update"] and "git pull" in d["commands"][0], "herkennen: zelf gebouwd image")
d = SU.detect(ENV, FakeDocker(ok=False), dockerenv, "1.11.1")
check(d["mode"] == "docker" and not d["self_update"] and "compose.update.yaml" in d["reason"],
      "herkennen: geen socket = commando's")
d = SU.detect(ENV, FakeDocker(ok=False), dockerenv, "d8e1d06 (main)")
check(d["mode"] == "source", "herkennen: git-versie zonder socket = zelf gebouwd")
d = SU.detect(ENV, FakeDocker(ok=False), tmp / "nodocker", "1.11.1")
check(d["mode"] == "source" and not d["self_update"], "herkennen: zonder Docker")
pin = json.loads(json.dumps(ME))
pin["Config"]["Image"] = "ghcr.io/jbogaert-labs/modlab:1.11.1"
check(SU.detect(ENV, FakeDocker({"aaaaaaaaaaaa": pin}, {"sha256:old": OLD_IMG}), dockerenv)["pinned"], "vastgezette tag")

# ------------------------------------------------------------------ zelfupdate: nieuwe container
body, extra = SU.recreate_spec(ME, OLD_IMG, NEW_IMG, "ghcr.io/jbogaert-labs/modlab:latest")
env = dict(e.split("=", 1) for e in body["Env"])
check(env["MODLAB_VERSION"] == "1.12.0" and env["TZ"] == "Europe/Brussels" and env["MODLAB_DATA"] == "/data",
      "nieuwe container: versie van het nieuwe image, eigen omgeving blijft", str(env))
check(body["Labels"]["com.docker.compose.project.working_dir"] == "/opt/modlab" and
      body["Labels"]["org.opencontainers.x"] == "new", "nieuwe container: Compose-labels blijven")
check("Cmd" not in body and "Hostname" not in body and body["HostConfig"]["Binds"] == ME["HostConfig"]["Binds"],
      "nieuwe container: standaardopdracht van het nieuwe image, zelfde volumes")
check(list(body["NetworkingConfig"]["EndpointsConfig"]) == ["modlab_default"] and
      body["NetworkingConfig"]["EndpointsConfig"]["modlab_default"]["Aliases"] == ["modlab"] and list(extra) == ["proxy"],
      "nieuwe container: netwerken en aliassen (zonder oude id)")

# rechten van de nieuwe container: die van compose.yaml, wat de oude container ook had
hc = body["HostConfig"]
comp = (ROOT / "compose.yaml").read_text()
yaml_list = lambda k: [x.strip(' "') for x in re.search(rf"^    {k}: \[(.*)\]", comp, re.M).group(1).split(",")]  # noqa: E731
check(hc["CapDrop"] == yaml_list("cap_drop") and hc["CapAdd"] == yaml_list("cap_add") and
      hc["SecurityOpt"] == yaml_list("security_opt") and hc["Privileged"] is False,
      "nieuwe container: rechten zoals in compose.yaml", str(hc))
check(hc["RestartPolicy"] == {"Name": "unless-stopped"} and "CapDrop" not in ME["HostConfig"],
      "nieuwe container: overige instellingen blijven, de oude inspect verandert niet")
own = SU.harden({"Privileged": True, "CapAdd": ["SYS_ADMIN"], "SecurityOpt": ["no-new-privileges:false", "apparmor=x"]})
check(own["SecurityOpt"] == ["no-new-privileges:true", "apparmor=x"] and own["CapAdd"] == SU.HARDENING["CapAdd"]
      and own["Privileged"] is False, "nieuwe container: eigen profiel blijft, ruimere rechten niet", str(own))

# herkomst: alleen een image dat de release-workflow van de eigen repo van een versietag bouwde
def bundle(digest=DIGEST, repo="jbogaert-labs/modlab", path=".github/workflows/release.yml", ref="refs/tags/v1.12.0",
           name="ghcr.io/jbogaert-labs/modlab", kind="https://slsa.dev/provenance/v1"):
    st = {"predicateType": kind, "subject": [{"name": name, "digest": {"sha256": digest[7:]}}],
          "predicate": {"buildDefinition": {"externalParameters": {"workflow": {
              "repository": "https://github.com/" + repo, "path": path, "ref": ref}}}}}
    return {"bundle": {"dsseEnvelope": {"payload": base64.b64encode(json.dumps(st).encode()).decode()}}}


check(SU.built_by_release([{}, {"bundle": None}, bundle()], DIGEST), "herkomst: release-workflow van een versietag")
for what, b in (("andere digest", bundle(digest="sha256:" + "3" * 64)), ("andere repo", bundle(repo="x/modlab")),
                ("andere workflow", bundle(path=".github/workflows/ci.yml")), ("branch", bundle(ref="refs/heads/main")),
                ("ander image", bundle(name="ghcr.io/x/modlab")), ("andere soort", bundle(kind="x")),
                ("onleesbaar", {"bundle": {"dsseEnvelope": {"payload": "e30="}}})):
    check(not SU.built_by_release([b], DIGEST), f"herkomst: {what} geweigerd")


class FakeGitHub:
    def __init__(self, code, body=None):
        self.status_code, self.body = code, body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self.body


for code, body, ok in ((200, {"attestations": [bundle()]}, True), (200, {"attestations": []}, False), (404, None, False),
                       (403, {}, False), (200, [], False)):
    real, requests.get = requests.get, lambda *a, **k: FakeGitHub(code, body)
    try:
        SU.check_origin(DIGEST)
        got = True
    except RuntimeError:
        got = False
    finally:
        requests.get = real
    check(got is ok, f"herkomst: antwoord {code} van GitHub -> {'goed' if ok else 'geweigerd'}")

seen = []


def refuse(digest):
    raise RuntimeError("niet van een release")


fd = dk()
try:
    SU.Updater(fd, [].append, keep_s=0, sleep=lambda s: None, origin=refuse).run("aaaaaaaaaaaa")
    ok = False
except RuntimeError:
    ok = not any(m == "POST" for m, _, _ in fd.calls)
check(ok, "herkomst onbekend: niets opgehaald en ModLab draait door")

lines = []
fd = dk()
r = SU.Updater(fd, lines.append, keep_s=0, sleep=lambda s: None, origin=seen.append).run("aaaaaaaaaaaa")
urls = [(m, u) for m, u, _ in fd.calls]
check(seen == [DIGEST], "bijwerken: herkomst van precies die digest nagekeken", str(seen))
check(r == "updated" and ("POST", "/containers/aaaaaaaaaaaa/stop?t=30") in urls and
      ("POST", "/containers/aaaaaaaaaaaa/rename?name=modlab-modlab-1-old") in urls and
      ("POST", "/containers/create?name=modlab-modlab-1") in urls and ("POST", "/networks/proxy/connect") in urls and
      ("DELETE", "/containers/aaaaaaaaaaaa?force=1") in urls, "bijwerken: stoppen, hernoemen, nieuw, oude weg", str(urls))
img = "/images/ghcr.io/jbogaert-labs/modlab"
check(("POST", f"/images/create?fromImage=ghcr.io/jbogaert-labs/modlab&tag={DIGEST}") in urls and
      ("POST", f"{img}@{DIGEST}/tag?repo=ghcr.io/jbogaert-labs/modlab&tag=latest") in urls,
      "bijwerken: ophalen op digest, tag blijft", str(urls))
check(not any("Downloading" in x for x in lines) and any("Pull complete" in x for x in lines), "bijwerken: compact log")

fd = dk()
fd.new_state = {"Running": False, "Status": "exited", "ExitCode": 1}
try:
    SU.Updater(fd, lines.append, keep_s=0, sleep=lambda s: None, origin=seen.append).run("aaaaaaaaaaaa")
    check(False, "bijwerken: mislukte start zet terug")
except RuntimeError:
    urls = [(m, u) for m, u, _ in fd.calls]
    check(("DELETE", "/containers/new1?force=1") in urls and
          ("POST", "/containers/aaaaaaaaaaaa/rename?name=modlab-modlab-1") in urls and
          ("POST", "/containers/aaaaaaaaaaaa/start") in urls and
          ("DELETE", "/containers/aaaaaaaaaaaa?force=1") not in urls, "bijwerken: mislukte start zet terug")

for what, kw in (("ongeldige digest", {"digest": "latest"}), ("ander image", {"new_image": "sha256:other"})):
    fd = dk()
    vars(fd).update(kw)
    try:
        SU.Updater(fd, lines.append, keep_s=0, sleep=lambda s: None, origin=seen.append).run("aaaaaaaaaaaa")
        ok = False
    except RuntimeError:
        urls = [(m, u) for m, u, _ in fd.calls]
        stopped = ("POST", "/containers/aaaaaaaaaaaa/stop?t=30") in urls
        ok = ("DELETE", "/containers/aaaaaaaaaaaa?force=1") not in urls and \
            (not stopped or ("POST", "/containers/aaaaaaaaaaaa/start") in urls)
    check(ok, f"bijwerken: {what} = de vorige versie blijft draaien")

same = FakeDocker({"aaaaaaaaaaaa": ME}, {"sha256:old": OLD_IMG, "ghcr.io/jbogaert-labs/modlab@" + DIGEST: OLD_IMG})
r = SU.Updater(same, lines.append, keep_s=0, sleep=lambda s: None, origin=seen.append).run("aaaaaaaaaaaa")
check(r == "current" and not any(u.endswith("/stop?t=30") for _, u, _ in same.calls), "bijwerken: al nieuwste = niets")

# ------------------------------------------------------------------ bestanden
ui = (ROOT / "ui" / "admin.html").read_text()
check("/api/update/start" in ui and "/api/crashlog/export" in ui and "cfNote" in ui and "ClusterForge" in ui,
      "admin.html: bijwerken, export en ClusterForge-opmerking")
check('href="/admin.html"' in (ROOT / "ui" / "index.html").read_text(), "startpagina linkt naar Beheer")
check(all(s["url"].startswith("https://") for s in SU.SPONSORS) and len(SU.SPONSORS) == 2, "twee sponsorknoppen")
ep = (ROOT / "docker-entrypoint.sh").read_text()
check("--groups=" in ep and "MODLAB_DOCKER_SOCK" in ep, "entrypoint geeft de socketgroep mee")

# ------------------------------------------------------------------ endpoints (alleen als fastapi er is)
try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
except Exception:
    print("--   endpoints overgeslagen (fastapi niet geïnstalleerd)")
else:
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_TELEMETRY_PORT="0", MODLAB_VERSION="1.11.1",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    import app as modlab
    c = TestClient(modlab.app, raise_server_exceptions=False)
    st = c.get("/api/update/status").json()
    check(st["current"] == "1.11.1" and len(st["sponsors"]) == 2 and "install" in st, "endpoint: update-status")
    check(c.post("/api/update/start", json={}).status_code == 409, "endpoint: bijwerken zonder socket geweigerd")
    check(c.post("/api/crashlog/client", json={"message": "TypeError: boem", "page": "/x?token=1"}).json()["saved"],
          "endpoint: paginafout bewaren")
    j = c.get("/api/crashlog").json()
    check(j["count"] >= 1 and j["entries"][0]["page"] == "/x", "endpoint: crashlog lezen")
    check("TypeError: boem" in c.get("/api/crashlog/export").text, "endpoint: export")
    check(c.get("/admin.html").status_code == 200, "endpoint: admin.html")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN)")
sys.exit(1 if fails else 0)
