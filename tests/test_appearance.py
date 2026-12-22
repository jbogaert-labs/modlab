"""House style (plugins/appearance.py): contrast of every colour in both themes, refused uploads, storage in the
database, and who may read and change it.

    python tests/test_appearance.py
"""
import colorsys
import os
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp(prefix="modlab_appearance_")) / "data"
os.environ.update(MODLAB_DATA=str(DATA), MODLAB_TOOL=str(ROOT / "vendor" / "fh6synth"), MODLAB_AUTH="local")
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402
import app as modlab  # noqa: E402
from plugins import appearance as A, auth  # noqa: E402

fails = []


def check(cond, msg):
    print(("ok  " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


# ---------------------------------------------------------------- contrast
check(round(A.contrast("#000000", "#ffffff"), 2) == 21 and round(A.contrast("#767676", "#ffffff"), 2) == 4.54, "contrast matches the WCAG examples")
check(A.text_on("#ffffff") == A.NEAR_BLACK and A.text_on("#1e3a8a") == A.WHITE and A.text_on("#ff7a3c") == A.NEAR_BLACK, "text on the accent: nearly black or white")
check(A.mix("#ff0000", "#0000ff", 0.22) == "#3800c7", "selection: 22% accent, the rest background")

accents = ["#000000", "#ffffff", "#808080", "#757575", A.ACCENT]
accents += ["#" + "".join(f"{round(x * 255):02x}" for x in colorsys.hls_to_rgb(h / 24, li, s))
            for h in range(24) for li in (.1, .3, .5, .7, .9) for s in (.4, 1)]
INKS = ("ac-ink", "link", "muted", "soft", "faint", "ok", "ok-ink", "warn", "bad", "info", "mod")
low, low_button = [], []
for ac in accents:
    if A.contrast(ac, A.text_on(ac)) < 4.5:
        low_button.append(ac)
    for theme, t in A.THEMES.items():
        for photo in (False, True):
            p = A.palette(theme, ac, photo)
            under = [*t["surfaces"].values(), p["sel"]]
            if photo:
                under += [A.mix(t["surfaces"]["bg"], c, .9) for c in ("#000000", "#ffffff")]
            low += [(ac, theme, photo, k) for k in INKS for s in under if A.contrast(p[k], s) < 4.5]
            low += [(ac, theme, photo, "text") for s in under if A.contrast(t["text"], s) < 4.5]
            low += [(ac, theme, photo, k) for k in ("ok", "warn", "bad") if A.contrast(p[k], t["tints"][k + "bg"]) < 4.5]
check(not low, f"{len(accents)} accents, dark and light, with and without a picture: all text at least 4.5:1 {low[:3]}")
check(not low_button, f"text on a button in the accent colour: at least 4.5:1 {low_button[:3]}")
check(A.palette("dark", "#1e3a8a")["link"] != "#1e3a8a" and A.palette("light", "#1e3a8a")["link"] == "#1e3a8a",
      "dark blue is made lighter for links in the dark theme only")
check("data-theme=dark" not in A.variables(None, False) and "data-theme=light" in A.variables(None, False), "no choice: the dark pages get no other colours")

# ---------------------------------------------------------------- without a session
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 100
JPG, WEBP = b"\xff\xd8\xff\xe0" + b"\0" * 100, b"RIFF\x10\0\0\0WEBPVP8 " + b"\0" * 100
c = TestClient(modlab.app, follow_redirects=False)
U = "/api/appearance"
check([c.request(m, U + p).status_code for m, p in (("GET", ""), ("PUT", "/accent"), ("PUT", "/logo"), ("DELETE", "/logo"), ("PUT", "/background-on"))] == [401] * 5,
      "not signed in: nothing to change")
check([c.get(p).status_code for p in ("/theme.css", "/theme.js", "/appearance.json", "/appearance/logo", "/appearance/jobs")] == [200, 200, 200, 404, 303],
      "not signed in: the login page can read the colours, logo and picture")

r = c.post("/api/auth/setup/begin", json={"code": (DATA / "auth" / "setup-code.txt").read_text().strip(), "username": "jo"})
totp = auth.totp_at(r.json()["secret"], int(time.time() // auth.STEP))
r = c.post("/api/auth/setup", json={"code": (DATA / "auth" / "setup-code.txt").read_text().strip(), "username": "jo", "password": "a long password", "totp": totp})
check(r.status_code == 200 and c.get(U).json()["accent"] is None, "signed in: settings, nothing chosen yet")

# ---------------------------------------------------------------- accent
before = c.get("/theme.css")
check(c.get("/theme.css", headers={"if-none-match": before.headers["etag"]}).status_code == 304, "theme.css: 304 when nothing changed")
for bad in ("red", "#fff", "#12345g", "#123456;}", "", None, 5, ["#123456"]):
    r = c.put(U + "/accent", json={"color": bad})
    check(r.status_code == 400 and r.json()["detail_en"], f"accent {bad!r}: refused")
check(c.put(U + "/accent", json={"color": "#1E3A8A"}).json()["accent"] == "#1e3a8a", "accent: kept as #rrggbb")
css = c.get("/theme.css").text
check("--ac:#1e3a8a" in css and "--on-ac:#ffffff" in css and ".i18n-float{--c" not in css, "accent: in theme.css, without a bar or picture")
p = c.get(U + "/preview", params={"accent": "#ffff00"}).json()
check("--ac:#ffff00" in p["css"] and p["links"]["light"] != "#ffff00" and c.get(U).json()["accent"] == "#1e3a8a", "preview: colours without saving")
check(c.get(U + "/preview", params={"accent": "x}"}).status_code == 400, "preview: refuses what is not a colour")

# ---------------------------------------------------------------- uploads
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
for name, data, code in (("svg", SVG, 415), ("svg with xml header", b'<?xml version="1.0"?>' + SVG, 415), ("html", b"<!doctype html><script>", 415), ("gif", b"GIF89a" + b"\0" * 50, 415),
                         ("empty", b"", 415), ("wav (also RIFF)", b"RIFF\0\0\0\0WAVEfmt ", 415), ("1 MB + 1", PNG + b"\0" * (1 << 20), 413)):
    r = c.put(U + "/logo", content=data, headers={"content-type": "image/png"})
    check(r.status_code == code and r.json()["detail_en"], f"logo, {name}: {code} ({r.status_code})")


def parts():
    for _ in range(3):
        yield b"\x89PNG\r\n\x1a\n" + b"\0" * (1 << 19)


check(c.put(U + "/logo", content=parts()).status_code == 413, "logo without a length: stopped at 1 MB")
check(c.get(U).json()["logo"] is None and c.put(U + "/other", content=PNG).status_code == 404, "refused files are not kept; unknown names are refused")
for data, mime in ((PNG, "image/png"), (JPG, "image/jpeg"), (WEBP, "image/webp"), (PNG + b"\0" * ((1 << 20) - len(PNG)), "image/png")):
    c.put(U + "/logo", content=data, headers={"content-type": "text/html"})
    r = c.get("/appearance/logo")
    check(r.content == data and r.headers["content-type"] == mime and r.headers["x-content-type-options"] == "nosniff", f"logo {mime}, {len(data)} bytes: type from the content")

# ---------------------------------------------------------------- background on and off
check(c.put(U + "/background-on", json={"on": True}).status_code == 409, "switch without a picture: refused")
check(c.put(U + "/background", content=JPG + b"\0" * (4 << 20)).json()["background_on"], "background of 4 MB: shown right away")
check(c.put(U + "/background", content=JPG + b"\0" * (5 << 20)).status_code == 413, "background over 5 MB: refused")
check("/appearance/background?v=" in c.get("/theme.css").text, "background: in theme.css")
s = c.put(U + "/background-on", json={"on": False}).json()
check(not s["background_on"] and s["background"] and "/appearance/background" not in c.get("/theme.css").text
      and c.get("/appearance/background").status_code == 200, "background off: the picture is kept")

# ---------------------------------------------------------------- database and back to the default
with sqlite3.connect(DATA / "modlab.db") as db:
    rows = {r[0]: r[1] for r in db.execute("SELECT name, length(data) FROM appearance")}
check(set(rows) == {"accent", "logo", "background", "background-on"} and rows["background"] > 4 << 20, f"everything is in the database {rows}")
check(A.Store(modlab.C.db).state()["accent"] == "#1e3a8a", "still there after a restart")
s = c.delete(U + "/accent").json()
check(s["accent"] is None and s["logo"] and s["background"], "accent reset: the rest stays")
c.delete(U + "/background")
s = c.delete(U + "/logo").json()
check(not (s["logo"] or s["background"] or s["background_on"]) and c.get("/theme.css").text == before.text, "all reset: exactly like before")

# ---------------------------------------------------------------- pages
pages = [p.name for p in (ROOT / "ui").glob("*.html")]
heads = {p: c.get("/" + p).text for p in pages}
check(all(h.count('<link rel="stylesheet" href="/theme.css">') == 1 and h.index("/theme.js?v=") < h.index("/i18n.js?v=") for h in heads.values()),
      f"all {len(pages)} pages load the theme before anything else")
fixed = [f"{p}: {m[0]}" for p in pages for m in re.finditer(r"[{;](?:color:(?:#eee|#b9b3c6|#ffad83)|background:#(?:0d0b12|211e2b|26222f))\b(?=[;}])", (ROOT / "ui" / p).read_text(encoding="utf-8"))
         if "canvas" not in (ROOT / "ui" / p).read_text(encoding="utf-8")]
check(not fixed, f"no colours in pages that the light theme cannot replace {fixed[:3]}")

print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
