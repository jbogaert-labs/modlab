"""Backup and restore of ModLab's own data (settings, login, projects, banks, database).

    python -m plugins.data_backup create [--full]     while ModLab runs
    python -m plugins.data_backup list
    python -m plugins.data_backup restore <file>      only while ModLab is stopped

The backup is one .tar.gz in data/own-backups. Without --full it leaves out data/uploads and data/jobs, which can hold
hundreds of GB; a restore then leaves those two folders as they are, and keeps the jobs that are in them. The database is copied with SQLite's own backup, so
the copy is complete at any moment. .env is not in it: it holds MODLAB_SECRET_KEY, needed to read stored passwords.

A restore first unpacks and checks everything, then swaps it in. What was there moves to data/before-restore-<time>.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import time
import uuid
import zlib
from contextlib import closing
from pathlib import Path

from plugins import database, instance

FOLDER = "own-backups"
MANIFEST = "modlab-backup.json"
LARGE = ("uploads", "jobs")
OLD = "before-restore-"
WORK = ".restore-"
READ_WHOLE = 16 << 20       # a state file up to this size is read at once, so it cannot change halfway


class BackupError(Exception):
    pass


def _stay(name):
    """Top-level names that are never in a backup and that a restore leaves alone."""
    return name in (FOLDER, database.COPIES, instance.FILE) or name.startswith((OLD, WORK, ".mediapc-"))


def _unreadable(e):
    """os.walk leaves out a folder it cannot read without a word: a backup must not. Only a folder removed meanwhile may go."""
    if not isinstance(e, FileNotFoundError):
        raise e


def _files(data, full):
    for top in sorted(data.iterdir()):
        if _stay(top.name) or top.name.startswith(database.FILE) or (top.name in LARGE and not full):
            continue
        if top.is_symlink():
            continue
        if top.is_file():
            yield top
            continue
        for root, dirs, files in os.walk(top, onerror=_unreadable):
            dirs.sort()
            yield Path(root)
            for n in sorted(files):
                f = Path(root) / n
                if not f.is_symlink() and f.is_file():
                    yield f


def _add(tar, f, name):
    try:
        info = tar.gettarinfo(f, name)
        if info.type == tarfile.LNKTYPE:        # a second name for the same file: store it as a file of its own
            info.type, info.linkname, info.size = tarfile.REGTYPE, "", f.stat().st_size
        if not info.isreg():
            tar.addfile(info)
            return
        with f.open("rb") as fh:
            if info.size <= READ_WHOLE:
                blob = fh.read()
                info.size = len(blob)
                tar.addfile(info, io.BytesIO(blob))
            else:
                tar.addfile(info, fh)
    except FileNotFoundError:                   # removed in the meantime
        return


def create(data, full=False) -> Path:
    data = Path(data)
    if not (data / database.FILE).is_file():
        raise BackupError(f"no ModLab data in {data}")
    folder = data / FOLDER
    folder.mkdir(mode=0o700, exist_ok=True)
    for left in folder.glob(".*.part"):         # of a backup that was stopped halfway
        try:
            if time.time() - left.stat().st_mtime > 86400:
                left.unlink()
        except FileNotFoundError:               # of a backup that got ready just now
            pass
    tag = uuid.uuid4().hex[:8]                  # names of its own: two backups may be made at the same time
    part, db = folder / f".{tag}.part", folder / f".{tag}.database.part"
    try:
        with closing(database.connect(data)) as c:
            database.copy_to(c, db)
            schema = c.execute("PRAGMA user_version").fetchone()[0]
        with closing(database.sqlite3.connect(db)) as c:
            wrong = database.problem(c)
        if wrong:
            raise BackupError(f"the database is damaged ({wrong}): no backup made")
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as raw:
            with tarfile.open(fileobj=raw, mode="w:gz", compresslevel=1) as tar:
                blob = json.dumps({"format": 1, "created": time.time(), "full": full, "schema": schema}).encode()
                info = tarfile.TarInfo(MANIFEST)
                info.size, info.mtime = len(blob), int(time.time())
                tar.addfile(info, io.BytesIO(blob))
                _add(tar, db, database.FILE)
                for f in _files(data, full):
                    _add(tar, f, f.relative_to(data).as_posix())
            raw.flush()
            os.fsync(raw.fileno())
        stamp, n = time.strftime("%Y%m%d-%H%M%S"), 1
        while True:
            dest = folder / f"modlab-data-{stamp}{'-full' if full else ''}{f'-{n}' if n > 1 else ''}.tar.gz"
            try:
                dest.touch(mode=0o600, exist_ok=False)
                break
            except FileExistsError:
                n += 1
        part.replace(dest)
    except (OSError, sqlite3.Error) as e:
        raise BackupError(f"no backup made: {e}") from e
    finally:
        part.unlink(missing_ok=True)
        db.unlink(missing_ok=True)
    return dest


def _filter(member, path):
    """tarfile's own checks, but a folder that only ModLab may open stays that way."""
    new = tarfile.data_filter(member, path)
    return new.replace(mode=member.mode & 0o755 | 0o700, deep=False) if new.isdir() else new


def _unpack(file, work):
    """Unpack into an empty folder and check it. Returns the manifest."""
    try:
        with gzip.open(file) as raw, tarfile.open(fileobj=raw, mode="r:") as tar:
            first = tar.next()
            if first is None or first.name != MANIFEST:
                raise BackupError("this is not a backup made by ModLab")
            man = json.loads(tar.extractfile(first).read())
            if man.get("format") != 1:
                raise BackupError("this backup was made by a newer ModLab")
            tar.extractall(work, filter=_filter)    # refuses paths outside the folder, links to elsewhere and devices
            while raw.read(1 << 20):                # to the very end: only there is the checksum of the whole file
                pass
    except (tarfile.TarError, EOFError, OSError, ValueError, zlib.error) as e:
        raise BackupError(f"the backup cannot be read completely: {e}") from e
    (work / MANIFEST).unlink()
    if not (work / database.FILE).is_file():
        raise BackupError("there is no database in this backup")
    with closing(database.sqlite3.connect(work / database.FILE)) as c:
        wrong = database.problem(c)
    if wrong:
        raise BackupError(f"the database in this backup is damaged: {wrong}")
    return man


def _keep_jobs(data, db):
    """data/jobs stays as it is, so the list of jobs must keep matching it: every job of the current database that still
    has its folder goes into the restored one. Without its row a finished build is in no list, and cleaning up takes its
    folder for one that never became a job."""
    if not (data / database.FILE).is_file():
        return
    with tempfile.TemporaryDirectory(dir=data, prefix=WORK) as tmp:     # read a copy: opening it would change the files
        for f in data.glob(database.FILE + "*"):
            shutil.copy(f, tmp)
        try:
            with closing(database.connect(tmp)) as c:
                rows = [tuple(r) for r in c.execute(
                    "SELECT id, plugin, op, status, argv, exit_code, created FROM jobs")]
        except sqlite3.DatabaseError as e:
            print(f"The current database cannot be read ({e}): jobs made after this backup are not in the list. Their "
                  "folders stay in data/jobs.", file=sys.stderr)
            return
    rows = [r for r in rows if (data / "jobs" / str(r[0])).is_dir()]
    with closing(sqlite3.connect(db)) as c, c:
        c.executemany("INSERT OR REPLACE INTO jobs(id, plugin, op, status, argv, exit_code, created) "
                      "VALUES(?,?,?,?,?,?,?)", rows)


def restore(data, file, wait_s=2) -> Path:
    """Put a backup back; returns the folder with what was there before."""
    data, file = Path(data), Path(file).resolve()
    if not file.is_file():
        raise BackupError(f"no such file: {file}")
    data.mkdir(parents=True, exist_ok=True)
    try:
        instance.claim(data, wait_s)
    except instance.SecondInstance:
        raise BackupError("ModLab is still running on this data folder: stop it first") from None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work, old = data / f"{WORK}{stamp}", data / f"{OLD}{stamp}"
    work.mkdir(mode=0o700)
    moved = []
    try:
        man = _unpack(file, work)
        if not man.get("full"):
            try:
                _keep_jobs(data, work / database.FILE)
            except (OSError, sqlite3.Error) as e:
                raise BackupError(f"nothing was restored, the data is as it was: {e}") from e
        old.mkdir(mode=0o700)
        keep = () if man.get("full") else LARGE
        plan = [(p, old / p.name) for p in sorted(data.iterdir())
                if not _stay(p.name) and p.name not in keep and p.resolve() != file]
        plan += [(p, data / p.name) for p in sorted(work.iterdir())]
        try:
            for a, b in plan:
                os.rename(a, b)
                moved.append((a, b))
        except OSError as e:
            for a, b in reversed(moved):
                os.rename(b, a)
            old.rmdir()
            raise BackupError(f"nothing was restored, the data is as it was: {e}") from e
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return old


def _drop_root(data):
    """`docker compose exec` runs as root: files that root makes in the data folder would lock ModLab itself out."""
    if hasattr(os, "geteuid") and os.geteuid() == 0 and data.is_dir():
        st = data.stat()
        if st.st_uid:
            os.setgroups([])
            os.setgid(st.st_gid)
            os.setuid(st.st_uid)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m plugins.data_backup", description="Backup of ModLab's own data")
    sub = ap.add_subparsers(dest="do", required=True)
    sub.add_parser("create", help="make a backup").add_argument(
        "--full", action="store_true", help="also uploads and jobs (can be very large)")
    sub.add_parser("list", help="show the backups")
    sub.add_parser("restore", help="put a backup back (stop ModLab first)").add_argument("file")
    a = ap.parse_args(argv)
    data = Path(os.environ.get("MODLAB_DATA", "/data"))
    _drop_root(data)
    try:
        if a.do == "create":
            f = create(data, a.full)
            print(f"{f} ({f.stat().st_size / (1 << 20):.1f} MB)\nKeep a copy of it and of .env on another machine.")
        elif a.do == "list":
            for f in sorted((data / FOLDER).glob("modlab-data-*.tar.gz")):
                print(f"{f} ({f.stat().st_size / (1 << 20):.1f} MB)")
        else:
            old = restore(data, a.file)
            print(f"Restored. Start ModLab now. The previous data is in {old}: remove it when everything works.")
    except BackupError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
