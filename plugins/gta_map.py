"""Subplugin GTA Trilogy: kaart. De kaart en de radar een satellietlook geven (of je eigen kaartbeeld), als pak-mod.

Hoe de kaart in de Definitive Edition zit (anders dan in FH6):
  - Er is geen kaart-texture. De radar en de kaart in het pauzemenu zijn een camera die naar 3D-modellen van de kaart
    kijkt; de kleuren komen uit materialen. (Bron: de makers van de kaart-mods voor de Definitive Edition op
    GTAForums: "The radar is a camera just pointing at models of the map and uses materials".) Een afbeelding als
    kaart kan dus alleen met een pak die die modellen en materialen vervangt door een vlak met een texture. Zulke paks
    bestaan (HD-map-mods) en zijn met de Unreal Editor gecookt.
  - ModLab kan zelf geen modellen of materialen cooken. Daarom werkt GTA Kaart met een DRAGER: een kaart-pak die je
    uploadt (zelf gemaakt, of een mod die je mag gebruiken), of die ModLab automatisch maakt uit de kaart- en
    radar-textures in de paks van de game zelf ('Drager uit de game maken', met Oodle via ue4pak). ModLab zoekt de textures erin, toont ze en vervangt
    alleen de pixels van de kaart-texture, op dezelfde grootte en in hetzelfde formaat (plugins/ue4tex.py). Modellen,
    materialen en de .uasset van de texture blijven byte voor byte zoals in de drager.

De nieuwe pixels komen uit satmap, dezelfde spelonafhankelijke module en luchtfoto-bibliotheek als de FH6-kaart:
vorm, wegen en kust van de kaart uit de drager (of van je eigen kaartbeeld), fijne structuur uit echte luchtfoto's.
'Eigen beeld' zet je eigen kaartbeeld er ongewijzigd in.

Installeren: een eigen pak (970-ModLab-Map_P.pak) in ~mods met alle bestanden van de drager en de nieuwe texture.
Andere paks in ~mods met dezelfde bestanden (de drager zelf, als die al geïnstalleerd was) zet ModLab uit (.off):
anders is niet zeker welke van de twee de game laadt. 'Verwijderen' zet ze weer aan. Altijd met back-up, geweigerd
als de game draait. Nog niet in de game getest: de eerste test moet bevestigen dat het zo werkt.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import shutil
import re
import threading
import time
from pathlib import Path

import numpy as np
from fastapi import File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

from plugins import fh6_gamefiles as G
from plugins import gta_map_gta3
from plugins import gta_map_vc as VC
from plugins import gta_ownmap as OWN
from plugins import gta_satmap as SM
from plugins import gta_trilogy as T
from plugins import satmap as S
from plugins import ue4pak
from plugins import ue4tex as X

ID = "gta_map"
NAME = "GTA Kaart"
SCRIPT = ""
OPS = []

PAK_NAME = "970-ModLab-Map_P.pak"
MAX_UPLOAD = 2 << 30
SHARP_MODEL = "4x-PBRify_UpscalerV4.pth"   # scherpe kaart: dit AI-model gaf de beste kaarten (als de worker het heeft)
SHARP_WAIT_MAX_S = 6 * 3600
SHARP_MAX_ZIP = 2 << 30                     # zip met de vlakken van een scherpe kaart                 # zo lang wachten als de AI-worker weg is
MAX_FILE = 1 << 30            # grootste bestand in de drager dat ModLab inleest
MAX_SIDE = 8192               # grootste kaart-texture (8192 x 8192)
MAX_FILES = 2000              # een kaart-pak heeft een handvol bestanden; dit houdt een verkeerde upload tegen
TILE, PAD = 1024, 32          # de kaart wordt in stukken gemaakt, met een rand die er weer af gaat (naadloos)
SMALL = 1024                  # overzichtsbeeld voor 'hele kaart'
CONTENT = {"GTA3": "gta3", "ViceCity": "vc", "SanAndreas": "sa"}
PKG_RE = re.compile(r"[A-Za-z0-9~][A-Za-z0-9._~ ()+-]{0,120}\.pak(\.off)?", re.I)
ROOT_RE = re.compile(r"^Gameface/Content/(GTA3|ViceCity|SanAndreas)/", re.I)
# kaart en radar in de paks van de game: alles met 'radar' of 'minimap' in het pad, en onder een interface-map alles
# met het woord Map (PauseMap, T_MapIcons, map_sa; niet 'Bitmap')
SCAN_RE = re.compile(r"(?i:radar|minimap)|/(?i:ui|hud|frontend|menus?|widgets?)/.*(?:Map|MAP|(?<![A-Za-z])map)")
SCAN_MAX = 400
KINDS = (("T_", "texture"), ("SM_", "model"), ("SK_", "model"), ("MI_", "materiaal"), ("M_", "materiaal"),
         ("MF_", "materiaal"), ("WBP_", "widget"), ("W_", "widget"), ("BP_", "blueprint"))
DEEP = np.array([0.06, 0.15, 0.24], np.float32)   # diep zeewater op satellietbeelden

# photo = fijne structuur uit echte luchtfoto's (satmap.render); grade = alleen de satellietkleuren (satmap.grade);
# lines = hoe sterk wegen en randen van de getekende kaart blijven; water = zee donkerder, zoals op satellietbeelden;
# variation = grote, zachte kleurverschillen in het land (een getekende GTA-kaart heeft egale vlakken, echt land niet)
PRESETS = {
    "satelliet-foto": {"photo": 1.0, "grade": 1.0, "lines": 1.0, "water": 0.6, "variation": 0.5, "saturation": 1.0,
                       "contrast": 1.0, "brightness": 1.0},
    "satelliet-kleur": {"photo": 0.0, "grade": 1.0, "lines": 1.0, "water": 0.6, "variation": 0.5, "saturation": 0.95,
                        "contrast": 1.05, "brightness": 1.0},
    "eigen-beeld": {"photo": 0.0, "grade": 0.0, "lines": 1.0, "water": 0.0, "variation": 0.0, "saturation": 1.0,
                    "contrast": 1.0, "brightness": 1.0},
}
# eigen satellietlook per game (plugins/gta_map_<game>.py): extra stijlen (PRESETS) en een eigen look()
GAME_STYLES = {"gta3": gta_map_gta3}
PRESETS.update(VC.PRESETS)    # Vice City: eigen Miami-look (gta_map_vc), alleen bij die game getoond ('for_game')
LIMITS = {"photo": (0, 2), "grade": (0, 1), "lines": (0, 2), "water": (0, 1), "variation": (0, 1),
          "saturation": (0, 2), "contrast": (0.5, 2), "brightness": (0.3, 1.7)}


def clamp(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return default if v != v else max(lo, min(hi, v))


def presets(k=None):
    """Stijlen voor game k: eerst die van de game zelf (GAME_STYLES, of PRESETS met 'for_game' == k), dan de
    algemene. Stijlen van een andere game worden niet getoond."""
    own = {n: p for n, p in PRESETS.items() if p.get("for_game") == k}
    common = {n: p for n, p in PRESETS.items() if not p.get("for_game")}
    return {**getattr(GAME_STYLES.get(k), "PRESETS", {}), **own, **common}


game_presets = presets  # naam die gta_map_vc en zijn test gebruiken


def style_opts(body, k=None, side=None):
    """Stijl uit het verzoek: preset + losse schuiven (die overschrijven de preset). Zonder preset: de eerste stijl
    van de game. side = grootste zijde van de kaart-texture (voor de schaal van een eigen look)."""
    body = body or {}
    ps = presets(k)
    name = str(body.get("preset") or next(iter(ps)))
    if name not in ps:
        raise HTTPException(400, "stijl: " + ", ".join(ps))
    o = dict(ps[name])
    for n, (lo, hi) in LIMITS.items():
        if body.get(n) is not None:
            o[n] = clamp(body.get(n), lo, hi, o[n])
    o["preset"] = name
    if name not in PRESETS:
        o["engine"] = k
    if side:
        o["side"] = int(side)
    return o


def map_scale(w, h):
    """Luchtfoto-pixels per kaartpixel voor satmap. Een heel getal, zodat de stukken exact op elkaar aansluiten;
    een kleine kaart-texture krijgt fijnere structuur."""
    return 2.0 if max(w, h) <= 2048 else 1.0


def _lattice(ix, iy, seed):
    """Vast willekeurig getal (-1..1) per roosterpunt (ix, iy): zelfde punt = zelfde getal, waar je ook begint."""
    n = ix.astype(np.uint32) * np.uint32(374761393) + iy.astype(np.uint32) * np.uint32(668265263) \
        + np.uint32(seed * 2246822519 & 0xFFFFFFFF)
    n = (n ^ (n >> np.uint32(13))) * np.uint32(1274126177)
    n = n ^ (n >> np.uint32(16))
    return (n & np.uint32(0xFFFF)).astype(np.float32) / 32767.5 - 1.0


def mottle(h, w, x0, y0, seed=1, zoom=1.0, cells=(384, 96)):
    """Zachte vlekken (-1..1, H,W) op globale kaartcoördinaten: grote en kleinere, vloeiend in elkaar over. Stukken
    die naast elkaar liggen sluiten aan omdat alles van de globale positie afhangt. zoom = kaartpixels per pixel van
    dit beeld (een verkleind overzicht toont zo dezelfde vlekken op dezelfde plek)."""
    out = np.zeros((h, w), np.float32)
    amp = 0.0
    for k, cell in enumerate(c / zoom for c in cells):
        gx = (x0 + np.arange(w, dtype=np.float64)) / cell
        gy = (y0 + np.arange(h, dtype=np.float64)) / cell
        ix, iy = np.floor(gx).astype(np.int64), np.floor(gy).astype(np.int64)
        fx, fy = (gx - ix).astype(np.float32), (gy - iy).astype(np.float32)
        sx, sy = (fx * fx * (3 - 2 * fx))[None, :], (fy * fy * (3 - 2 * fy))[:, None]
        a = _lattice(ix[None, :], iy[:, None], seed + 7 * k)
        b = _lattice(ix[None, :] + 1, iy[:, None], seed + 7 * k)
        c = _lattice(ix[None, :], iy[:, None] + 1, seed + 7 * k)
        d = _lattice(ix[None, :] + 1, iy[:, None] + 1, seed + 7 * k)
        wgt = 1.0 / (k + 1)
        out += wgt * ((a * (1 - sx) + b * sx) * (1 - sy) + (c * (1 - sx) + d * sx) * sy)
        amp += wgt
    return out / amp


def look(rgb, x0, y0, lib, o, scale=1.0, zoom=1.0):
    """Eén stuk kaart (uint8 H,W,3) op globale positie (x0, y0) in kaartpixels -> met de stijl (uint8 H,W,3).
    Alles hier is per pixel of op globale coördinaten: stukken die naast elkaar liggen sluiten aan.
    zoom > 1 = dit beeld is een verkleinde kaart (alleen voor het overzicht; zie mottle)."""
    from PIL import Image
    if o.get("engine") in GAME_STYLES:
        return GAME_STYLES[o["engine"]].look(rgb, x0, y0, lib, o, scale, zoom)
    if o.get("palette") == VC.PALETTE:
        return VC.look(rgb, x0, y0, lib, o, scale, zoom)
    styled = o["photo"] > 0 or o["grade"] > 0
    if o["photo"] > 0:
        if lib is None:
            raise HTTPException(503, "luchtfoto-bibliotheek niet beschikbaar")
        out = S.render(rgb, x0, y0, lib, scale=scale, line_strength=o["lines"], detail=o["photo"])
        out = out.astype(np.float32) / 255
    elif o["grade"] > 0:
        out = np.asarray(S.grade(Image.fromarray(rgb), o["grade"])).astype(np.float32) / 255
    else:
        out = rgb.astype(np.float32) / 255
    if styled and (o["water"] > 0 or o["variation"] > 0):
        sea = S.classify(rgb.astype(np.float32) / 255)["water"][..., None]
        if o["variation"] > 0:
            hh, ww = rgb.shape[:2]
            land = (1 - sea) * o["variation"]
            out = out * (1 + 0.11 * land * mottle(hh, ww, x0, y0, 1, zoom)[..., None])
            tint = mottle(hh, ww, x0, y0, 2, zoom)[..., None] * land      # hier wat droger en geler, daar wat groener
            out = out * (1 + tint * np.array([0.035, 0.0, -0.03], np.float32))
        if o["water"] > 0:
            lum = out.mean(-1, keepdims=True)
            out = out + (DEEP * (0.55 + 0.9 * lum) - out) * (sea * o["water"])
    if o["saturation"] != 1:
        lum = (out * np.array([0.299, 0.587, 0.114], np.float32)).sum(-1, keepdims=True)
        out = lum + (out - lum) * o["saturation"]
    if o["contrast"] != 1:
        out = (out - 0.5) * o["contrast"] + 0.5
    if o["brightness"] != 1:
        out = out * o["brightness"]
    return (out.clip(0, 1) * 255 + 0.5).astype(np.uint8)


def render_all(src, lib, o, scale=1.0, progress=None, out=None):
    """Hele kaart (uint8 H,W,3 of 4; mag een memmap zijn) -> uint8 (H,W,3), stuk voor stuk. Met out (H,W,>=3) komt
    het resultaat in de eerste drie kanalen daarvan (scheelt geheugen bij een grote kaart)."""
    h, w = src.shape[:2]
    o = VC.prepare(src, o)
    if out is None:
        out = np.empty((h, w, 3), np.uint8)
    cells = [(ty, tx) for ty in range(0, h, TILE) for tx in range(0, w, TILE)]
    for n, (ty, tx) in enumerate(cells):
        y0, x0 = max(0, ty - PAD), max(0, tx - PAD)
        y1, x1 = min(h, ty + TILE + PAD), min(w, tx + TILE + PAD)
        t = look(np.ascontiguousarray(src[y0:y1, x0:x1, :3]), x0, y0, lib, o, scale)
        th, tw = min(TILE, h - ty), min(TILE, w - tx)
        out[ty:ty + th, tx:tx + tw, :3] = t[ty - y0:ty - y0 + th, tx - x0:tx - x0 + tw]
        if progress:
            progress(n + 1, len(cells))
    return out


def crop_window(frac, size, win=TILE):
    """(begin, lengte) van een uitsnede van hooguit win pixels rond het punt frac (0..1) op een as van size pixels."""
    n = min(win, size)
    return int(round(min(max(frac * size - n / 2, 0), size - n))), n


def overview_opts(o):
    """Stijl voor het overzicht van de hele kaart: op die afstand is de fijne luchtfoto-structuur niet te zien (de
    kleine mips middelen hem uit), dus alleen de kleuren. Scheelt ook veel rekenwerk."""
    return {**o, "photo": 0.0, "grade": max(o["grade"], 1.0)} if o["photo"] > 0 else o


def fit_image(img, w, h):
    """Eigen kaartbeeld op de maat van de texture (zelfde verhouding vereist, anders liggen wegen en iconen scheef)."""
    from PIL import Image
    if abs(img.width * h - img.height * w) > 0.01 * img.height * w:
        raise HTTPException(400, f"kaartbeeld moet dezelfde verhouding hebben als de kaart-texture ({w}x{h}), "
                                 f"dit beeld is {img.width}x{img.height}")
    img = img.convert("RGBA")
    return img if img.size == (w, h) else img.resize((w, h), Image.LANCZOS)


def png_bytes(img, max_side=None):
    import io

    from PIL import Image
    if max_side and max(img.size) > max_side:
        f = max_side / max(img.size)
        img = img.resize((max(1, round(img.width * f)), max(1, round(img.height * f))), Image.LANCZOS)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def kind_of(path):
    name = path.rsplit("/", 1)[-1]
    for pre, kind in KINDS:
        if name.startswith(pre):
            return kind
    return "anders"


def read_carrier(f, size=None):
    """Wat zit er in een kaart-pak? -> {'files', 'paths', 'games', 'textures': [...], 'usable', 'reason'}.
    textures: elke .uexp die een gecookte Texture2D is, met formaat, afmetingen en of ModLab hem kan herschrijven."""
    p = ue4pak.Pak(f, size)
    ents = sorted(p.entries.values(), key=lambda e: e.offset)
    out = {"files": len(ents), "paths": [e.path for e in ents], "textures": [], "usable": True, "reason": ""}
    out["games"] = sorted({CONTENT[next(k for k in CONTENT if k.lower() == m.group(1).lower())]
                           for m in (ROOT_RE.match(e.path) for e in ents) if m})
    if len(ents) > MAX_FILES:
        return {**out, "usable": False, "reason": f"deze pak heeft {len(ents)} bestanden: dat is geen kaart-pak"}
    bad = {e for e in ents if e.encrypted or e.method.lower() not in ("", "zlib", "oodle")}
    big = {e for e in ents if e.usize > MAX_FILE}
    ood = sorted((e for e in ents if e.method.lower() == "oodle" and e not in bad and e not in big),
                 key=lambda e: e.offset)
    if ood and not bad:
        # Oodle: lukt het uitpakken (ue4pak met de Oodle-bibliotheek), dan is de pak gewoon bruikbaar
        try:
            p.read(ood[0].path, limit=MAX_FILE)
        except ue4pak.PakError as e:
            bad = set(ood)
            out["oodle_error"] = str(e)
    if bad:
        first = min(bad, key=lambda e: e.offset)
        if first.encrypted:
            out.update(usable=False, reason=f"{len(bad)} bestand(en) in deze pak zijn versleuteld: ModLab kan ze niet "
                                            f"lezen.")
        elif out.get("oodle_error"):
            out.update(usable=False, reason=f"{len(bad)} bestand(en) in deze pak zijn gecomprimeerd met Oodle en ModLab "
                                            f"kon ze niet uitpakken ({out['oodle_error']})")
        else:
            out.update(usable=False, reason=f"{len(bad)} bestand(en) in deze pak zijn gecomprimeerd met {first.method}: "
                                            f"ModLab kan ze niet lezen. Pak de mod opnieuw in zonder compressie of met "
                                            f"zlib.")
    elif big:
        out.update(usable=False, reason=f"{min(big, key=lambda e: e.offset).path} is te groot om in te lezen")
    by_low = {e.path.lower(): e for e in ents}
    for e in ents:
        if not e.path.lower().endswith(".uexp") or e in bad or e in big or e.usize < 80:
            continue
        try:
            uexp = p.read(e.path, limit=MAX_FILE)
        except ue4pak.PakError:
            continue
        if not X.looks_like_texture(uexp):
            continue
        bulk = by_low.get(e.path[:-5].lower() + ".ubulk")
        try:
            info = X.parse(uexp, bulk.usize if bulk else None)
        except X.TexError:
            continue
        t = {"path": e.path, "name": e.path.rsplit("/", 1)[-1][:-5], "ubulk": bulk.path if bulk else None,
             "format": info["format"], "width": info["width"], "height": info["height"], "mips": len(info["mips"]),
             "bytes": e.usize + (bulk.usize if bulk else 0), "writable": info["writable"], "reason": info["reason"]}
        if info["ubulk_bytes"] and (not bulk or bulk in bad or bulk in big):
            t.update(writable=False, reason="de grote mips staan in een .ubulk die niet (leesbaar) in de pak zit")
        elif t["writable"] and max(info["width"], info["height"]) > MAX_SIDE:
            t.update(writable=False, reason=f"texture is groter dan {MAX_SIDE} pixels per zijde")
        out["textures"].append(t)
    return out


NORMAL_RE = re.compile(r"(_n|_normal|_nrm|_norm)$", re.I)


def is_normal_map(t):
    """Normal map (reliëf, paars-blauw): nooit de kaart zelf, ook al is hij vaak de grootste texture in de pak."""
    stem = t["path"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return bool(NORMAL_RE.search(stem))


def pick_texture(textures):
    """De kaart is de grootste texture die ModLab kan herschrijven (normal maps tellen niet mee)."""
    ok = [t for t in textures if t["writable"]]
    best = [t for t in ok if not is_normal_map(t)] or ok
    return max(best, key=lambda t: t["width"] * t["height"])["path"] if best else None


def game_textures(pak, max_reads=SCAN_MAX):
    """Kaart- en radar-textures in een pak van de game zelf (bv. pakchunk0): -> (gevonden, fouten).
    gevonden = [{'stem', 'paths': [.uasset/.uexp/.ubulk], 'width', 'height', 'writable'}]; fouten = {reden: aantal}.
    Alleen pakketten waarvan het pad bij SCAN_RE past (radar, minimap, kaart onder een interface-map); eerst de
    pakketten die met T_ beginnen (textures), dan de rest. In de basis-pak zijn die bestanden meestal met Oodle
    gecomprimeerd: dat lukt alleen als ue4pak Oodle kan uitpakken (plugins/oodle.py)."""
    stems = {}
    for e in pak.entries.values():
        stem, _, ext = e.path.rpartition(".")
        if stem and SCAN_RE.search(stem):
            stems.setdefault(stem, {})[ext.lower()] = e
    order = sorted((s for s, x in stems.items() if "uexp" in x),
                   key=lambda s: (not s.rsplit("/", 1)[-1].startswith("T_"), s.lower()))
    found, errors = [], {}
    for stem in order[:max_reads]:
        x = stems[stem]
        if x["uexp"].usize < 80 or x["uexp"].usize > MAX_FILE:
            continue
        try:
            uexp = pak.read(x["uexp"].path, limit=MAX_FILE)
        except ue4pak.PakError as e:
            why = "oodle" if "oodle" in str(e).lower() else str(e)
            errors[why] = errors.get(why, 0) + 1
            continue
        if not X.looks_like_texture(uexp):
            continue
        try:
            info = X.parse(uexp, x["ubulk"].usize if "ubulk" in x else None)
        except X.TexError:
            continue
        found.append({"stem": stem, "paths": [x[k].path for k in ("uasset", "uexp", "ubulk") if k in x],
                      "width": info["width"], "height": info["height"], "writable": info["writable"]})
    return found, errors


def scan_index(entries):
    """Kaart- en radarbestanden uit een pak-index: per pakket (zonder extensie) soort, grootte en compressie."""
    groups = {}
    for e in entries:
        stem, _, ext = e.path.rpartition(".")
        if not SCAN_RE.search(stem):
            continue
        g = groups.setdefault(stem, {"path": stem, "kind": kind_of(stem), "size": 0, "ext": [], "method": ""})
        g["size"] += e.usize
        g["ext"].append(ext.lower())
        if e.method and e.method not in g["method"].split("+"):
            g["method"] = (g["method"] + "+" + e.method).strip("+")
    items = sorted(groups.values(), key=lambda g: g["path"].lower())
    kinds = {}
    for g in items:
        g["ext"] = sorted(g["ext"])
        kinds[g["kind"]] = kinds.get(g["kind"], 0) + 1
    return {"count": len(items), "kinds": kinds, "items": items[:SCAN_MAX], "truncated": len(items) > SCAN_MAX}


class _LocalFile:
    """Kleine adapter zodat G.copy een lokaal bestand als bron kan gebruiken."""

    def __init__(self, path):
        self.path = path

    def open(self, rel):
        return open(self.path, "rb")


def register(app, C):
    root = C.DATA / "gta" / "map"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    job = {"running": False}
    libs = {}
    OWN.TILE_ROOT = root / "sharp"
    sharp_job = {"running": False}

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def gdir(k):
        d = root / T.game_key(k)
        (d / "staged").mkdir(parents=True, exist_ok=True)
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

    def busy(k=None):
        if job.get("running") and (k is None or job.get("game") == k):
            raise HTTPException(409, "er loopt al een kaarttaak")

    # ------------------------------------------------------------------ drager
    def carrier(k, need=False):
        d = gdir(k)
        c = load_json(d / "carrier.json", None)
        if c and not (d / "carrier.pak").is_file():
            c = None
        if need and not c:
            raise HTTPException(409, "nog geen drager: upload eerst een kaart-pak")
        return c

    def selected(k, c=None, path=None):
        """Gekozen kaart-texture (of de texture met dit pad) uit de drager."""
        c = c or carrier(k, need=True)
        want = path or c.get("selected")
        t = next((x for x in c["textures"] if x["path"] == want), None)
        if not t:
            raise HTTPException(404 if path else 409, "texture niet gevonden in de drager")
        return t

    def tex_files(k, t, need_ubulk=True):
        """(.uexp, .ubulk of None) van een texture uit de drager."""
        with open(gdir(k) / "carrier.pak", "rb") as h:
            p = ue4pak.Pak(h)
            try:
                uexp = p.read(t["path"], limit=MAX_FILE)
                ubulk = p.read(t["ubulk"], limit=MAX_FILE) if (t.get("ubulk") and need_ubulk) else None
            except ue4pak.PakError as e:
                raise HTTPException(409, str(e))
        return uexp, ubulk

    def tex_info(uexp, ubulk_size=None):
        try:
            return X.parse(uexp, ubulk_size)
        except X.TexError as e:
            raise HTTPException(409, str(e))

    def sdir(k, path):
        """Map met de klaargezette bestanden van één texture (elke texture van de drager kan apart klaarstaan)."""
        return gdir(k) / "staged" / hashlib.sha1(path.lower().encode()).hexdigest()[:12]

    def forget(k, what=("staged", "source"), path=None):
        """path = alleen wat voor die texture klaarstaat wissen."""
        d = gdir(k)
        if "staged" in what:
            for n in ("tex.uexp", "tex.ubulk", "state.json"):     # vorige versies: één texture, los in staged/
                (d / "staged" / n).unlink(missing_ok=True)
            for x in ([sdir(k, path)] if path else [x for x in (d / "staged").iterdir() if x.is_dir()]):
                shutil.rmtree(x, ignore_errors=True)
        if "source" in what:
            for n in ("src.npy", "src.json", "src.part.npy"):
                (d / n).unlink(missing_ok=True)

    def set_carrier(k, tmp: Path, name):
        """Geüploade of gekopieerde pak controleren en als drager bewaren. tmp verdwijnt (hernoemd of gewist)."""
        d = gdir(k)
        try:
            with open(tmp, "rb") as h:
                info = read_carrier(h)
        except ue4pak.PakError as e:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, f"geen bruikbare pak: {e}")
        if not info["usable"]:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, info["reason"])
        if not info["textures"]:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, "in deze pak zit geen texture die ModLab kan lezen: dit is geen kaart-pak met een "
                                     "afbeelding (een data-mod zoals een weapon.dat-fix kan geen drager zijn); probeer "
                                     "'Drager uit de game maken'")
        if info["games"] and k not in info["games"]:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, f"deze pak is voor {', '.join(T.GAMES[x]['name'] for x in info['games'])}, "
                                     f"niet voor {T.GAMES[k]['name']}")
        with lock:
            forget(k)
            tmp.replace(d / "carrier.pak")
            c = {"name": name, "size": (d / "carrier.pak").stat().st_size, "at": time.time(), "files": info["files"],
                 "paths": info["paths"], "games": info["games"], "textures": info["textures"],
                 "selected": pick_texture(info["textures"])}
            save_json(d / "carrier.json", c)
        return c

    def carrier_view(c):
        return None if not c else {x: c[x] for x in ("name", "size", "at", "files", "games", "textures", "selected")}

    # ------------------------------------------------------------------ bron (de kaart waar de stijl op komt)
    def look_opts(body):
        """Satelliet-look voor een opname op de drager: water inkleuren (aan/uit)."""
        body = body or {}
        return {"water": body.get("water", True) not in (False, "0", "false", 0)}

    def source(k, t, image=None, fit="", look=None):
        """De kaart als array (uint8 H,W,4, memmap op schijf): de texture uit de drager, of je eigen kaartbeeld op
        dezelfde maat. Eén keer decoderen en bewaren, zodat voorbeelden snel zijn.
        fit = 'auto': het beeld (je satellietopname) zelf op de kaart van de drager leggen: ModLab zoekt waar wegen
        en kust samenvallen, dus verhouding en uitsnede hoeven niet te kloppen; waar de opname niet komt, blijft de
        drager staan."""
        from PIL import Image
        d = gdir(k)
        c = carrier(k, need=True)
        ip = Path(image) if image else None
        fit = "auto" if (ip and fit == "auto") else ""
        look = look_opts(look) if fit else None
        wp = ip.with_name("water.png") if ip else None
        key = {"texture": t["path"], "carrier": [c["size"], c["at"]],
               "image": [str(ip), ip.stat().st_size, ip.stat().st_mtime] if ip else None, "fit": fit, "look": look,
               "water": wp.stat().st_mtime if (look and look["water"] and wp.is_file()) else None}

        def cached():
            if load_json(d / "src.json", None) == key and (d / "src.npy").is_file():
                return np.load(d / "src.npy", mmap_mode="r")
            return None
        hit = cached()
        if hit is not None:
            return hit
        with lock:
            hit = cached()      # een ander verzoek (twee voorbeelden tegelijk) kan hem net gemaakt hebben
            if hit is not None:
                return hit
            if ip:
                Image.MAX_IMAGE_PIXELS = MAX_SIDE * MAX_SIDE * 4
                try:
                    img = Image.open(ip)
                    img.load()
                except Exception as e:
                    raise HTTPException(400, f"kaartbeeld niet te openen: {type(e).__name__}")
                if fit:
                    if is_normal_map(t):
                        raise HTTPException(409, "dit is een normal map (reliëf), geen kaartbeeld: kies de kaart- of "
                                                 "radartexture van de drager")
                    uexp, ubulk = tex_files(k, t)
                    try:
                        ref = X.decode(uexp, tex_info(uexp, len(ubulk) if ubulk else None), ubulk, 0)
                    except X.TexError as e:
                        raise HTTPException(409, str(e))
                    job["current"] = "opname op de kaart leggen"
                    f = SM.align(img.convert("RGB"), ref)
                    cover = SM.fit_cover(f, ref.size)
                    if not f["ok"] or cover < 0.25:
                        raise HTTPException(409, "de satellietopname valt niet op deze kaart-texture (geen zelfde wegen "
                                                 "en kust gevonden): kies de kaart- of radartexture van de drager")
                    raw = img
                    img = SM.place(raw, ref, f, margin=0.012)
                    extra = {}
                    if look["water"] and wp.is_file():
                        job["current"] = "water inkleuren"
                        wm = Image.open(wp).convert("L")
                        if wm.size != raw.size:
                            wm = wm.resize(raw.size, Image.BILINEAR)
                        mask = SM.place_gray(wm, ref.size, f, fill=0)
                        info = load_json(ip.with_name("result.json"), {}) or {}
                        m_src = info.get("m_per_px") or 6000.0 / max(raw.size)
                        m_tex = m_src * raw.width / f["w"]          # meter per pixel van de texture
                        styled = SM.style_water(img, mask, m_tex)
                        # ook in de rand van de drager niet: daar blijft de drager staan (place met margin)
                        img = SM.place(styled, img, {"x": 0, "y": 0, "w": img.width, "h": img.height}, feather=0,
                                       margin=0.012)
                        extra.update(water=True, m_per_px=round(m_tex, 2))
                    save_json(d / "fit.json", {**f, "cover": cover, "texture": t["path"], **extra})
                else:
                    img = fit_image(img, t["width"], t["height"])
            else:
                uexp, ubulk = tex_files(k, t)
                try:
                    img = X.decode(uexp, tex_info(uexp, len(ubulk) if ubulk else None), ubulk, 0)
                except X.TexError as e:
                    raise HTTPException(409, str(e))
            # eerst naast het oude bestand schrijven en dan vervangen: wie het oude nog open heeft, houdt zijn beeld
            part = d / "src.part.npy"
            arr = np.lib.format.open_memmap(part, mode="w+", dtype=np.uint8, shape=(img.height, img.width, 4))
            arr[:] = np.asarray(img.convert("RGBA"))
            arr.flush()
            del arr
            (d / "src.json").unlink(missing_ok=True)
            part.replace(d / "src.npy")
            save_json(d / "src.json", key)
        return np.load(d / "src.npy", mmap_mode="r")

    def image_path(body_or_str):
        v = body_or_str.get("image") if isinstance(body_or_str, dict) else body_or_str
        if not v:
            return None
        try:
            return C.safe_path(str(v))
        except Exception:
            raise HTTPException(400, "kaartbeeld niet gevonden")

    def satlib(o):
        """Bibliotheek met echte luchtfoto-stukjes (satmap), gedeeld met de FH6-kaart; alleen nodig voor 'foto'."""
        if o["photo"] <= 0:
            return None
        if libs.get("lib") is not None:
            return libs["lib"]
        lib = S.Library(C.DATA / "satmap" / "gsi")
        if not lib.ready():
            job["current"] = "luchtfoto-textuur ophalen (GSI Japan)"
        try:
            lib.ensure()
        except Exception as e:
            raise HTTPException(502, f"luchtfoto-textuur ophalen mislukt: {type(e).__name__}: {e}")
        libs["lib"] = lib       # geladen stukjes bewaren: elk voorbeeld opnieuw inladen kost tijd
        return lib

    def png_response(img, mx=None):
        return Response(png_bytes(img, mx), media_type="image/png", headers={"Cache-Control": "no-store"})

    # ------------------------------------------------------------------ game: mod in ~mods
    def mods_dir(g):
        return g.get("mods") or G.join(g["path"], T.MODS)

    def mod_files(f, g):
        """[(naam, grootte)] van alle paks (.pak en .pak.off) in ~mods."""
        if not g.get("mods"):
            return []
        return [(e.name, e.size) for e in f.listdir(g["mods"])
                if not e.is_dir and e.name.lower().endswith((".pak", ".pak.off"))]

    def mod_state(files):
        low = {n.lower(): n for n, _ in files}
        on, off = low.get(PAK_NAME.lower()), low.get((PAK_NAME + ".off").lower())
        return {"installed": bool(on or off), "enabled": bool(on), "file": on or off}

    def conflicts(f, g, files, paths):
        """Andere paks in ~mods die aan staan en dezelfde bestanden bevatten als de drager."""
        want = {p.lower() for p in paths}
        out = []
        for name, size in files:
            if not name.lower().endswith(".pak") or name.lower() == PAK_NAME.lower():
                continue
            try:
                with f.open(G.join(g["mods"], name)) as h:
                    shared = len(want & set(ue4pak.Pak(h, size).entries))
            except Exception:
                continue
            if shared:
                out.append({"file": name, "shared": shared, "size": size})
        return out

    def state(k):
        return load_json(gdir(k) / "state.json", {})

    def staged_all(k, c=None):
        """Alle klaargezette textures die nog bij de huidige drager horen (oudste eerst)."""
        c = c or carrier(k)
        if not c:
            return []
        out = []
        for p in (gdir(k) / "staged").glob("*/state.json"):
            st = load_json(p, None)
            if st and st.get("carrier") == [c["size"], c["at"]] and (p.parent / "tex.uexp").is_file():
                out.append(st)
        return sorted(out, key=lambda x: x.get("at") or 0)

    def staged(k, c=None, path=None):
        """Wat klaarstaat voor de gekozen texture (of die met dit pad)."""
        c = c or carrier(k)
        if not c:
            return None
        want = path or c.get("selected")
        return next((x for x in staged_all(k, c) if x["texture"] == want), None)

    # ------------------------------------------------------------------ status en drager-endpoints
    @app.get("/api/gta/map/{k}/status")
    def status(k: str):
        T.game_key(k)
        c = carrier(k)
        lib = S.Library(C.DATA / "satmap" / "gsi")
        out = {"key": k, "game": T.GAMES[k]["name"], "error": None, "running": None, "carrier": carrier_view(c),
               "staged": staged(k, c), "staged_all": staged_all(k, c), "mod": {"installed": False, "enabled": False, "file": None}, "mods": [],
               "presets": presets(k), "limits": LIMITS, "pak": PAK_NAME, "library_ready": lib.ready(),
               "attribution": S.ATTRIBUTION, "job": dict(job), "installed": state(k).get("installed"),
               "max_side": MAX_SIDE}
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            files = mod_files(f, g)
            out["running"] = a.running(f, g)
            out["mod"] = mod_state(files)
            out["mods"] = [{"name": n, "size": s, "enabled": n.lower().endswith(".pak")} for n, s in files
                           if n.lower() not in (PAK_NAME.lower(), PAK_NAME.lower() + ".off")]
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/map/{k}/carrier")
    async def carrier_upload(k: str, file: UploadFile = File(...)):
        """Kaart-pak uploaden als drager."""
        T.game_key(k)
        busy(k)
        name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not PKG_RE.fullmatch(name):
            raise HTTPException(400, "bestandsnaam moet op .pak eindigen")
        tmp = gdir(k) / "carrier.upload"
        n = 0
        with open(tmp, "wb") as out:
            while True:
                b = await file.read(1 << 20)
                if not b:
                    break
                n += len(b)
                if n > MAX_UPLOAD:
                    out.close()
                    tmp.unlink()
                    raise HTTPException(400, "pak is groter dan 2 GB")
                out.write(b)
        # de pak doorzoeken (alle textures lezen) buiten de event loop, zodat andere verzoeken doorlopen
        c = await asyncio.get_running_loop().run_in_executor(None, set_carrier, k, tmp, name)
        return carrier_view(c)

    @app.post("/api/gta/map/{k}/carrier/from-mod")
    def carrier_from_mod(k: str, body: dict):
        """Een pak die al in ~mods staat als drager gebruiken (wordt naar de server gekopieerd)."""
        T.game_key(k)
        busy(k)
        name = str(body.get("file") or "")
        if not PKG_RE.fullmatch(name):
            raise HTTPException(400, "ongeldige bestandsnaam")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        real = f.find(G.join(g["mods"], name)) if g.get("mods") else None
        if not real:
            raise HTTPException(404, "bestand niet gevonden in ~mods")
        if (f.size(real) or 0) > MAX_UPLOAD:
            raise HTTPException(400, "pak is groter dan 2 GB")
        tmp = gdir(k) / "carrier.upload"
        with f.open(real) as src, open(tmp, "wb") as out:
            while True:
                b = src.read(G.CHUNK)
                if not b:
                    break
                out.write(b)
        return carrier_view(set_carrier(k, tmp, name))

    def carrier_from_game_sync(k):
        """Drager automatisch maken uit de paks van de game zelf: alle kaart- en radar-textures (met hun .uasset en
        .ubulk) uit Content/Paks (niet ~mods) in een kleine, ongecomprimeerde pak. Zo is geen kaart-pak van iemand
        anders nodig. Welke texture de game echt op de kaart of de radar toont, moet de test in de game uitwijzen."""
        a = api()
        f = a.fs()
        g = a.game(k, f)
        pdir = f.find(G.join(g["path"], T.PAKS))
        paks = sorted(((e.name, e.size) for e in (f.listdir(pdir) if pdir else [])
                       if not e.is_dir and e.name.lower().endswith(".pak")), key=lambda x: x[0].lower())
        if not paks:
            raise HTTPException(404, "basis-pak niet gevonden")
        tmp = gdir(k) / "carrier.upload"
        handles, chosen, errors, total = [], {}, {}, 0
        try:
            for name, size in paks:
                h = f.open(G.join(pdir, name))
                handles.append(h)
                try:
                    p = ue4pak.Pak(h, size)
                except ue4pak.PakError as e:
                    errors[str(e)] = errors.get(str(e), 0) + 1
                    continue
                found, errs = game_textures(p)
                for why, n in errs.items():
                    errors[why] = errors.get(why, 0) + n
                for t in found:
                    for path in t["paths"]:
                        chosen[path] = (p, path)       # een latere pak (hoger nummer) wint, zoals in de game
            if not chosen:
                if "oodle" in errors:
                    raise HTTPException(409, f"de kaart- en radarbestanden in de basis-pak ({errors['oodle']}) zijn "
                                             f"met Oodle gecomprimeerd en ModLab kan Oodle hier niet uitpakken: upload "
                                             f"een kaart-pak als drager")
                raise HTTPException(409, "in de paks van de game staat geen kaart- of radar-texture die ModLab kan lezen: "
                                         "de kaart bestaat hier alleen uit modellen; upload een kaart-pak als drager")
            for p, path in chosen.values():
                total += p.info(path).usize
            if total > MAX_UPLOAD:
                raise HTTPException(400, "de kaart-textures uit de game zijn samen groter dan 2 GB")
            with open(tmp, "wb") as out:
                ue4pak.write_pak({path: (lambda q=p, r=path: q.read(r, limit=MAX_FILE))
                                  for path, (p, _) in chosen.items()}, out=out)
        except ue4pak.PakError as e:
            tmp.unlink(missing_ok=True)
            raise HTTPException(409, str(e))
        except HTTPException:
            tmp.unlink(missing_ok=True)
            raise
        finally:
            for h in handles:
                h.close()
        n = len({x.rpartition(".")[0] for x in chosen})
        return set_carrier(k, tmp, f"uit de game ({n} pakketten)")

    @app.post("/api/gta/map/{k}/carrier/from-game")
    async def carrier_from_game(k: str):
        T.game_key(k)
        busy(k)
        c = await asyncio.get_running_loop().run_in_executor(None, carrier_from_game_sync, k)
        return carrier_view(c)

    @app.post("/api/gta/map/{k}/carrier/select")
    def carrier_select(k: str, body: dict):
        T.game_key(k)
        busy(k)
        c = carrier(k, need=True)
        t = selected(k, c, str(body.get("path") or ""))
        if not t["writable"]:
            raise HTTPException(400, f"deze texture kan ModLab niet vervangen: {t['reason']}")
        with lock:
            c["selected"] = t["path"]
            save_json(gdir(k) / "carrier.json", c)
            forget(k, ("source",))
        return carrier_view(c)

    @app.post("/api/gta/map/{k}/carrier/delete")
    def carrier_delete(k: str):
        T.game_key(k)
        busy(k)
        with lock:
            forget(k)
            for n in ("carrier.pak", "carrier.json"):
                (gdir(k) / n).unlink(missing_ok=True)
        return {"deleted": True}

    # ------------------------------------------------------------------ voorbeelden
    @app.get("/api/gta/map/{k}/texture.png")
    def texture_png(k: str, path: str = "", max: int = 768):
        """Een texture uit de drager zoals hij nu is (zonder path: de gekozen kaart-texture)."""
        T.game_key(k)
        t = selected(k, None, path or None)
        mx = int(clamp(max, 16, 4096, 768))
        uexp, _ = tex_files(k, t, need_ubulk=False)
        info = tex_info(uexp)
        try:
            m = X.pick_mip(info, mx, have_ubulk=bool(t.get("ubulk")))
            ubulk = tex_files(k, t)[1] if info["mips"][m]["where"] == "ubulk" else None
            return png_response(X.decode(uexp, info, ubulk, m), mx)
        except X.TexError as e:
            raise HTTPException(409, str(e))

    @app.get("/api/gta/map/{k}/preview.png")
    def preview_png(k: str, view: str = "all", style: str = "", image: str = "", fit: str = "", water: str = "1",
                    max: int = 768):
        """Voorbeeld van de kaart. view = 'all' (hele kaart, verkleind) of 'x,y' (0..1: midden van een uitsnede van
        1024 px op ware grootte). style = JSON met de stijl; leeg = de bron zonder stijl."""
        from PIL import Image
        T.game_key(k)
        t = selected(k)
        src = source(k, t, image_path(image), fit, {"water": water})
        h, w = src.shape[:2]
        mx = int(clamp(max, 64, 2048, 768))
        o = None
        if style:
            try:
                o = style_opts(json.loads(style), k, w if w > h else h)  # max is hier de parameter
            except ValueError:
                raise HTTPException(400, "stijl is geen geldige JSON")
        if view == "all":
            small = Image.fromarray(np.ascontiguousarray(src[::_step(h, w), ::_step(h, w), :3]))
            small.thumbnail((SMALL, SMALL), Image.LANCZOS)
            rgb = np.asarray(small)
            if o:
                rgb = look(rgb, 0, 0, None, overview_opts(o), 1.0, zoom=w / small.width)
            return png_response(Image.fromarray(rgb), mx)
        m = re.fullmatch(r"(0(?:\.\d+)?|1(?:\.0+)?),(0(?:\.\d+)?|1(?:\.0+)?)", view)
        if not m:
            raise HTTPException(400, "view: all of x,y (elk 0 tot 1)")
        x0, cw = crop_window(float(m.group(1)), w)
        y0, ch = crop_window(float(m.group(2)), h)
        rgb = np.ascontiguousarray(src[y0:y0 + ch, x0:x0 + cw, :3])
        if o:
            rgb = look(rgb, x0, y0, satlib(o), VC.prepare(src, o), map_scale(w, h))
        return png_response(Image.fromarray(rgb), mx)

    def _step(h, w):
        return max(1, min(h, w) // (SMALL * 2))

    @app.get("/api/gta/map/{k}/staged.png")
    def staged_png(k: str, max: int = 768):
        """De klaargezette texture, gedecodeerd uit de bestanden die in de pak gaan (dus met de compressie erbij)."""
        T.game_key(k)
        st = staged(k)
        if not st:
            raise HTTPException(404, "nog niets klaargezet")
        d = sdir(k, st["texture"])
        mx = int(clamp(max, 16, 4096, 768))
        uexp = (d / "tex.uexp").read_bytes()
        info = tex_info(uexp)
        try:
            m = X.pick_mip(info, mx, have_ubulk=(d / "tex.ubulk").is_file())
            ubulk = (d / "tex.ubulk").read_bytes() if info["mips"][m]["where"] == "ubulk" else None
            return png_response(X.decode(uexp, info, ubulk, m), mx)
        except X.TexError as e:
            raise HTTPException(409, str(e))

    # ------------------------------------------------------------------ klaarzetten (achtergrondtaak)
    def run_stage(k, t, o, image, fit="", look=None):
        from PIL import Image
        try:
            d = gdir(k)
            c = carrier(k, need=True)
            job["current"] = "kaart inlezen"
            src = source(k, t, image, fit, look)
            h, w = src.shape[:2]
            lib = satlib(o)
            cells = len(range(0, h, TILE)) * len(range(0, w, TILE))
            job.update(total=cells + t["mips"], done=0, current="stijl toepassen")

            def step(n, _total):
                job["done"] = n
            rgba = np.empty((h, w, 4), np.uint8)
            rgba[..., 3] = src[..., 3]
            render_all(src, lib, o, map_scale(w, h), step, out=rgba)
            img = Image.fromarray(rgba)
            uexp, ubulk = tex_files(k, t)
            info = tex_info(uexp, len(ubulk) if ubulk else None)
            job["current"] = "texture coderen"
            try:
                nx, nb = X.replace(uexp, info, img, ubulk, lambda n, _t: job.update(done=cells + n))
            except X.TexError as e:
                raise HTTPException(409, str(e))
            with lock:
                forget(k, ("staged",), t["path"])
                sd = sdir(k, t["path"])
                sd.mkdir(parents=True, exist_ok=True)
                (sd / "tex.uexp").write_bytes(nx)
                if nb is not None:
                    (sd / "tex.ubulk").write_bytes(nb)
                save_json(sd / "state.json", {
                    "texture": t["path"], "ubulk": t.get("ubulk"), "carrier": [c["size"], c["at"]], "style": o,
                    "source": ("satmap" if fit else "image") if image else "carrier", "format": t["format"], "width": w, "height": h,
                    "bytes": len(nx) + (len(nb) if nb else 0), "at": time.time()})
            job.update(state="klaar", finished=time.time())
        except HTTPException as e:
            job.update(state="fout", error=str(e.detail))
        except Exception as e:  # noqa: BLE001
            job.update(state="fout", error=f"{type(e).__name__}: {e}")
        finally:
            job["running"] = False

    @app.post("/api/gta/map/{k}/stage")
    def stage(k: str, body: dict):
        """Maakt de nieuwe kaart-texture met de gekozen stijl (optioneel uit je eigen kaartbeeld: 'image' = pad van
        een upload). Er wordt nog niets naar de game geschreven."""
        T.game_key(k)
        t = selected(k)
        if not t["writable"]:
            raise HTTPException(400, f"deze texture kan ModLab niet vervangen: {t['reason']}")
        o = style_opts(body, k, max(t["width"], t["height"]))
        image = image_path(body)
        with lock:
            if job.get("running"):
                raise HTTPException(409, "er loopt al een kaarttaak")
            job.clear()
            job.update(running=True, state="bezig", game=k, started=time.time(), total=0, done=0)
        fit = "auto" if str(body.get("fit") or "") == "auto" else ""
        look = look_opts(body) if fit else None
        threading.Thread(target=run_stage, args=(k, t, o, image, fit, look), daemon=True).start()
        return {"started": True, "texture": t["path"], "width": t["width"], "height": t["height"]}

    @app.get("/api/gta/map/job")
    def job_status():
        return dict(job)

    # ------------------------------------------------------------------ installeren / aan-uit / verwijderen
    @app.post("/api/gta/map/{k}/install")
    def install(k: str, body: dict):
        """dry_run (standaard true) = het plan. disable_conflicts (standaard true): andere paks in ~mods met dezelfde
        bestanden uitzetten (.off)."""
        T.game_key(k)
        busy(k)
        c = carrier(k, need=True)
        sts = staged_all(k, c)
        if not sts:
            raise HTTPException(409, "nog niets klaargezet: eerst 'Klaarzetten'")
        st = staged(k, c) or sts[-1]
        d = gdir(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        files = mod_files(f, g)
        ms = mod_state(files)
        clash = conflicts(f, g, files, c["paths"])
        off = bool(body.get("disable_conflicts", True))
        low = {n.lower() for n, _ in files}
        blocked = [x["file"] for x in clash if off and (x["file"] + ".off").lower() in low]
        plan = {"pak": PAK_NAME, "files": c["files"], "bytes": c["size"], "texture": st["texture"],
                "textures": [x["texture"] for x in sts],
                "size": f"{st['width']}x{st['height']}", "format": st["format"], "conflicts": clash,
                "disable": [x["file"] for x in clash] if off else [], "mod": ms, "running": a.running(f, g)}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if blocked:
            raise HTTPException(409, f"{blocked[0]} kan niet uitgezet worden: {blocked[0]}.off bestaat al in ~mods")
        rt = a.root(f)
        mods = mods_dir(g)
        rel_mods = mods[len(rt):].lstrip("/")
        tmp = d / "build.pak"
        with lock:
            a.refuse_if_running(f, g)
            man = a.backup([G.join(rel_mods, PAK_NAME), G.join(rel_mods, PAK_NAME + ".off")],
                           f"{g['name']}: kaart installeren")
            try:
                with open(d / "carrier.pak", "rb") as h, open(tmp, "wb") as out:
                    p = ue4pak.Pak(h)
                    repl = {}
                    for x in sts:       # elke klaargezette texture (kaart én radar) gaat mee in dezelfde pak
                        sd = sdir(k, x["texture"])
                        repl[x["texture"].lower()] = sd / "tex.uexp"
                        if x.get("ubulk"):
                            repl[x["ubulk"].lower()] = sd / "tex.ubulk"
                    todo = {}
                    for path in c["paths"]:
                        e = p.info(path)
                        new = repl.get(path.lower())
                        if new is not None and new.stat().st_size != e.usize:
                            raise HTTPException(409, "de klaargezette texture hoort niet meer bij de drager: zet "
                                                     "opnieuw klaar")
                        todo[path] = (lambda q=new: q.read_bytes()) if new is not None else \
                            (lambda q=path: p.read(q, limit=MAX_FILE))
                    n = ue4pak.write_pak(todo, out=out)
                target = G.join(mods, PAK_NAME)
                G.copy(_LocalFile(tmp), "", f, target)
            except ue4pak.PakError as e:
                raise HTTPException(409, str(e))
            finally:
                tmp.unlink(missing_ok=True)
            if ms["file"] and ms["file"].lower().endswith(".off"):
                f.remove(G.join(mods, ms["file"]))
            disabled = []
            for name in plan["disable"]:
                f.rename(G.join(mods, name), G.join(mods, name + ".off"))
                disabled.append(name)
            s = state(k)
            prev = (s.get("installed") or {}).get("disabled", [])
            s["installed"] = {"at": time.time(), "texture": st["texture"], "textures": plan["textures"],
                              "style": st["style"], "backup": man["id"],
                              "carrier": c["name"], "bytes": n, "disabled": sorted(set(prev) | set(disabled))}
            save_json(d / "state.json", s)
        return {"dry_run": False, **plan, "backup": man["id"], "bytes": n, "disabled": disabled}

    # ------------------------------------------------------------------ satellietkaart van ModLab (eigen kaart-pak)
    @app.get("/api/gta/map/{k}/own")
    def own_status(k: str):
        """Kaart van ModLab voor deze game: is er een kaartbeeld, en staat hij al in de game."""
        T.game_key(k)
        inst = state(k).get("installed") or {}
        out = {"key": k, "available": OWN.available(k), "pak": PAK_NAME, "mod": None, "running": None, "error": None,
               "installed": inst.get("source") == "modlab", "installed_sharp": bool(inst.get("sharp")),
               "sharp": sharp_info(k) if OWN.available(k) else None}
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            out["mod"] = mod_state(mod_files(f, g))
            out["running"] = a.running(f, g)
        except HTTPException as e:
            out["error"] = e.detail
        return out

    # ------------------------------------------------------------------ scherpe kaart (AI, in vlakken)
    def sharp_info(k):
        st = OWN.sharp_state(k, OWN.TILE_ROOT)
        mine = sharp_job.get("game") == k
        st.update(running=bool(sharp_job.get("running") and mine), note=sharp_job.get("note", "") if mine else "",
                  error=sharp_job.get("error") if mine else None, model=SHARP_MODEL,
                  url=state(k).get("sharp_url", ""),
                  ready_made=(OWN.SHARP_ZIPS[k][2] if k in OWN.SHARP_ZIPS else 0))
        return st

    def sharp_upscale(img):
        """Een blok via de AI-worker (x4). Is de worker even weg (game gestart, buiten zijn uren), dan wachten en
        opnieuw proberen; None als de taak gestopt werd."""
        import io
        import requests
        from PIL import Image
        from plugins.ai_core import worker_headers
        buf = io.BytesIO()
        img.save(buf, "PNG")
        since = None
        while True:
            url = (C.ai.worker_url("gta") if getattr(C, "ai", None) else "").rstrip("/")
            err = "AI-worker is niet ingesteld"
            if url:
                try:
                    with C.ai.gpu_gate("textures", url=url, model=SHARP_MODEL):
                        r = requests.post(url + "/upscale", files={"image": ("in.png", buf.getvalue(), "image/png")},
                                          data={"scale": str(OWN.AI_SCALE)}, timeout=900, headers=worker_headers(url))
                    if r.status_code == 200:
                        sharp_job["note"] = ""
                        return Image.open(io.BytesIO(r.content)).convert("RGB")
                    err = f"AI-worker gaf {r.status_code}: {r.text[:160]}"
                    if r.status_code not in (502, 503, 504):
                        raise HTTPException(502, err)
                except requests.RequestException as e:
                    err = f"AI-worker niet bereikbaar: {type(e).__name__}"
                except HTTPException as e:
                    if e.status_code != 503:    # 503 = worker away or GPU busy: wait like above
                        raise
                    err = str(e.detail)
            since = since or time.time()
            if time.time() - since > SHARP_WAIT_MAX_S:
                raise HTTPException(503, err)
            sharp_job["note"] = "wacht op de AI-worker"
            end = time.time() + 60
            while time.time() < end:
                if sharp_job.get("stop"):
                    return None
                time.sleep(1)

    def sharp_model(name):
        """Model van de worker zetten (als hij het heeft); -> het vorige model, of None."""
        import requests
        from plugins.ai_core import worker_headers
        url = (C.ai.worker_url("gta") if getattr(C, "ai", None) else "").rstrip("/")
        try:
            r = requests.get(url + "/models", headers=worker_headers(url), timeout=20)
            info = r.json() if r.ok else {}
            names = [m if isinstance(m, str) else m.get("name") for m in info.get("models", [])]
            if name in names and info.get("current") != name:
                requests.post(url + "/model", json={"name": name}, headers=worker_headers(url), timeout=120)
                return info.get("current")
        except (requests.RequestException, ValueError, AttributeError):
            pass
        return None

    def sharp_run(k):
        prev = None
        try:
            prev = sharp_model(SHARP_MODEL)
            ok = OWN.sharpen(k, OWN.TILE_ROOT, sharp_upscale, stop=lambda: sharp_job.get("stop"))
            sharp_job["note"] = "klaar" if ok else "gestopt"
        except (HTTPException, OWN.OwnMapError, OSError) as e:
            sharp_job["error"] = getattr(e, "detail", None) or str(e)
        finally:
            if prev:
                sharp_model(prev)
            sharp_job["running"] = False

    @app.get("/api/gta/map/{k}/own/sharp")
    def sharp_status(k: str):
        T.game_key(k)
        if not OWN.available(k):
            raise HTTPException(404, "geen kaart van ModLab voor deze game")
        return sharp_info(k)

    @app.post("/api/gta/map/{k}/own/sharp")
    def sharp_start(k: str):
        """De scherpe kaart maken met de AI-worker (hervatbaar; de blokken die klaar zijn, blijven)."""
        T.game_key(k)
        if not OWN.available(k):
            raise HTTPException(404, "geen kaart van ModLab voor deze game")
        if sharp_job.get("running"):
            raise HTTPException(409, "er wordt al een scherpe kaart gemaakt")
        if not (getattr(C, "ai", None) and C.ai.worker_url("gta")):
            raise HTTPException(400, "AI-opschaling is niet ingesteld: zet de AI-worker aan op de AI-pagina")
        sharp_job.clear()
        sharp_job.update(running=True, game=k, note="", error=None)
        threading.Thread(target=sharp_run, args=(k,), daemon=True).start()
        return sharp_info(k)

    @app.post("/api/gta/map/{k}/own/sharp/stop")
    def sharp_stop(k: str):
        T.game_key(k)
        if sharp_job.get("running") and sharp_job.get("game") == k:
            sharp_job["stop"] = True
        return sharp_info(k)

    def sharp_take(k, tmp, label):
        """Een zip met vlakken overnemen (op de achtergrond, met dezelfde status als het maken)."""
        def run():
            try:
                sharp_job["note"] = label
                n = OWN.take_sharp_zip(k, OWN.TILE_ROOT, tmp)
                sharp_job["note"] = f"klaar: {n} vlakken"
            except (OWN.OwnMapError, OSError) as e:
                sharp_job["error"] = str(e)
            except HTTPException as e:
                sharp_job["error"] = e.detail
            finally:
                tmp.unlink(missing_ok=True)
                sharp_job["running"] = False
        sharp_job.clear()
        sharp_job.update(running=True, game=k, note=label, error=None)
        threading.Thread(target=run, daemon=True).start()
        return sharp_info(k)

    def sharp_free(k):
        T.game_key(k)
        if not OWN.available(k):
            raise HTTPException(404, "geen kaart van ModLab voor deze game")
        if sharp_job.get("running"):
            raise HTTPException(409, "er wordt al een scherpe kaart gemaakt")
        OWN.TILE_ROOT.mkdir(parents=True, exist_ok=True)

    @app.post("/api/gta/map/{k}/own/sharp/import")
    async def sharp_import(k: str, file: UploadFile = File(...)):
        """Vlakken uit een zip (zoals de export) overnemen, bv. van een andere ModLab of eigen opslag."""
        sharp_free(k)
        tmp = OWN.TILE_ROOT / f"{k}-upload.zip"
        n = 0
        with open(tmp, "wb") as out:
            while b := await file.read(1 << 20):
                n += len(b)
                if n > SHARP_MAX_ZIP:
                    out.close()
                    tmp.unlink(missing_ok=True)
                    raise HTTPException(400, "zip is groter dan 2 GB")
                out.write(b)
        return sharp_take(k, tmp, "uitpakken")

    @app.post("/api/gta/map/{k}/own/sharp/download")
    def sharp_download(k: str, body: dict):
        """Vlakken downloaden: zonder url de kant-en-klare vlakken van ModLab (vaste sha256), anders van een eigen
        link (alleen publieke adressen, ook na een doorverwijzing)."""
        sharp_free(k)
        url = str(body.get("url") or "").strip()
        pin = None
        if not url:
            if k not in OWN.SHARP_ZIPS:
                raise HTTPException(404, "geen kant-en-klare scherpe kaart voor deze game")
            url, sha, _size = OWN.SHARP_ZIPS[k]
            pin = sha
        elif not re.match(r"https?://", url):
            raise HTTPException(400, "downloadlink moet met http:// of https:// beginnen")
        else:
            s = state(k)
            s["sharp_url"] = url
            save_json(gdir(k) / "state.json", s)
        tmp = OWN.TILE_ROOT / f"{k}-download.zip"

        def run():
            import requests
            from plugins.netsafe import public_get
            try:
                with public_get(url, timeout=60) as r:
                    if r.status_code != 200:
                        raise HTTPException(502, f"download gaf {r.status_code}")
                    n = 0
                    h = hashlib.sha256()
                    with open(tmp, "wb") as out:
                        for b in r.iter_content(1 << 20):
                            n += len(b)
                            if n > SHARP_MAX_ZIP:
                                raise HTTPException(400, "zip is groter dan 2 GB")
                            out.write(b)
                            h.update(b)
                            sharp_job["note"] = f"downloaden: {n >> 20} MB"
                if pin and h.hexdigest() != pin:
                    raise HTTPException(502, "download klopt niet (sha256 wijkt af)")
                n = OWN.take_sharp_zip(k, OWN.TILE_ROOT, tmp)
                sharp_job["note"] = f"klaar: {n} vlakken"
            except requests.RequestException as e:
                sharp_job["error"] = f"download mislukt: {type(e).__name__}"
            except HTTPException as e:
                sharp_job["error"] = e.detail
            except (OWN.OwnMapError, OSError, ValueError) as e:
                sharp_job["error"] = str(e)
            finally:
                tmp.unlink(missing_ok=True)
                sharp_job["running"] = False
        sharp_job.clear()
        sharp_job.update(running=True, game=k, note="downloaden", error=None)
        threading.Thread(target=run, daemon=True).start()
        return sharp_info(k)

    @app.get("/api/gta/map/{k}/own/sharp/export")
    def sharp_export(k: str):
        """Zip van de vlakken, om op een eigen plek te bewaren of in een andere ModLab te zetten."""
        import zipfile
        T.game_key(k)
        grid = OWN.tile_paths(k)
        if not grid or sharp_job.get("running"):
            raise HTTPException(409, "nog geen scherpe kaart om te exporteren")
        out = OWN.TILE_ROOT / f"modlab-gta-sharp-map-{k}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for row in grid:
                for p in row:
                    z.write(p, p.name)
        return FileResponse(out, filename=out.name, media_type="application/zip")

    @app.delete("/api/gta/map/{k}/own/sharp")
    def sharp_delete(k: str):
        """De scherpe kaart van de server weghalen (de game zelf blijft zoals hij is)."""
        T.game_key(k)
        if sharp_job.get("running") and sharp_job.get("game") == k:
            raise HTTPException(409, "de scherpe kaart wordt nog gemaakt")
        shutil.rmtree(OWN.TILE_ROOT / k, ignore_errors=True)
        return sharp_info(k)

    @app.get("/api/gta/map/{k}/own.jpg")
    def own_preview(k: str):
        T.game_key(k)
        if not OWN.available(k):
            raise HTTPException(404, "geen kaart van ModLab voor deze game")
        return Response(OWN.preview(k), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})

    def own_build(k, g, f, tmp, sharp=True):
        """Kaart-pak uit het kaartbeeld van ModLab en de eigen paks van de game (zie plugins/gta_ownmap.py)."""
        pdir = f.find(G.join(g["path"], T.PAKS))
        paks = sorted(((e.name, e.size) for e in (f.listdir(pdir) if pdir else [])
                       if not e.is_dir and e.name.lower().endswith(".pak")), key=lambda x: x[0].lower())
        if not paks:
            raise HTTPException(404, "basis-pak niet gevonden")
        handles, where = [], {}
        try:
            for name, size in paks:
                h = f.open(G.join(pdir, name))
                handles.append(h)
                try:
                    p = ue4pak.Pak(h, size)
                except ue4pak.PakError:
                    continue
                for e in p.entries.values():
                    where[e.path] = p              # een latere pak (hoger nummer) wint, zoals in de game
            try:
                files = OWN.build(k, lambda path: where[path].read(path, limit=MAX_FILE), list(where), tiles=sharp)
            except (OWN.OwnMapError, X.TexError, ue4pak.PakError) as e:
                raise HTTPException(409, f"kaart van ModLab niet te maken: {e}")
        finally:
            for h in handles:
                h.close()
        with open(tmp, "wb") as out:
            return ue4pak.write_pak({path: (b if callable(b) else (lambda b=b: b)) for path, b in files.items()}, out=out), list(files)

    @app.post("/api/gta/map/{k}/own/install")
    def own_install(k: str, body: dict):
        """De satellietkaart van ModLab installeren als 970-ModLab-Map_P.pak (met back-up). dry_run (standaard true)
        = het plan; disable_conflicts (standaard true): andere kaart-paks die dezelfde modellen vervangen uitzetten;
        sharp (standaard true): de scherpe kaart in vlakken als die gemaakt is."""
        T.game_key(k)
        busy(k)
        if not OWN.available(k):
            raise HTTPException(404, "geen kaart van ModLab voor deze game")
        a = api()
        f = a.fs()
        g = a.game(k, f)
        files = mod_files(f, g)
        ms = mod_state(files)
        base = OWN.radar_dir(k)
        mine = {PAK_NAME.lower(), PAK_NAME.lower() + ".off"}
        clash = [x for x in conflicts(f, g, files, [base + OWN.GAMES[k]["sea"] + ".uexp", base + OWN.GAMES[k]["host"] + ".uexp"])
                 if x["file"].lower() not in mine]
        off = bool(body.get("disable_conflicts", True))
        low = {n.lower() for n, _ in files}
        sharp = bool(body.get("sharp", True)) and OWN.tile_paths(k) is not None
        plan = {"pak": PAK_NAME, "sharp": sharp, "conflicts": clash, "disable": [x["file"] for x in clash] if off else [], "mod": ms,
                "running": a.running(f, g)}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        blocked = [x for x in plan["disable"] if (x + ".off").lower() in low]
        if blocked:
            raise HTTPException(409, f"{blocked[0]} kan niet uitgezet worden: {blocked[0]}.off bestaat al in ~mods")
        rt = a.root(f)
        mods = mods_dir(g)
        rel_mods = mods[len(rt):].lstrip("/")
        tmp = gdir(k) / "own.pak"
        with lock:
            a.refuse_if_running(f, g)
            try:
                n, written = own_build(k, g, f, tmp, sharp)
                man = a.backup([G.join(rel_mods, PAK_NAME), G.join(rel_mods, PAK_NAME + ".off")],
                               f"{g['name']}: satellietkaart van ModLab installeren")
                G.copy(_LocalFile(tmp), "", f, G.join(mods, PAK_NAME))
            except ue4pak.PakError as e:
                raise HTTPException(409, str(e))
            finally:
                tmp.unlink(missing_ok=True)
            if ms["file"] and ms["file"].lower().endswith(".off"):
                f.remove(G.join(mods, ms["file"]))
            disabled = []
            for name in plan["disable"]:
                f.rename(G.join(mods, name), G.join(mods, name + ".off"))
                disabled.append(name)
            s = state(k)
            prev = (s.get("installed") or {}).get("disabled", [])
            s["installed"] = {"at": time.time(), "source": "modlab", "sharp": sharp, "backup": man["id"], "bytes": n,
                              "files": len(written), "disabled": sorted(set(prev) | set(disabled))}
            save_json(gdir(k) / "state.json", s)
        return {"dry_run": False, **plan, "backup": man["id"], "bytes": n, "files": len(written), "disabled": disabled}

    @app.post("/api/gta/map/{k}/toggle")
    def toggle(k: str, body: dict):
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        ms = mod_state(mod_files(f, g))
        if not ms["installed"]:
            raise HTTPException(404, "kaart-mod is niet geïnstalleerd")
        want = bool(body.get("enabled"))
        if want != ms["enabled"]:
            a.refuse_if_running(f, g)
            f.rename(G.join(g["mods"], ms["file"]), G.join(g["mods"], PAK_NAME if want else PAK_NAME + ".off"))
        return mod_state(mod_files(f, g))

    @app.post("/api/gta/map/{k}/uninstall")
    def uninstall(k: str, body: dict):
        """Haalt de kaart-pak van ModLab weg (met back-up) en zet de paks die ModLab uitzette weer aan."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        files = mod_files(f, g)
        ms = mod_state(files)
        low = {n.lower(): n for n, _ in files}
        s = state(k)
        back = [n for n in (s.get("installed") or {}).get("disabled", [])
                if (n + ".off").lower() in low and n.lower() not in low]
        plan = {"remove": ms["file"], "enable": back, "running": a.running(f, g)}
        if body.get("dry_run", True):
            return {"dry_run": True, **plan}
        if not ms["installed"] and not back:
            return {"dry_run": False, **plan, "removed": None}
        with lock:
            a.refuse_if_running(f, g)
            bid = None
            if ms["file"]:
                rt = a.root(f)
                rel = G.join(g["mods"][len(rt):].lstrip("/"), ms["file"])
                bid = a.backup([rel], f"{g['name']}: kaart verwijderen")["id"]
                f.remove(G.join(g["mods"], ms["file"]))
            for n in back:
                f.rename(G.join(g["mods"], low[(n + ".off").lower()]), G.join(g["mods"], n))
            s.pop("installed", None)
            save_json(gdir(k) / "state.json", s)
        return {"dry_run": False, **plan, "removed": ms["file"], "backup": bid}

    # ------------------------------------------------------------------ hoe zit de kaart in deze game?
    @app.get("/api/gta/map/{k}/scan")
    def scan(k: str):
        """Kaart- en radarbestanden in de paks van de game zelf (uit de index, gecachet per pakgrootte). Laat zien hoe
        de game de kaart opbouwt: modellen, materialen, textures. Alle .pak-bestanden in Content/Paks tellen mee
        (niet ~mods), voor het geval de game zijn data over meer dan één pak verdeelt."""
        T.game_key(k)
        a = api()
        f = a.fs()
        g = a.game(k, f)
        pdir = f.find(G.join(g["path"], T.PAKS))
        paks = sorted(((e.name, e.size) for e in (f.listdir(pdir) if pdir else [])
                       if not e.is_dir and e.name.lower().endswith(".pak")), key=lambda x: x[0].lower())
        if not paks:
            raise HTTPException(404, "basis-pak niet gevonden")
        key = [[n, s] for n, s in paks]
        cache = gdir(k) / "scan.json"
        hit = load_json(cache, {})
        if hit.get("paks_key") == key and "items" in hit:
            return hit
        entries, seen = [], []
        for name, size in paks:
            try:
                with f.open(G.join(pdir, name)) as h:
                    entries += list(ue4pak.Pak(h, size).entries.values())
                seen.append({"name": name, "size": size, "error": None})
            except ue4pak.PakError as e:
                seen.append({"name": name, "size": size, "error": str(e)})
        if not any(x["error"] is None for x in seen):
            raise HTTPException(409, f"basis-pak niet leesbaar: {seen[0]['error']}")
        res = {"game": g["name"], "paks_key": key, "paks": seen, **scan_index(entries)}
        save_json(cache, res)
        return res
