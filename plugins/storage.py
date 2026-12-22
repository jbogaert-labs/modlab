"""Space on the server: a limit for uploads and jobs together, and cleaning up what is no longer used (Admin page).

- MODLAB_MAX_STORAGE_GB (default 200, 0 = no limit): data/uploads and data/jobs together. Above it new uploads and jobs
  get 507; nothing is deleted.
- MODLAB_MIN_FREE_MB (default 1024): free space that every upload leaves on the disk.
- Cleaning up only touches folders that /api/uploads made and that no project, car or job mentions, and jobs of the
  chosen kind that nothing refers to, both older than the chosen number of days. The page shows the list first.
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
UPLOAD_REF = re.compile(rb"uploads(?:/|\\/|\\\\)([0-9a-f]{8})(?![0-9a-f])")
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
        """Upload folders and job ids that a project, car, job or list in the data folder mentions."""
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
                        tail = block[-64:]
        with closing(self.db()) as c:
            for row in c.execute("SELECT argv FROM jobs WHERE status IN ('queued','running')"):
                ups.update(m.decode() for m in UPLOAD_REF.findall((row["argv"] or "").encode()))
        return ups, jobs

    @staticmethod
    def _newest(d: Path) -> float:
        """Last change of a folder or anything in it."""
        t = d.stat().st_mtime
        for root, dirs, files in os.walk(d):
            for n in dirs + files:
                t = max(t, os.lstat(os.path.join(root, n)).st_mtime)
        return t

    def candidates(self, days: float, kinds):
        """{kind: [folder, ...]} of what can go."""
        before = time.time() - max(days, 1) * 86400
        ups, refs = self._mentioned()
        out = {k: [] for k in kinds}

        def old(d):
            try:
                return d.is_dir() and not d.is_symlink() and self._newest(d) < before
            except OSError:
                return False
        if "uploads" in kinds:
            out["uploads"] = [d for d in sorted(self.uploads.iterdir())
                              if re.fullmatch(r"[0-9a-f]{8}", d.name) and d.name not in ups and old(d)]
        with closing(self.db()) as c:
            rows = [(r["id"], r["status"]) for r in c.execute("SELECT id, status FROM jobs WHERE created < ?", (before,))]
        for jid, status in rows:
            kind = "failed" if status in FAILED else "done" if status == "done" else None
            if kind in kinds and re.fullmatch(r"[0-9a-f]{12}", jid) and jid not in refs and old(self.jobs / jid):
                out[kind].append(self.jobs / jid)
        return out

    def clean(self, days, kinds):
        n = size = 0
        for kind, dirs in self.candidates(days, kinds).items():
            for d in dirs:
                b = size_of(d)
                shutil.rmtree(d, ignore_errors=True)
                if d.exists():
                    continue
                n, size = n + 1, size + b
                if kind != "uploads":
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


class UploadGuard:
    """Checks the size of an upload before its body is read: the server would otherwise first store all of it in a
    temporary file. Sits inside the login, so only signed-in users get this far."""

    def __init__(self, app, storage: Storage, max_upload: int):
        self.app, self.storage, self.max_upload = app, storage, max_upload

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] in ("POST", "PUT", "PATCH"):
            h = dict(scope["headers"])
            if h.get(b"content-type", b"").lower().startswith(b"multipart/"):
                code, msg = await asyncio.to_thread(self.check, scope["path"], h.get(b"content-length", b""))
                if msg:
                    from fastapi.responses import JSONResponse
                    return await JSONResponse({"detail": msg}, status_code=code)(scope, receive, send)
        return await self.app(scope, receive, send)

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
        kinds = [k for k in kinds if k in ("uploads", "failed", "done")]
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
        return {k: {"count": len(v), "bytes": sum(size_of(d) for d in v)} for k, v in found.items()}

    @app.post("/api/storage/cleanup")
    def cleanup(body: dict):
        try:
            days = int(body.get("days", 30))
        except (TypeError, ValueError):
            days = 0
        kinds = body.get("kinds")
        return st.clean(*args(days, kinds if isinstance(kinds, list) else []))
