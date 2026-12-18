"""Test voor de ReShade-effectpakketten zonder internet: python tests/test_reshade_packs.py

Bouwt zelf een pakketlijst (zoals EffectPackages.ini van de ReShade-installer) en zips met dezelfde indelingen als de
echte pakketten, en controleert:
  - de lijst lezen (volgorde, verplichte velden, DenyEffectFiles) en de mapnaam per pakket;
  - welke bestanden uit een zip komen: de map 'Shaders' in de zoekvolgorde van de installer, 'Textures', de deny-lijst,
    geen add-ons of uitvoerbare bestanden, geen paden buiten de pakketmap, geen symlinks, de limieten;
  - de download zelf (fetch) tegen een lokale testserver: doorverwijzingen, 404, limiet, gzip, afgebroken verbinding;
  - de endpoints: lijst (ook de bewaarde lijst zonder internet), alles of een keuze downloaden, een pakket dat mislukt
    houdt de rest niet tegen, standaardtak bij 404, eigen mappen blijven staan, opnieuw downloaden vervangt, stoppen,
    verwijderen, dubbele effecten;
  - de .fx-lezer van de editor op de schrijfwijzen uit die pakketten (qUINT, OtisFX, prod80, SweetFX-macro's), zodat
    gedownloade effecten ook echt in de effectenlijst komen.
"""
import gzip
import hashlib
import http.server
import io
import json
import os
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# een proxy uit de omgeving mag de lokale testserver niet onderscheppen
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from plugins import reshade as R  # noqa: E402
from plugins import reshade_packs as M  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("OK   " if cond else "FOUT ") + name + (f"  ({extra})" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def make_zip(files: dict, links=()) -> bytes:
    """{pad: inhoud} -> zip. Een pad dat op / eindigt is een (lege) map; links: paden die een symlink zijn."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            if name in links:
                zi = zipfile.ZipInfo(name)
                zi.external_attr = (0o120777 << 16)
                z.writestr(zi, data)
            else:
                z.writestr(name, data)
    return b.getvalue()


def plan(files: dict, deny=(), links=()):
    with zipfile.ZipFile(io.BytesIO(make_zip(files, links))) as z:
        return M.plan_zip(z.infolist(), deny)


def targets(p):
    return sorted("/".join(rel) for _, rel, _ in p["items"])


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except HTTPException as e:
        return e
    return None


FX = "uniform float Sterkte < ui_min = 0.0; ui_max = 1.0; > = 0.5;\ntechnique {name} {{ pass {{ }} }}\n"


def fx(name):
    return FX.format(name=name)


# ---------------------------------------------------------------- de lijst
LIST = r"""; zelfde opbouw als EffectPackages.ini in de tak 'list' van crosire/reshade-shaders
[02]
PackageName=qUINT by Marty McFly
PackageDescription=The qUINT shader framework (MXAO, Lightroom, ...)
InstallPath=.\reshade-shaders\Shaders\qUINT
TextureInstallPath=.\reshade-shaders\Textures
DownloadUrl=https://github.com/example/qUINT/archive/refs/heads/master.zip
RepositoryUrl=https://github.com/example/qUINT
EffectFiles=qUINT_mxao.fx,qUINT_bloom.fx

[00]
Enabled=1
Required=1
PackageName=Standard effects
PackageDescription=A small set of utility effects (DisplayDepth, UIMask, ...)
InstallPath=.\reshade-shaders\Shaders
TextureInstallPath=.\reshade-shaders\Textures
DownloadUrl=https://github.com/example/standard/archive/slim.zip
RepositoryUrl=https://github.com/example/standard/tree/slim
EffectFiles=DisplayDepth.fx,UIMask.fx

// commentaar zoals de installer het overslaat
[01]
Enabled=1
PackageName=SweetFX by CeeJay.dk
PackageDescription=The original SweetFX shader collection (LumaSharpen, SMAA, ...)
InstallPath=.\reshade-shaders\Shaders
TextureInstallPath=.\reshade-shaders\Textures
DownloadUrl=https://github.com/example/SweetFX/archive/master.zip
RepositoryUrl=https://github.com/example/SweetFX
EffectFiles=CAS.fx, Vibrance.fx,Template.fx
DenyEffectFiles=Template.fx

[03]
PackageDescription=zonder naam: telt niet mee
DownloadUrl=https://github.com/example/naamloos/archive/main.zip

[04]
PackageName=Zonder download
"""
URL_STD = "https://github.com/example/standard/archive/slim.zip"
URL_SWEET = "https://github.com/example/SweetFX/archive/master.zip"
URL_QUINT = "https://github.com/example/qUINT/archive/refs/heads/master.zip"

pk = M.parse_list(LIST)
check("lijst: drie pakketten, op sectienaam gesorteerd", [p["section"] for p in pk] == ["00", "01", "02"], pk)
check("lijst: mapnaam uit de pakketnaam", [p["id"] for p in pk] ==
      ["Standard_effects", "SweetFX_by_CeeJay.dk", "qUINT_by_Marty_McFly"], [p["id"] for p in pk])
check("lijst: Required en Enabled", pk[0]["required"] and pk[0]["enabled"] and pk[1]["enabled"]
      and not pk[1]["required"] and not pk[2]["enabled"])
check("lijst: DenyEffectFiles uit EffectFiles gehaald, spaties weg", pk[1]["effect_files"] == ["CAS.fx", "Vibrance.fx"]
      and pk[1]["deny"] == ["Template.fx"], pk[1])
check("lijst: paden en links overgenomen", pk[2]["install_path"] == ".\\reshade-shaders\\Shaders\\qUINT"
      and pk[2]["repository"] == "https://github.com/example/qUINT" and pk[2]["url"] == URL_QUINT)
two = M.parse_list("[00]\nPackageName=A b\nDownloadUrl=https://x/a.zip\n"
                   "[01]\nPackageName=A-b\nDownloadUrl=https://x/b.zip\n"
                   "[02]\nPackageName=A b\nDownloadUrl=https://x/c.zip\n")
check("lijst: twee pakketten met dezelfde naam krijgen elk een eigen map",
      [p["id"] for p in two] == ["A_b", "A-b", "A_b_02"], [p["id"] for p in two])
check("lijst: lege of vreemde tekst geeft geen pakketten",
      M.parse_list("") == [] and M.parse_list("<html>404</html>") == [])
check("slug: alleen veilige tekens", M.slug("Retro Shaders by P0NY/../x'<>") == "Retro_Shaders_by_P0NY_.._x"
      and M.slug("...") == "" and len(M.slug("x" * 300)) == 80, M.slug("Retro Shaders by P0NY/../x'<>"))
check("standaardtak: GitHub-zip -> HEAD.zip",
      M.default_branch_url(URL_QUINT) == "https://github.com/example/qUINT/archive/HEAD.zip"
      and M.default_branch_url(URL_STD) == "https://github.com/example/standard/archive/HEAD.zip")
check("standaardtak: niet voor andere links of voor HEAD.zip zelf",
      M.default_branch_url("https://example.org/pack.zip") is None
      and M.default_branch_url("https://github.com/example/qUINT/archive/HEAD.zip") is None)

# ---------------------------------------------------------------- welke bestanden uit de zip
p = plan({"SweetFX-master/README.md": "lees mij", "SweetFX-master/Shaders/SweetFX/CAS.fx": fx("CAS"),
          "SweetFX-master/Shaders/SweetFX/Template.fx": fx("Template"),
          "SweetFX-master/Shaders/SweetFX/Inc.fxh": "// include", "SweetFX-master/Shaders/Extra.addon64": "MZ",
          "SweetFX-master/Shaders/tool.exe": "MZ", "SweetFX-master/Textures/SweetFX/lut.png": b"\x89PNG",
          "SweetFX-master/docs/plaatje.png": b"\x89PNG", "SweetFX-master/Shaders/leeg/": ""}, deny=["template.FX"])
check("zip: alleen Shaders en Textures, onder hun eigen map", targets(p) ==
      ["Shaders/SweetFX/CAS.fx", "Shaders/SweetFX/Inc.fxh", "Textures/SweetFX/lut.png"], targets(p))
check("zip: deny-lijst (niet hoofdlettergevoelig) en effecten", p["denied"] == ["SweetFX/Template.fx"]
      and p["effects"] == ["SweetFX/CAS.fx"], p)
check("zip: add-ons en uitvoerbare bestanden overgeslagen", sorted(p["skipped"]) ==
      ["SweetFX-master/Shaders/Extra.addon64", "SweetFX-master/Shaders/tool.exe"], p["skipped"])
check("zip: gevonden mappen gemeld", p["shader_dir"] == "SweetFX-master/Shaders"
      and p["texture_dir"] == "SweetFX-master/Textures" and p["bytes"] == sum(s for _, _, s in p["items"]))

p = plan({"CShade-main/shaders/cBlur.fx": fx("Blur"), "CShade-main/shaders/shared/cLib.fxh": "x",
          "CShade-main/README.md": "x"})
check("zip: map 'shaders' met kleine letter telt ook", p["shader_dir"] == "CShade-main/shaders"
      and targets(p) == ["Shaders/cBlur.fx", "Shaders/shared/cLib.fxh"] and p["texture_dir"] is None, p)

p = plan({"crt-master/reshade-shaders/Shaders/crt.fx": fx("CRT"),
          "crt-master/reshade-shaders/Shaders/crt/shaders/pass.fxh": "x", "crt-master/LICENSE": "x"})
check("zip: geneste map 'shaders' onder Shaders gaat gewoon mee",
      p["shader_dir"] == "crt-master/reshade-shaders/Shaders"
      and targets(p) == ["Shaders/crt.fx", "Shaders/crt/shaders/pass.fxh"], p)

p = plan({"repo/Z/Shaders/Z.fx": fx("Z"), "repo/A/B/Shaders/Diep.fx": fx("Diep"), "repo/A/los.txt": "x"})
check("zip: zoekvolgorde van de installer (per map op naam, eerst de diepte in)",
      p["shader_dir"] == "repo/A/B/Shaders" and p["effects"] == ["Diep.fx"], p)
p = plan({"repo/zz/x.txt": "x", "repo/Shaders/Boven.fx": fx("Boven"), "repo/a/Shaders/Onder.fx": fx("Onder")})
check("zip: een map Shaders direct in de repo wint van een diepere", p["shader_dir"] == "repo/Shaders", p)

p = plan({"Depth-master/Other  Shaders/Oud.fx": fx("Oud"), "Depth-master/Shaders/Super.fx": fx("Super"),
          "Depth-master/Textures/a.png": b"x"})
check("zip: .fx buiten de map Shaders komt niet mee (zoals de installer)", p["effects"] == ["Super.fx"]
      and targets(p) == ["Shaders/Super.fx", "Textures/a.png"], p)

p = plan({"los-main/diep/in/Een.fx": fx("Een"), "los-main/fx/Twee.fx": fx("Twee"), "los-main/fx/Twee.fxh": "x",
          "los-main/afbeeldingen/voorbeeld.png": b"x"})
check("zip: zonder map Shaders de map met .fx met het kortste pad", p["shader_dir"] == "los-main/fx"
      and targets(p) == ["Shaders/Twee.fx", "Shaders/Twee.fxh"], p)
check("zip: zonder map Textures geen losse afbeeldingen", p["texture_dir"] is None)

p = plan({"r/Shaders/Goed.fx": fx("Goed"), "r/Shaders/../../buiten.fx": fx("B"), "/abs/Shaders/x.fx": fx("X"),
          "C:\\Windows\\Shaders\\y.fx": fx("Y"), "r/Shaders/kwaad'naam.fx": fx("K"), "r/Shaders/a<b>.fx": fx("L"),
          "r/Shaders/punt./z.fx": fx("Z"), "r/Shaders/link.fx": "../../../etc/passwd"}, links=["r/Shaders/link.fx"])
check("zip: paden met .., absolute paden, vreemde tekens en symlinks geweigerd", targets(p) == ["Shaders/Goed.fx"]
      and len(p["skipped"]) == 7, (targets(p), p["skipped"]))
check("zip: zonder .fx geen effectpakket", refused(plan, {"r/README.md": "x", "r/Textures/a.png": b"x"}) is not None)
e = refused(plan, {"r/Shaders/Template.fx": fx("T"), "r/Shaders/x.fxh": "x"}, deny=["Template.fx"])
check("zip: alleen geweigerde .fx = geen effectpakket", e is not None and "map met shaders" in str(e.detail), e)
old = M.FILES_MAX, M.UNPACK_MAX
M.FILES_MAX = 2
check("zip: limiet op het aantal bestanden",
      refused(plan, {f"r/Shaders/{n}.fx": fx(f"T{n}") for n in range(3)}) is not None)
M.FILES_MAX, M.UNPACK_MAX = old[0], 100
check("zip: limiet op de uitgepakte grootte", refused(plan, {"r/Shaders/a.fx": fx("A") * 20}) is not None)
M.FILES_MAX, M.UNPACK_MAX = old

tmp = Path(tempfile.mkdtemp(prefix="modlab_rspk_"))
zb = make_zip({"q-master/Shaders/qUINT_mxao.fx": fx("MXAO"), "q-master/Shaders/qUINT_common.fxh": "gedeeld",
               "q-master/Textures/ruis.png": b"\x89PNG" + bytes(500)})
with zipfile.ZipFile(io.BytesIO(zb)) as z:
    pl = M.plan_zip(z.infolist())
    n = M.extract(z, pl, tmp / "uit")
check("uitpakken: bestanden op hun plaats met de juiste inhoud", (tmp / "uit" / "Shaders" / "qUINT_mxao.fx").read_text()
      == fx("MXAO") and (tmp / "uit" / "Textures" / "ruis.png").stat().st_size == 504 and n == pl["bytes"])
with zipfile.ZipFile(io.BytesIO(zb)) as z:
    try:
        M.extract(z, M.plan_zip(z.infolist()), tmp / "stop", stop=lambda: True)
        stopped = False
    except M.Cancelled:
        stopped = True
check("uitpakken: stoppen breekt af", stopped and not (tmp / "stop" / "Shaders").exists())

# ---------------------------------------------------------------- adressen controleren
real_getaddrinfo = M.socket.getaddrinfo
M.socket.getaddrinfo = lambda *a, **k: [(2, 1, 6, "", ("140.82.121.3", 443))]
check("adres: https naar een publiek adres mag",
      M.check_url("https://github.com/x/y/archive/main.zip").hostname == "github.com")
check("adres: http geweigerd", refused(M.check_url, "http://github.com/x.zip") is not None)
check("adres: naam en wachtwoord in de link geweigerd",
      refused(M.check_url, "https://a:b@github.com/x.zip") is not None)
check("adres: file: en leeg geweigerd", refused(M.check_url, "file:///etc/passwd") is not None
      and refused(M.check_url, "") is not None)
for ip in ("127.0.0.1", "192.168.10.101", "10.0.0.5", "169.254.169.254", "::1", "fe80::1%eth0"):
    M.socket.getaddrinfo = lambda *a, ip=ip, **k: [(2, 1, 6, "", (ip, 443))]
    e = refused(M.check_url, "https://intern.example/x.zip")
    check(f"adres: {ip} is het eigen netwerk", e is not None and "eigen netwerk" in str(e.detail), e)


def no_dns(*a, **k):
    raise OSError("geen DNS")


M.socket.getaddrinfo = no_dns
e = refused(M.check_url, "https://github.com/x.zip")
check("adres: geen DNS geeft een leesbare fout",
      e is not None and e.status_code == 502 and "internet" in str(e.detail), e)
M.socket.getaddrinfo = real_getaddrinfo

# ---------------------------------------------------------------- fetch tegen een lokale testserver
BODY = make_zip({"s-main/Shaders/A.fx": fx("A")})
BIG = bytes(300_000)


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body=b"", headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path
        if p == "/zip":
            self.reply(200, BODY, [("Content-Length", str(len(BODY))), ("Content-Type", "application/zip")])
        elif p == "/zonder-lengte":
            self.reply(200, BODY)
        elif p == "/r1":
            self.reply(302, headers=[("Location", "/r2")])
        elif p == "/r2":
            self.reply(301, headers=[("Location", f"http://127.0.0.1:{PORT}/zip")])
        elif p == "/rondje":
            self.reply(302, headers=[("Location", "/rondje")])
        elif p == "/weg":
            self.reply(404, b"Not Found")
        elif p == "/stuk":
            self.reply(500, b"oeps")
        elif p == "/groot":
            self.reply(200, BIG, [("Content-Length", str(len(BIG)))])
        elif p == "/gzip":
            z = gzip.compress(b"[00]\nPackageName=X\n" * 50)
            self.reply(200, z, [("Content-Length", str(len(z))), ("Content-Encoding", "gzip")])
        elif p == "/te-kort":
            self.reply(200, BODY[:10], [("Content-Length", str(len(BODY)))])


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{PORT}"
real_check = M.check_url
checked = []
M.check_url = lambda u: checked.append(u)   # de testserver is http op 127.0.0.1: de adrescontrole staat hierboven

seen = []
got = M.fetch(U + "/zip", dest=tmp / "dl" / "a.zip", progress=lambda n, t: seen.append((n, t)))
check("fetch: naar een bestand, met grootte en sha256", (tmp / "dl" / "a.zip").read_bytes() == BODY
      and got == {"size": len(BODY), "sha256": hashlib.sha256(BODY).hexdigest(), "url": U + "/zip"}, got)
check("fetch: voortgang gemeld met het totaal", seen and seen[-1] == (len(BODY), len(BODY)), seen[-3:])
check("fetch: zonder dest de bytes zelf", M.fetch(U + "/zip") == BODY)
check("fetch: zonder Content-Length", M.fetch(U + "/zonder-lengte") == BODY)
checked.clear()
got = M.fetch(U + "/r1", dest=tmp / "dl" / "b.zip")
check("fetch: doorverwijzingen gevolgd, elk adres opnieuw gecontroleerd", got["url"] == U + "/zip"
      and checked == [U + "/r1", U + "/r2", U + "/zip"] and (tmp / "dl" / "b.zip").read_bytes() == BODY, (got, checked))
e = refused(M.fetch, U + "/rondje")
check("fetch: te veel doorverwijzingen", e is not None and "doorverwijzingen" in str(e.detail), e)
e = refused(M.fetch, U + "/weg")
check("fetch: 404 is NotFound (dan proberen we de standaardtak)", isinstance(e, M.NotFound) and e.status_code == 502, e)
e = refused(M.fetch, U + "/stuk")
check("fetch: andere fout van de server",
      e is not None and not isinstance(e, M.NotFound) and "HTTP 500" in str(e.detail), e)
e = refused(M.fetch, U + "/groot", limit=100_000)
check("fetch: groter dan de limiet (uit Content-Length)", e is not None and "groter dan" in str(e.detail), e)
e = refused(M.fetch, U + "/zonder-lengte", limit=50)
check("fetch: groter dan de limiet (tijdens het lezen)", e is not None and "groter dan" in str(e.detail), e)
check("fetch: gzip (zoals de lijst): Content-Length telt de verpakte bytes", M.fetch(U + "/gzip") ==
      b"[00]\nPackageName=X\n" * 50)
e = refused(M.fetch, U + "/te-kort", dest=tmp / "dl" / "c.zip")
check("fetch: afgebroken verbinding is een fout", e is not None and e.status_code == 502, e)
try:
    M.fetch(U + "/groot", dest=tmp / "dl" / "d.zip", stop=lambda: True)
    stopped = False
except M.Cancelled:
    stopped = True
check("fetch: stoppen breekt af", stopped)
e = refused(M.fetch, f"http://127.0.0.1:{PORT + 1 if PORT < 65000 else PORT - 1}/zip")
check("fetch: server onbereikbaar geeft een leesbare fout", e is not None and e.status_code == 502
      and "downloaden mislukt" in str(e.detail), e)
M.check_url = real_check
e = refused(M.fetch, U + "/zip")
check("fetch: met de echte adrescontrole wordt http op 127.0.0.1 geweigerd", e is not None and e.status_code == 502, e)
srv.shutdown()


# ---------------------------------------------------------------- endpoints
class C:
    DATA = tmp / "data"


SH = C.DATA / "reshade" / "shaders"
(C.DATA / "reshade").mkdir(parents=True)
(C.DATA / "reshade" / "packages" / "tmp" / "rest").mkdir(parents=True)   # rest van een afgebroken download
app = FastAPI()
R.register(app, C)
M.register(app, C)
check("start: tijdelijke resten opgeruimd", not (C.DATA / "reshade" / "packages" / "tmp").exists())
check("start: fetch staat op C (vervangbaar voor tests)", C.reshade_packs_fetch is M.fetch)

ZIP_STD = make_zip({"standard-slim/Shaders/DisplayDepth.fx": fx("DisplayDepth"),
                    "standard-slim/Shaders/UIMask.fx": fx("UIMask"), "standard-slim/Shaders/ReShade.fxh": "// kern",
                    "standard-slim/Textures/UIMask.png": b"\x89PNG", "standard-slim/README.md": "x"})
ZIP_SWEET = make_zip({"SweetFX-master/Shaders/SweetFX/CAS.fx": fx("CAS"),
                      "SweetFX-master/Shaders/SweetFX/Vibrance.fx": fx("Vibrance"),
                      "SweetFX-master/Shaders/SweetFX/Template.fx": fx("Template")})
ZIP_QUINT = make_zip({"qUINT-master/Shaders/qUINT_mxao.fx": fx("MXAO"),
                      "qUINT-master/Shaders/qUINT_bloom.fx": fx("Bloom"),
                      "qUINT-master/Shaders/qUINT_common.fxh": "x"})
SERVED = {M.LIST_URL: LIST.encode(), URL_STD: ZIP_STD, URL_SWEET: ZIP_SWEET, URL_QUINT: ZIP_QUINT}
CALLS = []


def fake_fetch(url, dest=None, limit=M.ZIP_MAX, progress=None, stop=None):
    """Vervangt de download: wat SERVED voor dit adres geeft (bytes, een fout, of een functie die bytes geeft)."""
    CALLS.append(url)
    v = SERVED.get(url)
    if v is None:
        raise M.NotFound(502, "downloaden mislukt: HTTP 404, het bestand of de tak bestaat niet")
    if isinstance(v, Exception):
        raise v
    if callable(v):
        v = v(stop)
    if dest is None:
        return v
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(v)
    if progress:
        progress(len(v), len(v))
    return {"size": len(v), "sha256": hashlib.sha256(v).hexdigest(), "url": url}


C.reshade_packs_fetch = fake_fetch
cl = TestClient(app)


def wait_job(timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        j = cl.get("/api/reshade/packages/job").json()
        if j["state"] != "running":
            return j
        time.sleep(0.02)
    raise SystemExit("job bleef hangen")


def get_list(**params):
    return cl.get("/api/reshade/packages", params=params).json()


j = get_list()
check("lijst-endpoint: drie pakketten, nog niets gedownload", [p["id"] for p in j["packages"]] ==
      ["Standard_effects", "SweetFX_by_CeeJay.dk", "qUINT_by_Marty_McFly"] and j["totals"] ==
      {"packages": 3, "downloaded": 0, "effects": 0, "bytes": 0} and not j["stale"] and j["job"]["state"] == "idle", j)
check("lijst-endpoint: bron en aantal effecten volgens de lijst", j["source"] == M.LIST_URL
      and [p["listed_effects"] for p in j["packages"]] == [2, 2, 2] and j["packages"][0]["required"])
check("lijst-endpoint: lijst bewaard op de server (niet als .ini: dat zijn presets)",
      (C.DATA / "reshade" / "packages" / "EffectPackages.list").read_bytes() == LIST.encode()
      and not list((C.DATA / "reshade" / "packages").rglob("*.ini")))
n = len(CALLS)
get_list()
check("lijst-endpoint: tweede keer uit het geheugen", len(CALLS) == n)
get_list(refresh="true")
check("lijst-endpoint: refresh haalt opnieuw op", len(CALLS) == n + 1)

# een keuze downloaden
r = cl.post("/api/reshade/packages/download", json={"ids": ["qUINT_by_Marty_McFly"]})
check("download: keuze gestart", r.status_code == 200 and r.json() == {"started": True, "total": 1}, r.text)
job = wait_job()
res = job["results"]
check("download: klaar, één pakket", job["state"] == "done" and job["done"] == 1 and len(res) == 1 and res[0]["ok"]
      and res[0]["effects"] == 2 and res[0]["files"] == 3, job)
q = SH / "qUINT_by_Marty_McFly"
check("download: bestanden onder shaders/<pakket>/Shaders", (q / "Shaders" / "qUINT_mxao.fx").is_file()
      and (q / "Shaders" / "qUINT_common.fxh").is_file() and not (q / "Textures").exists())
man = json.loads((q / M.MANIFEST).read_text())
check("download: manifest met bron, sha256, paden en effecten", man["modlab_package"] == 1 and man["url"] == URL_QUINT
      and man["sha256"] == hashlib.sha256(ZIP_QUINT).hexdigest() and man["zip_size"] == len(ZIP_QUINT)
      and man["install_path"] == ".\\reshade-shaders\\Shaders\\qUINT" and man["shader_dir"] == "qUINT-master/Shaders"
      and man["effects"] == ["qUINT_bloom.fx", "qUINT_mxao.fx"] and not man["default_branch"], man)
check("download: tijdelijke bestanden weg", not (C.DATA / "reshade" / "packages" / "tmp").exists())
eff = cl.get("/api/reshade/effects").json()
check("download: de editor ziet de effecten met het pakket als pack", sorted((e["pack"], e["file"]) for e in eff) ==
      [("qUINT_by_Marty_McFly", "qUINT_bloom.fx"), ("qUINT_by_Marty_McFly", "qUINT_mxao.fx")], eff)
j = get_list()
d = j["packages"][2]["downloaded"]
check("lijst-endpoint: pakket staat als gedownload", d and d["effects"] == 2 and d["files"] == 3 and d["at"]
      and j["totals"]["downloaded"] == 1 and j["totals"]["effects"] == 2 and j["packages"][0]["downloaded"] is None, j)

# alles downloaden; een eigen map met dezelfde naam blijft staan, een kapotte zip houdt de rest niet tegen
own = SH / "SweetFX_by_CeeJay.dk"
(own / "eigen").mkdir(parents=True)
(own / "eigen" / "Mijn.fx").write_text(fx("Mijn"))
(q / "Shaders" / "oud_bestand.fx").write_text(fx("Oud"))
check("lijst-endpoint: eigen map met dezelfde naam gemeld", get_list()["packages"][1]["blocked"] is True)
SERVED[URL_STD] = b"dit is geen zip"
r = cl.post("/api/reshade/packages/download", json={})
check("download: zonder ids alle pakketten", r.json() == {"started": True, "total": 3}, r.text)
job = wait_job()
by = {x["id"]: x for x in job["results"]}
check("download: kapotte zip gemeld, de rest gaat door", job["state"] == "done" and job["done"] == 3
      and not by["Standard_effects"]["ok"] and "geen leesbare zip" in by["Standard_effects"]["error"]
      and by["qUINT_by_Marty_McFly"]["ok"], job)
check("download: eigen map niet aangeraakt", not by["SweetFX_by_CeeJay.dk"]["ok"]
      and "komt niet van ModLab" in by["SweetFX_by_CeeJay.dk"]["error"] and (own / "eigen" / "Mijn.fx").is_file()
      and not (own / M.MANIFEST).exists() and not (own / "Shaders").exists(), by["SweetFX_by_CeeJay.dk"])
check("download: opnieuw downloaden vervangt de oude versie", not (q / "Shaders" / "oud_bestand.fx").exists()
      and (q / "Shaders" / "qUINT_mxao.fx").is_file())
check("download: mislukt pakket laat geen map achter", not (SH / "Standard_effects").exists()
      and not (C.DATA / "reshade" / "packages" / "tmp").exists())

# de tak uit de lijst bestaat niet meer -> standaardtak
del SERVED[URL_STD]
SERVED["https://github.com/example/standard/archive/HEAD.zip"] = ZIP_STD
CALLS.clear()
cl.post("/api/reshade/packages/download", json={"ids": ["standard_EFFECTS"]})
job = wait_job()
check("download: bij 404 de standaardtak van de repo", job["results"][0]["ok"] and job["results"][0]["default_branch"]
      and CALLS == [URL_STD, "https://github.com/example/standard/archive/HEAD.zip"], (job, CALLS))
man = json.loads((SH / "Standard_effects" / M.MANIFEST).read_text())
check("download: manifest noemt beide links", man["list_url"] == URL_STD and man["url"].endswith("/HEAD.zip")
      and man["default_branch"] is True and (SH / "Standard_effects" / "Textures" / "UIMask.png").is_file())
SERVED[URL_STD] = ZIP_STD

# eigen map weg -> pakket kan erin; deny-lijst toegepast
(own / "eigen" / "Mijn.fx").unlink()
(own / "eigen").rmdir()
own.rmdir()
cl.post("/api/reshade/packages/download", json={"ids": ["SweetFX_by_CeeJay.dk"]})
job = wait_job()
check("download: deny-lijst toegepast", job["results"][0]["ok"] and job["results"][0]["denied"] == 1
      and not (own / "Shaders" / "SweetFX" / "Template.fx").exists()
      and (own / "Shaders" / "SweetFX" / "Vibrance.fx").is_file(), job)

# fouten bij het starten
check("download: onbekend pakket geweigerd", cl.post("/api/reshade/packages/download",
                                                    json={"ids": ["bestaat_niet"]}).status_code == 400)
check("download: lege keuze geweigerd", cl.post("/api/reshade/packages/download", json={"ids": []}).status_code == 400)
check("download: ids moet een lijst zijn", cl.post("/api/reshade/packages/download",
                                                  json={"ids": "Standard_effects"}).status_code == 400)
old_free = M.MIN_FREE
M.MIN_FREE = 1 << 60
check("download: te weinig vrije ruimte geweigerd",
      cl.post("/api/reshade/packages/download", json={}).status_code == 507)
M.MIN_FREE = old_free

# terwijl er een download loopt: geen tweede, niet verwijderen; stoppen laat staan wat klaar is
gate, entered = threading.Event(), threading.Event()


def slow(stop):
    entered.set()
    while not gate.wait(0.01):
        if stop and stop():
            raise M.Cancelled()
    return ZIP_SWEET


SERVED[URL_SWEET] = slow
cl.post("/api/reshade/packages/download", json={})
entered.wait(5)
j = cl.get("/api/reshade/packages/job").json()
check("job: voortgang tijdens het downloaden", j["state"] == "running" and j["total"] == 3 and j["done"] == 1
      and j["current"] == "SweetFX by CeeJay.dk" and j["phase"] == "download", j)
check("job: geen tweede download tegelijk", cl.post("/api/reshade/packages/download", json={}).status_code == 409)
check("job: verwijderen kan niet tijdens een download",
      cl.delete("/api/reshade/packages/qUINT_by_Marty_McFly").status_code == 409)
check("job: de lijst toont de lopende taak", get_list()["job"]["state"] == "running")
j = cl.post("/api/reshade/packages/cancel").json()
check("job: stoppen gevraagd", j["cancel"] is True)
job = wait_job()
check("job: gestopt, wat klaar was blijft staan", job["state"] == "cancelled" and job["done"] == 1
      and [x["id"] for x in job["results"]] == ["Standard_effects"] and (SH / "Standard_effects" / M.MANIFEST).is_file()
      and (own / "Shaders" / "SweetFX" / "CAS.fx").is_file() and not (C.DATA / "reshade" / "packages" / "tmp").exists(),
      job)
check("job: stoppen zonder lopende taak doet niets",
      cl.post("/api/reshade/packages/cancel").json()["state"] == "cancelled")
SERVED[URL_SWEET] = ZIP_SWEET

# een fout midden in een pakket die geen HTTPException is, houdt de rest niet tegen
SERVED[URL_SWEET] = lambda stop: (_ for _ in ()).throw(ValueError("onverwacht"))
cl.post("/api/reshade/packages/download", json={})
job = wait_job()
by = {x["id"]: x for x in job["results"]}
check("job: onverwachte fout gemeld, de rest gaat door", job["state"] == "done" and len(job["results"]) == 3
      and by["SweetFX_by_CeeJay.dk"]["error"].startswith("ValueError") and by["qUINT_by_Marty_McFly"]["ok"]
      and (own / "Shaders" / "SweetFX" / "CAS.fx").is_file(), job)
SERVED[URL_SWEET] = ZIP_SWEET

# dubbele effecten en eigen mappen
(SH / "quintfx").mkdir()
(SH / "quintfx" / "qUINT_mxao.fx").write_text(fx("MXAO"))
(SH / "quintfx" / "Eigen.fx").write_text(fx("Eigen"))
j = get_list()
check("dubbel: hetzelfde .fx in een eigen map en in een pakket gemeld", j["duplicates"] ==
      [{"file": "qUINT_mxao.fx", "packs": ["qUINT_by_Marty_McFly", "quintfx"]}], j["duplicates"])
check("dubbel: de eigen map is geen pakket", [p["id"] for p in j["packages"]] ==
      ["Standard_effects", "SweetFX_by_CeeJay.dk", "qUINT_by_Marty_McFly"] and j["orphans"] == [])

# verwijderen
check("verwijderen: eigen map geweigerd", cl.delete("/api/reshade/packages/quintfx").status_code == 409
      and (SH / "quintfx" / "Eigen.fx").is_file())
check("verwijderen: onbekend pakket", cl.delete("/api/reshade/packages/bestaat_niet").status_code == 404)
check("verwijderen: vreemde naam geweigerd", cl.delete("/api/reshade/packages/..").status_code in (400, 404)
      and cl.delete("/api/reshade/packages/a b").status_code == 400 and SH.is_dir())
r = cl.delete("/api/reshade/packages/qUINT_by_Marty_McFly")
check("verwijderen: gedownload pakket weg", r.status_code == 200 and r.json() == {"deleted": "qUINT_by_Marty_McFly"}
      and not q.exists() and get_list()["packages"][2]["downloaded"] is None, r.text)
check("verwijderen: dubbele melding weg", get_list()["duplicates"] == [])

# zonder internet: de bewaarde lijst; een pakket dat niet meer in de lijst staat
SERVED[M.LIST_URL] = HTTPException(502, "github.com niet gevonden: heeft de server internet?")
j = get_list(refresh="true")
check("lijst-endpoint: zonder internet de bewaarde lijst, met melding", j["stale"] is True and len(j["packages"]) == 3
      and "internet" in j["error"] and j["fetched"], j)
SERVED[M.LIST_URL] = LIST.replace("PackageName=Standard effects", "PackageName=Standaard nieuw").encode()
time.sleep(0.01)
j = get_list(refresh="true")
check("lijst-endpoint: pakket dat uit de lijst verdween staat apart", not j["stale"]
      and [p["id"] for p in j["packages"]] == ["Standaard_nieuw", "SweetFX_by_CeeJay.dk", "qUINT_by_Marty_McFly"]
      and [o["id"] for o in j["orphans"]] == ["Standard_effects"] and j["orphans"][0]["downloaded"]["effects"] == 2, j)
check("verwijderen: ook een pakket dat niet meer in de lijst staat",
      cl.delete("/api/reshade/packages/Standard_effects").status_code == 200 and not (SH / "Standard_effects").exists())

# een verse server zonder internet en zonder bewaarde lijst
C2 = type("C2", (), {"DATA": tmp / "data2"})
(C2.DATA / "reshade").mkdir(parents=True)
app2 = FastAPI()
M.register(app2, C2)
C2.reshade_packs_fetch = lambda *a, **k: (_ for _ in ()).throw(HTTPException(502, "geen internet"))
cl2 = TestClient(app2)
r = cl2.get("/api/reshade/packages")
check("lijst-endpoint: geen internet en geen bewaarde lijst = leesbare fout", r.status_code == 502
      and "pakketlijst ophalen mislukt" in r.json()["detail"], r.text)
check("download: zonder lijst ook een leesbare fout",
      cl2.post("/api/reshade/packages/download", json={}).status_code == 502)
C2.reshade_packs_fetch = lambda *a, **k: b"<html>geen lijst</html>"
check("lijst-endpoint: onleesbare lijst geweigerd", cl2.get("/api/reshade/packages").status_code == 502)

# ---------------------------------------------------------------- de .fx-lezer van de editor
SHADER = r'''
// uniform float Weg < ui_min = 0.0; > = 1.0;
/* technique OokWeg { pass { } } */
uniform float Exposure < ui_type = "slider"; ui_label = "Belichting"; ui_category = "Kleur";
    ui_min = -4.0f; ui_max = 4.0f; ui_step = 0.01f; > = 0.0;
uniform int Grootte < __UNIFORM_SLIDER_INT1
    ui_min = 1; ui_max = 50;
    ui_label = "Grootte van de pixels";
> = 2;
uniform float Breedte < ui_min = 1.0; ui_max = BUFFER_WIDTH; ui_step = 1.0 / 100.0; > = 320.0;
uniform int Modus < ui_type = "combo"; ui_label = "Modus";
    ui_items = "Uit\0"
               "Zacht\0"
               "Hard; fel\0"; > = 1;
uniform bool Hulp < ui_label = "Hulp"; ui_tooltip = "Zie https://example.org/wiki > uitleg; meer >> hier"; > = false;
uniform float Na < string ui_label = "Na de link"; float ui_min = .5; float ui_max = 2.; > = 1.5;
uniform float3 Tint < ui_type = "color"; > = float3(1.0, 0.5, 0.25);
uniform float2 Midden < ui_min = 0.0; ui_max = 1.0; > = float2(.5, 0.25);
uniform float Tijd < source = "timer"; ui_hidden = true; > = 0.0;

technique MXAO
< ui_tooltip = "                     >> test::MXAO <<\n\n"
               "Een tooltip met ; en > erin.\n"; >
{
    pass { VertexShader = VS; PixelShader = PS; }
}
technique Scherpte
#if __RESHADE__ >= 40000
    < ui_tooltip = "Versie " VERSIE "\n=====\n"
                   "https://example.org/doc"; >
#endif
{
    pass { }
}
technique Gewoon { pass { } }
technique MetLabel < ui_label = "Met label"; > { pass { } }
'''
fxfile = tmp / "Proef.fx"
fxfile.write_text(SHADER)
e = R.parse_fx(fxfile)
u = {x["name"]: x for x in e["uniforms"]}
check("fx: technieken met '>' in de tooltip (qUINT) en met #if ertussen (OtisFX)", e["techniques"] ==
      ["MXAO", "Scherpte", "Gewoon", "MetLabel"], e["techniques"])
check("fx: commentaar telt niet mee, verborgen uniform niet getoond", list(u) ==
      ["Exposure", "Grootte", "Breedte", "Modus", "Hulp", "Na", "Tint", "Midden"], list(u))
check("fx: getallen met f erachter (prod80)", (u["Exposure"]["min"], u["Exposure"]["max"], u["Exposure"]["step"]) ==
      (-4.0, 4.0, 0.01) and u["Exposure"]["label"] == "Belichting" and u["Exposure"]["category"] == "Kleur",
      u["Exposure"])
check("fx: macro vóór de eerste eigenschap (SweetFX)", (u["Grootte"]["min"], u["Grootte"]["max"]) == (1.0, 50.0)
      and u["Grootte"]["label"] == "Grootte van de pixels" and u["Grootte"]["default"] == 2, u["Grootte"])
check("fx: grens die geen getal is geeft geen fout meer", u["Breedte"]["min"] == 1.0 and u["Breedte"]["max"] is None
      and u["Breedte"]["step"] is None and u["Breedte"]["default"] == 320.0, u["Breedte"])
check("fx: keuzelijst over meerdere teksten, met ; in een keuze", u["Modus"]["items"] == ["Uit", "Zacht", "Hard; fel"]
      and u["Modus"]["default"] == 1, u["Modus"])
check("fx: link en '>' in een tooltip breken de volgende uniform niet", u["Hulp"]["label"] == "Hulp"
      and u["Hulp"]["default"] is False and u["Na"]["label"] == "Na de link"
      and (u["Na"]["min"], u["Na"]["max"], u["Na"]["default"]) == (0.5, 2.0, 1.5), (u["Hulp"], u["Na"]))
check("fx: beginwaarde van een vector zonder het cijfer uit float3 (was 3, 1.0, 0.5), en .5 is 0.5",
      u["Tint"]["default"] == [1.0, 0.5, 0.25] and u["Tint"]["type"] == "float3"
      and u["Midden"]["default"] == [0.5, 0.25], (u["Tint"], u["Midden"]))
stripped = R.strip_comments('a = "http://x/*y*/"; // weg\n/* ook\nweg */b')
check("fx: strip_comments laat tekst tussen aanhalingstekens staan", stripped == 'a = "http://x/*y*/"; \nb',
      repr(stripped))
plain = tmp / "Vibrance.fx"
plain.write_text('uniform float Vibrance < ui_type = "slider"; ui_min = -1.0; ui_max = 1.0;\n'
                 '\tui_tooltip = "Intelligently saturates"; > = 0.15;\ntechnique Vibrance { pass { } }\n')
e = R.parse_fx(plain)
check("fx: een gewoon effect leest zoals voorheen", e == {
    "file": "Vibrance.fx", "techniques": ["Vibrance"], "uniforms": [
        {"name": "Vibrance", "type": "float", "default": 0.15, "label": "Vibrance", "category": "", "min": -1.0,
         "max": 1.0, "step": None, "items": []}]}, e)
check("fx: het resultaat is geldige JSON (geen NaN of Infinity)", json.dumps(R.parse_fx(fxfile), allow_nan=False) != "")

print()
print("ALLES OK" if not fails else f"{len(fails)} FOUT(EN): {fails}")
sys.exit(1 if fails else 0)
