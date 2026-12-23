"""Space on the server: a limit for uploads and jobs together, and cleaning up what is no longer used (Admin page).

- MODLAB_MAX_STORAGE_GB (default 200, 0 = no limit): data/uploads and data/jobs together. Above it new uploads and jobs
  get 507; nothing is deleted.
- MODLAB_MIN_FREE_MB (default 1024): free space that every upload leaves on the disk.
- Cleaning up only touches what is older than the chosen number of days and what no project, car or job mentions:
  uploads, recordings from the internet and what the audio pages made of them (UPLOAD_NAMES), and jobs of the chosen
  kind. With the failed jobs go job folders that never became a job, and jobs whose folder is gone. The page shows how
  much it is first.
- "cache": pictures and recordings that the AI worker made; ModLab or the worker makes them again when needed.
- MODLAB_CLEANUP_DAYS (default 0 = off): do that by itself every day for uploads and failed jobs, never for results.
"""
from __future__ import annotations

import asyncio
import os
import re
import shutil
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

ID = "storage"
NAME = "Storage"
CACHE_S = 60
FAILED = ("failed", "interrupted")
TEXT_SUFFIXES = (".json", ".jsonl", ".db", ".db-wal", ".sqlite", ".txt")
MAX_SCAN = 64 << 20          # a larger file is read in blocks of this size
UPLOAD_REF = re.compile(rb"uploads(?:/|\\/|\\\\)([A-Za-z0-9_.-]{1,60})")
# what /api/uploads and the audio pages (fh6audio/workshop.py) put in data/uploads; other folders there are work folders
UPLOAD_NAMES = re.compile(r"[0-9a-f]{8}|split_[0-9a-f]{8}|(?:yt[\w-]{11}|(?:clean|idle_resynth)_[0-9a-f]{8}|fs\d+_preview)\.wav|"
                          r"resynth_[0-9a-f]{8}_(?:(?:Acc|Dec|Idle)\.wav|model\.npz)")
DOWNLOADS = ("youtube", "freesound_previews")      # what a download that stopped halfway left behind
JOB_ID = re.compile(r"[0-9a-f]{12}")
CACHES = {"ai/images": re.compile(r"([0-9a-f]{12})-(?:in|out)\.png"), "ai/audio-clean": re.compile(r".*_ai_([0-9a-f]{20})\.wav")}
CACHE_REF = re.compile(rb"_ai_([0-9a-f]{20})\.wav")
RESULT = "cfg/out/mediapc"                         # what a finished build leaves for the game
JOB_REF = re.compile(rb"(?<![0-9a-f])[0-9a-f]{12}(?![0-9a-f])")


def _env(name, default):
    try:
        return max(float(os.environ.get(name, "") or default), 0.0)
    except ValueError:
        return float(default)


def size_of(path: Path) -> int:
    total, todo = 0, [str(path)]
    while todo:
        try:
            with os.scandir(todo.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            todo.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def weight(path: Path) -> int:
    """Bytes in a folder or file; 0 when it is not there."""
    try:
        return path.stat().st_size if path.is_file() else size_of(path)
    except OSError:
        return 0


class Storage:
    def __init__(self, data: Path, jobs: Path, uploads: Path, db):
        self.data, self.jobs, self.uploads, self.db = data, jobs, uploads, db
        self.max = int(_env("MODLAB_MAX_STORAGE_GB", 200) * (1 << 30))
        self.min_free = int(_env("MODLAB_MIN_FREE_MB", 1024) * (1 << 20))
        self.lock, self._t, self._use = threading.Lock(), 0.0, (0, 0)

    def usage(self, fresh=False):
        """(bytes in uploads, bytes in jobs), counted at most once a minute"""
        with self.lock:
            if fresh or time.time() - self._t > CACHE_S:
                self._use, self._t = (size_of(self.uploads), size_of(self.jobs)), time.time()
            return self._use

    def problem(self, need=0, stored=True):
        """Text for a 507 when there is no room for `need` more bytes, else None. stored: it goes to uploads or jobs."""
        free = min(shutil.disk_usage(p).free for p in (self.data, tempfile.gettempdir()))
        if need and free - need < self.min_free:
            return f"te weinig vrije ruimte op de server ({free >> 20} MB vrij): ruim eerst op, bv. bij Beheer → Opslag"
        if stored and self.max and sum(self.usage()) + need > self.max:
            return (f"uploads en jobs zitten aan de grens van {self.max / (1 << 30):g} GB (MODLAB_MAX_STORAGE_GB): "
                    "ruim eerst op bij Beheer → Opslag")
        if need and stored:
            with self.lock:
                self._use = (self._use[0] + need, self._use[1])
        return None

    def require(self):
        from fastapi import HTTPException
        msg = self.problem()
        if msg:
            raise HTTPException(507, msg)

    # ---------------------------------------------------------------- cleaning up
    def _mentioned(self):
        """Names in uploads, and ids of jobs and cleaned recordings, that a project, car, job or list mentions."""
        ups, jobs = set(), set()
        for root, dirs, files in os.walk(self.data):
            r = Path(root)
            if r == self.data:
                dirs[:] = [d for d in dirs if d != self.uploads.name]
            own = r.relative_to(self.jobs).parts[0].encode() if self.jobs in r.parents else b""
            for name in files:
                if not name.lower().endswith(TEXT_SUFFIXES) or name == "log.txt" or \
                        (r == self.data and name.startswith("modlab.db")):
                    continue
                with (r / name).open("rb") as fh:       # an unreadable file stops the cleanup: nothing is guessed
                    tail = b""
                    while block := fh.read(MAX_SCAN):
                        block = tail + block
                        ups.update(m.decode() for m in UPLOAD_REF.findall(block))
                        jobs.update(m.decode() for m in JOB_REF.findall(block) if m != own)
                        jobs.update(m.decode() for m in CACHE_REF.findall(block))
                        tail = block[-64:]
        with closing(self.db()) as c:
            for row in c.execute("SELECT argv FROM jobs"):
                ups.update(m.decode() for m in UPLOAD_REF.findall((row["argv"] or "").encode()))
        return ups, jobs

    @staticmethod
    def _newest(d: Path) -> float:
        """Last change of a file, or of a folder or anything in it."""
        t = d.stat().st_mtime
        for root, dirs, files in os.walk(d):
            for n in dirs + files:
                t = max(t, os.lstat(os.path.join(root, n)).st_mtime)
        return t

    def candidates(self, days: float, kinds):
        """{kind: [folder or file, ...]} of what can go. A path that does not exist is a job without a folder."""
        before = time.time() - max(days, 1) * 86400
        ups, refs = self._mentioned()
        out = {k: [] for k in kinds}

        def old(d):
            try:
                return d.exists() and not d.is_symlink() and self._newest(d) < before
            except OSError:
                return False
        if "uploads" in kinds:
            out["uploads"] = [d for d in sorted(self.uploads.iterdir())
                              if UPLOAD_NAMES.fullmatch(d.name) and d.name not in ups and old(d)]
            out["uploads"] += [f for n in DOWNLOADS for f in sorted((self.uploads / n).glob("*")) if f.is_file() and old(f)]
        if "cache" in kinds:
            out["cache"] = [f for n, name in CACHES.items() for f in sorted((self.data / n).glob("*"))
                            if (m := name.fullmatch(f.name)) and m[1] not in refs and f.is_file() and old(f)]
        with closing(self.db()) as c:
            rows = [(r["id"], r["status"]) for r in c.execute("SELECT id, status FROM jobs WHERE created < ?", (before,))]
            known = {r["id"] for r in c.execute("SELECT id FROM jobs")}
        if "failed" in kinds:
            # a folder with a finished sound in it is never a leftover, also when the database does not know it
            out["failed"] = [d for d in sorted(self.jobs.iterdir()) if JOB_ID.fullmatch(d.name) and d.name not in known
                             and d.name not in refs and not (d / RESULT).exists() and old(d)]
            out["failed"] += [self.jobs / jid for jid, status in rows
                              if JOB_ID.fullmatch(jid) and status in (*FAILED, "done") and not (self.jobs / jid).exists()]
        for jid, status in rows:
            kind = "failed" if status in FAILED else "done" if status == "done" else None
            if kind in kinds and JOB_ID.fullmatch(jid) and jid not in refs and old(self.jobs / jid):
                out[kind].append(self.jobs / jid)
        return out

    def clean(self, days, kinds):
        n = size = 0
        for kind, dirs in self.candidates(days, kinds).items():
            for d in dirs:
                b = weight(d)
                if d.is_dir():
                    shutil.rmtree(d, ignore_errors=True)
                else:
                    try:
                        d.unlink(missing_ok=True)
                    except OSError:
                        pass
                if d.exists():
                    continue
                n, size = n + 1, size + b
                if kind in ("failed", "done"):
                    with closing(self.db()) as c, c:
                        c.execute("DELETE FROM jobs WHERE id=?", (d.name,))
        self.usage(fresh=True)
        return {"removed": n, "bytes": size}

    def daily(self, days):
        while True:
            time.sleep(3600)
            try:
                r = self.clean(days, ("uploads", "failed"))
                if r["removed"]:
                    print(f"storage: removed {r['removed']} unused uploads and failed jobs", flush=True)
            except Exception as e:  # noqa: BLE001  the next round tries again
                print(f"storage: cleaning up failed: {type(e).__name__}: {e}", flush=True)
            time.sleep(23 * 3600)


SMALL_BODY, LARGE_BODY = 64 << 10, 32 << 20


class UploadGuard:
    """Checks the size of a request before its body is kept: the server would otherwise first store all of it, in a
    temporary file (uploads) or in memory (everything else). Sits inside the login, so it knows who is signed in: the
    login itself and visitors who are not signed in only need small requests."""

    def __init__(self, app, storage: Storage, max_upload: int):
        self.app, self.storage, self.max_upload = app, storage, max_upload

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        h = dict(scope["headers"])
        length, state = h.get(b"content-length", b""), scope.get("state") or {}
        known = (state.get("user") or state.get("proxy_ok")) and not scope["path"].startswith("/api/auth/")
        if known and h.get(b"content-type", b"").lower().startswith(b"multipart/"):
            code, msg = await asyncio.to_thread(self.check, scope["path"], length)
            if msg:
                from fastapi.responses import JSONResponse
                return await JSONResponse({"detail": msg}, status_code=code)(scope, receive, send)
            return await self.app(scope, receive, send)
        limit = LARGE_BODY if known else SMALL_BODY
        if length.isdigit() and int(length) > limit:
            return await self.too_large(limit)(scope, receive, send)
        size, over, started = 0, False, False

        async def counted():
            """Also without a Content-Length: stop reading as soon as it is too much."""
            nonlocal size, over
            msg = await receive()
            size += len(msg.get("body") or b"")
            if size > limit:
                from fastapi import HTTPException
                over = True
                raise HTTPException(413)
            return msg

        async def answer(msg):
            nonlocal started
            if over and not started:
                return            # replaced by the readable answer below
            started = True
            await send(msg)
        await self.app(scope, counted, answer)
        if over and not started:
            await self.too_large(limit)(scope, receive, send)

    @staticmethod
    def too_large(limit):
        from fastapi.responses import JSONResponse
        size = f"{limit >> 20} MB" if limit >> 20 else f"{limit >> 10} kB"
        return JSONResponse({"detail": f"De aanvraag is te groot (maximaal {size})",
                             "detail_en": f"The request is too large ({size} at most)"}, status_code=413)

    def check(self, path, length):
        if not length.isdigit():
            return 411, "upload zonder Content-Length wordt niet aanvaard"
        n, own = int(length), path == "/api/uploads"
        if own and n > self.max_upload + (1 << 20):      # room for the multipart headers; the route checks exactly
            return 413, f"bestand groter dan {self.max_upload >> 20} MB (MODLAB_MAX_UPLOAD_MB)"
        return 507, self.storage.problem(n, stored=own)


def register(app, C):
    from fastapi import HTTPException
    st = C.storage
    days_auto = _env("MODLAB_CLEANUP_DAYS", 0)
    if days_auto:
        threading.Thread(target=st.daily, args=(days_auto,), name="storage-cleanup", daemon=True).start()

    def args(days, kinds):
        kinds = [k for k in kinds if k in ("uploads", "failed", "done", "cache")]
        if not kinds or not 1 <= days <= 3650:
            raise HTTPException(400, "kies wat er weg mag en een geldig aantal dagen")
        return days, kinds

    @app.get("/api/storage")
    def storage():
        u, j = st.usage(fresh=True)
        return {"uploads": u, "jobs": j, "max": st.max, "free": shutil.disk_usage(st.data).free,
                "min_free": st.min_free, "auto_days": days_auto}

    @app.get("/api/storage/cleanup")
    def preview(days: int = 30, kinds: str = "uploads,failed"):
        found = st.candidates(*args(days, kinds.split(",")))
        return {k: {"count": len(v), "bytes": sum(weight(d) for d in v)} for k, v in found.items()}

    @app.post("/api/storage/cleanup")
    def cleanup(body: dict):
        try:
            days = int(body.get("days", 30))
        except (TypeError, ValueError):
            days = 0
        kinds = body.get("kinds")
        return st.clean(*args(days, kinds if isinstance(kinds, list) else []))
