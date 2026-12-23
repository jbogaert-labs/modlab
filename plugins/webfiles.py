"""Sending the web pages economically: gzip for text, and scripts that the browser keeps until the next update.

UiFiles   the ui/ folder. Pages and scripts are checked on every visit (no-cache: a 304 when unchanged). In pages, the
          address of a script gets the version of the scripts (/i18n.js?v=...), and a script asked for with the
          current version may be kept for a year. So an update of ModLab is never mixed with old scripts.
          A page that does not exist gets ui/404.html.
          Without a game PC set up, the tag of /i18n.js gets data-no-source: the page then shows one explanation and
          skips the questions that need the game PC (GAME_API in ui/i18n.js).
GzipText  compresses text, JSON and scripts from 1 kB. Not: downloads, images, audio, parts of files (Range), live
          streams, and answers that are already compressed."""
from __future__ import annotations

import hashlib
import re
import zlib
from pathlib import Path
from urllib.parse import parse_qs

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

# every page gets the colours of this installation and the choice of dark or light, before anything is drawn
THEME = '<link rel="stylesheet" href="/theme.css"><script src="/theme.js"></script>'
FIRST_SCRIPT = re.compile(r'(?=<script\b)')
SCRIPT = re.compile(r'(<script\b[^>]*\bsrc="/[\w-]+\.js)(")')
I18N = re.compile(r'(<script\b[^>]*\bsrc="/i18n\.js"[^>]*)>')
TEXT = ("text/", "application/json", "application/javascript", "application/manifest+json", "image/svg+xml")


class UiFiles(StaticFiles):
    def __init__(self, directory, source_ready=None):
        super().__init__(directory=directory, html=True)
        self.root, self.pages, self.source_ready = Path(directory), {}, source_ready or (lambda: True)

    def version(self):
        """Changes when any script changes, also without a restart (running from the source)."""
        h = hashlib.sha256()
        for p in sorted(self.root.glob("*.js")):
            st = p.stat()
            h.update(f"{p.name}|{st.st_mtime_ns}|{st.st_size}\n".encode())
        return h.hexdigest()[:12]

    async def get_response(self, path, scope):
        """A page that does not exist gets ui/404.html. Scripts, pictures and API calls get a short JSON answer."""
        browser = "text/html" in Headers(scope=scope).get("accept", "")
        try:
            r = await super().get_response(path, scope)
        except HTTPException as e:
            if e.status_code != 404:
                raise
            r = None
        if r is None or r.status_code == 404:
            if not browser or scope["path"].startswith("/api/"):
                raise HTTPException(404)
        return r

    def file_response(self, full_path, stat_result, scope, status_code=200):
        name = str(full_path)
        if name.endswith(".html"):
            ready = self.source_ready()
            key = (stat_result.st_mtime_ns, self.version(), ready)
            hit = self.pages.get(name)
            if not hit or hit[0] != key:
                text = Path(full_path).read_text(encoding="utf-8")
                text = FIRST_SCRIPT.sub(lambda m: THEME, text, count=1)
                if not ready:
                    text = I18N.sub(r"\1 data-no-source>", text)
                text = SCRIPT.sub(rf"\1?v={key[1]}\2", text).encode("utf-8")
                hit = self.pages[name] = (key, text, '"' + hashlib.sha256(text).hexdigest()[:32] + '"')
            headers = {"etag": hit[2], "cache-control": "no-cache"}
            asked = [t.strip().removeprefix("W/") for t in Headers(scope=scope).get("if-none-match", "").split(",")]
            if status_code == 200 and hit[2] in asked:
                return Response(status_code=304, headers=headers)
            return Response(hit[1], status_code, headers, "text/html")
        r = super().file_response(full_path, stat_result, scope, status_code)
        v = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("v")
        fixed = name.endswith(".js") and v and v[0] == self.version()
        r.headers["cache-control"] = "private, max-age=31536000, immutable" if fixed else "no-cache"
        return r


class GzipText:
    def __init__(self, app, minimum=1000, level=5):
        self.app, self.minimum, self.level = app, minimum, level

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] == "HEAD" \
                or "gzip" not in Headers(scope=scope).get("accept-encoding", ""):
            return await self.app(scope, receive, send)
        start, gz = None, None

        async def send2(msg):
            nonlocal start, gz
            if msg["type"] == "http.response.start":
                h = Headers(raw=msg["headers"])
                # no length = a live stream (progress, log): those must arrive line by line
                if (msg["status"] == 200 and h.get("content-type", "").lower().startswith(TEXT)
                        and "content-encoding" not in h and "content-disposition" not in h
                        and int(h.get("content-length") or 0) >= self.minimum):
                    gz = zlib.compressobj(self.level, zlib.DEFLATED, 31)
                    h = MutableHeaders(raw=list(msg["headers"]))
                    h["content-encoding"] = "gzip"
                    h.add_vary_header("Accept-Encoding")
                    del h["content-length"]
                    if "etag" in h and not h["etag"].startswith("W/"):
                        h["etag"] = "W/" + h["etag"]
                    start = {**msg, "headers": h.raw}
                    return
            elif gz is not None and msg["type"] == "http.response.body":
                more = msg.get("more_body", False)
                body = gz.compress(msg.get("body", b"")) + (b"" if more else gz.flush())
                if start is not None:
                    if not more:
                        h = MutableHeaders(raw=start["headers"])
                        h["content-length"] = str(len(body))
                        start["headers"] = h.raw
                    await send(start)
                    start = None
                if body or not more:
                    await send({**msg, "body": body})
                return
            await send(msg)
        await self.app(scope, receive, send2)
