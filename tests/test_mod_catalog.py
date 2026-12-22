"""Test voor de Mod-catalogus (plugins/mod_catalog.py): concept uit GTA Kaart, bundel, AI-chat-zip, publiceren via
een nep-GitHub (release-app met JWT), catalogus, installeren met back-up, sha256-controle en verwijderen.

    python tests/test_mod_catalog.py

Geen netwerk: GitHub is een nep-sessie (C.catalog_http) die releases en assets in het geheugen bewaart."""
import base64
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from test_gta_map import carrier_files, check, fake_library, make_share, wait_job  # noqa: E402
from plugins import mod_catalog as MC  # noqa: E402
from plugins import ue4pak  # noqa: E402

REPO = "example-org/modlab-mods"


class Resp:
    def __init__(self, code, body=b"", js=None):
        self.status_code = code
        self.content = body if js is None else json.dumps(js).encode()
        self.text = self.content.decode("utf-8", "replace")

    def json(self):
        return json.loads(self.content)

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeGitHub:
    """Genoeg van de GitHub-API voor ModLab: installatie, token, releases, uploads, downloads."""

    def __init__(self, key_pub):
        self.pub, self.releases, self.blobs, self.calls, self.n = key_pub, {}, {}, [], 0
        self.index = None

    def _auth_ok(self, headers, kind):
        a = (headers or {}).get("Authorization", "")
        if kind == "jwt":
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.asymmetric import padding
            tok = a.split(" ", 1)[1]
            h, b, s = tok.split(".")
            pad = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
            self.pub.verify(pad(s), f"{h}.{b}".encode(), padding.PKCS1v15(), hashes.SHA256())
            return json.loads(pad(b))["iss"] == "12345"
        return a == "Bearer inst-token"

    def request(self, method, url, headers=None, timeout=None, **kw):
        u = urlparse(url)
        self.calls.append((method, u.path))
        p = u.path
        if p == f"/repos/{REPO}/installation":
            return Resp(200, js={"id": 77}) if self._auth_ok(headers, "jwt") else Resp(401, js={"message": "bad jwt"})
        if p == "/app/installations/77/access_tokens":
            ok = self._auth_ok(headers, "jwt") and kw["json"]["repositories"] == ["modlab-mods"]
            return Resp(201, js={"token": "inst-token"}) if ok else Resp(401, js={"message": "no"})
        if not self._auth_ok(headers, "token"):
            return Resp(401, js={"message": "Bad credentials"})
        if method == "POST" and p == f"/repos/{REPO}/releases":
            self.n += 1
            r = {"id": self.n, "tag_name": kw["json"]["tag_name"], "name": kw["json"]["name"], "body": kw["json"]["body"],
                 "draft": True, "prerelease": False, "assets": [], "published_at": None,
                 "html_url": f"https://github.com/{REPO}/releases/tag/{kw['json']['tag_name']}",
                 "upload_url": f"https://uploads.github.com/repos/{REPO}/releases/{self.n}/assets{{?name,label}}"}
            self.releases[self.n] = r
            return Resp(201, js=r)
        if method == "POST" and u.netloc == "uploads.github.com":
            rid = int(p.split("/")[-2])
            r = self.releases[rid]
            data = kw["data"].read()
            name = kw["params"]["name"]
            url = f"https://github.com/{REPO}/releases/download/{r['tag_name']}/{name}"
            self.blobs[url] = data
            r["assets"].append({"name": name, "browser_download_url": url, "size": len(data)})
            return Resp(201, js={"name": name})
        if method == "PATCH":
            r = self.releases[int(p.rsplit("/", 1)[1])]
            r["draft"] = kw["json"]["draft"]
            r["published_at"] = "2026-12-20T12:00:00Z"
            return Resp(200, js=r)
        return Resp(404, js={"message": "Not Found"})

    def get(self, url, headers=None, timeout=None, stream=False, **kw):
        u = urlparse(url)
        if u.netloc == "raw.githubusercontent.com":
            return Resp(200, js=self.index) if self.index else Resp(404, b"404")
        if u.netloc == "github.com":
            return Resp(200, self.blobs[url]) if url in self.blobs else Resp(404, b"nope")
        if u.path.startswith(f"/repos/{REPO}/releases/tags/"):
            tag = u.path.rsplit("/", 1)[1]
            hit = [r for r in self.releases.values() if r["tag_name"] == tag]
            return Resp(200, js=hit[0]) if hit else Resp(404, js={"message": "Not Found"})
        if u.path == f"/repos/{REPO}/releases":
            return Resp(200, js=[r for r in self.releases.values()])
        return self.request("GET", url, headers=headers, timeout=timeout)

    def delete(self, url, headers=None, timeout=None):
        self.releases.pop(int(urlparse(url).path.rsplit("/", 1)[1]), None)
        return Resp(204)


def test_helpers():
    import numpy as np
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (2048, 2048), (40, 90, 40))
    d = ImageDraw.Draw(img)
    for k in range(0, 600, 12):
        d.line((1300, 200 + k, 1900, 200 + k), fill=(230, 230, 230), width=2)
    shots = MC.screenshots_from(img, Image.new("RGB", (2048, 2048)))
    names = [n for n, _ in shots]
    check(names[0] == "01-overview.jpg" and "00-before.jpg" in names and "02-detail.jpg" in names,
          f"automatische screenshots: overzicht, detail, voor ({names})")
    ov = Image.open(io.BytesIO(shots[0][1]))
    det = Image.open(io.BytesIO(dict(shots)["02-detail.jpg"]))
    check(max(ov.size) == MC.SHOT_SIDE and det.size == (1024, 1024), "overzicht 1600 px, detail op ware grootte")
    spots = MC.detail_spots(np.asarray(img.convert("L").resize((256, 256))))
    check(spots and spots[0][0] > 0.55 and spots[0][1] < 0.5, f"eerste detail ligt waar de stad (lijnen) is: {spots[0]}")
    for bad in ("../x", "mod/../../etc", "other/x.pak", "mod/a/b.pak", "mod/"):
        try:
            MC.clean_rel(bad)
            raise AssertionError(bad)
        except Exception as e:  # noqa: BLE001
            assert getattr(e, "status_code", None) == 400, bad
    check(MC.clean_rel("screenshots\\01.jpg") == "screenshots/01.jpg", "paden in de bundel: alleen drie mappen, geen '..'")
    idx = MC.index_from_releases(REPO, [
        {"tag_name": "a-map-v1.0.0", "assets": [{"name": "manifest.json", "browser_download_url": "u1"}]},
        {"tag_name": "a-map-v1.10.0", "assets": [{"name": "manifest.json", "browser_download_url": "u2"},
                                                  {"name": "screenshot-01.jpg", "browser_download_url": "s"}]},
        {"tag_name": "a-map-v2.0.0", "draft": True, "assets": [{"name": "manifest.json", "browser_download_url": "u3"}]},
        {"tag_name": "v1.0.0", "assets": [{"name": "manifest.json", "browser_download_url": "u4"}]},
        {"tag_name": "b-v1.0.0", "assets": []}])
    check([m["id"] for m in idx["mods"]] == ["a-map"] and idx["mods"][0]["version"] == "1.10.0"
          and len(idx["mods"][0]["versions"]) == 2 and idx["mods"][0]["screenshots"] == ["s"],
          "index uit releases: nieuwste versie eerst (1.10 > 1.0), concepten en releases zonder manifest overgeslagen")


def test_app():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    tmp = Path(tempfile.mkdtemp(prefix="modlab_catalog_"))
    share, sa = make_share(tmp)
    os.environ.update(MODLAB_DATA=str(tmp / "data"), MODLAB_GAME_REF=str(share), MODLAB_TELEMETRY_PORT="0",
                      MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"))
    for k in ("MODLAB_GITHUB_TOKEN", "MODLAB_RELEASE_APP_ID", "MODLAB_RELEASE_APP_KEY_FILE", "MODLAB_MODS_REPO"):
        os.environ.pop(k, None)
    from fastapi.testclient import TestClient
    import app as modlab
    c = TestClient(modlab.app)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    gh = FakeGitHub(key.public_key())
    modlab.C.catalog_http = gh
    fake_library(tmp / "data" / "satmap" / "gsi")
    mods = sa / "Gameface/Content/Paks/~mods"
    B = "/api/gta/map/sa"

    r = c.post("/api/catalog/drafts", json={"source": "gta_map", "game": "sa"})
    check(r.status_code == 409 and "GTA Kaart" in r.json()["detail"], "zonder kaart: duidelijke uitleg")

    # kaart maken en installeren met GTA Kaart
    files = carrier_files()
    assert c.post(B + "/carrier", files={"file": ("HD.pak", ue4pak.write_pak(files), "x")}).status_code == 200
    assert c.post(B + "/stage", json={"preset": "satelliet-foto"}).status_code == 200
    assert wait_job(c, "klaarzetten")["state"] == "klaar"
    assert c.post(B + "/install", json={"dry_run": False}).status_code == 200
    pak_bytes = (mods / "970-ModLab-Map_P.pak").read_bytes()

    # ---------------- concept uit GTA Kaart
    r = c.post("/api/catalog/drafts", json={"source": "gta_map", "game": "sa"})
    assert r.status_code == 200, r.text
    d = r.json()
    paths = {x["path"]: x for x in d["files"]}
    check(d["id"] == "gta-sa-modlab-map" and d["game"] == "gta-sa" and "warning" not in d
          and paths["mod/970-ModLab-Map_P.pak"]["size"] == len(pak_bytes), "concept: de pak uit ~mods zit erin")
    check("sources/T_RadarMap.png" in paths and "sources/T_RadarIcon.png" not in paths,
          "bron-PNG van de kaart-texture (kleine icoontjes niet)")
    check({"screenshots/01-overview.jpg", "screenshots/00-before.jpg"} <= set(paths),
          "automatische screenshots, met 'voor' uit de drager")
    check(d["install"] == [{"file": "mod/970-ModLab-Map_P.pak", "target": "gta:sa:mods", "name": "970-ModLab-Map_P.pak"}]
          and d["contains_game_assets"] and any("GSI" in s["license"] or "国土地理院" in s["license"] or s["license"]
                                                   for s in d["sources"]), "installatieregel, bronnen en game-bestanden-vlag")
    did = d["id"]
    D = f"/api/catalog/drafts/{did}"
    check(c.get(D + "/file", params={"path": "screenshots/01-overview.jpg"}).headers["content-type"] == "image/jpeg"
          and c.get(D + "/file", params={"path": "../draft.json"}).status_code == 400, "bestand bekijken, geen '..'")

    r = c.post(D + "/meta", json={"version": "1.2", "name": "x"})
    check(r.status_code == 400, "versie moet x.y.z zijn")
    r = c.post(D + "/meta", json={"version": "1.0.0", "description": "Satellite map for San Andreas",
                                  "install": [{"file": "mod/970-ModLab-Map_P.pak", "target": "fh6:media", "name": "a.pak"}]})
    check(r.status_code == 400 and "doel" in r.json()["detail"], "onbekend installatiedoel geweigerd")
    r = c.post(D + "/files", data={"role": "screenshot"}, files={"file": ("ingame 1.png", b"\x89PNG fake", "image/png")})
    check(r.status_code == 200 and any(x["path"] == "screenshots/ingame 1.png" for x in r.json()["files"]),
          "in-game screenshot uploaden")
    r = c.post(D + "/files", data={"role": "source"}, files={"file": ("x.exe", b"MZ", "x")})
    check(r.status_code == 400, "bron moet een afbeelding zijn")

    # ---------------- bundel om zelf te uploaden
    r = c.get(D + "/bundle.zip")
    assert r.status_code == 200, r.text
    outer = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(outer.namelist())
    check({"gta-sa-modlab-map-1.0.0.zip", "manifest.json", "release-notes.md", "screenshot-01-overview.jpg"} <= names,
          "releasebundel: zip, manifest, screenshots, releasetekst")
    full = json.loads(outer.read("manifest.json"))
    inner_bytes = outer.read("gta-sa-modlab-map-1.0.0.zip")
    check(full["bundle"]["sha256"] == hashlib.sha256(inner_bytes).hexdigest(), "manifest heeft de sha256 van de zip")
    inner = zipfile.ZipFile(io.BytesIO(inner_bytes))
    man_in = json.loads(inner.read("manifest.json"))
    ok = all(hashlib.sha256(inner.read(x["path"])).hexdigest() == x["sha256"] for x in man_in["files"])
    check(ok and inner.read("mod/970-ModLab-Map_P.pak") == pak_bytes and "bundle" not in man_in,
          "sha256 van elk bestand in de zip klopt")
    MC.check_manifest(full)
    body = outer.read("release-notes.md").decode()
    check("![01-overview.jpg](https://github.com/" in body and "~mods" in body and "own copy of the game" in body,
          "releasetekst (Engels) met preview, installatie en game-bestanden-melding")

    # ---------------- bundel voor AI-chat
    r = c.get("/api/catalog/ai/gta_map/sa.zip", params={"lang": "nl"})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    zn = set(z.namelist())
    task = z.read("OPDRACHT.md").decode()
    check({"map/T_RadarMap.png", f"map/T_RadarMap-{MC.AI_SMALL}.png", "manifest.json",
           "screenshots/01-overview.jpg"} <= zn and "512x512" in task and "Eigen beeld" in task,
          "AI-zip: kaart (vol + klein), screenshots, manifest, opdracht in het Nederlands")
    r = c.get("/api/catalog/ai/gta_map/sa.zip")
    check("TASK.md" in zipfile.ZipFile(io.BytesIO(r.content)).namelist(), "opdracht in het Engels (standaard, zoals de UI)")
    check(not list((tmp / "data/catalog/tmp").glob("*.pak")), "tijdelijke kopie van de pak opgeruimd")
    r = c.get(D + "/ai.zip")
    check(r.status_code == 200 and "map/T_RadarMap.png" in zipfile.ZipFile(io.BytesIO(r.content)).namelist(),
          "AI-zip ook vanuit het concept")

    # ---------------- publiceren
    plan = c.post(D + "/publish", json={}).json()
    check(plan["dry_run"] and plan["tag"] == "gta-sa-modlab-map-v1.0.0" and plan["auth"] is None
          and "manifest.json" in plan["assets"], "plan zonder inlog")
    r = c.post(D + "/publish", json={"dry_run": False, "rights": True})
    check(r.status_code == 409 and "inlog" in r.json()["detail"], "zonder inlog: weigeren met uitleg")
    r = c.post(D + "/publish", json={"dry_run": False})
    check(r.status_code == 400, "zonder bevestiging van de rechten: geweigerd")
    assert c.post("/api/catalog/settings", json={"repo": "nope"}).status_code == 400
    r = c.post("/api/catalog/settings", json={"repo": REPO, "app_id": "12345", "app_key": pem})
    s = r.json()
    check(r.status_code == 200 and s["auth"] == "app" and s["repo"] == REPO and pem[40:80] not in json.dumps(s)
          and pem[40:80] not in (tmp / "data/catalog/settings.json").read_text(),
          "release-app ingesteld, private key versleuteld en nooit teruggegeven")
    r = c.post(D + "/publish", json={"dry_run": False, "rights": True})
    assert r.status_code == 200, r.text
    for _ in range(200):
        j = c.get("/api/catalog/job").json()
        if not j.get("running"):
            break
        time.sleep(0.05)
    check(j["state"] == "klaar" and j["result"]["tag"] == "gta-sa-modlab-map-v1.0.0", f"gepubliceerd: {j}")
    rel = next(iter(gh.releases.values()))
    an = {a["name"] for a in rel["assets"]}
    check(not rel["draft"] and {"gta-sa-modlab-map-1.0.0.zip", "manifest.json", "screenshot-01-overview.jpg",
                                "screenshot-ingame 1.png"} <= an, "release gepubliceerd met zip, manifest en screenshots")
    check(c.get(D).json()["published"][0]["tag"] == "gta-sa-modlab-map-v1.0.0", "concept onthoudt de publicatie")
    r = c.post(D + "/publish", json={"dry_run": False, "rights": True})
    check(r.status_code == 409 and "versienummer" in r.json()["detail"], "zelfde versie twee keer: geweigerd")

    # ---------------- catalogus en installeren
    lst = c.get("/api/catalog/list", params={"refresh": 1}).json()
    check(lst["error"] is None and [m["id"] for m in lst["mods"]] == ["gta-sa-modlab-map"]
          and not lst["mods"][0]["installed"], "catalogus uit de releases (nog geen index.json)")
    mine = b"my own other map" * 100
    (mods / "970-ModLab-Map_P.pak").write_bytes(mine)            # wat er nu in de game staat
    plan = c.post("/api/catalog/install", json={"id": "gta-sa-modlab-map", "verify": True}).json()
    check(plan["dry_run"] and plan["verified"] and plan["version"] == "1.0.0", "plan + controle van de download")
    r = c.post("/api/catalog/install", json={"id": "gta-sa-modlab-map", "dry_run": False})
    assert r.status_code == 200, r.text
    res = r.json()
    check((mods / "970-ModLab-Map_P.pak").read_bytes() == pak_bytes and res["targets"][0]["backup"],
          "geïnstalleerd: de gepubliceerde pak staat in ~mods, met back-up")
    check(c.get("/api/catalog/list").json()["mods"][0]["installed"]["version"] == "1.0.0", "catalogus toont geïnstalleerd")
    r = c.post("/api/catalog/install", json={"id": "gta-sa-modlab-map", "dry_run": False})
    check(r.status_code == 409, "twee keer installeren: eerst verwijderen")

    (mods / "970-ModLab-Map_P.pak").write_bytes(b"changed later" * 10)
    plan = c.post("/api/catalog/uninstall", json={"id": "gta-sa-modlab-map"}).json()
    check(plan["changed"] == ["970-ModLab-Map_P.pak"], "verwijderen ziet dat het bestand intussen veranderd is")
    r = c.post("/api/catalog/uninstall", json={"id": "gta-sa-modlab-map", "dry_run": False})
    check(r.status_code == 409 and "force" in r.json()["detail"], "zonder force niet overschrijven")
    r = c.post("/api/catalog/uninstall", json={"id": "gta-sa-modlab-map", "dry_run": False, "force": True})
    assert r.status_code == 200, r.text
    check((mods / "970-ModLab-Map_P.pak").read_bytes() == mine, "verwijderen zet het origineel van vóór de installatie terug")

    # zonder bestand vooraf: verwijderen haalt het weg
    (mods / "970-ModLab-Map_P.pak").unlink()
    assert c.post("/api/catalog/install", json={"id": "gta-sa-modlab-map", "dry_run": False}).status_code == 200
    assert c.post("/api/catalog/uninstall", json={"id": "gta-sa-modlab-map", "dry_run": False}).status_code == 200
    check(not (mods / "970-ModLab-Map_P.pak").exists(), "bestond niet vóór de installatie: na verwijderen weer weg")

    # ---------------- beschadigde of vreemde downloads
    zurl = next(a["browser_download_url"] for a in rel["assets"] if a["name"].endswith(".zip"))
    gh.blobs[zurl] = gh.blobs[zurl][:-10] + b"0123456789"
    for p in (tmp / "data/catalog/downloads").glob("*"):
        p.unlink()
    r = c.post("/api/catalog/install", json={"id": "gta-sa-modlab-map", "dry_run": False})
    check(r.status_code == 409 and "sha256" in r.json()["detail"] and not (mods / "970-ModLab-Map_P.pak").exists(),
          "aangepaste zip: sha256 klopt niet, niets geïnstalleerd")
    gh.index = {"mods": [{"id": "evil-mod", "version": "1.0.0", "manifest_url": "https://example.com/m.json",
                          "versions": [{"version": "1.0.0", "manifest_url": "https://example.com/m.json"}]}]}
    c.get("/api/catalog/list", params={"refresh": 1})
    r = c.post("/api/catalog/install", json={"id": "evil-mod", "dry_run": False})
    check(r.status_code == 400 and "catalogus-repo" in r.json()["detail"], "download buiten de catalogus-repo geweigerd")

    # ---------------- workflow van de mods-repo: index.json en README uit dezelfde releases
    import importlib.util
    os.environ.update(REPO=REPO, GH_TOKEN="x")
    spec = importlib.util.spec_from_file_location("build_index", ROOT / "addons/modlab-mods/.github/scripts/build_index.py")
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    for a in rel["assets"]:
        a["url"] = a["browser_download_url"]
    bi.get = lambda url, accept=None: json.dumps(list(gh.releases.values())).encode() if "api.github.com" in url \
        else gh.blobs[url]
    cwd = os.getcwd()
    os.chdir(tmp)
    try:
        bi.main()
    finally:
        os.chdir(cwd)
    idx = json.loads((tmp / "index.json").read_text())
    m0 = idx["mods"][0]
    check(m0["id"] == "gta-sa-modlab-map" and m0["game"] == "gta-sa" and m0["versions"][0]["manifest_url"]
          and m0["screenshots"] and "Satellite" in m0["description"], "workflow: index.json met beschrijving en previews")
    check("[![" in (tmp / "README.md").read_text(), "workflow: README met preview")

    check(c.post(D + "/delete").status_code == 200 and c.get(D).status_code == 404, "concept verwijderen")
    lst = c.get("/api/catalog/list").json()
    check(lst["mods"][0]["id"] == "evil-mod", "index.json van de repo gaat voor de releases")

    # GitHub does not answer: remembered for a minute, refresh tries again, the saved catalog stays visible
    class Down:
        calls = 0

        def get(self, *a, **k):
            Down.calls += 1
            raise ConnectionError("down")
    modlab.C.catalog_http = Down()
    a = c.get("/api/catalog/list", params={"refresh": 1}).json()
    n = Down.calls
    os.environ["MODLAB_MODS_REPO"] = "someone/else"      # a repository that is not in memory
    c.get("/api/catalog/list")
    m = Down.calls
    b = c.get("/api/catalog/list").json()
    check(n > 0 and m > n and Down.calls == m and a["error"] and b["error"], "GitHub down: not asked again on every visit")
    c.get("/api/catalog/list", params={"refresh": 1})
    check(Down.calls > m, "GitHub down: refresh tries again")


if __name__ == "__main__":
    test_helpers()
    test_app()
    print("alle mod-catalogus-tests geslaagd")
