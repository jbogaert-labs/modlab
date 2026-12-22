"""Mod-catalogus: eigen mods publiceren als GitHub Release, ze terugvinden in een catalogus en ze in ModLab installeren.

Drie delen:
  1. Concept (draft) per mod in data/catalog/drafts/<id>/: de modbestanden (mod/), bron-PNG's (sources/) en
     screenshots (screenshots/), met naam, game, versie, beschrijving en licenties. 'Uit GTA Kaart' vult alles
     automatisch: de geïnstalleerde 970-ModLab-Map_P.pak uit ~mods (of wat klaarstaat), de kaart-textures als PNG en
     screenshots die ModLab zelf uit de texture maakt (overzicht, detailuitsneden en, als de drager er nog is,
     'voor'). Eigen bestanden en in-game screenshots kun je erbij uploaden.
  2. Publiceren: een bundel <id>-<versie>.zip (manifest.json met sha256 per bestand, LEESMIJ, mod/, sources/,
     screenshots/) plus manifest.json (met sha256 van de zip) en de screenshots los, als assets van een Release
     <id>-v<versie> in een publieke repo (standaard jbogaert-labs/modlab-mods). Inloggen bij GitHub met de
     release-app van de organisatie (app-id + private key) of een fine-grained token met alleen Contents: write op die
     repo; die staan in .env (MODLAB_RELEASE_APP_ID / MODLAB_RELEASE_APP_KEY_FILE / MODLAB_GITHUB_TOKEN) of
     versleuteld in data/catalog (zelfde SecretBox als de AI-assistent), nooit in de repo. Zonder inlog: de bundel
     downloaden en zelf als Release uploaden. In de mods-repo maakt een workflow (addons/modlab-mods) bij elke release
     index.json en de README met previews.
  3. Catalogus: index.json van de mods-repo (anders de Releases-API), installeren en verwijderen. Installeren haalt
     de bundel, controleert de sha256 van de zip en van elk bestand, maakt eerst een back-up van wat er in de game
     staat (ook 'bestond nog niet') en schrijft dan. Verwijderen zet die back-up terug; als het bestand intussen door
     iets anders is veranderd, alleen met 'force'. Doelen in deze versie: gta:<sa|vc|gta3>:mods (een pak in ~mods).

Plus 'Bundel voor AI-chat': zip met de kaart-texture (vol formaat en 2048 px), screenshots, manifest en een
opdrachttekst, om in een aparte chat de kaart realistischer te laten maken (en daarna als 'eigen beeld' in GTA Kaart te
zetten).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import shutil
import threading
import time
import zipfile
from pathlib import Path

import numpy as np
from fastapi import File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response

from plugins import datafiles
from plugins import fh6_gamefiles as G
from plugins import i18n_server as TR

ID = "mod_catalog"
NAME = "Mod-catalogus"
SCRIPT = ""
OPS = []

DEFAULT_REPO = "jbogaert-labs/modlab-mods"
API = "https://api.github.com"
SCHEMA = 1
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,59}")
VER_RE = re.compile(r"\d{1,4}\.\d{1,4}\.\d{1,4}")
REPO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ ()+~-]{0,120}")
ROLES = {"mod": "mod", "source": "sources", "screenshot": "screenshots"}
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")
GAMES = {"gta-sa": ("gta", "sa", "GTA San Andreas DE"), "gta-vc": ("gta", "vc", "GTA Vice City DE"),
         "gta3": ("gta", "gta3", "GTA III DE"), "fh6": ("fh6", "", "Forza Horizon 6")}
GTA_GAME = {"sa": "gta-sa", "vc": "gta-vc", "gta3": "gta3"}
MAX_UPLOAD = 2 << 30          # grootste bestand in een concept
MAX_BUNDLE = 4 << 30          # grootste bundel die ModLab downloadt
MAX_MANIFEST = 1 << 20
SHOT_SIDE = 1600              # overzichts-screenshot
DETAIL = 1024                 # detailuitsnede (op ware grootte)
AI_SMALL = 2048               # kleinere kaart voor chats met een uploadlimiet
NOT_AUTO = "niet automatisch te installeren: geen installatieregel"
CACHE_S = 600                 # catalogus 10 minuten bewaren
FAIL_S = 60                   # GitHub not reachable: try again after a minute, not on every visit


# ------------------------------------------------------------------ hulpjes zonder app (getest los)
def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def clean_rel(rel: str) -> str:
    """Pad binnen een bundel: alleen mod/, sources/ of screenshots/ en geen '..'."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    parts = rel.split("/")
    if len(parts) != 2 or parts[0] not in ROLES.values() or not NAME_RE.fullmatch(parts[1]) or ".." in rel:
        raise HTTPException(400, f"ongeldig pad in bundel: {rel[:80]}")
    return rel


def check_manifest(m) -> dict:
    """Manifest uit een bundel of de catalogus controleren. Geeft het manifest terug of 400."""
    if not isinstance(m, dict) or m.get("schema") != SCHEMA:
        raise HTTPException(400, "manifest: onbekend schema")
    if not ID_RE.fullmatch(str(m.get("id") or "")) or not VER_RE.fullmatch(str(m.get("version") or "")):
        raise HTTPException(400, "manifest: id of versie ongeldig")
    if m.get("game") not in GAMES:
        raise HTTPException(400, "manifest: onbekende game")
    files = m.get("files")
    if not isinstance(files, list) or not files:
        raise HTTPException(400, "manifest: geen bestanden")
    seen = set()
    for x in files:
        if not isinstance(x, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(x.get("sha256") or "")):
            raise HTTPException(400, "manifest: bestand zonder sha256")
        x["path"] = clean_rel(x.get("path"))
        if x["path"].lower() in seen:
            raise HTTPException(400, "manifest: dubbel bestand")
        seen.add(x["path"].lower())
    for x in m.get("install") or []:
        if not isinstance(x, dict) or str(x.get("file") or "").lower() not in seen:
            raise HTTPException(400, "manifest: installatie verwijst naar een onbekend bestand")
        if not NAME_RE.fullmatch(str(x.get("name") or "")):
            raise HTTPException(400, "manifest: ongeldige bestandsnaam voor de game")
    return m


def tag_of(mid, version):
    return f"{mid}-v{version}"


def bundle_name(mid, version):
    return f"{mid}-{version}.zip"


def shot_asset(rel):
    """Naam van een screenshot als los release-asset."""
    return "screenshot-" + rel.split("/", 1)[1]


def detail_spots(gray: np.ndarray, n=3, frac=0.18):
    """Plekken (fx, fy in 0..1) met de meeste detail (wegen, kust, stad) voor detailuitsneden; niet te dicht bij
    elkaar en niet tegen de rand. gray = klein grijsbeeld (bv. 256 px)."""
    h, w = gray.shape
    g = gray.astype(np.float32)
    gy, gx = np.abs(np.diff(g, axis=0))[:, :-1], np.abs(np.diff(g, axis=1))[:-1, :]
    e = gx + gy
    cells = 8
    ch, cw = max(1, e.shape[0] // cells), max(1, e.shape[1] // cells)
    score = []
    for j in range(1, cells - 1):
        for i in range(1, cells - 1):
            score.append((float(e[j * ch:(j + 1) * ch, i * cw:(i + 1) * cw].mean()), (i + .5) / cells, (j + .5) / cells))
    score.sort(reverse=True)
    out = []
    for s, fx, fy in score:
        if all(abs(fx - a) > frac or abs(fy - b) > frac for a, b in out):
            out.append((fx, fy))
        if len(out) == n:
            break
    return out


def screenshots_from(img, before=None):
    """Automatische screenshots uit een kaart-texture (PIL): overzicht, detailuitsneden op ware grootte en, als het
    origineel er is, een 'voor'-overzicht. Geeft [(naam, jpeg-bytes)]."""
    from PIL import Image
    rgb = img.convert("RGB")
    out = []

    def jpg(im, name):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=88)
        out.append((name, b.getvalue()))
    ov = rgb.copy()
    ov.thumbnail((SHOT_SIDE, SHOT_SIDE), Image.LANCZOS)
    jpg(ov, "01-overview.jpg")
    small = rgb.copy()
    small.thumbnail((256, 256))
    side = min(DETAIL, rgb.width // 2, rgb.height // 2)
    if side >= 64:
        for n, (fx, fy) in enumerate(detail_spots(np.asarray(small.convert("L"))), 2):
            x = int(min(max(0, fx * rgb.width - side / 2), rgb.width - side))
            y = int(min(max(0, fy * rgb.height - side / 2), rgb.height - side))
            jpg(rgb.crop((x, y, x + side, y + side)), f"{n:02d}-detail.jpg")
    if before is not None:
        b = before.convert("RGB")
        b.thumbnail((SHOT_SIDE, SHOT_SIDE), Image.LANCZOS)
        jpg(b, "00-before.jpg")
    return out


AI_TASK = {
    "nl": """# Opdracht: maak deze kaart realistischer

Dit is de kaart-texture van {game} (Definitive Edition), gemaakt met ModLab.
Bestanden in deze zip:
- `map/{tex}.png`: de texture op ware grootte ({w}x{h} px). Dit is het bestand dat terug moet.
- `map/{tex}-{small}.png`: dezelfde kaart verkleind, voor als je chat geen groot bestand aanneemt.
- `screenshots/`: overzicht en detailuitsneden{before}.
- `manifest.json`: naam, versie, stijl en bronnen.

Wat ik wil:
1. Een realistische satellietlook: echte kleuren van land, stad, woestijn, bos en water, fijne structuur, geen
   getekende vlakken.
2. Wegen, kustlijn, rivieren en bruggen blijven precies op dezelfde plek (de radar in de game moet blijven kloppen).
3. Exact dezelfde afmetingen ({w}x{h}), geen rand, geen tekst, geen iconen, geen watermerk.
4. Geef een PNG terug (of beschrijf de stappen of code om hem te maken als je zelf geen afbeelding kunt maken).

Daarna zet ik hem in ModLab bij GTA Kaart > 'Eigen beeld' en installeer ik hem weer.
""",
    "en": """# Task: make this map more realistic

This is the map texture of {game} (Definitive Edition), made with ModLab.
Files in this zip:
- `map/{tex}.png`: the texture at full size ({w}x{h} px). This is the file I need back.
- `map/{tex}-{small}.png`: the same map scaled down, in case your chat does not accept a large file.
- `screenshots/`: overview and detail crops{before}.
- `manifest.json`: name, version, style and sources.

What I want:
1. A realistic satellite look: real colours of land, city, desert, forest and water, fine structure, no flat drawn
   areas.
2. Roads, coastline, rivers and bridges stay exactly in the same place (the in-game radar must still match).
3. Exactly the same size ({w}x{h}), no border, no text, no icons, no watermark.
4. Return a PNG (or describe the steps or code to make it if you cannot create an image yourself).

I will then put it in ModLab under GTA Map > 'Own image' and install it again.
""",
}


# ------------------------------------------------------------------ GitHub
class GitHub:
    """Kleine GitHub-client: release-app (JWT -> installatietoken) of een token. Geheimen komen nooit in logs of
    foutmeldingen."""

    def __init__(self, repo, token=None, app_id=None, app_key=None, session=None):
        import requests
        self.repo, self.http = repo, session or requests.Session()
        self._token, self.app_id, self.app_key = token, app_id, app_key

    def _hdr(self, token, extra=None):
        h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "ModLab"}
        if token:
            h["Authorization"] = f"Bearer {token}"
        return {**h, **(extra or {})}

    def _scrub(self, msg):
        msg = str(msg)
        for s in (self._token, self.app_key):
            if s and len(s) >= 6:
                msg = msg.replace(s, "***")
        return msg[:300]

    def call(self, method, url, token=None, ok=(200, 201), **kw):
        url = url if url.startswith("https://") else API + url
        r = self.http.request(method, url, headers=self._hdr(token, kw.pop("headers", None)), timeout=kw.pop("timeout", 60),
                              **kw)
        if r.status_code not in ok:
            try:
                msg = r.json().get("message") or r.text
            except ValueError:
                msg = r.text
            raise HTTPException(502 if r.status_code >= 500 else 409 if r.status_code in (409, 422) else 502,
                                f"GitHub {r.status_code}: {self._scrub(msg)}")
        return r

    def app_jwt(self):
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        try:
            key = serialization.load_pem_private_key(self.app_key.encode(), password=None)
        except (ValueError, TypeError):
            raise HTTPException(400, "private key van de release-app is geen geldige PEM")
        b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
        now = int(time.time())
        head = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        body = b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": str(self.app_id)}).encode())
        sig = key.sign(head + b"." + body, padding.PKCS1v15(), hashes.SHA256())
        return (head + b"." + body + b"." + b64(sig)).decode()

    def token(self):
        if self._token:
            return self._token
        if not (self.app_id and self.app_key):
            raise HTTPException(409, "geen GitHub-inlog ingesteld: stel de release-app of een token in, of download "
                                     "de bundel en upload hem zelf")
        jwt = self.app_jwt()
        inst = self.call("GET", f"/repos/{self.repo}/installation", jwt).json()
        r = self.call("POST", f"/app/installations/{inst['id']}/access_tokens", jwt,
                      json={"repositories": [self.repo.split("/", 1)[1]], "permissions": {"contents": "write"}})
        self._token = r.json()["token"]
        return self._token

    def release_exists(self, tag):
        t = self.token()
        r = self.http.get(f"{API}/repos/{self.repo}/releases/tags/{tag}", headers=self._hdr(t), timeout=30)
        return r.status_code == 200

    def publish(self, tag, name, body, assets, progress=None):
        """Release als concept maken, assets uploaden, dan publiceren (pas dan draait de index-workflow). Mislukt
        het onderweg, dan wordt het concept weer weggehaald."""
        t = self.token()
        rel = self.call("POST", f"/repos/{self.repo}/releases", t,
                        json={"tag_name": tag, "name": name, "body": body, "draft": True}).json()
        try:
            up = rel["upload_url"].split("{", 1)[0]
            for n, (aname, path, ctype) in enumerate(assets, 1):
                if progress:
                    progress(n, len(assets), aname)
                with open(path, "rb") as f:
                    self.call("POST", up, t, params={"name": aname}, data=f, timeout=3600,
                              headers={"Content-Type": ctype, "Content-Length": str(Path(path).stat().st_size)})
            done = self.call("PATCH", f"/repos/{self.repo}/releases/{rel['id']}", t, json={"draft": False}).json()
        except Exception:
            try:
                self.http.delete(f"{API}/repos/{self.repo}/releases/{rel['id']}", headers=self._hdr(t), timeout=30)
            except Exception:  # noqa: BLE001
                pass
            raise
        return {"url": done.get("html_url"), "id": done.get("id"), "tag": tag}


def release_body(m, repo, lang="en"):
    """Releasetekst (Engels, publiek): beschrijving, previews, installeren, bronnen en sha256."""
    base = f"https://github.com/{repo}/releases/download/{tag_of(m['id'], m['version'])}/"
    shots = [x for x in m["files"] if x.get("role") == "screenshot"]
    lines = [m.get("description") or "", ""]
    lines += [f"![{x['path'].split('/', 1)[1]}]({base}{shot_asset(x['path'])})" for x in shots[:4]]
    lines += ["", f"**Game:** {GAMES[m['game']][2]}  ", f"**Version:** {m['version']}", "",
              "### Install", "", "In ModLab: *Mod catalog* → *Install* (makes a backup of the original first).", ""]
    for x in m.get("install") or []:
        where = "Gameface/Content/Paks/~mods/" if str(x.get("target", "")).endswith(":mods") else x.get("target")
        lines.append(f"By hand: put `{x['name']}` from the zip (`{x['file']}`) in `{where}`.")
    lines += ["", "### Sources and licences", "", m.get("license") or "-"]
    lines += [f"- {s.get('name')}: {s.get('license') or ''} {s.get('url') or ''}".rstrip() for s in m.get("sources") or []]
    if m.get("contains_game_assets"):
        lines += ["", "_Contains modified files of the game itself; you need your own copy of the game._"]
    lines += ["", "### sha256", "", "```"] + [f"{x['sha256']}  {x['path']}" for x in m["files"]] + ["```"]
    return "\n".join(lines)


# ------------------------------------------------------------------ plugin
def register(app, C):
    root = C.DATA / "catalog"
    drafts = root / "drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    job = {"running": False}
    cache, failed = {}, {}

    def load_json(p, default):
        try:
            return json.loads(Path(p).read_text())
        except (OSError, ValueError):
            return default

    def save_json(p, obj):
        datafiles.write_text(p, json.dumps(obj, indent=1))

    def lang(request):
        return TR.lang_of(request) if request is not None else "nl"

    # ------------------------------------------------------------ instellingen en geheimen
    def settings():
        return load_json(root / "settings.json", {})

    def box():
        from plugins.ai_core import SecretBox
        return SecretBox(root)

    def repo():
        r = (os.environ.get("MODLAB_MODS_REPO") or settings().get("repo") or DEFAULT_REPO).strip()
        if not REPO_RE.fullmatch(r):
            raise HTTPException(400, "repo moet de vorm eigenaar/naam hebben")
        return r

    def creds():
        """(soort, token, app_id, app_key): uit .env, anders versleuteld uit data/catalog."""
        tok = os.environ.get("MODLAB_GITHUB_TOKEN", "").strip()
        aid = os.environ.get("MODLAB_RELEASE_APP_ID", "").strip()
        kf = os.environ.get("MODLAB_RELEASE_APP_KEY_FILE", "").strip()
        key = Path(kf).read_text() if kf and Path(kf).is_file() else ""
        if aid and key:
            return "app (.env)", None, aid, key
        if tok:
            return "token (.env)", tok, None, None
        s = settings()
        if s.get("app_id") and s.get("app_key"):
            k = box().dec(s["app_key"])
            if k:
                return "app", None, s["app_id"], k
        if s.get("token"):
            t = box().dec(s["token"])
            if t:
                return "token", t, None, None
        return None, None, None, None

    def github(session=None):
        kind, tok, aid, key = creds()
        return GitHub(repo(), tok, aid, key, session=getattr(C, "catalog_http", None) or session)

    @app.get("/api/catalog/settings")
    def get_settings():
        kind, tok, aid, _ = creds()
        s = settings()
        return {"repo": repo(), "auth": kind, "app_id": aid or None,
                "token_hint": ("…" + tok[-4:]) if tok else None,
                "env": {k: bool(os.environ.get(k)) for k in ("MODLAB_MODS_REPO", "MODLAB_GITHUB_TOKEN",
                                                              "MODLAB_RELEASE_APP_ID", "MODLAB_RELEASE_APP_KEY_FILE")},
                "stored": {"token": bool(s.get("token")), "app": bool(s.get("app_key"))}}

    @app.post("/api/catalog/settings")
    def set_settings(body: dict):
        """repo, token, app_id + app_key (PEM). Lege string = wissen. Geheimen worden versleuteld bewaard en nooit
        teruggegeven."""
        s = settings()
        if "repo" in body:
            r = str(body["repo"] or "").strip()
            if r and not REPO_RE.fullmatch(r):
                raise HTTPException(400, "repo moet de vorm eigenaar/naam hebben")
            s["repo"] = r
        if "token" in body:
            t = str(body["token"] or "").strip()
            if t and not re.fullmatch(r"[A-Za-z0-9_]{20,255}", t):
                raise HTTPException(400, "dit lijkt geen GitHub-token")
            s["token"] = box().enc(t) if t else ""
        if "app_id" in body or "app_key" in body:
            aid, key = str(body.get("app_id") or "").strip(), str(body.get("app_key") or "").strip()
            if aid and not aid.isdigit():
                raise HTTPException(400, "app-id is een getal")
            if key and "PRIVATE KEY" not in key:
                raise HTTPException(400, "private key van de release-app is geen geldige PEM")
            if "app_id" in body:
                s["app_id"] = aid
            if "app_key" in body:       # niet meegestuurd = de bewaarde sleutel blijft; lege string = wissen
                s["app_key"] = box().enc(key) if key else ""
        root.mkdir(parents=True, exist_ok=True)
        save_json(root / "settings.json", s)
        return get_settings()

    # ------------------------------------------------------------ concepten
    def ddir(did, need=True):
        if not ID_RE.fullmatch(did or ""):
            raise HTTPException(400, "ongeldig concept-id")
        d = drafts / did
        if need and not (d / "draft.json").is_file():
            raise HTTPException(404, "concept niet gevonden")
        return d

    def files_of(d):
        out = []
        for role, sub in ROLES.items():
            for p in sorted((d / sub).glob("*")) if (d / sub).is_dir() else []:
                if p.is_file() and not p.name.endswith(".part"):
                    out.append({"path": f"{sub}/{p.name}", "role": role, "size": p.stat().st_size})
        return out

    def draft_view(d):
        m = load_json(d / "draft.json", {})
        return {**m, "files": files_of(d)}

    def refuse_existing(did, body):
        """Een bestaand concept (met eigen screenshots en bestanden) alleen vervangen als daar expliciet om gevraagd is."""
        if (ddir(did, need=False) / "draft.json").is_file() and not body.get("overwrite"):
            raise HTTPException(409, f"concept bestaat al: {did}. Opnieuw maken wist de bestanden die erin staan")

    def new_draft(meta, did=None):
        did = did or meta["id"]
        d = ddir(did, need=False)
        if d.exists():
            shutil.rmtree(d)
        for sub in ROLES.values():
            (d / sub).mkdir(parents=True)
        save_json(d / "draft.json", meta)
        return d

    def gta_api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def gta_map_parts(k):
        """Wat er voor GTA Kaart van game k is: pak (lokaal tijdelijk bestand of None), textures [(naam, PIL)],
        origineel (PIL of None), stijl. Bron: de pak in ~mods; anders wat klaarstaat in GTA Kaart."""
        from plugins import gta_map as M
        from plugins import ue4pak
        from plugins import ue4tex as X
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = M.MAX_SIDE * M.MAX_SIDE * 4
        mdir = C.DATA / "gta" / "map" / k
        tmp = root / "tmp"
        tmp.mkdir(parents=True, exist_ok=True)
        pak = None
        try:
            a = gta_api()
            f = a.fs()
            g = a.game(k, f)
            if g.get("mods"):
                names = {e.name.lower(): e.name for e in f.listdir(g["mods"]) if not e.is_dir}
                name = names.get(M.PAK_NAME.lower()) or names.get((M.PAK_NAME + ".off").lower())
                if name:
                    pak = tmp / f"{k}-{M.PAK_NAME}"
                    with f.open(G.join(g["mods"], name)) as src, open(pak, "wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
        except HTTPException:
            pak = None
        texes = []
        style = {}
        if pak and pak.is_file():
            with open(pak, "rb") as h:
                info = M.read_carrier(h)
                h.seek(0)
                p = ue4pak.Pak(h)
                for t in info["textures"]:
                    if M.is_normal_map(t) or max(t["width"], t["height"]) < 256:
                        continue
                    try:
                        uexp = p.read(t["path"], limit=M.MAX_FILE)
                        ubulk = p.read(t["ubulk"], limit=M.MAX_FILE) if t.get("ubulk") else None
                        texes.append((t["name"], X.decode(uexp, X.parse(uexp, len(ubulk) if ubulk else None), ubulk, 0),
                                      t["path"]))
                    except (ue4pak.PakError, X.TexError):
                        continue
        else:
            for sp in sorted((mdir / "staged").glob("*/state.json")):
                st = load_json(sp, None)
                if not st or not (sp.parent / "tex.uexp").is_file():
                    continue
                uexp = (sp.parent / "tex.uexp").read_bytes()
                ub = sp.parent / "tex.ubulk"
                ubulk = ub.read_bytes() if ub.is_file() else None
                try:
                    img = X.decode(uexp, X.parse(uexp, len(ubulk) if ubulk else None), ubulk, 0)
                except X.TexError:
                    continue
                texes.append((st["texture"].rsplit("/", 1)[-1].rsplit(".", 1)[0], img, st["texture"]))
                style = st.get("style") or style
        stf = load_json(mdir / "state.json", {}).get("installed") or {}
        style = stf.get("style") or style
        if not texes:
            raise HTTPException(409, "geen kaart gevonden: installeer of zet eerst een kaart klaar in GTA Kaart")
        texes.sort(key=lambda x: -(x[1].width * x[1].height))
        before = None
        cp = mdir / "carrier.pak"
        if cp.is_file():
            try:
                with open(cp, "rb") as h:
                    info = M.read_carrier(h)
                    h.seek(0)
                    p = ue4pak.Pak(h)
                    path = texes[0][2]
                    t = next((x for x in info["textures"] if x["path"].lower() == path.lower()), None)
                    if t:
                        uexp = p.read(t["path"], limit=M.MAX_FILE)
                        ubulk = p.read(t["ubulk"], limit=M.MAX_FILE) if t.get("ubulk") else None
                        before = X.decode(uexp, X.parse(uexp, len(ubulk) if ubulk else None), ubulk, 0)
            except Exception:  # noqa: BLE001 - 'voor' is een extraatje
                before = None
        return {"pak": pak if pak and pak.is_file() else None, "textures": [(n, i) for n, i, _ in texes],
                "before": before, "style": style, "pak_name": M.PAK_NAME}

    def gta_map_sources(style):
        from plugins import satmap as S
        out = [{"name": "Map layout (roads, coast)", "license": "from the game's own map, Rockstar Games",
                "url": ""}]
        if (style or {}).get("photo", 0) > 0:
            out.append({"name": "Aerial photo texture", "license": TR.tr(S.ATTRIBUTION, "en"), "url": ""})
        return out

    def save_png(img, p):
        img.save(p, "PNG", compress_level=3)

    @app.get("/api/catalog/drafts")
    def list_drafts():
        return {"drafts": [draft_view(p.parent) for p in sorted(drafts.glob("*/draft.json"))]}

    @app.post("/api/catalog/drafts")
    def create_draft(body: dict):
        """{source: 'gta_map', game: 'sa'} vult alles automatisch; {source: 'empty', id, game} = leeg concept.
        Bestaat het concept al, dan 409, tenzij overwrite=true."""
        src = str(body.get("source") or "empty")
        if src == "gta_map":
            k = str(body.get("game") or "sa")
            if k not in GTA_GAME:
                raise HTTPException(400, "game: sa, vc of gta3")
            gk = GTA_GAME[k]
            did = str(body.get("id") or f"{gk}-modlab-map")
            if not ID_RE.fullmatch(did):
                raise HTTPException(400, "ongeldig concept-id")
            refuse_existing(did, body)
            with lock:
                parts = gta_map_parts(k)
                prev = load_json(drafts / did / "draft.json", {})
                meta = {"id": did, "game": gk, "name": prev.get("name") or f"{GAMES[gk][2]}: ModLab map",
                        "version": prev.get("version") or "1.0.0",
                        "description": prev.get("description") or
                        "Satellite-style map and radar for the Definitive Edition, made with ModLab.",
                        "license": prev.get("license") or "Own work; see sources for the parts that are not.",
                        "sources": gta_map_sources(parts["style"]), "contains_game_assets": True,
                        "origin": {"source": "gta_map", "game": k, "style": parts["style"], "at": time.time()},
                        "install": [{"file": f"mod/{parts['pak_name']}", "target": f"gta:{k}:mods",
                                     "name": parts["pak_name"]}] if parts["pak"] else [],
                        "published": prev.get("published") or []}
                d = new_draft(meta, did)
                if parts["pak"]:
                    shutil.move(str(parts["pak"]), d / "mod" / parts["pak_name"])
                for n, img in parts["textures"]:
                    save_png(img, d / "sources" / f"{n}.png")
                for name, data in screenshots_from(parts["textures"][0][1], parts["before"]):
                    (d / "screenshots" / name).write_bytes(data)
            v = draft_view(d)
            if not parts["pak"]:
                v["warning"] = "kaart-mod niet geïnstalleerd: de pak ontbreekt nog in het concept"
            return v
        did, game = str(body.get("id") or ""), str(body.get("game") or "")
        if not ID_RE.fullmatch(did):
            raise HTTPException(400, "id: kleine letters, cijfers en '-', 2 tot 60 tekens")
        if game not in GAMES:
            raise HTTPException(400, "manifest: onbekende game")
        refuse_existing(did, body)
        d = new_draft({"id": did, "game": game, "name": str(body.get("name") or did), "version": "1.0.0",
                       "description": "", "license": "", "sources": [], "contains_game_assets": False,
                       "install": [], "published": []})
        return draft_view(d)

    @app.get("/api/catalog/drafts/{did}")
    def get_draft(did: str):
        return draft_view(ddir(did))

    @app.post("/api/catalog/drafts/{did}/meta")
    def set_meta(did: str, body: dict):
        d = ddir(did)
        m = load_json(d / "draft.json", {})
        for k in ("name", "description", "license"):
            if k in body:
                m[k] = str(body[k] or "")[:4000 if k == "description" else 300]
        if "version" in body:
            if not VER_RE.fullmatch(str(body["version"])):
                raise HTTPException(400, "versie: gebruik de vorm x.y.z")
            m["version"] = str(body["version"])
        if "contains_game_assets" in body:
            m["contains_game_assets"] = bool(body["contains_game_assets"])
        if "sources" in body:
            if not isinstance(body["sources"], list):
                raise HTTPException(400, "bronnen: lijst")
            m["sources"] = [{k: str(s.get(k) or "")[:300] for k in ("name", "license", "url")}
                            for s in body["sources"][:20] if isinstance(s, dict) and s.get("name")]
        if "install" in body:
            inst = []
            names = {x["path"].lower() for x in files_of(d)}
            for x in body["install"] or []:
                fp, tg, nm = str(x.get("file") or ""), str(x.get("target") or ""), str(x.get("name") or "")
                if fp.lower() not in names or not fp.startswith("mod/"):
                    raise HTTPException(400, "manifest: installatie verwijst naar een onbekend bestand")
                if not re.fullmatch(r"gta:(sa|vc|gta3):mods", tg):
                    raise HTTPException(400, "doel wordt niet ondersteund door deze ModLab-versie")
                if not NAME_RE.fullmatch(nm) or not nm.lower().endswith(".pak"):
                    raise HTTPException(400, "manifest: ongeldige bestandsnaam voor de game")
                inst.append({"file": fp, "target": tg, "name": nm})
            m["install"] = inst
        save_json(d / "draft.json", m)
        return draft_view(d)

    @app.post("/api/catalog/drafts/{did}/files")
    def upload_file(did: str, role: str = Form(...), file: UploadFile = File(...)):
        d = ddir(did)
        if role not in ROLES:
            raise HTTPException(400, "soort: mod, source of screenshot")
        name = Path(file.filename or "").name
        if not NAME_RE.fullmatch(name):
            raise HTTPException(400, "ongeldige bestandsnaam")
        if role != "mod" and not name.lower().endswith(IMG_EXT):
            raise HTTPException(400, "bron en screenshot: png, jpg of webp")
        dst = d / ROLES[role] / name
        part = dst.with_name(dst.name + ".part")
        n = 0
        with open(part, "wb") as out:
            while True:
                b = file.file.read(1 << 20)
                if not b:
                    break
                n += len(b)
                if n > MAX_UPLOAD:
                    out.close()
                    part.unlink(missing_ok=True)
                    raise HTTPException(413, "bestand te groot")
                out.write(b)
        part.replace(dst)
        m = load_json(d / "draft.json", {})
        if role == "mod" and not m.get("install") and name.lower().endswith(".pak") and m["game"].startswith("gta"):
            m["install"] = [{"file": f"mod/{name}", "target": f"gta:{GAMES[m['game']][1]}:mods", "name": name}]
            save_json(d / "draft.json", m)
        return draft_view(d)

    @app.post("/api/catalog/drafts/{did}/files/delete")
    def delete_file(did: str, body: dict):
        d = ddir(did)
        rel = clean_rel(body.get("path"))
        (d / rel).unlink(missing_ok=True)
        m = load_json(d / "draft.json", {})
        m["install"] = [x for x in m.get("install") or [] if x["file"].lower() != rel.lower()]
        save_json(d / "draft.json", m)
        return draft_view(d)

    @app.get("/api/catalog/drafts/{did}/file")
    def draft_file(did: str, path: str):
        d = ddir(did)
        p = d / clean_rel(path)
        if not p.is_file():
            raise HTTPException(404, "bestand niet gevonden")
        mt = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
        return FileResponse(p, media_type=mt.get(p.suffix.lower(), "application/octet-stream"),
                            headers={"Cache-Control": "no-store"})

    @app.post("/api/catalog/drafts/{did}/delete")
    def delete_draft(did: str):
        d = ddir(did)
        shutil.rmtree(d)
        return {"deleted": did}

    def manifest_of(d):
        """Manifest voor de bundel (zonder sha256 van de zip zelf)."""
        m = load_json(d / "draft.json", {})
        files = []
        for x in files_of(d):
            files.append({**x, "sha256": sha256_file(d / x["path"])})
        man = {"schema": SCHEMA, "id": m["id"], "name": m.get("name") or m["id"], "game": m["game"],
               "version": m["version"], "description": m.get("description") or "", "license": m.get("license") or "",
               "sources": m.get("sources") or [], "contains_game_assets": bool(m.get("contains_game_assets")),
               "install": m.get("install") or [], "files": files,
               "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "modlab_version": (C.version() if callable(getattr(C, "version", None)) else None)}
        if (m.get("origin") or {}).get("style"):
            man["style"] = m["origin"]["style"]
        return man

    def problems(d, man):
        out = []
        if not any(x["role"] == "mod" for x in man["files"]):
            out.append("geen modbestand: voeg de pak of de modbestanden toe")
        if not any(x["role"] == "screenshot" for x in man["files"]):
            out.append("geen screenshots")
        if not man["install"]:
            out.append(NOT_AUTO)
        if not man["license"].strip():
            out.append("licentie ontbreekt")
        return out

    def build_bundle(d, man):
        """Schrijft <id>-<versie>.zip in d/build en geeft (pad, manifest met bundel-sha256)."""
        b = d / "build"
        shutil.rmtree(b, ignore_errors=True)
        b.mkdir()
        z = b / bundle_name(man["id"], man["version"])
        readme = (f"{man['name']} {man['version']}\n\n{man['description']}\n\n"
                  "Install with ModLab (Mod catalog) or see the release page. sha256 of every file is in "
                  "manifest.json.\n")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
            zf.writestr("manifest.json", json.dumps(man, indent=1), zipfile.ZIP_DEFLATED)
            zf.writestr("README.txt", readme, zipfile.ZIP_DEFLATED)
            for x in man["files"]:
                zf.write(d / x["path"], x["path"])
        full = {**man, "bundle": {"name": z.name, "size": z.stat().st_size, "sha256": sha256_file(z)}}
        datafiles.write_text(b / "manifest.json", json.dumps(full, indent=1))
        return z, full

    @app.get("/api/catalog/drafts/{did}/check")
    def check_draft(did: str):
        d = ddir(did)
        man = manifest_of(d)
        tag = tag_of(man["id"], man["version"])
        return {"manifest": man, "problems": problems(d, man), "tag": tag, "repo": repo(),
                "auth": creds()[0], "body": release_body(man, repo())}

    @app.get("/api/catalog/drafts/{did}/bundle.zip")
    def bundle_zip(did: str):
        """De releasebundel om zelf te uploaden (Releases > Draft a new release): zet de zip, manifest.json (uit de
        zip-map build/) en de screenshots als assets. ModLab maakt ze bij 'Publiceren' automatisch."""
        d = ddir(did)
        with lock:
            z, full = build_bundle(d, manifest_of(d))
            pack = d / "build" / f"{full['id']}-{full['version']}-release.zip"
            with zipfile.ZipFile(pack, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
                zf.write(z, z.name)
                zf.writestr("manifest.json", json.dumps(full, indent=1), zipfile.ZIP_DEFLATED)
                for x in full["files"]:
                    if x["role"] == "screenshot":
                        zf.write(d / x["path"], shot_asset(x["path"]))
                zf.writestr("release-notes.md", release_body(full, repo()), zipfile.ZIP_DEFLATED)
        return FileResponse(pack, media_type="application/zip", filename=pack.name)

    def run_publish(did, d, man):
        try:
            gh = github()
            tag = tag_of(man["id"], man["version"])
            job.update(current="bundel maken")
            z, full = build_bundle(d, man)
            assets = [(z.name, z, "application/zip"), ("manifest.json", d / "build" / "manifest.json", "application/json")]
            for x in full["files"]:
                if x["role"] == "screenshot":
                    assets.append((shot_asset(x["path"]), d / x["path"],
                                   "image/png" if x["path"].lower().endswith(".png") else "image/jpeg"))
            res = gh.publish(tag, f"{full['name']} {full['version']}", release_body(full, gh.repo), assets,
                             lambda n, t, name: job.update(done=n, total=t, current=f"uploaden: {name}"))
            m = load_json(d / "draft.json", {})
            m.setdefault("published", []).append({"version": full["version"], "tag": tag, "url": res["url"],
                                                  "repo": gh.repo, "at": time.time(),
                                                  "sha256": full["bundle"]["sha256"]})
            save_json(d / "draft.json", m)
            cache.clear()
            job.update(state="klaar", result=res)
        except HTTPException as e:
            job.update(state="fout", error=str(e.detail))
        except Exception as e:  # noqa: BLE001
            job.update(state="fout", error=f"{type(e).__name__}: {str(e)[:200]}")
        finally:
            job["running"] = False
            job["finished"] = time.time()

    @app.post("/api/catalog/drafts/{did}/publish")
    def publish(did: str, body: dict):
        """dry_run (standaard true) = wat er komt. Echt publiceren vraagt rights=true: je bevestigt dat je alles mag
        delen (eigen werk, licenties van de bronnen, game-bestanden)."""
        d = ddir(did)
        man = manifest_of(d)
        probs = problems(d, man)
        tag = tag_of(man["id"], man["version"])
        plan = {"tag": tag, "repo": repo(), "auth": creds()[0], "problems": probs,
                "assets": [bundle_name(man["id"], man["version"]), "manifest.json"] +
                          [shot_asset(x["path"]) for x in man["files"] if x["role"] == "screenshot"]}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if not body.get("rights"):
            raise HTTPException(400, "bevestig eerst dat je alles in deze mod mag delen")
        if [p for p in probs if p != NOT_AUTO]:
            raise HTTPException(409, probs[0])
        gh = github()
        if gh.release_exists(tag):
            raise HTTPException(409, "deze versie staat al op GitHub: verhoog het versienummer")
        with lock:
            if job.get("running"):
                raise HTTPException(409, "er loopt al een publicatie")
            job.clear()
            job.update(running=True, state="bezig", draft=did, started=time.time(), done=0, total=0)
        threading.Thread(target=run_publish, args=(did, d, man), daemon=True).start()
        return {"dry_run": False, "started": True, **plan}

    @app.get("/api/catalog/job")
    def job_status():
        return dict(job)

    # ------------------------------------------------------------ bundel voor AI-chat
    def ai_zip(texes, shots, man, game_name, lng):
        name, img = texes[0]
        small = img.copy()
        small.thumbnail((AI_SMALL, AI_SMALL))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
            for n, im in texes:
                b = io.BytesIO()
                im.save(b, "PNG", compress_level=3)
                zf.writestr(f"map/{n}.png", b.getvalue())
            b = io.BytesIO()
            small.save(b, "PNG", compress_level=3)
            zf.writestr(f"map/{name}-{AI_SMALL}.png", b.getvalue())
            for n, data in shots:
                zf.writestr(f"screenshots/{n}", data)
            zf.writestr("manifest.json", json.dumps(man, indent=1), zipfile.ZIP_DEFLATED)
            has_before = any(n.startswith("00-before") for n, _ in shots)
            extra = {"nl": " en de kaart van vóór de mod (00-before)", "en": " and the map before the mod (00-before)"}
            task = AI_TASK[lng].format(game=game_name, tex=name, small=AI_SMALL, w=img.width, h=img.height,
                                       before=extra[lng] if has_before else "")
            zf.writestr("OPDRACHT.md" if lng == "nl" else "TASK.md", task, zipfile.ZIP_DEFLATED)
        return buf.getvalue()

    @app.get("/api/catalog/ai/gta_map/{k}.zip")
    def ai_gta_map(k: str, request: Request):
        if k not in GTA_GAME:
            raise HTTPException(400, "game: sa, vc of gta3")
        parts = gta_map_parts(k)
        if parts["pak"]:
            parts["pak"].unlink(missing_ok=True)
        gk = GTA_GAME[k]
        man = {"schema": SCHEMA, "id": f"{gk}-modlab-map", "game": gk, "name": f"{GAMES[gk][2]}: ModLab map",
               "textures": [{"name": n, "width": i.width, "height": i.height} for n, i in parts["textures"]],
               "style": parts["style"], "sources": gta_map_sources(parts["style"]),
               "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        data = ai_zip(parts["textures"], screenshots_from(parts["textures"][0][1], parts["before"]), man,
                      GAMES[gk][2], lang(request))
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{gk}-map-ai-chat.zip"'})

    @app.get("/api/catalog/drafts/{did}/ai.zip")
    def ai_draft(did: str, request: Request):
        from PIL import Image
        d = ddir(did)
        man = manifest_of(d)
        texes = []
        for x in man["files"]:
            if x["role"] == "source" and x["path"].lower().endswith(".png"):
                im = Image.open(d / x["path"])
                im.load()
                texes.append((Path(x["path"]).stem, im))
        if not texes:
            raise HTTPException(409, "geen bron-PNG in dit concept")
        texes.sort(key=lambda t: -(t[1].width * t[1].height))
        shots = [(Path(x["path"]).name, (d / x["path"]).read_bytes()) for x in man["files"] if x["role"] == "screenshot"]
        data = ai_zip(texes, shots, man, GAMES[man["game"]][2], lang(request))
        return Response(data, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{did}-ai-chat.zip"'})

    # ------------------------------------------------------------ catalogus
    def http():
        import requests
        return getattr(C, "catalog_http", None) or requests.Session()

    def fetch_index(force=False):
        """Mods uit de repo: index.json (gemaakt door de workflow in de mods-repo), anders de Releases-API."""
        r_ = repo()
        hit = cache.get(r_)
        if hit and not force and time.time() - hit["at"] < CACHE_S:
            return hit["data"]
        bad = failed.get(r_)
        if bad and not force and time.time() - bad["at"] < FAIL_S:
            raise HTTPException(502, bad["detail"])
        try:
            data = download_index(r_)
        except HTTPException as e:
            failed[r_] = {"at": time.time(), "detail": e.detail}
            raise
        failed.pop(r_, None)
        cache[r_] = {"at": time.time(), "data": data}
        save_json(root / "index-cache.json", data)
        return data

    def download_index(r_):
        s = http()
        hdr = {"User-Agent": "ModLab", "Accept": "application/vnd.github+json"}
        data, err = None, None
        try:
            r = s.get(f"https://raw.githubusercontent.com/{r_}/main/index.json", headers=hdr, timeout=20)
            if r.status_code == 200:
                data = r.json()
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}"
        if not isinstance(data, dict) or not isinstance(data.get("mods"), list):
            try:
                r = s.get(f"{API}/repos/{r_}/releases?per_page=100", headers=hdr, timeout=20)
                if r.status_code != 200:
                    raise HTTPException(502, f"GitHub {r.status_code}: catalogus niet bereikbaar ({r_})")
                data = index_from_releases(r_, r.json())
            except HTTPException:
                raise
            except Exception as e:  # noqa: BLE001
                raise HTTPException(502, f"catalogus niet bereikbaar: {type(e).__name__}") from None
        return {"repo": r_, "mods": [x for x in data["mods"] if isinstance(x, dict) and ID_RE.fullmatch(str(x.get("id")))]}

    @app.get("/api/catalog/list")
    def catalog_list(refresh: int = 0):
        inst = load_json(root / "installed.json", {})
        try:
            data, err = fetch_index(bool(refresh)), None
        except HTTPException as e:
            data, err = load_json(root / "index-cache.json", {"repo": repo(), "mods": []}), str(e.detail)
        mods = []
        for x in data.get("mods", []):
            i = inst.get(x["id"])
            mods.append({**x, "installed": i and {"version": i["version"], "at": i["at"]},
                         "update": bool(i and x.get("version") and i["version"] != x.get("version"))})
        local = [{"id": k, **v} for k, v in inst.items() if k not in {x["id"] for x in mods}]
        return {"repo": data.get("repo"), "mods": mods, "installed_only": local, "error": err}

    def version_entry(mid, version=None):
        data = fetch_index()
        mod = next((x for x in data["mods"] if x["id"] == mid), None)
        if not mod:
            raise HTTPException(404, "mod niet in de catalogus")
        vs = mod.get("versions") or [mod]
        v = next((x for x in vs if x.get("version") == (version or mod.get("version"))), None)
        if not v:
            raise HTTPException(404, "die versie staat niet in de catalogus")
        return mod, v

    def safe_url(url, r_):
        pre = f"https://github.com/{r_}/releases/download/"
        if not isinstance(url, str) or not url.startswith(pre) or ".." in url:
            raise HTTPException(400, "download-adres hoort niet bij de catalogus-repo")
        return url

    def download(url, dst, limit, expect_sha=None):
        h = hashlib.sha256()
        n = 0
        with http().get(url, stream=True, timeout=60, headers={"User-Agent": "ModLab"}) as r:
            if r.status_code != 200:
                raise HTTPException(502, f"download mislukt: GitHub {r.status_code}")
            with open(dst, "wb") as out:
                for b in r.iter_content(1 << 20):
                    n += len(b)
                    if n > limit:
                        raise HTTPException(413, "download te groot")
                    h.update(b)
                    out.write(b)
        if expect_sha and h.hexdigest() != expect_sha:
            dst.unlink(missing_ok=True)
            raise HTTPException(409, "sha256 klopt niet: download beschadigd of aangepast, niet geïnstalleerd")
        return h.hexdigest()

    def clean_downloads(max_age=0):
        """Bundels zijn tot 4 GB en na het installeren niet meer nodig (de back-up staat op de game-pc)."""
        for p in (root / "downloads").glob("*"):
            try:
                if p.is_file() and time.time() - p.stat().st_mtime >= max_age:
                    p.unlink()
            except OSError:
                pass

    clean_downloads(24 * 3600)      # wat een mislukte of afgebroken installatie liet staan

    def fetch_bundle(mid, version=None):
        """Manifest + gecontroleerde bundel (lokaal pad). Elke sha256 wordt gecontroleerd."""
        r_ = repo()
        mod, v = version_entry(mid, version)
        dl = root / "downloads"
        dl.mkdir(parents=True, exist_ok=True)
        mp = dl / f"{mid}-{v['version']}.manifest.json"
        download(safe_url(v.get("manifest_url"), r_), mp, MAX_MANIFEST)
        man = check_manifest(load_json(mp, None))
        if man["id"] != mid or man["version"] != v["version"]:
            raise HTTPException(409, "manifest hoort niet bij deze mod of versie")
        b = man.get("bundle") or {}
        if b.get("name") != bundle_name(mid, man["version"]) or not re.fullmatch(r"[0-9a-f]{64}", str(b.get("sha256"))):
            raise HTTPException(409, "manifest zonder geldige bundel-sha256")
        zp = dl / b["name"]
        if not (zp.is_file() and sha256_file(zp) == b["sha256"]):
            download(safe_url(f"https://github.com/{r_}/releases/download/{tag_of(mid, man['version'])}/{b['name']}", r_),
                     zp, MAX_BUNDLE, b["sha256"])
        with zipfile.ZipFile(zp) as zf:
            names = {i.filename: i for i in zf.infolist()}
            for x in man["files"]:
                if x["path"] not in names:
                    raise HTTPException(409, f"bestand ontbreekt in de bundel: {x['path']}")
                h = hashlib.sha256()
                with zf.open(x["path"]) as f:
                    for c in iter(lambda: f.read(1 << 20), b""):
                        h.update(c)
                if h.hexdigest() != x["sha256"]:
                    raise HTTPException(409, f"sha256 klopt niet: {x['path']}: niet geïnstalleerd")
        return man, zp

    def target_of(t):
        """(game-sleutel, relatieve ~mods-map, fs, game) voor een doel als gta:sa:mods."""
        m = re.fullmatch(r"gta:(sa|vc|gta3):mods", str(t or ""))
        if not m:
            raise HTTPException(400, "doel wordt niet ondersteund door deze ModLab-versie")
        from plugins import gta_trilogy as T
        a = gta_api()
        f = a.fs()
        g = a.game(m.group(1), f)
        mods = g.get("mods") or G.join(g["path"], T.MODS)
        rt = a.root(f)
        return a, f, g, mods, mods[len(rt):].lstrip("/")

    @app.post("/api/catalog/install")
    def install(body: dict):
        """{id, version?, dry_run=true}. Eerst back-up van wat er staat (ook 'bestond niet'), dan schrijven."""
        mid = str(body.get("id") or "")
        if not ID_RE.fullmatch(mid):
            raise HTTPException(400, "ongeldig mod-id")
        mod, v = version_entry(mid, body.get("version"))
        plan = {"id": mid, "version": v["version"], "name": mod.get("name"), "game": mod.get("game")}
        if body.get("dry_run", True):
            man, _ = fetch_bundle(mid, v["version"]) if body.get("verify") else (None, None)
            return {"dry_run": True, **plan, "verified": bool(man)}
        man, zp = fetch_bundle(mid, v["version"])
        if not man.get("install"):
            raise HTTPException(409, "deze mod heeft geen installatieregel: download hem en installeer met de hand")
        inst = load_json(root / "installed.json", {})
        if mid in inst:
            raise HTTPException(409, "al geïnstalleerd: verwijder eerst de huidige versie")
        done = []
        with lock:
            for x in man["install"]:
                a, f, g, mods, rel = target_of(x["target"])
                a.refuse_if_running(f, g)
            groups = {}
            for x in man["install"]:
                groups.setdefault(x["target"], []).append(x)
            for tg, xs in groups.items():
                a, f, g, mods, rel = target_of(tg)
                rels = [G.join(rel, x["name"]) for x in xs] + [G.join(rel, x["name"] + ".off") for x in xs]
                man_b = a.backup(rels, f"{g['name']}: {man['name']} {man['version']} installeren (catalogus)")
                written = []
                with zipfile.ZipFile(zp) as zf:
                    for x in xs:
                        sha = next(y["sha256"] for y in man["files"] if y["path"] == x["file"])
                        with zf.open(x["file"]) as src, G.open_write(f, G.join(mods, x["name"])) as dst:
                            shutil.copyfileobj(src, dst, 1 << 20)
                        off = f.find(G.join(mods, x["name"] + ".off"))
                        if off:
                            f.remove(off)
                        written.append({"name": x["name"], "sha256": sha})
                done.append({"target": tg, "backup": man_b["id"], "files": written})
            inst[mid] = {"version": man["version"], "name": man["name"], "game": man["game"], "at": time.time(),
                         "targets": done}
            save_json(root / "installed.json", inst)
        clean_downloads()
        return {"dry_run": False, **plan, "targets": done}

    @app.post("/api/catalog/uninstall")
    def uninstall(body: dict):
        """{id, dry_run=true, force=false, forget=false}: back-up van vóór de installatie terugzetten. Als een bestand intussen door
        iets anders is veranderd (bv. GTA Kaart opnieuw geïnstalleerd), alleen met force. Is de back-up weg: 410; met forget=true vergeet ModLab de installatie en laat hij de bestanden
        staan, zodat opnieuw installeren weer kan."""
        mid = str(body.get("id") or "")
        inst = load_json(root / "installed.json", {})
        if mid not in inst:
            raise HTTPException(404, "mod is niet via de catalogus geïnstalleerd")
        rec = inst[mid]
        if body.get("forget"):
            with lock:
                inst = load_json(root / "installed.json", {})
                inst.pop(mid, None)
                save_json(root / "installed.json", inst)
            return {"dry_run": False, "id": mid, "forgotten": True}
        changed, restore = [], []
        for t in rec["targets"]:
            a, f, g, mods, rel = target_of(t["target"])
            for x in t["files"]:
                p = f.find(G.join(mods, x["name"]))
                if not p or G.sha256_of(f, p)[1] != x["sha256"]:
                    changed.append(x["name"])
            try:
                todo = a.restore(t["backup"], True)
            except HTTPException as e:
                if e.status_code != 404:
                    raise
                raise HTTPException(410, f"back-up {t['backup']} is weg: terugzetten kan niet meer")
            restore.append({"target": t["target"], "backup": t["backup"], "plan": todo})
        plan = {"id": mid, "version": rec["version"], "changed": changed, "restore": restore}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if changed and not body.get("force"):
            raise HTTPException(409, f"{changed[0]} is intussen veranderd: terugzetten overschrijft dat, alleen met force")
        with lock:
            for t in rec["targets"]:
                a, f, g, mods, rel = target_of(t["target"])
                a.refuse_if_running(f, g)
                a.restore(t["backup"], False)
            inst.pop(mid, None)
            save_json(root / "installed.json", inst)
        return {"dry_run": False, **plan}

    C.catalog = type("CatalogApi", (), {"gta_map_parts": staticmethod(gta_map_parts)})


def index_from_releases(repo, releases):
    """Catalogus uit de Releases-API (als index.json er (nog) niet is): per release met manifest.json één versie,
    per mod de nieuwste eerst. De workflow in de mods-repo maakt hetzelfde formaat, met beschrijving en previews."""
    mods = {}
    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        m = re.fullmatch(r"([a-z0-9][a-z0-9-]{1,59})-v(\d{1,4}\.\d{1,4}\.\d{1,4})", rel.get("tag_name") or "")
        if not m:
            continue
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])}
        if "manifest.json" not in assets:
            continue
        mid, ver = m.groups()
        v = {"version": ver, "tag": rel["tag_name"], "manifest_url": assets["manifest.json"],
             "bundle_url": assets.get(bundle_name(mid, ver)), "published": rel.get("published_at"),
             "screenshots": [u for n, u in sorted(assets.items()) if n.startswith("screenshot-")],
             "url": rel.get("html_url")}
        mods.setdefault(mid, []).append(v)
    out = []
    for mid, vs in mods.items():
        vs.sort(key=lambda v: tuple(int(p) for p in v["version"].split(".")), reverse=True)
        top = vs[0]
        out.append({"id": mid, "name": mid, "game": None, "description": "", **top, "versions": vs})
    return {"repo": repo, "mods": sorted(out, key=lambda x: x["id"])}
