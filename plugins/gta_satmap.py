"""Subplugin GTA Trilogy: echte satellietkaart, opgenomen in de game zelf.

Zo worden satellietkaarten van GTA-werelden gemaakt: niet getekend, maar de 3D-wereld van de game recht van boven
gefotografeerd, vak per vak, en aan elkaar gezet. ModLab doet dat met het F2-modmenu (addons/gta-menu):
  1. In de game: F2 > Satellietkaart opnemen. De CLEO Redux-brug hangt de camera boven elk vak van een raster (middag,
     zonnig, geen HUD, radar of verkeer), de add-on maakt per vak een screenshot, snijdt het midden uit en schrijft
     Gameface/Binaries/Win64/modlab-satmap/tile_<rij>_<kolom>.bmp (rij 0 = noord) plus satmap.txt met het raster.
     Het raster en de camera komen uit de 'satmap'-regel in modlab-gta-menu.txt (plugins/gta_menu.py, SATMAP).
  2. Hier: ModLab haalt de tegels op (alleen nieuwe of veranderde), meet met fasecorrelatie hoeveel pixels één stap van
     het raster is (de overlap tussen buren), en zet de tegels op dat rooster aan elkaar. Van elke tegel wordt alleen het
     midden gebruikt, zodat gebouwen zo weinig mogelijk 'scheef' staan. Resultaat: satmap.jpg (+ voorbeeld).
  3. Dat beeld kan op de kaartpagina als 'eigen kaartbeeld' gebruikt worden, of gedownload.

Alleen de beelden van de eigen game van de gebruiker; ModLab levert zelf geen kaartbeelden mee.
"""
from __future__ import annotations

import io
import re
import threading
import time
from pathlib import Path

import numpy as np
from fastapi import HTTPException
from fastapi.responses import FileResponse

from plugins import fh6_gamefiles as G
from plugins import gta_trilogy as T

ID = "gta_satmap"
NAME = "GTA Satellietkaart"
SCRIPT = ""
OPS = []

DIR_NAME = "modlab-satmap"
TILE_RE = re.compile(r"tile_(\d{3})_(\d{3})\.bmp$", re.I)
MAX_TILE = 16 << 20
MAX_SIDE = 8192          # grootste kant van de samengestelde kaart
PREVIEW = 1024
MIN_PAIRS = 3


# ---------------------------------------------------------------------------------------------- aan elkaar zetten
def read_index(text: str) -> dict:
    """satmap.txt (tab-gescheiden 'sleutel waarde') -> dict met getallen waar mogelijk."""
    out = {}
    for line in text.splitlines():
        if not line or line.startswith("#") or "\t" not in line:
            continue
        k, v = line.split("\t", 1)
        try:
            out[k] = float(v) if "." in v else int(v)
        except ValueError:
            out[k] = v
    return out


def _gray(img) -> np.ndarray:
    a = np.asarray(img, dtype=np.float32)
    return a[..., :3].mean(axis=2) if a.ndim == 3 else a


def _phase(a: np.ndarray, b: np.ndarray):
    """Verschuiving (dy, dx) zodat a(y, x) ~ b(y - dy, x - dx), plus de sterkte van de piek (0..1)."""
    win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1])).astype(np.float32)
    fa = np.fft.rfft2((a - a.mean()) * win)
    fb = np.fft.rfft2((b - b.mean()) * win)
    r = fa * np.conj(fb)
    r /= np.abs(r) + 1e-9
    c = np.fft.irfft2(r, s=a.shape)
    i = int(np.argmax(c))
    dy, dx = divmod(i, a.shape[1])
    if dy > a.shape[0] // 2:
        dy -= a.shape[0]
    if dx > a.shape[1] // 2:
        dx -= a.shape[1]
    return dy, dx, float(c.flat[i])


def pair_shift(a: np.ndarray, b: np.ndarray, axis: int):
    """Stap in pixels van tegel a naar buur b (axis 1 = b ligt oostelijk, axis 0 = b ligt zuidelijk), met de kleine
    verschuiving dwars daarop en de sterkte. Vergelijkt de rechter/onderste helft van a met de linker/bovenste helft
    van b; werkt voor een overlap tot 50 %. None als een van de twee bijna vlak is (zee, lucht)."""
    n = a.shape[axis]
    half = n // 2
    if axis == 1:
        sa, sb = a[:, n - half:], b[:, :half]
    else:
        sa, sb = a[n - half:, :], b[:half, :]
    if sa.std() < 2 or sb.std() < 2:
        return None
    dy, dx, peak = _phase(sa, sb)
    along, across = (dx, dy) if axis == 1 else (dy, dx)
    along %= half                       # de stap ligt tussen de helft en het geheel van de tegel
    return n - half + along, across, peak


def lattice(tiles: dict, rows: int, cols: int, out: int, fallback: float):
    """Stapvectoren (in pixels) voor één kolom verder (hx, hy) en één rij verder (vx, vy): de mediaan van alle
    betrouwbare buurparen. Te weinig goede paren -> de schatting 'fallback' (rechte stap)."""
    hor, ver = [], []
    for (r, c), a in tiles.items():
        for (dr, dc, axis, bucket) in ((0, 1, 1, hor), (1, 0, 0, ver)):
            b = tiles.get((r + dr, c + dc))
            if b is None:
                continue
            s = pair_shift(a, b, axis)
            # ruis geeft pieken rond 0,01; en een stap van meer dan 93 % van de tegel (bijna geen overlap) is niet te
            # vertrouwen
            if s and s[2] > 0.02 and s[0] <= 0.93 * out:   # ruis geeft pieken rond 0,01; echte overlap duidelijk hoger
                bucket.append(s)

    def med(xs, i, default):
        return float(np.median([x[i] for x in xs])) if len(xs) >= MIN_PAIRS else default
    h = (med(hor, 0, fallback), med(hor, 1, 0.0))
    v = (med(ver, 1, 0.0), med(ver, 0, fallback))
    return {"hx": h[0], "hy": h[1], "vx": v[0], "vy": v[1], "pairs": [len(hor), len(ver)],
            "measured": len(hor) >= MIN_PAIRS and len(ver) >= MIN_PAIRS}


def compose(tiles: dict, rows: int, cols: int, lat: dict, out: int, max_side: int = MAX_SIDE):
    """Tegels op het rooster plaatsen; van elke tegel alleen het midden (een stap breed/hoog, iets ruimer om naden te
    vermijden). Geeft een PIL-beeld (RGB) en de schaal die gebruikt is."""
    from PIL import Image
    hx, hy, vx, vy = lat["hx"], lat["hy"], lat["vx"], lat["vy"]
    w = (cols - 1) * hx + abs(vx) * (rows - 1) + out
    h = (rows - 1) * vy + abs(hy) * (cols - 1) + out
    scale = min(1.0, max_side / max(w, h))
    W, H = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    canvas = Image.new("RGB", (W, H), (0, 0, 0))
    cw, ch = min(out, int(round(hx)) + 4), min(out, int(round(vy)) + 4)
    x0, y0 = (out - cw) // 2, (out - ch) // 2
    ox = abs(vx) * (rows - 1) if vx < 0 else 0
    oy = abs(hy) * (cols - 1) if hy < 0 else 0
    for (r, c), img in sorted(tiles.items()):
        # rand van het raster: de tegel tot aan zijn kant gebruiken, zodat de kaart geen zwarte rand krijgt
        left, top = (0 if c == 0 else x0), (0 if r == 0 else y0)
        right, bottom = (out if c == cols - 1 else x0 + cw), (out if r == rows - 1 else y0 + ch)
        part = img.crop((left, top, right, bottom))
        px = ox + c * hx + r * vx + left
        py = oy + c * hy + r * vy + top
        if scale < 1:
            part = part.resize((max(1, int(round(part.width * scale))), max(1, int(round(part.height * scale)))),
                               Image.LANCZOS)
        canvas.paste(part, (int(round(px * scale)), int(round(py * scale))))
    return canvas, scale


def stitch(images: dict, rows: int, cols: int, step_m: float, above_m: float, fov: float, max_side: int = MAX_SIDE):
    """images = {(rij, kolom): PIL-beeld (vierkant, allemaal even groot)} -> (beeld, info)."""
    if not images:
        raise ValueError("geen tegels")
    out = next(iter(images.values())).width
    grays = {k: _gray(v) for k, v in images.items()}
    # schatting als meten niet lukt: met bekende FOV de echte dekking, anders ~20 % overlap
    fallback = out / 1.25
    if fov:
        import math
        cover = 2 * above_m * math.tan(math.radians(fov) / 2)
        fallback = max(out * 0.5, min(out, out * step_m / max(cover, 1)))
    lat = lattice(grays, rows, cols, out, fallback)
    img, scale = compose({k: v.convert("RGB") for k, v in images.items()}, rows, cols, lat, out, max_side)
    m_per_px = step_m / lat["hx"] / scale if lat["hx"] else None
    return img, {**lat, "scale": scale, "width": img.width, "height": img.height, "tiles": len(images),
                 "m_per_px": m_per_px}


# ---------------------------------------------------------------------------------------------- plugin
def register(app, C):
    root = C.DATA / "gta" / "satmap"
    root.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    job = {"running": False, "game": None, "step": "", "done": 0, "total": 0, "error": None, "result": None}

    def api():
        if not getattr(C, "gta", None):
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return C.gta

    def gdir(k):
        d = root / T.game_key(k)
        (d / "tiles").mkdir(parents=True, exist_ok=True)
        return d

    def tile_dir(f, g):
        if not g.get("win64"):
            return None
        return f.find(G.join(g["win64"], DIR_NAME))

    def game_tiles(f, g):
        d = tile_dir(f, g)
        if not d:
            return d, [], None
        names, index = [], None
        for e in f.listdir(d):
            if TILE_RE.fullmatch(e.name):
                names.append((e.name, e.size))
            elif e.name.lower() == "satmap.txt":
                with f.open(G.join(d, e.name)) as h:
                    index = read_index(h.read(65536).decode("utf-8", "replace"))
        return d, names, index

    def result_info(k):
        d = gdir(k)
        p = d / "result.json"
        if not p.is_file():
            return None
        import json
        try:
            info = json.loads(p.read_text())
        except ValueError:
            return None
        info["image"] = str(d / "satmap.jpg")
        return info

    @app.get("/api/gta/satmap/{k}/status")
    def status(k: str):
        T.game_key(k)
        out = {"settings": None, "game_tiles": 0, "index": None, "cached": 0, "result": result_info(k),
               "menu": None, "job": dict(job) if job["game"] == k else None}
        out["cached"] = len(list((gdir(k) / "tiles").glob("tile_*.bmp")))
        if getattr(C, "gta_menu", None):
            out["settings"] = C.gta_menu.satmap(k)
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            _d, names, index = game_tiles(f, g)
            out["game_tiles"], out["index"] = len(names), index
            if getattr(C, "gta_menu", None):
                st = C.gta_menu.win_state(f, g)
                out["menu"] = {"installed": st["installed"], "bridge": st["cleo"]["bridge"]}
        except HTTPException as e:
            out["error"] = e.detail
        return out

    @app.post("/api/gta/satmap/{k}/quality")
    def quality(k: str, body: dict):
        T.game_key(k)
        if not getattr(C, "gta_menu", None):
            raise HTTPException(503, "modmenu-plugin niet geladen")
        s = C.gta_menu.set_satmap_quality(k, str(body.get("quality") or ""))
        refreshed = False
        try:
            refreshed = C.gta_menu.refresh(k)   # het menu leest het raster uit modlab-gta-menu.txt
        except HTTPException:
            pass
        return {"settings": s, "refreshed": refreshed}

    def run(k):
        from PIL import Image
        d = gdir(k)
        try:
            a = api()
            f = a.fs()
            g = a.game(k, f)
            src, names, index = game_tiles(f, g)
            if not names:
                raise HTTPException(404, "geen tegels in de game: neem eerst op met het modmenu (Satellietkaart opnemen)")
            if not index or not index.get("rows") or not index.get("cols"):
                raise HTTPException(409, "satmap.txt ontbreekt of is onvolledig: neem opnieuw op")
            job.update(step="tegels ophalen", done=0, total=len(names))
            # nieuwe opname (ander 'run'-nummer in satmap.txt): oude kopieën weg, ook als de bestanden even groot zijn
            run_file = d / "tiles" / "run.txt"
            run_id = str(index.get("run") or "")
            if not run_id or not run_file.is_file() or run_file.read_text().strip() != run_id:
                for old in (d / "tiles").glob("tile_*.bmp"):
                    old.unlink()
            if run_id:
                run_file.write_text(run_id)
            keep = set()
            for name, size in names:
                local = d / "tiles" / name.lower()
                keep.add(local.name)
                if not (local.is_file() and local.stat().st_size == size) and size and size <= MAX_TILE:
                    with f.open(G.join(src, name)) as h:
                        data = h.read(MAX_TILE + 1)
                    tmp = local.with_suffix(".part")
                    tmp.write_bytes(data)
                    tmp.replace(local)
                job["done"] += 1
            for old in (d / "tiles").glob("tile_*.bmp"):   # tegels van een vorig raster weg
                if old.name not in keep:
                    old.unlink()
            job.update(step="aan elkaar zetten", done=0, total=0)
            images = {}
            rows, cols = int(index["rows"]), int(index["cols"])
            for p in sorted((d / "tiles").glob("tile_*.bmp")):
                m = TILE_RE.fullmatch(p.name)
                if int(m.group(1)) >= rows or int(m.group(2)) >= cols:
                    continue    # tegel van een vorige, grotere opname: hoort niet bij dit raster
                try:
                    im = Image.open(p)
                    im.load()
                except Exception:
                    continue
                if im.width == im.height:
                    images[(int(m.group(1)), int(m.group(2)))] = im
            sizes = {im.width for im in images.values()}
            if not images or len(sizes) != 1:
                raise HTTPException(409, "de tegels zijn niet allemaal even groot: neem opnieuw op")
            img, info = stitch(images, int(index["rows"]), int(index["cols"]), float(index.get("step") or 200),
                               float(index.get("above") or 500), float(index.get("fov") or 0))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=92, optimize=False)
            (d / "satmap.part").write_bytes(buf.getvalue())
            (d / "satmap.part").replace(d / "satmap.jpg")
            pv = img.copy()
            pv.thumbnail((PREVIEW, PREVIEW))
            pv.save(d / "preview.jpg", "JPEG", quality=88)
            import json
            info.update(at=time.time(), rows=int(index["rows"]), cols=int(index["cols"]),
                        x0=index.get("x0"), y0=index.get("y0"), step=index.get("step"),
                        missing=int(index["rows"]) * int(index["cols"]) - len(images))
            (d / "result.json").write_text(json.dumps(info, indent=1))
            job["result"] = info
        except HTTPException as e:
            job["error"] = e.detail
        except Exception as e:  # noqa: BLE001 - melding naar de pagina, details in de crashlog
            job["error"] = f"{type(e).__name__}: {e}"
        finally:
            job.update(running=False, step="")

    @app.post("/api/gta/satmap/{k}/stitch")
    def stitch_ep(k: str):
        T.game_key(k)
        with lock:
            if job["running"]:
                raise HTTPException(409, "er loopt al een satellietkaart")
            job.update(running=True, game=k, step="starten", done=0, total=0, error=None, result=None)
        threading.Thread(target=run, args=(k,), daemon=True).start()
        return {"started": True}

    @app.get("/api/gta/satmap/job")
    def job_status():
        return dict(job)

    @app.get("/api/gta/satmap/{k}/{name}")
    def image(k: str, name: str):
        T.game_key(k)
        if name not in ("satmap.jpg", "preview.jpg"):
            raise HTTPException(404, "onbekend bestand")
        p = gdir(k) / name
        if not p.is_file():
            raise HTTPException(404, "nog geen satellietkaart: zet de tegels eerst aan elkaar")
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "no-store"},
                            filename=f"{k}-satmap.jpg" if name == "satmap.jpg" else None)
