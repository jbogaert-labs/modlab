"""House style (Admin > House style): accent colour, background picture and logo, the same for every visitor.

Stored in the database (table appearance, pictures included), so it is part of a backup of the data folder. Without any
choice the pages look exactly like before. The light and the dark theme are both made here, because the accent colour
has to be adjusted per theme: links and borders keep a contrast of at least 4.5:1 with every surface they appear on.

GET  /theme.css                                  ui/theme.css plus the colours of this installation (public: login page)
GET  /appearance.json, /appearance/logo|background   what is set, and the pictures (public: login page)
GET  /api/appearance, /api/appearance/preview    settings, and the colours for an accent that is not saved yet
PUT  /api/appearance/accent|logo|background|background-on ; DELETE = back to the default

ui/theme.js applies the choice of dark, light or system, which every visitor makes in their own browser."""
from __future__ import annotations

import hashlib
import re
import time
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

ACCENT = "#ff7a3c"
MIN_CONTRAST = 4.5
WHITE_TEXT_BELOW = 0.179      # WCAG luminance at which black and white text are equally readable
NEAR_BLACK, WHITE = "#020202", "#ffffff"
LIMITS = {"logo": 1 << 20, "background": 5 << 20}
PANEL, BAR, SELECTION = 0.90, 0.82, 0.22      # opacity of the panel and the bar over a picture; accent in a selection

# Fixed colours in the pages are written as var(--token,#colour): the dark theme is what a page looks like by itself. So of
# "dark" only the colours of text and of the accent are sent to the browser, and only when something is customised; its
# surfaces are the lightest ones the pages use, to measure the contrast with. The light theme replaces everything.
THEMES = {
    "dark": {
        "surfaces": {"bg": "#14121a", "panel": "#1b1924", "panel2": "#242130", "sunken": "#0d0b12", "note": "#211e2b",
                     "field": "#3a3548", "inset": "#221e2e"},
        "text": "#eeeeee", "line": "#393447",
        "inks": {"muted": "#a9a2b6", "soft": "#b9b3c6", "faint": "#9d96ad", "ok": "#78d16b", "warn": "#ffc45e",
                 "bad": "#ff6b6b", "info": "#7fb6ff", "mod": "#b98cff"},
        "tints": {"warnbg": "#4a3c14", "badbg": "#4a1f25", "okbg": "#1f3d1b", "warn-line": "#6b4a14"},
    },
    "light": {
        "surfaces": {"bg": "#f3f1f7", "panel": "#ffffff", "panel2": "#ebe8f1", "sunken": "#edeaf3", "note": "#f3effa",
                     "field": "#e6e2ee", "inset": "#f8f6fb"},
        "text": "#1d1a26", "line": "#c6bfd3",
        "inks": {"muted": "#5a5368", "soft": "#494256", "faint": "#5f586d", "ok": "#1d6b17", "warn": "#7a4d00",
                 "bad": "#b3201f", "info": "#1459a8", "mod": "#6b3fb8"},
        "tints": {"warnbg": "#fff1d6", "badbg": "#fde4e4", "okbg": "#e0f3dc", "warn-line": "#d9b36a"},
    },
}
# The names the pages use for the same colour
ALIASES = {"panel": ("panel", "pnl", "p"), "line": ("line", "ln", "edge"), "ok": ("ok", "ok-ink"), "warn": ("warn", "warn-ink"),
           "bad": ("bad", "bad-ink"), "info": ("info", "info-ink", "blue", "sky"), "mod": ("mod", "mod-ink")}
FILLS = {"ok-fill": "#78d16b", "warn-fill": "#ffc45e", "bad-fill": "#ff6b6b"}      # areas with dark text or no text


# ------------------------------------------------------------------ colours
def rgb(c: str):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def mix(a: str, b: str, share: float) -> str:
    """share of a, the rest b: also what a sees through at that opacity over b."""
    return "#" + "".join(f"{round(x * share + y * (1 - share)):02x}" for x, y in zip(rgb(a), rgb(b)))


def luminance(c: str) -> float:
    r, g, b = (x / 255 / 12.92 if x <= 10 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def text_on(c: str) -> str:
    return NEAR_BLACK if luminance(c) > WHITE_TEXT_BELOW else WHITE


def readable(c: str, surfaces, towards: str) -> str:
    """c, moved towards white or black only as far as needed to be readable on every surface."""
    for step in range(101):
        out = mix(towards, c, step / 100)
        if all(contrast(out, s) >= MIN_CONTRAST for s in surfaces):
            return out
    return towards


def palette(theme: str, accent: str | None = None, photo: bool = False) -> dict:
    """{css variable: value} for a theme. photo: the text on the panel must also be readable over any picture."""
    t, ac = THEMES[theme], accent or ACCENT
    surf = dict(t["surfaces"], sel=mix(ac, t["surfaces"]["bg"], SELECTION))
    behind = list(surf.values()) + ([mix(surf["bg"], c, PANEL) for c in ("#000000", "#ffffff")] if photo else [])
    towards = "#ffffff" if theme == "dark" else "#000000"
    names = {**surf, "text": t["text"], "line": t["line"], **t["tints"], **FILLS}
    for k, c in t["inks"].items():
        under = behind + [t["tints"][k + "bg"]] if k + "bg" in t["tints"] else behind
        names[k] = readable(c, under, towards)
    ink = readable(ac, behind, towards)
    names |= {"ac": ac, "accent": ac, "a": ac, "ac-ink": ink, "link": ink,
              "on-ac": text_on(ac) if accent else "#1a1010", "bar": surf["bg"]}
    if theme == "dark":
        for k in (*t["surfaces"], *t["tints"], *FILLS, "text", "line", "bar"):
            del names[k]
    return {alias: v for k, v in names.items() for alias in ALIASES.get(k, (k,))}


def variables(accent: str | None, photo: bool) -> str:
    """The light theme always; the dark theme only when something is customised (the pages are dark by themselves)."""
    out = []
    for theme in ("dark", "light"):
        if theme == "light" or accent or photo:
            p = palette(theme, accent, photo)
            out.append(f"html[data-theme={theme}]{{" + ";".join(f"--{k}:{v}" for k, v in p.items()) + "}")
            out.append(f"html[data-theme={theme}] ::selection{{background:var(--sel);color:var(--text,#eee)}}")
    return "\n".join(out)


def picture_type(head: bytes) -> str | None:
    """From the first bytes, never from the name or what the browser says. SVG is not accepted: it can carry script."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


# ------------------------------------------------------------------ storage and routes
class Store:
    def __init__(self, db):
        self.db = db
        with closing(db()) as c, c:
            c.execute("CREATE TABLE IF NOT EXISTS appearance(name TEXT PRIMARY KEY, value TEXT, data BLOB, updated INTEGER)")

    def state(self) -> dict:
        with closing(self.db()) as c:
            r = {x["name"]: x for x in c.execute("SELECT name, value, updated FROM appearance")}
        accent = r["accent"]["value"] if "accent" in r else None
        have = "background" in r
        return {"accent": accent, "logo": r["logo"]["updated"] if "logo" in r else None,
                "background": r["background"]["updated"] if have else None,
                "background_on": have and not ("background-on" in r and r["background-on"]["value"] == "0")}

    def picture(self, name):
        with closing(self.db()) as c:
            r = c.execute("SELECT value, data FROM appearance WHERE name=?", (name,)).fetchone()
        return (r["value"], r["data"]) if r else None

    def put(self, name, value, data=None):
        with closing(self.db()) as c, c:
            c.execute("INSERT OR REPLACE INTO appearance(name, value, data, updated) VALUES(?,?,?,?)", (name, value, data, time.time_ns() // 1_000_000))

    def drop(self, *names):
        with closing(self.db()) as c, c:
            c.executemany("DELETE FROM appearance WHERE name=?", [(n,) for n in names])


def setup(app, db, ui: Path):
    st = Store(db)

    def refuse(code, nl, en):
        return JSONResponse({"detail": nl, "detail_en": en}, status_code=code)

    def kind(name):
        if name not in LIMITS:
            raise HTTPException(404)
        return name

    @app.get("/theme.css")
    def theme_css(request: Request):
        s = st.state()
        css = [(ui / "theme.css").read_text(encoding="utf-8"), variables(s["accent"], s["background_on"])]
        if s["background_on"]:
            css.append((ui / "theme-photo.css").read_text(encoding="utf-8").replace("{version}", str(s["background"])))
        if s["background_on"] or s["logo"]:
            css.append((ui / "theme-bar.css").read_text(encoding="utf-8"))
        body = "\n".join(css).encode()
        headers = {"etag": '"' + hashlib.sha256(body).hexdigest()[:32] + '"', "cache-control": "no-cache"}
        if headers["etag"] in request.headers.get("if-none-match", ""):
            return Response(status_code=304, headers=headers)
        return Response(body, media_type="text/css", headers=headers)

    @app.get("/appearance.json")
    def public():
        return JSONResponse({"logo": st.state()["logo"]}, headers={"cache-control": "no-cache"})

    @app.get("/appearance/{name}")
    def picture(name: str, v: str = ""):
        p = st.picture(kind(name))
        if not p:
            raise HTTPException(404)
        return Response(p[1], media_type=p[0], headers={"cache-control": "private, max-age=31536000, immutable" if v else "no-cache"})

    @app.get("/api/appearance")
    def settings():
        return {**st.state(), "default_accent": ACCENT, "limits": LIMITS}

    @app.get("/api/appearance/preview")
    def preview(accent: str):
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
            return refuse(400, "Een kleur schrijf je als #rrggbb", "Write a colour as #rrggbb")
        photo = st.state()["background_on"]
        ac = accent.lower()
        return {"css": variables(ac, photo), "text": text_on(ac),
                "links": {t: palette(t, ac, photo)["link"] for t in THEMES}}

    @app.put("/api/appearance/accent")
    def set_accent(body: dict):
        c = body.get("color")
        if not isinstance(c, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
            return refuse(400, "Een kleur schrijf je als #rrggbb", "Write a colour as #rrggbb")
        st.put("accent", c.lower())
        return settings()

    @app.put("/api/appearance/background-on")
    def switch(body: dict):
        if not st.picture("background"):
            return refuse(409, "Er is nog geen achtergrond geüpload", "No background has been uploaded yet")
        st.put("background-on", "1" if body.get("on") else "0")
        return settings()

    @app.put("/api/appearance/{name}")
    async def upload(name: str, request: Request):
        limit = LIMITS[kind(name)]
        data = bytearray()
        length = request.headers.get("content-length", "")
        too_big = length.isdigit() and int(length) > limit
        if not too_big:
            async for part in request.stream():
                data += part
                if len(data) > limit:
                    too_big = True
                    break
        if too_big:
            return refuse(413, f"Het bestand is groter dan {limit >> 20} MB", f"The file is larger than {limit >> 20} MB")
        mime = picture_type(bytes(data[:12]))
        if not mime:
            return refuse(415, "Alleen PNG, JPEG of WebP", "Only PNG, JPEG or WebP")
        st.put(name, mime, bytes(data))
        if name == "background":
            st.drop("background-on")          # a new picture is shown right away
        return settings()

    @app.delete("/api/appearance/{name}")
    def reset(name: str):
        if name != "accent":
            kind(name)
        st.drop(name, *(["background-on"] if name == "background" else []))
        return settings()

    return st
