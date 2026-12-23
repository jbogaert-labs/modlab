"""GTA Trilogy sub-plugin: a larger view distance in the three games (on the page ui/gta-hdtex.html).

The games load the world in blocks: close by in full detail, further away as a coarse stand-in with blurry textures. The
graphics menu does not change where that happens. The games do read CustomSettings.ini, meant by the makers for console
variables that override everything else:
  Users/<name>/Documents/Rockstar Games/<game> Definitive Edition/Config/WindowsNoEditor/CustomSettings.ini
ModLab only sets gta.worldcomp.distmult there (1 = as made, 3 = the example the makers left in that file, commented out).
The rest of the file stays byte for byte the same. The same variable twice can crash the game, so there is never more than
one. Before a change the file is copied to <data>/gta/viewdistance/, and switching off brings back the value from before.
"""
from __future__ import annotations

import json
import re
import threading
import time

from fastapi import HTTPException

from plugins import fh6_gamefiles as G
from plugins.fh6_crashlog import SKIP_USERS

ID = "gta_viewdist"
NAME = "GTA Kijkafstand"
SCRIPT = ""
OPS = []

KEY, SECTION, FAR = "gta.worldcomp.distmult", "CustomSettings", "3.0"
FOLDERS = {"sa": "GTA San Andreas Definitive Edition", "vc": "GTA Vice City Definitive Edition", "gta3": "GTA III Definitive Edition"}
DOCUMENTS = ("Documents", "OneDrive/Documents")
TAIL = "Config/WindowsNoEditor/CustomSettings.ini"
MAX_SIZE = 1 << 20
LINE = re.compile(rf"^[ \t]*{re.escape(KEY)}[ \t]*=[ \t]*([^\r\n;]*?)[ \t]*(?:;[^\r\n]*)?(?:\r\n|\n|\r|\Z)", re.I | re.M)
HEAD = re.compile(rf"^[ \t]*\[{SECTION}\][ \t]*(?:\r\n|\n|\r|\Z)", re.I | re.M)


def decode(raw: bytes):
    """(text, function back to bytes). Every byte that is not touched comes back unchanged."""
    for bom, enc in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(bom):
            return raw[2:].decode(enc, "surrogatepass"), lambda t: bom + t.encode(enc, "surrogatepass")
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    return raw[len(bom):].decode("latin-1"), lambda t: bom + t.encode("latin-1")


def value(raw: bytes):
    """The value that is set, or None. A line behind ; is an example and does not count."""
    m = LINE.search(decode(raw)[0])
    return m.group(1) if m else None


def with_value(raw: bytes, new):
    """The file with the variable set once to new, or without it when new is None."""
    text, back = decode(raw)
    text = LINE.sub("", text)
    if new is not None:
        nl = "\r\n" if "\r\n" in text or "\n" not in text else "\n"
        m = HEAD.search(text)
        if not m:
            text += ("" if not text or text.endswith(("\n", "\r")) else nl) + f"[{SECTION}]{nl}"
            at = len(text)
        else:
            at = m.end()
            if not m.group(0).endswith(("\n", "\r")):
                text, at = text + nl, len(text) + len(nl)
        text = text[:at] + f"{KEY}={new}{nl}" + text[at:]
    return back(text)


def is_far(v) -> bool:
    try:
        return float(v) >= float(FAR)
    except (TypeError, ValueError):
        return False


def register(app, C):
    lock = threading.Lock()

    def trilogy():
        a = getattr(C, "gta", None)
        if not a:
            raise HTTPException(503, "GTA Trilogy-plugin niet geladen")
        return a

    def user_folders(f):
        users = f.find("Users")
        return [f"{users}/{e.name}" for e in f.listdir(users) if e.is_dir and e.name.lower() not in SKIP_USERS] if users else []

    def inis(f, k, users):
        """The settings files of a game: one per Windows user that has played it."""
        return [p for u in users for d in DOCUMENTS if (p := f.find(G.join(u, d, "Rockstar Games", FOLDERS[k], TAIL)))]

    def read(f, p) -> bytes:
        if (f.size(p) or 0) > MAX_SIZE:
            raise HTTPException(409, f"onverwacht groot instellingenbestand: {p}")
        return f.read_bytes(p)

    def before_file():
        return trilogy().data / "viewdistance" / "before.json"

    def before() -> dict:
        try:
            return json.loads(before_file().read_text())
        except (OSError, ValueError):
            return {}

    def keep(k, i, raw):
        """A copy of the file as it is now, on the ModLab server."""
        d = before_file().parent
        d.mkdir(parents=True, exist_ok=True)
        stem, n = time.strftime(f"%Y%m%d_%H%M%S-{k}-{i}"), 1
        while (p := d / f"{stem}{'' if n == 1 else f'-{n}'}.ini").exists():
            n += 1
        p.write_bytes(raw)
        return p.name

    def write(f, p, raw):
        with G.open_write(f, p) as out:
            out.write(raw)
        if f.read_bytes(p) != raw:
            raise HTTPException(502, f"controle mislukt: {p}")

    def one(a, f, g, users, on: bool) -> dict:
        k = g["key"]
        files = inis(f, k, users)
        if not files:
            return {"result": "no_file"}
        olds = [read(f, p) for p in files]
        was = before()
        news = []
        for p, raw in zip(files, olds):
            v = value(raw)
            news.append(raw if is_far(v) == on else with_value(raw, FAR if on else was.get(p)))
        if news == olds:
            return {"result": "same"}
        if a.running(f, g):
            return {"result": "running"}
        kept, done = [], []
        for i, (p, old, new) in enumerate(zip(files, olds, news), 1):
            if old == new:
                continue
            kept.append(keep(k, i, old))
            if on:
                was[p] = value(old)
            else:
                was.pop(p, None)
            done.append((p, old))
        tmp = before_file().with_suffix(".part")
        tmp.write_text(json.dumps(was, indent=1))
        tmp.replace(before_file())
        for p, new in ((p, n) for p, o, n in zip(files, olds, news) if o != n):
            write(f, p, new)
        return {"result": "done", "backup": kept}

    def checked(fn):
        try:
            return fn()
        except HTTPException:
            raise
        except Exception as e:      # noqa: BLE001
            from plugins.fh6_cars import fs_error
            raise fs_error(e)

    @app.get("/api/gta/viewdistance")
    def overview():
        """Per game: whether the settings file is there, the value that is set and whether the larger distance is on."""
        def go():
            a = trilogy()
            f = a.fs()
            users, out = user_folders(f), {}
            for k, g in a.games(f).items():
                vals = [value(read(f, p)) for p in inis(f, k, users)]
                out[k] = {"name": g["name"], "file": bool(vals), "value": vals[0] if vals else None,
                          "enabled": bool(vals) and all(is_far(v) for v in vals), "running": a.running(f, g)}
            return {"games": out, "far": FAR, "users": bool(users)}
        return checked(go)

    @app.post("/api/gta/viewdistance")
    def change(body: dict):
        """Larger view distance on or off. games: list of sa, vc, gta3 (default: every game that is there). A game that is
        running or was never started is skipped and reported, the others are still changed."""
        on = body.get("enabled")
        if not isinstance(on, bool):
            raise HTTPException(400, "enabled moet true of false zijn")
        want = body.get("games")
        if want is not None and (not isinstance(want, list) or any(not isinstance(k, str) or k not in FOLDERS for k in want)):
            raise HTTPException(400, "onbekende game (kies gta3, vc of sa)")

        def go():
            a = trilogy()
            f = a.fs()
            users, there = user_folders(f), a.games(f)
            with lock:
                return {"enabled": on, "games": {k: one(a, f, g, users, on) for k, g in there.items() if want is None or k in want}}
        return checked(go)
