"""The SQLite database of ModLab (data/modlab.db): opening it, checking it at start and changing its tables.

Rules for a new step in STEPS:
- never change a step that was released: add one at the end;
- a step runs in one transaction together with its number (PRAGMA user_version), so it happens completely or not at all;
- an older ModLab must keep working on the changed database, because an update that fails goes back to the previous
  version. So add tables and indexes, and no columns to `jobs`: ModLab up to 1.25 fills that table without column names.
- before the first new step a copy of the database is made in data/database-copies (the last KEEP stay).
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

FILE = "modlab.db"
COPIES = "database-copies"
KEEP = 3
BROKEN = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)
HELP = "https://github.com/jbogaert-labs/modlab/blob/main/docs/backups.md"

STEPS = (
    # 1: the tables of ModLab 1.25 (they may exist already) and indexes for the job lists
    ("""CREATE TABLE IF NOT EXISTS jobs(
        id TEXT PRIMARY KEY, plugin TEXT, op TEXT, status TEXT, argv TEXT, exit_code INTEGER, created REAL)""",
     "CREATE TABLE IF NOT EXISTS appearance(name TEXT PRIMARY KEY, value TEXT, data BLOB, updated INTEGER)",
     "CREATE INDEX IF NOT EXISTS jobs_created ON jobs(created)",
     "CREATE INDEX IF NOT EXISTS jobs_kind ON jobs(plugin, op, status, created)"),
)


class BrokenDatabase(SystemExit):
    pass


def connect(data, timeout=30):
    """A connection of its own for every use; close it, so that SQLite moves everything into modlab.db."""
    c = sqlite3.connect(Path(data) / FILE, timeout=timeout)
    try:
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
    except BaseException:
        c.close()
        raise
    return c


def problem(c):
    """None when the database is sound, else what SQLite says about it."""
    try:
        said = c.execute("PRAGMA quick_check(1)").fetchone()[0]
    except sqlite3.DatabaseError as e:
        if getattr(e, "sqlite_errorcode", 0) & 0xFF not in BROKEN:
            raise
        return str(e)
    return None if said == "ok" else said


def copy_to(c, dest: Path):
    """Complete copy of an open database, also while ModLab writes to it."""
    dest.unlink(missing_ok=True)
    with closing(sqlite3.connect(dest)) as out:
        c.backup(out)
        out.execute("PRAGMA journal_mode=DELETE")       # one file, without a -wal next to it


def _keep_copy(c, data, version):
    folder = Path(data) / COPIES
    folder.mkdir(exist_ok=True)
    dest = folder / f"modlab-{time.strftime('%Y%m%d-%H%M%S')}-v{version}.sqlite3"
    part = dest.with_suffix(".part")
    try:
        copy_to(c, part)
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)        # disk full: no half copy left behind
    for old in sorted(folder.glob("modlab-*.sqlite3"))[:-KEEP]:
        old.unlink(missing_ok=True)


def prepare(data, steps=STEPS):
    """Check the database and bring its tables up to date. Call once at start, while holding the lock on the folder."""
    try:
        with closing(connect(data)) as c:
            c.isolation_level = None        # BEGIN and COMMIT below, also around CREATE and ALTER
            wrong = problem(c)
            if wrong:
                raise sqlite3.DatabaseError(wrong)
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version >= len(steps):       # equal, or made by a newer ModLab
                return
            if c.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                _keep_copy(c, data, version)
            for number, step in enumerate(steps[version:], version + 1):
                c.execute("BEGIN IMMEDIATE")
                try:
                    for sql in step:
                        c.execute(sql)
                    c.execute(f"PRAGMA user_version={number}")
                    c.execute("COMMIT")
                except BaseException:
                    if c.in_transaction:
                        c.execute("ROLLBACK")
                    raise
    except sqlite3.OperationalError:        # in use, disk full, no rights: not damaged
        raise
    except sqlite3.DatabaseError as e:
        raise BrokenDatabase(
            f"[modlab] the database {Path(data) / FILE} is damaged ({str(e)[:200]}), so ModLab does not start. Nothing "
            f"was changed. Put back a backup of the data folder, or a copy from {Path(data) / COPIES}: remove "
            f"modlab.db, modlab.db-wal and modlab.db-shm first. Steps: {HELP}") from None
