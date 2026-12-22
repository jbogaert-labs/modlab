"""Crashlog (Beheer › Crashlog): fouten van de server en van de pagina's bijhouden om een bug te melden.

Wat er in komt:
  - server: elke onafgevangen exceptie (met traceback) en elk antwoord met status 500 of hoger (met de foutmelding);
  - pagina: JavaScript-fouten en niet-afgehandelde promises uit de browser (ui/i18n.js meldt ze, met een limiet).

Elke fout is één JSON-regel in <data>/crashlog/crashlog.jsonl. Geheimen worden gemaskeerd vóór het schrijven
(wachtwoorden, tokens, API-sleutels, user:pass@ in adressen, Bearer-koppen); de querystring van een adres wordt nooit
bewaard. Niets verlaat de server: de beheerder bekijkt het log, exporteert het en hangt het aan een bugmelding op
GitHub (de link vult de versie en de laatste fout in).

- Standaard aan; uitzetten legt het merkteken crashlog/uit neer.
- Het bestand blijft onder MAX_BYTES: daarboven blijft de nieuwste helft staan.
- Schrijven mag nooit iets breken: elke fout bij het schrijven wordt ingeslikt.

Fouten die al een eigen, verwachte melding geven (400, 404, 409 ...) komen er niet in: dat zijn geen bugs.
"""
from __future__ import annotations

import json
import os
import platform
import re
import sys
import threading
import time
import traceback
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import Response

ID = "crashlog"
NAME = "Crashlog"
SCRIPT = ""
OPS = []

REPO = "jbogaert-labs/modlab"
MAX_BYTES = 512 * 1024
MAX_FIELD = 8000
MAX_BODY = 4096
EXPECTED = (502, 503, 504)      # bewuste antwoorden (game-pc uit, plugin uit, worker bezig): geen fout van ModLab
MAX_CLIENT_PER_MIN = 30
OFF = "uit"
_lock = threading.Lock()

_SECRETS = [
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"), lambda m: m.group(1) + " ***"),
    (re.compile(r"(?i)\b(password|passwd|pwd|pass|token|secret|api[_-]?key|apikey|access[_-]?key|auth|"
                r"authorization|cookie|session|private[_-]?key)(\s*[=:]\s*|\"\s*:\s*\")([^\s&\"',;]+)"),
     lambda m: m.group(1) + m.group(2) + "***"),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), lambda m: m.group(1) + "***@"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), lambda m: "***"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), lambda m: "***"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), lambda m: "***"),  # JWT
]


def scrub(text) -> str:
    """Geheimen maskeren en inkorten. Ook voor tekst die al gemaskeerd is (idempotent)."""
    s = "" if text is None else str(text)
    for rx, rep in _SECRETS:
        s = rx.sub(rep, s)
    return s[:MAX_FIELD]


def clean_path(path) -> str:
    """Alleen het pad, nooit de querystring (die kan zoektermen of sleutels bevatten)."""
    return scrub(str(path or "").split("?", 1)[0])[:300]


class Log:
    def __init__(self, data_dir, version=lambda: None):
        self.dir = data_dir / "crashlog"
        self.file = self.dir / "crashlog.jsonl"
        self.version = version
        self._client = []

    # ---------------------------------------------------------------- aan/uit
    def enabled(self):
        return not (self.dir / OFF).exists()

    def set_enabled(self, on: bool):
        self.dir.mkdir(parents=True, exist_ok=True)
        if on:
            (self.dir / OFF).unlink(missing_ok=True)
        else:
            (self.dir / OFF).write_text("off\n")

    # ---------------------------------------------------------------- schrijven
    def _trim(self):
        data = self.file.read_bytes()
        if len(data) <= MAX_BYTES:
            return
        keep = data[-MAX_BYTES // 2:]
        keep = keep[keep.find(b"\n") + 1:]
        tmp = self.file.with_suffix(".part")
        tmp.write_bytes(keep)
        tmp.replace(self.file)

    def record(self, kind, message, **fields):
        """Eén fout bewaren. Geeft de bewaarde regel terug (of None als de crashlog uit staat of schrijven faalt)."""
        try:
            if not self.enabled():
                return None
            try:
                ver = self.version()
            except Exception:
                ver = None
            e = {"time": time.time(), "kind": kind, "version": ver, "message": scrub(message)}
            for k, v in fields.items():
                if v not in (None, ""):
                    e[k] = v if isinstance(v, (int, float)) else scrub(v)
            with _lock:
                self.dir.mkdir(parents=True, exist_ok=True)
                with self.file.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(e, ensure_ascii=False) + "\n")
                self._trim()
            return e
        except Exception:
            return None

    def record_exception(self, exc, method=None, path=None):
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        return self.record("server", f"{type(exc).__name__}: {exc}", method=method, path=clean_path(path),
                           status=500, traceback=tb)

    def client_allowed(self):
        """Hoogstens MAX_CLIENT_PER_MIN paginafouten per minuut (een fout in een lus mag het log niet vullen)."""
        now = time.time()
        self._client = [t for t in self._client if now - t < 60]
        if len(self._client) >= MAX_CLIENT_PER_MIN:
            return False
        self._client.append(now)
        return True

    # ---------------------------------------------------------------- lezen
    def entries(self, limit=500):
        try:
            lines = self.file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        out = []
        for line in reversed(lines):
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
            if len(out) >= limit:
                break
        return out

    def clear(self):
        with _lock:
            self.file.unlink(missing_ok=True)

    def export_text(self):
        """Het hele log als tekst, met een kop (versie, Python, platform) om aan een bugmelding te hangen."""
        head = [f"ModLab crashlog — {time.strftime('%Y-%m-%d %H:%M:%S %z')}",
                f"version: {self.version() or '?'}",
                f"python: {sys.version.split()[0]}  platform: {platform.platform()}", ""]
        body = []
        for e in reversed(self.entries(limit=10000)):
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(e.get("time", 0)))
            where = " ".join(x for x in (e.get("method"), e.get("path") or e.get("page")) if x)
            body.append(f"[{when}] {e.get('kind')} {e.get('status') or ''} {where}".rstrip())
            body.append(f"  {e.get('message')}")
            for k in ("traceback", "stack", "detail"):
                if e.get(k):
                    body += ["  " + x for x in str(e[k]).rstrip().splitlines()]
            body.append("")
        return "\n".join(head + (body or ["(leeg)"])) + "\n"

    def issue_url(self):
        """Link naar een nieuwe bugmelding op GitHub, vooringevuld met de versie en de laatste fout (gemaskeerd)."""
        last = next(iter(self.entries(limit=1)), None)
        ver = self.version() or "?"
        title = "Bug: " + (last["message"][:80] if last else "")
        lines = ["**ModLab version:** " + ver, f"**Platform:** {platform.system()} {platform.machine()}", "",
                 "**What happened / steps to reproduce:**", "", "", "**Last error from the crash log:**"]
        if last:
            where = " ".join(x for x in (last.get("method"), last.get("path") or last.get("page")) if x)
            detail = (last.get("traceback") or last.get("stack") or last.get("detail") or "").strip()
            detail = "\n".join(detail.splitlines()[-25:])
            lines += ["```", f"{last.get('kind')} {last.get('status') or ''} {where}".strip(), last["message"],
                      detail, "```"]
        else:
            lines.append("(none)")
        lines += ["", "Please attach the exported crash log (Admin › Crash log › Export) if you can."]
        body = scrub("\n".join(lines))[:5000]
        return (f"https://github.com/{REPO}/issues/new?labels=bug&title={quote(scrub(title))}"
                f"&body={quote(body)}")


class CrashCatcher:
    """Pure ASGI: onafgevangen excepties en 5xx-antwoorden in de crashlog, zonder het antwoord te veranderen."""

    def __init__(self, app_, log: Log):
        self.app, self.log = app_, log

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        st = {"status": 0, "body": b""}

        async def send_c(msg):
            if msg["type"] == "http.response.start":
                st["status"] = msg.get("status", 0)
            elif msg["type"] == "http.response.body" and st["status"] >= 500 and len(st["body"]) < MAX_BODY:
                st["body"] += (msg.get("body") or b"")[:MAX_BODY]
            await send(msg)

        try:
            await self.app(scope, receive, send_c)
        except Exception as exc:
            self.log.record_exception(exc, scope.get("method"), scope.get("path"))
            raise
        if st["status"] >= 500 and st["status"] not in EXPECTED:
            detail = st["body"].decode("utf-8", "replace")
            try:
                detail = str(json.loads(detail).get("detail", detail))
            except (ValueError, AttributeError):
                pass
            self.log.record("server", detail or f"HTTP {st['status']}", method=scope.get("method"),
                            path=clean_path(scope.get("path")), status=st["status"])


def register(app, C):
    log = Log(C.DATA, getattr(C, "version", lambda: os.environ.get("MODLAB_VERSION") or None))
    C.crashlog = log
    app.add_middleware(CrashCatcher, log=log)

    @app.get("/api/crashlog")
    def entries():
        es = log.entries()
        return {"enabled": log.enabled(), "count": len(es), "entries": es[:200], "issue_url": log.issue_url(),
                "new_issue": f"https://github.com/{REPO}/issues/new"}

    @app.post("/api/crashlog/enabled")
    def set_enabled(body: dict):
        log.set_enabled(bool(body.get("enabled")))
        return {"enabled": log.enabled()}

    @app.post("/api/crashlog/clear")
    def clear():
        log.clear()
        return {"ok": True}

    @app.get("/api/crashlog/export")
    def export():
        name = time.strftime("modlab-crashlog-%Y%m%d-%H%M%S.txt")
        return Response(log.export_text(), media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/crashlog/client")
    def client(body: dict):
        """Fout uit de browser (ui/i18n.js). Alleen tekstvelden, ingekort en gemaskeerd."""
        if not isinstance(body, dict) or not body.get("message"):
            raise HTTPException(400, "geen foutmelding")
        if not log.client_allowed():
            return {"saved": False}
        e = log.record("page", str(body.get("message"))[:2000], page=clean_path(body.get("page")),
                       source=clean_path(body.get("source")), line=_int(body.get("line")),
                       column=_int(body.get("column")), stack=str(body.get("stack") or "")[:MAX_FIELD])
        return {"saved": e is not None}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None
